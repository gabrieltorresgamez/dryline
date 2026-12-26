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
        a, b = stops[0], stops[-1]
        metres = distance_metres(a, b)
        line = tuple(Point(a.lon + (b.lon - a.lon) * i / 200, a.lat) for i in range(201))
        return (Leg(metres, metres / 60_000 * 3600, line),)


def a_ride(folder: Path, kmh: float) -> Path:
    """About 76 km to the east. The recording starts an hour before the ride."""
    points = [Point(8.0 + i / 500, 47.0) for i in range(501)]
    # Meanwhile, the position of the parked motorcycle jumps by about 80 m.
    parked = [points[0], Point(8.001, 47.0), points[0]]
    lines = [(point, NINE - timedelta(minutes=60 - i)) for i, point in enumerate(parked)]
    for i, point in enumerate(points[1:]):
        hours = distance_metres(points[0], points[1]) * i / 1000 / kmh
        lines.append((point, NINE + timedelta(hours=hours)))
    # The recording also goes on for an hour after the ride.
    arrived = lines[-1][1]
    lines += [(Point(9.0 - i / 1000, 47.0), arrived + timedelta(hours=1)) for i in (1, 0)]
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


@pytest.mark.parametrize("clock", ["", "<time>2020-01-01T00:00:00Z</time>"])
def test_qr1_a_ride_with_missing_or_wrong_times_is_left_out(tmp_path: Path, clock: str) -> None:
    path = a_ride(tmp_path, 60)
    head, last = path.read_text().rsplit("<time>", 1)
    path.write_text(head + clock + last.split("</time>")[1])
    assert SCRIPT["read"](path) == []


def test_qr1_a_road_ridden_several_times_is_left_out(tmp_path: Path) -> None:
    there = SCRIPT["read"](a_ride(tmp_path, 60))
    points = [point for point, _ in there]
    track = [(p, NINE + timedelta(minutes=i)) for i, p in enumerate(points + points[::-1] + points)]
    assert SCRIPT["compare"](track, Straight()) is None
