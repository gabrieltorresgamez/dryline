"""Brings the map data and the curated loops together for the entrances (web, later MCP)."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from dryline.core.area import Area
from dryline.core.content import Content, Pass
from dryline.core.judging import Assessment, Height, best_departure, spots
from dryline.core.planning import Ride, Suggestion, Suggestions, Track, suggest, track
from dryline.core.routing import Router
from dryline.core.weather import Forecasts

FORECAST_REACH = timedelta(days=5)  # The model ends after 120 hours.


class OutsideError(Exception):
    """The start is outside the covered area (FR49)."""


class ContentStore(Protocol):
    @property
    def current(self) -> Content: ...

    def refresh(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class _Shown:
    content: Content
    tracks: tuple[Track, ...]


@dataclass(frozen=True, slots=True)
class Ranked:
    """What fits, the best first, each with its weather at the best departure."""

    fitting: tuple[tuple[Suggestion, Assessment], ...]
    others: Suggestions
    passes: dict[str, Pass]
    is_beyond_forecast: bool  # At least the end of the time window (FR44)


class Planner:
    def __init__(
        self,
        router: Router,
        area: Area,
        content: ContentStore,
        forecasts: Forecasts,
        height: Height,
        *,
        show_drafts: bool = False,
    ) -> None:
        self.router = router
        self._area = area
        self._forecasts = forecasts
        self._height = height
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

    def suggest(self, ride: Ride, leave: datetime, now: datetime) -> Ranked:
        """Ride.window starts at leave. Both times need a time zone."""
        if not self._area.contains(ride.start):
            raise OutsideError
        shown = self._shown
        found = suggest(ride, shown.tracks, shown.content.passes, self.router)
        places = [spots(one.legs, self._height) for one in found.fitting]
        cells = {spot.cell for ride_places in places for spot in ride_places}
        too_early = leave - now > FORECAST_REACH
        forecasts = {} if too_early or not cells else self._forecasts.get(cells)
        back = leave + ride.window
        assessed = [
            (
                one,
                best_departure(its, leave, back, one.riding, one.breaks, forecasts, now),
            )
            for one, its in zip(found.fitting, places, strict=True)
        ]
        # They are already sorted by riding, which stays the order between equal weather.
        assessed.sort(key=lambda pair: pair[1].rank)
        beyond = back - now > FORECAST_REACH
        return Ranked(tuple(assessed), found, shown.content.passes, beyond)
