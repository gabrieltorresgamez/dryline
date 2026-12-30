import math
import random
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise, permutations
from typing import Any, ClassVar

import pytest

from dryline.core import generating
from dryline.core.closures import Closure, on_the_way, statuses
from dryline.core.content import (
    Loop,
    Pass,
    PassStatus,
    Waypoint,
    distance_metres,
    distance_to_line_metres,
    passes_on,
)
from dryline.core.generating import (
    HARD_CALCULATED,
    HURRIED_ROUTES,
    MOST_STOPS,
    NO_EASY_ONE,
    PLACES,
    WANTED,
    Shown,
    _dead_ends,
    _Guess,
    _in_order,
    _Learned,
    _name,
    _named,
    _Roads,
    _straightened,
    generate,
    most_riding,
)
from dryline.core.judging import Height
from dryline.core.network import RoundTrip, round_trips
from dryline.core.places import Town
from dryline.core.planning import Ride, Suggestion, Suggestions
from dryline.core.routing import Leg, NoRouteError, Point, Router, TooLongError
from dryline.core.squares import is_joined, squares

DAY = date(2027, 7, 3)
HOUR = timedelta(hours=1)
START = Point(8.3, 47.0)
OPEN = PassStatus("open", "https://example.org/", date(2027, 7, 1), date(2027, 7, 20))
CLOSED = PassStatus("closed", "https://example.org/", date(2027, 7, 1), None)
# A net of places about 8 km apart, 100 km wide
STATIONS = tuple(
    Point(START.lon + x * 0.105, START.lat + y * 0.072)
    for x in range(-6, 7)
    for y in range(-6, 7)
    if x or y
)


def between(a: Point, b: Point) -> list[Point]:
    count = max(1, round(distance_metres(a, b) / 200))
    return [
        Point(a.lon + (b.lon - a.lon) * i / count, a.lat + (b.lat - a.lat) * i / count)
        for i in range(count + 1)
    ]


class StraightRoads:
    """Straight roads at 50 km/h, with a second one beside each if the first is to be avoided."""

    def __init__(self) -> None:
        self.asked = 0
        self.ways: list[tuple[Point, ...]] = []

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        self.asked += 1
        self.ways.append((*stops, *avoid))
        return tuple(self.leg(self.way(a, b, avoid)) for a, b in pairwise(stops))

    def way(self, a: Point, b: Point, avoid: Sequence[Point]) -> list[Point]:
        line = between(a, b)
        if any(distance_to_line_metres(point, line) < 100 for point in avoid):
            middle = Point((a.lon + b.lon) / 2 + 0.02, (a.lat + b.lat) / 2 + 0.02)
            line = [*between(a, middle), *between(middle, b)[1:]]
        return line

    def leg(self, line: list[Point]) -> Leg:
        metres = sum(distance_metres(a, b) for a, b in pairwise(line))
        return Leg(metres, metres / 50_000 * 3600, tuple(line))


class GridRoads(StraightRoads):
    """First east or west, then north or south, along few roads. Many loops share them."""

    def way(self, a: Point, b: Point, avoid: Sequence[Point]) -> list[Point]:
        corner = Point(b.lon, a.lat)
        return [*between(a, corner), *between(corner, b)[1:]]


class RoadsOverTheStart(StraightRoads):
    """Every way leads through the same place, like in a valley with side valleys."""

    def way(self, a: Point, b: Point, avoid: Sequence[Point]) -> list[Point]:
        return [*between(a, START), *between(START, b)[1:]]


class RoadsToTheWest(StraightRoads):
    """No roads east of the start, like at a border."""

    def way(self, a: Point, b: Point, avoid: Sequence[Point]) -> list[Point]:
        if max(a.lon, b.lon) > START.lon + 0.01:
            raise NoRouteError
        return super().way(a, b, avoid)


def search(
    hours: float = 5,
    passes: Sequence[tuple[Point, PassStatus | None]] = (),
    *,
    window: float = 24,
    breaks: float | None = 0,
    include_unknown: bool = False,
    closures: Sequence[Closure] = (),
    router: Router | None = None,
    height: Height = lambda _: 400.0,
    others_waiting: int = 0,
    end: Point | None = None,
    shown: Sequence[Shown] = (),
    stations: Sequence[Point] = STATIONS,
    first: Callable[[Suggestions], None] | None = None,
) -> Suggestions:
    pause = None if breaks is None else breaks * HOUR
    ride = Ride(START, DAY, window * HOUR, hours * HOUR, pause, include_unknown, end)
    known = {str(i): Pass(str(i), f"Pass {i}", at, status) for i, (at, status) in enumerate(passes)}
    return generate(
        ride,
        known,
        statuses(known, (), DAY),
        closures,
        stations,
        router or StraightRoads(),
        height,
        others_waiting=others_waiting,
        shown=shown,
        first=first,
    )


def make(*args: Any, **options: Any) -> tuple[Suggestion, ...]:
    return search(*args, **options).fitting


def line_of(found: Suggestion) -> list[Point]:
    return [point for leg in found.legs for point in leg.line]


def repeated(found: Suggestion) -> float:
    """The share of places that the ride also passes more than 1 km before or after."""
    line = line_of(found)
    at = [0.0]
    for a, b in pairwise(line):
        at.append(at[-1] + distance_metres(a, b))
    places = list(zip(line, at, strict=True))[::5]
    twice = [
        any(abs(m - n) > 1000 and distance_metres(one, other) < 120 for other, n in places)
        for one, m in places
    ]
    return sum(twice) / len(twice)


@pytest.mark.parametrize("hours", [3, 5, 7])
def test_fr2_round_trips_fill_the_day_without_repeating_the_road(hours: int) -> None:
    found = make(hours)
    assert len(found) == WANTED
    assert any(one.riding >= 0.85 * hours * HOUR for one in found)
    for one in found:
        assert 0.45 * hours * HOUR <= one.riding <= hours * HOUR
        assert one.legs[0].line[0] == one.legs[-1].line[-1] == START
        assert repeated(one) <= 0.25
        assert len(one.stops) >= 2


def shared(one: Suggestion, other: Suggestion) -> float:
    """The share of the first one's places that are on the way of the other."""
    line, way = line_of(one)[::5], line_of(other)
    return sum(distance_to_line_metres(point, way) < 100 for point in line) / len(line)


def test_fr2_more_loops_are_different_from_those_shown_and_have_other_names() -> None:
    first = make(5, router=GridRoads())
    shown = tuple(Shown(one.loop.name, tuple(stop.point for stop in one.stops)) for one in first)
    more = make(5, router=GridRoads(), shown=shown)
    assert more
    every = [*first, *more]
    for one, other in permutations(every, 2):
        assert shared(one, other) < 0.5
    assert len({one.loop.name for one in every}) == len(every)
    assert len({one.loop.id for one in every}) == len(every)


def test_qr26_loops_that_are_shown_can_not_use_up_the_memory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Counting(GridRoads):
        routes: ClassVar[list[tuple[Point, ...]]] = []

        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            self.routes.append(tuple(stops))
            return super().route(stops, avoid)

    stop = Point(START.lon + 0.3, START.lat + 0.2)
    shown = tuple(Shown(f"Loop {i}", (stop,)) for i in range(40))
    monkeypatch.setattr("dryline.core.generating.MOST_SHOWN_STEPS", 2000)  # 200 km
    assert make(3, router=Counting(), shown=shown)
    assert 2 <= Counting.routes.count((START, stop, START)) <= 5

    long = Shown("Long", (Point(6.2, 46.2), Point(9.4, 47.4)) * 3)
    with pytest.raises(TooLongError):
        make(3, router=GridRoads(), shown=(long,))


def test_fr2_names_say_places_on_the_way_and_are_used_once() -> None:
    line = [Point(8.0 + i / 100, 47.0) for i in range(61)]
    leg = StraightRoads().leg(line)
    loop = Loop("x", "", "", False, (), ())
    found = Suggestion(loop, (), (leg,), 5 * HOUR, HOUR, (), ())
    towns = [
        Town("Next", Point(8.01, 47.0), 2),  # Too close to the start
        Town("Far", Point(8.3, 47.1), 2),  # Not on the way
        Town("Large", Point(8.2, 47.0), 1),
        Town("Beside", Point(8.21, 47.0), 0),
        Town("Small", Point(8.45, 47.0), 0),
    ]
    used: list[str] = []
    for _ in range(8):
        used.append(_named(found, {}, [Waypoint("", line[0])], 0, towns, used).loop.name)
    assert used == [
        "Round trip through Large and Small",
        "Round trip through Beside and Small",
        "Round trip through Large",
        "Round trip through Small",
        "Round trip through Beside",
        "Round trip to the north",
        "Round trip to the north (2)",
        "Round trip to the north (3)",
    ]


def test_fr2_the_ride_with_its_breaks_fits_the_time_window() -> None:
    for one in make(8, window=5, breaks=None):
        assert one.riding + one.breaks <= 5 * HOUR
    assert make(8, window=5, breaks=None)
    assert all(one.riding <= 3 * HOUR for one in make(8, window=5, breaks=2))


@pytest.mark.parametrize(
    ("window", "maximum", "breaks", "expected"),
    [(8, 6, 1, 6), (6, 6, 1, 5), (1, 6, 2, -1), (8, 6, None, 6), (6, 6, None, 5.25)],
)
def test_fr2_longest_riding_time(
    window: float, maximum: float, breaks: float | None, expected: float
) -> None:
    pause = None if breaks is None else breaks * HOUR
    assert most_riding(Ride(START, DAY, window * HOUR, maximum * HOUR, pause)) == expected * HOUR


def test_fr2_no_time_and_no_roads_give_no_loop() -> None:
    class NoRoads(StraightRoads):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            raise NoRouteError

    assert make(1, window=1, breaks=2) == ()
    assert make(5, router=NoRoads()) == ()


def test_fr2_suggests_nothing_rather_than_the_same_road_back() -> None:
    assert make(5, router=RoadsOverTheStart()) == ()


def test_fr2_a_stop_at_a_dead_end_moves_to_where_its_road_begins() -> None:
    junction, dead_end, other = Point(8.5, 47.0), Point(8.5, 47.05), Point(8.4, 47.2)
    places = [Waypoint("", point) for point in (START, dead_end, other)]
    flat = [(0.0, 0.0), (15.0, 5.6), (7.6, 22.0)]
    roads = StraightRoads()
    lines = [
        [*between(START, junction), *between(junction, dead_end)[1:]],
        [*between(dead_end, junction), *between(junction, other)[1:]],
        between(other, START),
    ]
    legs = [roads.leg(line) for line in lines]
    learned = _Learned(flat)
    steps = [squares(leg.line) for leg in legs]
    guess = _Guess((0, 1, 2, 0), 1, 0.5)
    better = _straightened(learned, places, guess, legs, steps, first_other=2)
    assert better
    assert better.order == (0, 3, 2, 0)
    assert better.passes == 0  # The dead end was one.
    assert distance_metres(places[3].point, junction) < 400
    saved = 2 * distance_metres(junction, dead_end) / 50_000
    before = sum(leg.seconds for leg in legs) / 3600
    assert learned.ride_hours(better, {}) == pytest.approx(before - saved, abs=0.03)

    straight = [roads.leg(between(a, b)) for a, b in pairwise((START, junction, other, START))]
    steps = [squares(leg.line) for leg in straight]
    assert not _straightened(learned, places, better, straight, steps, first_other=2)


def bent(line: list[Point], metres: float) -> list[Point]:
    """The same road, drawn a little longer: every few corners are up to this far beside it."""
    return [
        Point(point.lon, point.lat + metres / 111_195 * (i % 2)) for i, point in enumerate(line)
    ]


def test_fr2_a_dead_end_is_found_although_the_two_ways_drift_apart() -> None:
    junction, stop = Point(8.5, 47.0), Point(8.58, 47.0)  # 6 km
    into = [*between(START, junction), *between(junction, stop)[1:]]
    # The way back is drawn a tenth longer, so that its steps are soon elsewhere.
    out = [*bent(between(stop, junction), 90), *between(junction, Point(8.5, 47.2))[1:]]
    home = between(out[-1], START)
    steps = [squares(line) for line in (into, out, home)]
    assert len(squares(bent(between(stop, junction), 90))) > 1.08 * len(
        squares(between(junction, stop))
    )
    assert _dead_ends(steps) == pytest.approx(6100, abs=300)
    # A piece of 200 m with one-way roads, 330 m apart, doesn't end it.
    split = [Point(p.lon, p.lat + 0.003 * (8.539 < p.lon < 8.5415)) for p in into]
    assert _dead_ends([squares(split), *steps[1:]]) > 5800
    # The same roads the other way round, and a loop without any.
    assert _dead_ends([squares(line[::-1]) for line in (home, out, into)]) > 5500
    assert _dead_ends([squares(between(a, b)) for a, b in pairwise((START, stop, junction))]) > 0
    corner = Point(8.5, 47.2)
    clean = [squares(between(a, b)) for a, b in pairwise((START, stop, corner, START))]
    assert _dead_ends(clean) == 0


def test_fr2_a_dead_end_is_found_although_the_ride_turns_beyond_the_stop() -> None:
    junction, stop, beyond = Point(8.5, 47.0), Point(8.58, 47.0), Point(8.586, 47.0)  # 450 m
    corner = Point(8.5, 47.2)
    into = [*between(START, junction), *between(junction, stop)[1:]]
    away = [*between(stop, junction), *between(junction, corner)[1:]]
    round_it = [*between(stop, beyond), *between(beyond, stop)[1:]]
    home = squares(between(corner, START))
    after = [squares(into), squares([*round_it, *away[1:]]), home]
    before = [squares([*into, *round_it[1:]]), squares(away), home]
    for steps in (after, before):
        assert _dead_ends(steps) == pytest.approx(6300, abs=500)
    # With a second stop where it turns, it is still the same one.
    two = [squares(into), squares(between(stop, beyond)), squares([beyond, *away]), home]
    assert _dead_ends(two) == pytest.approx(6500, abs=300)
    # Going on along the road isn't a dead end.
    on = [squares(between(a, b)) for a, b in pairwise((START, stop, beyond, corner, START))]
    assert _dead_ends(on) == 0


def test_fr2_a_dead_end_is_measured_to_where_the_ride_turns_beyond_the_stop() -> None:
    begin, stop, turn = Point(8.5, 47.0), Point(8.5, 47.0085), Point(8.5, 47.0105)
    east, west = Point(8.6, 47.0), Point(8.4, 47.0)
    into = [*between(east, begin), *between(begin, stop)[1:]]
    out = [*between(stop, turn), *between(turn, begin)[1:], *between(begin, west)[1:]]
    assert 1100 <= _dead_ends([squares(into), squares(out)]) <= 1300
    into = [*between(east, begin), *between(begin, turn)[1:], *between(turn, stop)[1:]]
    out = [*between(stop, begin), *between(begin, west)[1:]]
    assert 1100 <= _dead_ends([squares(into), squares(out)]) <= 1300
    # Narrow bends after a stop are no dead end.
    bends = [*between(begin, turn), *between(Point(8.5008, turn.lat), Point(8.5008, 47.0))]
    assert not _dead_ends(
        [squares(between(west, Point(8.48, 47.0))), squares([Point(8.48, 47.0), *bends])]
    )


def test_fr2_a_dead_end_can_go_on_beyond_the_next_stop() -> None:
    near, far = Point(8.4, 47.0), Point(8.5, 47.0)  # The way back passes the first stop again.
    corner = Point(8.35, 47.2)
    ways = pairwise((START, near, far, Point(8.35, 47.0), corner, START))
    steps = [squares(between(a, b)) for a, b in ways]
    assert _dead_ends(steps) == pytest.approx(11_400, abs=300)


def test_fr2_a_dead_end_is_found_although_it_ends_in_a_loop_or_a_fork() -> None:
    junction, village = Point(8.5, 47.0), Point(8.58, 47.0)  # 6 km
    one, two = Point(8.59, 47.005), Point(8.59, 46.995)
    corner = Point(8.5, 47.2)
    into = [*between(START, junction), *between(junction, village)[1:]]
    away = [*between(village, junction), *between(junction, corner)[1:]]
    home = squares(between(corner, START))
    around = [
        squares([*into, *between(village, one)[1:]]),
        squares(between(one, two)),
        squares([*between(two, village), *away[1:]]),
        home,
    ]
    assert _dead_ends(around) == pytest.approx(6100, abs=500)
    for metres, branches in ((700, 0), (2000, 4000)):
        north = metres / 111_195
        up, down = (Point(village.lon, village.lat + n) for n in (north, -north))
        fork = [
            squares([*into, *between(village, up)[1:]]),
            squares([*between(up, village), *between(village, down)[1:]]),
            squares([*between(down, village), *away[1:]]),
            home,
        ]
        assert _dead_ends(fork) == pytest.approx(6100 + branches, abs=900)
    # The same road to and from a long loop isn't a dead end.
    far = Point(8.8, 47.1)
    long = [
        squares([*into, *between(village, far)[1:]]),
        squares(between(far, Point(8.8, 46.9))),
        squares([*between(Point(8.8, 46.9), village), *away[1:]]),
        home,
    ]
    assert _dead_ends(long) == 0


class SideValleys(StraightRoads):
    """Every place is at the end of its own road, of a length that the test chooses."""

    def __init__(self, metres: float) -> None:
        super().__init__()
        self.north = metres / 111_195

    def way(self, a: Point, b: Point, avoid: Sequence[Point]) -> list[Point]:
        ends = [one if one == START else Point(one.lon, one.lat + self.north) for one in (a, b)]
        return [*between(a, ends[0]), *between(*ends)[1:], *between(ends[1], b)[1:]]


def test_fr2_loops_with_dead_ends_only_fill_the_list_and_say_so() -> None:
    assert all(one.dead_end_metres == 0 for one in make(5))
    # Stops move to where the side road begins, but here there is always one more.
    found = make(5, router=SideValleys(1500))
    assert found
    assert all(one.dead_end_metres >= 1000 for one in found)
    # Below 1 km, they are like any other loop.
    short = make(5, router=SideValleys(600))
    assert len(short) == WANTED
    assert all(one.dead_end_metres == 0 for one in short)


def test_fr2_the_shortest_dead_ends_fill_the_list_first() -> None:
    class Mixed(SideValleys):
        def way(self, a: Point, b: Point, avoid: Sequence[Point]) -> list[Point]:
            self.north = 1500 / 111_195 if a.lon + b.lon > 2 * START.lon else 4000 / 111_195
            return super().way(a, b, avoid)

    found = [one.dead_end_metres for one in make(5, router=Mixed(0))]
    assert found == sorted(found)
    assert found


class ValleysToTheWest(SideValleys):
    """Only places this far west of a line are at the end of their own road, of 3 km."""

    def __init__(self, line: float) -> None:
        super().__init__(3000)
        self.line = START.lon + line

    def way(self, a: Point, b: Point, avoid: Sequence[Point]) -> list[Point]:
        ends = [
            one if one == START or one.lon >= self.line else Point(one.lon, one.lat + self.north)
            for one in (a, b)
        ]
        return [*between(a, ends[0]), *between(*ends)[1:], *between(ends[1], b)[1:]]


def test_fr2_dead_ends_found_while_others_wait_dont_take_the_place_of_better_loops() -> None:
    # The shortest come first, also those found last.
    found = [one.dead_end_metres for one in make(3, router=ValleysToTheWest(0), others_waiting=6)]
    assert len(found) == WANTED
    assert found == sorted(found)
    assert len(make(4, router=ValleysToTheWest(0.3), others_waiting=6)) == WANTED


def test_fr2_rides_over_open_passes_and_names_them() -> None:
    corners = [(Point(8.6, 47.1), OPEN), (Point(8.5, 47.25), OPEN), (Point(8.2, 47.2), OPEN)]
    best = make(4, corners)[0]
    assert len(best.passes) >= 2
    assert all(f"Pass {name}" in best.loop.name for name in best.passes)
    way = line_of(best)
    at = [min(way, key=lambda p: distance_metres(p, corners[int(i)][0])) for i in best.passes]
    assert [way.index(point) for point in at] == sorted(way.index(point) for point in at)


def test_loops_without_passes_are_named_by_direction() -> None:
    assert _name([], [(0, 0), (1, 9), (-1, 9)]) == "Round trip to the north"
    assert _name([], [(0, 0), (-9, 1), (-9, -1)]) == "Round trip to the west"
    assert _name([], [(0, 0), (5, -4), (4, -5)]) == "Round trip to the south-east"
    assert _name(["A", "B", "C", "D"], []) == "Round trip over A, B, C and more"


def test_qr2_calculates_only_a_few_loops() -> None:
    easy, hard = StraightRoads(), RoadsOverTheStart()
    make(5, router=easy)
    make(5, router=hard)
    # The network asks for the way to each place, and for those between them.
    assert easy.asked <= 4 * PLACES + WANTED * (MOST_STOPS + 1)
    assert hard.asked <= HARD_CALCULATED * (MOST_STOPS + 1)
    hurried = RoadsOverTheStart()
    make(5, router=hurried, others_waiting=1)
    assert hurried.asked <= NO_EASY_ONE * (MOST_STOPS + 1)
    for roads in (easy, hard):
        assert len(set(roads.ways)) == roads.asked  # Never the same way twice


def test_fr2_if_nothing_is_found_soon_it_also_looks_beside_closed_passes() -> None:
    # Nearly every way that exists leads around a closed pass, and those are tried last at first.
    passes = [one for one in ring(CLOSED) if one[0].lon < START.lon - 0.1]
    assert len(make(5, passes, router=RoadsToTheWest())) == WANTED


def test_qr3_the_more_riders_wait_the_fewer_routes_are_asked() -> None:
    asked = []
    for others_waiting in (0, 1, 10):
        router = RoadsToTheWest()
        assert make(7, router=router, others_waiting=others_waiting)
        asked.append(router.asked)
    # The limit is checked before each loop, so the last one can go over it.
    one_loop = 2 * (MOST_STOPS + 1)
    assert asked[0] > HURRIED_ROUTES // 4 + one_loop
    assert HURRIED_ROUTES // 13 + one_loop < asked[1] <= HURRIED_ROUTES // 4 + one_loop
    assert asked[2] <= HURRIED_ROUTES // 13 + one_loop


def test_qr2_the_quick_search_finds_the_best_guess() -> None:
    chance = random.Random(1)
    flat = [(chance.uniform(-40, 40), chance.uniform(-40, 40)) for _ in range(30)]
    learned = _Learned(flat, new=0.2, avoid=flat[20:])
    guesses = [
        _Guess((0, *chance.sample(range(1, 20), 3), 0), chance.randint(0, 5), chance.random())
        for _ in range(300)
    ]
    for guess in guesses[:20]:
        learned.hours |= dict.fromkeys(guess.ways, chance.uniform(0.2, 2))
        learned.shared[guess.ways[0], guess.ways[1]] = chance.uniform(0, 1)
        scores = [learned.score(one, 5, {}) for one in guesses]
        assert learned.score(learned.best(guesses, 5), 5, {}) == max(scores)
    assert any(learned.risky.values())


def test_fr2_the_same_ride_gets_the_same_answer() -> None:
    assert make() == make()


def ring(status: PassStatus | None) -> list[tuple[Point, PassStatus | None]]:
    """Passes in the middle of the straight roads between the stations."""
    return [
        (Point(START.lon + x * 0.105 + 0.0525, START.lat + y * 0.072), status)
        for x in range(-4, 4)
        for y in range(-4, 5)
    ]


@pytest.mark.parametrize("status", [CLOSED, None])
def test_fr21_fr22_never_rides_over_a_closed_or_unknown_pass(status: PassStatus | None) -> None:
    passes = ring(status)
    found = make(5, passes)
    assert found
    for one in found:
        assert not one.passes
        assert all(distance_to_line_metres(at, line_of(one)) > 250 for at, _ in passes)


def test_fr21_the_stops_of_a_loop_alone_lead_around_the_closed_pass() -> None:
    closed = Point(8.3, 47.03)

    class OverThePass(StraightRoads):
        """The usual way from the start to any place far away."""

        def way(self, a: Point, b: Point, avoid: Sequence[Point]) -> list[Point]:
            if a == START and not avoid and distance_metres(a, b) > 6_000:
                return [*between(a, closed), *between(closed, b)[1:]]
            return between(a, b)

    found = make(5, [(closed, CLOSED)], router=OverThePass())
    assert found
    for one in found:
        stops = [START, *(stop.point for stop in one.stops), START]
        again = [point for leg in OverThePass().route(stops) for point in leg.line]
        assert distance_to_line_metres(closed, again) > 250


def test_fr21_the_stops_alone_lead_around_a_closed_pass() -> None:
    """A shared or changed ride keeps only the stops, and could go its usual way again."""
    places = [Waypoint("", START), Waypoint("", Point(8.5, 47.0))]
    closed = {"0": Pass("0", "Pass 0", Point(8.4, 47.0), CLOSED)}
    roads = _Roads(StraightRoads(), places, closed, closed, (), None)
    parts = roads.along((0, 1))
    assert len(parts) == 2
    stops = [START, *(leg.line[-1] for leg in parts)]
    again = StraightRoads().route(stops)
    assert not passes_on([point for leg in again for point in leg.line], closed)
    assert stops[-1] == places[1].point


def test_fr21_without_a_way_around_a_closed_pass_each_way_is_asked_once() -> None:
    class OneRoad(StraightRoads):
        def way(self, a: Point, b: Point, avoid: Sequence[Point]) -> list[Point]:
            return between(a, b)

    router = OneRoad()
    places = [Waypoint("", START), Waypoint("", Point(8.5, 47.0))]
    closed = {"0": Pass("0", "Pass 0", Point(8.4, 47.0), CLOSED)}
    roads = _Roads(router, places, closed, closed, (), None)
    assert [roads.along((0, 1)) for _ in range(3)] == [[], [], []]
    assert router.ways == [
        (START, places[1].point),
        (START, places[1].point, closed["0"].point),
    ]


def test_fr22_high_roads_that_nobody_knows_only_if_the_rider_wants_them() -> None:
    def highland(point: Point) -> float:
        return 400.0 if distance_metres(point, START) < 15_000 else 2000.0

    assert make(5, height=highland, include_unknown=True)
    careful = search(5, height=highland)
    assert careful.fitting == ()
    assert careful.avoids_unknown
    assert not search(5).avoids_unknown


def test_fr22_a_lower_unknown_road_beside_a_known_pass_is_found() -> None:
    """Narrow enough to lie between two places that are two minutes apart."""
    way = [Point(8.3 + i / 1000, 47.0) for i in range(0, 700, 1)]
    places = [Waypoint("", way[0]), Waypoint("", way[-1])]
    known = {"0": Pass("0", "Pass 0", Point(8.5, 47.0), OPEN)}

    def height(point: Point) -> float:
        first = 2000 - 7600 * abs(point.lon - 8.5)
        second = 1480 - 16000 * abs(point.lon - 8.893)
        return max(400.0, first, second)

    roads = _Roads(StraightRoads(), places, known, {}, (), height)
    blocked = roads.blocked(StraightRoads().route([way[0], way[-1]]))
    assert blocked
    assert all(abs(point.lon - 8.893) < 0.01 for point in blocked)
    assert roads.has_unknown_height


def test_fr21_the_way_around_is_checked_from_the_place_itself() -> None:
    """The engine moves a place to another road if the nearest one is to be avoided."""
    closed = {"0": Pass("0", "Pass 0", Point(8.3, 46.998), CLOSED)}

    class Moves(StraightRoads):
        def way(self, a: Point, b: Point, avoid: Sequence[Point]) -> list[Point]:
            if a != START:
                return between(a, b)
            if avoid:
                return between(Point(8.3, 47.005), b)
            return [*between(closed["0"].point, Point(8.35, 46.99)), *between(START, b)]

    places = [Waypoint("", START), Waypoint("", Point(8.5, 47.0))]
    assert _Roads(Moves(), places, closed, closed, (), None).along((0, 1)) == []


def test_fr21_a_way_around_with_a_single_corner_near_its_start() -> None:
    """The middle of the longest stretch is then on the last part of the line."""
    corner = Point(8.33, 47.05)
    closed = {"0": Pass("0", "Pass 0", Point(8.4, 47.0), CLOSED)}

    class OneCorner(StraightRoads):
        def way(self, a: Point, b: Point, avoid: Sequence[Point]) -> list[Point]:
            return [a, corner, b] if avoid else [a, b]

    places = [Waypoint("", START), Waypoint("", Point(8.5, 47.0))]
    parts = _Roads(OneCorner(), places, closed, closed, (), None).along((0, 1))
    assert [leg.line[-1] for leg in parts] == [corner, places[1].point]


def test_places_on_the_same_spot_give_no_loop_and_no_error() -> None:
    class NoTime(StraightRoads):
        def leg(self, line: list[Point]) -> Leg:
            return Leg(0.0, 0.0, tuple(line))

    assert _in_order([(0.0, 0.0), (5.0, 0.0), (5.0, 0.0)], [1, 2], 1) is None
    assert make(5, router=NoTime()) == ()


def test_fr22_unknown_passes_only_if_the_rider_wants_them() -> None:
    assert any(one.passes for one in make(5, ring(None), include_unknown=True))
    assert not any(one.passes for one in make(5, ring(CLOSED), include_unknown=True))


def test_fr21_goes_around_a_closed_road() -> None:
    line = line_of(make(5)[0])
    middle = len(line) // 2
    road = tuple(line[middle - 5 : middle + 6])
    closure = Closure(
        road, datetime(2027, 7, 1, tzinfo=UTC), None, datetime(2027, 7, 2, tzinfo=UTC)
    )
    found = make(5, closures=[closure])
    assert found
    for one in found:
        assert on_the_way(line_of(one), [closure])[0] is None


def test_loops_are_different_from_each_other() -> None:
    found = make(5)
    assert len({one.loop.id for one in found}) == len(found)
    for a, b in pairwise(found):
        others = {(round(p.lon, 3), round(p.lat, 3)) for p in line_of(b)}
        same = [p for p in line_of(a) if (round(p.lon, 3), round(p.lat, 3)) in others]
        assert len(same) < 0.6 * len(line_of(a))


END = Point(START.lon + 0.6, START.lat + 0.2)  # About 51 km away


def test_fr5_the_direct_way_and_others_that_use_the_time() -> None:
    direct, *others = make(4, end=END)
    assert direct.loop.name == "Direct way"
    assert len(direct.legs) == 1
    assert others
    for one in (direct, *others):
        assert (line_of(one)[0], line_of(one)[-1]) == (START, END)
        assert len(one.legs) == len(one.stops) + 1
    for one in others:
        assert 0.85 * 4 * HOUR <= one.riding <= 4 * HOUR
        assert repeated(one) <= 0.25


def test_fr5_a_direct_way_that_takes_too_long_is_only_named() -> None:
    found = search(0.5, end=END)
    assert (found.fitting, [one.loop.name for one in found.too_long]) == ((), ["Direct way"])
    assert not found.avoids_unknown
    middle = Point((START.lon + END.lon) / 2, (START.lat + END.lat) / 2)
    assert search(0.5, [(middle, None)], end=END).avoids_unknown  # Perhaps it is why.


def test_fr5_an_end_close_to_the_start_still_gives_other_ways() -> None:
    near = Point(START.lon + 0.05, START.lat)
    direct, *others = make(4, end=near)
    assert direct.riding < 0.2 * HOUR
    assert others


@pytest.mark.parametrize("status", [CLOSED, None])
def test_fr5_fr21_fr22_no_way_to_the_end_uses_a_closed_or_unknown_pass(
    status: PassStatus | None,
) -> None:
    middle = Point((START.lon + END.lon) / 2, (START.lat + END.lat) / 2)
    found = search(4, [(middle, status)], end=END)
    assert found.fitting[0].loop.name == "Direct way"
    assert all(distance_to_line_metres(middle, line_of(one)) > 700 for one in found.fitting)
    assert found.avoids_unknown == (status is None)


def test_fr5_in_a_hurry_there_is_still_more_than_the_direct_way() -> None:
    assert len(make(4, end=END, others_waiting=1)) == 2


def test_fr5_other_ways_say_where_they_lead() -> None:
    names = [one.loop.name for one in make(4, end=END)[1:]]
    assert all(name.startswith("Way through the ") for name in names)
    over = make(4, [(Point(START.lon + 0.3, START.lat + 0.25), OPEN)], end=END)
    assert "Way over Pass 0" in [one.loop.name for one in over]


type Flat = tuple[float, float]  # Kilometres east and north of the start


def at(place: Flat) -> Point:
    return Point(START.lon + place[0] / 75.84, START.lat + place[1] / 111.195)


class FewRoads(StraightRoads):
    """Only these roads exist, at 50 km/h. Every ride on one of them has the same line."""

    def __init__(self, *roads: tuple[Flat, Flat]) -> None:
        super().__init__()
        self.lines: dict[tuple[Point, Point], list[Point]] = {}
        for a, b in roads:
            line = between(at(a), at(b))
            self.lines[at(a), at(b)] = line
            self.lines[at(b), at(a)] = line[::-1]

    def way(self, a: Point, b: Point, avoid: Sequence[Point]) -> list[Point]:
        fastest = {a: (0.0, [a])}
        done: set[Point] = set()
        while left := fastest.keys() - done:
            here = min(left, key=lambda one: fastest[one][0])
            metres, line = fastest[here]
            if here == b:
                return line
            done.add(here)
            for (begin, end), road in self.lines.items():
                if begin != here or any(distance_to_line_metres(one, road) < 100 for one in avoid):
                    continue
                far = metres + distance_metres(begin, end)
                if end not in fastest or far < fastest[end][0]:
                    fastest[end] = far, [*line, *road[1:]]
        raise NoRouteError


HOME: Flat = (0.0, 0.0)
FORK, LEFT, RIGHT = (20.0, 0.0), (40.0, 15.0), (40.0, -15.0)
RING = ((HOME, FORK), (FORK, LEFT), (LEFT, RIGHT), (RIGHT, FORK))
WEST, SOUTH = (-43.0, 0.0), (0.0, -40.0)  # At the end of their own roads


def others_shown(found: Sequence[Suggestion]) -> list[Shown]:
    return [Shown(one.loop.name, tuple(stop.point for stop in one.stops)) for one in found]


def few(
    router: StraightRoads, *passes: tuple[Flat, PassStatus | None], **options: Any
) -> tuple[Suggestion, ...]:
    known = [(at(place), status) for place, status in passes]
    return make(3, known, router=router, stations=(at(FORK),), **options)


def test_fr2_a_round_trip_behind_the_only_road_says_how_far_it_is_the_same() -> None:
    (found,) = few(FewRoads(*RING), (LEFT, OPEN), (RIGHT, OPEN))
    assert found.loop.name == "Round trip over Pass 0 and Pass 1"
    assert found.dead_end_metres == pytest.approx(20_000, abs=400)


def test_fr2_rides_to_a_pass_and_back_fill_the_list_up_to_three() -> None:
    dead_ends = ((HOME, WEST), (HOME, SOUTH), (HOME, (0.0, 35.0)))
    router = FewRoads(*RING, *dead_ends)
    passes = [(LEFT, OPEN), (RIGHT, OPEN), (WEST, OPEN), (SOUTH, OPEN), ((0.0, 35.0), OPEN)]
    first, *others = few(router, *passes)
    assert first.loop.name.startswith("Round trip over")
    # Those closer to the start come first.
    assert [one.loop.name for one in others] == [
        "There and back over Pass 4",
        "There and back over Pass 3",
    ]
    for one in others:
        assert one.dead_end_metres == pytest.approx(sum(leg.metres for leg in one.legs) / 2)
        assert one.riding <= 3 * HOUR
        assert len(one.stops) == 1
    # A loop picked by hand counts, and the rides differ from it (#218).
    picked = [replace(one, is_picked=True) for one in others_shown([first])]
    names = [one.loop.name for one in few(router, *passes, shown=picked)]
    assert names == ["There and back over Pass 4", "There and back over Pass 3"]
    # Only in the first answer
    assert few(router, *passes, shown=others_shown([first])) == ()


def test_fr2_no_ride_there_and_back_with_three_round_trips() -> None:
    corners = [(Point(8.6, 47.1), OPEN), (Point(8.5, 47.25), OPEN), (Point(8.2, 47.2), OPEN)]
    for one in make(4, corners):
        assert one.loop.name.startswith("Round trip")


def test_fr21_fr22_no_ride_there_and_back_over_a_closed_or_unknown_pass() -> None:
    beyond = (-46.0, 0.0)
    router = FewRoads((HOME, WEST), (WEST, beyond))
    assert [one.passes for one in few(router, (WEST, OPEN))] == [("0",)]
    for status in (CLOSED, None):
        assert few(router, (WEST, status), (beyond, OPEN)) == ()
    assert few(router, (WEST, None), include_unknown=True)
    assert few(router, (WEST, CLOSED), include_unknown=True) == ()


def test_fr2_there_and_back_is_only_said_if_the_way_home_is_the_same_road() -> None:
    class OtherWayHome(FewRoads):
        def way(self, a: Point, b: Point, avoid: Sequence[Point]) -> list[Point]:
            if b != START:
                return super().way(a, b, avoid)
            around = at((-20.0, 8.0))
            return [*between(a, around), *between(around, b)[1:]]

    assert few(FewRoads((HOME, WEST)), (WEST, OPEN))
    assert few(OtherWayHome((HOME, WEST)), (WEST, OPEN)) == ()


def test_fr2_a_ride_there_and_back_has_the_name_of_its_pass_also_with_another_stop() -> None:
    names = ("", "Furka", "")
    stops = tuple(Waypoint(name, at((10.0 * i, 0.0))) for i, name in enumerate(names))
    leg = StraightRoads().leg(between(START, at(WEST)))
    for some in (stops[1:], stops[:2]):
        ride = Suggestion(Loop("back-1", "", "", False, (), some), (), (leg,), HOUR, 0 * HOUR, some)
        assert _named(ride, {}, [Waypoint("", START)], 0).loop.name == "There and back over Furka"


def test_fr2_similar_round_trips_only_fill_a_list_that_is_too_short() -> None:
    a, b, top = (20.0, 20.0), (36.0, 0.0), (36.0, 16.0)
    router = FewRoads((HOME, a), (a, b), (b, HOME), (a, top), (top, b))
    found = few(router, (a, OPEN), (b, OPEN), (top, OPEN))
    rounds = [one for one in found if one.loop.name.startswith("Round trip")]
    assert len(rounds) == 2
    assert 0.5 < max(shared(*rounds), shared(*rounds[::-1])) < 0.8
    # Also beside a loop picked by hand, but not after a search before (#218)
    for is_picked in (True, False):
        beside = Shown("Elsewhere", (at((-20.0, -10.0)),), is_picked)
        more = few(router, (a, OPEN), (b, OPEN), (top, OPEN), shown=[beside])
        assert len([one for one in more if one.loop.name.startswith("Round trip")]) == 1 + is_picked
    # With five different ones, none is similar.
    many = make(5, router=GridRoads())
    assert len(many) == WANTED
    assert all(shared(one, other) < 0.5 for one, other in permutations(many, 2))


def ring_of(*corners: Flat) -> tuple[tuple[Flat, Flat], ...]:
    return tuple(pairwise((HOME, *corners, HOME)))


# Rings that only have the start in common. Each one alone is too short for this day.
SMALL = [((14.0, 7.0), (14.0, -7.0)), ((-14.0, 7.0), (-14.0, -7.0))]
SMALL += [((7.0, 14.0), (-7.0, 14.0)), ((7.0, -14.0), (-7.0, -14.0))]
EAST_RING, WEST_RING = ring_of(*SMALL[0]), ring_of(*SMALL[1])


def polar(far: float, degrees: float) -> Flat:
    return far * math.cos(math.radians(degrees)), far * math.sin(math.radians(degrees))


# And six that are long enough, but too long to be joined with another
BIG = [(polar(40, middle - 9), polar(40, middle + 9)) for middle in (50, 75, 105, 130, -55, -125)]


def is_eight(found: Suggestion) -> bool:
    return is_joined([cell for leg in found.legs for cell in squares(leg.line)])


def test_fr2_a_joined_ride_only_fills_a_short_list_and_comes_before_there_and_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corners = [(corner, OPEN) for ring in SMALL[:2] for corner in ring]
    router = FewRoads(*EAST_RING, *WEST_RING, (HOME, SOUTH))
    eight, back = few(router, *corners, (SOUTH, OPEN))
    assert is_eight(eight)
    assert back.loop.name.startswith("There and back")
    # The guesses find one too, if the network has none. This ring has a narrow place.
    monkeypatch.setattr(generating, "round_trips", lambda *_: [])
    half: list[Flat] = [(15.0, 6.0), (25.0, 0.5), (40.0, 10.0)]
    router = FewRoads(*ring_of(*half, *((x, -y) for x, y in reversed(half))))
    found = make(3, [(at((40.0, y)), OPEN) for y in (10.0, -10.0)], router=router, stations=())
    assert [is_eight(one) for one in found] == [True]


def test_fr2_joined_rides_fill_a_list_up_to_three() -> None:
    router = FewRoads(*(road for corners in SMALL for road in ring_of(*corners)))
    places = [at(corner) for corners in SMALL for corner in corners]
    found = make(3, router=router, stations=places)
    assert [is_eight(one) for one in found] == [True] * 3
    assert max(shared(one, other) for one, other in permutations(found, 2)) > 0.5
    # Not beside three others
    three = [road for corners in BIG[:3] for road in ring_of(*corners)]
    small = [road for corners in SMALL[:2] for road in ring_of(*corners)]
    near = [at(corner) for corners in (*SMALL[:2], *BIG[:3]) for corner in corners]
    others = make(3, router=FewRoads(*small, *three), stations=near)
    assert [is_eight(one) for one in others] == [False] * 3
    # A search before gave as many as there are.
    assert make(3, router=router, stations=places, shown=others_shown(found)) == ()


def beside_big_rings(
    *rings: tuple[tuple[Flat, Flat], ...], passes: Sequence[Flat] = (), **options: Any
) -> list[Suggestion]:
    """Two small rings with a pass on each, and enough others without one."""
    roads = [road for corners in BIG for road in ring_of(*corners)]
    router = FewRoads(*EAST_RING, *WEST_RING, *roads, *(road for ring in rings for road in ring))
    others = [SMALL[0][1], SMALL[1][1], *(place for ring in BIG for place in ring)]
    known = [(at(place), OPEN) for place in (SMALL[0][0], SMALL[1][0], *passes)]
    found = list(make(3, known, router=router, stations=[at(one) for one in others], **options))
    assert len(found) == WANTED
    return found


def test_fr2_in_a_full_list_only_the_joined_ride_with_the_most_passes_stays() -> None:
    found = beside_big_rings()
    assert [is_eight(one) for one in found] == [True] + [False] * 4
    assert [len(one.passes) for one in found] == [2, 0, 0, 0, 0]
    assert not any(map(is_eight, make(5, router=GridRoads())))
    # There is only one of them, also over several answers.
    north, south = (ring_of(*corners) for corners in SMALL[2:])
    passes = (*SMALL[2], *SMALL[3])
    eight, *_ = beside_big_rings(north, south, passes=passes)
    assert is_eight(eight)
    more = beside_big_rings(north, south, passes=passes, shown=others_shown([eight]))
    assert not any(map(is_eight, more))


def test_fr2_a_joined_ride_without_passes_comes_after_the_others() -> None:
    fork = (0.0, -14.0)
    behind = [
        tuple((x, y - 14) for x, y in (polar(34, middle - 8), polar(34, middle + 8)))
        for middle in (-25, -58, -90, -122, -155)
    ]
    roads = [road for corners in behind for road in pairwise((fork, *corners, fork))]
    router = FewRoads(*EAST_RING, *WEST_RING, (HOME, fork), *roads)
    places = [at(corner) for corners in (*SMALL[:2], *behind) for corner in corners]
    found = make(3, router=router, stations=places)
    assert [is_eight(one) for one in found] == [False, False, True]


def test_fr2_no_joined_ride_if_another_has_as_many_passes_unless_it_shares_its_road_out() -> None:
    corners = (-9.0, -45.0), (9.0, -45.0)
    found = beside_big_rings(ring_of(*corners), passes=corners)
    assert not any(map(is_eight, found))
    assert max(len(one.passes) for one in found) == 2
    fork = (0.0, -14.0)
    behind = ((HOME, fork), *pairwise((fork, *corners, fork)))
    assert is_eight(beside_big_rings(behind, passes=corners)[0])


def test_fr2_a_ride_that_only_looks_joined_once_it_is_finished_counts_as_joined(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = round_trips

    def planned(*args: Any) -> list[RoundTrip]:
        return [replace(one, is_joined=False) for one in real(*args)]

    monkeypatch.setattr(generating, "round_trips", planned)
    assert not any(map(is_eight, beside_big_rings()))


def test_fr2_the_first_rides_come_early_and_stay_the_first_ones() -> None:
    passes = [(LEFT, OPEN), (RIGHT, OPEN), (WEST, OPEN), (SOUTH, OPEN)]
    roads = (*RING, (HOME, WEST), (HOME, SOUTH))
    early: list[Suggestions] = []
    found = few(FewRoads(*roads), *passes, first=early.append)
    ((one,),) = [some.fitting for some in early]
    assert len(found) == 3
    assert found[0] == one  # Also with the same name
    assert found == few(FewRoads(*roads), *passes)  # It changes nothing else.

    never: list[Suggestions] = []
    assert len(search(7, first=never.append).fitting) == WANTED  # All of them are ready at once.
    assert search(4, end=END, first=never.append).fitting
    assert few(FewRoads((HOME, WEST)), (WEST, OPEN), first=never.append)  # No round trip at all
    assert not never
