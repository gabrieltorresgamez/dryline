"""The gate of milestone 6: at a stop, the recorded weather leads to a drier way (FR20)."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from test_web import AREA, GRID, FakeContent, HourRouter, content

from dryline.adapters.open_meteo import OpenMeteo
from dryline.core.closures import NoClosures
from dryline.core.content import distance_metres
from dryline.core.own import OwnRide
from dryline.core.planning import Ride
from dryline.core.routing import Point
from dryline.planner import Planner

RECORDED = json.loads((Path(__file__).parent / "data" / "open_meteo.json").read_bytes())
GLARUS, KLAUSEN, ZURICH = Point(9.07, 47.04), Point(8.855, 46.868), Point(8.540, 47.378)
NOW = datetime(2026, 12, 27, 9, 30, tzinfo=UTC)  # The rain on the Klausen is about to begin.


def recorded(url: str, _timeout: float) -> bytes:
    """The rain of the Klausen within 15 km of it, and that of Zürich everywhere else."""
    asked = parse_qs(urlsplit(url).query)
    points = zip(asked["longitude"][0].split(","), asked["latitude"][0].split(","), strict=True)
    klausen, zurich = RECORDED
    found = [
        klausen if distance_metres(Point(float(lon), float(lat)), KLAUSEN) < 15_000 else zurich
        for lon, lat in points
    ]
    return json.dumps(found).encode()


def test_fr20_at_a_stop_the_recorded_weather_leads_to_a_drier_way() -> None:
    planner = Planner(
        HourRouter(),
        AREA,
        FakeContent(content()),
        OpenMeteo(now=lambda: NOW, fetch=recorded),
        lambda _: 400.0,
        NoClosures(),
        GRID,
    )
    back = NOW + timedelta(hours=3)
    rest = planner.own(OwnRide((GLARUS, KLAUSEN, ZURICH), date(2026, 12, 27), NOW, NOW))
    ((ride, now),) = planner.rank(rest, NOW, NOW, NOW).fitting
    assert now.outlook == "over"

    # As the app asks for it: as much riding as is left, and time to wait.
    most = ride.riding + timedelta(minutes=10)
    ways = planner.generate(
        Ride(GLARUS, NOW.date(), back - NOW, most, include_unknown=True, end=ZURICH), NOW
    )
    best, forecast = planner.rank(ways, NOW, back, NOW).fitting[0]
    assert forecast.outlook == "dry"
    assert forecast.rank < now.rank
    line = [point for leg in best.legs for point in leg.line]
    assert (line[0], line[-1]) == (GLARUS, ZURICH)
    assert min(distance_metres(point, KLAUSEN) for point in line) > 15_000
