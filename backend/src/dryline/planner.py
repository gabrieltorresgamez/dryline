"""Brings the map data and the curated loops together for the entrances (web and MCP)."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from functools import cache
from typing import Protocol

from dryline.core.area import Area
from dryline.core.chosen import better_directions, ways_over
from dryline.core.closures import (
    Closure,
    Closures,
    Disruption,
    as_if_open,
    banned_passes,
    during,
    on_the_way,
    statuses,
    without_banned,
)
from dryline.core.content import Content, KnownStatus, Pass
from dryline.core.fuel import RoutePlace, places_along, without_detour
from dryline.core.generating import Shown, generate, riding_quality
from dryline.core.judging import (
    DEFAULT_LIMITS,
    MAX_SPREAD,
    SNOW_HOURS,
    Assessment,
    Height,
    Limits,
    Spot,
    best_departure,
    spots,
    wet_road,
)
from dryline.core.meeting import MeetingPoint, Stop, propose, shared_stops
from dryline.core.own import OwnRide, check_total, crossed_by, follow, own_ride, with_banned
from dryline.core.places import Place, Station, Town, nearest, spread
from dryline.core.planning import Ride, Suggestion, Suggestions, Track, suggest, track
from dryline.core.routing import Engine, Leg, NoRouteError, Point, Roads, Router
from dryline.core.squares import out_metres, squares
from dryline.core.sun import Horizon, advantage, with_sun
from dryline.core.weather import Forecasts

FORECAST_REACH = timedelta(days=5)  # The model ends at most 120 hours from now.
HOUR = timedelta(hours=1)
USUAL_ROADS = Roads()
SAME_ROAD_PENALTY = 2.0  # Full sun counts 1, so it makes up for up to 70% of the ride.
STOPS_KM = 8  # Generated loops choose from one fuel station in each square of this size.


class OutsideError(Exception):
    """A place is outside the covered area (FR49)."""


class UnknownPassError(Exception):
    """The rider chose a pass that isn't there (any more)."""


class ContentStore(Protocol):
    @property
    def current(self) -> Content: ...

    def refresh(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class _Shown:
    content: Content
    # The way between the waypoints depends on the roads that the rider likes. There are only a few
    # choices, so each is kept.
    tracks: dict[Roads, tuple[Track, ...]]


@dataclass(frozen=True, slots=True)
class Found:
    """What fits, without the weather, and where each ride needs a forecast."""

    suggestions: Suggestions
    places: tuple[tuple[Spot, ...], ...]  # One for each fitting suggestion
    passes: dict[str, Pass]
    statuses: dict[str, KnownStatus]
    closures_checked: datetime | None
    # Passes that the search avoided because of a ban (FR61). None for the rider's own rides.
    banned: frozenset[str] = frozenset()
    chosen: tuple[str, ...] = ()  # Passes that all rides should have (FR62)


@dataclass(frozen=True, slots=True)
class Ranked:
    """What fits, the best first, each with its weather at the best departure."""

    fitting: tuple[tuple[Suggestion, Assessment], ...]
    others: Suggestions
    passes: dict[str, Pass]
    statuses: dict[str, KnownStatus]
    leave: datetime
    end: datetime  # Of the forecast (FR44)
    closures_checked: datetime | None
    disruptions: tuple[Disruption, ...]  # Everywhere, and at any time
    banned: frozenset[str]
    chosen: tuple[str, ...]


def is_closed(ride: Suggestion, known: Mapping[str, KnownStatus]) -> bool:
    return bool(ride.closed_road or ride.banned) or any(
        known[one].state == "closed" for one in ride.passes
    )


def _penalty(ride: Suggestion) -> float:
    """From 0 to 2, for the share of the ride that is out and back on the same road (FR14)."""
    share = 2 * ride.dead_end_metres / max(1.0, sum(leg.metres for leg in ride.legs))
    return round(SAME_ROAD_PENALTY * min(1.0, share) ** 2, 2)


def rank_of(ride: Suggestion, weather: Assessment, limits: Limits) -> tuple[float, ...]:
    """Lower is better (FR14). Missing data never counts as good weather, whatever comes first.

    The last value is for the app, which puts it in place of the one before once the forecast is
    old, because its sun doesn't count then.
    """
    penalty = _penalty(ride)
    # The sun and the same road only decide between rides that are equal in everything else
    # (FR15, FR18, FR51).
    last = round(penalty - advantage(weather), 2), penalty
    if not limits.is_riding_first or weather.outlook == "over":  # Then, the driest is the best.
        return *weather.rank, *last
    outlook, gaps, *others = weather.rank
    return outlook, gaps, round(penalty - riding_quality(ride), 1), *others, *last


class Generator(Protocol):
    def __call__(
        self,
        ride: Ride,
        passes: dict[str, Pass],
        statuses: dict[str, KnownStatus],
        closures: tuple[Closure, ...],
        road_places: tuple[Point, ...],
        roads: Roads,
        /,
        *,
        others_waiting: int,
        shown: tuple[Shown, ...] = (),
        first: Callable[[Suggestions], None] | None = None,
    ) -> Suggestions: ...


class HereGenerator:
    """In this process."""

    def __init__(self, router: Engine, height: Height, towns: Sequence[Town] = ()) -> None:
        self._router = router
        self._height = height
        self._towns = towns

    def __call__(
        self,
        ride: Ride,
        passes: dict[str, Pass],
        statuses: dict[str, KnownStatus],
        closures: tuple[Closure, ...],
        road_places: tuple[Point, ...],
        roads: Roads,
        *,
        others_waiting: int,
        shown: tuple[Shown, ...] = (),
        first: Callable[[Suggestions], None] | None = None,
    ) -> Suggestions:
        if ride.chosen:
            return ways_over(
                ride,
                passes,
                statuses,
                closures,
                road_places,
                preferring(self._router, roads),
                self._height,
                others_waiting=others_waiting,
                towns=self._towns,
                shown=shown,
            )
        return generate(
            ride,
            passes,
            statuses,
            closures,
            road_places,
            preferring(self._router, roads),
            self._height,
            others_waiting=others_waiting,
            towns=self._towns,
            shown=shown,
            first=first,
        )


# For the ways between these places, whose passes have these statuses now
type Ahead = Callable[[dict[str, Pass], dict[str, KnownStatus], tuple[Point, ...]], None]


def preferring(router: Engine, roads: Roads) -> Router:
    return router if roads == USUAL_ROADS else router.preferring(roads)


def _ahead(
    ride: Ride,
    passes: Mapping[str, Pass],
    known: dict[str, KnownStatus],
    closures: tuple[Closure, ...],
    banned: frozenset[str],
) -> tuple[Ride, dict[str, KnownStatus], tuple[Closure, ...]]:
    """What the search may use. With closed passes, also unknown ones (FR21), but none with a ban,
    because that is still there when the pass has opened (FR61).
    """
    if not ride.include_closed:
        return ride, without_banned(known, banned), closures
    passes, closures = as_if_open(passes, closures, ride.day)
    allowed = without_banned(statuses(passes, closures, ride.day), banned)
    return replace(ride, include_unknown=True), allowed, closures


def _with_closed_roads(
    found: Suggestions, ride: Ride, closures: tuple[Closure, ...]
) -> Suggestions:
    """The search didn't know the winter closures if it included closed passes."""
    if not ride.include_closed:
        return found
    fitting = []
    for one in found.fitting:
        road, possible = on_the_way([point for leg in one.legs for point in leg.line], closures)
        fitting.append(replace(one, closed_road=road, possible_closures=possible))
    return replace(found, fitting=tuple(fitting))


def fitting(
    found: Found,
    room: timedelta,
    max_riding: timedelta = timedelta.max,
    *,
    include_unknown: bool = True,
) -> Found:
    """The same rules as for a search, because a ride can change with the day (FR2, FR22)."""
    kept, unknown = [], []
    for one, its in zip(found.suggestions.fitting, found.places, strict=True):
        if one.riding + one.breaks > room or one.riding > max_riding:
            continue
        states = [found.statuses[name].state for name in one.passes]
        if include_unknown or "unknown" not in states or is_closed(one, found.statuses):
            kept.append((one, its))
        else:
            unknown.append(one)
    return replace(
        found,
        suggestions=Suggestions(tuple(one for one, _ in kept), (), (), tuple(unknown)),
        places=tuple(its for _, its in kept),
    )


# What a search knows about its rides, by the start, all stops, and the end
type Ways = Mapping[tuple[Point, ...], tuple[tuple[Leg, ...], tuple[Spot, ...]]]
NO_WAYS: Ways = {}


class _Once[Result]:
    """Works something out once for each way. By identity, as comparing long ways is slow."""

    def __init__(self, work_out: Callable[[tuple[Leg, ...]], Result]) -> None:
        self._work_out = work_out
        self._known: dict[int, tuple[tuple[Leg, ...], Result]] = {}  # The way keeps its identity.

    def __call__(self, legs: tuple[Leg, ...]) -> Result:
        if id(legs) not in self._known:
            self.add(legs, self._work_out(legs))
        return self._known[id(legs)][1]

    def add(self, legs: tuple[Leg, ...], result: Result) -> None:
        self._known[id(legs)] = legs, result


class _Remembering:
    """Calculates each route only once, for the same rides on several days."""

    def __init__(self, router: Router, ways: Ways) -> None:
        self._route = cache(router.route)
        self._ways = ways

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        if not avoid and tuple(stops) in self._ways:
            return self._ways[tuple(stops)][0]
        return self._route(tuple(stops), tuple(avoid))


class Planner:
    def __init__(
        self,
        router: Engine,
        area: Area,
        content: ContentStore,
        forecasts: Forecasts,
        height: Height,
        closures: Closures,
        stations: Sequence[Station] = (),
        *,
        places: Sequence[Place] = (),
        show_drafts: bool = False,
        generator: Generator | None = None,
        horizon: Horizon | None = None,  # None: whether the sun shines stays unknown.
        grid: bytes = b"",
        towns: Sequence[Town] = (),
        calculate_ahead: Ahead | None = None,
    ) -> None:
        self.router = router
        self.grid = grid  # Of heights, as the browser gets it (FR53)
        self._area = area
        self._forecasts = forecasts
        self._height = height
        self._horizon = horizon
        self._closures = closures
        self._stations = stations
        self._towns = towns
        self._places = (
            tuple(places)
            if places
            else tuple(Place("fuel", one.name, one.point) for one in stations)
        )
        self._road_places = tuple(spread(stations, STOPS_KM))
        self._generator = generator or HereGenerator(router, height)
        self._content = content
        self._show_drafts = show_drafts
        self._calculate_ahead = calculate_ahead
        self._shown = self._calculate()
        self._look_ahead()

    def _look_ahead(self) -> None:
        if self._calculate_ahead:
            passes = self._shown.content.passes
            self._calculate_ahead(passes, statuses(passes, (), date.today()), self._road_places)

    def names_near(self, points: Sequence[Point]) -> list[str]:
        """So that riders can tell their waypoints apart (FR4)."""
        return [nearest(self._towns, point) for point in points]

    def places_along(self, legs: Sequence[Leg], roads: Roads) -> tuple[RoutePlace, ...]:
        """Those that a ride on these roads can reach (FR8)."""
        if not roads.motorways:
            return places_along(legs, [one for one in self._places if not one.is_on_motorway])
        # Only checked here, because the detour is always short on other roads.
        return without_detour(legs, places_along(legs, self._places), self._router(roads))

    def _calculate(self) -> _Shown:
        content = self._content.current
        return _Shown(content, {USUAL_ROADS: self._tracks(content, self.router)})

    def _tracks(self, content: Content, router: Router) -> tuple[Track, ...]:
        loops = [loop for loop in content.loops.values() if self._show_drafts or not loop.draft]
        found = []
        for loop in loops:
            try:
                found.append(track(loop, content.passes, router))
            except NoRouteError:
                if router is self.router:
                    raise
                # Such as a loop that needs a toll road.
        return tuple(found)

    def refresh(self) -> bool:
        """Loads new content, if any. Requests see either all of the old or all of the new."""
        try:
            self._content.refresh()
        finally:
            # Compared with what is shown, so that a failed calculation is tried again.
            changed = self._content.current is not self._shown.content
            if changed:
                self._shown = self._calculate()
                self._look_ahead()
        return changed

    def find(self, ride: Ride, leave: datetime, roads: Roads = USUAL_ROADS) -> Found:
        """Curated loops. Needs only the map data, so it never waits for the network."""
        self._check_area([ride.start])
        shown = self._shown
        passes = shown.content.passes
        checked, closures, known, banned = self._closed(passes, ride, leave)
        router = self._router(roads)
        if roads not in shown.tracks:
            shown.tracks[roads] = self._tracks(shown.content, router)
        ride, allowed, avoided = _ahead(ride, passes, known, closures, banned)
        tracks = shown.tracks[roads]
        found = suggest(ride, tracks, passes, allowed, avoided, router, motorways=roads.motorways)
        found = _with_closed_roads(found, ride, closures)
        places = tuple(spots(one.legs, self._height) for one in found.fitting)
        return Found(found, places, passes, known, checked, banned)

    def _router(self, roads: Roads) -> Router:
        return preferring(self.router, roads)

    def generate(
        self,
        ride: Ride,
        leave: datetime,
        roads: Roads = USUAL_ROADS,
        *,
        others_waiting: int = 0,
        shown: tuple[Shown, ...] = (),
        first: Callable[[Found], None] | None = None,
    ) -> Found:
        """Rides made for this rider (FR2, FR5), other ones than those that are shown already.

        Takes longer than the curated ones. `first` can get some of them earlier, on any thread.
        They also come first in the answer.
        """
        self._check_area([ride.start, *([ride.end] if ride.end else [])])
        self._check_area([stop for one in shown for stop in one.stops])
        passes = self._shown.content.passes
        if any(one not in passes for one in ride.chosen):
            raise UnknownPassError
        checked, closures, known, banned = self._closed(passes, ride, leave)
        ride, allowed, avoided = _ahead(ride, passes, known, closures, banned)

        def as_found(some: Suggestions) -> Found:
            some = _with_closed_roads(some, ride, closures)
            places = tuple(spots(one.legs, self._height) for one in some.fitting)
            return Found(some, places, passes, known, checked, banned, ride.chosen)

        found = self._generator(
            ride,
            passes,
            allowed,
            avoided,
            self._road_places,
            roads,
            others_waiting=others_waiting,
            shown=shown,
            first=(lambda some: first(as_found(some))) if first else None,
        )
        return as_found(found)

    def _closed(
        self, passes: dict[str, Pass], ride: Ride, leave: datetime
    ) -> tuple[datetime | None, tuple[Closure, ...], dict[str, KnownStatus], frozenset[str]]:
        checked = self._closures.checked  # First, so that it isn't newer than what is used.
        closures = during(self._closures.current, leave, leave + ride.window)
        back = leave + ride.window + MAX_SPREAD  # Riders can be late.
        banned = banned_passes(passes, ride.start, leave, back)
        return checked, closures, statuses(passes, closures, ride.day), banned

    def own(self, ride: OwnRide, roads: Roads = USUAL_ROADS) -> Found:
        """One ride with the rider's own stops."""
        return self.own_on_days([[ride]], roads)[0]

    def own_on_days(
        self,
        days: Sequence[Sequence[OwnRide]],
        roads: Roads = USUAL_ROADS,
        ways: Ways = NO_WAYS,
    ) -> list[Found]:
        """The rides of each day (FR30, FR56). Their ids are their places in the list.

        Those without a road are missing, unless there is no other. A search has just found the
        ways of its rides and the places along them, so they aren't calculated again (QR2). Only
        what can differ between days is worked out for each: statuses, closures, and bans.
        """
        check_total(ride.stops for ride in (days[0] if days else ()) if ride.stops not in ways)
        passes = self._shown.content.passes
        checked = self._closures.checked
        closures = self._closures.current
        router = _Remembering(self._router(roads), ways)
        spots_of = _Once(lambda legs: spots(legs, self._height))
        for legs, its_spots in ways.values():
            spots_of.add(legs, its_spots)
        same_road = _Once(lambda legs: out_metres([squares(leg.line) for leg in legs]))
        crossed = _Once(lambda legs: crossed_by(legs, passes))
        found = []
        for rides in days:
            for ride in rides:
                self._check_area(ride.stops)
            ones: list[Suggestion] = []
            known: dict[str, KnownStatus] = {}
            for i, ride in enumerate(rides):
                try:
                    one, its = own_ride(ride, passes, closures, router, crossed)
                except NoRouteError:
                    if i == len(rides) - 1 and not ones:
                        raise
                    continue
                # A ride that ends later than the day also has the closures of that time.
                if not known or one.riding + one.breaks <= ride.back - ride.leave:
                    known = its
                # With a single way, the way out and the way home would be the same one (FR14).
                out = same_road(one.legs) if len(one.legs) > 1 else 0.0
                loop = replace(one.loop, id=str(i))
                ones.append(replace(one, loop=loop, dead_end_metres=out))
            places = tuple(spots_of(one.legs) for one in ones)
            found.append(
                Found(Suggestions(tuple(ones), (), (), ()), places, passes, known, checked)
            )
        return found

    def banned(self, start: Point, leave: datetime, back: datetime) -> frozenset[str]:
        """What a search from there avoids because of a ban (FR61)."""
        return banned_passes(self._shown.content.passes, start, leave, back + MAX_SPREAD)

    def pass_statuses(
        self, day: date, start: datetime, end: datetime
    ) -> tuple[list[tuple[Pass, KnownStatus]], datetime | None]:
        """All passes by name, and when the traffic feed last answered."""
        checked = self._closures.checked
        passes = self._shown.content.passes
        known = statuses(passes, during(self._closures.current, start, end), day)
        by_name = sorted(passes.items(), key=lambda pair: pair[1].name)
        return [(one, known[name]) for name, one in by_name], checked

    def pass_names(self) -> dict[str, str]:
        """By id."""
        return {name: one.name for name, one in self._shown.content.passes.items()}

    def published_stops(self) -> tuple[frozenset[Point], frozenset[Point]]:
        """Of the curated loops, and all passes. They say nothing about where a rider lives.

        Separate, because rides that Dryline makes cross the passes too.
        """
        content = self._shown.content
        passes = frozenset(one.point for one in content.passes.values())
        stops = frozenset(
            stop.point
            for loop in content.loops.values()
            if self._show_drafts or not loop.draft
            for stop in loop.waypoints
        )
        return stops - passes, passes

    def follow(
        self, track: Sequence[Point], roads: Roads = USUAL_ROADS
    ) -> tuple[tuple[Point, ...], float]:
        self._check_area(track)
        return follow(track, self._router(roads))

    def _legs(self, ride: OwnRide, roads: Roads) -> tuple[Leg, ...]:
        """The same way as the rider sees, around closed roads."""
        passes = self._shown.content.passes
        return own_ride(ride, passes, self._closures.current, self._router(roads))[0].legs

    def meeting_points(self, ride: OwnRide) -> tuple[MeetingPoint, ...]:
        self._check_area(ride.stops)
        return propose(self._stations, ride.stops[0])

    def shared(
        self,
        ride: OwnRide,
        stops: Sequence[Stop],
        meeting: Point,
        end: Point | None,
        also_private: Sequence[Point],
        roads: Roads = USUAL_ROADS,
    ) -> tuple[tuple[Point, ...], timedelta]:
        """The stops that others see, and the riding time from the start to the meeting point."""
        self._check_area([*ride.stops, meeting, *([end] if end else [])])
        seen = shared_stops(self._legs(ride, roads), stops, meeting, end, also_private)
        (there,) = self._legs(replace(ride, stops=(ride.stops[0], meeting)), roads)
        return seen, timedelta(seconds=there.seconds)

    def _check_area(self, points: Sequence[Point]) -> None:
        if not all(self._area.contains(point) for point in points):
            raise OutsideError

    def rank(
        self,
        found: Found,
        leave: datetime,
        back: datetime,
        now: datetime,
        limits: Limits = DEFAULT_LIMITS,
    ) -> Ranked:
        """Can wait for forecasts for some seconds. The times need a time zone."""
        fitting = found.suggestions.fitting
        cells = {spot.cell for its in found.places for spot in its}
        too_early = leave - now > FORECAST_REACH
        longest = max((one.riding + one.breaks for one in fitting), default=timedelta())
        # Earlier rain or snow counts for wet roads.
        first, last = leave - SNOW_HOURS * HOUR, max(back, leave + longest) + MAX_SPREAD
        forecasts = {} if too_early or not cells else self._forecasts.get(cells, first, last)
        # The model starts some hours before it is published, so its real end is earlier.
        end = max(
            (
                start + HOUR
                for forecast in forecasts.values()
                for start, hour in forecast.hours.items()
                if hour.rain is not None
            ),
            default=now + FORECAST_REACH,
        )
        bests = [
            best_departure(its, leave, back, one.riding, one.breaks, forecasts, now, end, limits)
            for one, its in zip(fitting, found.places, strict=True)
        ]
        if self._horizon:
            bests = with_sun(bests, forecasts, self._horizon)
        # With the departure, the arrival at a pass with a ban is known better than before (FR61).
        fitting = tuple(
            with_banned(one, found.passes, best.departure, best.departure) if one.banned else one
            for one, best in zip(fitting, bests, strict=True)
        )
        assessed = [
            (one, replace(best, wet=wet_road(best.weather, forecasts)))
            for one, best in zip(fitting, bests, strict=True)
        ]
        # Equal weather keeps their order: the longest or the best first. Closed rides come last.
        assessed.sort(
            key=lambda pair: (
                is_closed(pair[0], found.statuses),
                *rank_of(pair[0], pair[1], limits),
            )
        )
        if any(one.loop.id.endswith("-back") for one in fitting):
            assessed = [assessed[i] for i in better_directions(assessed)]
        return Ranked(
            tuple(assessed),
            found.suggestions,
            found.passes,
            found.statuses,
            leave,
            end,
            found.closures_checked,
            self._closures.disruptions,
            found.banned,
            found.chosen,
        )
