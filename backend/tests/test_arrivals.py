"""The script that measures QR1, with made-up rides on a straight road."""

import runpy
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dryline.core.content import distance_metres
from dryline.core.routing import Leg, Point

SCRIPT = runpy.run_path(str(Path(__file__).parents[1] / "scripts/check_arrivals.py"))
NINE = datetime(2027, 7, 3, 9, tzinfo=UTC)


class Straight:
    """60 km/h."""

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        metres = distance_metres(stops[0], stops[-1])
        return (Leg(metres, metres / 60_000 * 3600, (stops[0], stops[-1])),)


def a_ride(folder: Path, kmh: float) -> Path:
    """About 76 km to the east. The recording starts an hour before the ride."""
    points = [Point(8.0 + i / 100, 47.0) for i in range(101)]
    lines = [(points[0], NINE - timedelta(hours=1))]
    for i, point in enumerate(points[1:]):
        hours = distance_metres(points[0], points[1]) * i / 1000 / kmh
        lines.append((point, NINE + timedelta(hours=hours)))
    path = folder / "ride.gpx"
    path.write_text(
        '<gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>'
        + "".join(
            f'<trkpt lon="{p.lon}" lat="{p.lat}"><time>{t:%FT%TZ}</time></trkpt>' for p, t in lines
        )
        + "</trkseg></trk></gpx>"
    )
    return path


@pytest.mark.parametrize(("kmh", "is_inside"), [(60, True), (40, False), (90, False)])
def test_qr1_recorded_arrivals_are_compared_with_the_window(
    tmp_path: Path, kmh: float, is_inside: bool
) -> None:
    found = SCRIPT["compare"](SCRIPT["read"](a_ride(tmp_path, kmh)), Straight())
    assert [inside for _, inside in found] == [is_inside] * 4
    assert (found[-1][0] > timedelta(0)) == (kmh < 60)
