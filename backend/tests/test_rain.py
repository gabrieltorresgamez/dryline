"""The rain forecast for the map, with made-up files in the format of MeteoSwiss (FR54)."""

import json
import logging
import struct
import urllib.error
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.message import Message

import numpy as np
import pytest
from test_radar import _decode_png, _lonlat_to_pixel

from dryline.adapters.answers import InvalidResponseError
from dryline.adapters.radar import FAILURE_PAUSE_S
from dryline.adapters.rain import (
    HOUR,
    MAX_GRID_S,
    NO_FORECAST,
    RainForecast,
    _cells,
    _messages,
    _rain_since_start,
)

RUN = datetime(2027, 7, 3, 6, tzinfo=UTC)
# A small net of cells around Zürich, about 1 km apart. It ends well inside the picture.
LON, LAT = (
    one.ravel() for one in np.meshgrid(np.arange(8.3, 8.8, 0.012), np.arange(47.2, 47.6, 0.008))
)
ZURICH, BERN = (8.54, 47.38), (7.44, 46.95)
GRID = b"\x06\x00\x00\x01\x01" + b"u" * 16


def section(number: int, body: bytes) -> bytes:
    return (len(body) + 5).to_bytes(4, "big") + bytes([number]) + body


def grib(
    kind: tuple[int, int, int],
    values: np.ndarray,
    *,
    start: datetime = RUN,
    hours: int = 1,
    since: int = 0,
    grid: bytes = GRID,
    bitmap: int = 255,
    halves: int = 7,
) -> bytes:
    """One message, packed with 16 bits as whole steps of 1/2**halves above the least value."""
    base, count = float(values.min()), len(values)
    packed = np.round((values - base) * 2**halves).astype(">u2").tobytes()

    def when(at: datetime) -> bytes:
        return struct.pack(">H5B", at.year, at.month, at.day, at.hour, at.minute, at.second)

    product = bytearray(53)
    product[2:4] = (11).to_bytes(2, "big")
    product[4], product[5] = kind[1], kind[2]
    product[32:39] = when(start + hours * HOUR)
    product[44], product[46] = 1, 0
    product[47:51] = ((hours - since) * 60).to_bytes(4, "big")
    body = (
        section(1, bytes(7) + when(start) + bytes(2))
        + section(
            3, bytes(1) + count.to_bytes(4, "big") + bytes(2) + (101).to_bytes(2, "big") + grid
        )
        + section(4, bytes(product))
        + section(
            5,
            count.to_bytes(4, "big")
            + bytes(2)
            + struct.pack(">f", base)
            + (0x8000 | halves).to_bytes(2, "big")
            + bytes(2)
            + bytes([16, 0]),
        )
        + section(6, bytes([bitmap]))
        + section(7, packed)
        + b"7777"
    )
    return b"GRIB" + bytes(2) + bytes([kind[0], 2]) + (len(body) + 16).to_bytes(8, "big") + body


def rain_file(hours: int, start: datetime, each: float = 1.5, **options: object) -> bytes:
    """So much rain in every hour, all of it since the start, but none in the west."""
    values = np.where(LON > 8.45, each * hours, 0.0)
    return grib((0, 1, 52), values, start=start, hours=hours, **options)  # type: ignore[arg-type]


POSITIONS = grib((0, 191, 1), LAT) + grib((0, 191, 2), LON)


class MeteoSwiss:
    """Answers like the real one. A file is asked for as model/run/hours."""

    def __init__(self) -> None:
        self.runs = {"ch1": {RUN: 33}, "ch2": {RUN: 120}}
        self.make: Callable[[int, datetime], bytes] = rain_file
        self.positions = POSITIONS
        self.asked: list[str] = []
        self.is_down = False

    def __call__(
        self, url: str, timeout: float, most: int, question: bytes | None, seconds: float
    ) -> bytes:
        if self.is_down:
            raise urllib.error.HTTPError(url, 503, "secret", Message(), None)
        name = url.split("/")[-1]
        self.asked.append(name)
        if question is not None:
            return self.search(json.loads(question))
        if name == "assets":
            file = {"id": "horizontal_constants.grib2", "href": "https://rgw.cscs.ch/grid"}
            return json.dumps({"assets": [file]}).encode()
        if name == "grid":
            assert seconds == MAX_GRID_S
            return self.positions
        start, hours = name.split("+")
        return self.make(int(hours), datetime.fromisoformat(start + "+00:00"))

    def search(self, question: dict[str, str]) -> bytes:
        start = datetime.fromisoformat(question["forecast:reference_datetime"])
        hours = self.runs[question["collections"][0][-3:]].get(start, -1)
        first = int(question.get("cursor", 0))
        items = [
            {
                "properties": {
                    "datetime": (start + i * HOUR).isoformat(),
                    "forecast:variable": "TOT_PREC",
                    "forecast:reference_datetime": question["forecast:reference_datetime"],
                },
                "assets": {"a": {"href": f"https://rgw.cscs.ch/{start:%Y-%m-%dT%H:%M}+{i}"}},
            }
            for i in range(first, min(first + 100, hours + 1))
        ]
        more = [{"rel": "next", "body": {"cursor": str(first + 100)}}] if len(items) == 100 else []
        return json.dumps({"features": items, "links": [{"rel": "self"}, *more]}).encode()


class Clock:
    def __init__(self) -> None:
        self.now = RUN + 3 * HOUR

    def __call__(self) -> datetime:
        return self.now

    def seconds(self) -> float:
        return self.now.timestamp()


def a_forecast(source: MeteoSwiss, clock: Clock) -> RainForecast:
    return RainForecast(now=clock, monotonic=clock.seconds, fetch=source)


def colour_at(png: bytes, place: tuple[float, float]) -> int:
    return int(_decode_png(png)[3][_lonlat_to_pixel(*place)])


def test_fr54_each_hour_shows_only_its_own_rain_at_the_right_place() -> None:
    clock = Clock()
    forecast = a_forecast(MeteoSwiss(), clock)
    forecast.refresh()
    hours = forecast.hours(clock.now)
    assert sorted(hours) == [RUN + i * HOUR for i in range(120)]
    for start in (RUN, RUN + 20 * HOUR, RUN + 119 * HOUR):  # Not all rain since the start
        assert colour_at(hours[start].png, ZURICH) == 3  # From 1 mm
        assert colour_at(hours[start].png, (8.35, 47.38)) == 0  # No rain there
        assert colour_at(hours[start].png, BERN) in (7, 8)  # Hatched, because no cell is near
        assert not hours[start].is_old
        assert (hours[start].run, hours[start].checked) == (RUN, clock.now)


def test_fr54_the_closest_cell_gives_the_rain() -> None:
    # Closer together than the pixels, so that several cells share one
    chance = np.random.default_rng(1)
    lon, lat = chance.uniform(8.3, 8.8, 9000), chance.uniform(47.2, 47.6, 9000)
    _, cells = _cells(grib((0, 191, 1), lat, halves=16) + grib((0, 191, 2), lon, halves=16))
    mercator = np.degrees(np.arctanh(np.sin(np.radians(lat))))
    top = np.degrees(np.arctanh(np.sin(np.radians(47.9))))
    for row, column in zip(
        chance.integers(45, 65, 200), chance.integers(195, 225, 200), strict=True
    ):
        x, y = 5.8 + (column + 0.5) * 4.8 / 366, top - (row + 0.5) * 4.8 / 366
        away = np.hypot(lon - x, mercator - y)
        assert cells.reshape(245, 366)[row, column] == away.argmin()


def test_fr54_the_finer_model_comes_first_until_it_is_old() -> None:
    clock, source = Clock(), MeteoSwiss()
    source.make = lambda hours, start: rain_file(hours, start, 6 if len(source.asked) < 45 else 1.5)
    forecast = a_forecast(source, clock)
    forecast.refresh()
    hour = RUN + 20 * HOUR
    assert colour_at(forecast.hours(clock.now)[hour].png, ZURICH) == 5  # ICON-CH1
    clock.now = RUN + 14 * HOUR
    source.runs["ch2"][RUN + 6 * HOUR] = 120  # ICON-CH1 has nothing new.
    forecast.refresh()
    assert colour_at(forecast.hours(clock.now)[hour].png, ZURICH) == 3
    assert not forecast.hours(clock.now)[hour].is_old


def test_qr12_only_a_new_and_complete_run_is_loaded() -> None:
    clock, source = Clock(), MeteoSwiss()
    forecast = a_forecast(source, clock)
    forecast.refresh()
    source.asked.clear()
    source.runs["ch1"][RUN + 3 * HOUR] = 20  # MeteoSwiss is still calculating the rest.
    forecast.refresh()
    assert set(source.asked) == {"search"}
    source.runs["ch1"][RUN + 3 * HOUR] = 33
    forecast.refresh()
    assert RUN not in forecast._models[0].run.pictures  # type: ignore[union-attr]
    assert "grid" not in source.asked  # The same one as before


def test_qr9_after_an_error_it_goes_on_where_it_stopped(caplog: pytest.LogCaptureFixture) -> None:
    clock, source = Clock(), MeteoSwiss()

    def broken(hours: int, start: datetime) -> bytes:
        return b"GRIB" if hours == 30 else rain_file(hours, start)

    source.make = broken
    forecast = a_forecast(source, clock)
    with caplog.at_level(logging.WARNING):
        forecast.refresh()
        assert not forecast.hours(clock.now)  # Nothing of an incomplete run
        source.asked.clear()
        forecast.refresh()
        assert not source.asked  # Not right away
        source.make = rain_file
        clock.now += timedelta(seconds=FAILURE_PAUSE_S)
        forecast.refresh()
    assert len(forecast.hours(clock.now)) == 120
    assert len([one for one in source.asked if "+" in one]) == 4 + 91
    assert "https" not in caplog.text and len(caplog.records) == 1


def test_qr9_after_too_many_requests_it_asks_nothing_more_until_it_may() -> None:
    clock = Clock()
    asked = 0

    def fetch(url: str, *_: object) -> bytes:
        nonlocal asked
        asked += 1
        wait = Message()
        wait["Retry-After"] = "900"
        raise urllib.error.HTTPError(url, 429, "", wait, None)

    forecast = RainForecast(now=clock, monotonic=clock.seconds, fetch=fetch)
    forecast.refresh()
    clock.now += timedelta(seconds=899)
    forecast.refresh()
    assert asked == 1
    clock.now += timedelta(seconds=1)
    forecast.refresh()
    assert asked == 2


def test_qr9_qr18_without_meteoswiss_the_last_forecast_stays_and_gets_old() -> None:
    clock, source = Clock(), MeteoSwiss()
    forecast = a_forecast(source, clock)
    forecast.refresh()
    source.is_down = True
    hour = RUN + 40 * HOUR
    for hours, is_old in ((2, False), (6, True), (20, True)):
        clock.now = RUN + (3 + hours) * HOUR
        forecast.refresh()
        assert forecast.hours(clock.now)[hour].is_old is is_old
    assert not forecast.hours(RUN + 25 * HOUR)


def test_qr18_a_run_that_gets_no_successor_is_old_although_the_list_answers() -> None:
    clock, source = Clock(), MeteoSwiss()
    forecast = a_forecast(source, clock)
    forecast.refresh()
    clock.now = RUN + 13 * HOUR
    forecast.refresh()
    assert forecast.hours(clock.now)[RUN + 20 * HOUR].is_old


def test_qr18_rain_for_other_cells_than_before_is_never_shown() -> None:
    clock, source = Clock(), MeteoSwiss()
    forecast = a_forecast(source, clock)
    forecast.refresh()
    clock.now += 3 * HOUR
    source.runs["ch1"][RUN + 3 * HOUR] = 33
    source.make = lambda hours, start: rain_file(hours, start, grid=GRID[:5] + b"v" * 16)
    forecast.refresh()  # The positions are still those of the cells before.
    assert forecast._models[0].run.start == RUN  # type: ignore[union-attr]


def changed(at: int, value: int) -> bytes:
    raw = bytearray(rain_file(2, RUN))
    assert raw[at] != value
    raw[at] = value
    return bytes(raw)


SECTION_3 = 16 + 21
SECTION_4 = SECTION_3 + 14 + len(GRID)


@pytest.mark.parametrize(
    "raw",
    [
        rain_file(2, RUN + 6 * HOUR),  # Another run
        rain_file(3, RUN),  # Another hour
        rain_file(2, RUN, since=1),  # Only the last hour, not since the start
        rain_file(2, RUN, bitmap=0),  # Some values are missing.
        grib((0, 1, 53), LON, hours=2),  # Something else than rain
        rain_file(2, RUN)[:-9],
        rain_file(2, RUN) + rain_file(2, RUN),
        changed(16 + 16, RUN.hour - 1),  # Only its start is another one.
        changed(SECTION_4 + 49, 0),  # The mean, not the sum
        changed(SECTION_3 + 9, 1),  # Another number of cells than values
        b"",
    ],
)
def test_qr18_a_file_that_says_something_else_is_refused(raw: bytes) -> None:
    assert _rain_since_start(rain_file(2, RUN), RUN, 2).values.max() == 3.0
    with pytest.raises((InvalidResponseError, ValueError)):
        _rain_since_start(raw, RUN, 2)


@pytest.mark.parametrize("problem", ["less rain", "other cells", "too few cells"])
def test_qr18_values_that_do_not_fit_are_never_shown(problem: str) -> None:
    clock, source = Clock(), MeteoSwiss()

    def make(hours: int, start: datetime) -> bytes:
        if problem == "less rain":
            return rain_file(hours, start, 3 / hours**2)
        if problem == "too few cells":
            return grib((0, 1, 52), np.arange(9.0), start=start, hours=hours)
        return rain_file(hours, start, grid=b"\x06\x00\x00\x01\x01" + b"v" * 16)

    source.make = make
    forecast = a_forecast(source, clock)
    forecast.refresh()
    assert not forecast.hours(clock.now)


def test_fr54_values_below_zero_and_unknown_pictures() -> None:
    (one,) = _messages(grib((0, 191, 1), np.array([-1.5, 2.0])))
    assert one.values.tolist() == [-1.5, 2.0]
    assert set(np.unique(_decode_png(NO_FORECAST)[3])) == {7, 8}
