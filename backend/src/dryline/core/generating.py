"""Makes round trips and ways to another place for the rider's start and times (FR2, FR5).

For round trips, it first searches a small network of real roads, see `network.py`. If that isn't
enough, it guesses many loops from straight lines, lets the engine calculate the most promising
ones, and learns from each how long its parts take and which of them share a road.
"""

import math
import random
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence, Set
from dataclasses import dataclass, field, replace
from datetime import timedelta
from itertools import accumulate, combinations, count, groupby, pairwise

from dryline.core.closures import Closure, on_the_way, ridden_places
from dryline.core.content import KnownStatus, Loop, Pass, Waypoint, distance_metres, passes_on
from dryline.core.judging import Height, heights_along, may_be_high, spots, unknown_heights
from dryline.core.near import Nearby
from dryline.core.network import (
    MOST_SHARED_OUT,
    Link,
    Pieced,
    Pieces,
    RoundTrip,
    Way,
    choose,
    round_trips,
)
from dryline.core.own import check_length
from dryline.core.places import Town
from dryline.core.planning import Ride, Suggestion, Suggestions, default_breaks
from dryline.core.routing import Expecting, Leg, NoRouteError, Point, Router
from dryline.core.squares import (
    STEP_METRES,
    Cell,
    is_joined,
    out_metres,
    same,
    same_from,
    squares,
    wide,
)

LEAST_OF_MAXIMUM = 0.85  # FR2
# FR2: round trips aim at these parts of the longest riding time in turn, the full one first.
AIMS = (1.0, 0.75, 0.5)
SHORTEST = 0.45  # Of the maximum, for round trips
WANTED = 5  # Different round trips in one answer
MOST_SAME = 0.49
MOST_SAME_IF_SHORT = 0.8  # With fewer than WANTED, a similar ride is better than none.
# Below, round trips that look like several rides joined together fill the list, and then rides to
# a pass and back on the same road.
LEAST_RIDES = 3
# Without the road out of the valley. The gate of milestone 5 allows 0.25, and this measure is a
# little rough.
MOST_REPEATED = 0.23
SUGGESTED = 3  # Ways to another place
DIRECT = "Direct way"
DESCRIPTION = "Made by Dryline for your start and times. Nobody has checked these roads by hand."

PLACES = 22  # Passes in the network, and as many fuel stations
LOOKED_AHEAD = 3  # Of these places, while two routes are calculated at once
PLACES_TRIED = 80  # Of each kind, because many can't be reached in winter.
FEWEST_PLACES = 3  # With fewer, the guesses find more.
FARTHEST = 0.6  # Of the longest time, from the start and between two places
APART_KM = 1.2  # Between two fuel stations, for each hour of riding
BETWEEN = 0.8  # Two places have no link if the ways past a third one are about as straight.
HIGH_STATION = 1350.0  # Metres. The finished ride would be refused as unknown high road.
ROUNDS = 6  # Of choosing again, if a ride fails on its real roads
LONGEST_BACK = timedelta(hours=5)  # To a pass and back
MOST_PASSES_BACK = 2  # More on the way don't make it better.
HOUR_BACK = 1.5  # How much an hour counts against such a ride, because a pass close by is better.
SAME_WAY_HOME = 0.9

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
TURN = 10  # Steps to turn beyond the stop
CHANGES = 5  # Of those, tried for each stop
USED = 5.0  # How much a loop counts less if all of its ways are in another one
LOCAL = 2.0  # How much more the pace around a place counts than that of the whole area
HOUR = timedelta(hours=1)
STRAIGHTEST_PACE = 60.0  # Straight kilometres per hour. No way is faster.
REACH_PACE = 31.0  # Straight kilometres per hour of riding. Places beyond are too far.
FIRST_PACE = 25.0  # The usual one. Learned again for each rider.
NEAREST_KM = 3.0  # From the start, and between two stops
ROUNDEST = 0.6  # 1 is a circle, 0 is there and back on the same way.
LEAST_ROUND = 0.25

MOST_DETOUR = 1.3  # A way rarely leads over a pass that is further off than this,
NEAR_METRES = 5_000.0  # plus this.


TOWN_METRES = 400.0  # From the way to the middle of a town in its name
HOME_METRES = 5_000.0  # Towns closer to the start say little.

MOST_SHOWN_STEPS = 150_000  # 15,000 km, or 40 rides of 8 hours. They need the most memory.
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

type _Flat = tuple[float, float]


@dataclass(frozen=True, slots=True)
class Shown:
    """A loop that the rider sees already. The stops are without the start and the end."""

    name: str
    stops: tuple[Point, ...]
    is_picked: bool = False  # By hand, so it doesn't come from a search before


@dataclass(frozen=True, slots=True)
class _Guess:
    order: tuple[int, ...]  # From the start to the end, which is the start again for a round trip
    passes: int
    roundness: float
    # Worked out only once, because the next guess is chosen from hundreds, again and again.
    key: frozenset[int] = field(init=False)
    ways: tuple[Way, ...] = field(init=False)
    most: float = field(init=False)  # Its score if everything else about it is perfect

    def __post_init__(self) -> None:
        object.__setattr__(self, "key", frozenset(self.order))
        object.__setattr__(self, "ways", tuple(pairwise(self.order)))
        most = 0.35 * min(self.passes, 4) + 1.5 * min(self.roundness, ROUNDEST)
        object.__setattr__(self, "most", most)


@dataclass(frozen=True, slots=True)
class _Road:
    """The squares of a loop, in riding order and without the road out of the valley, and those on
    and around the whole loop.
    """

    cells: list[Cell]
    wide: Set[Cell]


@dataclass(slots=True)
class _Learned:
    """What the calculated loops showed about ways that other guesses also use."""

    flat: list[_Flat]
    new: float = 0.0  # How much a way counts against a guess if it isn't calculated yet
    avoid: Sequence[_Flat] = ()  # Passes that count against a guess if they are on its way
    risky: dict[Way, bool] = field(default_factory=dict)
    pace: float = FIRST_PACE
    hours: dict[Way, float] = field(default_factory=dict)
    paces: dict[int, float] = field(default_factory=dict)  # Around a place
    shared: dict[tuple[Way, Way], float] = field(default_factory=dict)  # Hours, both ways
    steps: dict[Way, Sequence[Cell]] = field(default_factory=dict)
    taken: set[Cell] = field(default_factory=set)  # The roads of the loops in the answer
    used: dict[Way, float] = field(default_factory=dict)  # Hours on those roads

    def ride_hours(self, guess: _Guess, known: dict[Way, float]) -> float:
        """Adds the ways to those known, because many guesses share them."""
        for way in guess.ways:
            if way not in known:
                known[way] = self.hours.get(way) or self.straight(way) / self._pace(way)
        return sum([known[way] for way in guess.ways])  # A list is faster here.

    def straight(self, way: Way) -> float:
        return math.dist(self.flat[way[0]], self.flat[way[1]])

    def _pace(self, way: Way) -> float:
        """Mountains are slower than flat land, so ways around the same places say most."""
        known = [self.paces[place] for place in way if place in self.paces]
        return (self.pace + LOCAL * sum(known)) / (1 + LOCAL * len(known))

    def take(self, road: _Road) -> None:
        """Ways on the roads of this loop count less from now on."""
        self.taken |= road.wide
        for way in self.steps:
            self.see(way)

    def see(self, way: Way) -> None:
        self.used[way] = self.hours[way] * same(self.steps[way], self.taken)

    def is_risky(self, way: Way) -> bool:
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
        known: dict[Way, float],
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
        unknown = [way for way in guess.ways if way not in self.hours]
        repeated = sum(self.shared.get(pair, 0.0) for pair in combinations(guess.ways, 2)) / hours
        return (
            score
            - self.new * len(unknown)
            - HURRIED_RISK * sum(map(self.is_risky, unknown))
            - 6 * max(0.0, repeated - 0.1)
            - USED * sum(self.used.get(way, 0.0) for way in guess.ways) / hours
        )

    def best(self, guesses: Iterable[_Guess], most_hours: float) -> _Guess:
        most = -math.inf
        known: dict[Way, float] = {}  # Only for this round, because each new loop changes them.
        for guess in guesses:
            score = self.score(guess, most_hours, known, most)
            if score > most:
                best, most = guess, score
        return best


@dataclass(frozen=True, slots=True)
class _Ridden:
    """A round trip from the network on its real roads."""

    guess: _Guess
    parts: Sequence[list[Leg]]
    legs: Sequence[Leg]
    steps: list[list[Cell]]
    cells: frozenset[Cell]
    repeated: float
    riding: timedelta
    is_joined: bool


@dataclass(frozen=True, slots=True)
class _Found:
    suggestion: Suggestion
    cells: frozenset[Cell]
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
    first: Callable[[Suggestions], None] | None = None,
) -> Suggestions:
    """Some different round trips, or the direct way to the end and some using the time for better
    roads. If the direct way takes too long, it is the only answer.

    Never over a closed pass, and over one without a current status, or over a high road that isn't
    known at all, only if the rider wants that (FR21, FR22).

    Those that are shown already count as found, so the answer has others (FR2).
    The more riders wait, the less it tries, so that the queue gets shorter again (QR3).

    `first` gets the round trips from the network at once, if it then still looks for more. The
    answer has them too, in the same order before all others.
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
        return _finished(roads, ride, guess.ways, parts, name)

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
    spare: list[tuple[list[list[Cell]], _Found]] = []
    # Those that look like several rides joined together
    joined_trips: list[RoundTrip] = []
    joined: list[tuple[list[list[Cell]], _Found]] = []
    has_joined = False
    if end and (way := roads.along((0, end))):
        guess = _Guess((0, end), 0, ROUNDEST)
        if one := ready(guess, [way], "direct"):
            if one.riding > most:
                # A little more, because the straight distances are rough.
                kilometres = 1.05 * sum(leg.metres for leg in one.legs) / 1000
                return Suggestions(
                    (), (_named(one, passes, places, end),), (), (), avoids_unknown(kilometres)
                )
            leg, steps_direct = roads.whole((0, end))
            cells, _ = _learn(learned, guess, [leg], [steps_direct])
            direct.append(_Found(one, cells, math.inf))
            tried.add(guess.key)
            guesses.pop(guess.key, None)
    taken: list[_Road] = []
    pieces = Pieces()
    pieced: list[Pieced] = []  # The same roads as in the network
    is_first = all(one.is_picked for one in shown)
    needs_full = not end and len(shown) < WANTED  # Later answers don't need one any more.
    trips = []
    if not end:
        size = 2 * PLACES // (2 + others_waiting)
        links = (
            _links(roads, near, first_other, flat, most_hours, size)
            if size >= FEWEST_PLACES
            else {}
        )
        trips = round_trips(links, flat, pieces, most_hours, SHORTEST, MOST_REPEATED, AIMS)

    def take(road: _Road, legs: Sequence[Leg]) -> None:
        taken.append(road)
        learned.take(road)
        whole = pieces.on(_line(legs))
        out = pieces.on(legs[0].line) & pieces.on(legs[-1].line) if len(legs) > 2 else 0
        pieced.append(Pieced(whole, whole & ~out, len(road.cells)))

    steps_left = MOST_SHOWN_STEPS
    for loop in shown:
        if steps_left <= 0:
            break  # A new loop can then be like one of the others.
        if legs_shown := _legs_of([ride.start, *loop.stops, ride.end or ride.start], router):
            steps_shown = [squares(leg.line) for leg in legs_shown]
            steps_left -= sum(map(len, steps_shown))
            has_joined |= not end and is_joined([cell for its in steps_shown for cell in its])
            take(_road(steps_shown, is_round=not end), legs_shown)

    def fill(
        spare: list[tuple[list[list[Cell]], _Found]], wanted: int
    ) -> list[tuple[_Road, _Found]]:
        """As many as are missing, those with the shortest dead ends first."""
        chosen: list[tuple[_Road, _Found]] = []
        others = list(taken)
        for cells, other in sorted(spare, key=lambda one: one[1].suggestion.dead_end_metres):
            if len(found) + len(chosen) >= wanted:
                break
            road = _road(cells)
            if _is_different(road, others):
                chosen.append((road, other))
                others.append(road)
        return chosen

    names = count()

    def ridden(trip: RoundTrip) -> _Ridden | None:
        """The finished ride, which can differ a little. Nothing if it isn't good enough."""
        guess = _Guess(trip.order, 0, ROUNDEST)
        roads.expect(guess.ways)
        parts = [roads.along(way) for way in guess.ways]
        if not all(parts):
            return None
        whole = [roads.whole(way) for way in guess.ways]
        legs, steps = [leg for leg, _ in whole], [its for _, its in whole]
        cells, repeated = _learn(learned, guess, legs, steps)
        riding = timedelta(seconds=sum(leg.seconds for leg in legs))
        out = 2 * out_metres(steps) / STEP_METRES / sum(map(len, steps))
        if (
            not SHORTEST * most <= riding <= most
            or out > MOST_SHARED_OUT
            or repeated - out > MOST_REPEATED * (1 - out)
        ):
            return None
        joined = trip.is_joined or is_joined([cell for its in steps for cell in its])
        return _Ridden(guess, parts, legs, steps, cells, repeated, riding, joined)

    def add_trips(
        trips: list[RoundTrip], wanted: int, most_same: float, *, may_join: bool = False
    ) -> list[RoundTrip]:
        """Those that weren't added, but only because they are like others."""
        nonlocal needs_full
        similar = []
        for _ in range(ROUNDS):
            if len(found) >= wanted:
                break
            chosen = choose(
                trips,
                pieced,
                wanted - len(found),
                most_same,
                AIMS,
                LEAST_OF_MAXIMUM if needs_full else None,
            )
            if needs_full and not may_join and all(one.use < LEAST_OF_MAXIMUM for one in chosen):
                chosen = chosen[: wanted - len(found) - 1]  # The guesses may find a longer one.
            if not chosen:
                break
            trips = [one for one in trips if one not in chosen]
            for trip in chosen:
                its = ridden(trip)
                if not its:
                    continue
                if its.is_joined and not may_join:
                    joined_trips.append(trip)
                    continue
                road = _road(its.steps)
                if not _is_different(road, taken, most_same):
                    similar.append(trip)
                    continue
                one = ready(its.guess, its.parts, f"network-{len(shown)}-{next(names)}")
                if not one:
                    continue
                metres = _dead_ends([squares(leg.line) for part in its.parts for leg in part])
                back = _out_and_back(its.steps, metres, its.repeated)
                one = replace(one, dead_end_metres=back)
                if metres:
                    ends = joined if its.is_joined else spare
                    ends.append((its.steps, _Found(one, its.cells, 0.0)))
                    continue
                found.append(_Found(one, its.cells, riding_quality(one)))
                take(road, its.legs)
                needs_full = needs_full and its.riding < LEAST_OF_MAXIMUM * most
        return similar + trips

    used = {one.name for one in shown}
    made: list[Suggestion] = []

    def answer(chosen: Sequence[Suggestion]) -> Suggestions:
        """Those that were named before keep their names."""
        for one in chosen[len(made) :]:
            made.append(_named(one, passes, places, end, towns, used))
            used.add(made[-1].loop.name)
        return Suggestions(tuple(made), (), (), (), avoids_unknown(most_hours * REACH_PACE))

    if not has_joined:
        # One of them may stay if no other ride has as many passes. If only one that shares its road
        # out has as many, the joined one is still better.
        def rank(one: RoundTrip) -> tuple[float, ...]:
            return -one.passes, 1 if one.is_joined else 2 * (one.out > 0), -one.quality

        for trip in sorted(trips, key=rank):
            if not trip.passes:
                break
            if its := ridden(trip):
                if its.is_joined and not trip.is_joined:
                    continue  # Its place among those with as many passes was wrong.
                if its.is_joined:
                    add_trips([trip], 1, MOST_SAME, may_join=True)
                if found or not its.is_joined:
                    break
    joined_trips += [one for one in trips if one.is_joined]
    trips = [one for one in trips if not one.is_joined]
    trips = add_trips(trips, enough, MOST_SAME)
    if first and not end and 0 < len(found) < enough:
        first(answer([one.suggestion for one in found]))
    is_hard = is_filling = False
    for number in range(most_calculated):
        if not guesses or len(found) >= enough or (end and found and number >= CALCULATED):
            break
        # Later answers often fail at first because the loops are like those shown.
        has_any = bool(found or spare)
        if not end and not has_any and number == NO_EASY_ONE and (is_hurried or is_first):
            if is_hurried:
                break
            is_hard = True
            # Going around a pass may be the only way. The routes so far are known already.
            learned, guesses, tried = _Learned(flat), longest, set()
            for road in taken:
                learned.take(road)
            aims = (1.0,)
        if (not end and has_any and roads.asked >= most_routes) or (
            is_hard and not has_any and number >= HARD_CALCULATED
        ):
            break
        if spare and (roads.asked >= FILLING * most_routes or number >= FILLING * most_calculated):
            filling = fill(spare, enough)
            if is_filling and len(found) + len(filling) >= enough:
                break
            if not is_filling and len(found) + len(filling) < enough:
                is_filling = True
                for road, _ in filling:
                    learned.take(road)  # Looks for others, but a clean loop can still replace it.
        needs_full = needs_full and number < FULL_CALCULATED
        # Until there is one that uses the whole time, every second try is for it.
        turn = 0 if needs_full and number % 2 == 0 else number % len(aims)
        best = learned.best(guesses.values(), most_hours * aims[turn])
        del guesses[best.key]
        tried.add(best.key)
        roads.expect(best.ways)
        dead_end = next((way for way in best.ways if not roads.along(way)), None)
        if dead_end:
            learned.hours[dead_end] = math.inf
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
            road = _road(steps)
            if not _is_different(road, taken):
                continue
        if one := ready(best, parts, f"generated-{len(shown)}-{number}"):
            if not end:
                metres = _dead_ends([squares(leg.line) for its in parts for leg in its])
                one = replace(one, dead_end_metres=_out_and_back(steps, metres, repeated))
                if is_joined([cell for its in steps for cell in its]):
                    joined.append((steps, _Found(one, cells, 0.0)))
                    continue
                if metres:
                    spare.append((steps, _Found(one, cells, 0.0)))
                    if is_filling:
                        learned.take(road)
                    continue
            found.append(_Found(one, cells, riding_quality(one) - 4 * repeated))
            needs_full = needs_full and not is_full
            if not end:
                take(road, legs)
    for road, other in fill(spare, enough):
        found.append(other)
        take(road, other.suggestion.legs)
    needs_full = False
    if not end:
        trips = add_trips(trips, enough, MOST_SAME)
        if is_first:
            add_trips(trips, WANTED - len(shown), MOST_SAME_IF_SHORT)
        least = LEAST_RIDES - len(shown)
        rest = add_trips(joined_trips, least, MOST_SAME, may_join=True)
        if is_first:
            add_trips(rest, least, MOST_SAME_IF_SHORT, may_join=True)
        for road, other in fill(spare + joined, least):
            found.append(other)
            take(road, other.suggestion.legs)
    if not end and is_first and len(found) < least:
        for most_same in (MOST_SAME, MOST_SAME_IF_SHORT):
            passes_near = (
                i
                for i in near
                # While others wait, only on ways that are known already once it asked enough.
                if i < first_other
                and (not is_hurried or roads.asked < most_routes or (0, i) in roads.usual)
            )
            for goal, there in _best_passes(roads, passes_near, flat, most):
                if len(found) >= least:
                    break
                back = roads.along((goal, 0))
                road = _Road(roads.whole((0, goal))[1], wide(roads.whole((0, goal))[1]))
                if (
                    not _is_different(road, taken, most_same)
                    or not back
                    or same(roads.whole((goal, 0))[1], road.wide) < SAME_WAY_HOME
                ):
                    continue
                one = ready(_Guess((0, goal, 0), 1, 0.0), [there, back], f"back-{goal}")
                if one and SHORTEST * most <= one.riding <= most:
                    metres = sum(leg.metres for leg in one.legs) / 2
                    found.append(_Found(replace(one, dead_end_metres=metres), frozenset(), 0.0))
                    take(road, there)
    return answer(_different(direct + found) if end else [one.suggestion for one in found])


@dataclass(slots=True)
class _Roads:
    """The ways between places, without any road that this ride can't use. Each is asked once."""

    router: Router
    places: Sequence[Waypoint]
    passes: Mapping[str, Pass]
    unusable: Mapping[str, Pass]
    closures: Sequence[Closure]
    height: Height | None  # None: unknown high roads are fine.
    known: dict[Way, list[Leg]] = field(default_factory=dict)
    usual: dict[Way, tuple[Leg | None, tuple[Point, ...]]] = field(default_factory=dict)
    joined: dict[Way, tuple[Leg, list[Cell]]] = field(default_factory=dict)
    has_unknown_height: bool = False  # On any way so far
    asked: int = 0  # Routes, which take most of the time

    def expect(self, ways: Iterable[Way]) -> None:
        """They are asked for soon. This changes how long it takes, and nothing else (QR2)."""
        new = [way for way in ways if way not in self.usual]
        self._expect((self.places[a].point, self.places[b].point) for a, b in new)

    def _expect(self, ways: Iterable[tuple[Point, Point]]) -> None:
        if isinstance(self.router, Expecting):
            self.router.expect(ways)

    def along(self, way: Way) -> list[Leg]:
        """The way in as few parts as needed. Empty if there is none."""
        if way not in self.known:
            try:
                self.known[way] = self._find(way)
            except NoRouteError:
                self.known[way] = []
        return self.known[way]

    def direct(self, way: Way) -> Leg | None:
        """The engine's usual way. Nothing if there is none, or if this ride can't use it."""
        leg, blocked = self._usual(way)
        return None if blocked else leg

    def _usual(self, way: Way) -> tuple[Leg | None, tuple[Point, ...]]:
        """With the places that this ride can't use."""
        if way not in self.usual:
            try:
                a, b = (self.places[i].point for i in way)
                leg = self._route(a, b)
            except NoRouteError:
                self.usual[way] = None, ()
            else:
                # Without any time, both are on the same spot.
                self.usual[way] = (leg, self.blocked([leg])) if leg.seconds else (None, ())
        return self.usual[way]

    def whole(self, way: Way) -> tuple[Leg, list[Cell]]:
        """All parts of a way that exists as one, with its squares."""
        if way not in self.joined:
            leg = _joined(self.along(way))
            self.joined[way] = leg, squares(leg.line)
        return self.joined[way]

    def _route(self, a: Point, b: Point, avoid: Sequence[Point] = ()) -> Leg:
        self.asked += 1
        (leg,) = self.router.route([a, b], avoid)
        return leg

    def _find(self, way: Way) -> list[Leg]:
        leg, blocked = self._usual(way)
        if not leg:
            return []
        a, b = (self.places[i].point for i in way)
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
        near = {(x + i, y + j) for x, y in squares(usual) for i in (-1, 0, 1) for j in (-1, 0, 1)}
        off = [cell not in near for cell in squares(line)]
        runs = [(sum(1 for _ in run), is_off) for is_off, run in groupby(off)]
        longest = max((count for count, is_off in runs if is_off), default=0)
        if not longest or len(line) < 3:
            return []
        before = sum(count for count, _ in runs[: runs.index((longest, True))])
        stop = _index_along(line, (before + longest / 2) * STEP_METRES)
        stop = min(stop, len(line) - 2)
        found = []
        parts = line[: stop + 1], line[stop:]
        self._expect((part[0], part[-1]) for part in parts)
        for part in parts:
            leg = self._route(part[0], part[-1])
            if not leg.seconds:
                return []
            if not self.blocked([leg]):
                found.append(leg)
            elif more and (smaller := self._unaided(part, leg.line, more - 1)):
                found += smaller
            else:
                return []
        return found

    def blocked(self, legs: Sequence[Leg], *, is_finished: bool = False) -> tuple[Point, ...]:
        """Where this way uses a road that the ride can't use."""
        line = _line(legs)
        closed = [self.unusable[name].point for name in passes_on(line, self.unusable)]
        road, _ = on_the_way(line, self.closures)
        if self.height and may_be_high(line, self.height):
            crossed = [self.passes[name].point for name in passes_on(line, self.passes)]
            places = spots(legs, self.height) if is_finished else heights_along(line, self.height)
            unknown = [one.point for one in unknown_heights(places, crossed)]
            self.has_unknown_height |= bool(unknown)
            closed += unknown
        return ridden_places(line, closed, road)


def _finished(
    roads: _Roads, ride: Ride, ways: Sequence[Way], parts: Sequence[list[Leg]], name: str
) -> Suggestion | None:
    every = tuple(leg for its in parts for leg in its)
    if roads.blocked(every, is_finished=True):
        return None
    line = _line(every)
    crossed = passes_on(line, roads.passes)
    _, possible = on_the_way(line, roads.closures)
    stops: list[Waypoint] = []
    for way, its in zip(ways, parts, strict=True):
        stops += [Waypoint("", leg.line[-1]) for leg in its[:-1]] + [roads.places[way[1]]]
    between = tuple(stops[:-1])
    loop = Loop(name, "", DESCRIPTION, False, crossed, between)
    riding = timedelta(seconds=sum(leg.seconds for leg in every))
    breaks = default_breaks(riding) if ride.breaks is None else ride.breaks
    return Suggestion(loop, crossed, every, riding, breaks, between, possible)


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


def _links(
    roads: _Roads,
    near: Sequence[int],
    first_other: int,
    flat: Sequence[_Flat],
    most_hours: float,
    size: int,
) -> dict[Way, Link]:
    """The network: the nearest places that the start can reach, and the usual ways between them."""

    def reached(kind: Iterable[int], apart: float = 0.0) -> list[int]:
        nearest = sorted(kind, key=lambda i: math.dist(flat[i], flat[0]))
        got: list[int] = []

        def fits(i: int, others: Iterable[int]) -> bool:
            height = roads.height and roads.height(roads.places[i].point) if apart else None
            return (height or 0) <= HIGH_STATION and all(
                math.dist(flat[i], flat[one]) >= apart for one in others
            )

        def next_ones(at: int) -> list[int]:
            """If each of them can be reached. Only a few, because that isn't sure."""
            found: list[int] = []
            for i in nearest[at:]:
                if len(found) == LOOKED_AHEAD or len(got) + len(found) == size:
                    break
                if fits(i, (*over, *got, *found)):
                    found.append(i)
            return found

        tried = 0
        for at, i in enumerate(nearest):
            if len(got) == size or tried == PLACES_TRIED:
                break
            if apart and not fits(i, (*over, *got)):
                continue
            tried += 1
            roads.expect((0, one) for one in next_ones(at))
            leg = roads.direct((0, i))
            if leg and leg.seconds < FARTHEST * most_hours * 3600:
                got.append(i)
        return got

    over: list[int] = []
    over = reached(i for i in near if i < first_other)
    over += reached((i for i in near if i >= first_other), APART_KM * most_hours)
    ways = [(0, i) for i in over]
    for a, b in combinations(sorted(over), 2):
        far = math.dist(flat[a], flat[b])
        if NEAREST_KM < far < FARTHEST * most_hours * REACH_PACE and not any(
            math.dist(flat[a], flat[k]) ** 2 + math.dist(flat[k], flat[b]) ** 2 < BETWEEN * far**2
            for k in over
            if k not in (a, b)
        ):
            ways.append((a, b))
    roads.expect(ways)
    legs = {way: leg for way in ways if (leg := roads.direct(way))}
    # Where the way to a place ends on the road, because the place can be beside it.
    at = {i: wide(squares(legs[0, i].line[-1:])) for i in over}
    found = {}
    for way, leg in legs.items():
        on = frozenset(squares(leg.line))
        found[way] = Link(
            leg.seconds / 3600,
            leg.metres,
            leg.line,
            _turning(leg.line) / 100,
            frozenset(passes_on(leg.line, roads.passes)),
            frozenset(i for i in over if i not in way and not at[i].isdisjoint(on)),
        )
    return found


class _AnyRoad(_Roads):
    """Every way can be ridden."""

    __slots__ = ()

    def blocked(self, legs: Sequence[Leg], *, is_finished: bool = False) -> tuple[Point, ...]:
        return ()


def flat_from(start: Point, places: Iterable[Waypoint]) -> list[_Flat]:
    return [_flat(one.point, start) for one in places]


def network(
    router: Router,
    places: Sequence[Waypoint],  # The start, the passes, and then others
    first_other: int,
    flat: Sequence[_Flat],
    most_hours: float,
    size: int,
    height: Height,
) -> list[Way]:
    """The ways between the places that a search from this start would ask for."""
    roads = _AnyRoad(router, places, {}, {}, (), height)
    near = _near(flat, most_hours, 0)
    return [way for way in _links(roads, near, first_other, flat, most_hours, size) if way[0]]


def _best_passes(
    roads: _Roads, near: Iterable[int], flat: Sequence[_Flat], most: timedelta
) -> list[tuple[int, list[Leg]]]:
    """Passes for a ride there and back on the same road, with the way there. A good one close by
    comes first, because filling the time would lead far away.
    """
    longest = min(LONGEST_BACK, most)
    rated = []
    for i in near:
        hours = 2 * math.dist(flat[0], flat[i]) / STRAIGHTEST_PACE
        if hours * HOUR > longest or not (there := roads.along((0, i))):
            continue
        riding = 2 * timedelta(seconds=sum(leg.seconds for leg in there))
        if SHORTEST * most <= riding <= longest:
            line = _line(there)
            passes = min(MOST_PASSES_BACK, len(passes_on(line, roads.passes)))
            rated.append((_turning(line) / 100 + passes - HOUR_BACK * (riding / HOUR), i, there))
    return [(i, there) for _, i, there in sorted(rated, key=lambda one: one[:2], reverse=True)]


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


def _straightened(
    learned: _Learned,
    places: list[Waypoint],
    guess: _Guess,
    legs: Sequence[Leg],
    steps: Sequence[list[Cell]],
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


def _same_road(back: Sequence[Cell], out: Sequence[Cell]) -> int:
    """For how many steps the way out of a stop uses the road of the way in, seen from the stop.

    The ride can also turn a little beyond the stop, on its way in or out.
    """
    turns = range(min(TURN, len(back), len(out)))
    return max((same_from(back, out, *one) for i in turns for one in ((i, 0), (0, i))), default=0)


def _dead_ends(steps: Sequence[list[Cell]]) -> float:
    """The metres of all long dead ends of a round trip, one way.

    At its end, a dead end can have a small loop or several branches, which are not longer than
    the road there. Without a stop in between, it is only a road with narrow bends.
    """
    road = [cell for its in steps for cell in its]
    back = road[::-1]
    stops = list(accumulate(len(its) for its in steps[:-1]))
    at: dict[Cell, list[int]] = {}
    for i, cell in enumerate(road):
        at.setdefault(cell, []).append(i)
    found: list[tuple[int, int]] = []  # Where the way back begins, and for how many steps

    def longest(out: int) -> int:
        """The longest way back that begins here. The ride can turn a little beyond the stop, on its
        way in or out.
        """
        stop = max((one for one in stops if one <= out + TURN), default=0)
        x, y = road[out]
        around = (at.get((x + i, y + j), ()) for i in (-1, 0, 1) for j in (-1, 0, 1))
        most = 0
        for into in (one for its in around for one in its if one < min(stop + TURN, out)):
            same = same_from(back[len(road) - 1 - into :], road[out:], 0, 0)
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


def _learn(
    learned: _Learned, guess: _Guess, legs: Sequence[Leg], steps_of: Sequence[list[Cell]]
) -> tuple[frozenset[Cell], float]:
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

    at: dict[Cell, list[int]] = {}
    for i, cell in enumerate(steps):
        at.setdefault(cell, []).append(i)
    around = [(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1)]
    repeated = 0
    per_step = hours / len(steps)
    shared: dict[tuple[Way, Way], float] = {}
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
    elif found.loop.id.startswith("back-"):
        goal = _name([stop.name for stop in found.stops if stop.name], (), "There and back")
        name = _unused(_names("There and back", names, through, goal), used)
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


def _legs_of(stops: Sequence[Point], router: Router) -> tuple[Leg, ...]:
    """Nothing if there is no way any more. Then it can't be found again either."""
    check_length(stops)
    try:
        return router.route(stops)
    except NoRouteError:
        return ()


def _road(steps: Sequence[list[Cell]], *, is_round: bool = True) -> _Road:
    """Without what the first and the last way have in common, unless there is only one stop."""
    every = [cell for its in steps for cell in its]
    around = wide(every)
    if not is_round or len(steps) < 3:
        return _Road(every, around)
    first, *others, last = steps
    out, home = wide(first), wide(last)
    own = [cell for cell in first if cell not in home]
    own += [cell for its in others for cell in its]
    return _Road(own + [cell for cell in last if cell not in out], around)


def _out_and_back(steps: Sequence[list[Cell]], dead_ends: float, repeated: float) -> float:
    """The metres of all dead ends and of the road out of the valley, one way. A dead end can lie on
    that road, but never counts twice.
    """
    most = repeated * sum(map(len, steps)) * STEP_METRES / 2
    return max(dead_ends, min(dead_ends + out_metres(steps), most))


def _is_different(road: _Road, taken: Iterable[_Road], most_same: float = MOST_SAME) -> bool:
    """Whether it shares less than half with each of the others, and they with it."""
    return all(
        same(road.cells, other.wide) < most_same and same(other.cells, road.wide) < most_same
        for other in taken
    )


def _different(found: list[_Found]) -> tuple[Suggestion, ...]:
    """The best ones that are mostly on other roads than those before."""
    chosen: list[_Found] = []
    for one in sorted(found, key=lambda one: one.quality, reverse=True):
        if len(chosen) < SUGGESTED and all(
            len(one.cells & other.cells) < len(one.cells) / 2 for other in chosen
        ):
            chosen.append(one)
    return tuple(one.suggestion for one in chosen)
