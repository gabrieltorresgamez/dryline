import threading
import time
from collections.abc import Callable, Sequence
from datetime import date
from itertools import pairwise
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response

from dryline.content import ContentError
from dryline.core.area import Area
from dryline.core.content import Content, Loop, Pass, PassStatus, Waypoint
from dryline.core.routing import Leg, NoRouteError, Point, Router, RoutingError
from dryline.logs import set_up_logs
from dryline.mappackage.load import ensure_package
from dryline.planner import Planner
from dryline.web import create_app

STOPS = {"stops": [{"lon": 8.5402, "lat": 47.3782}, {"lon": 8.8554, "lat": 46.8681}]}


class FakeRouter:
    def route(self, stops: Sequence[Point]) -> tuple[Leg, ...]:
        return tuple(Leg(1000.0, 60.0, pair) for pair in pairwise(stops))


class BlockedRouter(FakeRouter):
    """Knows the way around loops, but not from anywhere else."""

    def route(self, stops: Sequence[Point]) -> tuple[Leg, ...]:
        if len(stops) == 2:
            raise NoRouteError
        return super().route(stops)


AREA = Area.from_rings([[(8.0, 46.5), (9.5, 46.5), (9.5, 47.6), (8.0, 47.6), (8.0, 46.5)]])
RIDE: dict[str, object] = {
    "start": {"lon": 8.5402, "lat": 47.3782},
    "date": "2027-07-03",
    "leave": "09:00",
    "back": "17:00",
    "max_riding_minutes": 360,
}


def content(*, draft: bool = False, status: PassStatus | None = None) -> Content:
    corners = [Waypoint(str(i), Point(8.8 + i / 10, 47.0 + i % 2 / 10)) for i in range(3)]
    loop = Loop("test", "Test loop", "For tests.", draft, ("klausen",), tuple(corners))
    a_pass = Pass("klausen", "Klausen", Point(8.9, 47.0), status)
    return Content({"test": loop}, {"klausen": a_pass})


class FakeContent:
    """Each refresh moves on to the next content or error."""

    def __init__(self, first: Content, *later: Content | Exception) -> None:
        self.current = first
        self.next = iter(later)

    def refresh(self) -> bool:
        version = next(self.next, None)
        if isinstance(version, Exception):
            raise version
        if version is None:
            return False
        self.current = version
        return True


def an_app(
    web_dir: Path,
    load_router: Callable[[], Router],
    first: Content | None = None,
    *later: Content | Exception,
    show_drafts: bool = False,
    **options: float,
) -> FastAPI:
    def load() -> Planner:
        return Planner(
            load_router(), AREA, FakeContent(first or content(), *later), show_drafts=show_drafts
        )

    return create_app(web_dir, load, **options)  # type: ignore[arg-type]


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

    with TestClient(an_app(tmp_path, load)) as client:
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

    with TestClient(an_app(tmp_path, load, retry_seconds=0.01)) as client:
        until_ready(client)


def test_route_returns_each_leg(tmp_path: Path) -> None:
    with TestClient(an_app(tmp_path, FakeRouter)) as client:
        until_ready(client)
        answer = client.post("/api/route", json=STOPS).json()
    line = [[8.5402, 47.3782], [8.8554, 46.8681]]
    assert answer == {"legs": [{"metres": 1000.0, "seconds": 60.0, "line": line}]}


def test_places_without_a_road_get_a_clear_message(tmp_path: Path) -> None:
    with TestClient(an_app(tmp_path, BlockedRouter)) as client:
        until_ready(client)
        answer = client.post("/api/route", json=STOPS)
    assert answer.status_code == 422
    assert answer.json() == {"detail": "No road connects these places."}


@pytest.mark.parametrize(
    "body", [{"stops": []}, {"stops": [{"lon": 8, "lat": 95}] * 2}, {"stops": "x"}, {}]
)
def test_wrong_route_requests_are_refused(tmp_path: Path, body: object) -> None:
    with TestClient(an_app(tmp_path, FakeRouter)) as client:
        assert client.post("/api/route", json=body).status_code == 422


def test_qr12_no_page_loads_scripts_from_elsewhere(tmp_path: Path) -> None:
    with TestClient(an_app(tmp_path, FakeRouter)) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404


def test_qr20_a_missing_package_tells_the_host_what_to_do(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    set_up_logs()
    with TestClient(an_app(tmp_path, lambda: ensure_package(tmp_path, None))) as client:  # type: ignore[arg-type, return-value]
        client.get("/api/health")
        time.sleep(0.05)
    assert "set MAP_PACKAGE_URL" in capsys.readouterr().out


def test_qr24_health_answers_while_many_routes_wait(tmp_path: Path) -> None:
    release = threading.Event()

    class SlowRouter:
        def route(self, stops: Sequence[Point]) -> tuple[Leg, ...]:
            if len(stops) == 2:  # Not while the loops are calculated at the start.
                release.wait(10)
            return tuple(Leg(1.0, 1.0, pair) for pair in pairwise(stops))

    with TestClient(an_app(tmp_path, SlowRouter)) as client:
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
    with TestClient(an_app(tmp_path, FakeRouter)) as client:
        answer = client.post("/api/route", content=body)
    assert answer.status_code == 422
    assert number not in answer.text


def ask(app: FastAPI, **changes: object) -> Response:
    with TestClient(app) as client:
        until_ready(client)
        return client.post("/api/suggestions", json=RIDE | changes)


def test_fr3_suggests_a_loop_with_the_way_there_and_back(tmp_path: Path) -> None:
    answer = ask(an_app(tmp_path, FakeRouter)).json()
    (loop,) = answer["loops"]
    assert (loop["name"], loop["riding_seconds"], loop["metres"]) == ("Test loop", 300, 5000)
    assert loop["line"][0] == loop["line"][-1] == [8.5402, 47.3782]
    assert (answer["shortest"], answer["closed"], answer["available"]) == (None, [], 1)


@pytest.mark.parametrize("status", [None, PassStatus("open", "https://x.ch", date(2027, 6, 1))])
def test_qr18_a_pass_without_a_current_status_is_unknown(
    tmp_path: Path, status: PassStatus | None
) -> None:
    (loop,) = ask(an_app(tmp_path, FakeRouter, content(status=status))).json()["loops"]
    assert loop["passes"] == [{"name": "Klausen", "status": "unknown"}]


def test_a_loop_over_a_closed_pass_is_left_out_and_named(tmp_path: Path) -> None:
    closed = PassStatus("closed", "https://x.ch", date(2027, 1, 1))
    answer = ask(an_app(tmp_path, FakeRouter, content(status=closed))).json()
    assert (answer["loops"], answer["closed"]) == ([], ["Test loop"])


def test_the_shortest_loop_is_named_when_none_fits(tmp_path: Path) -> None:
    answer = ask(an_app(tmp_path, FakeRouter), max_riding_minutes=4).json()
    assert answer["loops"] == []
    assert answer["shortest"] == {"name": "Test loop", "riding_seconds": 300, "break_seconds": 0}


def test_drafts_are_hidden_unless_a_setting_shows_them(tmp_path: Path) -> None:
    hidden = ask(an_app(tmp_path, FakeRouter, content(draft=True))).json()
    assert (hidden["loops"], hidden["available"]) == ([], 0)
    shown = ask(an_app(tmp_path, FakeRouter, content(draft=True), show_drafts=True)).json()
    assert shown["loops"][0]["draft"] is True


def test_fr49_a_start_outside_switzerland_is_refused(tmp_path: Path) -> None:
    answer = ask(an_app(tmp_path, FakeRouter), start={"lon": 11.57, "lat": 48.13})
    assert answer.status_code == 422
    assert "outside Switzerland" in answer.json()["detail"]


def test_a_start_without_a_road_gets_a_clear_message(tmp_path: Path) -> None:
    answer = ask(an_app(tmp_path, BlockedRouter))
    assert answer.status_code == 422
    assert "No road leads" in answer.json()["detail"]


@pytest.mark.parametrize(
    "changes",
    [
        {"back": "09:00"},
        {"back": "08:00"},
        {"back": "17:00+02:00"},
        {"date": "2027-02-30"},
        {"max_riding_minutes": 0},
        {"break_minutes": -1},
        {"start": {"lon": 8.5}},
    ],
)
def test_wrong_ride_details_are_refused(tmp_path: Path, changes: dict[str, object]) -> None:
    assert ask(an_app(tmp_path, FakeRouter), **changes).status_code == 422


def test_c8_new_content_is_used_without_a_restart(tmp_path: Path) -> None:
    app = an_app(
        tmp_path,
        FakeRouter,
        content(draft=True),
        ContentError("broken"),
        ValueError("unexpected"),
        content(),
        refresh_seconds=0.01,
    )
    with TestClient(app) as client:
        until_ready(client)
        for _ in range(200):
            if client.post("/api/suggestions", json=RIDE).json()["loops"]:
                return
            time.sleep(0.01)
    raise AssertionError("never updated")


def test_c10_links_to_the_source_code(tmp_path: Path) -> None:
    with TestClient(an_app(tmp_path, FakeRouter)) as client:
        answer = client.get("/api/source", follow_redirects=False)
    assert answer.headers["location"] == "https://github.com/gabrieltorresgamez/dryline"


def test_c8_new_content_that_could_not_be_calculated_is_tried_again() -> None:
    class FailsOnce(FakeRouter):
        fail = False

        def route(self, stops: Sequence[Point]) -> tuple[Leg, ...]:
            if self.fail:
                self.fail = False
                raise RoutingError("engine")
            return super().route(stops)

    router = FailsOnce()
    planner = Planner(router, AREA, FakeContent(content(draft=True), content()), show_drafts=True)
    router.fail = True
    with pytest.raises(RoutingError):
        planner.refresh()
    assert planner.refresh() is True
    assert planner.refresh() is False
