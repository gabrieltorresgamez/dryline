"""Closed roads from a traffic feed, and which passes and rides they affect (FR21, QR18).

A feed only ever adds closures. A pass that is missing from it is not open.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import pairwise
from typing import Protocol

from dryline.core.content import Pass, distance_to_line_metres
from dryline.core.routing import Point

# The points of the location table are up to 621 m from ours, and the next motorway is 1.3 km away.
PASS_METRES = 700.0
ROUTE_METRES = 150.0


@dataclass(frozen=True, slots=True)
class Closure:
    """A road that is closed for everyone, in at least one direction."""

    line: tuple[Point, ...]  # Known places along the closed road, in order. At least one.
    starts: datetime
    ends: datetime | None  # None: until further notice
    updated: datetime
    is_part_time: bool = False  # Only at night or by day, but the feed doesn't say when.


class Closures(Protocol):
    @property
    def current(self) -> tuple[Closure, ...]:
        """Never waits, and never raises. Empty if the feed is off or was never loaded."""
        ...


def during(closures: Sequence[Closure], leave: datetime, back: datetime) -> tuple[Closure, ...]:
    return tuple(
        one for one in closures if one.starts <= back and (one.ends is None or one.ends >= leave)
    )


def closed_passes(closures: Sequence[Closure], passes: Mapping[str, Pass]) -> dict[str, Closure]:
    """By id of the pass. Part-time closures count too, because the hours aren't known."""
    return {
        name: closure
        for closure in closures
        for name, one in passes.items()
        if distance_to_line_metres(one.point, closure.line) <= PASS_METRES
    }


def closure_on(line: Sequence[Point], closures: Sequence[Closure]) -> Closure | None:
    """A closed stretch that the ride uses: two neighbouring places of it are both on the way."""
    for closure in closures:
        near = [distance_to_line_metres(point, line) <= ROUTE_METRES for point in closure.line]
        if any(a and b for a, b in pairwise(near)):
            return closure
    return None
