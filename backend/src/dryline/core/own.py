"""Rides that the rider makes: from changed waypoints, or from a GPX file (FR4, FR25)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import pairwise

from dryline.core.closures import Closure, during, on_the_way, statuses
from dryline.core.content import KnownStatus, Loop, Pass, Waypoint, distance_metres, passes_on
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
    """What a better way has to avoid. Empty if nothing on this one is closed."""
    way = _line(found.legs)
    # Where the ride crosses the pass, because an old road can run beside the main one.
    places = [
        min(way, key=lambda point: distance_metres(point, top))
        for top in (passes[name].point for name in found.passes if known[name].state == "closed")
    ]
    if found.closed_road:
        near = Nearby(way, FOLLOW_METRES)
        line = found.closed_road.line
        places.extend(point for point in line if near.metres_until(point) is not None)
    return tuple(places)


def _line(legs: Sequence[Leg]) -> list[Point]:
    return [point for leg in legs for point in leg.line]


def follow(track: Sequence[Point], router: Router) -> tuple[tuple[Point, ...], float]:
    """Stops that lead along a recorded track, and how many metres of it they still miss.

    Starts with the two ends, and adds a place in the middle of the longest part that was missed.
    """
    last = len(track) - 1
    kept = {0, last}
    missed: dict[tuple[int, int], float] = {}
    open_parts = [(0, last)]
    while open_parts:
        # Breadth first, so that the stops are spread over the whole track if they run out.
        first, end = open_parts.pop(0)
        part = track[first : end + 1]
        try:
            line = _line(router.route((track[first], track[end])))
        except NoRouteError:
            line = [track[first]]
        off = _longest_part_off(part, line)
        if off is None:
            continue
        middle = first + (off[0] + off[1]) // 2
        if len(kept) >= MAX_STOPS or middle in (first, end):
            missed[first, end] = _length(part[max(off[0] - 1, 0) : off[1] + 2])
            continue
        kept.add(middle)
        open_parts += [(first, middle), (middle, end)]
    return tuple(track[i] for i in sorted(kept)), sum(missed.values())


def _longest_part_off(track: Sequence[Point], line: Sequence[Point]) -> tuple[int, int] | None:
    """The first and last index of what the way misses. All of it if the way goes elsewhere."""
    near = Nearby(line, FOLLOW_METRES)
    longest: tuple[int, int] | None = None
    began: int | None = None
    for i, point in enumerate([*track, None]):
        if point is not None and near.metres_until(point) is None:
            began = i if began is None else began
        elif began is not None:
            if longest is None or i - 1 - began > longest[1] - longest[0]:
                longest = began, i - 1
            began = None
    if longest:
        return longest
    of_track = Nearby(track, FOLLOW_METRES)
    goes_elsewhere = any(of_track.metres_until(point) is None for point in line)
    return (0, len(track) - 1) if goes_elsewhere else None


def _length(line: Sequence[Point]) -> float:
    return sum(distance_metres(a, b) for a, b in pairwise(line))
