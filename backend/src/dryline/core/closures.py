"""Closed roads from a traffic feed, and which passes and rides they affect (FR21, QR18).

A feed only ever adds closures. A pass that is missing from it is not open.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from itertools import pairwise
from typing import Protocol

from dryline.core.content import KnownStatus, Pass, distance_to_line_metres, status_on
from dryline.core.routing import Point

# The points of the location table are up to 621 m from ours, and the next motorway is 1.3 km away.
PASS_METRES = 700.0
ROUTE_METRES = 150.0
FEDRO = "Data source: Federal Roads Office (FEDRO) Traffic Data Platform (TDP)"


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

    @property
    def checked(self) -> datetime | None:
        """When the feed last answered. None: closures aren't checked."""
        ...


class NoClosures:
    """Without a token for the feed."""

    current: tuple[Closure, ...] = ()
    checked: datetime | None = None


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


def statuses(
    passes: Mapping[str, Pass], closures: Sequence[Closure], day: date
) -> dict[str, KnownStatus]:
    """The feed can only close a pass. Whether it is open comes from the manual status alone."""
    closed = closed_passes(closures, passes)
    found = {}
    for name, one in passes.items():
        state = status_on(one, day)
        if state != "closed" and name in closed:
            found[name] = KnownStatus("closed", FEDRO, closed[name].updated.date())
        elif one.status and state != "unknown":
            found[name] = KnownStatus(state, one.status.source, one.status.date)
        else:
            found[name] = KnownStatus("unknown")
    return found


def on_the_way(
    line: Sequence[Point], closures: Sequence[Closure]
) -> tuple[bool, tuple[Closure, ...]]:
    """Whether the ride uses a closed road, and which closures are only possible on it.

    A stretch is used if two neighbouring places of it are both on the way. Closures at a single
    place, or only at certain hours, may not affect the ride, so the rider has to check them.
    """
    margin = 0.003  # Degrees, more than 220 m. Most closures are far away.
    west, east = min(p.lon for p in line) - margin, max(p.lon for p in line) + margin
    south, north = min(p.lat for p in line) - margin, max(p.lat for p in line) + margin

    def is_near(point: Point) -> bool:
        return (
            west <= point.lon <= east
            and south <= point.lat <= north
            and distance_to_line_metres(point, line) <= ROUTE_METRES
        )

    possible = []
    for closure in closures:
        near = [is_near(point) for point in closure.line]
        if len(near) == 1 and near[0]:
            possible.append(closure)
        elif any(a and b for a, b in pairwise(near)):
            if not closure.is_part_time:
                return True, ()
            possible.append(closure)
    return False, tuple(possible)
