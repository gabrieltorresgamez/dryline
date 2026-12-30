"""Tests for the MeteoSwiss rain radar adapter (FR19, QR9, QR11, QR12, QR18, C7)."""

from __future__ import annotations

import io
import json
import logging
import math
import struct
import threading
import urllib.error
import zlib
from datetime import UTC, datetime, timedelta
from email.message import Message
from typing import Any

import h5py
import numpy as np
import pytest

from dryline.adapters.radar import (
    CORNERS,
    FAILURE_PAUSE_S,
    GRID_COLS,
    GRID_NORTH,
    GRID_ROWS,
    GRID_STEP_M,
    GRID_WEST,
    IMAGE_HEIGHT,
    IMAGE_WIDTH,
    MAX_H5_BYTES,
    OLD_AFTER,
    RADAR_STEPS,
    STAC_ITEM_URL,
    RainRadar,
    _parse_h5,
    is_radar_old,
    wgs84_to_lv95,
)


def _make_h5(
    data: np.ndarray[Any, Any] | None = None,
    *,
    date_str: bytes = b"20261226",
    time_str: bytes = b"083500",
    quantity: bytes = b"RATE",
    gain: float = 1.0,
    offset: float = 0.0,
    nodata: float = math.nan,
    undetect: float = 0.0,
) -> bytes:
    """Build a small ODIM HDF5 radar file in memory matching MeteoSwiss RZC layout."""
    if data is None:
        data = np.zeros((GRID_ROWS, GRID_COLS), dtype=np.float64)
    buf = io.BytesIO()
    with h5py.File(buf, "w") as f:
        what = f.create_group("what")
        what.attrs["date"] = date_str
        what.attrs["time"] = time_str
        d1 = f.create_group("dataset1").create_group("data1")
        d1_what = d1.create_group("what")
        d1_what.attrs["quantity"] = quantity
        d1_what.attrs["gain"] = gain
        d1_what.attrs["offset"] = offset
        d1_what.attrs["nodata"] = nodata
        d1_what.attrs["undetect"] = undetect
        d1.create_dataset("data", data=data, compression="gzip")
    return buf.getvalue()


def _stac_item(assets: dict[str, str]) -> bytes:
    return json.dumps({"assets": {name: {"href": href} for name, href in assets.items()}}).encode()


def _decode_png(
    raw: bytes,
) -> tuple[int, int, list[tuple[int, int, int, int]], np.ndarray[Any, Any]]:
    """Decode an 8-bit indexed PNG and return (width, height, rgba_palette, indices)."""
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    pos = 8
    width = height = 0
    palette_rgb: list[tuple[int, int, int]] = []
    alphas: list[int] = []
    idat = bytearray()
    while pos < len(raw):
        length, tag = struct.unpack_from(">I4s", raw, pos)
        pos += 8
        chunk = raw[pos : pos + length]
        pos += length
        (crc,) = struct.unpack_from(">I", raw, pos)
        pos += 4
        assert (zlib.crc32(chunk, zlib.crc32(tag)) & 0xFFFFFFFF) == crc
        if tag == b"IHDR":
            width, height, depth, color_type, comp, filt, interlace = struct.unpack(
                ">IIBBBBB", chunk
            )
            assert (depth, color_type, comp, filt, interlace) == (8, 3, 0, 0, 0)
        elif tag == b"PLTE":
            palette_rgb = [(chunk[i], chunk[i + 1], chunk[i + 2]) for i in range(0, len(chunk), 3)]
        elif tag == b"tRNS":
            alphas = list(chunk)
        elif tag == b"IDAT":
            idat.extend(chunk)
        elif tag == b"IEND":
            break
    rgba = [
        (r, g, b, alphas[i] if i < len(alphas) else 255) for i, (r, g, b) in enumerate(palette_rgb)
    ]
    rows = np.frombuffer(zlib.decompress(bytes(idat)), dtype=np.uint8).reshape(height, width + 1)
    assert np.all(rows[:, 0] == 0)
    return width, height, rgba, rows[:, 1:]


def _lonlat_to_pixel(lon: float, lat: float) -> tuple[int, int]:
    """Map WGS84 (lon, lat) to (py, px) in the rendered Web Mercator PNG."""
    west, north = CORNERS[0]
    east, south = CORNERS[2]
    r = 6378137.0

    def merc_y(deg: float) -> float:
        return r * math.log(math.tan(math.pi / 4.0 + math.radians(deg) / 2.0))

    x_min, x_max = r * math.radians(west), r * math.radians(east)
    y_min, y_max = merc_y(south), merc_y(north)
    x = r * math.radians(lon)
    y = merc_y(lat)
    px = math.floor((x - x_min) / (x_max - x_min) * IMAGE_WIDTH)
    py = math.floor((y_max - y) / (y_max - y_min) * IMAGE_HEIGHT)
    return py, px


def _lv95_to_cell(easting: float, northing: float) -> tuple[int, int]:
    col = math.floor((easting - GRID_WEST) / GRID_STEP_M)
    row = math.floor((GRID_NORTH - northing) / GRID_STEP_M)
    return row, col


class _Clock:
    def __init__(self, utc: datetime, mono: float = 1000.0) -> None:
        self.utc = utc
        self.mono = mono

    def now(self) -> datetime:
        return self.utc

    def monotonic(self) -> float:
        return self.mono

    def advance(self, seconds: float) -> None:
        self.utc += timedelta(seconds=seconds)
        self.mono += seconds


def _http_error(code: int, retry_after: str | None = None) -> urllib.error.HTTPError:
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError("https://data.geo.admin.ch/", code, "err", headers, None)


def test_fr19_renders_rain_no_rain_and_nan_differently() -> None:
    now = datetime(2026, 12, 26, 8, 40, tzinfo=UTC)
    grid = np.zeros((GRID_ROWS, GRID_COLS), dtype=np.float64)
    # NaN on the west, trace rain (<0.05) next, then each rain step in vertical bands.
    grid[:, :320] = np.nan
    grid[:, 320:330] = 0.04  # Rounds to 0.0 -> transparent
    grid[:, 330:340] = 0.06  # Rounds to 0.1 -> step 1
    grid[:, 340:350] = 0.5  # step 2
    grid[:, 350:360] = 1.0  # step 3
    grid[:, 360:370] = 2.0  # step 4
    grid[:, 370:380] = 5.0  # step 5
    grid[:, 380:390] = 12.0  # step 6
    # Rest of grid stays 0.0 (no rain)

    h5 = _make_h5(grid)
    h5_url = "https://data.geo.admin.ch/ch.meteoschweiz.ogd-radar-precip/20261226-ch/rzc263600835vl.001.h5"
    item_url = STAC_ITEM_URL.format(day="20261226")
    responses = {
        item_url: _stac_item(
            {
                "cpc263600835.h5": "https://data.geo.admin.ch/other.h5",
                "rzc263600830vl.001.h5": "https://data.geo.admin.ch/older.h5",
                "rzc263600835vl.001.h5": h5_url,
            }
        ),
        h5_url: h5,
    }

    radar = RainRadar(now=lambda: now, fetch=lambda url, _t, _m: responses[url])
    radar.refresh()
    snap = radar.current
    assert snap is not None
    assert snap.measured == datetime(2026, 12, 26, 8, 35, tzinfo=UTC)

    w, h, rgba, indices = _decode_png(snap.png)
    assert (w, h) == (IMAGE_WIDTH, IMAGE_HEIGHT)

    # No-rain pixel (index 0) is fully transparent.
    assert rgba[0][3] == 0
    # Six blue rain steps match exported RADAR_STEPS and have alpha ~0.75.
    assert len(RADAR_STEPS) == 6
    for i, step in enumerate(RADAR_STEPS, start=1):
        r, g, b, a = rgba[i]
        assert f"#{r:02x}{g:02x}{b:02x}" == step.colour
        assert 180 <= a <= 205
        assert np.any(indices == i), f"step {step.from_mm_h} not rendered"

    # Trace rain (0.04, cols 320..329) is transparent; 0.06 (cols 330..339) is step 1.
    # At Bern's latitude (~46.95 N), col 325 is ~7.18 E and col 335 is ~7.31 E.
    trace_py, trace_px = _lonlat_to_pixel(7.18, 46.95)
    light_py, light_px = _lonlat_to_pixel(7.31, 46.95)
    assert indices[trace_py, trace_px] == 0
    assert indices[light_py, light_px] == 1

    # NaN region on the far west must be grey hatch (indices 7 and 8), never transparent.
    nan_pixels = indices[:, :40]
    # Every NaN pixel is non-transparent grey (indices 7 or 8), and both hatch shades appear.
    assert set(np.unique(nan_pixels).tolist()) == {7, 8}
    for idx in (7, 8):
        r, g, b, a = rgba[idx]
        assert r == g == b  # Grey
        assert 0 < a < 180  # Partly transparent
    assert rgba[7][3] != rgba[8][3]  # Visible hatch contrast

    # East side (no rain) is transparent.
    assert np.all(indices[:, -40:] == 0)


@pytest.mark.parametrize(
    ("name", "lon", "lat", "exp_e", "exp_n"),
    [
        ("Bern", 7.438632, 46.951083, 2600000.0, 1200000.0),
        ("Geneva", 6.1432, 46.2044, 2500037.0, 1117879.0),
        ("Basel", 7.5886, 47.5596, 2611292.0, 1267661.0),
        ("Chiasso", 9.0310, 45.8351, 2723640.0, 1077274.0),
        ("Scuol", 10.2990, 46.7966, 2818292.0, 1186806.0),
    ],
)
def test_fr19_known_place_lands_on_right_pixel(
    name: str, lon: float, lat: float, exp_e: float, exp_n: float
) -> None:
    e, n = wgs84_to_lv95(lon, lat)
    assert abs(e - exp_e) < 100.0, name
    assert abs(n - exp_n) < 100.0, name

    row, col = _lv95_to_cell(e, n)
    # Paint a 3x3 km patch centred on the place so nearest-cell rounding at a cell edge always hits.
    grid = np.zeros((GRID_ROWS, GRID_COLS), dtype=np.float64)
    grid[row - 1 : row + 2, col - 1 : col + 2] = 5.0

    now = datetime(2026, 12, 26, 8, 40, tzinfo=UTC)
    h5_url = "https://data.geo.admin.ch/rzc263600835vl.001.h5"
    item_url = STAC_ITEM_URL.format(day="20261226")
    responses = {item_url: _stac_item({"rzc263600835vl.001.h5": h5_url}), h5_url: _make_h5(grid)}

    radar = RainRadar(now=lambda: now, fetch=lambda url, _t, _m: responses[url])
    radar.refresh()
    assert radar.current is not None
    _, _, _, indices = _decode_png(radar.current.png)

    py, px = _lonlat_to_pixel(lon, lat)
    assert indices[py, px] == 5, f"{name} pixel ({py}, {px}) missed rain"
    # Far away must be transparent.
    far_y = 0 if py > IMAGE_HEIGHT // 2 else IMAGE_HEIGHT - 1
    far_x = 0 if px > IMAGE_WIDTH // 2 else IMAGE_WIDTH - 1
    assert indices[far_y, far_x] == 0


def test_qr18_radar_is_old_after_20_minutes() -> None:
    measured = datetime(2026, 12, 26, 8, 35, tzinfo=UTC)
    assert not is_radar_old(measured, measured + OLD_AFTER)
    assert is_radar_old(measured, measured + OLD_AFTER + timedelta(seconds=1))


def test_fr19_day_change_falls_back_to_yesterday_on_404_and_empty_item() -> None:
    now = datetime(2026, 12, 27, 0, 1, tzinfo=UTC)
    today_url = STAC_ITEM_URL.format(day="20261227")
    yesterday_url = STAC_ITEM_URL.format(day="20261226")
    h5_url = "https://data.geo.admin.ch/rzc263602355vl.001.h5"
    h5 = _make_h5(date_str=b"20261226", time_str=b"235500")

    # Case 1: today's STAC item is 404.
    def fetch_404(url: str, _t: float, _m: int) -> bytes:
        if url == today_url:
            raise _http_error(404)
        if url == yesterday_url:
            return _stac_item({"rzc263602355vl.001.h5": h5_url})
        return h5

    radar = RainRadar(now=lambda: now, fetch=fetch_404)
    radar.refresh()
    assert radar.current is not None
    assert radar.current.measured == datetime(2026, 12, 26, 23, 55, tzinfo=UTC)

    # Case 2: today's STAC item exists but has no rzc assets yet.
    def fetch_empty(url: str, _t: float, _m: int) -> bytes:
        if url == today_url:
            return _stac_item({"cpc263610000.h5": "https://data.geo.admin.ch/cpc.h5"})
        if url == yesterday_url:
            return _stac_item({"rzc263602355vl.001.h5": h5_url})
        return h5

    radar2 = RainRadar(now=lambda: now, fetch=fetch_empty)
    radar2.refresh()
    assert radar2.current is not None
    assert radar2.current.measured == datetime(2026, 12, 26, 23, 55, tzinfo=UTC)


def test_fr19_skips_downloading_same_file_twice() -> None:
    clock = _Clock(datetime(2026, 12, 26, 8, 40, tzinfo=UTC))
    item_url = STAC_ITEM_URL.format(day="20261226")
    h5_url = "https://data.geo.admin.ch/rzc263600835vl.001.h5"
    h5 = _make_h5()
    calls: list[str] = []

    def fetch(url: str, _t: float, _m: int) -> bytes:
        calls.append(url)
        if url == item_url:
            return _stac_item({"rzc263600835vl.001.h5": h5_url})
        return h5

    radar = RainRadar(now=clock.now, monotonic=clock.monotonic, fetch=fetch)
    radar.refresh()
    first = radar.current
    assert first is not None
    clock.advance(300)
    radar.refresh()
    assert radar.current is first
    assert calls.count(item_url) == 2
    assert calls.count(h5_url) == 1


@pytest.mark.parametrize(
    "bad_kind",
    ["broken", "huge", "wrong_shape", "wrong_quantity", "future", "wrong_host"],
)
def test_qr9_qr18_bad_files_keep_last_image(
    bad_kind: str, caplog: pytest.LogCaptureFixture
) -> None:
    clock = _Clock(datetime(2026, 12, 26, 8, 40, tzinfo=UTC))
    item_url = STAC_ITEM_URL.format(day="20261226")
    good_url = "https://data.geo.admin.ch/rzc263600835vl.001.h5"
    bad_url = (
        "https://evil.example/rzc263600840vl.001.h5"
        if bad_kind == "wrong_host"
        else "https://data.geo.admin.ch/rzc263600840vl.001.h5"
    )
    good_h5 = _make_h5()

    bad_payloads: dict[str, bytes] = {
        "broken": b"not an hdf5 file at all",
        "huge": b"\x00" * (MAX_H5_BYTES + 1),
        "wrong_shape": _make_h5(np.zeros((10, 10), dtype=np.float64)),
        "wrong_quantity": _make_h5(quantity=b"DBZH"),
        "future": _make_h5(date_str=b"20261226", time_str=b"090000"),  # +20 min in future
        "wrong_host": good_h5,
    }
    phase = {"bad": False}

    def fetch(url: str, _t: float, _m: int) -> bytes:
        if url == item_url:
            if phase["bad"]:
                return _stac_item({"rzc263600840vl.001.h5": bad_url})
            return _stac_item({"rzc263600835vl.001.h5": good_url})
        if url == good_url:
            return good_h5
        return bad_payloads[bad_kind]

    radar = RainRadar(now=clock.now, monotonic=clock.monotonic, fetch=fetch)
    radar.refresh()
    good_snap = radar.current
    assert good_snap is not None

    phase["bad"] = True
    clock.advance(300)
    with caplog.at_level(logging.WARNING):
        radar.refresh()

    # Last valid image stays intact.
    assert radar.current is good_snap
    # Logs only the error kind, never the URL (QR11).
    assert caplog.records
    assert bad_url not in caplog.text
    assert "evil.example" not in caplog.text


@pytest.mark.parametrize("step", ["list", "file"])
@pytest.mark.parametrize(
    ("error", "words"),
    [
        (urllib.error.HTTPError("https://a.ch/x", 403, "secret", Message(), None), "HTTP 403"),
        (TimeoutError("https://a.ch/x"), "timeout"),
    ],
)
def test_qr11_the_log_names_the_step_that_failed_without_the_address(
    step: str, error: Exception, words: str, caplog: pytest.LogCaptureFixture
) -> None:
    clock = _Clock(datetime(2026, 12, 26, 8, 40, tzinfo=UTC))
    href = "https://data.geo.admin.ch/rzc263600835vl.001.h5"

    def fetch(url: str, _t: float, _m: int) -> bytes:
        if step == "list" or url == href:
            raise error
        return json.dumps({"assets": {"rzc263600835vl.001.h5": {"href": href}}}).encode()

    RainRadar(now=clock.now, monotonic=clock.monotonic, fetch=fetch).refresh()
    assert [one.getMessage() for one in caplog.records] == [f"Rain radar failed: {step}, {words}"]


def test_qr9_backs_off_at_least_one_minute_after_failure() -> None:
    clock = _Clock(datetime(2026, 12, 26, 8, 40, tzinfo=UTC))
    calls = 0

    def fail(_url: str, _t: float, _m: int) -> bytes:
        nonlocal calls
        calls += 1
        raise TimeoutError

    radar = RainRadar(now=clock.now, monotonic=clock.monotonic, fetch=fail)
    radar.refresh()
    assert calls == 1

    # Within FAILURE_PAUSE_S, refresh does not retry.
    clock.advance(FAILURE_PAUSE_S - 1)
    radar.refresh()
    assert calls == 1

    # Once pause expires, it retries once and backs off further.
    clock.advance(2)
    radar.refresh()
    assert calls == 2


def test_qr9_run_stops_when_event_is_set() -> None:
    stop = threading.Event()
    called = threading.Event()

    def fetch(_url: str, _t: float, _m: int) -> bytes:
        called.set()
        stop.set()
        raise TimeoutError

    radar = RainRadar(fetch=fetch)
    thread = threading.Thread(target=radar.run, args=(stop,), daemon=True)
    thread.start()
    assert called.wait(timeout=2.0)
    thread.join(timeout=2.0)
    assert not thread.is_alive()


def test_fr19_no_rain_stays_no_rain_when_the_values_are_scaled() -> None:
    data = np.zeros((GRID_ROWS, GRID_COLS))
    data[0, :2] = 2, 255
    _, rain = _parse_h5(
        _make_h5(data, gain=0.5, offset=0.5, nodata=255), datetime(2026, 12, 26, 9, tzinfo=UTC)
    )
    assert rain[0, 0] == 1.5
    assert math.isnan(rain[0, 1])
    assert rain[1:].max() == 0
