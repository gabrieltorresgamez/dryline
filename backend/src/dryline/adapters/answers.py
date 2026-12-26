"""What the adapters for outside services share: limits for answers, and errors without details.

An address or an error text can contain a place or a token, so only the kind is named (QR11).
"""

import email.utils
import http.client
import math
import time
import urllib.error
from collections.abc import Callable
from datetime import UTC, datetime

_CHUNK_SIZE = 64 * 1024


class ResponseTooLargeError(Exception):
    pass


class InvalidResponseError(Exception):
    pass


def read_limited(resp: http.client.HTTPResponse, max_bytes: int, deadline: float) -> bytes:
    buf = bytearray()
    while chunk := resp.read1(_CHUNK_SIZE):
        buf.extend(chunk)
        if len(buf) > max_bytes:
            raise ResponseTooLargeError
        if time.monotonic() > deadline:
            raise TimeoutError
    return bytes(buf)


def parse_retry_after(exc: urllib.error.HTTPError, now: Callable[[], datetime]) -> float | None:
    header = exc.headers.get("Retry-After") if exc.headers is not None else None
    if not header:
        return None
    text = header.strip()
    try:
        seconds = float(text)
    except ValueError:
        try:
            when = email.utils.parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        seconds = (when - now()).total_seconds()
    return seconds if math.isfinite(seconds) else None


def error_kind(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, urllib.error.URLError):
        return "timeout" if isinstance(exc.reason, TimeoutError) else "network error"
    if isinstance(exc, ResponseTooLargeError):
        return "response too large"
    if isinstance(exc, InvalidResponseError):
        return "invalid response"
    if isinstance(exc, (OSError, http.client.HTTPException)):
        return "network error"
    return "unexpected error"
