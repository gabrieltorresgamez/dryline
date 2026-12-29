"""Tests for the Open-Meteo weather adapter (FR13, QR9, QR11, QR12, QR18, C7, C11).

Recorded fixture backend/tests/data/open_meteo.json:
- Source: Open-Meteo (MeteoSwiss ICON seamless model), licensed under CC BY 4.0.
- Recorded on: 26 December 2026.
- Public places: Klausen pass (46.8681, 8.8554) and Zürich main station (47.3782, 8.5402).
- open_meteo_wind.json is the same for the Klausen pass only, recorded later that day with wind
  and sunshine.
"""

from __future__ import annotations

import email.message
import json
import logging
import math
import threading
import time
import urllib.error
import urllib.parse
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from dryline.adapters.answers import ResponseTooLargeError
from dryline.adapters.open_meteo import OpenMeteo
from dryline.core.routing import Point
from dryline.core.weather import Cell, Forecasts, Wind, cell_of, centre_of

DATA_FILE = Path(__file__).parent / "data" / "open_meteo.json"
KLAUSEN = cell_of(Point(lon=8.8554, lat=46.8681))
ZURICH = cell_of(Point(lon=8.5402, lat=47.3782))


class FakeClock:
    def __init__(self, start: datetime | None = None) -> None:
        self._now = start or datetime(2026, 12, 26, 8, 0, tzinfo=UTC)
        self._mono = 1000.0

    def now(self) -> datetime:
        return self._now

    def monotonic(self) -> float:
        return self._mono

    def advance(self, seconds: float) -> None:
        self._now += timedelta(seconds=seconds)
        self._mono += seconds


def _location_payload(
    *,
    elevation: Any = 1000.0,
    times: list[Any] | None = None,
    rain: list[Any] | None = None,
    prob: list[Any] | None = None,
    temp: list[Any] | None = None,
    gusts: list[Any] | None = None,
    code: list[Any] | None = None,
) -> dict[str, Any]:
    return {
        "elevation": elevation,
        "hourly": {
            "time": [1798275600] if times is None else times,
            "precipitation": [0.0] if rain is None else rain,
            "precipitation_probability": [10] if prob is None else prob,
            "temperature_2m": [5.5] if temp is None else temp,
            "wind_gusts_10m": [20.0] if gusts is None else gusts,
            "weather_code": [3] if code is None else code,
        },
    }


def _http_error(code: int, retry_after: str | None = None, url: str = "https://example") -> Any:
    headers = email.message.Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError(url, code, f"HTTP {code}", headers, None)


def _echo_fetch(url: str, _timeout: float) -> bytes:
    """Return a valid minimal payload matching the number of requested locations."""
    qs = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    lats = qs["latitude"][0].split(",")
    if len(lats) == 1:
        return json.dumps(_location_payload(elevation=500.0)).encode()
    return json.dumps([_location_payload(elevation=500.0 + i) for i in range(len(lats))]).encode()


def test_fr13_recorded_answer_shifts_hours_keeps_height_and_nulls() -> None:
    raw = DATA_FILE.read_bytes()
    recorded = json.loads(raw)
    clock = FakeClock()
    seen_urls: list[str] = []

    def fetch(url: str, _timeout: float) -> bytes:
        seen_urls.append(url)
        return raw

    adapter: Forecasts = OpenMeteo(now=clock.now, monotonic=clock.monotonic, fetch=fetch)
    result = adapter.get([KLAUSEN, ZURICH])

    assert set(result) == {KLAUSEN, ZURICH}
    assert len(seen_urls) == 1
    qs = urllib.parse.parse_qs(urllib.parse.urlsplit(seen_urls[0]).query)
    p_k, p_z = centre_of(KLAUSEN), centre_of(ZURICH)
    assert qs["latitude"] == [f"{p_k.lat},{p_z.lat}"]
    assert qs["longitude"] == [f"{p_k.lon},{p_z.lon}"]
    assert qs["models"] == ["meteoswiss_icon_seamless"]
    assert qs["forecast_days"] == ["6"]
    assert qs["past_days"] == ["1"]
    assert qs["timeformat"] == ["unixtime"]
    assert qs["timezone"] == ["UTC"]
    assert qs["wind_speed_unit"] == ["kmh"]

    klausen = result[KLAUSEN]
    zurich = result[ZURICH]
    assert klausen.height == recorded[0]["elevation"]
    assert zurich.height == recorded[1]["elevation"]
    assert klausen.fetched == clock.now()

    first_ts = recorded[0]["hourly"]["time"][0]
    first_hour_key = datetime.fromtimestamp(first_ts - 3600, tz=UTC)
    assert first_hour_key in klausen.hours
    assert datetime.fromtimestamp(first_ts, tz=UTC) in klausen.hours
    # The colder end of each hour. The first hour has only one known end.
    assert klausen.hours[first_hour_key].temperature is None
    ends = recorded[0]["hourly"]["temperature_2m"][10:12]
    ten = datetime.fromtimestamp(first_ts, tz=UTC) + timedelta(hours=10)
    assert klausen.hours[ten].temperature == min(ends) == ends[0]  # It gets warmer.
    assert klausen.hours[first_hour_key].rain == recorded[0]["hourly"]["precipitation"][0]

    # Values beyond the model horizon are null and must stay None, never 0 or False.
    last_ts = recorded[0]["hourly"]["time"][-1]
    last_hour_key = datetime.fromtimestamp(last_ts - 3600, tz=UTC)
    last_hour = klausen.hours[last_hour_key]
    assert last_hour.rain is None
    assert last_hour.rain_probability is None
    assert last_hour.temperature is None
    assert last_hour.gusts is None
    assert last_hour.thunderstorm is None


@pytest.mark.parametrize(
    ("seconds", "share"),
    [
        ([900, 0], 0.25),
        ([3600, 0], 1.0),
        ([None, 0], None),
        ([-1, 0], None),
        ([3601, 0], None),
        ([900], None),
        ("bad", None),
        (None, None),
    ],
)
def test_fr51_qr18_sunshine_is_a_share_of_the_hour_or_unknown(seconds: Any, share: Any) -> None:
    two = [1798275600, 1798279200]
    answer = _location_payload(
        times=two, rain=[0, 0], prob=[1, 1], temp=[5, 6], gusts=[9, 9], code=[3, 3]
    )
    if seconds is not None:
        answer["hourly"]["sunshine_duration"] = seconds
    urls: list[str] = []

    def fetch(url: str, _timeout: float) -> bytes:
        urls.append(url)
        return json.dumps(answer).encode()

    hours = OpenMeteo(fetch=fetch).get([KLAUSEN])[KLAUSEN].hours
    assert "sunshine_duration" in urls[0]
    before = hours[datetime.fromtimestamp(two[0] - 3600, tz=UTC)]  # It is for the hour before.
    assert (before.sunshine, before.rain) == (share, 0)


def test_fr13_the_recorded_wind_is_the_stronger_end_of_each_hour() -> None:
    raw = (DATA_FILE.parent / "open_meteo_wind.json").read_bytes()
    column = json.loads(raw)["hourly"]
    urls: list[str] = []

    def fetch(url: str, _timeout: float) -> bytes:
        urls.append(url)
        return raw

    hours = OpenMeteo(now=FakeClock().now, fetch=fetch).get([KLAUSEN])[KLAUSEN].hours
    assert "wind_speed_10m,wind_direction_10m" in urls[0]
    first = datetime.fromtimestamp(column["time"][0], tz=UTC)
    assert hours[first - timedelta(hours=1)].wind is None  # Only one known end
    speeds, directions = column["wind_speed_10m"], column["wind_direction_10m"]
    for i in (10, 17):  # The wind falls in the first hour and rises in the second.
        strong = i if speeds[i] >= speeds[i + 1] else i + 1
        assert hours[first + timedelta(hours=i)].wind == Wind(speeds[strong], directions[strong])
    assert hours[first + timedelta(hours=len(speeds) - 2)].wind is None  # Beyond the horizon

    # The sunshine is for the hour before (FR14).
    sunshine = column["sunshine_duration"]
    i = next(i for i, seconds in enumerate(sunshine) if seconds)
    assert hours[first + timedelta(hours=i - 1)].sunshine == sunshine[i] / 3600
    assert hours[first + timedelta(hours=i - 2)].sunshine == 0
    assert hours[first + timedelta(hours=len(sunshine) - 2)].sunshine is None


@pytest.mark.parametrize(
    "wind",
    [
        {},
        {"wind_speed_10m": [10.0, 12.0]},
        {"wind_speed_10m": [10.0], "wind_direction_10m": [90]},
        {"wind_speed_10m": [10.0, -1.0], "wind_direction_10m": [90, 90]},
        {"wind_speed_10m": [10.0, 12.0], "wind_direction_10m": [90, 361]},
        {"wind_speed_10m": [10.0, 10**400], "wind_direction_10m": [90, 90]},
        {"wind_speed_10m": [10.0, 12.0], "wind_direction_10m": [None, 90]},
        {"wind_speed_10m": "bad", "wind_direction_10m": "bad"},
    ],
)
def test_qr18_without_a_valid_wind_only_the_wind_is_unknown(wind: dict[str, Any]) -> None:
    two = [1798275600, 1798279200]
    answer = _location_payload(
        times=two, rain=[0, 0], prob=[1, 1], temp=[5, 6], gusts=[9, 9], code=[3, 3]
    )
    answer["hourly"] |= wind
    adapter = OpenMeteo(fetch=lambda _url, _timeout: json.dumps(answer).encode())
    hour = adapter.get([KLAUSEN])[KLAUSEN].hours[datetime.fromtimestamp(two[0], tz=UTC)]
    assert hour.wind is None
    assert (hour.rain, hour.gusts) == (0, 9)


def test_fr13_single_location_object_and_thunderstorm_codes() -> None:
    clock = FakeClock()
    times = [1798275600 + 3600 * i for i in range(7)]
    payload = _location_payload(
        elevation=1234.5,
        times=times,
        rain=[0.0] * 7,
        prob=[0] * 7,
        temp=[10.0] * 7,
        gusts=[15.0] * 7,
        code=[0, 95, 96, 97, 99, 80, None],
    )

    adapter = OpenMeteo(
        now=clock.now,
        monotonic=clock.monotonic,
        fetch=lambda _u, _t: json.dumps(payload).encode(),
    )
    result = adapter.get([KLAUSEN])
    assert set(result) == {KLAUSEN}
    hours = result[KLAUSEN].hours
    storms = [hours[datetime.fromtimestamp(t - 3600, tz=UTC)].thunderstorm for t in times]
    assert storms == [False, True, True, True, True, False, None]


def test_c7_cache_fresh_refresh_and_24h_drop() -> None:
    clock = FakeClock()
    calls = 0
    should_fail = False

    def fetch(url: str, timeout: float) -> bytes:
        nonlocal calls
        calls += 1
        if should_fail:
            raise TimeoutError("down")
        return _echo_fetch(url, timeout)

    adapter = OpenMeteo(now=clock.now, monotonic=clock.monotonic, fetch=fetch)

    first = adapter.get([KLAUSEN])
    assert calls == 1
    first_fetched = first[KLAUSEN].fetched

    # Fresh for 2 hours: no second call.
    clock.advance(119 * 60)
    second = adapter.get([KLAUSEN])
    assert calls == 1
    assert second[KLAUSEN].fetched == first_fetched

    # After 2 hours: refreshed with new fetched time.
    clock.advance(2 * 60)
    third = adapter.get([KLAUSEN])
    assert calls == 2
    assert third[KLAUSEN].fetched == clock.now()

    # After 24 hours: dropped even if refresh fails.
    should_fail = True
    clock.advance(24 * 3600)
    fourth = adapter.get([KLAUSEN])
    assert fourth == {}


def test_c7_cache_evicts_oldest_entries() -> None:
    clock = FakeClock()
    calls = 0

    def fetch(url: str, timeout: float) -> bytes:
        nonlocal calls
        calls += 1
        return _echo_fetch(url, timeout)

    adapter = OpenMeteo(
        now=clock.now,
        monotonic=clock.monotonic,
        fetch=fetch,
        max_cache_entries=2,
    )
    c1, c2, c3 = (1, 1), (2, 2), (3, 3)
    adapter.get([c1])
    adapter.get([c2])
    adapter.get([c3])
    assert calls == 3

    # c2 and c3 are still cached; c1 was evicted as oldest.
    adapter.get([c2, c3])
    assert calls == 3
    adapter.get([c1])
    assert calls == 4


def test_qr9_qr18_stale_entry_served_with_original_fetched_time_on_failure_and_budget() -> None:
    clock = FakeClock()
    fail = False

    def fetch(url: str, timeout: float) -> bytes:
        if fail:
            raise OSError("network down")
        return _echo_fetch(url, timeout)

    # Budget allows only 1 call per day.
    adapter = OpenMeteo(calls_per_day=1, now=clock.now, monotonic=clock.monotonic, fetch=fetch)
    initial = adapter.get([KLAUSEN])
    original_time = initial[KLAUSEN].fetched

    # After 2 hours, budget is exhausted: stale entry served with original fetched time.
    clock.advance(2 * 3600)
    from_budget = adapter.get([KLAUSEN])
    assert from_budget[KLAUSEN].fetched == original_time

    # With plenty of budget, a failing fetch also returns the stale entry unchanged.
    adapter2 = OpenMeteo(calls_per_day=9000, now=clock.now, monotonic=clock.monotonic, fetch=fetch)
    initial2 = adapter2.get([KLAUSEN])
    original_time2 = initial2[KLAUSEN].fetched
    fail = True
    clock.advance(2 * 3600)
    from_failure = adapter2.get([KLAUSEN])
    assert from_failure[KLAUSEN].fetched == original_time2


def test_c11_zero_calls_turns_forecast_off() -> None:
    clock = FakeClock()
    called = False

    def fetch(_url: str, _timeout: float) -> bytes:
        nonlocal called
        called = True
        return b"{}"

    adapter = OpenMeteo(calls_per_day=0, now=clock.now, monotonic=clock.monotonic, fetch=fetch)
    assert adapter.get([KLAUSEN, ZURICH]) == {}
    assert not called


def test_c11_budget_rolling_windows_minute_hour_day_and_failed_calls() -> None:
    clock = FakeClock()
    requested_counts: list[int] = []
    fail_next = False

    def fetch(url: str, timeout: float) -> bytes:
        nonlocal fail_next
        qs = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        requested_counts.append(len(qs["latitude"][0].split(",")))
        if fail_next:
            fail_next = False
            raise OSError("boom")
        return _echo_fetch(url, timeout)

    # 100/day -> 6/min (100*600//10000), 16/hour (100//6), 100/day.
    adapter = OpenMeteo(calls_per_day=100, now=clock.now, monotonic=clock.monotonic, fetch=fetch)

    # Minute window: asking for 10 cells fetches only 6.
    cells_10 = [(i, 0) for i in range(10)]
    res = adapter.get(cells_10)
    assert len(res) == 6
    assert requested_counts == [6]

    # Within the same minute, 0 budget left.
    clock.advance(30)
    assert adapter.get([(100, 0)]) == {}
    assert len(requested_counts) == 1

    # After 1 minute, minute window resets; a failed call still counts against budget.
    clock.advance(31)
    fail_next = True
    assert adapter.get([(i, 1) for i in range(4)]) == {}
    assert requested_counts[-1] == 4

    # Wait out the 60s failure pause (which also resets the minute window).
    clock.advance(61)
    # Use up the rest of the hour budget (already used 6 + 4 = 10; 6 left in hour).
    assert len(adapter.get([(i, 2) for i in range(6)])) == 6

    # Hour limit (16) is now full even after another minute.
    clock.advance(61)
    assert adapter.get([(999, 9)]) == {}

    # Five more busy hours use 80 calls. Even a rush leaves something for six hours.
    for hour in range(5):
        clock.advance(3700)
        for part, expected in enumerate((6, 6, 4)):
            clock.advance(61)
            assert len(adapter.get([(i, 10 * hour + part + 3) for i in range(6)])) == expected
    clock.advance(3700)
    assert len(adapter.get([(i, 99) for i in range(6)])) == 4

    # Day limit (100) is now exhausted even after another hour.
    clock.advance(3700)
    assert adapter.get([(888, 8)]) == {}

    # After 24h from the first calls, day window rolls over and calls succeed again.
    clock.advance(24 * 3600)
    assert len(adapter.get([(777, 7)])) == 1


def test_qr9_hanging_server_returns_within_limit_and_late_answer_fills_cache() -> None:
    clock = FakeClock()
    release = threading.Event()
    started = threading.Event()
    calls = 0

    def fetch(url: str, timeout: float) -> bytes:
        nonlocal calls
        calls += 1
        started.set()
        release.wait(timeout=5.0)
        return _echo_fetch(url, timeout)

    adapter = OpenMeteo(
        now=clock.now,
        monotonic=clock.monotonic,
        fetch=fetch,
        wait_timeout=0.05,
    )
    try:
        t0 = time.monotonic()
        res = adapter.get([KLAUSEN])
        elapsed = time.monotonic() - t0
        assert res == {}
        assert elapsed < 0.5
        assert started.is_set()
    finally:
        release.set()

    # Wait briefly for the background worker to store the late answer.
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        cached = adapter.get([KLAUSEN])
        if KLAUSEN in cached:
            break
        time.sleep(0.01)
    assert KLAUSEN in adapter.get([KLAUSEN])
    assert calls == 1


def test_c7_parallel_requests_share_one_fetch_and_cached_cells_do_not_block() -> None:
    clock = FakeClock()
    release = threading.Event()
    in_fetch = threading.Event()
    fetch_count = 0
    count_lock = threading.Lock()

    def fetch(url: str, timeout: float) -> bytes:
        nonlocal fetch_count
        with count_lock:
            fetch_count += 1
        qs = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        # Only block on KLAUSEN, not on ZURICH pre-population.
        if str(centre_of(KLAUSEN).lat) in qs["latitude"][0]:
            in_fetch.set()
            release.wait(timeout=5.0)
        return _echo_fetch(url, timeout)

    adapter = OpenMeteo(
        now=clock.now,
        monotonic=clock.monotonic,
        fetch=fetch,
        wait_timeout=2.0,
    )
    # Pre-cache ZURICH.
    assert ZURICH in adapter.get([ZURICH])
    assert fetch_count == 1

    results: list[dict[Cell, Any]] = []

    def worker() -> None:
        results.append(dict(adapter.get([KLAUSEN])))

    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    try:
        t1.start()
        assert in_fetch.wait(timeout=2.0)
        t2.start()

        # While KLAUSEN is blocked in download, cached ZURICH returns immediately.
        t0 = time.monotonic()
        fast = adapter.get([ZURICH])
        assert ZURICH in fast
        assert time.monotonic() - t0 < 0.2

        # Give t2 a moment to attach to the in-flight fetch before releasing.
        time.sleep(0.02)
    finally:
        release.set()

    t1.join(timeout=2.0)
    t2.join(timeout=2.0)
    assert len(results) == 2
    assert KLAUSEN in results[0] and KLAUSEN in results[1]
    assert fetch_count == 2  # 1 for ZURICH + 1 shared fetch for KLAUSEN.


def test_fr13_batches_at_most_100_and_caps_concurrent_requests_at_4() -> None:
    clock = FakeClock()
    active = 0
    max_active = 0
    batch_sizes: list[int] = []
    lock = threading.Lock()
    release = threading.Event()
    four_active = threading.Event()

    def fetch(url: str, timeout: float) -> bytes:
        nonlocal active, max_active
        qs = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        n = len(qs["latitude"][0].split(","))
        with lock:
            batch_sizes.append(n)
            active += 1
            max_active = max(max_active, active)
            if active == 4:
                four_active.set()
        try:
            release.wait(timeout=2.0)
            return _echo_fetch(url, timeout)
        finally:
            with lock:
                active -= 1

    adapter = OpenMeteo(
        calls_per_day=10000,
        now=clock.now,
        monotonic=clock.monotonic,
        fetch=fetch,
        wait_timeout=2.0,
    )
    cells = [(i, 0) for i in range(450)]
    out: list[dict[Cell, Any]] = []
    t = threading.Thread(target=lambda: out.append(dict(adapter.get(cells))))
    t.start()
    try:
        assert four_active.wait(timeout=2.0)
        # While 4 requests are active, another get() must not spawn a 5th concurrent request.
        extra = adapter.get([(999, 1)])
        assert extra == {}
        assert max_active == 4
    finally:
        release.set()
    t.join(timeout=2.0)

    assert max_active <= 4
    assert all(1 <= size <= 100 for size in batch_sizes)
    assert len(out[0]) == 450


def test_qr9_pause_after_failure_and_429_retry_after() -> None:
    clock = FakeClock()
    calls = 0
    next_error: Exception | None = None

    def fetch(url: str, timeout: float) -> bytes:
        nonlocal calls
        calls += 1
        if next_error is not None:
            raise next_error
        return _echo_fetch(url, timeout)

    adapter = OpenMeteo(now=clock.now, monotonic=clock.monotonic, fetch=fetch)

    # Normal failure -> 60s pause, no retries inside one get().
    next_error = OSError("connection refused")
    assert adapter.get([(1, 0)]) == {}
    assert calls == 1

    clock.advance(59)
    assert adapter.get([(2, 0)]) == {}
    assert calls == 1

    # Pause expired -> 429 with Retry-After: 180.
    clock.advance(2)
    next_error = _http_error(429, retry_after="180")
    assert adapter.get([(2, 0)]) == {}
    assert calls == 2

    clock.advance(179)
    assert adapter.get([(3, 0)]) == {}
    assert calls == 2

    # Pause expired -> 429 with Retry-After: 7200 (capped at 3600s).
    clock.advance(2)
    next_error = _http_error(429, retry_after="7200")
    assert adapter.get([(3, 0)]) == {}
    assert calls == 3

    clock.advance(3599)
    assert adapter.get([(4, 0)]) == {}
    assert calls == 3

    clock.advance(2)
    next_error = None
    assert len(adapter.get([(4, 0)])) == 1
    assert calls == 4

    # 429 with short Retry-After (10s) still waits at least 60s.
    next_error = _http_error(429, retry_after="10")
    assert adapter.get([(5, 0)]) == {}
    assert calls == 5
    clock.advance(59)
    assert adapter.get([(6, 0)]) == {}
    assert calls == 5
    clock.advance(2)
    next_error = None
    assert len(adapter.get([(6, 0)])) == 1
    assert calls == 6


def test_qr18_bad_values_become_none_and_malformed_locations_left_out() -> None:
    clock = FakeClock()
    ts = 1798275600
    hour_key = datetime.fromtimestamp(ts - 3600, tz=UTC)

    # Single bad values in an hour -> None, never 0 or False.
    bad_values_payload = [
        _location_payload(
            elevation=1500.0,
            times=[ts, ts + 3600, ts + 7200],
            rain=[-0.1, float("nan"), "dry"],
            prob=[101, -5, True],
            temp=[float("inf"), float("-inf"), "warm"],
            gusts=[-1.0, True, float("nan")],
            code=[100, -1, True],
        ),
        # Malformed second location: mismatched list lengths -> left out.
        _location_payload(
            elevation=800.0,
            times=[ts, ts + 3600],
            rain=[0.0],
        ),
    ]
    raw = json.dumps(bad_values_payload).encode()
    adapter = OpenMeteo(now=clock.now, monotonic=clock.monotonic, fetch=lambda _u, _t: raw)
    result = adapter.get([KLAUSEN, ZURICH])

    assert set(result) == {KLAUSEN}
    for i in range(3):
        h = result[KLAUSEN].hours[hour_key + timedelta(hours=i)]
        assert h.rain is None
        assert h.rain_probability is None
        assert h.temperature is None
        assert h.gusts is None
        assert h.thunderstorm is None


@pytest.mark.parametrize(
    ("cells", "raw"),
    [
        ([KLAUSEN], b"not json"),
        ([KLAUSEN], b'{"error": true, "reason": "bad request"}'),
        ([KLAUSEN, ZURICH], json.dumps(_location_payload()).encode()),
        ([KLAUSEN, ZURICH], json.dumps([_location_payload()]).encode()),
        ([KLAUSEN], json.dumps([_location_payload(), _location_payload()]).encode()),
        ([KLAUSEN], json.dumps(_location_payload(elevation=float("nan"))).encode()),
        ([KLAUSEN], json.dumps(_location_payload(elevation=True)).encode()),
        ([KLAUSEN], json.dumps({"elevation": 500.0, "hourly": "bad"}).encode()),
        ([KLAUSEN], json.dumps(_location_payload(times=["not-a-timestamp"])).encode()),
    ],
)
def test_qr18_malformed_responses_never_crash(cells: list[Cell], raw: bytes) -> None:
    clock = FakeClock()
    adapter = OpenMeteo(now=clock.now, monotonic=clock.monotonic, fetch=lambda _u, _t: raw)
    assert adapter.get(cells) == {}


def test_qr11_qr12_logs_hide_private_data_and_log_once_per_pause(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = FakeClock()
    secret = "https://api.open-meteo.com/v1/forecast?latitude=47.37&longitude=8.54 203.0.113.7"

    def fetch(_url: str, _timeout: float) -> bytes:
        raise _http_error(503, url=secret)

    adapter = OpenMeteo(now=clock.now, monotonic=clock.monotonic, fetch=fetch)

    with caplog.at_level(logging.WARNING, logger="dryline.adapters.open_meteo"):
        assert adapter.get([KLAUSEN]) == {}
        # Second call during pause: no new fetch and no new log.
        clock.advance(10)
        assert adapter.get([ZURICH]) == {}
        assert len(caplog.records) == 1
        assert "HTTP 503" in caplog.text
        assert "47.37" not in caplog.text
        assert "8.54" not in caplog.text
        assert "203.0.113.7" not in caplog.text
        assert "open-meteo.com" not in caplog.text

        # After pause expires, next failure logs once for the new pause.
        clock.advance(60)
        assert adapter.get([ZURICH]) == {}
        assert len(caplog.records) == 2


def test_qr9_429_http_date_retry_after() -> None:
    clock = FakeClock(datetime(2026, 12, 26, 8, 0, tzinfo=UTC))
    calls = 0

    def fetch(url: str, timeout: float) -> bytes:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise _http_error(429, retry_after="Sat, 26 Dec 2026 08:05:00 GMT")
        return _echo_fetch(url, timeout)

    adapter = OpenMeteo(now=clock.now, monotonic=clock.monotonic, fetch=fetch)
    assert adapter.get([KLAUSEN]) == {}
    assert calls == 1

    clock.advance(299)
    assert adapter.get([KLAUSEN]) == {}
    assert calls == 1

    clock.advance(2)
    assert KLAUSEN in adapter.get([KLAUSEN])
    assert calls == 2


def test_qr11_qr18_http_fetch_sends_generic_user_agent_and_enforces_size_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import http.server

    import dryline.adapters.open_meteo as om

    seen_ua: list[str | None] = []
    payload = b"x" * 2048

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen_ua.append(self.headers.get("User-Agent"))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/forecast"
        assert om._http_fetch(url, timeout=2.0, max_bytes=4096) == payload
        assert seen_ua == ["Dryline"]

        with pytest.raises(ResponseTooLargeError):
            om._http_fetch(url, timeout=2.0, max_bytes=1024)

        # Adapter catches oversized responses cleanly without crashing.
        monkeypatch.setattr(om, "MAX_RESPONSE_BYTES", 1024)
        clock = FakeClock()
        adapter = OpenMeteo(
            now=clock.now,
            monotonic=clock.monotonic,
            fetch=lambda _u, _t: payload,
        )
        assert adapter.get([KLAUSEN]) == {}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def test_qr9_without_a_free_thread_the_next_request_tries_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = FakeClock()
    adapter = OpenMeteo(now=clock.now, monotonic=clock.monotonic, fetch=_echo_fetch)

    def fail(_self: threading.Thread) -> None:
        raise RuntimeError("can't start new thread")

    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", fail)
        assert adapter.get([KLAUSEN]) == {}
    clock.advance(3600)
    assert set(adapter.get([KLAUSEN])) == {KLAUSEN}


def test_c11_an_answer_in_an_unknown_format_pauses_the_calls() -> None:
    clock = FakeClock()
    calls = 0

    def fetch(_url: str, _timeout: float) -> bytes:
        nonlocal calls
        calls += 1
        return b'{"elevation": 400, "hourly": {}}'

    adapter = OpenMeteo(now=clock.now, monotonic=clock.monotonic, fetch=fetch)
    assert adapter.get([KLAUSEN]) == adapter.get([KLAUSEN]) == {}
    assert calls == 1


class Service:
    """Open-Meteo with runs of both models. Counts the places that it was asked for."""

    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.runs: dict[str, tuple[int, float, int]] = {
            "ch1": (6, 8, 33),
            "ch2": (6, 9, 120),
        }  # Start, available, and length in h
        self.ensembles: dict[str, tuple[int, float, int]] = {}  # If they differ
        self.status: dict[str, Any] | Exception | None = None  # Instead of the right one
        self.calls = 0

    def __call__(self, url: str, timeout: float) -> bytes:
        if "/data/" not in url:
            self.calls += 1
            return _echo_fetch(url, timeout)
        if isinstance(self.status, Exception):
            raise self.status
        model = "ch1" if "ch1" in url else "ch2"
        run = self.ensembles.get(model) if "_ensemble" in url else None
        start, available, length = run or self.runs[model]
        return json.dumps(
            {
                "last_run_initialisation_time": int(at(start).timestamp()),
                "last_run_availability_time": int(at(available).timestamp()),
                "data_end_time": int(at(start + length + 1).timestamp()),
                **(self.status or {}),
            }
        ).encode()


def at(hour: float) -> datetime:
    return datetime(2026, 12, 26, tzinfo=UTC) + timedelta(hours=hour)


def _service() -> tuple[FakeClock, Service, OpenMeteo]:
    clock = FakeClock(at(10))
    service = Service(clock)
    adapter = OpenMeteo(now=clock.now, monotonic=clock.monotonic, fetch=service)
    adapter.refresh_status()
    return clock, service, adapter


def _until(clock: FakeClock, adapter: OpenMeteo, hour: float) -> None:
    while clock.now() < at(hour):
        clock.advance(600)
        adapter.refresh_status()


TODAY = (at(10), at(18))
LATER = (at(48), at(80))


def test_c7_c11_no_new_call_until_a_new_run_of_a_model_that_the_ride_needs() -> None:
    clock, service, adapter = _service()
    adapter.get([KLAUSEN], *TODAY)
    adapter.get([ZURICH], *LATER)
    assert service.calls == 2
    _until(clock, adapter, 13)
    for cell, hours in ((KLAUSEN, TODAY), (ZURICH, LATER)):
        one = adapter.get([cell], *hours)[cell]
        assert (one.fetched, one.checked) == (at(10), at(13))
    assert service.calls == 2

    service.runs["ch1"] = (9, 13, 33)
    _until(clock, adapter, 13 + 1 / 6)
    adapter.get([ZURICH], *LATER)
    assert service.calls == 2  # Its hours don't come from this model.
    assert adapter.get([KLAUSEN], *TODAY)[KLAUSEN].fetched == at(13 + 1 / 6)
    assert service.calls == 3

    service.runs["ch2"] = (12, 15, 120)
    _until(clock, adapter, 15.5)
    assert adapter.get([KLAUSEN], *TODAY)[KLAUSEN].fetched == at(13 + 1 / 6)
    assert service.calls == 3
    adapter.get([ZURICH], *LATER)
    assert service.calls == 4


def test_qr18_an_answer_counts_from_when_it_was_asked_for() -> None:
    clock, service, _ = _service()

    def slow(url: str, timeout: float) -> bytes:
        answer = service(url, timeout)
        clock.advance(20)  # A new run can come in between.
        return answer

    adapter = OpenMeteo(now=clock.now, monotonic=clock.monotonic, fetch=slow)
    assert adapter.get([KLAUSEN])[KLAUSEN].fetched == at(10)


def test_c7_a_new_run_counts_10_minutes_after_it_is_available() -> None:
    clock, service, adapter = _service()
    adapter.get([KLAUSEN], *TODAY)
    clock.advance(3600)
    service.runs["ch1"] = (9, 11, 33)
    adapter.refresh_status()
    clock.advance(599)
    adapter.get([KLAUSEN], *TODAY)
    assert service.calls == 1
    clock.advance(1)
    adapter.get([KLAUSEN], *TODAY)
    assert service.calls == 2


@pytest.mark.parametrize(
    ("first", "last", "needed"),
    [
        # ICON-CH1 ends after the value for 39:00. Its last 3 are mixed, and the run before ended 3
        # hours earlier.
        (10, 31, [0]),
        (10, 32, [0]),
        (10, 33, [0, 1]),
        (39, 60, [0, 1]),
        (40, 60, [1]),
    ],
)
def test_c7_the_last_hours_of_the_first_model_need_both(
    first: int, last: int, needed: list[int]
) -> None:
    _, _, adapter = _service()
    assert adapter._needed_locked(at(first), at(last)) == needed
    assert adapter._needed_locked(None, None) == [0, 1]


@pytest.mark.parametrize(
    "status",
    [
        OSError("down"),
        _http_error(503),
        {"last_run_availability_time": None},
        {"last_run_availability_time": "1798368991"},
        {"last_run_availability_time": 10**30},
        {"last_run_availability_time": int(at(20).timestamp())},  # In the future
        {"last_run_initialisation_time": int(at(-3).timestamp())},  # MeteoSwiss has stopped.
        {"data_end_time": int(at(9).timestamp())},
    ],
)
def test_qr9_qr18_without_a_good_status_a_forecast_is_used_for_two_hours(status: Any) -> None:
    clock, service, adapter = _service()
    service.status = status
    adapter.refresh_status()
    adapter.get([KLAUSEN], *LATER)
    _until(clock, adapter, 11.8)
    one = adapter.get([KLAUSEN], *LATER)[KLAUSEN]
    assert (service.calls, one.checked) == (1, at(10))
    _until(clock, adapter, 12)
    assert adapter.get([KLAUSEN], *LATER)[KLAUSEN].checked == at(12)
    assert service.calls == 2


def test_qr18_a_forecast_that_cannot_be_renewed_keeps_the_time_when_it_was_the_newest() -> None:
    clock, service, _ = _service()
    adapter = OpenMeteo(1, now=clock.now, monotonic=clock.monotonic, fetch=service)
    adapter.get([KLAUSEN], *TODAY)
    _until(clock, adapter, 12)
    service.runs["ch1"] = (9, 12, 33)
    _until(clock, adapter, 16)
    one = adapter.get([KLAUSEN], *TODAY)[KLAUSEN]  # No calls are left.
    assert (service.calls, one.fetched, one.checked) == (1, at(10), at(12))


def test_qr18_between_two_runs_nothing_is_known_to_be_the_newest() -> None:
    clock, service, adapter = _service()
    adapter.get([KLAUSEN], *TODAY)
    service.ensembles["ch1"] = service.runs["ch1"]
    service.runs["ch1"] = (9, 10, 33)  # The chance of rain is still from the run before.
    _until(clock, adapter, 11)
    one = adapter.get([KLAUSEN], *TODAY)[KLAUSEN]
    assert (service.calls, one.checked) == (1, at(10))
    service.ensembles["ch1"] = (9, 11, 33)
    _until(clock, adapter, 11.5)
    adapter.get([KLAUSEN], *TODAY)
    assert service.calls == 2


def test_qr18_a_new_run_of_the_first_model_does_not_hide_one_of_the_second() -> None:
    clock, service, adapter = _service()
    hours = (at(10), at(37))  # The answer of 10:00 has them from both models.
    adapter.get([KLAUSEN], *hours)
    service.runs["ch2"] = (12, 13, 120)
    _until(clock, adapter, 13)
    service.runs["ch1"] = (9, 15, 33)
    clock.advance(2 * 3600)
    adapter.refresh_status()
    adapter._paused_until = math.inf
    assert adapter.get([KLAUSEN], *hours)[KLAUSEN].checked < at(13)


def test_qr9_c11_one_failed_status_changes_nothing() -> None:
    clock, service, adapter = _service()
    adapter.get([KLAUSEN], *LATER)
    service.runs["ch1"] = (9, 10.5, 33)
    _until(clock, adapter, 14)
    service.status = OSError("down")
    adapter.refresh_status()
    assert adapter.get([KLAUSEN], *LATER)[KLAUSEN].checked == at(14)
    assert service.calls == 1
    # A run that is known to be newer stays known.
    service.status = None
    service.runs["ch2"] = (12, 14, 120)
    adapter.refresh_status()
    service.status = OSError("down")
    _until(clock, adapter, 14.5)
    adapter.get([KLAUSEN], *LATER)
    assert service.calls == 2


@pytest.mark.parametrize(
    ("status", "words"),
    [
        ({"last_run_initialisation_time": int(at(-3).timestamp())}, "the newest run is too old"),
        ({"last_run_initialisation_time": int(at(20).timestamp())}, "invalid response"),
        ({"last_run_initialisation_time": None}, "invalid response"),
    ],
)
def test_qr9_the_log_tells_an_old_run_from_a_wrong_answer(
    status: Any, words: str, caplog: pytest.LogCaptureFixture
) -> None:
    _, service, adapter = _service()
    service.status = status
    adapter.refresh_status()
    assert [one.getMessage() for one in caplog.records] == [f"Open-Meteo status failed: {words}"]


def test_qr11_a_failing_status_is_logged_once_and_without_the_address(
    caplog: pytest.LogCaptureFixture,
) -> None:
    _, service, adapter = _service()
    service.status = OSError("https://api.open-meteo.com")
    with caplog.at_level(logging.WARNING):
        adapter.refresh_status()
        adapter.refresh_status()
    assert [one.getMessage() for one in caplog.records] == [
        "Open-Meteo status failed: network error"
    ]
