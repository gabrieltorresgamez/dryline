"""Makes round trips for the rider's start and times (FR2).

It guesses many loops from straight lines, lets the engine calculate the most promising ones, and
learns from each how long its parts take and which of them share a road.
"""

import math
import random
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from itertools import combinations, pairwise

from dryline.core.closures import Closure, on_the_way, ridden_places
from dryline.core.content import KnownStatus, Loop, Pass, Waypoint, distance_metres, passes_on
from dryline.core.planning import Ride, Suggestion, default_breaks
from dryline.core.routing import Leg, NoRouteError, Point, Router

LEAST_OF_MAXIMUM = 0.85  # FR2
MOST_REPEATED = 0.23  # The gate of milestone 5 allows 0.25, and this measure is a little rough.
SUGGESTED = 3
DESCRIPTION = "Made by Dryline for your start and times. Nobody has checked these roads by hand."

GUESSES = 1500
CALCULATED = 10  # Each one takes about as long as five usual routes.
MOST_CALCULATED = 30  # If none of those was good
ENOUGH = 4  # Good loops to choose from
MOST_STOPS = 5
CLOSEST = 16  # Places that can replace a stop
LEAST_SPUR = 500.0  # Metres into a stop and back out on the same road
CHANGES = 5  # Of those, tried for each stop
LOCAL = 2.0  # How much more the pace around a place counts than that of the whole area
FIRST_PACE = 31.0  # Straight kilometres per hour of riding. Learned again for each rider.
NEAREST_KM = 3.0  # From the start, and between two stops
ROUNDEST = 0.6  # 1 is a circle, 0 is there and back on the same way.
LEAST_ROUND = 0.25

STEP_METRES = 100.0
CELL_METRES = 75.0
NORTH = 111_195 / CELL_METRES  # Squares per degree
EAST = NORTH * 0.6845  # At 46.8 degrees, the middle of Switzerland
NEXT_STEPS = 8  # Closer steps are the same stretch, not a repeated one.

DIRECTIONS = [
    "north",
    "north-east",
    "east",
    "south-east",
    "south",
    "south-west",
    "west",
    "north-west",
]

type _Way = tuple[int, int]  # From one place to the next. The start is number 0.
type _Flat = tuple[float, float]
type _Cell = tuple[int, int]


@dataclass(frozen=True, slots=True)
class _Guess:
    order: tuple[int, ...]  # With the start at both ends
    passes: int
    roundness: float

    @property
    def key(self) -> frozenset[int]:
        return frozenset(self.order)

    @property
    def ways(self) -> list[_Way]:
        return list(pairwise(self.order))


@dataclass(slots=True)
class _Learned:
    """What the calculated loops showed about ways that other guesses also use."""

    flat: list[_Flat]
    pace: float = FIRST_PACE
    hours: dict[_Way, float] = field(default_factory=dict)
    paces: dict[int, float] = field(default_factory=dict)  # Around a place
    shared: dict[tuple[_Way, _Way], float] = field(default_factory=dict)  # Hours, both ways

    def ride_hours(self, guess: _Guess) -> float:
        return sum(
            self.hours.get(way) or self.straight(way) / self._pace(way) for way in guess.ways
        )

    def straight(self, way: _Way) -> float:
        return math.dist(self.flat[way[0]], self.flat[way[1]])

    def _pace(self, way: _Way) -> float:
        """Mountains are slower than flat land, so ways around the same places say most."""
        known = [self.paces[place] for place in way if place in self.paces]
        return (self.pace + LOCAL * sum(known)) / (1 + LOCAL * len(known))

    def score(self, guess: _Guess, most_hours: float) -> float:
        hours = self.ride_hours(guess)
        repeated = sum(self.shared.get(pair, 0.0) for pair in combinations(guess.ways, 2)) / hours
        return (
            -8 * abs(hours / most_hours - (1 + LEAST_OF_MAXIMUM) / 2)
            - 6 * max(0.0, repeated - 0.1)
            + 0.35 * min(guess.passes, 4)
            + 1.5 * min(guess.roundness, ROUNDEST)
        )


@dataclass(frozen=True, slots=True)
class _Found:
    suggestion: Suggestion
    cells: frozenset[_Cell]
    quality: float


def most_riding(ride: Ride) -> timedelta:
    """The longest riding time that fits the maximum, and the window together with the breaks."""
    if ride.breaks is not None:
        return min(ride.max_riding, ride.window - ride.breaks)
    riding = min(ride.max_riding, ride.window)
    while riding + default_breaks(riding) > ride.window:
        riding -= timedelta(minutes=5)
    return riding


def generate(
    ride: Ride,
    passes: Mapping[str, Pass],
    statuses: Mapping[str, KnownStatus],
    closures: Sequence[Closure],
    road_places: Iterable[Point],
    router: Router,
) -> tuple[Suggestion, ...]:
    """The best few round trips. Never over a closed pass, and over one without a current status
    only if the rider wants that (FR21, FR22).
    """
    most = most_riding(ride)
    if most <= timedelta():
        return ()
    most_hours = most / timedelta(hours=1)
    states = {"open", "unknown"} if ride.include_unknown else {"open"}
    usable = [one for name, one in passes.items() if statuses[name].state in states]
    avoid = _nearest(
        ride.start,
        [one.point for name, one in passes.items() if statuses[name].state not in states],
    )
    places = [Waypoint("", ride.start)]
    places += [Waypoint(one.name, one.point) for one in usable]
    first_other = len(places)
    places += [Waypoint("", point) for point in road_places]
    flat = [_flat(place.point, ride.start) for place in places]
    chance = random.Random(1)  # The same question gets the same answer.
    near = _near(flat, most_hours)
    guesses = _guess(flat, near, first_other, chance)
    learned = _Learned(flat)

    tried: set[frozenset[int]] = set()
    found: list[_Found] = []
    for number in range(MOST_CALCULATED):
        if not guesses or len(found) >= ENOUGH or (found and number >= CALCULATED):
            break
        best = max(guesses.values(), key=lambda guess: learned.score(guess, most_hours))
        del guesses[best.key]
        try:
            legs = router.route([places[i].point for i in best.order], avoid)
        except NoRouteError:
            continue
        steps = [_steps(leg.line) for leg in legs]
        cells, repeated = _learn(learned, best, legs, steps)
        tried.add(best.key)
        # Its ways are known now, so a small change is a better guess than a new loop.
        better = _straightened(learned, places, best, legs, steps, first_other)
        changed = _changed(flat, near, first_other, better or best, chance)
        for guess in [better, *changed] if better else changed:
            if guess.key not in tried:
                guesses[guess.key] = guess
        riding = timedelta(seconds=sum(leg.seconds for leg in legs))
        if not LEAST_OF_MAXIMUM * most <= riding <= most or repeated > MOST_REPEATED:
            continue
        line = [point for leg in legs for point in leg.line]
        crossed = _in_riding_order(passes_on(line, passes), passes, line)
        road, possible = on_the_way(line, closures)
        blocked = [passes[name].point for name in crossed if statuses[name].state not in states]
        if blocked or road:
            # The same loop can still work on another road.
            avoid = [*ridden_places(line, blocked, road), *avoid]
            for way in best.ways:
                del learned.hours[way]
            guesses[best.key] = best
            continue
        stops = tuple(places[i] for i in best.order[1:-1])
        name = _name([passes[name].name for name in crossed], [flat[i] for i in best.order])
        loop = Loop(f"generated-{number}", name, DESCRIPTION, False, crossed, stops)
        breaks = default_breaks(riding) if ride.breaks is None else ride.breaks
        quality = len(crossed) + _turning(line) / 100 - 4 * repeated
        found.append(
            _Found(Suggestion(loop, crossed, legs, riding, breaks, stops, possible), cells, quality)
        )
    return _different(found)


def _nearest(start: Point, points: list[Point]) -> list[Point]:
    """The engine takes only some, and far away ones don't matter."""
    return sorted(points, key=lambda point: distance_metres(start, point))


def _flat(point: Point, start: Point) -> _Flat:
    """Kilometres to the east and north of the start."""
    east = (point.lon - start.lon) * math.cos(math.radians(start.lat))
    return east * 111.2, (point.lat - start.lat) * 111.2


def _near(flat: Sequence[_Flat], most_hours: float) -> list[int]:
    reach = most_hours * FIRST_PACE / 2
    return [i for i, one in enumerate(flat) if NEAREST_KM < math.hypot(*one) < reach]


def _guess(
    flat: Sequence[_Flat], near: list[int], first_other: int, chance: random.Random
) -> dict[frozenset[int], _Guess]:
    """Different loops through some passes and other places."""
    over = [i for i in near if i < first_other]
    others = [i for i in near if i >= first_other]
    found = {}
    for _ in range(GUESSES):
        count = chance.randint(2, MOST_STOPS)
        chosen = chance.sample(over, min(len(over), chance.randint(0, count)))
        chosen += chance.sample(others, min(len(others), count - len(chosen)))
        guess = _in_order(flat, chosen, first_other)
        if guess:
            found[guess.key] = guess
    return found


def _changed(
    flat: Sequence[_Flat], near: list[int], first_other: int, guess: _Guess, chance: random.Random
) -> list[_Guess]:
    """The same loop without a stop, with another place instead of it, or with one more."""
    stops = list(guess.order[1:-1])
    found = [_in_order(flat, [one for one in stops if one != left], first_other) for left in stops]
    for stop in stops:
        closest = sorted(near, key=lambda i: math.dist(flat[i], flat[stop]))[1:CLOSEST]
        for other in chance.sample(closest, min(len(closest), CHANGES)):
            if other not in stops:
                others = [other if one == stop else one for one in stops]
                found.append(_in_order(flat, others, first_other))
                if len(stops) < MOST_STOPS:
                    found.append(_in_order(flat, [*stops, other], first_other))
    return [one for one in found if one]


def _straightened(
    learned: _Learned,
    places: list[Waypoint],
    guess: _Guess,
    legs: Sequence[Leg],
    steps: Sequence[list[_Cell]],
    first_other: int,
) -> _Guess | None:
    """The same loop without riding into a stop and back out on the same road: such a stop moves
    to where the two ways part. Nothing if there is no such stop.
    """
    order = list(guess.order)
    metres = [0.0] * len(order)
    for number, (into, out) in enumerate(pairwise(steps), start=1):
        same = 0
        for a, b in zip(reversed(into), out, strict=False):
            if abs(a[0] - b[0]) > 1 or abs(a[1] - b[1]) > 1:
                break
            same += 1
        if same * STEP_METRES < LEAST_SPUR:
            continue
        point = _along(legs[number].line, same * STEP_METRES)
        metres[number] = same * STEP_METRES
        order[number] = len(places)
        places.append(Waypoint("", point))
        learned.flat.append(_flat(point, places[0].point))
    if order == list(guess.order):
        return None
    for number, leg in enumerate(legs):
        length = len(steps[number]) * STEP_METRES
        left = max(0.0, 1 - (metres[number] + metres[number + 1]) / length)
        learned.hours[order[number], order[number + 1]] = leg.seconds / 3600 * left
    return _Guess(tuple(order), sum(0 < i < first_other for i in order), guess.roundness)


def _along(line: Sequence[Point], metres: float) -> Point:
    """The first corner of the line that is at least this far along."""
    for a, b in pairwise(line):
        metres -= distance_metres(a, b)
        if metres <= 0:
            return b
    return line[-1]


def _in_order(flat: Sequence[_Flat], chosen: list[int], first_other: int) -> _Guess | None:
    """As a round trip, or nothing if it is too flat or too close together."""
    if len(chosen) < 2:
        return None
    east = sum(flat[i][0] for i in chosen) / (len(chosen) + 1)
    north = sum(flat[i][1] for i in chosen) / (len(chosen) + 1)
    begin = math.atan2(-north, -east)

    def angle(i: int) -> float:
        return (math.atan2(flat[i][1] - north, flat[i][0] - east) - begin) % math.tau

    order = (0, *sorted(chosen, key=angle), 0)
    ways = [(flat[a], flat[b]) for a, b in pairwise(order)]
    lengths = [math.dist(a, b) for a, b in ways]
    area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in ways)) / 2
    roundness = 4 * math.pi * area / sum(lengths) ** 2
    if min(lengths) < NEAREST_KM or roundness < LEAST_ROUND:
        return None
    return _Guess(order, sum(i < first_other for i in chosen), roundness)


def _learn(
    learned: _Learned, guess: _Guess, legs: Sequence[Leg], steps_of: Sequence[list[_Cell]]
) -> tuple[frozenset[_Cell], float]:
    """The squares that the loop touches, and how much of it is ridden twice."""
    ways = guess.ways
    steps = [cell for its in steps_of for cell in its]
    leg_of = [number for number, its in enumerate(steps_of) for _ in its]
    for way, leg in zip(ways, legs, strict=True):
        learned.hours[way] = leg.seconds / 3600
        pace = learned.straight(way) * 3600 / max(leg.seconds, 60)
        for place in way:
            learned.paces[place] = (learned.paces.get(place, pace) + pace) / 2
    straight = sum(math.dist(learned.flat[a], learned.flat[b]) for a, b in ways)
    hours = sum(leg.seconds for leg in legs) / 3600
    learned.pace = 0.7 * learned.pace + 0.3 * straight / hours

    at: dict[_Cell, list[int]] = {}
    for i, cell in enumerate(steps):
        at.setdefault(cell, []).append(i)
    around = [(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1)]
    repeated = 0
    per_step = hours / len(steps)
    shared: dict[tuple[_Way, _Way], float] = {}
    for i, (x, y) in enumerate(steps):
        other = next(
            (
                j
                for dx, dy in around
                for j in at.get((x + dx, y + dy), ())
                if abs(i - j) > NEXT_STEPS
            ),
            None,
        )
        if other is not None:
            repeated += 1
            pair = ways[min(leg_of[i], leg_of[other])], ways[max(leg_of[i], leg_of[other])]
            shared[pair] = shared.get(pair, 0.0) + per_step
    learned.shared.update(shared)
    return frozenset(steps), repeated / len(steps)


def _steps(line: Sequence[Point]) -> list[_Cell]:
    """The square of every 100 m of the way. All ways of one country share the same squares."""
    found = []
    left = 0.0
    x, y = line[0].lon * EAST, line[0].lat * NORTH
    for point in line[1:]:
        to_x, to_y = point.lon * EAST, point.lat * NORTH
        length = math.hypot(to_x - x, to_y - y) * CELL_METRES
        while left < length:
            part = left / length
            found.append((math.floor(x + (to_x - x) * part), math.floor(y + (to_y - y) * part)))
            left += STEP_METRES
        left -= length
        x, y = to_x, to_y
    return found or [(math.floor(x), math.floor(y))]


def _turning(line: Sequence[Point]) -> float:
    """How curvy the way is, in degrees per kilometre."""
    turned = 0.0
    metres = 0.0
    before: float | None = None
    for a, b in pairwise(line):
        x = (b.lon - a.lon) * 0.6845
        y = b.lat - a.lat
        if not x and not y:
            continue
        direction = math.atan2(y, x)
        if before is not None:
            turned += abs((direction - before + math.pi) % math.tau - math.pi)
        before = direction
        metres += math.hypot(x, y) * 111_195
    return math.degrees(turned) / (metres / 1000) if metres else 0.0


def _in_riding_order(
    names: Iterable[str], passes: Mapping[str, Pass], line: Sequence[Point]
) -> tuple[str, ...]:
    def reached(name: str) -> int:
        point = passes[name].point
        return min(range(len(line)), key=lambda i: distance_metres(line[i], point))

    return tuple(sorted(names, key=reached))


def _name(passes: list[str], stops: Sequence[_Flat]) -> str:
    if not passes:
        # Not "without passes", because Dryline doesn't know all of them.
        turned = math.atan2(sum(east for east, _ in stops), sum(north for _, north in stops))
        return f"Round trip to the {DIRECTIONS[round(turned / math.tau * 8) % 8]}"
    if len(passes) == 1:
        return f"Round trip over {passes[0]}"
    if len(passes) > 3:
        return f"Round trip over {', '.join(passes[:3])} and more"
    return f"Round trip over {', '.join(passes[:-1])} and {passes[-1]}"


def _different(found: list[_Found]) -> tuple[Suggestion, ...]:
    """The best ones that are mostly on other roads than those before."""
    chosen: list[_Found] = []
    for one in sorted(found, key=lambda one: one.quality, reverse=True):
        if len(chosen) < SUGGESTED and all(
            len(one.cells & other.cells) < len(one.cells) / 2 for other in chosen
        ):
            chosen.append(one)
    return tuple(one.suggestion for one in chosen)
