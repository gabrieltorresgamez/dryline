"""Open-Meteo forecast adapter with cache and call limits (FR13, QR9, QR11, QR12, C7, C11)."""

from __future__ import annotations

import json
import logging
import math
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from dryline.adapters.answers import (
    InvalidResponseError,
    ResponseTooLargeError,
    error_kind,
    parse_retry_after,
    read_limited,
)
from dryline.core.weather import Cell, Forecast, Hour, Wind, centre_of, strongest

logger = logging.getLogger(__name__)

ENDPOINT = "https://api.open-meteo.com/v1/forecast"
USER_AGENT = "Dryline"
DEFAULT_CALLS_PER_DAY = 9_000
MAX_CALLS_PER_DAY = 10_000
BUSIEST_HOUR = 6  # One hour gets a sixth of the day, so a rush can't use up the whole day.
FREE_CALLS_PER_MINUTE = 600
MAX_BATCH_SIZE = 100
MAX_CONCURRENT_REQUESTS = 4
HOUR = timedelta(hours=1)
FRESH_AGE = 2 * HOUR  # Since it was last known to be the newest. After 3 h it is old (QR18).
MAX_CACHE_AGE_S = 86400.0
FAILURE_PAUSE_S = 60.0
MAX_PAUSE_S = 3600.0
DEFAULT_WAIT_TIMEOUT_S = 2.0
DEFAULT_HTTP_TIMEOUT_S = 10.0
MAX_DOWNLOAD_S = 30.0
DEFAULT_MAX_CACHE_ENTRIES = 5_000
MAX_RESPONSE_BYTES = 20 * 1024 * 1024

STATUS_URL = "https://api.open-meteo.com/data/{}/static/meta.json"  # Doesn't count as a call
STATUS_INTERVAL_S = 600.0
MODELS = ("meteoswiss_icon_ch1", "meteoswiss_icon_ch2")  # The next 33 h, and up to 5 days
SETTLING = timedelta(minutes=10)  # Until all servers of Open-Meteo have a new run
OLD_RUN = timedelta(hours=12)  # Normally, the next one is there after at most 9 hours.
# The last 3 hours of the first model are mixed with the second one, and a cached answer can be from
# the run before, which ended 3 hours earlier.
BLENDED = 6 * HOUR

_HOURLY_FIELDS = (
    "time",
    "precipitation",
    "precipitation_probability",
    "temperature_2m",
    "wind_gusts_10m",
    "weather_code",
)
# Without these, a forecast is still good, so they may be missing.
_WIND_FIELDS = ("wind_speed_10m", "wind_direction_10m")
_SUN_FIELD = "sunshine_duration"  # Seconds in the preceding hour
_THUNDERSTORM_CODES = frozenset({95, 96, 97, 99})

type FetchFn = Callable[[str, float], bytes]


@dataclass(slots=True)
class _CacheEntry:
    forecast: Forecast
    fetched_mono: float
    checked: list[datetime]  # For each model, when its run was last known to be the newest


@dataclass(frozen=True, slots=True)
class _Newest:
    """The newest run of a model."""

    ready: datetime  # Every answer from then on contains it.
    end: datetime  # It knows nothing from then on.
    seen: datetime


def _build_url(cells: Sequence[Cell]) -> str:
    points = [centre_of(cell) for cell in cells]
    lats = ",".join(str(p.lat) for p in points)
    lons = ",".join(str(p.lon) for p in points)
    return (
        f"{ENDPOINT}?latitude={lats}&longitude={lons}"
        f"&hourly={','.join((*_HOURLY_FIELDS[1:], *_WIND_FIELDS, _SUN_FIELD))}"
        "&models=meteoswiss_icon_seamless&forecast_days=6&past_days=1"
        "&timeformat=unixtime&timezone=UTC&wind_speed_unit=kmh"
    )


def _http_fetch(url: str, timeout: float, *, max_bytes: int = MAX_RESPONSE_BYTES) -> bytes:
    # The timeout only covers each read. A server that sends a byte now and then needs this too.
    deadline = time.monotonic() + MAX_DOWNLOAD_S
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return read_limited(resp, max_bytes, deadline)


def _finite_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:  # An integer of hundreds of digits
        return None
    return number if math.isfinite(number) else None


def _parse_thunderstorm(value: Any) -> bool | None:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 99:
        return None
    return value in _THUNDERSTORM_CODES


def _parse_winds(hourly: dict[str, Any], count: int) -> list[Wind | None]:
    speeds, directions = (hourly.get(field) for field in _WIND_FIELDS)
    if not isinstance(speeds, list) or not isinstance(directions, list):
        return [None] * count
    if len(speeds) != count or len(directions) != count:
        return [None] * count
    winds: list[Wind | None] = []
    for i in range(count):
        speed, direction = _finite_float(speeds[i]), _finite_float(directions[i])
        if speed is None or direction is None or speed < 0.0 or not 0.0 <= direction <= 360.0:
            winds.append(None)
        else:
            winds.append(Wind(speed, direction))
    return winds


def _parse_sunshine(hourly: dict[str, Any], count: int) -> list[float | None]:
    seconds = hourly.get(_SUN_FIELD)
    if not isinstance(seconds, list) or len(seconds) != count:
        return [None] * count
    known = [_finite_float(value) for value in seconds]
    return [
        value / 3600 if value is not None and 0.0 <= value <= 3600.0 else None for value in known
    ]


def _parse_location(item: Any, fetched: datetime) -> Forecast | None:
    if not isinstance(item, dict):
        return None
    elevation = _finite_float(item.get("elevation"))
    hourly = item.get("hourly")
    if elevation is None or not isinstance(hourly, dict):
        return None

    lists: list[list[Any]] = []
    for field in _HOURLY_FIELDS:
        col = hourly.get(field)
        if not isinstance(col, list):
            return None
        lists.append(col)

    times, rains, probs, temps, gusts, codes = lists
    n = len(times)
    if n == 0 or any(len(col) != n for col in lists[1:]):
        return None

    winds = _parse_winds(hourly, n)
    sunshine = _parse_sunshine(hourly, n)
    hours: dict[datetime, Hour] = {}
    for i in range(n):
        ts = times[i]
        if isinstance(ts, bool) or not isinstance(ts, int):
            return None
        try:
            # Precipitation, probability, gusts, weather_code, and sunshine cover the hour
            # before, so time T belongs to the hour starting at T - 1 h. temperature_2m is for the
            # moment T, so the hour gets the colder of its two ends, or an ice warning could be
            # missed. The wind is for the moment T too, so the hour gets the stronger end.
            hour_start = datetime.fromtimestamp(ts - 3600, tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None

        rain = _finite_float(rains[i])
        if rain is not None and rain < 0.0:
            rain = None

        prob = _finite_float(probs[i])
        if prob is not None and not 0.0 <= prob <= 100.0:
            prob = None

        gust = _finite_float(gusts[i])
        if gust is not None and gust < 0.0:
            gust = None

        ends = [_finite_float(temps[i])]
        ends.append(_finite_float(temps[i - 1]) if i and times[i - 1] == ts - 3600 else None)
        known = [end for end in ends if end is not None]
        blowing = [winds[i], winds[i - 1] if i and times[i - 1] == ts - 3600 else None]

        hours[hour_start] = Hour(
            rain=rain,
            rain_probability=prob,
            temperature=min(known) if len(known) == 2 else None,
            gusts=gust,
            thunderstorm=_parse_thunderstorm(codes[i]),
            wind=strongest(blowing),
            sunshine=sunshine[i],
        )

    return Forecast(height=elevation, fetched=fetched, checked=fetched, hours=hours)


def _parse_response(raw: bytes, cells: Sequence[Cell], fetched: datetime) -> dict[Cell, Forecast]:
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ResponseTooLargeError
    try:
        data = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise InvalidResponseError from exc

    if isinstance(data, dict) and data.get("error") is True:
        raise InvalidResponseError

    if len(cells) == 1 and isinstance(data, dict):
        items: list[Any] = [data]
    elif isinstance(data, list) and len(data) == len(cells):
        items = data
    else:
        raise InvalidResponseError

    parsed: dict[Cell, Forecast] = {}
    for cell, item in zip(cells, items, strict=True):
        forecast = _parse_location(item, fetched)
        if forecast is not None:
            parsed[cell] = forecast
    if not parsed:  # So that a changed format pauses the calls, too.
        raise InvalidResponseError
    return parsed


class OldRunError(Exception):
    """There should have been a newer run long ago."""


def _parse_status(raw: bytes, now: datetime) -> tuple[datetime, datetime, datetime]:
    """When the newest run started, when it was available, and when it ends."""
    data = json.loads(raw)
    fields = ("last_run_initialisation_time", "last_run_availability_time", "data_end_time")
    values = [data[field] for field in fields]
    if any(type(value) is not int for value in values):
        raise InvalidResponseError
    start, available, end = (datetime.fromtimestamp(value, UTC) for value in values)
    if start < now - OLD_RUN:
        raise OldRunError
    if not start <= available <= now < end:
        raise InvalidResponseError
    return start, available, end


class OpenMeteo:
    """Forecasts adapter backed by Open-Meteo's MeteoSwiss ICON seamless model."""

    def __init__(
        self,
        calls_per_day: int = DEFAULT_CALLS_PER_DAY,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        monotonic: Callable[[], float] = time.monotonic,
        fetch: FetchFn | None = None,
        wait_timeout: float = DEFAULT_WAIT_TIMEOUT_S,
        http_timeout: float = DEFAULT_HTTP_TIMEOUT_S,
        max_cache_entries: int = DEFAULT_MAX_CACHE_ENTRIES,
    ) -> None:
        if not 0 <= calls_per_day <= MAX_CALLS_PER_DAY:
            raise ValueError(f"calls_per_day must be between 0 and {MAX_CALLS_PER_DAY}")
        self._day_limit = calls_per_day
        if calls_per_day == 0:
            self._hour_limit = 0
            self._minute_limit = 0
        else:
            self._hour_limit = max(1, calls_per_day // BUSIEST_HOUR)
            self._minute_limit = max(
                1, (calls_per_day * FREE_CALLS_PER_MINUTE) // MAX_CALLS_PER_DAY
            )
        self._now = now
        self._monotonic = monotonic
        self._fetch: FetchFn = _http_fetch if fetch is None else fetch
        self._wait_timeout = wait_timeout
        self._http_timeout = http_timeout
        self._max_cache_entries = max_cache_entries

        self._lock = threading.Lock()
        self._cache: dict[Cell, _CacheEntry] = {}
        self._in_flight: dict[Cell, threading.Event] = {}
        self._active_requests = 0
        self._calls: deque[tuple[float, int]] = deque()
        self._paused_until = -math.inf
        self._newest: list[_Newest | None] = [None for _ in MODELS]  # None: not known
        self._is_status_down = False

    def run(self, stop: threading.Event) -> None:
        """Looks for new runs repeatedly until stop is set."""
        while not stop.is_set():
            self.refresh_status()
            stop.wait(STATUS_INTERVAL_S)

    def refresh_status(self) -> None:
        """Without a status, a forecast is used for two hours (QR9)."""
        problem = None
        for number, model in enumerate(MODELS):
            now = self._now()
            newest: _Newest | None = None
            try:
                # The chance of rain comes from the second one, some minutes later.
                starts, available, ends = zip(
                    *(
                        _parse_status(self._fetch(STATUS_URL.format(name), self._http_timeout), now)
                        for name in (model, f"{model}_ensemble")
                    ),
                    strict=True,
                )
                if starts[0] == starts[1]:  # Between two runs, nothing is known to be the newest.
                    newest = _Newest(max(available) + SETTLING, min(ends), now)
            except urllib.error.HTTPError as exc:
                problem = f"HTTP {exc.code}"
            except OldRunError:
                problem = "the newest run is too old"
            except Exception as exc:
                problem = error_kind(exc)
            with self._lock:
                before = self._newest[number]
                if newest or (before and now - before.seen >= FRESH_AGE):
                    self._newest[number] = newest
                for entry in self._cache.values():
                    if newest and newest.ready <= entry.forecast.fetched:
                        entry.checked[number] = max(entry.checked[number], now)
        if problem and not self._is_status_down:
            logger.warning("Open-Meteo status failed: %s", problem)
        self._is_status_down = problem is not None

    def _needed_locked(self, first: datetime | None, last: datetime | None) -> list[int]:
        """The models that the hours from first to last come from."""
        newest = self._newest[0]
        if first is None or last is None or newest is None:
            return [0, 1]
        needed = [0] if first < newest.end else []
        return [*needed, 1] if last + HOUR >= newest.end - BLENDED else needed

    def _is_fresh_locked(self, entry: _CacheEntry, needed: Sequence[int]) -> bool:
        now = self._now()
        return all(
            now - entry.checked[number] < FRESH_AGE
            and not ((one := self._newest[number]) and entry.forecast.fetched < one.ready <= now)
            for number in needed
        )

    def get(
        self,
        cells: Collection[Cell],
        first: datetime | None = None,
        last: datetime | None = None,
    ) -> dict[Cell, Forecast]:
        if self._day_limit == 0 or not cells:
            return {}

        unique_cells = list(dict.fromkeys(cells))
        deadline = self._monotonic() + self._wait_timeout
        stale: dict[Cell, _CacheEntry] = {}

        while True:
            batches_to_start: list[tuple[list[Cell], threading.Event]] = []
            wait_events: list[threading.Event] = []
            has_leftover = False

            with self._lock:
                now_mono = self._monotonic()
                need_fetch: list[Cell] = []
                needed = self._needed_locked(first, last)

                for cell in unique_cells:
                    entry = self._cache.get(cell)
                    if entry is not None:
                        age = now_mono - entry.fetched_mono
                        if age >= MAX_CACHE_AGE_S:
                            del self._cache[cell]
                        elif self._is_fresh_locked(entry, needed):
                            continue
                        else:
                            stale.setdefault(cell, entry)

                    inflight = self._in_flight.get(cell)
                    if inflight is not None:
                        wait_events.append(inflight)
                    else:
                        need_fetch.append(cell)

                if need_fetch and now_mono >= self._paused_until:
                    free_slots = MAX_CONCURRENT_REQUESTS - self._active_requests
                    if free_slots > 0:
                        capacity = free_slots * MAX_BATCH_SIZE
                        wanted = min(len(need_fetch), capacity)
                        granted = self._reserve_budget_locked(now_mono, wanted)
                        has_leftover = len(need_fetch) > capacity and granted == capacity
                        to_fetch = need_fetch[:granted]
                        for start in range(0, len(to_fetch), MAX_BATCH_SIZE):
                            batch = to_fetch[start : start + MAX_BATCH_SIZE]
                            event = threading.Event()
                            for cell in batch:
                                self._in_flight[cell] = event
                            self._active_requests += 1
                            batches_to_start.append((batch, event))
                            wait_events.append(event)

            for batch, event in batches_to_start:
                thread = threading.Thread(target=self._run_batch, args=(batch, event), daemon=True)
                try:
                    thread.start()
                except RuntimeError:  # No more threads. The next request tries again.
                    self._finish(batch, event)
                    self._record_failure("no free thread", None)

            if not wait_events:
                break

            unique_events = list(dict.fromkeys(wait_events))
            timed_out = False
            for event in unique_events:
                remaining = deadline - self._monotonic()
                if remaining <= 0 or not event.wait(timeout=remaining):
                    timed_out = True
                    break

            if timed_out or not has_leftover or not batches_to_start:
                break

        result: dict[Cell, Forecast] = {}
        with self._lock:
            now_mono = self._monotonic()
            for cell in unique_cells:
                entry = self._cache.get(cell)
                if entry is None or now_mono - entry.fetched_mono >= MAX_CACHE_AGE_S:
                    entry = stale.get(cell)
                if entry is not None:
                    checked = min(entry.checked[number] for number in needed)
                    result[cell] = replace(entry.forecast, checked=checked)
        return result

    def _reserve_budget_locked(self, now_mono: float, wanted: int) -> int:
        while self._calls and now_mono - self._calls[0][0] >= MAX_CACHE_AGE_S:
            self._calls.popleft()
        used_day = 0
        used_hour = 0
        used_min = 0
        for ts, count in self._calls:
            age = now_mono - ts
            used_day += count
            if age < 3600.0:
                used_hour += count
            if age < 60.0:
                used_min += count
        available = min(
            self._day_limit - used_day,
            self._hour_limit - used_hour,
            self._minute_limit - used_min,
        )
        granted = min(wanted, max(0, available))
        if granted > 0:
            self._calls.append((now_mono, granted))
        return granted

    def _store_locked(self, parsed: dict[Cell, Forecast], fetched_mono: float) -> None:
        for cell, forecast in parsed.items():
            self._cache.pop(cell, None)
            checked = [forecast.fetched for _ in MODELS]
            self._cache[cell] = _CacheEntry(forecast, fetched_mono, checked)
        while len(self._cache) > self._max_cache_entries:
            self._cache.pop(next(iter(self._cache)))

    def _record_failure(self, kind: str, retry_after: float | None) -> None:
        delay = FAILURE_PAUSE_S
        if retry_after is not None:
            delay = min(MAX_PAUSE_S, max(FAILURE_PAUSE_S, retry_after))
        should_log = False
        with self._lock:
            now_mono = self._monotonic()
            if now_mono >= self._paused_until:
                should_log = True
            self._paused_until = max(self._paused_until, now_mono + delay)
        if should_log:
            # Never log URL, coordinates, or exception text (QR11, QR12).
            logger.warning("Open-Meteo forecast failed: %s", kind)

    def _run_batch(self, batch: list[Cell], event: threading.Event) -> None:
        try:
            asked = self._now()  # Before the answer, because a new run can come in between.
            raw = self._fetch(_build_url(batch), self._http_timeout)
            parsed = _parse_response(raw, batch, asked)
        except urllib.error.HTTPError as exc:
            retry_after = parse_retry_after(exc, self._now) if exc.code == 429 else None
            self._record_failure(f"HTTP {exc.code}", retry_after)
        except Exception as exc:
            self._record_failure(error_kind(exc), None)
        else:
            fetched_mono = self._monotonic()
            with self._lock:
                self._store_locked(parsed, fetched_mono)
        finally:
            self._finish(batch, event)

    def _finish(self, batch: list[Cell], event: threading.Event) -> None:
        with self._lock:
            for cell in batch:
                if self._in_flight.get(cell) is event:
                    del self._in_flight[cell]
            self._active_requests -= 1
        event.set()
