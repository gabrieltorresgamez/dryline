"""The rain forecast of MeteoSwiss for the map, one picture for each hour (FR54, QR9, QR12, QR18).

The model ICON-CH1 knows the next 33 hours in steps of about 1 km, and ICON-CH2 five days in steps
of about 2 km. Each file holds all rain since the start of the run, in GRIB2.
"""

import json
import logging
import math
import struct
import threading
import time
import urllib.error
import urllib.parse
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from dryline.adapters.answers import InvalidResponseError, error_kind, parse_retry_after
from dryline.adapters.radar import (
    DEFAULT_HTTP_TIMEOUT_S,
    EAST,
    FAILURE_PAUSE_S,
    IMAGE_HEIGHT,
    IMAGE_WIDTH,
    MAX_DOWNLOAD_S,
    MAX_PAUSE_S,
    NORTH,
    WEST,
    check_url,
    draw,
    http_fetch,
)

logger = logging.getLogger(__name__)

STAC = "https://data.geo.admin.ch/api/stac/v1"
COLLECTION = "ch.meteoschweiz.ogd-forecasting-icon-"
REFRESH_INTERVAL_S = 600.0
MAX_LIST_BYTES = 2 * 1024 * 1024
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_GRID_BYTES = 64 * 1024 * 1024
MAX_GRID_S = 300.0
MAX_CELLS = 4_000_000
HOUR = timedelta(hours=1)
OLD_AFTER = timedelta(hours=3)  # Since it was last known to be the newest (QR18)
OLD_RUN = timedelta(hours=12)  # Normally, the next one is there after at most 9 hours.
GONE_AFTER = timedelta(hours=24)
REACH = 2  # Pixels, about 1 km each. The cells are at most 2 km apart.

_LATITUDE, _LONGITUDE = (0, 191, 1), (0, 191, 2)
_PRECIPITATION = (0, 1, 52)


@dataclass(frozen=True, slots=True)
class RainHour:
    png: bytes
    is_old: bool
    run: datetime  # When its forecast began
    checked: datetime  # When that was last known to be the newest


NO_FORECAST = draw(np.full((IMAGE_HEIGHT, IMAGE_WIDTH), np.nan))  # Hatched, for an hour without one


class RainSource(Protocol):
    def hours(self, now: datetime) -> Mapping[datetime, RainHour]:
        """By the start of the hour. Never blocks. An hour that is missing is unknown."""
        ...


@dataclass(frozen=True, slots=True)
class _Message:
    kind: tuple[int, int, int]
    grid: bytes  # Which cells the values belong to
    product: bytes
    reference: datetime
    values: NDArray[np.float64]


def _messages(raw: bytes) -> Iterator[_Message]:
    """The parts of a GRIB2 file, as far as MeteoSwiss uses the format."""
    at = 0
    while at < len(raw):
        if raw[at : at + 4] != b"GRIB" or raw[at + 7] != 2:
            raise InvalidResponseError
        end = at + int.from_bytes(raw[at + 8 : at + 16], "big")
        sections: dict[int, bytes] = {}
        inner = at + 16
        while raw[inner : inner + 4] != b"7777":
            length = int.from_bytes(raw[inner : inner + 4], "big")
            if length < 5 or inner + length > min(end, len(raw)):
                raise InvalidResponseError
            sections[raw[inner + 4]] = raw[inner : inner + length]
            inner += length
        if inner + 4 != end:
            raise InvalidResponseError
        yield _message(raw[at + 6], sections)
        at = end


def _message(discipline: int, sections: dict[int, bytes]) -> _Message:
    when, grid, product, packing, bitmap, data = (sections[i] for i in (1, 3, 4, 5, 6, 7))
    count = int.from_bytes(grid[6:10], "big")
    template, bits = int.from_bytes(packing[9:11], "big"), packing[19]
    # A bitmap would mark missing values, which must not look like dry ones.
    if template != 0 or bits not in (0, 16) or bitmap[5] != 255 or not 0 < count <= MAX_CELLS:
        raise InvalidResponseError
    (base,) = struct.unpack(">f", packing[11:15])
    binary, decimal = (_signed(packing[i : i + 2]) for i in (15, 17))
    if len(data) - 5 != count * bits // 8:
        raise InvalidResponseError
    packed = np.frombuffer(data, ">u2", offset=5) if bits else np.zeros(count)
    return _Message(
        (discipline, product[9], product[10]),
        grid[14:],
        product,
        _time(when[12:19]),
        (base + packed * 2.0**binary) / 10.0**decimal,
    )


def _signed(raw: bytes) -> int:
    value = int.from_bytes(raw, "big")
    return 0x8000 - value if value & 0x8000 else value


def _time(raw: bytes) -> datetime:
    year, month, day, hour, minute, second = struct.unpack(">H5B", raw)
    return datetime(year, month, day, hour, minute, second, tzinfo=UTC)


def _rain_since_start(raw: bytes, start: datetime, hours: int) -> _Message:
    """All rain from the start of the run until so many hours later."""
    (one,) = _messages(raw)
    product = one.product
    is_right = (
        one.kind == _PRECIPITATION
        and one.reference == start
        and int.from_bytes(product[7:9], "big") == 11  # One run, over a time
        and _time(product[37:44]) == start + hours * HOUR
        and product[49] == 1  # A sum
        and product[51] == 0  # In minutes:
        and int.from_bytes(product[52:56], "big") == hours * 60
    )
    if not is_right:
        raise InvalidResponseError
    return one


def _mercator(lat: NDArray[np.float64] | float) -> NDArray[np.float64]:
    return np.degrees(np.log(np.tan(np.pi / 4 + np.radians(lat) / 2)))


def _cells(raw: bytes) -> tuple[bytes, NDArray[np.int32]]:
    """The closest cell for each pixel of the picture, or -1, and the grid that this is for."""
    found = {one.kind: one for one in _messages(raw) if one.kind in (_LATITUDE, _LONGITUDE)}
    if len(found) != 2 or found[_LATITUDE].grid != found[_LONGITUDE].grid:
        raise InvalidResponseError
    lat, lon = found[_LATITUDE].values, found[_LONGITUDE].values
    size = IMAGE_WIDTH / (EAST - WEST)
    x, y = (lon - WEST) * size, (_mercator(NORTH) - _mercator(lat)) * size
    is_near = (x > -REACH) & (x < IMAGE_WIDTH + REACH) & (y > -REACH) & (y < IMAGE_HEIGHT + REACH)
    cells = np.flatnonzero(is_near).astype(np.int32)
    x, y = x[cells], y[cells]
    least = np.full(IMAGE_HEIGHT * IMAGE_WIDTH, np.inf)
    closest = np.full(IMAGE_HEIGHT * IMAGE_WIDTH, -1, dtype=np.int32)
    around = range(-REACH, REACH + 1)
    for down, right in ((down, right) for down in around for right in around):
        row, column = np.floor(y).astype(int) + down, np.floor(x).astype(int) + right
        away = np.hypot(row + 0.5 - y, column + 0.5 - x)
        inside = (row >= 0) & (row < IMAGE_HEIGHT) & (column >= 0) & (column < IMAGE_WIDTH)
        # The closest cell comes last, and stays where several have the same pixel.
        order = np.flatnonzero(inside)[np.argsort(-away[inside])]
        pixel = row[order] * IMAGE_WIDTH + column[order]
        here = np.full_like(least, np.inf)
        cell = np.full_like(closest, -1)
        here[pixel], cell[pixel] = away[order], cells[order]
        is_closer = here < least
        least[is_closer], closest[is_closer] = here[is_closer], cell[is_closer]
    return found[_LATITUDE].grid, closest


@dataclass(slots=True)
class _Run:
    start: datetime
    pictures: dict[datetime, bytes] = field(default_factory=dict)  # By the start of the hour
    rain: NDArray[np.float64] | None = None  # Until the last picture


@dataclass(slots=True)
class _Model:
    name: str
    every: int  # Hours
    hours: int
    grid: bytes = b""
    cells: NDArray[np.int32] | None = None
    run: _Run | None = None
    checked: datetime | None = None  # When the run was last known to be the newest
    next: _Run | None = None  # Is still loading, and goes on where it stopped.

    def is_old(self, now: datetime) -> bool:
        return (
            self.run is None
            or self.checked is None
            or now - self.checked > OLD_AFTER
            or now - self.run.start > OLD_RUN
        )


class RainForecast:
    """Keeps the pictures of the newest complete run of each model in memory."""

    def __init__(
        self,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        monotonic: Callable[[], float] = time.monotonic,
        fetch: Callable[[str, float, int, bytes | None, float], bytes] = http_fetch,
    ) -> None:
        self._now = now
        self._monotonic = monotonic
        self._fetch = fetch
        self._models = (_Model("ch1", 3, 33), _Model("ch2", 6, 120))  # The finer one first
        self._failures = 0
        self._paused_until = -math.inf

    def hours(self, now: datetime) -> Mapping[datetime, RainHour]:
        found: dict[datetime, RainHour] = {}
        # The first one with an hour gives it, and one that is up to date comes before an old one.
        for is_old, model in sorted(
            ((model.is_old(now), model) for model in self._models), key=lambda one: one[0]
        ):
            run, checked = model.run, model.checked
            if run and checked and now - run.start <= GONE_AFTER:
                for hour, png in run.pictures.items():
                    found.setdefault(hour, RainHour(png, is_old, run.start, checked))
        return found

    def run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            self.refresh()
            pause = self._paused_until - self._monotonic()
            stop.wait(pause if pause > 0 else REFRESH_INTERVAL_S)

    def refresh(self) -> None:
        """Keeps the last pictures on any error, and goes on with the other model."""
        if self._monotonic() < self._paused_until:
            return
        problems = []
        retry_after = 0.0
        for model in self._models:
            try:
                self._update(model)
            except urllib.error.HTTPError as error:
                problems.append(f"HTTP {error.code}")
                if error.code == 429:
                    retry_after = parse_retry_after(error, self._now) or 0.0
                    break  # Both models are on the same server.
            except Exception as error:
                problems.append(error_kind(error))
        if not problems:
            self._failures = 0
            return
        if not self._failures:
            logger.warning("Rain forecast failed: %s", ", ".join(problems))  # Never URLs (QR11)
        delay = max(FAILURE_PAUSE_S * 2 ** min(self._failures, 10), retry_after)
        self._failures += 1
        self._paused_until = self._monotonic() + min(MAX_PAUSE_S, delay)

    def _update(self, model: _Model) -> None:
        now = self._now()
        start = now.replace(minute=0, second=0, microsecond=0)
        start -= timedelta(hours=start.hour % model.every)
        oldest = model.run.start if model.run else now - GONE_AFTER
        while start > oldest:
            files = self._files(model, start)
            if all(hours in files for hours in range(1, model.hours + 1)):
                self._load(model, start, files)
                break
            start -= timedelta(hours=model.every)
        if model.run is None:
            raise InvalidResponseError
        model.checked = now

    def _files(self, model: _Model, start: datetime) -> dict[int, str]:
        """The files of a run by their hour. More arrive while MeteoSwiss calculates it."""
        question = {
            "collections": [COLLECTION + model.name],
            "forecast:variable": "TOT_PREC",
            "forecast:perturbed": False,
            "forecast:reference_datetime": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "limit": 100,
        }
        found: dict[int, str] = {}
        for _ in range(5):
            asked = json.dumps(question).encode()
            answer = json.loads(self._get(f"{STAC}/search", MAX_LIST_BYTES, asked))
            for item in answer["features"]:
                properties = item["properties"]
                end = datetime.fromisoformat(properties["datetime"])
                if (
                    properties["forecast:variable"] != "TOT_PREC"
                    or properties["forecast:reference_datetime"]
                    != question["forecast:reference_datetime"]
                ):
                    raise InvalidResponseError
                (file,) = item["assets"].values()
                found[(end - start) // HOUR] = file["href"]
            following = [link for link in answer["links"] if link["rel"] == "next"]
            if not following:
                return found
            question["cursor"] = following[0]["body"]["cursor"]
        raise InvalidResponseError

    def _load(self, model: _Model, start: datetime, files: Mapping[int, str]) -> None:
        if model.next is None or model.next.start != start:
            model.next = _Run(start)
        run = model.next
        for hours in range(len(run.pictures) + 1, model.hours + 1):
            raw = self._get(files[hours], MAX_FILE_BYTES)
            message = _rain_since_start(raw, start, hours)
            if message.grid != model.grid or model.cells is None:
                model.grid, model.cells = self._grid(model)
                if message.grid != model.grid:
                    raise InvalidResponseError
            rain = np.where(model.cells < 0, np.nan, message.values[model.cells])
            before = 0.0 if run.rain is None else run.rain
            if np.nanmin(rain - before) < -0.05:  # Rounding is far less. Rain can't be taken back.
                raise InvalidResponseError
            run.pictures[start + (hours - 1) * HOUR] = draw(
                (rain - before).reshape(IMAGE_HEIGHT, IMAGE_WIDTH)
            )
            run.rain = rain
        run.rain = None
        model.checked = self._now()  # Before the run, so that both are there at once.
        model.run, model.next = run, None

    def _grid(self, model: _Model) -> tuple[bytes, NDArray[np.int32]]:
        listed = f"{STAC}/collections/{COLLECTION}{model.name}/assets"
        assets = json.loads(self._get(listed, MAX_LIST_BYTES))["assets"]
        (url,) = (one["href"] for one in assets if one["id"].startswith("horizontal_constants"))
        return _cells(self._get(url, MAX_GRID_BYTES, max_seconds=MAX_GRID_S))

    def _get(
        self,
        url: str,
        max_bytes: int,
        question: bytes | None = None,
        max_seconds: float = MAX_DOWNLOAD_S,
    ) -> bytes:
        check_url(url)
        return self._fetch(url, DEFAULT_HTTP_TIMEOUT_S, max_bytes, question, max_seconds)
