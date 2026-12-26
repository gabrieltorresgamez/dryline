"""Rides that the rider makes: from changed waypoints, or from a GPX file (FR4, FR25)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import pairwise

from dryline.core.closures import ROUTE_METRES, Closure, during, on_the_way, statuses
from dryline.core.content import (
    KnownStatus,
    Loop,
    Pass,
    Waypoint,
    distance_metres,
    distance_to_line_metres,
    passes_on,
)
from dryline.core.near import Nearby
from dryline.core.planning import Suggestion, default_breaks
from dryline.core.routing import Leg, NoRouteError, Point, Router

MAX_STOPS = 50
FOLLOW_METRES = 100.0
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


def own_ride(
    ride: OwnRide,
    passes: Mapping[str, Pass],
    closures: Sequence[Closure],
    router: Router,
) -> tuple[Suggestion, dict[str, KnownStatus]]:
    """Goes around closed roads and passes if it can. Otherwise the answer names them (FR21)."""
    first = found = _described(ride, router.route(ride.stops), passes, closures)
    avoid: list[Point] = []
    for _ in range(WAYS_AROUND):
        closed = _closed_places(*found, passes, closures)
        if not closed:
            return found
        avoid += closed
        try:
            found = _described(ride, router.route(ride.stops, avoid), passes, closures)
        except NoRouteError:
            return first
    return first if _closed_places(*found, passes, closures) else found


def _described(
    ride: OwnRide,
    legs: tuple[Leg, ...],
    passes: Mapping[str, Pass],
    closures: Sequence[Closure],
) -> tuple[Suggestion, dict[str, KnownStatus]]:
    riding = timedelta(seconds=sum(leg.seconds for leg in legs))
    breaks = default_breaks(riding) if ride.breaks is None else ride.breaks
    relevant = during(closures, ride.leave, max(ride.back, ride.leave + riding + breaks))
    line = _line(legs)
    crossed = passes_on(line, passes)
    road, possible = on_the_way(line, relevant)
    between = tuple(Waypoint("", stop) for stop in ride.stops[1:-1])
    loop = Loop("own", "Your ride", "", False, crossed, between)
    known = statuses(passes, relevant, ride.day)
    return Suggestion(loop, crossed, legs, riding, breaks, between, possible, road), known


def _closed_places(
    found: Suggestion,
    known: Mapping[str, KnownStatus],
    passes: Mapping[str, Pass],
    closures: Sequence[Closure],
) -> tuple[Point, ...]:
    """Where the ride is on closed roads, which a better way avoids. Empty if there are none.

    Not the places of the closures themselves: an old road can run beside the main one.
    """
    way = _line(found.legs)
    places = [passes[name].point for name in found.passes if known[name].state == "closed"]
    if found.closed_road:
        line = found.closed_road.line
        places += [one for one in line if distance_to_line_metres(one, way) <= ROUTE_METRES]
    return tuple(min(way, key=lambda point: distance_metres(point, place)) for place in places)


def _line(legs: Sequence[Leg]) -> list[Point]:
    return [point for leg in legs for point in leg.line]


def follow(track: Sequence[Point], router: Router) -> tuple[tuple[Point, ...], float]:
    """Stops that lead along a recorded track, and how many metres of it they still miss.

    Starts with the two ends, and adds a place in the middle of the longest part that was missed.
    """
    last = len(track) - 1
    kept = {0, last}
    missed = 0.0
    open_parts = [(0, last)]
    while open_parts:
        # Breadth first, so that the stops are spread over the whole track if they run out.
        first, end = open_parts.pop(0)
        try:
            line = _line(router.route((track[first], track[end])))
        except NoRouteError:
            line = [track[first]]
        parts = _parts_off(track[first : end + 1], line)
        for a, b in parts:
            quarters = [first + a + (b - a) * i // 4 for i in (2, 1, 3)]
            inside = [i for i in quarters if first < i < end]
            stop = next(
                (i for i in inside if _helps(track[first], track[i], track[end], router)), None
            )
            if stop and len(kept) < MAX_STOPS:
                kept.add(stop)
                open_parts += [(first, stop), (stop, end)]
                break
        else:
            # No stop helps here, such as on a lake or a footpath.
            missed += sum(_length(track[max(first + a - 1, 0) : first + b + 2]) for a, b in parts)
    # Two parts can share the metres between them.
    return tuple(track[i] for i in sorted(kept)), min(missed, _length(track))


def _helps(before: Point, stop: Point, after: Point, router: Router) -> bool:
    """The engine moves a stop to the nearest road, which can be too far away, or a dead end."""
    try:
        line = _line(router.route((before, stop, after)))
    except NoRouteError:
        return False
    return min(distance_metres(stop, one) for one in line) <= FOLLOW_METRES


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


def _length(line: Sequence[Point]) -> float:
    return sum(distance_metres(a, b) for a, b in pairwise(line))
