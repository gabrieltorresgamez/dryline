"""The meeting point, and that others never see where the rider lives (FR28, FR35)."""

import random
from itertools import pairwise

import pytest

from dryline.core.content import distance_metres
from dryline.core.meeting import (
    PRIVATE_METRES,
    NothingLeftError,
    Stop,
    TooCloseError,
    propose,
    shared_stops,
)
from dryline.core.places import Station
from dryline.core.routing import Leg, Point

HOME = Point(8.0, 47.0)


def km(east: float, north: float = 0) -> Point:
    return Point(8.0 + east / 75.9, 47.0 + north / 111.2)


def legs(*stops: Point) -> tuple[Leg, ...]:
    return tuple(Leg(1.0, 1.0, pair) for pair in pairwise(stops))


def shared(stops: list[Stop], meeting: Point, end: Point | None = None) -> tuple[Point, ...]:
    return shared_stops(legs(*(stop.point for stop in stops)), stops, meeting, end)


def a_ride(*between: Stop) -> list[Stop]:
    return [Stop(HOME, False), *between, Stop(HOME, False)]


LOOP = [Stop(p, True) for p in (km(10), km(20, 5), km(30), km(20, -5), km(10))]


def test_fr28_three_stations_along_the_ride_and_not_near_home() -> None:
    stations = [Station(str(x), km(x)) for x in (1, 3, 4, 7, 11, 15, 19)] + [
        Station("off", km(5, 1))
    ]
    found = propose(legs(HOME, km(20), HOME), stations, HOME)
    assert [one.station.name for one in found] == ["3", "7", "11"]
    assert not any(one.is_close for one in found)


def test_fr28_close_stations_only_if_there_are_no_others_and_marked() -> None:
    stations = [Station(str(x), km(x)) for x in (1, 1.5, 9)]
    found = propose(legs(HOME, km(20), HOME), stations, HOME)
    assert [(one.station.name, one.is_close) for one in found] == [
        ("9", False),
        ("1", True),
        ("1.5", True),
    ]


def test_fr35_a_published_loop_is_shared_as_a_whole() -> None:
    on_the_way = km(5)
    assert shared(a_ride(*LOOP), on_the_way) == (
        on_the_way,
        *(stop.point for stop in LOOP),
        on_the_way,
    )
    on_the_loop = km(25, 2.5)
    seen = shared(a_ride(*LOOP), on_the_loop)
    assert seen[0] == seen[-1] == on_the_loop
    assert seen[1:-1] == (km(30), km(20, -5), km(10), km(20, 5))


def test_fr35_own_stops_before_the_meeting_point_and_near_home_are_left_out() -> None:
    lane, before, far, back = km(0.5), km(4), km(30), km(3, 1)
    ride = a_ride(*(Stop(p, False) for p in (lane, before, far, back, lane)))
    assert shared(ride, km(8)) == (km(8), far, km(8))


def test_fr35_a_ride_that_does_not_come_back_hides_its_own_end() -> None:
    hotel, square = km(60), km(55)
    ride = [Stop(HOME, False), Stop(km(30), False), Stop(km(59), False), Stop(hotel, False)]
    assert shared(ride, km(8), square) == (km(8), km(30), square)


def test_fr35_the_own_start_is_refused_as_the_meeting_point() -> None:
    with pytest.raises(TooCloseError):
        shared(a_ride(*LOOP), km(0.05))


def test_fr35_says_when_nothing_is_left() -> None:
    with pytest.raises(NothingLeftError):
        shared(a_ride(Stop(km(4), False)), km(8))


def test_gate_4_no_shared_ride_contains_the_start_or_an_own_stop_near_it() -> None:
    chance = random.Random(4)
    checked = 0
    for _ in range(2000):
        between = [
            Stop(km(chance.uniform(-15, 15), chance.uniform(-15, 15)), chance.random() < 0.3)
            for _ in range(chance.randint(1, 8))
        ]
        meeting = km(chance.uniform(-10, 10), chance.uniform(-10, 10))
        try:
            seen = shared(a_ride(*between), meeting)
        except (TooCloseError, NothingLeftError):
            continue
        checked += 1
        public = {stop.point for stop in between if stop.is_public}
        assert HOME not in seen
        assert seen[0] == seen[-1] == meeting
        for point in set(seen) - public - {meeting}:
            assert distance_metres(point, HOME) >= PRIVATE_METRES
    assert checked > 1000
