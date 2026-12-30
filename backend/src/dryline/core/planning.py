"""Which curated loops fit the rider's day (FR1, FR3)."""

import math
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from dryline.core.bans import Ban
from dryline.core.closures import FASTEST, Closure, on_the_way
from dryline.core.content import KnownStatus, Loop, Pass, Waypoint, distance_metres, passes_on
from dryline.core.routing import Leg, NoRouteError, Point, Router
from dryline.core.squares import out_metres, squares

DEFAULT_BREAK = timedelta(minutes=15)
RIDING_PER_BREAK = timedelta(minutes=90)
ENTRIES_TRIED = 3
FAR_TOO_LONG = 1.15  # Of the maximum. Joining the loop elsewhere never saved that much.
# Times the loop. From 391 places all over Switzerland, joining it elsewhere never made such a loop
# fit. With motorways it can.
FAR_TOO_FAR = 1.5


@dataclass(frozen=True, slots=True)
class Ride:
    """What the rider entered. Without breaks, the default applies."""

    start: Point
    day: date
    window: timedelta
    max_riding: timedelta
    breaks: timedelta | None = None
    include_unknown: bool = False  # Also loops over passes without a current status (FR22)
    end: Point | None = None  # None: back to the start (FR5)
    include_closed: bool = False  # To plan ahead, also over closed and unknown passes (FR21)
    chosen: tuple[str, ...] = ()  # Passes that a round trip must include, in any order (FR62)


@dataclass(frozen=True, slots=True)
class Track:
    """A loop with its calculated way. Leg number i starts at waypoint number i."""

    loop: Loop
    passes: tuple[str, ...]
    legs: tuple[Leg, ...]


@dataclass(frozen=True, slots=True)
class ClosedPlace:
    name: str | None  # Of the pass. None: another road
    metres: float
    ban: Ban | None = None  # It is only closed at certain times (FR61).


@dataclass(frozen=True, slots=True)
class Banned:
    """A pass that the ride crosses during its ban (FR61)."""

    name: str  # Its id
    arrival: datetime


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
    stops: tuple[Waypoint, ...]  # In order, without the start and the end.
    possible_closures: tuple[Closure, ...] = ()  # The rider has to check them.
    closed_road: Closure | None = None  # Only on the rider's own rides.
    dead_end_metres: float = 0.0  # On the same road out and back, one way (FR2, FR14)
    closed_on_plan: ClosedPlace | None = None  # On the way as the rider planned it (FR20)
    # Passes with a ban at the estimated arrival (FR61). Only on the rider's own rides.
    banned: tuple[Banned, ...] = ()
    missing: tuple[str, ...] = ()  # Chosen passes that it doesn't cross (FR62)
    avoided: tuple[str, ...] = ()  # Passes with a ban that it goes around, in the same way


@dataclass(frozen=True, slots=True)
class ClosedLoop:
    """Left out, because of these passes, or because of a closed road."""

    loop: Loop
    passes: tuple[str, ...]
    road: Closure | None


@dataclass(frozen=True, slots=True, order=True)
class Needed:
    riding: timedelta
    breaks: timedelta


@dataclass(frozen=True, slots=True)
class Suggestions:
    fitting: tuple[Suggestion, ...]
    too_long: tuple[Suggestion, ...]
    closed: tuple[ClosedLoop, ...]
    unknown: tuple[Suggestion, ...]  # They would fit, but were left out (FR22).
    avoids_unknown: bool = False  # Generated loops only: there are such passes nearby.
    # If the rider chose passes (FR62): those that can't be used, and what all others need together
    # if that is too long.
    unusable: tuple[str, ...] = ()
    needed: Needed | None = None
    has_others: bool = False  # Over the chosen passes, for a further search
    unreachable: tuple[str, ...] = ()  # Chosen passes without a way from the start


def track(loop: Loop, passes: dict[str, Pass], router: Router) -> Track:
    stops = [waypoint.point for waypoint in loop.waypoints]
    legs = router.route([*stops, stops[0]])
    return Track(loop, _with_passes_on(legs, loop.passes, passes), legs)


def default_breaks(riding: timedelta) -> timedelta:
    """A quarter of an hour for every full hour and a half of riding."""
    return riding // RIDING_PER_BREAK * DEFAULT_BREAK


def suggest(
    ride: Ride,
    tracks: Sequence[Track],
    passes: dict[str, Pass],
    statuses: Mapping[str, KnownStatus],
    closures: Sequence[Closure],
    router: Router,
    *,
    motorways: bool = False,
) -> Suggestions:
    """Raises NoRouteError if no road leads from the start to any loop."""
    fitting: list[Suggestion] = []
    too_long: list[Suggestion] = []
    unknown: list[Suggestion] = []
    closed: list[ClosedLoop] = []
    unreachable = 0

    def closed_of(names: Sequence[str]) -> tuple[str, ...]:
        return tuple(name for name in names if statuses[name].state == "closed")

    for candidate in tracks:
        loop = candidate.loop
        around_line = [point for leg in candidate.legs for point in leg.line]
        road, _ = on_the_way(around_line, closures)  # Saves routes, the whole ride is below.
        if road or closed_of(candidate.passes):
            closed.append(ClosedLoop(loop, closed_of(candidate.passes), road))
            continue
        nearest = min(distance_metres(ride.start, one.point) for one in loop.waypoints)
        loop_seconds = sum(leg.seconds for leg in candidate.legs)
        shortest = loop_seconds + 2 * nearest / FASTEST
        is_too_long = timedelta(seconds=shortest) > ride.max_riding
        is_known = all(statuses[name].state == "open" for name in candidate.passes)
        usable: list[Suggestion] = []
        blocked: list[ClosedLoop] = []
        is_far = False
        for there, around, back, stops in _ways_there_and_back(ride.start, candidate, router):
            if there.seconds + back.seconds > loop_seconds:
                is_far = True  # Most of the ride wouldn't be the loop.
                is_much_too_far = there.seconds + back.seconds > loop_seconds * FAR_TOO_FAR
                if is_much_too_far and not (motorways or usable or blocked):
                    break
                continue
            crossed = _with_passes_on((there, back), candidate.passes, passes)
            legs = (there, *around, back)
            # At once, because a closed road can start on the way there and end on the loop.
            road, possible = on_the_way([p for leg in legs for p in leg.line], closures)
            if road or closed_of(crossed):
                blocked.append(ClosedLoop(loop, closed_of(crossed), road))
                continue
            riding = timedelta(seconds=sum(leg.seconds for leg in legs))
            breaks = default_breaks(riding) if ride.breaks is None else ride.breaks
            same_road = out_metres([squares(leg.line) for leg in legs])
            usable.append(
                Suggestion(
                    loop, crossed, legs, riding, breaks, stops, possible, dead_end_metres=same_road
                )
            )
            is_short = riding <= ride.max_riding and riding + breaks <= ride.window
            is_open = all(statuses[name].state == "open" for name in crossed)
            is_far_too_long = is_too_long or riding > ride.max_riding * FAR_TOO_LONG
            if is_far_too_long or (is_short and (is_open or not is_known)):
                break  # Another way to the same loop wouldn't help.
        if not usable and not blocked:
            unreachable += not is_far
            continue
        if not usable:
            closed.append(blocked[0])
            continue
        usable.sort(key=lambda one: one.riding)
        short = [
            one
            for one in usable
            if one.riding <= ride.max_riding and one.riding + one.breaks <= ride.window
        ]
        known = [one for one in short if all(statuses[name].state == "open" for name in one.passes)]
        if not short:
            too_long.append(usable[0])
        elif known or ride.include_unknown:
            fitting.append((known or short)[0])
        else:
            unknown.append(short[0])
    if unreachable and unreachable == len(tracks) - len(closed):
        raise NoRouteError("no road from the start to any loop")
    return Suggestions(
        # The longest first, because it uses the day best. Weather will rank them later.
        tuple(sorted(fitting, key=lambda s: s.riding, reverse=True)),
        tuple(sorted(too_long, key=lambda s: s.riding)),
        tuple(closed),
        tuple(unknown),
    )


def _with_passes_on(
    legs: Sequence[Leg], named: tuple[str, ...], passes: dict[str, Pass]
) -> tuple[str, ...]:
    """The named passes first, then any others that the legs cross."""
    crossed = (name for leg in legs for name in passes_on(leg.line, passes))
    return tuple(dict.fromkeys((*named, *crossed)))


def _ways_there_and_back(
    start: Point, candidate: Track, router: Router
) -> Iterator[tuple[Leg, tuple[Leg, ...], Leg, tuple[Waypoint, ...]]]:
    """The way there, the loop from where it is joined, the way home, and the stops.

    The nearest first. Each one is only calculated when it is needed.
    """
    waypoints = [waypoint.point for waypoint in candidate.loop.waypoints]
    # shortcut: up to six routes per loop, limit it to nearby loops once there are more than 30.
    nearest = sorted(range(len(waypoints)), key=lambda i: _distance(start, waypoints[i]))
    for i in nearest[:ENTRIES_TRIED]:
        try:
            (there,) = router.route([start, waypoints[i]])
            (back,) = router.route([waypoints[i], start])
        except NoRouteError:
            continue
        named = candidate.loop.waypoints
        around = (*candidate.legs[i:], *candidate.legs[:i])
        yield there, around, back, (*named[i:], *named[: i + 1])


def _distance(a: Point, b: Point) -> float:
    """Straight line in degrees of latitude, good enough to compare."""
    return math.hypot((a.lon - b.lon) * math.cos(math.radians(a.lat)), a.lat - b.lat)
