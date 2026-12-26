"""Where a group meets, and what of the ride it may see (FR28, FR35)."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import groupby, pairwise

from dryline.core.content import distance_metres
from dryline.core.near import Nearby
from dryline.core.places import Station
from dryline.core.routing import Leg, Point

PROPOSED = 3
PRIVATE_METRES = 2000.0
APART_METRES = 3000.0
STATION_METRES = 100.0


class TooCloseError(Exception):
    """The meeting point or the public end is a private place."""


class NothingLeftError(Exception):
    """Without the private stops, there is no ride."""


@dataclass(frozen=True, slots=True)
class Stop:
    """Public stops come from a published loop. All others can show where the rider lives."""

    point: Point
    is_public: bool


@dataclass(frozen=True, slots=True)
class MeetingPoint:
    station: Station
    metres_from_start: float

    @property
    def is_close(self) -> bool:
        return self.metres_from_start < PRIVATE_METRES


def propose(
    legs: Sequence[Leg], stations: Sequence[Station], start: Point
) -> tuple[MeetingPoint, ...]:
    """The first three along the ride, a few kilometres apart. Close ones only as a last resort."""
    near = Nearby([point for leg in legs for point in leg.line], STATION_METRES)
    on_way = sorted(
        (
            (metres, MeetingPoint(station, distance_metres(station.point, start)))
            for station in stations
            if (metres := near.metres_until(station.point)) is not None
        ),
        key=lambda pair: (pair[1].is_close, pair[0]),
    )
    chosen: list[MeetingPoint] = []
    for apart in (APART_METRES, 0.0):
        for _, one in on_way:
            others = [distance_metres(one.station.point, c.station.point) for c in chosen]
            if len(chosen) < PROPOSED and one not in chosen and min(others, default=1e9) >= apart:
                chosen.append(one)
    return tuple(sorted(chosen, key=lambda one: one.is_close))


def shared_stops(
    legs: Sequence[Leg],
    stops: Sequence[Stop],
    meeting: Point,
    end: Point | None,
    also_private: Sequence[Point] = (),
) -> tuple[Point, ...]:
    """The stops of the ride that others see. Leg number i starts at stop number i.

    It starts at the meeting point, and ends there too unless an end is given. The rider's own
    start is the first stop, and is always left out. So are their own stops on the way from it
    to the meeting point, on the way home from there, and anywhere near a private place. The
    rider can have more of those, such as the ends of a recorded track.
    """
    start = stops[0].point
    private = [start, stops[-1].point, *also_private]
    seen_ends = [meeting] if end is None else [meeting, end]
    if any(distance_metres(p, seen) < STATION_METRES for p in private for seen in seen_ends):
        raise TooCloseError
    way = [point for leg in legs for point in leg.line]
    until = _metres_until(way, meeting)
    # What comes after the public end leads to the private one.
    ends = math.inf if end is None else _length(way) - _metres_until(way[::-1], end)
    ridden = 0.0
    before: list[Stop] = []
    after: list[Stop] = []
    # The last stop is the start again, or the private end of a ride from A to B.
    for leg, stop in zip(legs[:-1], stops[1:-1], strict=True):
        ridden += _length(leg.line)
        if ridden <= until:
            before.append(stop)
        elif ridden <= ends:
            after.append(stop)

    home = max(PRIVATE_METRES, distance_metres(start, meeting))
    if end is None:
        while after and not after[-1].is_public and distance_metres(after[-1].point, start) < home:
            after.pop()
    # A published loop is ridden as a whole, wherever the group joins it.
    kept = after if end else [*after, *(stop for stop in before if stop.is_public)]
    seen = tuple(
        stop.point
        for stop in kept
        if stop.is_public or all(distance_metres(stop.point, p) >= PRIVATE_METRES for p in private)
    )
    if not seen and end is None:
        raise NothingLeftError
    # The place where a loop is joined comes twice in a row once the loop is turned.
    return tuple(point for point, _ in groupby((meeting, *seen, end or meeting)))


def _length(line: Sequence[Point]) -> float:
    return sum(distance_metres(a, b) for a, b in pairwise(line))


def _metres_until(way: Sequence[Point], place: Point) -> float:
    """Until it first comes about as near as it gets, because the way home is often the same."""
    away = [distance_metres(point, place) for point in way]
    near = min(away) + STATION_METRES
    first = next(i for i, metres in enumerate(away) if metres <= near)
    return _length(way[: first + 1])
