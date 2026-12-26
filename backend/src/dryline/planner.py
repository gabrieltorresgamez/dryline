"""Brings the map data and the curated loops together for the entrances (web, later MCP)."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Protocol

from dryline.core.area import Area
from dryline.core.closures import Closure, Closures, during, statuses
from dryline.core.content import Content, KnownStatus, Pass
from dryline.core.generating import generate
from dryline.core.judging import Assessment, Height, Spot, best_departure, spots
from dryline.core.meeting import MeetingPoint, Stop, propose, shared_stops
from dryline.core.own import OwnRide, follow, own_ride
from dryline.core.places import Station, spread
from dryline.core.planning import Ride, Suggestion, Suggestions, Track, suggest, track
from dryline.core.routing import Leg, Point, Router
from dryline.core.weather import Forecasts

FORECAST_REACH = timedelta(days=5)  # The model ends at most 120 hours from now.
HOUR = timedelta(hours=1)
STOPS_KM = 8  # Generated loops choose from one fuel station in each square of this size.


class OutsideError(Exception):
    """A place is outside the covered area (FR49)."""


class ContentStore(Protocol):
    @property
    def current(self) -> Content: ...

    def refresh(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class _Shown:
    content: Content
    tracks: tuple[Track, ...]


@dataclass(frozen=True, slots=True)
class Found:
    """What fits, without the weather, and where each ride needs a forecast."""

    suggestions: Suggestions
    places: tuple[tuple[Spot, ...], ...]  # One for each fitting suggestion
    passes: dict[str, Pass]
    statuses: dict[str, KnownStatus]
    closures_checked: datetime | None


@dataclass(frozen=True, slots=True)
class Ranked:
    """What fits, the best first, each with its weather at the best departure."""

    fitting: tuple[tuple[Suggestion, Assessment], ...]
    others: Suggestions
    passes: dict[str, Pass]
    statuses: dict[str, KnownStatus]
    end: datetime  # Of the forecast (FR44)
    closures_checked: datetime | None


class Planner:
    def __init__(
        self,
        router: Router,
        area: Area,
        content: ContentStore,
        forecasts: Forecasts,
        height: Height,
        closures: Closures,
        stations: Sequence[Station] = (),
        *,
        show_drafts: bool = False,
    ) -> None:
        self.router = router
        self._area = area
        self._forecasts = forecasts
        self._height = height
        self._closures = closures
        self._stations = stations
        self._road_places = spread(stations, STOPS_KM)
        self._content = content
        self._show_drafts = show_drafts
        self._shown = self._calculate()

    def _calculate(self) -> _Shown:
        content = self._content.current
        loops = [loop for loop in content.loops.values() if self._show_drafts or not loop.draft]
        tracks = tuple(track(loop, content.passes, self.router) for loop in loops)
        return _Shown(content, tracks)

    def refresh(self) -> bool:
        """Loads new content, if any. Requests see either all of the old or all of the new."""
        try:
            self._content.refresh()
        finally:
            # Compared with what is shown, so that a failed calculation is tried again.
            changed = self._content.current is not self._shown.content
            if changed:
                self._shown = self._calculate()
        return changed

    def find(self, ride: Ride, leave: datetime) -> Found:
        """Curated loops. Needs only the map data, so it never waits for the network."""
        self._check_area([ride.start])
        shown = self._shown
        passes = shown.content.passes
        checked, closures, known = self._closed(passes, ride, leave)
        found = suggest(ride, shown.tracks, passes, known, closures, self.router)
        places = tuple(spots(one.legs, self._height) for one in found.fitting)
        return Found(found, places, passes, known, checked)

    def generate(self, ride: Ride, leave: datetime, *, is_hurried: bool = False) -> Found:
        """Loops made for this ride (FR2). Takes longer than the curated ones."""
        self._check_area([ride.start])
        passes = self._shown.content.passes
        checked, closures, known = self._closed(passes, ride, leave)
        found = generate(
            ride,
            passes,
            known,
            closures,
            self._road_places,
            self.router,
            self._height,
            is_hurried=is_hurried,
        )
        places = tuple(spots(one.legs, self._height) for one in found.fitting)
        return Found(found, places, passes, known, checked)

    def _closed(
        self, passes: dict[str, Pass], ride: Ride, leave: datetime
    ) -> tuple[datetime | None, tuple[Closure, ...], dict[str, KnownStatus]]:
        checked = self._closures.checked  # First, so that it isn't newer than what is used.
        closures = during(self._closures.current, leave, leave + ride.window)
        return checked, closures, statuses(passes, closures, ride.day)

    def own(self, ride: OwnRide) -> Found:
        """One ride with the rider's own stops."""
        self._check_area(ride.stops)
        passes = self._shown.content.passes
        checked = self._closures.checked
        one, known = own_ride(ride, passes, self._closures.current, self.router)
        only = Suggestions((one,), (), (), ())
        return Found(only, (spots(one.legs, self._height),), passes, known, checked)

    def follow(self, track: Sequence[Point]) -> tuple[tuple[Point, ...], float]:
        self._check_area(track)
        return follow(track, self.router)

    def _legs(self, ride: OwnRide) -> tuple[Leg, ...]:
        """The same way as the rider sees, around closed roads."""
        passes = self._shown.content.passes
        return own_ride(ride, passes, self._closures.current, self.router)[0].legs

    def meeting_points(self, ride: OwnRide) -> tuple[MeetingPoint, ...]:
        self._check_area(ride.stops)
        return propose(self._legs(ride), self._stations, ride.stops[0])

    def shared(
        self,
        ride: OwnRide,
        stops: Sequence[Stop],
        meeting: Point,
        end: Point | None,
        also_private: Sequence[Point],
    ) -> tuple[tuple[Point, ...], timedelta]:
        """The stops that others see, and the riding time from the start to the meeting point."""
        self._check_area([*ride.stops, meeting, *([end] if end else [])])
        seen = shared_stops(self._legs(ride), stops, meeting, end, also_private)
        (there,) = self._legs(replace(ride, stops=(ride.stops[0], meeting)))
        return seen, timedelta(seconds=there.seconds)

    def _check_area(self, points: Sequence[Point]) -> None:
        if not all(self._area.contains(point) for point in points):
            raise OutsideError

    def rank(self, found: Found, leave: datetime, back: datetime, now: datetime) -> Ranked:
        """Can wait for forecasts for some seconds. The times need a time zone."""
        fitting = found.suggestions.fitting
        cells = {spot.cell for its in found.places for spot in its}
        too_early = leave - now > FORECAST_REACH
        forecasts = {} if too_early or not cells else self._forecasts.get(cells)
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
        assessed = [
            (one, best_departure(its, leave, back, one.riding, one.breaks, forecasts, now, end))
            for one, its in zip(fitting, found.places, strict=True)
        ]
        # Equal weather keeps their order: the longest or the best first.
        assessed.sort(key=lambda pair: pair[1].rank)
        return Ranked(
            tuple(assessed),
            found.suggestions,
            found.passes,
            found.statuses,
            end,
            found.closures_checked,
        )
