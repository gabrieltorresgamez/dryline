"""Starts Dryline with a made-up forecast, only for load_loops.py. Nobody may plan a ride with it.

It replaces the download, so the app itself has no setting that could show made-up weather to
riders (FR44). Nothing asks Open-Meteo.

python backend/scripts/made_up_weather.py
"""

import json
from datetime import UTC, datetime, time, timedelta
from urllib.parse import parse_qs, urlsplit

from dryline.__main__ import main
from dryline.adapters import open_meteo

HOURS = 7 * 24  # As many as Open-Meteo gives for one day back and six ahead


def forecast(url: str, _timeout: float) -> bytes:
    """Showers that move from west to east, so that days, hours, and places differ."""
    if "latitude" not in url:
        raise OSError("no status of the forecast")  # The app does without.
    asked = parse_qs(urlsplit(url).query)
    first = datetime.combine(datetime.now(UTC) - timedelta(days=1), time(), UTC)
    hours = range(HOURS)
    places = []
    for lon in asked["longitude"][0].split(","):
        wet = [(hour - round(float(lon) * 10)) % 30 < 5 for hour in hours]
        places.append(
            {
                "elevation": 600.0,
                "hourly": {
                    "time": [int(first.timestamp()) + 3600 * hour for hour in hours],
                    "precipitation": [1.2 if is_wet else 0.0 for is_wet in wet],
                    "precipitation_probability": [80 if is_wet else 5 for is_wet in wet],
                    "temperature_2m": [9 + 4 * (6 < hour % 24 < 17) for hour in hours],
                    "wind_gusts_10m": [18.0] * HOURS,
                    "weather_code": [61 if is_wet else 1 for is_wet in wet],
                    "wind_speed_10m": [8.0] * HOURS,
                    "wind_direction_10m": [250] * HOURS,
                    "sunshine_duration": [0 if is_wet else 3000 for is_wet in wet],
                },
            }
        )
    return json.dumps(places if len(places) > 1 else places[0]).encode()


if __name__ == "__main__":
    open_meteo._http_fetch = forecast  # type: ignore[assignment]
    # The limit of free calls. With it, half of the rides had no weather in a new app.
    open_meteo.OpenMeteo._reserve_budget_locked = lambda *asked: asked[-1]  # type: ignore
    main()
