"""Limits for the requests that cost work: their size, and how many one address may send (QR14)."""

import asyncio
import ipaddress
import math
import posixpath
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager, nullcontext
from weakref import WeakValueDictionary

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

type Network = ipaddress.IPv4Network | ipaddress.IPv6Network

MAX_BODY_BYTES = 20_000  # A list of 40 loops with 10 stops each has about 16,000.
MAX_TRACK_BYTES = 100_000  # For the points of a GPX file
MAX_ADDRESSES = 50_000
CLEAN_SECONDS = 60.0
MOST_AT_ONCE = 2  # Per address. More wait, because many riders can share one.
TRACK_PATH = "/api/tracks"
RAIN_PATH = "/api/rain-forecast"  # Large, and answered between all other requests
TOO_MANY = "Too many requests. Wait a minute and try again."
TOO_LARGE = "The request is too large."
# As the client of the requests that the entrance for chatbots makes inside the app. The question
# itself was already limited. Real clients are always IP addresses.
INSIDE = "chatbot"


class RateLimit:
    """Each address can save up one minute's worth of requests, and gets them back steadily.

    Addresses are only kept in memory, until their requests are all given back (QR11).
    """

    def __init__(self, per_minute: int, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._per_minute = per_minute
        self._monotonic = monotonic
        self._full_at: OrderedDict[str, float] = OrderedDict()  # The longest unused first.
        self._lock = threading.Lock()
        # An address leaves with its last request (QR11).
        self._running: WeakValueDictionary[str, asyncio.Semaphore] = WeakValueDictionary()

    def wait_seconds(self, address: str) -> float:
        """0 if the request may pass, otherwise the time until the next one may."""
        if self._per_minute == 0:
            return 0.0
        cost = 60.0 / self._per_minute
        with self._lock:
            now = self._monotonic()
            self._drop_old(now)
            full_at = max(self._full_at.get(address, now), now) + cost
            if full_at - now > 60.0 + 1e-6:
                return full_at - now - 60.0
            self._full_at[address] = full_at
            self._full_at.move_to_end(address)
            return 0.0

    def turn(self, address: str) -> AbstractAsyncContextManager[None]:
        """Waits until few enough requests of this address are running."""
        if self._per_minute == 0:
            return nullcontext()
        running = self._running.get(address)
        if running is None:
            self._running[address] = running = asyncio.Semaphore(MOST_AT_ONCE)
        return running

    def _drop_old(self, now: float) -> None:
        while self._full_at:
            oldest, full_at = next(iter(self._full_at.items()))
            if full_at > now and len(self._full_at) <= MAX_ADDRESSES:
                break
            del self._full_at[oldest]

    def forget(self) -> bool:
        """Drops the addresses that aren't needed any more. Whether some are left (QR11)."""
        with self._lock:
            self._drop_old(self._monotonic())
            return bool(self._full_at)


def client_address(peer: str, forwarded: str | None, trusted: Sequence[Network]) -> str:
    """The address to count. The header only counts if a trusted proxy sent it (C6).

    Each proxy adds the address it saw at the end, so the last one that isn't a proxy is the
    rider. Everything before it can be made up.
    """
    found = _parse(peer)
    for entry in reversed((forwarded or "").split(",")):
        if found is None or not any(found in network for network in trusted):
            break
        address = _parse(entry)
        if address is None:
            break
        found = address
    if found is None:
        return peer
    if found.version == 6:
        # One connection usually has a whole /64 of addresses.
        return str(ipaddress.ip_network((found, 64), strict=False))
    return str(found)


def _parse(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        address = ipaddress.ip_address(text.strip())
    except ValueError:
        return None
    return getattr(address, "ipv4_mapped", None) or address


class LimitRequests:
    """For POST and the rain forecast. Everything else costs almost nothing."""

    def __init__(self, app: ASGIApp, limit: RateLimit, trusted: Sequence[Network]) -> None:
        self._app = app
        self._limit = limit
        self._trusted = trusted
        self._is_cleaning = False

    def _clean_later(self) -> None:
        """Otherwise the last address would stay until somebody else comes."""

        def clean() -> None:
            self._is_cleaning = False
            if self._limit.forget():
                self._clean_later()

        if not self._is_cleaning:
            self._is_cleaning = True
            asyncio.get_running_loop().call_later(CLEAN_SECONDS, clean)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        is_rain = scope["type"] == "http" and scope["path"] == RAIN_PATH
        if not is_rain and (scope["type"] != "http" or scope["method"] != "POST"):
            await self._app(scope, receive, send)
            return
        peer = scope["client"][0] if scope.get("client") else ""
        if peer == INSIDE:
            await self._app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        forwarded = ",".join(headers.getlist("x-forwarded-for"))
        address = client_address(peer, forwarded, self._trusted)
        wait = self._limit.wait_seconds(address)
        self._clean_later()
        if wait:
            retry = {"Retry-After": str(math.ceil(wait))}
            await JSONResponse({"detail": TOO_MANY}, 429, retry)(scope, receive, send)
            return
        if is_rain:  # It needs no thread, so it doesn't wait for a search.
            await self._app(scope, receive, send)
            return

        # Read here, so that a body without a stated length can't grow without a limit either.
        body = bytearray()
        more = True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > (MAX_TRACK_BYTES if scope["path"] == TRACK_PATH else MAX_BODY_BYTES):
                await JSONResponse({"detail": TOO_LARGE}, 413)(scope, receive, send)
                return
        is_read = False

        async def replay() -> Message:
            nonlocal is_read
            if is_read:
                return await receive()
            is_read = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        # Otherwise one address could keep all threads busy, and nobody else would get an answer.
        # Only from here on, so that slow uploads don't hold up others with the same address.
        async with self._limit.turn(address):
            await self._app(scope, replay, send)


# The browser refuses to contact anyone else, even if a package is faulty (QR12).
# The description of the map names five more servers for its tiles, no. 0 to 4.
MAP = " ".join(f"https://vectortiles{number}.geo.admin.ch" for number in ("", *range(5)))
CONTENT_POLICY = "; ".join(
    (
        "default-src 'self'",
        f"connect-src 'self' data: https://api3.geo.admin.ch {MAP}",  # The map loads the rain so.
        "img-src 'self' data: https://wms.geo.admin.ch",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    )
)

# What a faulty package could otherwise ask the rider for. The app only uses the location (QR12).
UNUSED = (
    "accelerometer camera display-capture gyroscope hid magnetometer microphone midi"
    " payment serial usb"
)
PERMISSIONS = ", ".join(("geolocation=(self)", *(f"{feature}=()" for feature in UNUSED.split())))


class AnswerHeaders:
    """Which answers browsers may keep, whom the page may contact, what it may ask the rider for,
    and that no other site may show the app inside its own."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Content-Security-Policy"] = CONTENT_POLICY
                headers["Permissions-Policy"] = PERMISSIONS
                headers["Referrer-Policy"] = "no-referrer"
                # The names of these files change with their content. Everything else is asked for
                # again, or an old page could look for files that an update has removed.
                path = posixpath.normpath(scope["path"])
                is_lasting = path.startswith("/assets/") and message["status"] in (200, 304)
                lasting = "public, max-age=31536000, immutable"
                headers.setdefault("Cache-Control", lasting if is_lasting else "no-cache")
            await send(message)

        await self._app(scope, receive, with_headers)
