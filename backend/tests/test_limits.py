import asyncio
import re
from ipaddress import ip_network
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send
from test_web import RIDE, FakeRouter, an_app, until_ready

from dryline import limits
from dryline.limits import RateLimit, client_address
from dryline.web import create_app

PROXY = [ip_network("10.0.0.0/8")]


def test_qr14_an_address_gets_its_requests_back_steadily() -> None:
    now = 100.0
    limit = RateLimit(6, lambda: now)
    assert [limit.wait_seconds("a") for _ in range(6)] == [0] * 6
    assert limit.wait_seconds("a") == pytest.approx(10)
    assert limit.wait_seconds("b") == 0
    now += 10.1
    assert limit.wait_seconds("a") == 0
    assert limit.wait_seconds("a") > 0


def test_qr11_addresses_are_forgotten(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 100.0
    limit = RateLimit(6, lambda: now)
    limit.wait_seconds("a")
    now += 60
    limit.wait_seconds("b")
    assert list(limit._full_at) == ["b"]
    monkeypatch.setattr(limits, "MAX_ADDRESSES", 3)
    for i in range(10):
        limit.wait_seconds(str(i))
    assert len(limit._full_at) <= 4


def test_qr11_the_last_address_is_forgotten_without_another_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(limits, "CLEAN_SECONDS", 0.05)
    limit = RateLimit(6000)  # Each request is given back after 10 ms.

    async def app(*_: object) -> None: ...

    async def once() -> None:
        guard = limits.LimitRequests(app, limit, ())
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/",
            "headers": [],
            "client": ("192.0.2.1", 1),
        }

        async def receive() -> dict[str, object]:
            return {"type": "http.request", "body": b""}

        async def send(_: object) -> None: ...

        await guard(scope, receive, send)
        assert limit._full_at
        await asyncio.sleep(0.2)
        assert not limit._full_at

    asyncio.run(once())


def test_c6_zero_turns_the_limit_off() -> None:
    limit = RateLimit(0)
    assert {limit.wait_seconds("a") for _ in range(1000)} == {0}


@pytest.mark.parametrize(
    ("peer", "forwarded", "expected"),
    [
        ("203.0.113.5", "198.51.100.1", "203.0.113.5"),  # Not a proxy, so it may lie.
        ("10.0.0.1", "198.51.100.1", "198.51.100.1"),
        ("10.0.0.1", "1.1.1.1, 198.51.100.1", "198.51.100.1"),  # The first is made up.
        ("10.0.0.1", "198.51.100.1, 10.0.0.2", "198.51.100.1"),
        ("10.0.0.1", None, "10.0.0.1"),
        ("10.0.0.1", "nonsense", "10.0.0.1"),
        ("::ffff:10.0.0.1", "198.51.100.1", "198.51.100.1"),
        ("2001:db8:1:2:3::4", None, "2001:db8:1:2::/64"),
    ],
)
def test_qr14_only_a_trusted_proxy_names_the_address(
    peer: str, forwarded: str | None, expected: str
) -> None:
    assert client_address(peer, forwarded, PROXY) == expected


def test_qr14_too_many_requests_get_a_clear_message(tmp_path: Path) -> None:
    with TestClient(an_app(tmp_path, FakeRouter, requests_per_minute=2)) as client:
        until_ready(client)
        answers = [client.post("/api/suggestions", json=RIDE) for _ in range(3)]
        assert [answer.status_code for answer in answers] == [200, 200, 429]
        assert "Too many requests" in answers[2].json()["detail"]
        assert int(answers[2].headers["Retry-After"]) in range(1, 31)
        assert client.get("/api/health").status_code == 200


def test_qr14_the_rain_forecast_counts_too_but_does_not_wait_for_searches() -> None:
    answered: list[int] = []
    release = asyncio.Event()

    async def app(scope: Scope, _receive: Receive, _send: Send) -> None:
        if scope["method"] == "POST":
            await release.wait()
        else:
            answered.append(200)

    async def receive() -> Message:
        return {"type": "http.request", "body": b""}

    async def send(message: Message) -> None:
        if message["type"] == "http.response.start":
            answered.append(message["status"])

    async def many() -> None:
        guard = limits.LimitRequests(app, RateLimit(4), ())

        def ask(method: str, path: str) -> asyncio.Task[None]:
            scope = {"type": "http", "method": method, "path": path, "headers": []}
            return asyncio.ensure_future(guard(scope, receive, send))

        searches = [ask("POST", "/api/generated") for _ in range(2)]
        await asyncio.sleep(0.01)
        for _ in range(3):
            await asyncio.wait_for(ask("GET", limits.RAIN_PATH), 1)
        assert answered == [200, 200, 429]
        await asyncio.wait_for(ask("GET", "/api/health"), 1)
        assert answered[3:] == [200]
        release.set()
        await asyncio.gather(*searches)

    asyncio.run(many())


def test_qr14_a_large_request_is_refused(tmp_path: Path) -> None:
    def never() -> None:
        raise AssertionError

    with TestClient(create_app(tmp_path, never)) as client:  # type: ignore[arg-type]
        whole = client.post("/api/suggestions", content=b"x" * 20_001)
        parts = client.post("/api/suggestions", content=(b"x" * 5_000 for _ in range(5)))
        assert [whole.status_code, parts.status_code] == [413, 413]


def test_qr14_one_address_can_not_keep_everybody_waiting() -> None:
    """Two of its requests run, the others wait, and another address gets its answer."""
    running: list[str] = []
    release = asyncio.Event()

    async def app(scope: Scope, _receive: Receive, _send: Send) -> None:
        running.append(scope["client"][0])
        if scope["client"][0] == "192.0.2.1":
            await release.wait()

    async def receive() -> Message:
        return {"type": "http.request", "body": b""}

    async def send(_: Message) -> None: ...

    async def many() -> None:
        limit = RateLimit(60)
        guard = limits.LimitRequests(app, limit, ())

        def ask(address: str) -> asyncio.Task[None]:
            scope = {"type": "http", "method": "POST", "path": "/", "headers": []}
            return asyncio.ensure_future(guard(scope | {"client": (address, 1)}, receive, send))

        greedy = [ask("192.0.2.1") for _ in range(10)]
        await asyncio.sleep(0.01)
        assert running == ["192.0.2.1"] * limits.MOST_AT_ONCE
        await asyncio.wait_for(ask("192.0.2.2"), 1)
        release.set()
        await asyncio.wait_for(asyncio.gather(*greedy), 1)
        assert running.count("192.0.2.1") == 10
        greedy.clear()
        await asyncio.sleep(0)
        assert not limit._running  # QR11

    asyncio.run(many())


def test_qr14_slow_uploads_do_not_hold_up_others_with_the_same_address() -> None:
    answered = 0

    async def app(_scope: Scope, _receive: Receive, _send: Send) -> None:
        nonlocal answered
        answered += 1

    async def stalled() -> Message:
        await asyncio.sleep(60)
        raise AssertionError

    async def receive() -> Message:
        return {"type": "http.request", "body": b""}

    async def send(_: Message) -> None: ...

    async def many() -> None:
        guard = limits.LimitRequests(app, RateLimit(60), ())
        scope = {"type": "http", "method": "POST", "path": "/", "headers": []}
        slow = [asyncio.ensure_future(guard(dict(scope), stalled, send)) for _ in range(10)]
        await asyncio.sleep(0.01)
        await asyncio.wait_for(guard(dict(scope), receive, send), 1)
        assert answered == 1
        for task in slow:
            task.cancel()

    asyncio.run(many())


def test_c10_only_files_that_never_change_are_kept(tmp_path: Path) -> None:
    """Otherwise an old page looks for files that an update has removed."""
    (tmp_path / "assets").mkdir()
    for name in ("index.html", "sw.js", "assets/index-abc.js"):
        (tmp_path / name).write_text("x")
    escaping = ("/assets/../index.html",)
    with TestClient(create_app(tmp_path, FakeRouter)) as client:  # type: ignore[arg-type]
        kept = {
            path: client.get(f"http://testserver{path}").headers["Cache-Control"]
            for path in ("/", "/sw.js", "/assets/index-abc.js", "/assets/gone.js", *escaping)
        }
        page = client.get("/")
    assert "immutable" in kept.pop("/assets/index-abc.js")
    assert set(kept.values()) == {"no-cache"}
    assert page.headers["X-Content-Type-Options"] == "nosniff"
    permissions = page.headers["Permissions-Policy"].split(", ")
    assert {"geolocation=(self)", "camera=()", "microphone=()"} <= set(permissions)
    # Copying and sending a link must stay possible.
    assert not {"clipboard-write=()", "web-share=()"} & set(permissions)


def test_qr12_the_page_contacts_only_the_server_and_swisstopo(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("x")
    with TestClient(create_app(tmp_path, FakeRouter)) as client:  # type: ignore[arg-type]
        headers = client.get("/").headers
    assert headers["Referrer-Policy"] == "no-referrer"
    policy = dict(rule.split(" ", 1) for rule in headers["Content-Security-Policy"].split("; "))
    assert policy["default-src"] == "'self'"  # So for scripts and styles too
    assert policy["form-action"] == "'self'"  # This and the next two have no default.
    assert policy["base-uri"] == policy["frame-ancestors"] == "'none'"
    assert policy["object-src"] == "'none'"
    assert not {"script-src", "style-src", "worker-src"} & policy.keys()
    for source in " ".join(policy.values()).split():
        assert source in ("'self'", "'none'", "data:") or re.fullmatch(
            r"https://(api3|wms|vectortiles[0-4]?)\.geo\.admin\.ch", source
        )
