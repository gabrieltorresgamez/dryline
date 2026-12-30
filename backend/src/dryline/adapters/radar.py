"""MeteoSwiss rain radar adapter (FR19, QR9, QR11, QR12, QR18, C7).

Fetches the latest 5-minute RZC composite from MeteoSwiss open data (STAC + ODIM HDF5),
reprojects it to Web Mercator, and encodes a small indexed PNG in memory.
"""

from __future__ import annotations

import io
import json
import logging
import math
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import h5py
import numpy as np
from numpy.typing import NDArray

from dryline.adapters.answers import (
    InvalidResponseError,
    ResponseTooLargeError,
    error_kind,
    parse_retry_after,
    read_limited,
)
from dryline.adapters.heights import wgs84_to_lv03

logger = logging.getLogger(__name__)

STAC_ITEM_URL = (
    "https://data.geo.admin.ch/api/stac/v1/collections/"
    "ch.meteoschweiz.ogd-radar-precip/items/{day}-ch"
)
# The forecast files are at the Swiss supercomputing centre, where the list of MeteoSwiss points.
ALLOWED_HOSTS = ("data.geo.admin.ch", "rgw.cscs.ch")
USER_AGENT = "Dryline"

REFRESH_INTERVAL_S = 300.0
FAILURE_PAUSE_S = 60.0
MAX_PAUSE_S = 3600.0
DEFAULT_HTTP_TIMEOUT_S = 15.0
MAX_DOWNLOAD_S = 30.0
MAX_ITEM_BYTES = 2 * 1024 * 1024
MAX_H5_BYTES = 2 * 1024 * 1024

OLD_AFTER = timedelta(minutes=20)
MAX_AGE = timedelta(minutes=60)
MAX_FUTURE = timedelta(minutes=5)

# MeteoSwiss RZC composite grid in LV95 (EPSG:2056), 1000 m cells, first row at north.
GRID_ROWS = 640
GRID_COLS = 710
GRID_WEST = 2_255_000.0
GRID_NORTH = 1_480_000.0
GRID_STEP_M = 1_000.0

# Output PNG extent in WGS84 / Web Mercator (~1 km per pixel at 46.8°N).
WEST = 5.8
EAST = 10.6
SOUTH = 45.7
NORTH = 47.9
CORNERS: tuple[tuple[float, float], ...] = (
    (WEST, NORTH),
    (EAST, NORTH),
    (EAST, SOUTH),
    (WEST, SOUTH),
)
IMAGE_WIDTH = 366
IMAGE_HEIGHT = 245
_EARTH_RADIUS_M = 6_378_137.0


@dataclass(frozen=True, slots=True)
class RadarStep:
    from_mm_h: float
    colour: str


RADAR_STEPS: tuple[RadarStep, ...] = (
    RadarStep(0.1, "#a9c4e8"),
    RadarStep(0.5, "#82a5d9"),
    RadarStep(1.0, "#5d86c6"),
    RadarStep(2.0, "#3e67ac"),
    RadarStep(5.0, "#294887"),
    RadarStep(10.0, "#1b2a5c"),
)
_RAIN_THRESHOLDS = np.array([step.from_mm_h for step in RADAR_STEPS], dtype=np.float64)
_RAIN_ALPHA = 191  # ~0.75 opacity

# Indexed PNG palette: 0=no rain, 1..6=rain steps, 7=NaN hatch stripe, 8=NaN hatch fill.
_PALETTE_RGBA: tuple[tuple[int, int, int, int], ...] = (
    (0, 0, 0, 0),
    *(
        (int(s.colour[1:3], 16), int(s.colour[3:5], 16), int(s.colour[5:7], 16), _RAIN_ALPHA)
        for s in RADAR_STEPS
    ),
    (120, 120, 120, 115),
    (150, 150, 150, 45),
)
_PLTE_DATA = b"".join(bytes((r, g, b)) for r, g, b, _ in _PALETTE_RGBA)
_TRNS_DATA = bytes(a for _, _, _, a in _PALETTE_RGBA)

type FetchFn = Callable[[str, float, int], bytes]


@dataclass(frozen=True, slots=True)
class RadarImage:
    measured: datetime
    png: bytes


class RadarSource(Protocol):
    @property
    def current(self) -> RadarImage | None: ...


def is_radar_old(measured: datetime, now: datetime) -> bool:
    return now - measured > OLD_AFTER


def is_radar_expired(measured: datetime, now: datetime) -> bool:
    return now - measured > MAX_AGE


def wgs84_to_lv95[T: (float, NDArray[np.float64])](lon: T, lat: T) -> tuple[T, T]:
    """The new national coordinates are the old ones with a digit in front."""
    easting, northing = wgs84_to_lv03(lon, lat)
    return easting + 2_000_000, northing + 1_000_000


def _build_lookup() -> tuple[NDArray[np.intp], NDArray[np.intp], NDArray[np.bool_]]:
    """Precompute the LV95 radar cell (row, col) for every pixel of the Web Mercator PNG."""
    x_min = _EARTH_RADIUS_M * math.radians(WEST)
    x_max = _EARTH_RADIUS_M * math.radians(EAST)
    y_min = _EARTH_RADIUS_M * math.log(math.tan(math.pi / 4.0 + math.radians(SOUTH) / 2.0))
    y_max = _EARTH_RADIUS_M * math.log(math.tan(math.pi / 4.0 + math.radians(NORTH) / 2.0))

    xs = x_min + (np.arange(IMAGE_WIDTH, dtype=np.float64) + 0.5) / IMAGE_WIDTH * (x_max - x_min)
    ys = y_max - (np.arange(IMAGE_HEIGHT, dtype=np.float64) + 0.5) / IMAGE_HEIGHT * (y_max - y_min)

    lons = np.degrees(xs / _EARTH_RADIUS_M)[None, :]
    lats = np.degrees(2.0 * np.arctan(np.exp(ys / _EARTH_RADIUS_M)) - math.pi / 2.0)[:, None]

    easting, northing = wgs84_to_lv95(lons, lats)
    cols = np.floor((easting - GRID_WEST) / GRID_STEP_M).astype(np.intp)
    rows = np.floor((GRID_NORTH - northing) / GRID_STEP_M).astype(np.intp)
    in_bounds = (rows >= 0) & (rows < GRID_ROWS) & (cols >= 0) & (cols < GRID_COLS)
    rows = np.clip(rows, 0, GRID_ROWS - 1)
    cols = np.clip(cols, 0, GRID_COLS - 1)
    return rows, cols, in_bounds


_LOOKUP_ROWS, _LOOKUP_COLS, _LOOKUP_IN_BOUNDS = _build_lookup()
_HATCH_STRIPE: NDArray[np.bool_] = (
    (np.arange(IMAGE_HEIGHT)[:, None] + np.arange(IMAGE_WIDTH)[None, :]) % 6
) < 2


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(data, zlib.crc32(tag)) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def _encode_indexed_png(indices: NDArray[np.uint8]) -> bytes:
    height, width = indices.shape
    scanlines = np.empty((height, width + 1), dtype=np.uint8)
    scanlines[:, 0] = 0  # Filter type 0 (None)
    scanlines[:, 1:] = indices
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0)
    idat = zlib.compress(scanlines.tobytes(), level=6)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"PLTE", _PLTE_DATA)
        + _png_chunk(b"tRNS", _TRNS_DATA)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )


def render_png(grid: NDArray[np.float64]) -> bytes:
    """Reproject a (640, 710) LV95 rain-rate grid to a Web Mercator indexed PNG."""
    return draw(np.where(_LOOKUP_IN_BOUNDS, grid[_LOOKUP_ROWS, _LOOKUP_COLS], np.nan))


def draw(sampled: NDArray[np.float64]) -> bytes:
    """The rain in mm/h for each pixel. NaN is hatched as unknown."""
    is_missing = ~np.isfinite(sampled)
    # Round to 0.1 mm/h like the forecast; anything below 0.1 counts as no rain.
    rounded = np.round(np.where(is_missing, 0.0, sampled), 1)
    indices = np.searchsorted(_RAIN_THRESHOLDS, rounded, side="right").astype(np.uint8)
    indices[is_missing] = np.where(_HATCH_STRIPE[is_missing], 7, 8)
    return _encode_indexed_png(indices)


def check_url(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.netloc not in ALLOWED_HOSTS:
        raise InvalidResponseError


class _SameHostRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        parts = urllib.parse.urlsplit(newurl)
        if parts.scheme != "https" or parts.netloc not in ALLOWED_HOSTS:
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def http_fetch(
    url: str,
    timeout: float,
    max_bytes: int,
    question: bytes | None = None,
    max_seconds: float = MAX_DOWNLOAD_S,
) -> bytes:
    check_url(url)
    deadline = time.monotonic() + max_seconds
    headers = {"User-Agent": USER_AGENT}
    if question is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, question, headers)
    with urllib.request.build_opener(_SameHostRedirect).open(req, timeout=timeout) as resp:
        return read_limited(resp, max_bytes, deadline)


def _attr_text(value: Any) -> str:
    if isinstance(value, (bytes, np.bytes_)):
        return bytes(value).decode("ascii")
    if isinstance(value, str):
        return value
    raise InvalidResponseError


def _attr_float(attrs: Any, key: str, default: float) -> float:
    if key not in attrs:
        return default
    raw = attrs[key]
    if isinstance(raw, (bool, np.bool_)):
        raise InvalidResponseError
    try:
        return float(raw)
    except (TypeError, ValueError) as exc:
        raise InvalidResponseError from exc


def _parse_h5(raw: bytes, now: datetime) -> tuple[datetime, NDArray[np.float64]]:
    if len(raw) > MAX_H5_BYTES:
        raise ResponseTooLargeError
    try:
        with h5py.File(io.BytesIO(raw), "r") as f:
            what = f.get("what")
            if not isinstance(what, h5py.Group):
                raise InvalidResponseError
            date_s = _attr_text(what.attrs["date"]).strip()
            time_s = _attr_text(what.attrs["time"]).strip()
            if len(date_s) != 8 or len(time_s) != 6 or not (date_s + time_s).isascii():
                raise InvalidResponseError
            measured = datetime.strptime(date_s + time_s, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
            if measured > now + MAX_FUTURE:
                raise InvalidResponseError

            data1 = f.get("dataset1/data1")
            if not isinstance(data1, h5py.Group):
                raise InvalidResponseError
            d1_what = data1.get("what")
            if not isinstance(d1_what, h5py.Group):
                raise InvalidResponseError
            if _attr_text(d1_what.attrs["quantity"]).strip() != "RATE":
                raise InvalidResponseError

            gain = _attr_float(d1_what.attrs, "gain", 1.0)
            offset = _attr_float(d1_what.attrs, "offset", 0.0)
            nodata = _attr_float(d1_what.attrs, "nodata", math.nan)
            undetect = _attr_float(d1_what.attrs, "undetect", 0.0)
            if not (math.isfinite(gain) and math.isfinite(offset)):
                raise InvalidResponseError

            ds = data1.get("data")
            if not isinstance(ds, h5py.Dataset):
                raise InvalidResponseError
            # Validate shape and numeric dtype before reading untrusted data into memory.
            if ds.shape != (GRID_ROWS, GRID_COLS):
                raise InvalidResponseError
            if ds.dtype.kind not in ("f", "i", "u") or ds.dtype.itemsize > 8:
                raise InvalidResponseError
            arr = np.asarray(ds[()], dtype=np.float64)
    except (InvalidResponseError, ResponseTooLargeError):
        raise
    except (OSError, ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise InvalidResponseError from exc

    rain = arr * gain + offset
    rain[arr == undetect] = 0.0
    rain[arr == nodata] = np.nan
    return measured, rain


def _latest_rzc_asset(raw: bytes) -> tuple[str, str] | None:
    if len(raw) > MAX_ITEM_BYTES:
        raise ResponseTooLargeError
    try:
        item = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise InvalidResponseError from exc
    if not isinstance(item, dict):
        raise InvalidResponseError
    assets = item.get("assets")
    if not isinstance(assets, dict):
        raise InvalidResponseError

    candidates: list[tuple[str, str]] = []
    for name, meta in assets.items():
        if (
            isinstance(name, str)
            and name.startswith("rzc")
            and name.endswith(".h5")
            and isinstance(meta, dict)
            and isinstance(meta.get("href"), str)
        ):
            candidates.append((name, meta["href"]))
    if not candidates:
        return None
    return max(candidates, key=lambda pair: pair[0])


class RainRadar:
    """Background-refreshed MeteoSwiss rain radar image cache."""

    def __init__(
        self,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        monotonic: Callable[[], float] = time.monotonic,
        fetch: FetchFn | None = None,
        http_timeout: float = DEFAULT_HTTP_TIMEOUT_S,
    ) -> None:
        self._now = now
        self._monotonic = monotonic
        self._fetch: FetchFn = http_fetch if fetch is None else fetch
        self._http_timeout = http_timeout

        self._lock = threading.Lock()
        self._current: RadarImage | None = None
        self._last_asset: str | None = None
        self._failures = 0
        self._paused_until = -math.inf
        self._in_outage = False

    @property
    def current(self) -> RadarImage | None:
        """Never blocks, and never raises."""
        return self._current

    def refresh(self) -> None:
        """Run one update round. Keeps the last image on any error."""
        with self._lock:
            now_mono = self._monotonic()
            if now_mono < self._paused_until:
                return
            step = "list"
            try:
                found = self._find_latest_locked(self._now())
                if found is None:
                    raise InvalidResponseError
                asset_name, href = found
                check_url(href)
                if asset_name == self._last_asset and self._current is not None:
                    self._record_success_locked()
                    return
                step = "file"
                raw_h5 = self._fetch(href, self._http_timeout, MAX_H5_BYTES)
                measured, grid = _parse_h5(raw_h5, self._now())
                png = render_png(grid)
                self._current = RadarImage(measured=measured, png=png)
                self._last_asset = asset_name
                self._record_success_locked()
            except urllib.error.HTTPError as exc:
                retry_after = parse_retry_after(exc, self._now) if exc.code == 429 else None
                self._record_failure_locked(f"{step}, HTTP {exc.code}", retry_after)
            except Exception as exc:
                self._record_failure_locked(f"{step}, {error_kind(exc)}", None)

    def run(self, stop: threading.Event) -> None:
        """Refresh every 5 minutes until stop is set."""
        while not stop.is_set():
            self.refresh()
            stop.wait(self._next_wait_seconds())

    def _find_latest_locked(self, now: datetime) -> tuple[str, str] | None:
        today = now.astimezone(UTC).date()
        for day in (today, today - timedelta(days=1)):
            url = STAC_ITEM_URL.format(day=day.strftime("%Y%m%d"))
            try:
                raw = self._fetch(url, self._http_timeout, MAX_ITEM_BYTES)
            except urllib.error.HTTPError as exc:
                if exc.code == 404 and day == today:
                    continue
                raise
            asset = _latest_rzc_asset(raw)
            if asset is not None:
                return asset
        return None

    def _next_wait_seconds(self) -> float:
        now_mono = self._monotonic()
        if self._paused_until > now_mono:
            return min(MAX_PAUSE_S, self._paused_until - now_mono)
        return REFRESH_INTERVAL_S

    def _record_success_locked(self) -> None:
        self._failures = 0
        self._in_outage = False
        self._paused_until = -math.inf

    def _record_failure_locked(self, kind: str, retry_after: float | None) -> None:
        delay = min(MAX_PAUSE_S, FAILURE_PAUSE_S * 2 ** min(self._failures, 10))
        self._failures += 1
        if retry_after is not None:
            delay = min(MAX_PAUSE_S, max(delay, retry_after))
        now_mono = self._monotonic()
        self._paused_until = max(self._paused_until, now_mono + delay)
        if not self._in_outage:
            self._in_outage = True
            # Never log URL or exception text (QR11).
            logger.warning("Rain radar failed: %s", kind)
