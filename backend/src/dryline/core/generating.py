"""Makes round trips and ways to another place for the rider's start and times (FR2, FR5).

It guesses many loops from straight lines, lets the engine calculate the most promising ones, and
learns from each how long its parts take and which of them share a road.
"""

import math
import random
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence, Set
from dataclasses import dataclass, field, replace
from datetime import timedelta
from itertools import accumulate, combinations, count, groupby, pairwise

from dryline.core.closures import Closure, on_the_way, ridden_places
from dryline.core.content import KnownStatus, Loop, Pass, Waypoint, distance_metres, passes_on
from dryline.core.judging import Height, may_be_high, spots, unknown_heights
from dryline.core.near import Nearby
from dryline.core.own import check_length
from dryline.core.places import Town
from dryline.core.planning import Ride, Suggestion, Suggestions, default_breaks
from dryline.core.routing import Leg, NoRouteError, Point, Router

LEAST_OF_MAXIMUM = 0.85  # FR2
# FR2: round trips aim at these parts of the longest riding time in turn, the full one first.
AIMS = (1.0, 0.75, 0.5)
SHORTEST = 0.45  # Of the maximum, for round trips
WANTED = 5  # Different round trips in one answer
MOST_SAME = 0.49
MOST_REPEATED = 0.23  # The gate of milestone 5 allows 0.25, and this measure is a little rough.
SUGGESTED = 3  # Ways to another place
DIRECT = "Direct way"
DESCRIPTION = "Made by Dryline for your start and times. Nobody has checked these roads by hand."

GUESSES = 1500
CALCULATED = 10  # Ways to another place. Each one takes about as long as five usual routes.
MOST_CALCULATED = 30  # If none of those was good
MOST_LOOPS_CALCULATED = 160  # Round trips, until enough are different
MOST_ROUTES = 400  # For one search. A few starts would need even more.
HURRIED_ROUTES = 240  # Shared by the riders who search or wait
NO_EASY_ONE = 15  # Tries until it starts again, also with ways around closed passes
HARD_CALCULATED = 45  # Round trips, if it had to start again
FULL_CALCULATED = 45  # As long, one place is kept for a loop that uses the whole time.
SHORTER_GUESSES = 600  # For each shorter aim
ENOUGH = 4  # Good loops to choose from
MOST_STOPS = 5
HURRIED_CALCULATED = 20  # At most, while other riders wait
HURRIED_NEW = 0.2  # Only new ways take time to calculate, but the same ones give similar loops.
HURRIED_RISK = 0.3  # Ways around passes take the most time, but some starts need them.
RISKY_DETOUR = 1.05  # Of the straight line, if it led over the pass
CLOSEST = 16  # Places that can replace a stop
LEAST_SPUR = 500.0  # Metres into a stop and back out on the same road
DEAD_END = 1000.0  # From here on, the loop only fills a list that would be too short.
FILLING = 0.75  # From this part of the routes or tries on, it looks for more such loops if needed.
DRIFT = 3  # Steps by which the way out can be ahead of the way in, or behind it
NEAREST_FIRST = sorted(range(-DRIFT, DRIFT + 1), key=abs)
TURN = 10  # Steps to turn beyond the stop
GAP = 3  # Steps on other roads that don't end the same road, such as one-way ones in a village
CHANGES = 5  # Of those, tried for each stop
USED = 5.0  # How much a loop counts less if all of its ways are in another one
LOCAL = 2.0  # How much more the pace around a place counts than that of the whole area
REACH_PACE = 31.0  # Straight kilometres per hour of riding. Places beyond are too far.
FIRST_PACE = 25.0  # The usual one. Learned again for each rider.
NEAREST_KM = 3.0  # From the start, and between two stops
ROUNDEST = 0.6  # 1 is a circle, 0 is there and back on the same way.
LEAST_ROUND = 0.25

# How much it counts against a round trip that it probably rides into a stop and back out (#162)
EXIT_STEPS = 80  # Of each way out of a place that the map package knows
EXIT_KM = 8.0, 35.0  # Straight, to the place where such a way leads
EXIT_SECTORS = 8
SPUR = 10  # Steps
SPUR_COST = 0.3
LONG_SPUR = 40
LONG_SPUR_COST = 1.5
LEAST_MOVED = 5  # A stop with fewer steps stays, and one with a long spur isn't worth moving.
SPUR_PACE = 45.0
REPEATED_COST = 6
LOST_COST = 4  # For a way beside one that doesn't exist, or that this ride can't use
LOST_KM = 15.0

MOST_DETOUR = 1.3  # A way rarely leads over a pass that is further off than this,
NEAR_METRES = 5_000.0  # plus this.


TOWN_METRES = 400.0  # From the way to the middle of a town in its name
HOME_METRES = 5_000.0  # Towns closer to the start say little.

# STEP_METRES, CELL_METRES, NORTH, and EAST are also in the map package, in the ways out of places.
# Changing one of them needs a new package.
STEP_METRES = 100.0
MOST_SHOWN_STEPS = 150_000  # 15,000 km, or 40 rides of 8 hours. They need the most memory.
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
class Shown:
    """A loop that the rider sees already. The stops are without the start and the end."""

    name: str
    stops: tuple[Point, ...]


@dataclass(frozen=True, slots=True)
class Exit:
    """How the usual way from a place towards one side begins. Known in advance, from the map
    package. Only for better guesses: every way in an answer is calculated and checked.
    """

    angle: float  # Of the place where it leads, from the east against the clock
    passes: frozenset[str]  # On the whole way there
    is_high: bool  # Over a high road that nobody knows
    squares: Sequence[int]  # x, y, x, y and so on. As pairs, they would need 15 times the memory.


@dataclass(frozen=True, slots=True)
class _Guess:
    order: tuple[int, ...]  # From the start to the end, which is the start again for a round trip
    passes: int
    roundness: float
    # Worked out only once, because the next guess is chosen from hundreds, again and again.
    key: frozenset[int] = field(init=False)
    ways: tuple[_Way, ...] = field(init=False)
    most: float = field(init=False)  # Its score if everything else about it is perfect

    def __post_init__(self) -> None:
        object.__setattr__(self, "key", frozenset(self.order))
        object.__setattr__(self, "ways", tuple(pairwise(self.order)))
        most = 0.35 * min(self.passes, 4) + 1.5 * min(self.roundness, ROUNDEST)
        object.__setattr__(self, "most", most)


@dataclass(frozen=True, slots=True)
class _Road:
    """The squares of a loop, in riding order, and those around them."""

    cells: list[_Cell]
    wide: Set[_Cell]


@dataclass(slots=True)
class _Learned:
    """What the calculated loops showed about ways that other guesses also use."""

    flat: list[_Flat]
    new: float = 0.0  # How much a way counts against a guess if it isn't calculated yet
    avoid: Sequence[_Flat] = ()  # Passes that count against a guess if they are on its way
    risky: dict[_Way, bool] = field(default_factory=dict)
    pace: float = FIRST_PACE
    hours: dict[_Way, float] = field(default_factory=dict)
    paces: dict[int, float] = field(default_factory=dict)  # Around a place
    shared: dict[tuple[_Way, _Way], float] = field(default_factory=dict)  # Hours, both ways
    steps: dict[_Way, Sequence[_Cell]] = field(default_factory=dict)
    taken: set[_Cell] = field(default_factory=set)  # The roads of the loops in the answer
    used: dict[_Way, float] = field(default_factory=dict)  # Hours on those roads
    exits: Mapping[int, Sequence[Exit]] = field(default_factory=dict)  # Empty: spurs don't count.
    unusable: Set[str] = frozenset()  # Ways out over these passes say nothing,
    allows_high: bool = True  # and without this, those over unknown high roads neither.
    spurs: dict[tuple[int, int, int], int] = field(default_factory=dict)
    usual_spurs: dict[tuple[int, int], int] = field(default_factory=dict)
    lost: list[tuple[_Flat, _Flat]] = field(default_factory=list)  # Ways that don't exist
    near_lost: dict[_Way, tuple[int, bool]] = field(default_factory=dict)  # After how many of them

    def ride_hours(self, guess: _Guess, known: dict[_Way, float]) -> float:
        """Adds the ways to those known, because many guesses share them."""
        for way in guess.ways:
            if way not in known:
                known[way] = self.hours.get(way) or self.straight(way) / self._pace(way)
        return sum([known[way] for way in guess.ways])  # A list is faster here.

    def straight(self, way: _Way) -> float:
        return math.dist(self.flat[way[0]], self.flat[way[1]])

    def _pace(self, way: _Way) -> float:
        """Mountains are slower than flat land, so ways around the same places say most."""
        known = [self.paces[place] for place in way if place in self.paces]
        return (self.pace + LOCAL * sum(known)) / (1 + LOCAL * len(known))

    def take(self, road: _Road) -> None:
        """Ways on the roads of this loop count less from now on."""
        self.taken |= road.wide
        for way in self.steps:
            self.see(way)

    def see(self, way: _Way) -> None:
        self.used[way] = self.hours[way] * _same(self.steps[way], self.taken)

    def spur(self, before: int, stop: int, after: int) -> int:
        """For how many steps the way out of a stop probably uses the road of the way in.

        The first estimate stays when its ways are calculated. Measured: a new one isn't better.
        """
        key = before, stop, after
        if key not in self.spurs:
            into, out = self.steps.get((before, stop)), self.steps.get((stop, after))
            if into or out:
                back = into[::-1] if into else _cells(self.exit(stop, before))
                self.spurs[key] = _same_road(back, out or _cells(self.exit(stop, after)))
            else:
                self.spurs[key] = self._usual_spur(self.exit(stop, before), self.exit(stop, after))
        return self.spurs[key]

    def _usual_spur(self, back: Exit | None, out: Exit | None) -> int:
        """Many guesses share the same two ways out of a place."""
        if not back or not out:
            return 0
        key = id(back), id(out)
        if key not in self.usual_spurs:
            self.usual_spurs[key] = _same_road(_cells(back), _cells(out))
        return self.usual_spurs[key]

    def exit(self, stop: int, to: int) -> Exit | None:
        """How the way there probably begins, if that is known."""
        ways = self.exits.get(stop)
        if not ways:
            return None
        (x, y), (to_x, to_y) = self.flat[stop], self.flat[to]
        angle = math.atan2(to_y - y, to_x - x)
        way = min(ways, key=lambda one: abs((one.angle - angle + math.pi) % math.tau - math.pi))
        if (way.is_high and not self.allows_high) or not self.unusable.isdisjoint(way.passes):
            return None
        return way

    def spur_cost(self, guess: _Guess, hours: float) -> float:
        order = guess.order
        stops = [self.spur(*three) for three in zip(order, order[1:], order[2:], strict=False)]
        home = self.spur(order[-2], 0, order[1])
        twice = 2 * (sum(stops) + home) * STEP_METRES / 1000 / SPUR_PACE
        costs = (LONG_SPUR_COST if one >= LONG_SPUR else SPUR_COST for one in stops if one >= SPUR)
        return sum(costs) + REPEATED_COST * twice / hours

    def is_lost(self, way: _Way) -> bool:
        """Whether a way beside this one doesn't exist, such as on the other side of a border."""
        seen, found = self.near_lost.get(way, (0, False))
        if not found and seen < len(self.lost):
            a, b = self.flat[way[0]], self.flat[way[1]]
            found = any(
                min(math.dist(a, c) + math.dist(b, d), math.dist(a, d) + math.dist(b, c)) < LOST_KM
                for c, d in self.lost[seen:]
            )
            self.near_lost[way] = len(self.lost), found
        return found

    def is_risky(self, way: _Way) -> bool:
        """Whether a pass that can't be used is about on the way. Going around costs time."""
        if way not in self.risky:
            a, b = self.flat[way[0]], self.flat[way[1]]
            most = math.dist(a, b) * RISKY_DETOUR
            self.risky[way] = any(
                math.dist(a, one) + math.dist(one, b) < most for one in self.avoid
            )
        return self.risky[way]

    def score(
        self,
        guess: _Guess,
        most_hours: float,
        known: dict[_Way, float],
        enough: float = -math.inf,
    ) -> float:
        """Stops early if it can't be more than enough, because this runs very often."""
        if guess.most <= enough:
            return guess.most
        hours = self.ride_hours(guess, known)
        aim = (1 + LEAST_OF_MAXIMUM) / 2
        score = guess.most - 8 * abs(min(hours, 1000.0) / most_hours - aim)
        if score <= enough:
            return score
        if self.exits:
            score -= self.spur_cost(guess, hours)
            if score <= enough:
                return score
        unknown = [way for way in guess.ways if way not in self.hours]
        repeated = sum(self.shared.get(pair, 0.0) for pair in combinations(guess.ways, 2)) / hours
        return (
            score
            - self.new * len(unknown)
            - HURRIED_RISK * sum(map(self.is_risky, unknown))
            - (LOST_COST * sum(map(self.is_lost, unknown)) if self.lost else 0)
            - REPEATED_COST * max(0.0, repeated - 0.1)
            - USED * sum(self.used.get(way, 0.0) for way in guess.ways) / hours
        )

    def best(self, guesses: Iterable[_Guess], most_hours: float) -> _Guess:
        most = -math.inf
        known: dict[_Way, float] = {}  # Only for this round, because each new loop changes them.
        for guess in guesses:
            score = self.score(guess, most_hours, known, most)
            if score > most:
                best, most = guess, score
        return best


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
    height: Height,
    *,
    others_waiting: int = 0,
    towns: Sequence[Town] = (),
    shown: Sequence[Shown] = (),
    exits: Mapping[Point, Sequence[Exit]] | None = None,
) -> Suggestions:
    """Some different round trips, or the direct way to the end and some using the time for better
    roads. If the direct way takes too long, it is the only answer.

    Never over a closed pass, and over one without a current status, or over a high road that isn't
    known at all, only if the rider wants that (FR21, FR22).

    Those that are shown already count as found, so the answer has others (FR2).
    The more riders wait, the less it tries, so that the queue gets shorter again (QR3).
    """
    most = most_riding(ride)
    if most <= timedelta():
        return Suggestions((), (), (), ())
    most_hours = most / timedelta(hours=1)
    is_hurried = others_waiting > 0
    most_routes = HURRIED_ROUTES // (others_waiting + 3) if is_hurried else MOST_ROUTES
    states = {"open", "unknown"} if ride.include_unknown else {"open"}
    usable = [one for name, one in passes.items() if statuses[name].state in states]
    unusable = {name: one for name, one in passes.items() if statuses[name].state not in states}
    allowed_height = None if ride.include_unknown else height
    places = [Waypoint("", ride.start)]
    places += [Waypoint(one.name, one.point) for one in usable]
    first_other = len(places)
    places += [Waypoint("", point) for point in road_places]
    end = 0
    if ride.end:
        end = len(places)
        places.append(Waypoint("", ride.end))
    flat = [_flat(place.point, ride.start) for place in places]
    chance = random.Random(1 + len(shown))  # The same question gets the same answer.
    near = _near(flat, most_hours, end)
    guesses = _guess(flat, near, first_other, end, chance)
    longest = dict(guesses)
    aims = (1.0,) if end else AIMS
    for aim in aims[1:]:
        close = _near(flat, most_hours * aim, end)
        guesses |= _guess(flat, close, first_other, end, chance, SHORTER_GUESSES)
    is_careful = is_hurried or not end  # Many loops need many tries, so each has to be quick.
    learned = _Learned(flat, HURRIED_NEW if is_careful else 0.0)
    if exits and not end:
        learned.exits = {i: exits[one.point] for i, one in enumerate(places) if one.point in exits}
    if is_careful:
        learned.avoid = [_flat(one.point, ride.start) for one in unusable.values()]
    if end:
        most_calculated = HURRIED_CALCULATED if is_hurried else MOST_CALCULATED
        enough = 1 if is_hurried else ENOUGH
    else:
        most_calculated = MOST_LOOPS_CALCULATED
        enough = WANTED
    roads = _Roads(router, places, passes, unusable, closures, allowed_height)

    def ready(guess: _Guess, parts: Sequence[list[Leg]], name: str) -> Suggestion | None:
        """Nothing if it uses a road that this ride can't, such as a high place right at a stop."""
        every = tuple(leg for its in parts for leg in its)
        if roads.blocked(every):
            return None
        line = _line(every)
        crossed = passes_on(line, passes)
        _, possible = on_the_way(line, closures)
        stops: list[Waypoint] = []
        for way, its in zip(guess.ways, parts, strict=True):
            stops += [Waypoint("", leg.line[-1]) for leg in its[:-1]] + [places[way[1]]]
        between = tuple(stops[:-1])
        loop = Loop(name, "", DESCRIPTION, False, crossed, between)
        riding = timedelta(seconds=sum(leg.seconds for leg in every))
        breaks = default_breaks(riding) if ride.breaks is None else ride.breaks
        return Suggestion(loop, crossed, every, riding, breaks, between, possible)

    def avoids_unknown(reach: float) -> bool:
        return roads.has_unknown_height or any(
            statuses[name].state == "unknown"
            and _around(_flat(one.point, ride.start), flat, end) < reach
            for name, one in unusable.items()
        )

    tried: set[frozenset[int]] = set()
    found: list[_Found] = []
    direct: list[_Found] = []
    # With a dead end. Without the squares around, because there can be many.
    spare: list[tuple[list[_Cell], _Found]] = []
    if end and (way := roads.along((0, end))):
        guess = _Guess((0, end), 0, ROUNDEST)
        if one := ready(guess, [way], "direct"):
            if one.riding > most:
                # A little more, because the straight distances are rough.
                kilometres = 1.05 * sum(leg.metres for leg in one.legs) / 1000
                return Suggestions(
                    (), (_named(one, passes, places, end),), (), (), avoids_unknown(kilometres)
                )
            leg, squares = roads.whole((0, end))
            cells, _ = _learn(learned, guess, [leg], [squares])
            direct.append(_Found(one, cells, math.inf))
            tried.add(guess.key)
            guesses.pop(guess.key, None)
    taken: list[_Road] = []
    steps_left = MOST_SHOWN_STEPS
    for loop in shown:
        if steps_left <= 0:
            break  # A new loop can then be like one of the others.
        cells_shown = _steps_of([ride.start, *loop.stops, ride.end or ride.start], router)
        steps_left -= len(cells_shown)
        taken.append(_Road(cells_shown, _wide(cells_shown)))
        learned.take(taken[-1])

    def fill() -> list[tuple[_Road, _Found]]:
        """As many as are missing, those with the shortest dead ends first."""
        chosen: list[tuple[_Road, _Found]] = []
        others = list(taken)
        for cells, other in sorted(spare, key=lambda one: one[1].suggestion.dead_end_metres):
            if len(found) + len(chosen) >= enough:
                break
            road = _Road(cells, _wide(cells))
            if _is_different(road, others):
                chosen.append((road, other))
                others.append(road)
        return chosen

    is_hard = is_filling = False
    needs_full = not end and len(shown) < WANTED  # Later answers don't need one any more.
    for number in range(most_calculated):
        if not guesses or len(found) >= enough or (end and found and number >= CALCULATED):
            break
        # Later answers often fail at first because the loops are like those shown.
        has_any = bool(found or spare)
        if not end and not has_any and number == NO_EASY_ONE and (is_hurried or not shown):
            if is_hurried:
                break
            is_hard = True
            # Going around a pass may be the only way. The routes so far are known already.
            guesses, tried = longest, set()
            learned = _Learned(
                flat,
                exits=learned.exits,
                unusable=frozenset(unusable),
                allows_high=ride.include_unknown,
                lost=learned.lost,
            )
            for road in taken:
                learned.take(road)
            aims = (1.0,)
        if (not end and has_any and roads.asked >= most_routes) or (
            is_hard and not has_any and number >= HARD_CALCULATED
        ):
            break
        if spare and (roads.asked >= FILLING * most_routes or number >= FILLING * most_calculated):
            filling = fill()
            if is_filling and len(found) + len(filling) >= enough:
                break
            if not is_filling and len(found) + len(filling) < enough:
                is_filling = True
                for road, _ in filling:
                    learned.take(road)  # Looks for others, but a clean loop can still replace it.
        needs_full = needs_full and number < FULL_CALCULATED
        # Until there is one that uses the whole time, every second try is for it.
        turn = 0 if needs_full and number % 2 == 0 else number % len(aims)
        while True:
            best = learned.best(guesses.values(), most_hours * aims[turn])
            del guesses[best.key]
            tried.add(best.key)
            moved = _moved(learned, places, best, first_other)
            if not moved:  # At the latest the second time, because new places have no exits.
                break
            guesses[moved.key] = moved
        dead_end = next((way for way in best.ways if not roads.along(way)), None)
        if dead_end:
            learned.hours[dead_end] = math.inf
            if learned.exits:
                a, b = dead_end
                learned.lost.append((flat[a], flat[b]))
            continue
        parts = [roads.along(way) for way in best.ways]
        whole = [roads.whole(way) for way in best.ways]
        legs, steps = [leg for leg, _ in whole], [cells for _, cells in whole]
        cells, repeated = _learn(learned, best, legs, steps)
        # Its ways are known now, so a small change is a better guess than a new loop.
        better = _straightened(learned, places, best, legs, steps, first_other)
        changed = _changed(flat, near, first_other, end, better or best, chance)
        for guess in [better, *changed] if better else changed:
            if guess.key not in tried:
                guesses[guess.key] = guess
        riding = timedelta(seconds=sum(leg.seconds for leg in legs))
        least = LEAST_OF_MAXIMUM if end else SHORTEST
        if not least * most <= riding <= most or repeated > MOST_REPEATED:
            continue
        is_full = riding >= LEAST_OF_MAXIMUM * most
        if needs_full and not is_full and len(found) == enough - 1:
            continue
        if not end:
            every = [step for its in steps for step in its]  # What it rides twice counts twice.
            road = _Road(every, _wide(every))
            if not _is_different(road, taken):
                continue
        if one := ready(best, parts, f"generated-{len(shown)}-{number}"):
            if not end and (
                metres := _dead_ends([_steps(leg.line) for its in parts for leg in its])
            ):
                one = replace(one, dead_end_metres=metres)
                spare.append((every, _Found(one, cells, 0.0)))
                if is_filling:
                    learned.take(road)
                continue
            found.append(_Found(one, cells, riding_quality(one) - 4 * repeated))
            needs_full = needs_full and not is_full
            if not end:
                taken.append(road)
                learned.take(road)
    found += [other for _, other in fill()]
    chosen = _different(direct + found) if end else [one.suggestion for one in found]
    names = {one.name for one in shown}
    made = []
    for one in chosen:
        made.append(_named(one, passes, places, end, towns, names))
        names.add(made[-1].loop.name)
    return Suggestions(tuple(made), (), (), (), avoids_unknown(most_hours * REACH_PACE))


@dataclass(slots=True)
class _Roads:
    """The ways between places, without any road that this ride can't use. Each is asked once."""

    router: Router
    places: Sequence[Waypoint]
    passes: Mapping[str, Pass]
    unusable: Mapping[str, Pass]
    closures: Sequence[Closure]
    height: Height | None  # None: unknown high roads are fine.
    known: dict[_Way, list[Leg]] = field(default_factory=dict)
    joined: dict[_Way, tuple[Leg, list[_Cell]]] = field(default_factory=dict)
    has_unknown_height: bool = False  # On any way so far
    asked: int = 0  # Routes, which take most of the time

    def along(self, way: _Way) -> list[Leg]:
        """The way in as few parts as needed. Empty if there is none."""
        if way not in self.known:
            a, b = (self.places[i].point for i in way)
            try:
                self.known[way] = self._find(a, b)
            except NoRouteError:
                self.known[way] = []
        return self.known[way]

    def whole(self, way: _Way) -> tuple[Leg, list[_Cell]]:
        """All parts of a way that exists as one, with its squares."""
        if way not in self.joined:
            leg = _joined(self.along(way))
            self.joined[way] = leg, _steps(leg.line)
        return self.joined[way]

    def _route(self, a: Point, b: Point, avoid: Sequence[Point] = ()) -> Leg:
        self.asked += 1
        (leg,) = self.router.route([a, b], avoid)
        return leg

    def _find(self, a: Point, b: Point) -> list[Leg]:
        leg = self._route(a, b)
        if not leg.seconds:
            return []  # Both on the same spot
        blocked = self.blocked([leg])
        if not blocked:
            return [leg]
        avoid = _on_the_way([one.point for one in self.unusable.values()], a, b)
        around = self._route(a, b, tuple(dict.fromkeys((*blocked, *avoid))))
        if self.blocked([around]):
            return []
        # From the place itself, which can be a little off the road where the line starts.
        parts = self._unaided([a, *around.line[1:-1], b], leg.line)
        return [] if not parts or self.blocked(parts) else parts

    def _unaided(self, line: Sequence[Point], usual: Sequence[Point], more: int = 2) -> list[Leg]:
        """The same way with more stops, so that the engine finds it without places to avoid.

        Only the stops are kept when the rider shares or changes a loop. The engine could then go
        its usual way, over the pass that this loop leaves out.
        """
        near = {(x + i, y + j) for x, y in _steps(usual) for i in (-1, 0, 1) for j in (-1, 0, 1)}
        off = [cell not in near for cell in _steps(line)]
        runs = [(sum(1 for _ in run), is_off) for is_off, run in groupby(off)]
        longest = max((count for count, is_off in runs if is_off), default=0)
        if not longest or len(line) < 3:
            return []
        before = sum(count for count, _ in runs[: runs.index((longest, True))])
        stop = _index_along(line, (before + longest / 2) * STEP_METRES)
        stop = min(stop, len(line) - 2)
        found = []
        for part in (line[: stop + 1], line[stop:]):
            leg = self._route(part[0], part[-1])
            if not leg.seconds:
                return []
            if not self.blocked([leg]):
                found.append(leg)
            elif more and (parts := self._unaided(part, leg.line, more - 1)):
                found += parts
            else:
                return []
        return found

    def blocked(self, legs: Sequence[Leg]) -> tuple[Point, ...]:
        """Where this way uses a road that the ride can't use."""
        line = _line(legs)
        closed = [self.unusable[name].point for name in passes_on(line, self.unusable)]
        road, _ = on_the_way(line, self.closures)
        if self.height and may_be_high(line, self.height):
            crossed = [self.passes[name].point for name in passes_on(line, self.passes)]
            unknown = unknown_heights(spots(legs, self.height), crossed)
            self.has_unknown_height |= bool(unknown)
            closed += [one.point for one in unknown]
        return ridden_places(line, closed, road)


def riding_quality(found: Suggestion) -> float:
    """Higher is better. A pass counts as much as 100 degrees of bends per kilometre."""
    return len(found.passes) + _turning(_line(found.legs)) / 100


def _joined(legs: Sequence[Leg]) -> Leg:
    if len(legs) == 1:
        return legs[0]
    line = [legs[0].line[0], *(point for leg in legs for point in leg.line[1:])]
    metres, seconds = sum(leg.metres for leg in legs), sum(leg.seconds for leg in legs)
    return Leg(metres, seconds, tuple(line))


def _line(legs: Iterable[Leg]) -> list[Point]:
    return [point for leg in legs for point in leg.line]


def _on_the_way(avoid: Sequence[Point], a: Point, b: Point) -> list[Point]:
    """The engine takes only some, and each one costs time. Finished loops are checked for all."""
    most = MOST_DETOUR * distance_metres(a, b) + NEAR_METRES
    around = [(distance_metres(a, point) + distance_metres(point, b), point) for point in avoid]
    return [point for metres, point in sorted(around, key=lambda one: one[0]) if metres < most]


def _flat(point: Point, start: Point) -> _Flat:
    """Kilometres to the east and north of the start."""
    east = (point.lon - start.lon) * math.cos(math.radians(start.lat))
    return east * 111.2, (point.lat - start.lat) * 111.2


def _around(place: _Flat, flat: Sequence[_Flat], end: int) -> float:
    """Straight kilometres from the start over this place to the end."""
    return math.dist(flat[0], place) + math.dist(place, flat[end])


def _near(flat: Sequence[_Flat], most_hours: float, end: int) -> list[int]:
    reach = most_hours * REACH_PACE
    return [
        i
        for i, one in enumerate(flat)
        if min(math.dist(one, flat[0]), math.dist(one, flat[end])) > NEAREST_KM
        and _around(one, flat, end) < reach
    ]


def _guess(
    flat: Sequence[_Flat],
    near: list[int],
    first_other: int,
    end: int,
    chance: random.Random,
    tries: int = GUESSES,
) -> dict[frozenset[int], _Guess]:
    """Different loops through some passes and other places."""
    over = [i for i in near if i < first_other]
    others = [i for i in near if i >= first_other]
    found = {}
    for _ in range(tries):
        stops = chance.randint(1 if end else 2, MOST_STOPS)
        chosen = chance.sample(over, min(len(over), chance.randint(0, stops)))
        chosen += chance.sample(others, min(len(others), stops - len(chosen)))
        guess = _in_order(flat, chosen, first_other, end)
        if guess:
            found[guess.key] = guess
    return found


def _changed(
    flat: Sequence[_Flat],
    near: list[int],
    first_other: int,
    end: int,
    guess: _Guess,
    chance: random.Random,
) -> list[_Guess]:
    """The same loop without a stop, with another place instead of it, or with one more."""
    stops = list(guess.order[1:-1])

    def ordered(chosen: list[int]) -> _Guess | None:
        return _in_order(flat, chosen, first_other, end)

    found = [ordered([one for one in stops if one != left]) for left in stops]
    for stop in stops:
        closest = sorted(near, key=lambda i: math.dist(flat[i], flat[stop]))[:CLOSEST]
        for other in chance.sample(closest, min(len(closest), CHANGES)):
            if other not in stops:
                others = [other if one == stop else one for one in stops]
                found.append(ordered(others))
                if len(stops) < MOST_STOPS:
                    found.append(ordered([*stops, other]))
    return [one for one in found if one]


def _moved(
    learned: _Learned, places: list[Waypoint], guess: _Guess, first_other: int
) -> _Guess | None:
    """Like _straightened, but before any way to the stop is calculated, so it costs no routes."""
    if not learned.exits:
        return None
    order = list(guess.order)
    for number in range(1, len(order) - 1):
        before, stop, after = guess.order[number - 1 : number + 2]
        same = learned.spur(before, stop, after)
        is_known = (before, stop) in learned.steps or (stop, after) in learned.steps
        if is_known or not LEAST_MOVED <= same < LONG_SPUR:
            continue
        x, y = _cells(learned.exit(stop, before))[same - 1]
        order[number] = len(places)
        places.append(Waypoint("", Point((x + 0.5) / EAST, (y + 0.5) / NORTH)))
        learned.flat.append(_flat(places[-1].point, places[0].point))
    if order == list(guess.order):
        return None
    if any(learned.straight(way) < NEAREST_KM for way in pairwise(order)):
        return None
    return _Guess(tuple(order), sum(0 < i < first_other for i in order), guess.roundness)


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
        same = _same_road(into[::-1], out)
        if same * STEP_METRES < LEAST_SPUR:
            continue
        line = legs[number].line
        point = line[_index_along(line, same * STEP_METRES)]
        metres[number] = same * STEP_METRES
        order[number] = len(places)
        places.append(Waypoint("", point))
        learned.flat.append(_flat(point, places[0].point))
    if order == list(guess.order):
        return None
    if any(learned.straight(way) * 1000 < LEAST_SPUR for way in pairwise(order)):
        return None  # Nothing is left of it.
    for number, leg in enumerate(legs):
        length = len(steps[number]) * STEP_METRES
        left = max(0.0, 1 - (metres[number] + metres[number + 1]) / length)
        learned.hours[order[number], order[number + 1]] = leg.seconds / 3600 * left
    return _Guess(tuple(order), sum(0 < i < first_other for i in order), guess.roundness)


def _cells(way: Exit | None) -> list[_Cell]:
    return list(zip(way.squares[::2], way.squares[1::2], strict=True)) if way else []


def _same_road(back: Sequence[_Cell], out: Sequence[_Cell]) -> int:
    """For how many steps the way out of a stop uses the road of the way in, seen from the stop.

    The ride can also turn a little beyond the stop, on its way in or out.
    """
    turns = range(min(TURN, len(back), len(out)))
    return max((_same_from(back, out, *one) for i in turns for one in ((i, 0), (0, i))), default=0)


def _same_from(back: Sequence[_Cell], out: Sequence[_Cell], there: int, same: int) -> int:
    """After this many steps on both ways. Their steps drift apart, because both ways are never
    drawn exactly the same.
    """
    length = len(back)  # Only once, because this runs very often.
    for number in range(same + 1, len(out) + 1):
        if number - same > GAP + 1:
            break
        x, y = out[number - 1]
        about = there + number - same
        for off in NEAREST_FIRST:
            i = about + off
            if 0 < i <= length:
                to_x, to_y = back[i - 1]
                if -1 <= to_x - x <= 1 and -1 <= to_y - y <= 1:
                    there, same = i, number
                    break
    return min(there, same)


def _dead_ends(steps: Sequence[list[_Cell]]) -> float:
    """The metres of all long dead ends of a round trip, one way.

    At its end, a dead end can have a small loop or several branches, which are not longer than
    the road there. Without a stop in between, it is only a road with narrow bends.
    """
    road = [cell for its in steps for cell in its]
    back = road[::-1]
    stops = list(accumulate(len(its) for its in steps[:-1]))
    at: dict[_Cell, list[int]] = {}
    for i, cell in enumerate(road):
        at.setdefault(cell, []).append(i)
    found: list[tuple[int, int]] = []  # Where the way back begins, and for how many steps

    def longest(out: int) -> int:
        """The longest way back that begins here."""
        stop = max((one for one in stops if one <= out), default=0)
        x, y = road[out]
        around = (at.get((x + i, y + j), ()) for i in (-1, 0, 1) for j in (-1, 0, 1))
        most = 0
        # Up to where the ride turns, which can be a little beyond the stop.
        for into in (one for its in around for one in its if one < min(stop + TURN, out)):
            same = _same_from(back[len(road) - 1 - into :], road[out:], 0, 0)
            beyond = out - into - 2 * sum(length for begin, length in found if begin > into)
            if beyond <= max(2 * TURN, same):
                most = max(most, same)
        return most

    out = 0
    while out < len(road):
        if longest(out) * STEP_METRES >= DEAD_END:
            nearby = range(out, min(out + TURN, len(road)))
            length, out = max((longest(one), one) for one in nearby)
            found.append((out, length))
            out += length
        out += 1
    return sum(length for _, length in found) * STEP_METRES


def _index_along(line: Sequence[Point], metres: float) -> int:
    """The first corner of the line that is at least this far along."""
    for i, (a, b) in enumerate(pairwise(line), start=1):
        metres -= distance_metres(a, b)
        if metres <= 0:
            return i
    return len(line) - 1


def _in_order(
    flat: Sequence[_Flat], chosen: list[int], first_other: int, end: int = 0
) -> _Guess | None:
    """As a round trip or on the way to the end. Nothing if it is too flat or too close together."""
    if end:
        return _one_way(flat, chosen, first_other, end)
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
    if min(lengths) < NEAREST_KM:
        return None
    area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in ways)) / 2
    roundness = 4 * math.pi * area / sum(lengths) ** 2
    if roundness < LEAST_ROUND:
        return None
    return _Guess(order, sum(i < first_other for i in chosen), roundness)


def _one_way(flat: Sequence[_Flat], chosen: list[int], first_other: int, end: int) -> _Guess | None:
    """In the order in which they get closer to the end."""
    east, north = flat[end]
    order = (0, *sorted(chosen, key=lambda i: flat[i][0] * east + flat[i][1] * north), end)
    if not chosen or min(math.dist(flat[a], flat[b]) for a, b in pairwise(order)) < NEAREST_KM:
        return None
    return _Guess(order, sum(i < first_other for i in chosen), ROUNDEST)


def exits_of(
    places: Sequence[Point], router: Router, passes: Mapping[str, Pass], height: Height
) -> dict[Point, list[Exit]]:
    """For each place, how the usual way begins to the closest other one on every side."""
    crossed = [one.point for one in passes.values()]
    found: dict[Point, list[Exit]] = {}
    for place in places:
        closest: dict[int, tuple[float, float, Point]] = {}
        for other in places:
            to = _flat(other, place)
            kilometres = math.hypot(*to)
            if EXIT_KM[0] < kilometres < EXIT_KM[1]:
                angle = math.atan2(to[1], to[0])
                side = round(angle / math.tau * EXIT_SECTORS) % EXIT_SECTORS
                closest[side] = min(
                    closest.get(side, (math.inf, 0.0, other)), (kilometres, angle, other)
                )
        found[place] = []
        for _, angle, other in closest.values():
            try:
                (leg,) = router.route([place, other])
            except NoRouteError:
                continue
            is_high = may_be_high(leg.line, height) and bool(
                unknown_heights(spots([leg], height), crossed)
            )
            squares = [part for cell in _steps(leg.line)[:EXIT_STEPS] for part in cell]
            on_it = frozenset(passes_on(leg.line, passes))
            found[place].append(Exit(angle, on_it, is_high, squares))
    return found


def _learn(
    learned: _Learned, guess: _Guess, legs: Sequence[Leg], steps_of: Sequence[list[_Cell]]
) -> tuple[frozenset[_Cell], float]:
    """The squares that the loop touches, and how much of it is ridden twice."""
    ways = guess.ways
    steps = [cell for its in steps_of for cell in its]
    leg_of = [number for number, its in enumerate(steps_of) for _ in its]
    for way, leg, its in zip(ways, legs, steps_of, strict=True):
        learned.hours[way] = leg.seconds / 3600
        learned.steps[way] = its
        learned.see(way)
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
        lon, lat = passes[name].point
        # Flat, because the exact distance is slow and doesn't matter here.
        return min(
            range(len(line)),
            key=lambda i: math.hypot((line[i].lon - lon) * 0.6845, line[i].lat - lat),
        )

    return tuple(sorted(names, key=reached))


def _named(
    found: Suggestion,
    passes: Mapping[str, Pass],
    places: Sequence[Waypoint],
    end: int,
    towns: Sequence[Town] = (),
    used: Collection[str] = (),
) -> Suggestion:
    """With its passes in riding order, and a name that no other one has."""
    start = places[0].point
    crossed = _in_riding_order(found.passes, passes, _line(found.legs))
    stops = [_flat(stop.point, start) for stop in found.stops]
    names = [passes[one].name for one in crossed]
    through = _towns_on(_line(found.legs), towns)
    if found.loop.id == "direct":
        name = DIRECT
    elif not end:
        name = _unused(_names("Round trip", names, through, _name(names, stops)), used)
    else:
        # Seen from the middle, because all of them lead towards the end.
        east, north = (value / 2 for value in _flat(places[end].point, start))
        usual = _name(names, [(x - east, y - north) for x, y in stops], "Way", "through")
        name = _unused(_names("Way", names, through, usual), used)
    return replace(found, loop=replace(found.loop, name=name, passes=crossed), passes=crossed)


def _towns_on(line: Sequence[Point], towns: Sequence[Town]) -> list[tuple[Town, float]]:
    """The largest first, then those far from the start, each with how far along the way it is."""
    near = Nearby(line, TOWN_METRES)
    found = [
        (town, metres)
        for town in towns
        if (metres := near.metres_until(town.point)) is not None
        and min(distance_metres(town.point, end) for end in (line[0], line[-1])) > HOME_METRES
    ]
    return sorted(
        found, key=lambda one: (one[0].size, distance_metres(one[0].point, line[0])), reverse=True
    )


def _names(
    what: str, passes: Sequence[str], towns: Sequence[tuple[Town, float]], usual: str
) -> Iterator[str]:
    """The best first. The last one always works together with a number."""
    if passes:
        yield usual
        for town, _ in towns:
            yield f"{usual}, via {town.name}"
    else:
        far = max((metres for _, metres in towns), default=0.0) / 4
        for pair in combinations(towns, 2):
            (a, before), (b, after) = sorted(pair, key=lambda one: one[1])
            if after - before > far and a.name != b.name:
                yield f"{what} through {a.name} and {b.name}"
        for town, _ in towns:
            yield f"{what} through {town.name}"
        yield usual
    for number in count(2):
        yield f"{usual} ({number})"


def _unused(names: Iterable[str], used: Collection[str]) -> str:
    return next(name for name in names if name not in used)


def _name(
    passes: list[str], stops: Sequence[_Flat], what: str = "Round trip", where: str = "to"
) -> str:
    if not passes:
        # Not "without passes", because Dryline doesn't know all of them.
        turned = math.atan2(sum(east for east, _ in stops), sum(north for _, north in stops))
        return f"{what} {where} the {DIRECTIONS[round(turned / math.tau * 8) % 8]}"
    if len(passes) == 1:
        return f"{what} over {passes[0]}"
    if len(passes) > 3:
        return f"{what} over {', '.join(passes[:3])} and more"
    return f"{what} over {', '.join(passes[:-1])} and {passes[-1]}"


def _steps_of(stops: Sequence[Point], router: Router) -> list[_Cell]:
    """Nothing if there is no way any more. Then it can't be found again either."""
    check_length(stops)
    try:
        return _steps(_line(router.route(stops)))
    except NoRouteError:
        return []


def _is_different(road: _Road, taken: Iterable[_Road]) -> bool:
    """Whether it shares less than half with each of the others, and they with it."""
    return all(
        _same(road.cells, other.wide) < MOST_SAME and _same(other.cells, road.wide) < MOST_SAME
        for other in taken
    )


def _same(cells: Collection[_Cell], wide: Set[_Cell]) -> float:
    return sum(cell in wide for cell in cells) / max(1, len(cells))


def _wide(cells: Iterable[_Cell]) -> set[_Cell]:
    """With the squares around, because the steps along the same road can start elsewhere."""
    return {(x + i, y + j) for x, y in cells for i in (-1, 0, 1) for j in (-1, 0, 1)}


def _different(found: list[_Found]) -> tuple[Suggestion, ...]:
    """The best ones that are mostly on other roads than those before."""
    chosen: list[_Found] = []
    for one in sorted(found, key=lambda one: one.quality, reverse=True):
        if len(chosen) < SUGGESTED and all(
            len(one.cells & other.cells) < len(one.cells) / 2 for other in chosen
        ):
            chosen.append(one)
    return tuple(one.suggestion for one in chosen)
