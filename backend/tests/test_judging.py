from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from dryline.core.content import distance_metres
from dryline.core.judging import (
    Assessment,
    Limits,
    Weather,
    _turns,
    arrival,
    assess,
    best_departure,
    daylight,
    heights_along,
    judge,
    spots,
    unknown_heights,
    wet_road,
)
from dryline.core.routing import Leg, Point
from dryline.core.weather import Cell, Forecast, Hour, Wind, cell_of

NINE = datetime(2027, 7, 3, 9, tzinfo=UTC)
H = timedelta(hours=1)
FINE = Hour(rain=0.0, rain_probability=5.0, temperature=20.0, gusts=15.0, thunderstorm=False)
VALLEY = Point(8.0, 47.0)
TOP = Point(8.4, 47.0)
RIDE = (
    Leg(30_000.0, 7200.0, (VALLEY, TOP)),
    Leg(30_000.0, 7200.0, (TOP, VALLEY)),
)
PLACES = spots(RIDE, lambda point: 1900.0 if point == TOP else 400.0)


def weather_of(
    changes: Mapping[tuple[Point, int], Hour | None] | None = None, height: float = 400.0
) -> dict[Cell, Forecast]:
    """Fine weather until 20 o'clock, also the day before, with changes by place and hour."""
    found = {}
    for place in (VALLEY, TOP):
        hours: dict[datetime, Hour] = {NINE + i * H: FINE for i in range(-33, 12)}
        for (where, hour), change in (changes or {}).items():
            if where == place and change is None:
                del hours[NINE.replace(hour=hour)]
            elif where == place and change is not None:
                hours[NINE.replace(hour=hour)] = change
        found[cell_of(place)] = Forecast(height, NINE - 9 * H, NINE - H, hours)
    return found


def at_nine(forecasts: dict[Cell, Forecast], now: datetime = NINE) -> Assessment:
    return assess(judge(PLACES, NINE, 4 * H, 0 * H, forecasts), NINE, now)


def test_fr12_the_window_widens_with_riding_and_breaks() -> None:
    assert arrival(NINE, 0, 4 * H, H) == (NINE, NINE)
    early, late = arrival(NINE, 0.5, 4 * H, 0 * H)
    assert (early, late) == (NINE + 1.7 * H, NINE + 2.3 * H)
    with_break = arrival(NINE, 0.5, 4 * H, H)
    assert with_break[1] - with_break[0] > late - early


def test_qr1_the_window_is_never_more_than_45_minutes_each_way() -> None:
    early, late = arrival(NINE, 1, 9 * H, H)
    assert (early, late) == (NINE + 9.25 * H, NINE + 10.75 * H)


def test_spots_cover_the_start_the_top_and_the_end() -> None:
    assert [spot.point for spot in PLACES] == [VALLEY, TOP, VALLEY]
    assert [spot.share for spot in PLACES] == [0, 0.5, 1]
    assert [spot.height for spot in PLACES] == [400, 1900, 400]


def test_fr15_fine_weather_is_dry() -> None:
    found = at_nine(weather_of())
    assert (found.outlook, found.hazards, found.has_gaps) == ("dry", 0, False)


@pytest.mark.parametrize(("rain", "outlook"), [(0.04, "dry"), (0.06, "over"), (0.1, "over")])
def test_fr15_trace_rain_is_compared_rounded(rain: float, outlook: str) -> None:
    assert at_nine(weather_of({(TOP, 11): replace(FINE, rain=rain)})).outlook == outlook


def test_fr15_only_the_arrival_window_counts() -> None:
    # The top is reached between 10:42 and 11:18.
    assert at_nine(weather_of({(TOP, 9): replace(FINE, rain=5.0)})).outlook == "dry"
    assert at_nine(weather_of({(TOP, 12): replace(FINE, rain=5.0)})).outlook == "dry"
    assert at_nine(weather_of({(TOP, 10): replace(FINE, rain=5.0)})).outlook == "over"


@pytest.mark.parametrize("field", ["rain", "temperature", "gusts", "thunderstorm"])
def test_qr18_a_missing_value_is_never_dry(field: str) -> None:
    changed = replace(FINE, **{field: None})
    found = at_nine(weather_of({(TOP, 11): changed}))
    assert (found.outlook, found.has_gaps) == ("unknown", True)


def test_qr18_a_missing_hour_or_place_is_never_dry() -> None:
    assert at_nine(weather_of({(TOP, 11): None})).outlook == "unknown"
    assert at_nine({cell_of(VALLEY): weather_of()[cell_of(VALLEY)]}).outlook == "unknown"
    assert at_nine({}).outlook == "unknown"


def test_fr15_the_least_rain_stands_beside_the_most() -> None:
    drizzle = {(TOP, 10): replace(FINE, rain=1.24), (TOP, 11): replace(FINE, rain=0.21)}
    found = at_nine(weather_of(drizzle))
    assert (found.weather[1].least_rain, found.weather[1].rain) == (0.2, 1.2)
    assert found.outlook == "over"


@pytest.mark.parametrize("missing", [None, replace(FINE, rain=None)])
def test_qr18_a_missing_hour_leaves_the_least_rain_unknown(missing: Hour | None) -> None:
    top = at_nine(weather_of({(TOP, 10): missing, (TOP, 11): replace(FINE, rain=2.0)})).weather[1]
    assert (top.least_rain, top.rain) == (None, 2.0)


def test_fr13_the_strongest_wind_in_the_window_counts_with_its_direction() -> None:
    windy = {
        (TOP, 9): replace(FINE, wind=Wind(90.0, 10.0)),  # Before the window
        (TOP, 10): replace(FINE, wind=Wind(30.0, 270.0)),
        (TOP, 11): replace(FINE, wind=Wind(12.0, 90.0)),
    }
    top = at_nine(weather_of(windy)).weather[1]
    assert top.wind == Wind(30.0, 270.0)


def test_qr18_a_missing_wind_is_unknown_and_changes_nothing_else() -> None:
    found = at_nine(weather_of({(TOP, 10): replace(FINE, wind=Wind(30.0, 270.0))}))
    assert found.weather[1].wind is None
    assert (found.outlook, found.has_gaps) == ("dry", False)


def test_qr18_known_rain_counts_even_if_another_hour_is_missing() -> None:
    found = at_nine(weather_of({(TOP, 10): None, (TOP, 11): replace(FINE, rain=2.0)}))
    assert (found.outlook, found.has_gaps) == ("over", True)


def test_qr18_a_forecast_is_old_after_three_hours() -> None:
    assert at_nine(weather_of(), NINE + 2 * H).outlook == "dry"  # The newest at 8.
    found = at_nine(weather_of(), NINE + 2.1 * H)
    assert (found.outlook, found.is_old) == ("unknown", True)


def test_fr18_ice_is_judged_at_the_height_of_the_road() -> None:
    # 10 °C in the valley at 400 m, but the road goes up to 1900 m.
    cold = {
        (place, h): replace(FINE, temperature=10.0) for place in (VALLEY, TOP) for h in range(9, 15)
    }
    found = at_nine(weather_of(cold))
    start, top, _ = found.weather
    assert top.temperature == 0.2  # 10 - 1500 * 0.0065, rounded
    assert (start.is_ice_possible, top.is_ice_possible, found.hazards) == (False, True, 1)


def test_fr18_exactly_three_degrees_is_possible_ice() -> None:
    found = at_nine(weather_of({(VALLEY, 9): replace(FINE, temperature=3.0)}))
    assert found.weather[0].is_ice_possible


def test_qr18_without_a_road_height_the_temperature_is_missing() -> None:
    places = [replace(spot, height=None) for spot in PLACES]
    found = assess(judge(places, NINE, 4 * H, 0 * H, weather_of()), NINE, NINE)
    assert found.weather[0].temperature is None
    assert found.outlook == "unknown"


def test_fr18_storms_and_gusts() -> None:
    stormy = replace(FINE, gusts=60.0, thunderstorm=True)
    found = at_nine(weather_of({(TOP, 11): stormy, (TOP, 10): None}))
    assert found.weather[1].thunderstorm and found.weather[1].has_strong_gusts
    assert found.hazards == 2


def test_fr14_dry_before_unknown_before_wet() -> None:
    dry = at_nine(weather_of())
    windy = at_nine(weather_of({(TOP, 11): replace(FINE, gusts=80.0)}))
    unknown = at_nine({})
    damp = at_nine(weather_of({(TOP, 11): replace(FINE, rain=0.2)}))
    wet = at_nine(weather_of({(TOP, 11): replace(FINE, rain=4.0)}))
    order = [wet, unknown, damp, windy, dry]
    assert sorted(order, key=lambda one: one.rank) == [dry, windy, unknown, damp, wet]


def test_fr17_rain_up_to_the_limit_is_fine_but_never_called_dry() -> None:
    drizzle = weather_of({(TOP, 11): replace(FINE, rain=0.5)})
    assert limited(drizzle, Limits(rain=0.5)).outlook == "within"
    assert limited(drizzle, Limits(rain=0.4)).outlook == "over"
    assert limited(weather_of(), Limits(rain=0.5)).outlook == "dry"


def test_fr17_cold_and_wind_can_have_a_limit() -> None:
    fresh = weather_of({(TOP, 11): replace(FINE, temperature=15.0, gusts=45.0)}, height=1900.0)
    assert limited(fresh, Limits(coldest=15, gusts=45)).outlook == "dry"
    assert limited(fresh, Limits(coldest=15.5)).over == ("cold",)
    assert limited(fresh, Limits(gusts=40, coldest=16)).over == ("cold", "gusts")
    assert limited(fresh, Limits(gusts=40)).outlook == "over"


def test_fr17_qr18_with_a_limit_missing_and_old_data_is_still_unknown() -> None:
    relaxed = Limits(rain=5, coldest=-10, gusts=100)
    drizzle = replace(FINE, rain=0.5)
    gap = weather_of({(TOP, 11): drizzle, (TOP, 10): None})
    assert limited(gap, relaxed).outlook == "unknown"
    assert limited(weather_of({(TOP, 11): drizzle}), relaxed, NINE + 3 * H).outlook == "unknown"
    assert limited({}, relaxed).outlook == "unknown"


def test_fr17_between_two_rides_over_a_limit_the_better_one_comes_first() -> None:
    windy = weather_of({(TOP, 11): replace(FINE, gusts=50.0)})
    cold = weather_of({(TOP, 11): replace(FINE, gusts=50.0, temperature=16.0)}, height=1900.0)
    limits = Limits(gusts=40, coldest=18)
    assert limited(windy, Limits(gusts=40)).rank < limited(cold, limits).rank


def limited(forecasts: dict[Cell, Forecast], limits: Limits, now: datetime = NINE) -> Assessment:
    return assess(judge(PLACES, NINE, 4 * H, 0 * H, forecasts), NINE, now, limits)


def best(
    forecasts: dict[Cell, Forecast],
    back: datetime,
    now: datetime = NINE - H,
    end: datetime = NINE + 12 * H,
) -> datetime:
    return best_departure(PLACES, NINE, back, 4 * H, 0 * H, forecasts, now, end).departure


def test_fr16_rain_in_the_morning_suggests_leaving_later() -> None:
    wet = replace(FINE, rain=1.0)
    morning = weather_of({(VALLEY, 9): wet, (VALLEY, 10): wet})
    assert best(morning, NINE + 8 * H) == NINE + 2 * H


def test_fr16_the_ride_still_ends_in_the_window() -> None:
    wet = replace(FINE, rain=1.0)
    morning = weather_of({(VALLEY, hour): wet for hour in range(9, 12)})
    assert best(morning, NINE + 5 * H) <= NINE + H


def test_fr16_the_earliest_of_equal_times() -> None:
    assert best(weather_of(), NINE + 8 * H) == NINE


def test_fr16_never_suggests_a_time_that_has_passed() -> None:
    wet = replace(FINE, rain=1.0)
    evening = weather_of({(VALLEY, h): wet for h in (13, 14, 15, 16, 17)})
    assert best(evening, NINE + 8 * H, now=NINE + 1.2 * H) == NINE + 1.5 * H


def test_swiss_time_and_utc_give_the_same_weather() -> None:
    swiss = NINE.astimezone(ZoneInfo("Europe/Zurich"))
    rain = weather_of({(TOP, 11): replace(FINE, rain=1.0)})
    assert judge(PLACES, swiss, 4 * H, 0 * H, rain) == judge(PLACES, NINE, 4 * H, 0 * H, rain)


def test_fr18_the_highest_point_is_always_checked() -> None:
    line = tuple(Point(8.0 + i / 1000, 47.0) for i in range(11))  # Less than two minutes.
    found = spots((Leg(1000.0, 60.0, line),), lambda point: 900.0 if point == line[7] else 400.0)
    assert [spot.point for spot in found] == [line[0], line[6], line[7], line[10]]


def test_fr24_a_slow_pass_road_does_not_move_the_kilometres() -> None:
    fast, slow = Leg(60_000.0, 2400.0, (VALLEY, TOP)), Leg(15_000.0, 2400.0, (TOP, VALLEY))
    found = spots((fast, slow), lambda _: 400.0)
    assert [(spot.share, spot.metres) for spot in found] == [(0, 0), (0.5, 60_000), (1, 75_000)]


def test_qr18_a_gap_never_makes_a_ride_rank_better() -> None:
    damp = replace(FINE, rain=0.3)
    known = at_nine(weather_of({(TOP, 10): damp, (TOP, 11): damp}))
    gaps = at_nine(weather_of({(TOP, 11): replace(FINE, rain=0.2), (VALLEY, 9): None}))
    assert known.rank < gaps.rank


def test_qr18_leaving_later_does_not_hide_ice_behind_the_end_of_the_forecast() -> None:
    changes: dict[tuple[Point, int], Hour | None] = {
        (place, h): None for place in (VALLEY, TOP) for h in range(12, 21)
    }
    changes |= {(TOP, h): replace(FINE, temperature=5.0) for h in (10, 11)}
    forecasts = weather_of(changes)
    for end in (NINE + 3 * H, NINE + 12 * H):
        found = best_departure(PLACES, NINE, NINE + 8 * H, 4 * H, 0 * H, forecasts, NINE - H, end)
        assert (found.departure, found.hazards) == (NINE, 1)


def test_fr44_known_rain_is_not_dodged_by_leaving_after_the_forecast_ends() -> None:
    wet = replace(FINE, rain=2.0)
    changes: dict[tuple[Point, int], Hour | None] = {
        (place, h): wet if h < 14 else None for place in (VALLEY, TOP) for h in range(9, 21)
    }
    assert best(weather_of(changes), NINE + 9 * H, end=NINE + 5 * H) == NINE


def test_fr44_without_any_forecast_the_length_of_a_ride_does_not_count() -> None:
    longer = (*RIDE, *RIDE)
    places = spots(longer, lambda _: 400.0)
    long_ride = assess(judge(places, NINE, 8 * H, 0 * H, {}), NINE, NINE)
    assert len(places) > len(PLACES)
    assert long_ride.rank == at_nine({}).rank


def test_fr12_a_window_that_ends_on_the_hour_leaves_out_the_next_hour() -> None:
    # 5 h 15 min, and the longest spread of 45 min, end at 15:00.
    (spot,) = [spot for spot in PLACES if spot.share == 1]
    late = weather_of({(VALLEY, 15): replace(FINE, rain=5.0)})
    (found,) = judge([spot], NINE, 5.25 * H, 0 * H, late)
    assert found.latest == NINE + 6 * H
    assert found.rain == 0


def test_fr18_gusts_are_judged_as_shown() -> None:
    found = at_nine(weather_of({(TOP, 11): replace(FINE, gusts=59.6)}))
    assert (found.weather[1].gusts, found.weather[1].has_strong_gusts) == (60, True)


def test_fr22_high_roads_away_from_the_known_passes_are_unknown() -> None:
    line = tuple(Point(8.0 + i / 100, 47.0) for i in range(61))
    first, second = Point(8.15, 47.0), Point(8.45, 47.0)

    def two_mountains(point: Point) -> float:
        nearest = min(abs(point.lon - top.lon) for top in (first, second))
        return max(500.0, 2000.0 - nearest * 15_000)

    places = spots([Leg(45_000.0, 3600.0, line)], two_mountains)
    both = unknown_heights(places, [])
    assert len(both) == 2
    (one,) = unknown_heights(places, [first])
    assert distance_metres(one.point, second) < 2500
    assert unknown_heights(places, [first, second]) == ()
    # The quick check finds the same ones.
    quick = heights_along(line, two_mountains)
    for sample, exact in zip(unknown_heights(quick, []), both, strict=True):
        assert distance_metres(sample.point, exact.point) < 1000
    assert len(unknown_heights(quick, [first])) == 1
    assert unknown_heights(quick, [first, second]) == ()
    assert unknown_heights(spots([Leg(45_000.0, 3600.0, line)], lambda _: 1300.0), []) == ()
    assert unknown_heights(spots([Leg(45_000.0, 3600.0, line)], lambda _: None), []) == ()


@pytest.mark.parametrize(
    ("heights", "tops"),
    [
        ([1820, 1826, 1400, 800], []),  # Out of a high valley
        ([1750, 1900, 800], [1]),  # A pass close to a high start
        ([800, 1900, 1750], [1]),  # The same at the end
        ([1390, 1420, 1400], []),
        ([1350, 1500, 1350], [1]),
        ([400, 2000, 1850, 1950, 400, 1500, 500], [1, 5]),
        ([None, 400, None, 1500, 400], [3]),
        ([400, 1500, 1900], []),  # The end itself is the highest place.
        ([], []),
    ],
)
def test_fr22_the_tops_of_a_ride(heights: list[float | None], tops: list[int]) -> None:
    assert _turns(heights)[0] == tops


def a_wet(changes: Mapping[tuple[Point, int], Hour | None]) -> tuple[Point, int] | str | None:
    """Where and at what hour the road is first wet. The ride is at the top around 11 o'clock."""
    forecasts = weather_of(changes)
    found = wet_road(judge(PLACES, NINE, 4 * H, 0 * H, forecasts), forecasts)
    return (found.spot.point, found.earliest.hour) if isinstance(found, Weather) else found


SHOWER = replace(FINE, rain=0.4)
# The top is 1,500 m above the forecast, so it is about 10 degrees colder there.
COOL = replace(FINE, temperature=12.0)
SNOW = replace(FINE, temperature=5.0, rain=0.4)


def test_fr43_roads_are_wet_for_some_hours_after_rain() -> None:
    assert a_wet({}) is None
    assert a_wet({(VALLEY, 6): SHOWER}) == (VALLEY, 9)
    assert a_wet({(VALLEY, 5): SHOWER}) is None
    assert a_wet({(TOP, 9): SHOWER}) == (TOP, 10)


def test_fr43_roads_stay_wet_for_longer_when_it_is_cold_and_after_snow() -> None:
    cold = {(TOP, hour): COOL for hour in (10, 11)}
    assert a_wet({(TOP, 6): SHOWER}) is None
    assert a_wet({**cold, (TOP, 5): SHOWER}) == (TOP, 10)
    assert a_wet({(TOP, 5): SNOW}) == (TOP, 10)


def test_fr43_the_drying_time_counts_from_the_first_possible_arrival() -> None:
    """After 6 hours, the arrival is only known to 90 minutes, here from 14:15 to 15:45."""
    for hour, is_wet in ((11, True), (10, False)):
        forecasts = weather_of({(VALLEY, hour): SHOWER})
        found = wet_road(judge(PLACES, NINE, 6 * H, 0 * H, forecasts), forecasts)
        assert isinstance(found, Weather) == is_wet


def test_fr43_the_rain_during_the_ride_is_not_named_again() -> None:
    assert a_wet({(TOP, hour): SHOWER for hour in (9, 10, 11)}) is None


def test_fr43_qr18_missing_hours_are_unknown_and_not_dry() -> None:
    assert a_wet({(VALLEY, 7): None}) == "unknown"
    assert a_wet({(VALLEY, 7): None, (TOP, 9): SHOWER}) == (TOP, 10)
    assert wet_road(judge(PLACES, NINE, 4 * H, 0 * H, {}), {}) == "unknown"
    # Snow from the night before could still be there.
    assert a_wet({(VALLEY, 1): None}) == "unknown"
    assert a_wet({(TOP, 2): replace(SHOWER, temperature=None)}) == "unknown"


@pytest.mark.parametrize(
    ("point", "day", "expected"),
    [  # From the solar calculator of the US weather service (NOAA) formulas, in UTC
        (Point(8.54, 47.37), date(2027, 6, 21), "19:26"),
        (Point(8.54, 47.37), date(2027, 12, 21), "15:37"),
        (Point(6.14, 46.20), date(2027, 3, 20), "17:48"),
    ],
)
def test_fr43_sunset(point: Point, day: date, expected: str) -> None:
    hour, minute = map(int, expected.split(":"))
    right = datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)
    assert abs(daylight(point, day)[1] - right) < timedelta(minutes=3)


def test_fr43_sunrise() -> None:
    rise, _ = daylight(Point(8.54, 47.37), date(2027, 12, 21))
    assert abs(rise - datetime(2027, 12, 21, 7, 9, tzinfo=UTC)) < timedelta(minutes=3)


def test_fr59_the_warmest_hour_stands_beside_the_coldest() -> None:
    warm = {(TOP, 10): replace(FINE, temperature=27.0), (TOP, 11): replace(FINE, temperature=30.0)}
    top = at_nine(weather_of(warm, height=1900.0)).weather[1]
    assert (top.temperature, top.warmest) == (27.0, 30.0)
    missing = {(TOP, 10): None, (TOP, 11): replace(FINE, temperature=30.0)}
    assert at_nine(weather_of(missing)).weather[1].warmest is None


@pytest.mark.parametrize("missing", [None, replace(FINE, rain_probability=None)])
def test_fr59_qr18_a_missing_hour_leaves_the_chance_of_rain_unknown(missing: Hour | None) -> None:
    assert at_nine(weather_of()).weather[1].rain_probability == 5.0
    assert at_nine(weather_of({(TOP, 10): missing})).weather[1].rain_probability is None
