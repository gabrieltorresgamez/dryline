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


def shared(
    stops: list[Stop], meeting: Point, end: Point | None = None, private: tuple[Point, ...] = ()
) -> tuple[Point, ...]:
    return shared_stops(legs(*(stop.point for stop in stops)), stops, meeting, end, private)


def a_ride(*between: Stop) -> list[Stop]:
    return [Stop(HOME, False), *between, Stop(HOME, False)]


LOOP = [Stop(p, True) for p in (km(10), km(20, 5), km(30), km(20, -5), km(10))]


def test_fr28_the_three_nearest_stations_in_any_direction() -> None:
    places = {
        "far": km(9),
        "west": km(-3),
        "close": km(0, 1),
        "north": km(0, 4),
        "south": km(0, -5),
    }
    found = propose([Station(name, point) for name, point in places.items()], HOME)
    assert [(one.station.name, one.is_close) for one in found] == [
        ("close", True),
        ("west", False),
        ("north", False),
    ]


def test_fr28_fr35_a_station_that_would_be_refused_is_not_proposed() -> None:
    (found,) = propose([Station("next door", km(0.05)), Station("ok", km(0.2))], HOME)
    assert found.station.name == "ok"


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
    late = km(20, -5)
    assert shared(a_ride(*LOOP), late) == (late, km(10), km(20, 5), km(30), late)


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


def test_fr35_nothing_after_the_public_end_is_shared() -> None:
    ride = [Stop(HOME, False), *(Stop(km(x), False) for x in (8, 30, 45, 50, 55, 60))]
    assert shared(ride, km(8), km(45)) == (km(8), km(30), km(45))


def test_fr27_a_one_way_ride_keeps_stops_that_come_back_past_the_start() -> None:
    curve = [Stop(HOME, False), *(Stop(p, False) for p in (km(25), km(0, 20), km(0, 30)))]
    assert km(0, 20) in shared(curve, km(25), km(0, 22))


def test_fr35_the_own_start_and_end_are_refused_as_the_public_end() -> None:
    hotel = km(0.3)
    ride = [Stop(HOME, False), Stop(km(30), False), Stop(hotel, False)]
    for end in (HOME, km(0.05), hotel):
        with pytest.raises(TooCloseError):
            shared(ride, km(8), end)


def test_fr35_the_ends_of_a_recorded_track_are_private_too() -> None:
    hotel, home = HOME, km(40)
    track = [Stop(p, False) for p in (home, km(41), km(60, 9), km(20, 9), home)]
    ride = [Stop(hotel, False), *track, Stop(hotel, False)]
    assert shared(ride, km(4), private=(home, home)) == (km(4), km(60, 9), km(20, 9), km(4))
    with pytest.raises(TooCloseError):
        shared(ride, home, private=(home, home))


def test_fr27_no_stop_is_lost_if_the_way_home_passes_closer_to_the_meeting_point() -> None:
    beside = km(8, 0.15)
    places = (km(8), km(30), km(30, 5), km(8, 0.1))
    seen = shared(a_ride(*(Stop(place, False) for place in places)), beside)
    assert {km(30), km(30, 5)} <= set(seen)


def test_fr28_fr35_no_stop_is_lost_if_the_meeting_point_is_on_the_way_home() -> None:
    far = [Stop(km(10), False), Stop(km(20, 10), False), Stop(km(5, 20), False)]
    station = km(1, 4)
    way = (
        *legs(HOME, *(stop.point for stop in far)),
        Leg(1.0, 1.0, (far[-1].point, station, HOME)),
    )
    seen = shared_stops(way, a_ride(*far), station, None)
    assert seen == (station, *(stop.point for stop in far), station)


def test_fr35_own_stops_on_the_way_to_a_late_meeting_point_stay_hidden() -> None:
    lane, corner, station, after = km(10), km(2.5), km(0, 6), km(-9, 9)
    ride = a_ride(Stop(lane, False), Stop(corner, False), Stop(after, False))
    way = (*legs(HOME, lane, corner), Leg(1.0, 1.0, (corner, station, after)), *legs(after, HOME))
    assert shared_stops(way, ride, station, None) == (station, after, station)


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
        # Often close to a private place, because that is where it matters.
        meeting = km(chance.gauss(0, 5), chance.gauss(0, 5))
        away = km(chance.gauss(0, 5), chance.gauss(0, 5))  # Where a ride from A to B ends
        end = km(chance.gauss(0, 5), chance.gauss(0, 5)) if chance.random() < 0.5 else None
        if chance.random() < 0.2:
            end = chance.choice((HOME, away))
        ride = [Stop(HOME, False), *between, Stop(away if end else HOME, False)]
        private = [HOME, away] if end else [HOME]
        try:
            seen = shared(ride, meeting, end)
        except (TooCloseError, NothingLeftError):
            continue
        checked += 1
        public = {stop.point for stop in between if stop.is_public}
        assert (seen[0], seen[-1]) == (meeting, end or meeting)
        for place in private:
            assert place not in seen
            assert min(distance_metres(one, place) for one in (seen[0], seen[-1])) >= 100
            for point in set(seen) - public - {meeting, end}:
                assert distance_metres(point, place) >= PRIVATE_METRES
    assert checked > 1000
