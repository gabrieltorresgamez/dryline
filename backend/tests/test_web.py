import threading
import time
from collections.abc import Sequence
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dryline.core.routing import Leg, NoRouteError, Point, Router
from dryline.logs import set_up_logs
from dryline.mappackage.load import ensure_package
from dryline.web import create_app

STOPS = {"stops": [{"lon": 8.5402, "lat": 47.3782}, {"lon": 8.8554, "lat": 46.8681}]}


class FakeRouter:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    def route(self, stops: Sequence[Point]) -> tuple[Leg, ...]:
        if self.error:
            raise self.error
        return (Leg(1000.0, 60.0, tuple(stops)),)


def until_ready(client: TestClient) -> None:
    for _ in range(200):
        if client.get("/api/ready").status_code == 200:
            return
        time.sleep(0.01)
    raise AssertionError("never ready")


def test_qr24_health_answers_before_the_map_is_loaded(tmp_path: Path) -> None:
    loaded = threading.Event()

    def load() -> Router:
        loaded.wait(5)
        return FakeRouter()

    with TestClient(create_app(tmp_path, load)) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/ready").status_code == 503
        assert client.post("/api/route", json=STOPS).status_code == 503
        loaded.set()
        until_ready(client)
        assert client.post("/api/route", json=STOPS).status_code == 200


def test_qr24_a_failed_load_is_tried_again(tmp_path: Path) -> None:
    attempts = iter([OSError("disk"), None])

    def load() -> Router:
        if error := next(attempts):
            raise error
        return FakeRouter()

    with TestClient(create_app(tmp_path, load, retry_seconds=0.01)) as client:
        until_ready(client)


def test_route_returns_each_leg(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path, FakeRouter)) as client:
        until_ready(client)
        answer = client.post("/api/route", json=STOPS).json()
    line = [[8.5402, 47.3782], [8.8554, 46.8681]]
    assert answer == {"legs": [{"metres": 1000.0, "seconds": 60.0, "line": line}]}


def test_places_without_a_road_get_a_clear_message(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path, lambda: FakeRouter(NoRouteError()))) as client:
        until_ready(client)
        answer = client.post("/api/route", json=STOPS)
    assert answer.status_code == 422
    assert answer.json() == {"detail": "No road connects these places."}


@pytest.mark.parametrize(
    "body", [{"stops": []}, {"stops": [{"lon": 8, "lat": 95}] * 2}, {"stops": "x"}, {}]
)
def test_wrong_route_requests_are_refused(tmp_path: Path, body: object) -> None:
    with TestClient(create_app(tmp_path, FakeRouter)) as client:
        assert client.post("/api/route", json=body).status_code == 422


def test_qr12_no_page_loads_scripts_from_elsewhere(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path, FakeRouter)) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404


def test_qr20_a_missing_package_tells_the_host_what_to_do(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    set_up_logs()
    with TestClient(create_app(tmp_path, lambda: ensure_package(tmp_path, None))) as client:  # type: ignore[arg-type, return-value]
        client.get("/api/health")
        time.sleep(0.05)
    assert "set MAP_PACKAGE_URL" in capsys.readouterr().out


def test_qr24_health_answers_while_many_routes_wait(tmp_path: Path) -> None:
    release = threading.Event()

    class SlowRouter:
        def route(self, stops: Sequence[Point]) -> tuple[Leg, ...]:
            release.wait(10)
            return (Leg(1.0, 1.0, tuple(stops)),)

    with TestClient(create_app(tmp_path, SlowRouter)) as client:
        until_ready(client)
        waiting = [
            threading.Thread(target=client.post, args=("/api/route",), kwargs={"json": STOPS})
            for _ in range(60)
        ]
        for thread in waiting:
            thread.start()
        time.sleep(0.2)
        start = time.monotonic()
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/ready").status_code == 200
        assert time.monotonic() - start < 1
        release.set()
        for thread in waiting:
            thread.join()


@pytest.mark.parametrize("number", ["NaN", "Infinity", "95.1234"])
def test_wrong_positions_are_refused_without_repeating_them(tmp_path: Path, number: str) -> None:
    body = f'{{"stops": [{{"lon": 8.5, "lat": {number}}}, {{"lon": 8.5, "lat": 47.3}}]}}'
    with TestClient(create_app(tmp_path, FakeRouter)) as client:
        answer = client.post("/api/route", content=body)
    assert answer.status_code == 422
    assert number not in answer.text
