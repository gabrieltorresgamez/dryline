"""Brings the map data and the curated loops together for the entrances (web, later MCP)."""

from dataclasses import dataclass
from typing import Protocol

from dryline.core.area import Area
from dryline.core.content import Content, Pass
from dryline.core.planning import Ride, Suggestions, Track, suggest, track
from dryline.core.routing import Router


class OutsideError(Exception):
    """The start is outside the covered area (FR49)."""


class ContentStore(Protocol):
    @property
    def current(self) -> Content: ...

    def refresh(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class _Shown:
    tracks: tuple[Track, ...]
    passes: dict[str, Pass]


class Planner:
    def __init__(
        self, router: Router, area: Area, content: ContentStore, *, show_drafts: bool = False
    ) -> None:
        self.router = router
        self._area = area
        self._content = content
        self._show_drafts = show_drafts
        self._shown = self._calculate()

    def _calculate(self) -> _Shown:
        content = self._content.current
        loops = [loop for loop in content.loops.values() if self._show_drafts or not loop.draft]
        return _Shown(tuple(track(loop, self.router) for loop in loops), content.passes)

    def refresh(self) -> bool:
        """Loads new content, if any. Requests see either all of the old or all of the new."""
        if not self._content.refresh():
            return False
        self._shown = self._calculate()
        return True

    def suggest(self, ride: Ride) -> tuple[Suggestions, dict[str, Pass]]:
        if not self._area.contains(ride.start):
            raise OutsideError
        shown = self._shown
        return suggest(ride, shown.tracks, shown.passes, self.router), shown.passes
