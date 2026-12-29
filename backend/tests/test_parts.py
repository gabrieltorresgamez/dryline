"""The first rides of a search arrive before the others (FR2, FR14, QR9)."""

import asyncio
import json
import threading
import time
import zlib
from collections.abc import Callable, Collection
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.types import Message
from test_web import (
    AREA,
    RIDE,
    TOMORROW,
    FakeContent,
    FakeRouter,
    Spotty,
    content,
    days_from,
    until_ready,
)
from test_web import post as answer_of

from dryline.core.closures import NoClosures
from dryline.core.generating import Shown
from dryline.core.planning import Ride
from dryline.core.routing import Roads, RoutingError
from dryline.core.weather import Cell, Forecast, Forecasts
from dryline.limits import MOST_AT_ONCE
from dryline.planner import USUAL_ROADS, Found, Planner
from dryline.web import GENERATED_AT_ONCE, create_app

BODY: dict[str, object] = RIDE | {"date": TOMORROW, "in_parts": True}


class Halves(Planner):
    """Has two of its three rides early. The last one is the best."""

    release = threading.Event()
    started = 0
    is_early = True
    problem: Exception | None = None

    def generate(
        self,
        ride: Ride,
        leave: datetime,
        roads: Roads = USUAL_ROADS,
        *,
        others_waiting: int = 0,
        shown: tuple[Shown, ...] = (),
        first: Callable[[Found], None] | None = None,
    ) -> Found:
        type(self).started += 1
        found = self.find(ride, leave)
        (one,) = found.suggestions.fitting
        rides = tuple(
            replace(one, loop=replace(one.loop, id=name), dead_end_metres=far)
            for name, far in (("a", 900.0), ("b", 600.0), ("c", 0.0))
        )
        if first and self.is_early:
            early = replace(found.suggestions, fitting=rides[:2])
            first(replace(found, suggestions=early, places=found.places * 2))
            assert self.release.wait(10)
        if self.problem:
            raise self.problem
        every = replace(found.suggestions, fitting=rides)
        return replace(found, suggestions=every, places=found.places * 3)


def an_app(
    web_dir: Path, kind: type[Halves], weather: Forecasts | None = None, **options: Any
) -> FastAPI:
    kind.release, kind.started = threading.Event(), 0
    return create_app(
        web_dir,
        lambda: kind(
            FakeRouter(),
            AREA,
            FakeContent(content()),
            weather or Spotty(),
            lambda _: 1.0,
            NoClosures(),
        ),
        **options,
    )


def parts_of(
    client: TestClient, body: dict[str, object], release: threading.Event | None = None
) -> list[Any]:
    """Compressed, like in a browser. The search only goes on once the first part has arrived.
    Without `release`, the rider leaves then.
    """
    unpack = zlib.decompressobj(16 + zlib.MAX_WBITS)
    parts: list[Any] = []
    asked = json.dumps(body).encode()
    messages: list[Message] = [{"type": "http.request", "body": asked, "more_body": False}]
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "scheme": "http",
        "method": "POST",
        "path": "/api/generated",
        "raw_path": b"/api/generated",
        "root_path": "",
        "query_string": b"",
        "headers": [(b"content-type", b"application/json"), (b"accept-encoding", b"gzip")],
        "client": ("192.0.2.1", 50000),
        "server": ("testserver", 80),
    }

    async def receive() -> Message:
        while not messages:
            await asyncio.sleep(0.01)
        return messages.pop()

    async def send(message: Message) -> None:
        if message["type"] == "http.response.body" and message["body"]:
            parts.extend(map(json.loads, unpack.decompress(message["body"]).splitlines()))
            if release:
                release.set()
            else:
                messages.append({"type": "http.disconnect"})

    until_ready(client)
    assert client.portal
    client.portal.call(client.app, scope, receive, send)
    return parts


def test_fr2_the_first_rides_arrive_before_the_search_is_over(tmp_path: Path) -> None:
    with TestClient(an_app(tmp_path, Halves)) as client:
        first, rest = parts_of(client, BODY | {"days": days_from(2)}, Halves.release)
    assert (first["has_more"], rest["has_more"]) == (True, False)
    # Each part is sorted, and the best ride of the second one still comes later (FR14).
    assert [one["id"] for one in first["loops"]] == ["b", "a"]
    assert [one["id"] for one in rest["loops"]] == ["c"]
    assert first["loops"][0]["forecast"]["outlook"] == "dry"
    # The days are those of all rides (FR56).
    assert first["best_days"] is None
    assert [one["date"] for one in rest["best_days"]] == days_from(2)


def test_qr9_the_first_rides_stay_if_the_others_fail(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    class Failing(Halves):
        problem = RoutingError()

    with TestClient(an_app(tmp_path, Failing)) as client:
        (first,) = parts_of(client, BODY, Failing.release)
    assert first["has_more"]  # So the page knows that something is missing.
    assert len(first["loops"]) == 2
    assert "the other rides of a search can't be shown" in caplog.text


def test_fr2_all_rides_come_together_if_none_is_early_or_nobody_asked(tmp_path: Path) -> None:
    class Complete(Halves):
        is_early = False

    for kind, more in ((Complete, {}), (Halves, {"in_parts": False})):
        answer = answer_of(an_app(tmp_path, kind), "/api/generated", BODY | more).json()
        assert [one["id"] for one in answer["loops"]] == ["c", "b", "a"]
        assert not answer["has_more"]


def test_qr9_the_first_rides_stay_if_the_search_fails_while_their_weather_loads(
    tmp_path: Path,
) -> None:
    class Failing(Halves):
        problem = RoutingError()

    class Slow(Spotty):
        def get(self, cells: Collection[Cell], *when: datetime | None) -> dict[Cell, Forecast]:
            Failing.release.set()
            time.sleep(0.3)
            return super().get(cells, *when)

    with TestClient(an_app(tmp_path, Failing, Slow())) as client:
        (first,) = parts_of(client, BODY, Failing.release)
    assert first["has_more"]
    assert len(first["loops"]) == 2


@pytest.mark.parametrize(("per_minute", "most"), [(0, GENERATED_AT_ONCE), (60, MOST_AT_ONCE)])
def test_qr3_qr14_a_search_counts_until_its_end_although_the_rider_left_after_the_first_rides(
    tmp_path: Path, per_minute: int, most: int
) -> None:
    """Otherwise more searches would run at once than the memory allows (QR26), or one address
    could take all places.
    """
    app = an_app(tmp_path, Halves, requests_per_minute=per_minute)
    with TestClient(app) as client, ThreadPoolExecutor() as riders:
        until_ready(client)
        try:
            asked = [riders.submit(parts_of, client, BODY) for _ in range(most + 1)]
            time.sleep(1)
            assert Halves.started == most
        finally:
            Halves.release.set()
        assert all(one.result(10) for one in asked)
        assert Halves.started == most + 1
