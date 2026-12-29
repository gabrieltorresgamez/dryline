import math
from itertools import pairwise

import pytest

from dryline.core.network import (
    Link,
    Pieced,
    Pieces,
    RoundTrip,
    Way,
    choose,
    round_trips,
    share,
)
from dryline.core.routing import Point

AIMS = (1.0, 0.75, 0.5)
type Flat = tuple[float, float]  # Kilometres


def link(*corners: Flat, beside: frozenset[int] = frozenset()) -> Link:
    """Straight roads at 50 km/h, with a corner on every kilometre."""
    line: list[Point] = []
    for (x, y), (to_x, to_y) in pairwise(corners):
        count = max(1, round(math.dist((x, y), (to_x, to_y))))
        for i in range(count + 1):
            east, north = x + (to_x - x) * i / count, y + (to_y - y) * i / count
            line.append(Point(round(8 + east / 76.11, 7), round(47 + north / 111.195, 7)))
    metres = sum(math.dist(a, b) for a, b in pairwise(corners)) * 1000
    return Link(metres / 50_000, metres, line, 0.0, frozenset(), beside)


def rides(links: dict[Way, Link], places: list[Flat], hours: float) -> list[RoundTrip]:
    return round_trips(links, places, Pieces(), hours, 0.45, 0.23, AIMS)


# The only road out of the valley is 20 km long. Behind it, two passes make a ring.
HOME, FORK, LEFT, RIGHT = (0.0, 0.0), (20.0, 0.0), (40.0, 15.0), (40.0, -15.0)
VALLEY = {
    (0, 1): link(HOME, FORK, LEFT),
    (0, 2): link(HOME, FORK, RIGHT),
    (1, 2): link(LEFT, RIGHT),
}


def test_fr2_a_round_trip_can_share_the_road_out_of_the_valley() -> None:
    (found,) = rides(VALLEY, [HOME, LEFT, RIGHT], 3)
    assert set(found.order) == {0, 1, 2}
    assert found.out == pytest.approx(40 / 120, abs=0.01)
    assert found.twice == pytest.approx(0, abs=0.01)  # So it doesn't count as repeated.
    assert found.road.whole.bit_count() == pytest.approx(1000, abs=20)
    assert found.road.count == pytest.approx(800, abs=20)
    # Up to 70% of the ride
    for far, is_found in ((80.0, True), (100.0, False)):
        home = (20 - far, 0.0)
        links = VALLEY | {(0, 1): link(home, FORK, LEFT), (0, 2): link(home, FORK, RIGHT)}
        assert bool(rides(links, [home, LEFT, RIGHT], 6)) == is_found


def test_fr2_a_stop_on_the_shared_road_is_not_the_first_or_last_one() -> None:
    fork = frozenset({3})
    links = {
        (0, 1): link(HOME, FORK, LEFT, beside=fork),
        (0, 2): link(HOME, FORK, RIGHT, beside=fork),
        (1, 2): link(LEFT, RIGHT),
        (0, 3): link(HOME, FORK),
        (1, 3): link(LEFT, FORK),
        (2, 3): link(RIGHT, FORK),
    }
    (found,) = rides(links, [HOME, LEFT, RIGHT, FORK], 3)
    assert set(found.order) == {0, 1, 2}


def test_fr2_no_ride_into_a_place_and_back_out_on_the_same_road() -> None:
    end = (40.0, 20.0)
    for metres, is_found in ((0.4, True), (3.0, False)):
        begin = (40.0, 20 - metres)
        links = {
            (0, 1): link(HOME, begin, end),
            (0, 2): link(HOME, (0.0, 30.0)),
            (1, 2): link(end, begin, (0.0, 30.0)),
        }
        assert bool(rides(links, [HOME, end, (0.0, 30.0)], 3)) == is_found


def test_fr2_no_ride_takes_too_long_or_is_much_too_short() -> None:
    places = [HOME, LEFT, RIGHT]
    assert not rides(VALLEY, places, 2.3)  # It takes 2.4 hours.
    assert rides(VALLEY, places, 2.5)
    assert not rides(VALLEY, places, 5.5)


def trip(
    first: int, last: int, *, quality: float = 1.0, use: float = 0.7, out: float = 0.0
) -> RoundTrip:
    """On the pieces from the first to the last one."""
    own = (1 << last) - (1 << first)
    return RoundTrip((0, 1, 2, 0), use, 0.0, out, quality, Pieced(own, own, last - first))


def test_fr2_two_small_rings_are_chosen_instead_of_a_large_one() -> None:
    large, small, other = trip(0, 200, quality=9), trip(0, 100), trip(100, 200)
    assert set(choose([large, small, other], [], 5, 0.49, AIMS, None)) == {small, other}
    assert choose([large, small, other], [], 1, 0.49, AIMS, None) == [large]
    # Also different from the rides that are there already
    assert choose([large, small, other], [small.road], 5, 0.49, AIMS, None) == [other]


def test_fr2_the_shared_road_is_not_compared_but_the_other_ride_can_use_it() -> None:
    way_out = (1 << 100) - 1
    left, right = trip(100, 200).road.own, trip(200, 300).road.own
    one, other = Pieced(way_out | left, left, 100), Pieced(way_out | right, right, 100)
    assert share(one, other) == 0
    assert share(one, Pieced(way_out, way_out, 100)) == 1


def test_fr2_the_road_out_is_only_shared_if_that_gives_more_rides() -> None:
    round_ones = [trip(0, 100), trip(100, 200)]
    valley = trip(200, 300, quality=9, out=0.3)
    assert set(choose([*round_ones, valley], [], 2, 0.49, AIMS, None)) == set(round_ones)
    assert set(choose([*round_ones, valley], [], 3, 0.49, AIMS, None)) == {*round_ones, valley}


def test_fr2_a_ride_that_uses_the_whole_time_comes_first() -> None:
    better = [trip(100 * i, 100 * i + 100, quality=9) for i in range(5)]
    full = trip(500, 600, use=0.9)
    assert full in choose([*better, full], [], 5, 0.49, AIMS, 0.85)
    assert full not in choose([*better, full], [], 5, 0.49, AIMS, None)


def test_fr2_similar_rides_are_only_chosen_if_that_is_allowed() -> None:
    one, similar, same = trip(0, 100), trip(30, 130), trip(10, 110)
    assert len(choose([one, similar], [], 5, 0.49, AIMS, None)) == 1
    assert len(choose([one, similar], [], 5, 0.8, AIMS, None)) == 2
    assert len(choose([one, same], [], 5, 0.8, AIMS, None)) == 1
