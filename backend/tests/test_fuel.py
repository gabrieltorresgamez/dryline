"""Tests for fuel stations, rest stops, opening hours, and fuel planning (FR8, FR9, FR10, QR16)."""

from __future__ import annotations

import random
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from zoneinfo import ZoneInfo

import pytest

from dryline.core.content import distance_metres
from dryline.core.fuel import (
    MAX_REST_STOPS,
    FuelGap,
    FuelStop,
    arrival_at,
    is_open,
    is_open_during,
    places_along,
    plan,
    without_detour,
)
from dryline.core.judging import Spot
from dryline.core.places import Place
from dryline.core.routing import Leg, NoRouteError, Point
from dryline.core.weather import cell_of

SWITZERLAND = ZoneInfo("Europe/Zurich")


def _local(year: int, month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=SWITZERLAND)


def _line_leg(points: list[Point], seconds: float = 3600.0) -> Leg:
    metres = sum(distance_metres(a, b) for a, b in pairwise(points))
    return Leg(metres, seconds, tuple(points))


# --- Opening hours (FR8) ---


def test_fr8_is_open_24_7_and_whole_day() -> None:
    monday_night = _local(2027, 7, 5, 3, 15)  # Monday
    sunday_late = _local(2027, 7, 4, 23, 59)  # Sunday
    for hours in ("24/7", "00:00-24:00", "00:00-00:00", "Mo-Su 00:00-24:00", "Mo-Su 00:00-00:00"):
        assert is_open(hours, monday_night) is True, hours
        assert is_open(hours, sunday_late) is True, hours


def test_fr8_is_open_weekday_schedule_and_unlisted_days() -> None:
    hours = "Mo-Fr 07:30-11:45,13:30-16:45; Sa 08:00-12:00"
    assert is_open(hours, _local(2027, 7, 5, 7, 29)) is False  # Mo before open
    assert is_open(hours, _local(2027, 7, 5, 7, 30)) is True  # Mo at open
    assert is_open(hours, _local(2027, 7, 5, 11, 45)) is False  # Mo lunch break
    assert is_open(hours, _local(2027, 7, 5, 13, 30)) is True  # Mo afternoon
    assert is_open(hours, _local(2027, 7, 9, 16, 44)) is True  # Fr before close
    assert is_open(hours, _local(2027, 7, 9, 16, 45)) is False  # Fr at close
    assert is_open(hours, _local(2027, 7, 10, 9, 0)) is True  # Sa morning
    assert is_open(hours, _local(2027, 7, 10, 12, 0)) is False  # Sa afternoon
    assert is_open(hours, _local(2027, 7, 11, 10, 0)) is False  # Su unlisted -> closed


def test_fr8_is_open_ph_rules_ignored_and_off_rules() -> None:
    assert is_open("Mo-Su,PH 06:00-22:00", _local(2027, 7, 11, 10, 0)) is True
    assert is_open("Mo-Su,PH 06:00-22:00", _local(2027, 7, 11, 22, 30)) is False
    assert is_open("06:00-22:00", _local(2027, 7, 6, 6, 0)) is True
    assert is_open("06:00-22:00", _local(2027, 7, 6, 5, 59)) is False
    assert is_open("Mo-Sa 06:00-22:00; Su,PH off", _local(2027, 7, 11, 10, 0)) is False
    assert is_open("Mo-Sa 06:00-22:00; PH off", _local(2027, 7, 10, 10, 0)) is True
    # Standalone off rule: Sunday is known closed, other days are unknown (never guess).
    assert is_open("Su,PH off", _local(2027, 7, 11, 10, 0)) is False
    assert is_open("Su,PH off", _local(2027, 7, 5, 10, 0)) is None


def test_fr8_is_open_past_midnight_and_trailing_plus() -> None:
    # Friday and Saturday open 18:00-02:00 -> spills into Saturday and Sunday 00:00-02:00
    hours = "Fr-Sa 18:00-02:00"
    assert is_open(hours, _local(2027, 7, 9, 17, 59)) is False  # Fr
    assert is_open(hours, _local(2027, 7, 9, 23, 30)) is True  # Fr
    assert is_open(hours, _local(2027, 7, 10, 1, 30)) is True  # Sa early morning from Fr
    assert is_open(hours, _local(2027, 7, 10, 2, 0)) is False  # Sa at close
    assert is_open(hours, _local(2027, 7, 11, 1, 0)) is True  # Su early morning from Sa
    assert is_open(hours, _local(2027, 7, 12, 1, 0)) is False  # Mo early morning

    # Trailing '+': open during range, unknown after end time; start+ open from start onward.
    assert is_open("06:00-22:00+", _local(2027, 7, 5, 5, 30)) is False
    assert is_open("06:00-22:00+", _local(2027, 7, 5, 12, 0)) is True
    assert is_open("06:00-22:00+", _local(2027, 7, 5, 22, 30)) is None
    assert is_open("08:00+", _local(2027, 7, 5, 7, 59)) is False
    assert is_open("08:00+", _local(2027, 7, 5, 15, 0)) is True


@pytest.mark.parametrize(
    "hours",
    [
        None,
        "",
        "   ",
        "Apr-Oct Mo-Su 08:00-18:00",
        "sunrise-sunset",
        'Mo-Fr 08:00-18:00 "summer only"',
        "PH off",
        "by appointment",
        "Mo-Fr 25:00-26:00",
        "Mo-Fr 12:00-12:00",
        "Xx 08:00-12:00",
    ],
)
def test_fr8_is_open_unknown_for_unsupported_forms(hours: str | None) -> None:
    assert is_open(hours, _local(2027, 7, 5, 12, 0)) is None


# --- Places along a ride (FR8) ---


def test_fr8_places_along_distance_and_repeat_rules() -> None:
    # Out-and-back ride along latitude 47.0: 8.50 -> 8.60 -> 8.50 (~7.6 km each way)
    out = [Point(8.50 + i * 0.01, 47.0) for i in range(11)]
    back = list(reversed(out))
    leg = _line_leg(out + back[1:])

    # 200 m north of 47.0 is ~0.0018 deg; 80 m is ~0.00072 deg; 800 m is ~0.0072 deg.
    fuel_near_start = Place("fuel", "Start Fuel", Point(8.51, 47.0015), "24/7")
    fuel_near_turn = Place("fuel", "Turn Fuel", Point(8.595, 47.0))  # passes < 2 km apart
    fuel_far = Place("fuel", "Far Fuel", Point(8.55, 47.01))
    rest_near_start = Place("rest_area", "Start Rest", Point(8.51, 47.0005))
    rest_too_far = Place("rest_area", "Far Rest", Point(8.55, 47.004))

    found = places_along(
        [leg], [fuel_near_start, fuel_near_turn, fuel_far, rest_near_start, rest_too_far]
    )

    names = [one.place.name for one in found]
    assert names.count("Start Fuel") == 2  # Passed out and back (> 2 km apart)
    assert names.count("Turn Fuel") == 1  # Passed out and back (< 2 km apart)
    assert "Far Fuel" not in names
    assert names.count("Start Rest") == 1  # Rest stop returned only on first pass
    assert "Far Rest" not in names
    assert [one.metres for one in found] == sorted(one.metres for one in found)


def test_fr8_places_along_caps_rest_stops_preferring_rest_area_and_services() -> None:
    # 60 km straight line east
    line = [Point(8.0 + i * 0.01, 47.0) for i in range(80)]
    leg = _line_leg(line)

    picnics = [
        Place("picnic_site", f"Picnic {i}", Point(8.0 + i * 0.008, 47.0)) for i in range(100)
    ]
    preferred = [
        Place("services", "Services A", Point(8.10, 47.0)),
        Place("rest_area", "Rest B", Point(8.40, 47.0)),
        Place("services", "Services C", Point(8.70, 47.0)),
    ]
    found = places_along([leg], [*picnics, *preferred])

    assert len(found) <= MAX_REST_STOPS
    names = {one.place.name for one in found}
    assert {"Services A", "Rest B", "Services C"}.issubset(names)
    assert [one.metres for one in found] == sorted(one.metres for one in found)


def test_fr8_holidays_and_closing_times_make_opening_hours_unknown() -> None:
    hours = "Mo-Fr 06:00-20:00; PH off"
    whit_monday = _local(2027, 5, 17, 9)
    assert is_open(hours, whit_monday) is None
    assert is_open(hours, _local(2027, 5, 18, 9)) is True
    assert is_open("24/7", whit_monday) is True
    for day in ((2027, 3, 26), (2027, 3, 29), (2027, 5, 6), (2026, 4, 6), (2025, 4, 21)):
        assert is_open(hours, _local(*day, 9)) is None, day  # Around Easter, and Ascension Day

    late = _local(2027, 7, 5, 19, 50)
    assert is_open_during(hours, late, late + timedelta(minutes=5)) is True
    assert is_open_during(hours, late, late + timedelta(minutes=20)) is None
    before_lunch = late.replace(hour=11, minute=45)
    after_lunch = before_lunch + timedelta(minutes=90)
    for lunch in ("Mo-Su 07:30-12:00,13:00-18:00", "Mo-Su 12:00-13:00"):
        assert is_open_during(lunch, before_lunch, after_lunch) is None
    assert is_open_during(hours, late + timedelta(hours=1), late + timedelta(hours=2)) is False


def test_fr10_a_station_on_the_other_side_of_the_motorway_is_left_out() -> None:
    legs = [_line_leg([Point(8.0 + i / 100, 47.0) for i in range(11)])]
    right, wrong, cut_off = (
        Place("fuel", name, Point(8.05, 47.0 + north))
        for name, north in (("right", -0.0005), ("wrong", 0.0005), ("cut off", 0.0006))
    )

    class OneWay:
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            before, place, after = stops
            if place == cut_off.point:
                raise NoRouteError
            extra = 17_000.0 if place == wrong.point else 100.0
            return (Leg(distance_metres(before, after) + extra, 60.0, (before, place, after)),)

    found = places_along(legs, [right, wrong, cut_off])
    assert len(found) == 3
    assert [one.place for one in without_detour(legs, found, OneWay())] == [right]


# --- Arrival time interpolation (FR8, FR12) ---


def test_fr8_fr12_the_arrival_window_at_a_place() -> None:
    dep = datetime(2027, 7, 5, 7, 0, tzinfo=UTC)  # 09:00 CEST
    p0, p1 = Point(8.5, 47.0), Point(8.6, 47.0)
    spots = (
        Spot(p0, cell_of(p0), 400.0, share=0.0, metres=0.0),
        Spot(p1, cell_of(p1), 500.0, share=1.0, metres=100_000.0),
    )
    first, last = arrival_at(50_000.0, spots, dep, timedelta(hours=2), timedelta(minutes=30))
    assert first + (last - first) / 2 == dep + timedelta(hours=1, minutes=15)
    assert last - first == timedelta(minutes=22.5)


# --- Fuel planning (FR10) ---


def test_fr10_the_reserve_is_never_used() -> None:
    # 200 km full, 20% reserve -> 40 km reserve, 160 km usable after fill.
    # Start with 120 km -> 80 km usable. Ride is 300 km.
    stops = [
        FuelStop(0, 50_000.0),
        FuelStop(1, 80_000.0),
        FuelStop(2, 150_000.0),
        FuelStop(3, 240_000.0),
    ]
    result = plan(300_000.0, stops, 200_000.0, 120_000.0, reserve=0.2)
    assert result.stops == (1, 3)  # 0->80 (40 left), fill->240 (40 left), fill->300 (140 left)
    assert result.gaps == ()


def test_fr10_no_stops_needed_when_end_reachable_with_reserve() -> None:
    stops = [FuelStop(0, 50_000.0)]
    result = plan(100_000.0, stops, 200_000.0, 140_000.0, reserve=0.2)
    assert result.stops == ()
    assert result.gaps == ()


def test_fr10_end_must_be_reached_with_reserve() -> None:
    # 100 km ride, 130 km remaining, 40 km reserve -> only 90 km usable, must stop at 50 km.
    stops = [FuelStop(0, 50_000.0)]
    result = plan(100_000.0, stops, 200_000.0, 130_000.0, reserve=0.2)
    assert result.stops == (0,)
    assert result.gaps == ()


def test_fr10_gap_recorded_and_planning_continues_from_next_station() -> None:
    # Usable after fill: 80 km. Start usable: 80 km. Ride: 200 km.
    # Stations at 90 km (unreachable from 0) and 150 km (reachable from 90 km).
    stops = [FuelStop(0, 90_000.0), FuelStop(1, 150_000.0)]
    result = plan(200_000.0, stops, 100_000.0, 100_000.0, reserve=0.2)
    assert result.gaps == (FuelGap(0.0, 90_000.0),)
    assert result.stops == (0, 1)  # The first one after the gap is needed even more.


@pytest.mark.parametrize(
    ("total", "stops", "full", "remaining", "reserve"),
    [
        (100_000.0, [], 200_000.0, 0.0, 0.2),
        (100_000.0, [FuelStop(0, 0.0)], 200_000.0, 0.0, 0.2),
        (100_000.0, [FuelStop(0, 0.0), FuelStop(1, 0.0)], 200_000.0, 0.0, 0.0),
        (100_000.0, [FuelStop(0, 50_000.0), FuelStop(1, 50_000.0)], 100_000.0, 50_000.0, 0.5),
        (100_000.0, [FuelStop(0, 50_000.0)], 100_000.0, 100_000.0, 1.0),
        (0.0, [FuelStop(0, 0.0)], 200_000.0, 0.0, 0.2),
    ],
)
def test_fr10_edge_cases_never_loop(
    total: float,
    stops: list[FuelStop],
    full: float,
    remaining: float,
    reserve: float,
) -> None:
    result = plan(total, stops, full, remaining, reserve)
    assert len(result.stops) <= len(stops)


def test_fr10_qr16_randomized_simulation_preserves_reserve_and_no_false_gaps() -> None:
    rng = random.Random(42)
    for _ in range(300):
        total = rng.uniform(10_000.0, 600_000.0)
        full = rng.uniform(50_000.0, 500_000.0)
        remaining = rng.uniform(0.0, full)
        reserve = rng.choice([0.0, 0.1, 0.2, 0.35, 0.5])
        count = rng.randint(0, 25)
        positions = sorted(rng.uniform(0.0, total) for _ in range(count))
        # Occasionally inject duplicates or stations at 0
        if count >= 2 and rng.random() < 0.2:
            positions[0] = 0.0
        if count >= 3 and rng.random() < 0.2:
            positions[2] = positions[1]
        fuel_stops = [FuelStop(i, pos) for i, pos in enumerate(positions)]

        result = plan(total, fuel_stops, full, remaining, reserve)

        reserve_metres = reserve * full
        stop_positions = {fuel_stops[i].metres for i in result.stops}
        gap_by_start = {gap.from_metres: gap for gap in result.gaps}

        # Check no gap is reported where a usable station was actually reachable.
        pos = 0.0
        tank = remaining
        visited_stops = list(result.stops)
        stop_cursor = 0
        gap_cursor = 0
        while pos < total:
            # A stop right at pos (e.g. metre 0) is filled before leaving pos.
            if (
                stop_cursor < len(visited_stops)
                and fuel_stops[visited_stops[stop_cursor]].metres == pos
            ):
                stop_cursor += 1
                tank = full
                continue
            usable = (
                max(0.0, tank - reserve_metres)
                if pos == 0.0 and not stop_cursor
                else tank - reserve_metres
            )
            if gap_cursor < len(result.gaps) and result.gaps[gap_cursor].from_metres == pos:
                gap = result.gaps[gap_cursor]
                gap_cursor += 1
                assert gap.from_metres < gap.to_metres
                # No station strictly ahead (or >= 0 at start before fill) could be reached
                reachable_end = pos + usable
                assert reachable_end < total - 1e-6
                for s in fuel_stops:
                    if pos == 0.0 and tank == remaining and pos not in stop_positions:
                        assert not (0.0 <= s.metres <= reachable_end - 1e-6)
                    else:
                        assert not (pos < s.metres <= reachable_end - 1e-6)
                pos = gap.to_metres
                if pos < total:
                    assert fuel_stops[visited_stops[stop_cursor]].metres == pos
                    stop_cursor += 1
                if pos < total:
                    # Continued from next station as if filled there
                    tank = full
            elif stop_cursor < len(visited_stops):
                nxt_pos = fuel_stops[visited_stops[stop_cursor]].metres
                stop_cursor += 1
                tank -= nxt_pos - pos
                assert tank >= reserve_metres - 1e-6
                pos = nxt_pos
                tank = full
            else:
                tank -= total - pos
                assert tank >= reserve_metres - 1e-6
                pos = total

        assert stop_cursor == len(visited_stops)
        assert gap_cursor == len(result.gaps)
        assert len(gap_by_start) == len(result.gaps)
