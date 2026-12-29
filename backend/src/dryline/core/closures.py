"""Closed roads from a traffic feed, and which passes and rides they affect (FR21, QR18).

A feed only ever adds closures. A pass that is missing from it is not open.
"""

import math
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from itertools import pairwise
from typing import Literal, Protocol

from dryline.core.bans import Ban
from dryline.core.content import (
    KnownStatus,
    Pass,
    distance_metres,
    distance_to_line_metres,
    metres_if_near,
    parts_of,
    status_on,
)
from dryline.core.routing import Point

# Most passes in FEDRO's location table are closer to ours, and the next motorway is 1.3 km away.
# Passes that are farther away in the table have their own distance.
PASS_METRES = 700.0
ROUTE_METRES = 150.0
MAX_DETOUR = 5  # Even a winding pass road is shorter than this many times the straight line.
NEARBY_METRES = PASS_METRES  # Too far to be sure, but near enough to warn.
SAME_METRES = 1000.0
FASTEST = 25.0  # Metres per second in a straight line. No way to a place is quicker.
FEDRO = "Data source: Federal Roads Office (FEDRO) Traffic Data Platform (TDP)"


@dataclass(frozen=True, slots=True)
class Closure:
    """A road that is closed for everyone, in at least one direction."""

    line: tuple[Point, ...]  # Known places along the closed road, in order. At least one.
    starts: datetime
    ends: datetime | None  # None: until further notice
    updated: datetime
    is_part_time: bool = False  # Only at night or by day, but the feed doesn't say when.
    is_winter: bool = False


type DisruptionKind = Literal["works", "jam", "hazard"]


@dataclass(frozen=True, slots=True)
class Disruption(Closure):
    """In the same way as a closure, but the road stays open (FR23)."""

    kind: DisruptionKind = "works"


class Closures(Protocol):
    @property
    def disruptions(self) -> tuple[Disruption, ...]: ...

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
    disruptions: tuple[Disruption, ...] = ()
    checked: datetime | None = None


def during[Reported: Closure](
    closures: Sequence[Reported], leave: datetime, back: datetime
) -> tuple[Reported, ...]:
    return tuple(
        one for one in closures if one.starts <= back and (one.ends is None or one.ends >= leave)
    )


def closed_passes(closures: Sequence[Closure], passes: Mapping[str, Pass]) -> dict[str, Closure]:
    """By id of the pass. Part-time closures count too, because the hours aren't known."""
    return {
        name: closure
        for closure in closures
        for name, one in passes.items()
        if distance_to_line_metres(one.point, closure.line) <= (one.closure_metres or PASS_METRES)
    }


def as_if_open(
    passes: Mapping[str, Pass], closures: Sequence[Closure], day: date
) -> tuple[dict[str, Pass], tuple[Closure, ...]]:
    """To plan ahead (FR21): without the closed passes and their winter closures. Other closed
    roads stay. Only for the way. The answer still has to say what is closed.
    """
    return {
        name: replace(one, status=None) if status_on(one, day) == "closed" else one
        for name, one in passes.items()
    }, tuple(one for one in closures if not (one.is_winter and closed_passes([one], passes)))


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
            found[name] = KnownStatus(state, one.status.source, one.status.date, one.status.expires)
        else:
            found[name] = KnownStatus("unknown")
    return found


def by_ban(ban: Ban) -> KnownStatus:
    return KnownStatus("closed", ban.source, ban.date, ban=ban)


def with_bans(
    known: Mapping[str, KnownStatus],
    passes: Mapping[str, Pass],
    start: Point,
    leave: datetime,
    back: datetime,
    *,
    also_closed: bool = False,
) -> dict[str, KnownStatus]:
    """Also closed: the passes with a ban at any time when a ride from there can cross them (FR61).

    Before the ride is known, only the quickest way there is. A pass that is closed anyway keeps
    its own reason, unless that one doesn't count.
    """
    found = dict(known)
    for name, one in passes.items():
        if one.ban and (also_closed or known[name].state != "closed"):
            there = timedelta(seconds=distance_metres(start, one.point) / FASTEST)
            if one.ban.touches(leave + there, max(back, leave + there)):
                found[name] = by_ban(one.ban)
    return found


def on_the_way(
    line: Sequence[Point], closures: Sequence[Closure]
) -> tuple[Closure | None, tuple[Closure, ...]]:
    """The first closed road that the ride uses, and all other closures on it or near it.

    A stretch is used if two neighbouring places of it are both on the way, shortly after each
    other. Otherwise the ride may reach the two ends on other roads. Any other closure with
    a place nearby may not affect the ride, so the rider has to check it.
    """
    closed = None
    possible = []
    for closure, metres in _with_metres(line, closures):
        is_used = _is_used(line, closure, metres)
        if is_used and not closure.is_part_time and not closed:
            closed = closure
        else:
            possible.append(closure)
    return closed, tuple(possible)


def disruptions_on(
    line: Sequence[Point], disruptions: Sequence[Disruption]
) -> tuple[tuple[Disruption, float], ...]:
    """Those on the ride, in riding order, with the metres from the start.

    Only a place that is reported alone may be on a road that the ride just crosses.
    """
    found = [
        (one, metres_until(line, one))
        for one, metres in _with_metres(line, disruptions)
        if _is_used(line, one, metres) or (len(metres) == 1 and metres[0] <= ROUTE_METRES)
    ]
    kept: list[tuple[Disruption, float]] = []
    # The feed often describes the same roadworks in several parts.
    for one, at in sorted(found, key=lambda pair: (pair[0].kind, pair[1], pair[0].is_part_time)):
        if not kept or kept[-1][0].kind != one.kind or at - kept[-1][1] > SAME_METRES:
            kept.append((one, at))
    return tuple(sorted(kept, key=lambda pair: pair[1]))


def _with_metres[Reported: Closure](
    line: Sequence[Point], closures: Iterable[Reported]
) -> Iterator[tuple[Reported, list[float]]]:
    """How far each of their places is from the ride. Only closures with a place near it.

    Farther than NEARBY_METRES, the distance can be too large.
    """
    parts = parts_of(line)
    for closure in closures:
        metres = [metres_if_near(point, parts) for point in closure.line]
        if min(metres) <= NEARBY_METRES:
            yield closure, metres


def _is_used(line: Sequence[Point], closure: Closure, metres: Sequence[float]) -> bool:
    return any(
        max(metres[i : i + 2]) <= ROUTE_METRES and _is_ridden(a, b, line)
        for i, (a, b) in enumerate(pairwise(closure.line))
    )


def ridden_places(
    line: Sequence[Point], passes: Iterable[Point], road: Closure | None
) -> tuple[Point, ...]:
    """Where the ride crosses these passes and uses this closed road, so a better way avoids that.

    Not the places of the passes and closures themselves: an old road can run beside the main one.
    """
    places = [*passes]
    if road:
        places += [one for one in road.line if distance_to_line_metres(one, line) <= ROUTE_METRES]
    return tuple(
        # Flat, because the exact distance is slow and doesn't matter here.
        min(line, key=lambda one: math.hypot((one.lon - place.lon) * 0.68, one.lat - place.lat))
        for place in places
    )


def _is_ridden(a: Point, b: Point, line: Sequence[Point]) -> bool:
    """Whether the ride gets from one place to the other without a long way around."""
    at_a, at_b = passings(a, line), passings(b, line)
    shortest = min(abs(x - y) for x in at_a for y in at_b)
    return shortest <= MAX_DETOUR * distance_metres(a, b) + 1000.0


def passings(point: Point, line: Sequence[Point], most: float = ROUTE_METRES) -> list[float]:
    """How far along the ride it comes past this place, every time. Needs one that is near."""
    found = []
    ridden = 0.0
    for a, b in pairwise(line):
        away = distance_to_line_metres(point, (a, b))
        if away <= most:
            found.append(ridden + math.sqrt(max(0.0, distance_metres(a, point) ** 2 - away**2)))
        ridden += distance_metres(a, b)
    return found


def metres_along(
    line: Sequence[Point], places: Iterable[Point], most: float = ROUTE_METRES
) -> float:
    """How far along the ride it first comes past one of these places. Needs one that is near."""
    return min(at for place in places for at in passings(place, line, most))


def metres_until(line: Sequence[Point], closure: Closure) -> float:
    """How far along the ride the closure is, at the point of the ride that is nearest to it."""
    nearest = min(
        range(len(line)), key=lambda i: min(distance_metres(line[i], p) for p in closure.line)
    )
    return sum(distance_metres(a, b) for a, b in pairwise(line[: nearest + 1]))
