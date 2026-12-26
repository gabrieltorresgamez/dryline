"""Which curated loops fit the rider's day (FR1, FR3)."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from dryline.core.content import Loop, Pass, passes_on, status_on
from dryline.core.routing import Leg, NoRouteError, Point, Router

DEFAULT_BREAK = timedelta(minutes=15)
RIDING_PER_BREAK = timedelta(minutes=90)
ENTRIES_TRIED = 3


@dataclass(frozen=True, slots=True)
class Ride:
    """What the rider entered. Without breaks, the default applies."""

    start: Point
    day: date
    window: timedelta
    max_riding: timedelta
    breaks: timedelta | None = None


@dataclass(frozen=True, slots=True)
class Track:
    """A loop with its calculated way. Leg number i starts at waypoint number i."""

    loop: Loop
    passes: tuple[str, ...]
    legs: tuple[Leg, ...]


@dataclass(frozen=True, slots=True)
class Suggestion:
    """A loop from the rider's start and back. The first and last leg lead there and home.

    Passes are the ids of all known ones on the whole ride, also on the way there and home.
    """

    loop: Loop
    passes: tuple[str, ...]
    legs: tuple[Leg, ...]
    riding: timedelta
    breaks: timedelta


@dataclass(frozen=True, slots=True)
class Suggestions:
    fitting: tuple[Suggestion, ...]
    too_long: tuple[Suggestion, ...]
    closed: tuple[Loop, ...]


def track(loop: Loop, passes: dict[str, Pass], router: Router) -> Track:
    stops = [waypoint.point for waypoint in loop.waypoints]
    legs = router.route([*stops, stops[0]])
    return Track(loop, _with_passes_on(legs, loop.passes, passes), legs)


def default_breaks(riding: timedelta) -> timedelta:
    """A quarter of an hour for every full hour and a half of riding."""
    return riding // RIDING_PER_BREAK * DEFAULT_BREAK


def suggest(
    ride: Ride, tracks: Sequence[Track], passes: dict[str, Pass], router: Router
) -> Suggestions:
    """Raises NoRouteError if no road leads from the start to any loop."""
    fitting: list[Suggestion] = []
    too_long: list[Suggestion] = []
    closed: list[Loop] = []
    unreachable = 0

    def is_closed(name: str) -> bool:
        return status_on(passes[name], ride.day) == "closed"

    for candidate in tracks:
        loop = candidate.loop
        if any(is_closed(name) for name in candidate.passes):
            closed.append(loop)
            continue
        options = _ways_there_and_back(ride.start, candidate, router)
        if not options:
            unreachable += 1
            continue
        for option in options:
            there, around, back = option
            crossed = _with_passes_on((there, back), candidate.passes, passes)
            if not any(is_closed(name) for name in crossed):
                break
        else:
            closed.append(loop)
            continue
        legs = (there, *around, back)
        riding = timedelta(seconds=sum(leg.seconds for leg in legs))
        breaks = default_breaks(riding) if ride.breaks is None else ride.breaks
        fits = riding <= ride.max_riding and riding + breaks <= ride.window
        (fitting if fits else too_long).append(Suggestion(loop, crossed, legs, riding, breaks))
    if unreachable and unreachable == len(tracks) - len(closed):
        raise NoRouteError("no road from the start to any loop")
    return Suggestions(
        # The longest first, because it uses the day best. Weather will rank them later.
        tuple(sorted(fitting, key=lambda s: s.riding, reverse=True)),
        tuple(sorted(too_long, key=lambda s: s.riding)),
        tuple(closed),
    )


def _with_passes_on(
    legs: Sequence[Leg], named: tuple[str, ...], passes: dict[str, Pass]
) -> tuple[str, ...]:
    """The named passes first, then any others that the legs cross."""
    crossed = (name for leg in legs for name in passes_on(leg.line, passes))
    return tuple(dict.fromkeys((*named, *crossed)))


def _ways_there_and_back(
    start: Point, candidate: Track, router: Router
) -> list[tuple[Leg, tuple[Leg, ...], Leg]]:
    """The way there, the loop from where it is joined, and the way home. The quickest first."""
    waypoints = [waypoint.point for waypoint in candidate.loop.waypoints]
    # shortcut: six routes per loop, limit it to nearby loops once there are more than about 30.
    nearest = sorted(range(len(waypoints)), key=lambda i: _distance(start, waypoints[i]))
    options = []
    for i in nearest[:ENTRIES_TRIED]:
        try:
            (there,) = router.route([start, waypoints[i]])
            (back,) = router.route([waypoints[i], start])
        except NoRouteError:
            continue
        options.append((there, (*candidate.legs[i:], *candidate.legs[:i]), back))
    return sorted(options, key=lambda option: option[0].seconds + option[2].seconds)


def _distance(a: Point, b: Point) -> float:
    """Straight line in degrees of latitude, good enough to compare."""
    return math.hypot((a.lon - b.lon) * math.cos(math.radians(a.lat)), a.lat - b.lat)
