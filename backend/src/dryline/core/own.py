"""Rides that the rider makes: from changed waypoints, or from a GPX file (FR4, FR25)."""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from itertools import pairwise

from dryline.core.bans import Ban
from dryline.core.closures import (
    Closure,
    as_if_open,
    closed_passes,
    during,
    metres_along,
    on_the_way,
    passings,
    ridden_places,
    statuses,
)
from dryline.core.content import (
    MAX_PASS_DISTANCE_METRES,
    KnownStatus,
    Loop,
    Pass,
    Waypoint,
    distance_metres,
    passes_on,
)
from dryline.core.judging import arrival
from dryline.core.near import Nearby
from dryline.core.planning import Banned, ClosedPlace, Suggestion, default_breaks
from dryline.core.routing import (
    MOST_STRAIGHT_METRES,
    Leg,
    NoRouteError,
    Point,
    Router,
    TooLongError,
)

MAX_STOPS = 50
MOST_ROUTES = 300  # For one track. Day rides need up to 150.
FOLLOW_METRES = 100.0
# In straight lines, for all rides of one request. 50 rides of 12 hours have about 16,500 km.
MOST_TOTAL_METRES = 17_000_000.0
WAYS_AROUND = 6  # A way around one closure can lead to the next.


@dataclass(frozen=True, slots=True)
class OwnRide:
    """Stops in order, with the start and the end. Without breaks, the default applies.

    The weather decides later when to leave, so closures count for the whole time until back.
    """

    stops: tuple[Point, ...]
    day: date
    leave: datetime
    back: datetime
    breaks: timedelta | None = None
    include_closed: bool = False  # Stays on closed passes, to plan ahead (FR21).
    # The line that the rider's navigation still has, from here on. Closures on it are named, also
    # if this ride takes other roads (FR20).
    planned: tuple[Point, ...] = ()


type Crossed = Callable[[tuple[Leg, ...]], tuple[str, ...]]


def crossed_by(legs: Iterable[Leg], passes: Mapping[str, Pass]) -> tuple[str, ...]:
    return passes_on(_line(legs), passes)


def own_ride(
    ride: OwnRide,
    passes: Mapping[str, Pass],
    closures: Sequence[Closure],
    router: Router,
    crossed: Crossed | None = None,
) -> tuple[Suggestion, dict[str, KnownStatus]]:
    """`crossed` can remember what `crossed_by` found, for the same ride on several days."""
    crossed_on = crossed or (lambda legs: crossed_by(legs, passes))
    found, known = _own_ride(ride, passes, closures, router, crossed_on)
    if len(ride.planned) > 1:
        relevant = _relevant(ride, found.riding + found.breaks, closures)
        # About as quick as this one, which can be much longer to go around something.
        metres = max(1.0, _length(_line(found.legs)))
        seconds = found.riding.total_seconds() * _length(ride.planned) / metres
        planned = [(ride.planned, seconds)]
        first, last = ride.leave, _last_departure(ride, found)
        on_plan = passes_on(ride.planned, passes)
        banned = _banned(on_plan, planned, found.breaks, passes, first, last)
        closed = [name for name in on_plan if known[name].state == "closed"]
        closed += [one.name for one in banned]
        closed += [name for name in found.avoided if name in on_plan]
        bans = {name: passes[name].ban for name in closed if known[name].state != "closed"}
        place = _first_closed(ride.planned, closed, passes, relevant, bans)
        found = replace(found, closed_on_plan=place)
    return found, known


def _relevant(
    ride: OwnRide, duration: timedelta, closures: Sequence[Closure]
) -> tuple[Closure, ...]:
    return during(closures, ride.leave, max(ride.back, ride.leave + duration))


def _last_departure(ride: OwnRide, found: Suggestion) -> datetime:
    return max(ride.leave, ride.back - found.riding - found.breaks)


def with_banned(
    found: Suggestion, passes: Mapping[str, Pass], first: datetime, last: datetime
) -> Suggestion:
    """With the passes that have a ban when the ride gets there, if it leaves between these."""
    ways = [(leg.line, leg.seconds) for leg in found.legs]
    banned = _banned(found.passes, ways, found.breaks, passes, first, last)
    return replace(found, banned=banned)


def _banned(
    names: Iterable[str],
    ways: Sequence[tuple[Sequence[Point], float]],  # The line and the seconds of each part
    breaks: timedelta,
    passes: Mapping[str, Pass],
    first: datetime,
    last: datetime,
) -> tuple[Banned, ...]:
    total = sum(seconds for _, seconds in ways)
    riding = timedelta(seconds=total)
    found = []
    for name in names:
        ban = passes[name].ban
        before = 0.0
        for line, seconds in ways if ban else ():
            length = _length(line)
            for at in passings(passes[name].point, line, MAX_PASS_DISTANCE_METRES):
                share = (before + seconds * at / max(length, 1.0)) / max(total, 1.0)
                earliest, _ = arrival(first, share, riding, breaks)
                _, latest = arrival(last, share, riding, breaks)
                if ban and ban.touches(earliest, latest):
                    found.append(Banned(name, first + share * (riding + breaks)))
            before += seconds
    return tuple({one.name: one for one in reversed(found)}.values())  # The first time at each


def _first_closed(
    line: Sequence[Point],
    closed: Sequence[str],
    passes: Mapping[str, Pass],
    closures: Sequence[Closure],
    bans: Mapping[str, Ban | None],
) -> ClosedPlace | None:
    places = [
        ClosedPlace(
            passes[name].name,
            metres_along(line, [passes[name].point], MAX_PASS_DISTANCE_METRES),
            bans.get(name),
        )
        for name in closed
    ]
    places += [
        ClosedPlace(None, metres_along(line, one.line))
        for one in closures
        # A pass says more than the road over it.
        if on_the_way(line, [one])[0] and not closed_passes([one], passes).keys() & set(closed)
    ]
    return min(places, key=lambda one: one.metres, default=None)


def _own_ride(
    ride: OwnRide,
    passes: Mapping[str, Pass],
    closures: Sequence[Closure],
    router: Router,
    crossed: Crossed,
) -> tuple[Suggestion, dict[str, KnownStatus]]:
    """Goes around closed roads and passes if it can. Otherwise the answer names them (FR21)."""

    def closed_on(found: tuple[Suggestion, dict[str, KnownStatus]]) -> tuple[Point, ...]:
        if ride.include_closed:
            found = _described(
                ride, found[0].legs, *as_if_open(passes, closures, ride.day), crossed
            )
            found = replace(found[0], banned=()), found[1]
        return _closed_places(*found, passes)

    check_length(ride.stops)
    first = found = _described(ride, router.route(ride.stops), passes, closures, crossed)
    avoid: list[Point] = []
    banned: list[str] = []
    for _ in range(WAYS_AROUND):
        closed = closed_on(found)
        if not closed:
            return _around(found[0], banned), found[1]
        avoid += closed
        banned += [one.name for one in found[0].banned]
        try:
            found = _described(ride, router.route(ride.stops, avoid), passes, closures, crossed)
        except (NoRouteError, TooLongError):
            return first
    return first if closed_on(found) else (_around(found[0], banned), found[1])


def _around(found: Suggestion, banned: Iterable[str]) -> Suggestion:
    avoided = tuple(name for name in dict.fromkeys(banned) if name not in found.passes)
    return replace(found, avoided=avoided)


def _described(
    ride: OwnRide,
    legs: tuple[Leg, ...],
    passes: Mapping[str, Pass],
    closures: Sequence[Closure],
    crossed: Crossed,
) -> tuple[Suggestion, dict[str, KnownStatus]]:
    riding = timedelta(seconds=sum(leg.seconds for leg in legs))
    breaks = default_breaks(riding) if ride.breaks is None else ride.breaks
    relevant = _relevant(ride, riding + breaks, closures)
    line = _line(legs)
    names = crossed(legs)
    road, possible = on_the_way(line, relevant)
    between = tuple(Waypoint("", stop) for stop in ride.stops[1:-1])
    loop = Loop("own", "Your ride", "", False, names, between)
    known = statuses(passes, relevant, ride.day)
    found = Suggestion(loop, names, legs, riding, breaks, between, possible, road)
    return with_banned(found, passes, ride.leave, _last_departure(ride, found)), known


def _closed_places(
    found: Suggestion,
    known: Mapping[str, KnownStatus],
    passes: Mapping[str, Pass],
) -> tuple[Point, ...]:
    """Where the ride is on closed roads. Empty if there are none."""
    banned = {one.name for one in found.banned}
    closed = [
        passes[name].point
        for name in found.passes
        if name in banned or known[name].state == "closed"
    ]
    return ridden_places(_line(found.legs), closed, found.closed_road)


def _line(legs: Iterable[Leg]) -> list[Point]:
    return [point for leg in legs for point in leg.line]


def follow(track: Sequence[Point], router: Router) -> tuple[tuple[Point, ...], float]:
    """Stops that lead along a recorded track, and how many metres of it they still miss.

    Starts with the two ends, and adds a place in the middle of the longest part that was missed.
    """
    check_length(track)
    last = len(track) - 1
    left = MOST_ROUTES

    def way(*stops: Point) -> list[Point]:
        """Empty if there is none."""
        nonlocal left
        left -= 1
        try:
            return _line(router.route(stops))
        except NoRouteError:
            return []

    def helps(before: Point, stop: Point, after: Point) -> bool:
        """The engine moves a stop to the nearest road, which can be too far away, or a dead end."""
        line = way(before, stop, after)
        return any(distance_metres(stop, one) <= FOLLOW_METRES for one in line)

    kept = {0, last}
    missed = 0.0
    open_parts = [(0, last)]
    while open_parts:
        # Breadth first, so that the stops are spread over the whole track if they run out.
        first, end = open_parts.pop(0)
        if left <= 0:
            missed += _length(track[first : end + 1])  # Unknown, so don't say that it fits.
            continue
        line = way(track[first], track[end]) or [track[first]]
        parts = _parts_off(track[first : end + 1], line)
        for a, b in parts:
            quarters = [first + a + (b - a) * i // 4 for i in (2, 1, 3)]
            inside = [i for i in quarters if first < i < end and len(kept) < MAX_STOPS]
            stop = next(
                (i for i in inside if left > 0 and helps(track[first], track[i], track[end])), None
            )
            if stop:
                kept.add(stop)
                open_parts += [(first, stop), (stop, end)]
                break
        else:
            # No stop helps here, such as on a lake or a footpath.
            missed += sum(_length(track[max(first + a - 1, 0) : first + b + 2]) for a, b in parts)
    # Two parts can share the metres between them.
    return tuple(track[i] for i in sorted(kept)), min(missed, _length(track))


def _parts_off(track: Sequence[Point], line: Sequence[Point]) -> list[tuple[int, int]]:
    """The first and last index of what the way misses, the longest first.

    All of it if the way goes elsewhere.
    """
    near = Nearby(line, FOLLOW_METRES)
    parts: list[tuple[int, int]] = []
    began: int | None = None
    for i, point in enumerate([*track, None]):
        if point is not None and near.metres_until(point) is None:
            began = i if began is None else began
        elif began is not None:
            parts.append((began, i - 1))
            began = None
    if parts:
        return sorted(parts, key=lambda ab: -_length(track[ab[0] : ab[1] + 1]))
    of_track = Nearby(track, FOLLOW_METRES)
    goes_elsewhere = any(of_track.metres_until(point) is None for point in line)
    return [(0, len(track) - 1)] if goes_elsewhere else []


def check_length(stops: Sequence[Point]) -> None:
    if _length(stops) > MOST_STRAIGHT_METRES:
        raise TooLongError


def check_total(rides: Iterable[Sequence[Point]]) -> None:
    """Long rides need much memory, and so do many of them at once (QR26)."""
    if sum(_length(stops) for stops in rides) > MOST_TOTAL_METRES:
        raise TooLongError


def _length(line: Sequence[Point]) -> float:
    return sum(distance_metres(a, b) for a, b in pairwise(line))
