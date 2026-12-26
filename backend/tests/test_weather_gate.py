"""Recorded weather, from the answer of the provider to the ranking and the warnings."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from dryline.adapters.open_meteo import OpenMeteo
from dryline.core.judging import Assessment, Spot, assess, judge
from dryline.core.routing import Point
from dryline.core.weather import cell_of

DATA = Path(__file__).parent / "data" / "open_meteo.json"
KLAUSEN = Point(8.855, 46.868)  # Recorded for 1958 m
ZURICH = Point(8.540, 47.378)  # Recorded for 416 m
SATURDAY = datetime(2026, 12, 26, 9, tzinfo=UTC)
DAY = timedelta(days=1)
THUNDERSTORM = 95


def ride(top: Point, height: float, start: datetime, *, storm: bool = False) -> Assessment:
    """Four hours from Zürich to the top and back. The recording has no storm, so it is added."""
    answer = json.loads(DATA.read_bytes())
    if storm:
        hours = answer[0]["hourly"]
        hours["weather_code"][hours["time"].index(int(start.timestamp()) + 2 * 3600)] = THUNDERSTORM
    forecasts = OpenMeteo(
        now=lambda: SATURDAY, fetch=lambda _url, _timeout: json.dumps(answer).encode()
    ).get([cell_of(KLAUSEN), cell_of(ZURICH)])
    places = [
        Spot(ZURICH, cell_of(ZURICH), 410.0, 0.0, 0.0),
        Spot(top, cell_of(top), height, 0.5, 60_000.0),
        Spot(ZURICH, cell_of(ZURICH), 410.0, 1.0, 120_000.0),
    ]
    weather = judge(places, start, timedelta(hours=4), timedelta(), forecasts)
    return assess(weather, start, SATURDAY)


def test_fr14_fr18_qr18_recorded_rain_ice_storm_and_gaps_are_ranked_and_warned_about() -> None:
    fine = ride(ZURICH, 410.0, SATURDAY)
    icy = ride(KLAUSEN, 1948.0, SATURDAY + 3 * DAY)
    stormy = ride(KLAUSEN, 1948.0, SATURDAY + 3 * DAY, storm=True)
    missing = ride(KLAUSEN, 1948.0, SATURDAY + 5 * DAY)
    wet = ride(KLAUSEN, 1948.0, SATURDAY + DAY)

    order = sorted([wet, missing, stormy, icy, fine], key=lambda one: one.rank)
    assert order == [fine, icy, stormy, missing, wet]
    assert [one.outlook for one in order] == ["dry", "dry", "dry", "unknown", "over"]
    assert [one.weather[1].is_ice_possible for one in order] == [False, True, True, False, True]
    assert [one.weather[1].thunderstorm for one in order] == [False, False, True, None, False]
    # The 2.3 mm of the hour before 10:00 are over when the pass is reached, 10:42 to 11:18.
    assert wet.weather[1].rain == 0.5


def test_fr18_a_pass_far_above_its_forecast_point_still_warns_of_ice() -> None:
    # The forecast is for 416 m, where it stays above 6 °C. The road is at 1948 m.
    found = ride(ZURICH, 1948.0, SATURDAY + 3 * DAY)
    assert [one.is_ice_possible for one in found.weather] == [False, True, False]
