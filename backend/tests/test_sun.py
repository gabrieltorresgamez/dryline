"""Sunshine and mountain shadows along a ride (FR51, QR18)."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from dryline.core.content import Loop
from dryline.core.judging import Limits, Spot, Weather, assess, daylight, judge
from dryline.core.planning import Suggestion
from dryline.core.routing import Leg, Point
from dryline.core.sun import (
    Horizon,
    Look,
    advantage,
    look_of,
    mean,
    mostly_sunny,
    sun_at,
    sunshine,
    with_sun,
)
from dryline.core.weather import Forecast, Hour, Sun, cell_of
from dryline.planner import rank_of

ZURICH = Point(8.54, 47.38)
NINE = datetime(2027, 7, 3, 9, tzinfo=UTC)
H = timedelta(hours=1)
FINE = Hour(0.0, 5.0, 20.0, 15.0, False, sunshine=1.0)
SUNNY, SHADOW, DARK = Sun(1.0, 0.0, 0.0), Sun(0.0, 1.0, 0.0), Sun(0.0, 0.0, 1.0)


def flat(asked: Sequence[tuple[Point, float]]) -> list[tuple[float, float]]:
    return [(0.0, -90.0)] * len(asked)


def ride(
    hour: Hour | None = FINE, horizon: Horizon = flat, start: datetime = NINE
) -> tuple[Weather, ...]:
    """Four hours in one place."""
    places = [Spot(ZURICH, cell_of(ZURICH), 400.0, share, 0.0) for share in (0.0, 0.5, 1.0)]
    hours = {start + i * H: hour for i in range(6)} if hour else {}
    forecasts = {cell_of(ZURICH): Forecast(400.0, start, start, hours)}
    weather = judge(places, start, 4 * H, 0 * H, forecasts)
    return with_sun([assess(weather, start, start)], forecasts, horizon)[0].weather


def test_fr51_the_sun_stands_where_it_should() -> None:
    for day in (date(2027, 3, 20), date(2027, 6, 21), date(2027, 12, 21)):
        rise, down = daylight(ZURICH, day)
        for time in (rise, down):
            assert sun_at(ZURICH, time)[1] == pytest.approx(-0.83, abs=0.5)
        assert sun_at(ZURICH, rise)[0] < 180 < sun_at(ZURICH, down)[0]
    # Noon on the longest day: 90 - 47.38 + 23.44 degrees high, in the south.
    direction, height = sun_at(ZURICH, datetime(2027, 6, 21, 11, 28, tzinfo=UTC))
    assert direction == pytest.approx(180, abs=1)
    assert height == pytest.approx(66.06, abs=0.2)


def test_fr51_a_mountain_hides_the_sun_only_where_it_stands_higher() -> None:
    asked: list[tuple[Point, float]] = []

    def in_the_east(places: Sequence[tuple[Point, float]]) -> list[tuple[float, float]]:
        asked.extend(places)
        return [(80.0 if direction < 160 else 0.0, -90.0) for _, direction in places]

    looks = [look_of(one.sun) for one in ride(horizon=in_the_east)]
    assert looks == ["shadow", "part_shadow", "sunny"]  # At 9:00, 11:00, and 13:00 UTC
    assert len(asked) == 9


def test_qr2_all_rides_need_one_look_at_the_mountains() -> None:
    asked: list[int] = []

    def in_the_east(places: Sequence[tuple[Point, float]]) -> list[tuple[float, float]]:
        asked.append(len(places))
        return [(90.0 if direction < 120 else 0.0, -90.0) for _, direction in places]

    rides = [assess(ride(start=NINE - i * H), NINE, NINE) for i in range(3)]
    together = with_sun(rides, {}, in_the_east)
    assert len(asked) == 1
    assert together == [with_sun([one], {}, in_the_east)[0] for one in rides]
    assert len({one.weather for one in together}) == 3


def test_fr12_a_window_that_ends_on_the_hour_needs_no_later_forecast() -> None:
    spot = Spot(ZURICH, cell_of(ZURICH), 400.0, 1.0, 0.0)
    # From 13:30 to exactly 15:00, and the forecast ends there.
    forecasts = {
        cell_of(ZURICH): Forecast(400.0, NINE, NINE, {NINE + i * H: FINE for i in range(6)})
    }
    weather = judge([spot], NINE, 4.5 * H, 0.75 * H, forecasts)
    assert weather[0].latest == NINE + 6 * H
    (found,) = with_sun([assess(weather, NINE, NINE)], forecasts, flat)
    assert (found.outlook, look_of(found.weather[0].sun)) == ("dry", "sunny")


def test_fr51_clouds_and_the_night_are_not_sunny() -> None:
    assert {look_of(one.sun) for one in ride(replace(FINE, sunshine=0.1))} == {"cloudy"}
    assert {look_of(one.sun) for one in ride(replace(FINE, sunshine=0.4))} == {"mixed"}
    midnight = ride(start=datetime(2027, 7, 3, 21, tzinfo=UTC))
    assert {look_of(one.sun) for one in midnight} == {"dark"}


def test_qr18_missing_sunshine_or_heights_are_never_sunny() -> None:
    for weather in (
        ride(replace(FINE, sunshine=None)),
        ride(None),
        ride(horizon=lambda asked: [(0.0, 90.0)] * len(asked)),
    ):
        assert {look_of(one.sun) for one in weather} == {None}
        assert (sunshine(weather), mostly_sunny(weather)) == (0.0, (False, None))
    # A mountain is known without a forecast.
    behind = ride(None, lambda asked: [(80.0, 90.0)] * len(asked))
    assert {look_of(one.sun) for one in behind} == {"shadow"}


@pytest.mark.parametrize(
    ("suns", "look"),
    [
        ([SUNNY, SUNNY, SUNNY, SHADOW], "sunny"),
        ([SUNNY, SHADOW], "part_shadow"),
        ([SHADOW, SHADOW, DARK], "shadow"),
        ([SUNNY, None], None),
        ([SUNNY, Sun(None, 0.0, 0.0)], None),
    ],
)
def test_qr18_a_part_is_what_most_of_it_is_or_unknown(
    suns: list[Sun | None], look: Look | None
) -> None:
    assert look_of(mean(suns)) == look


def test_fr51_qr18_a_gap_counts_only_if_a_mountain_there_could_hide_the_sun() -> None:
    height = sun_at(ZURICH, NINE)[1]  # At the start of the ride

    def look(known: float, possible: float) -> Look | None:
        return look_of(ride(horizon=lambda asked: [(known, possible)] * len(asked))[0].sun)

    assert look(height - 2, height - 1) == "sunny"
    assert look(height - 2, height - 0.4) is None  # Within the margin
    assert look(height - 2, 90) is None
    assert look(height - 0.4, 90) == "shadow"  # Of a mountain that is known


def in_order(*suns: Sun | None) -> list[Weather]:
    (first, *_) = ride()
    return [
        replace(first, earliest=NINE + i * H, latest=NINE + i * H + H / 2, sun=sun)
        for i, sun in enumerate(suns)
    ]


def test_fr51_the_reason_names_when_the_shadow_begins() -> None:
    assert mostly_sunny(in_order(SUNNY, SUNNY, SUNNY)) == (True, None)
    then = NINE + 3 * H + H / 4
    assert mostly_sunny(in_order(SUNNY, SUNNY, SUNNY, SHADOW, SHADOW, DARK)) == (True, then)
    # It comes back, it was never sunny before, or it is too short to matter.
    assert mostly_sunny(in_order(SUNNY, SHADOW, SHADOW, SUNNY)) == (False, None)
    assert mostly_sunny(in_order(SHADOW, SHADOW)) == (False, None)
    assert mostly_sunny(in_order(*[SUNNY] * 11, SHADOW)) == (True, None)
    # Most of the ride has to be before it.
    assert mostly_sunny(in_order(SUNNY, *[SHADOW] * 9)) == (False, None)
    # The same limit as for the parts in the chart, without rounding.
    assert mostly_sunny(in_order(*[Sun(0.66, 0.0, 0.0)] * 3)) == (False, None)
    # The end of the day is said elsewhere (FR43).
    assert mostly_sunny(in_order(SUNNY, SUNNY, DARK, DARK)) == (False, None)


def test_fr51_fr15_fr43_the_sun_never_outweighs_a_short_shower_or_a_wet_road() -> None:
    dry = tuple(replace(one, sun=SUNNY, checked=NINE) for one in ride() * 20)
    limits = Limits(rain=1.0)
    assert advantage(assess(dry, NINE, NINE, limits)) == 1
    shower = assess((*dry, replace(dry[0], rain=0.1)), NINE, NINE, limits)
    assert (shower.outlook, shower.rank[3]) == ("within", 0)  # Rounded away
    assert advantage(shower) == 0
    for wet in ("unknown", dry[0]):
        assert advantage(replace(assess(dry, NINE, NINE), wet=wet)) == 0


def test_fr51_fr15_fr18_the_sun_only_decides_between_equal_rides() -> None:
    def rank(
        sun: Sun | None, *, now: datetime = NINE, is_riding_first: bool = False, **weather: Any
    ) -> tuple[float, ...]:
        legs = (Leg(60_000.0, 4 * 3600.0, (ZURICH, ZURICH)),)
        found = Suggestion(Loop("x", "", "", False, (), ()), (), legs, 4 * H, 0 * H, ())
        limits = Limits(rain=2.0, is_riding_first=is_riding_first)
        every = tuple(replace(one, sun=sun, checked=NINE, **weather) for one in ride())
        return rank_of(found, assess(every, NINE, now, limits), limits)

    for is_riding_first in (False, True):
        sunny = rank(SUNNY, is_riding_first=is_riding_first)
        shady = rank(SHADOW, is_riding_first=is_riding_first)
        assert sunny < shady == rank(None, is_riding_first=is_riding_first)
        every_worse: list[dict[str, Any]] = [
            {"rain": 0.1},
            {"rain": 3.0},
            {"temperature": 1.0},
            {"gusts": 70.0},
        ]
        for worse in every_worse:
            assert shady < rank(SUNNY, is_riding_first=is_riding_first, **worse)
        assert shady < rank(SUNNY, is_riding_first=is_riding_first, is_complete=False)
        # Here everything else is equal after rounding, so the sun must not count.
        for risk in ({"rain_probability": 30.0}, {"rain_probability": None}):
            assert shady == rank(SUNNY, is_riding_first=is_riding_first, **risk)
    # An old forecast doesn't count as sunny.
    old = NINE + 4 * H
    assert rank(SUNNY, now=old) == rank(SHADOW, now=old)
