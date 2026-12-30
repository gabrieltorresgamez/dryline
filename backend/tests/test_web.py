import gzip
import itertools
import math
import random
import re
import threading
import time
from base64 import b64decode
from collections.abc import Callable, Collection, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, tzinfo
from datetime import time as clock_time
from itertools import pairwise
from pathlib import Path
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from starlette.types import Message, Receive, Scope, Send

from dryline import planner
from dryline.adapters.radar import CORNERS, RADAR_STEPS, RadarImage
from dryline.adapters.rain import NO_FORECAST, RainHour
from dryline.content import ContentError
from dryline.core.area import Area
from dryline.core.bans import Ban
from dryline.core.closures import FEDRO, Closure, Closures, Disruption, NoClosures
from dryline.core.content import (
    Content,
    KnownStatus,
    Loop,
    Pass,
    PassStatus,
    Waypoint,
    distance_metres,
    distance_to_line_metres,
)
from dryline.core.fuel import RoutePlace
from dryline.core.generating import Shown
from dryline.core.judging import Spot, Weather, spots
from dryline.core.places import Place, Station, Town
from dryline.core.planning import Ride
from dryline.core.routing import Engine, Leg, NoRouteError, Point, Roads, Router, RoutingError
from dryline.core.weather import Cell, Forecast, Hour, Wind, cell_of, centre_of
from dryline.logs import set_up_logs
from dryline.mappackage.load import ensure_package
from dryline.planner import USUAL_ROADS, Ahead, Found, Planner, Ways
from dryline.web import (
    GENERATED_AT_ONCE,
    MOST_WAITING,
    SWITZERLAND,
    TOO_LONG,
    _part,
    _thin,
    create_app,
)

STOPS = {"stops": [{"lon": 8.5402, "lat": 47.3782}, {"lon": 8.8554, "lat": 46.8681}]}


class FakeRouter:
    def preferring(self, roads: Roads) -> Router:
        return self

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        return tuple(Leg(1000.0, 60.0, pair) for pair in pairwise(stops))


class BlockedRouter(FakeRouter):
    """Knows the way around loops, but not from anywhere else."""

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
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
    "include_unknown": True,  # Most tests aren't about pass statuses.
}


NOW = datetime(2027, 7, 1, tzinfo=UTC)
KLAUSEN_PLACE = {"lon": 8.9, "lat": 47.0}
UNKNOWN = {
    "name": "Klausen",
    "status": "unknown",
    "source": None,
    "date": None,
    "expires": None,
    "ban": None,
    **KLAUSEN_PLACE,
}
NEAR = {"start": {"lon": 8.79, "lat": 47.01}}  # Of the test loop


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


class FakeForecasts:
    """The same weather everywhere, or none."""

    def __init__(self, hour: Hour | None = None) -> None:
        self.hour = hour

    def get(self, cells: Collection[Cell], *_: datetime | None) -> dict[Cell, Forecast]:
        if not self.hour:
            return {}
        today = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
        hours = {today + timedelta(hours=i): self.hour for i in range(-24, 120)}
        return dict.fromkeys(cells, Forecast(400.0, datetime.now(UTC), datetime.now(UTC), hours))


def a_planner(
    router: Engine,
    store: FakeContent,
    hour: Hour | None = None,
    closures: Closures | None = None,
    *,
    show_drafts: bool = False,
    stations: Sequence[Station] = (),
    places: Sequence[Place] = (),
    calculate_ahead: Ahead | None = None,
) -> Planner:
    return Planner(
        router,
        AREA,
        store,
        FakeForecasts(hour),
        lambda _: 400.0,
        closures or NoClosures(),
        stations or [Station("Shell", Point(8.8, 47.0))],
        places=places,
        show_drafts=show_drafts,
        horizon=lambda asked: [(0.0, -90.0)] * len(asked),
        towns=[Town("Zürich", Point(8.54, 47.38), 2), Town("Chur", Point(9.53, 46.85), 1)],
        calculate_ahead=calculate_ahead,
    )


def an_app(
    web_dir: Path,
    load_router: Callable[[], Engine],
    first: Content | None = None,
    *later: Content | Exception,
    show_drafts: bool = False,
    hour: Hour | None = None,
    closures: Closures | None = None,
    stations: Sequence[Station] = (),
    places: Sequence[Place] = (),
    **options: float,
) -> FastAPI:
    def load() -> Planner:
        return a_planner(
            load_router(),
            FakeContent(first or content(), *later),
            hour,
            closures,
            show_drafts=show_drafts,
            stations=stations,
            places=places,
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

    def load() -> Engine:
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

    def load() -> Engine:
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

    class SlowRouter(FakeRouter):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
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


class HourRouter(FakeRouter):
    """50 km/h in a straight line."""

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        metres = [distance_metres(a, b) for a, b in pairwise(stops)]
        return tuple(
            Leg(far, far / 50_000 * 3600, pair)
            for far, pair in zip(metres, pairwise(stops), strict=True)
        )


def test_fr2_generated_loops_have_their_own_answer(tmp_path: Path) -> None:
    app = an_app(tmp_path, HourRouter, stations=GRID)
    with TestClient(app) as client:
        until_ready(client)
        answer = client.post("/api/generated", json=RIDE).json()
        outside = {"start": {"lon": 6.0, "lat": 45.0}}
        assert client.post("/api/generated", json=RIDE | outside).status_code == 422
        shown = [
            {
                "name": one["name"],
                "stops": [{"lon": stop["lon"], "lat": stop["lat"]} for stop in one["waypoints"]],
            }
            for one in answer["loops"]
        ]
        more = client.post("/api/generated", json=RIDE | {"shown": shown}).json()["loops"]
        assert not {one["name"] for one in more} & {one["name"] for one in shown}
        away = [{"name": "Away", "stops": [outside["start"]]}]
        assert client.post("/api/generated", json=RIDE | {"shown": away}).status_code == 422
        many = {"shown": shown[:1] * 41}
        assert client.post("/api/generated", json=RIDE | many).status_code == 422
    assert answer["loops"]
    for loop in answer["loops"]:
        assert 0.45 * 6 * 3600 <= loop["riding_seconds"] <= 6 * 3600
        assert "Nobody has checked" in loop["description"]
        assert loop["line"][0] == loop["line"][-1] == [8.5402, 47.3782]
        assert len(loop["forecast"]["rank"]) == 6
    assert [loop["forecast"]["rank"] for loop in answer["loops"]] == sorted(
        loop["forecast"]["rank"] for loop in answer["loops"]
    )


GRID = [Station("", Point(8.1 + x / 10, 46.7 + y / 12)) for x in range(13) for y in range(9)]


def test_fr21_fr22_generated_loops_avoid_unknown_passes_and_say_so(tmp_path: Path) -> None:
    class Feed:
        disruptions: tuple[Disruption, ...] = ()
        current = (Closure((Point(8.5402, 47.3782),), NOW, None, NOW),)
        checked = NOW

    app = an_app(tmp_path, HourRouter, closures=Feed(), stations=GRID)
    with TestClient(app) as client:
        until_ready(client)
        ride = RIDE | {"break_minutes": 30}
        careful = client.post("/api/generated", json=ride | {"include_unknown": False}).json()
        bold = client.post("/api/generated", json=ride).json()
    assert (careful["avoids_unknown"], bold["avoids_unknown"]) == (True, False)
    assert careful["loops"]
    assert bold["loops"]
    for loop in careful["loops"]:
        assert loop["passes"] == []
    for loop in (*careful["loops"], *bold["loops"]):
        assert loop["break_seconds"] == 30 * 60
        assert [one["metres"] for one in loop["possible_closures"]] == [0.0]
    assert careful["closures_checked"] == "2027-07-01T00:00:00Z"


def test_qr3_too_many_waiting_searches_are_refused_and_abandoned_ones_skipped(
    tmp_path: Path,
) -> None:
    release = threading.Event()
    starts = []
    begun = threading.Semaphore(0)

    class Slow(Planner):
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
            starts.append(others_waiting > 0)
            begun.release()
            release.wait(10)
            return self.find(ride, leave)

    def load() -> Planner:
        return Slow(
            FakeRouter(), AREA, FakeContent(content()), FakeForecasts(), lambda _: 1.0, NoClosures()
        )

    app = create_app(tmp_path, load)
    gone = threading.Event()

    async def hurried(scope: Scope, receive: Receive, send: Send) -> None:
        """The first search that waits is given up."""

        async def leaving() -> Message:
            if (b"x-gone", b"1") in scope["headers"] and gone.is_set():
                return {"type": "http.disconnect"}
            return await receive()

        await app(scope, leaving if scope["type"] == "http" else receive, send)

    answers: list[int] = []

    def search(headers: dict[str, str] | None = None) -> None:
        answer = client.post("/api/generated", json=RIDE, headers=headers)
        answers.append(answer.status_code)

    with TestClient(hurried) as client:
        until_ready(client)
        threads = [threading.Thread(target=search) for _ in range(GENERATED_AT_ONCE)]
        for thread in threads:
            thread.start()
        assert all(begun.acquire(timeout=5) for _ in threads)
        others = MOST_WAITING - GENERATED_AT_ONCE - 1
        waiting = [threading.Thread(target=search, args=({"x-gone": "1"},))]
        waiting += [threading.Thread(target=search) for _ in range(others)]
        for thread in waiting:
            thread.start()
        time.sleep(0.5)
        gone.set()
        assert len(starts) == GENERATED_AT_ONCE  # The others wait for their turn.
        refused = client.post("/api/generated", json=RIDE)
        assert refused.status_code == 503
        assert "Many riders" in refused.json()["detail"]
        release.set()
        for thread in threads + waiting:
            thread.join()
        assert client.post("/api/generated", json=RIDE).status_code == 200
    assert starts[:GENERATED_AT_ONCE] == [False] * GENERATED_AT_ONCE
    assert starts[GENERATED_AT_ONCE] is True  # While others wait
    assert starts[-1] is False
    assert sorted(answers) == [200] * (MOST_WAITING - 1) + [499]
    assert len(starts) == MOST_WAITING


MORE: dict[str, object] = {"shown": [{"name": "A loop", "stops": []}]}


@pytest.mark.parametrize(
    ("options", "avoids_unknown", "is_refused"),
    [
        ({}, False, True),
        (MORE, False, True),
        (MORE, True, True),
        ({}, True, False),  # The app offers the passes with an unknown status instead.
        ({"end": {"lon": 8.6, "lat": 47.1}}, False, False),
    ],
)
def test_fr2_a_busy_server_does_not_say_that_there_are_no_loops(
    tmp_path: Path, options: dict[str, object], avoids_unknown: bool, is_refused: bool
) -> None:
    asked = RIDE | options
    release = threading.Event()

    class Empty(Planner):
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
            release.wait(10)
            found = self.find(ride, leave)
            return replace(
                found,
                suggestions=replace(found.suggestions, fitting=(), avoids_unknown=avoids_unknown),
                places=(),
            )

    def load() -> Planner:
        return Empty(
            FakeRouter(),
            AREA,
            FakeContent(content()),
            FakeForecasts(),
            lambda _: 400.0,
            NoClosures(),
        )

    answers: list[int] = []
    with TestClient(create_app(tmp_path, load)) as client:
        until_ready(client)

        def search() -> None:
            answers.append(client.post("/api/generated", json=asked).status_code)

        threads = [threading.Thread(target=search) for _ in range(12)]
        for thread in threads:
            thread.start()
        time.sleep(0.5)
        release.set()
        for thread in threads:
            thread.join()
        assert (503 in answers) == is_refused  # They had less time.
        quiet = client.post("/api/generated", json=asked)
        assert (quiet.status_code, quiet.json()["loops"]) == (200, [])


def test_fr22_a_high_road_that_nobody_knows_is_named(tmp_path: Path) -> None:
    def load() -> Planner:
        def height(point: Point) -> float:
            return 2100.0 if point == Point(9.0, 47.0) else 400.0

        return Planner(
            FakeRouter(), AREA, FakeContent(content()), FakeForecasts(), height, NoClosures()
        )

    (loop,) = ask(create_app(tmp_path, load)).json()["loops"]
    (place,) = loop["unknown_heights"]
    assert place["height"] == 2100
    assert 0 < place["metres"] < loop["metres"]
    (loop,) = ask(an_app(tmp_path, FakeRouter)).json()["loops"]
    assert loop["unknown_heights"] == []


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
    assert loop["passes"] == [UNKNOWN]


def test_a_loop_over_a_closed_pass_is_left_out_and_named(tmp_path: Path) -> None:
    closed = PassStatus("closed", "https://x.ch", date(2027, 1, 1))
    answer = ask(an_app(tmp_path, FakeRouter, content(status=closed))).json()
    source = {
        "status": "closed",
        "source": "https://x.ch",
        "date": "2027-01-01",
        "expires": None,
        "ban": None,
    }
    left_out = {"name": "Test loop", "passes": [{"name": "Klausen", **source, **KLAUSEN_PLACE}]}
    assert (answer["loops"], answer["closed"]) == ([], [{**left_out, "road_updated": None}])


def test_fr21_the_map_gets_the_closed_passes_but_none_that_only_fedro_closes(
    tmp_path: Path,
) -> None:
    class Feed(NoClosures):
        checked = NOW
        current = (Closure((Point(8.9, 47.0),), NOW - timedelta(days=9), None, NOW),)

    source = {
        "status": "closed",
        "source": "https://x.ch",
        "date": "2027-01-01",
        "expires": None,
        "ban": None,
    }
    marked = [{"name": "Klausen", **source, **KLAUSEN_PLACE}]
    closed = PassStatus("closed", "https://x.ch", date(2027, 1, 1))
    for status, expected in ((closed, marked), (None, [])):
        app = an_app(tmp_path, FakeRouter, content(status=status), closures=Feed())
        answer = ask(app).json()
        assert answer["closed"][0]["passes"][0]["status"] == "closed"
        assert answer["passes_closed"] == expected


SHUT = PassStatus("closed", "https://x.ch", date(2027, 1, 1))


class Winter(NoClosures):
    checked = NOW
    line = (Point(8.9, 47.0), Point(8.8, 47.0))
    current = (Closure(line, NOW - timedelta(days=9), None, NOW, is_winter=True),)


class Works(NoClosures):
    checked = NOW
    current = (Closure(Winter.line, NOW - timedelta(days=9), None, NOW),)


def test_fr21_closed_passes_only_if_the_rider_plans_ahead_and_always_marked(
    tmp_path: Path,
) -> None:
    ahead = {"include_closed": True, "include_unknown": False}
    for status, feed in ((SHUT, NoClosures()), (SHUT, Winter()), (None, Winter())):
        app = an_app(tmp_path, FakeRouter, content(status=status), closures=feed)
        with TestClient(app) as client:
            assert post(client, "/api/suggestions", RIDE).json()["loops"] == []
            (loop,) = post(client, "/api/suggestions", RIDE | ahead).json()["loops"]
        assert [one["status"] for one in loop["passes"]] == ["closed"]
        assert loop["passes"][0]["date"] == ("2027-01-01" if status else "2027-07-01")
        assert bool(loop["closed_road"]) == isinstance(feed, Winter)
    # Unknown passes are included too, and still called so.
    (loop,) = ask(an_app(tmp_path, FakeRouter), **ahead).json()["loops"]
    assert loop["passes"] == [UNKNOWN]
    # Other closed roads stay out.
    app = an_app(tmp_path, FakeRouter, content(status=SHUT), closures=Works())
    answer = ask(app, **ahead).json()
    assert (answer["loops"], answer["closed"][0]["name"]) == ([], "Test loop")


SUNDAY = {"date": "2027-07-04"}
BAN = Ban(
    (6,), True, (), clock_time(9), clock_time(16), "https://x.ch", date(2027, 1, 2), SWITZERLAND
)
WHEN = "on Sundays and public holidays, 09:00 to 16:00"
BANNED = {
    "when": WHEN,
    "source": "https://x.ch",
    "arrival": None,
    "next_day": "2027-07-05",
    "date": "2027-01-02",
}
AS_SHUT = UNKNOWN | {"status": "closed", "source": "https://x.ch", "date": "2027-01-01"}


def banned(status: PassStatus | None = None) -> Content:
    found = content(status=status)
    return replace(found, passes={"klausen": replace(found.passes["klausen"], ban=BAN)})


def test_fr61_a_search_avoids_a_ban_and_offers_the_next_day(tmp_path: Path) -> None:
    # Planning ahead over closed passes doesn't end a ban. A pass can also be closed for everyone,
    # and then the answer has both.
    for status, more, expected in (
        (None, {}, UNKNOWN),
        (None, {"include_closed": True}, UNKNOWN),
        (SHUT, {}, AS_SHUT),
        (SHUT, {"include_closed": True}, AS_SHUT),
    ):
        with TestClient(an_app(tmp_path, FakeRouter, banned(status))) as client:
            answer = post(client, "/api/suggestions", RIDE | SUNDAY | more).json()
            both = [expected | {"ban": BANNED}]
            assert (answer["loops"], answer["closed"][0]["passes"]) == ([], both)
            assert answer["passes_closed"] == both
            loops = post(client, "/api/suggestions", RIDE | more).json()["loops"]
            assert [one["passes"] for one in loops] == ([] if status and not more else [[expected]])
    # Before the ban
    early = {"leave": "04:00", "back": "08:00"}
    assert ask(an_app(tmp_path, FakeRouter, banned()), **SUNDAY, **early).json()["loops"]


def test_fr61_fr21_a_ban_on_the_map_does_not_tell_what_only_fedro_closes(tmp_path: Path) -> None:
    app = an_app(tmp_path, FakeRouter, banned(), closures=Works())
    answer = ask(app, **SUNDAY).json()
    assert answer["closed"][0]["passes"][0]["status"] == "closed"
    assert answer["passes_closed"] == [UNKNOWN | {"ban": BANNED}]


def test_fr61_generated_loops_avoid_a_ban(tmp_path: Path) -> None:
    def crossed(**more: object) -> bool:
        app = an_app(tmp_path, HourRouter, banned(), stations=GRID)
        with TestClient(app) as client:
            until_ready(client)
            loops = client.post("/api/generated", json=RIDE | more).json()["loops"]
        assert loops
        return any(loop["passes"] for loop in loops)

    assert crossed()
    assert not crossed(**SUNDAY)


def test_fr61_an_own_ride_stays_with_the_ban_and_its_arrival(tmp_path: Path) -> None:
    class HourLong(FakeRouter):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            if avoid:
                raise NoRouteError
            top = Point(8.9, 47.0)
            return tuple(Leg(1000.0, 3600.0, (a, top, b)) for a, b in pairwise(stops))

    own = DAY | {"stops": places([8.8, 47.0], [9.0, 47.0]), "leave": "12:00"}
    with TestClient(an_app(tmp_path, HourLong, banned())) as client:
        answer = post(client, "/api/rides", own | SUNDAY).json()
        ban = BANNED | {"arrival": "2027-07-04T10:30:00Z"}
        assert answer["loops"][0]["passes"] == [UNKNOWN | {"ban": ban}]
        assert answer["passes_closed"] == [UNKNOWN | {"ban": ban}]
        answer = post(client, "/api/rides", own).json()
        assert (answer["loops"][0]["passes"], answer["passes_closed"]) == ([UNKNOWN], [])
        several = {"rides": [own["stops"]], "leave": "12:00", "back": "17:00"}
        days = [DAY["date"], SUNDAY["date"]]
        found = post(client, "/api/days", several | {"days": days}).json()
        assert [one["is_closed"] for one in found] == [False, True]


def test_fr61_an_own_ride_says_which_ban_it_goes_around(tmp_path: Path) -> None:
    class Around(FakeRouter):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            over = Point(8.9, 47.2 if avoid else 47.0)
            return tuple(Leg(1000.0, 3600.0, (a, over, b)) for a, b in pairwise(stops))

    own = DAY | {"stops": places([8.8, 47.0], [9.0, 47.0]), "leave": "12:00"}
    with TestClient(an_app(tmp_path, Around, banned())) as client:
        answer = post(client, "/api/rides", own | SUNDAY).json()
        assert (answer["loops"][0]["passes"], answer["loops"][0]["avoided"]) == (
            [],
            [UNKNOWN | {"ban": BANNED}],
        )
        assert answer["passes_closed"] == [UNKNOWN | {"ban": BANNED}]
        answer = post(client, "/api/rides", own).json()
        assert (answer["loops"][0]["avoided"], answer["passes_closed"]) == ([], [])
        # The navigation still has the way over the pass (FR20).
        planned = {"planned": [[8.8, 47.0], [8.9, 47.0], [9.0, 47.0]]}
        (loop,) = post(client, "/api/rides", own | SUNDAY | planned).json()["loops"]
        assert (loop["closed_on_plan"]["name"], loop["closed_on_plan"]["ban"]) == (
            "Klausen",
            BANNED,
        )


def test_fr61_fr56_another_day_names_its_bans_also_away_from_these_rides(tmp_path: Path) -> None:
    several = DAY | {"rides": [places([8.8, 47.3], [8.9, 47.3])], "back": "17:00"}
    with TestClient(an_app(tmp_path, FakeRouter, banned())) as client:
        assert post(client, "/api/day", several).json()["passes_closed"] == []
        answer = post(client, "/api/day", several | SUNDAY).json()
    assert answer["loops"][0]["passes"] == answer["loops"][0]["avoided"] == []
    assert answer["passes_closed"] == [UNKNOWN | {"ban": BANNED}]


def test_fr21_generated_rides_over_closed_passes_say_so(tmp_path: Path) -> None:
    def made(feed: NoClosures, **more: object) -> list[dict[str, Any]]:
        app = an_app(tmp_path, HourRouter, content(status=SHUT), closures=feed, stations=GRID)
        with TestClient(app) as client:
            until_ready(client)
            loops = client.post("/api/generated", json=RIDE | more).json()["loops"]
        assert loops
        return list(loops)

    states = [[one["status"] for one in loop["passes"]] for loop in made(NoClosures())]
    assert not any(states)
    planned = made(Winter(), include_closed=True)
    states = [[one["status"] for one in loop["passes"]] for loop in planned]
    assert ["closed"] in states
    # Roads closed for the winter are named too, although the search ignored them.
    assert any(loop["closed_road"] or loop["possible_closures"] for loop in planned)
    assert states == sorted(states)  # Those that nobody can ride now come last.
    assert not any(loop["passes"] for loop in made(Works(), include_closed=True))


def test_fr21_fr56_a_ride_planned_ahead_is_closed_on_every_day(tmp_path: Path) -> None:
    class AroundIt(FakeRouter):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            over = Point(8.9, 47.2 if avoid else 47.0)
            return tuple(Leg(1000.0, 60.0, (a, over, b)) for a, b in pairwise(stops))

    app = an_app(tmp_path, AroundIt, content(status=SHUT))
    stops = places(START, FAR)
    several = {"rides": [stops], "leave": "09:00", "back": "17:00", "max_riding_minutes": 60}
    with TestClient(app) as client:
        for is_ahead in (False, True):
            ahead = {"include_closed": is_ahead, "include_unknown": False}
            own = DAY | {"stops": stops, "include_closed": is_ahead}
            for path, body in (("rides", own), ("day", several | ahead | {"date": DAY["date"]})):
                (loop,) = post(client, f"/api/{path}", body).json()["loops"]
                assert [one["status"] for one in loop["passes"]] == ["closed"] * is_ahead
            (day,) = post(client, "/api/days", several | ahead | {"days": [DAY["date"]]}).json()
            assert day["is_closed"] == is_ahead
    # Unknown passes are included too.
    with TestClient(an_app(tmp_path, AroundIt)) as client:
        for is_ahead in (False, True):
            asked = several | {"include_closed": is_ahead, "include_unknown": False}
            answer = post(client, "/api/day", asked | {"date": DAY["date"]})
            assert answer.status_code == (200 if is_ahead else 422)


def test_fr21_fr28_others_see_the_same_ride_over_a_closed_pass(tmp_path: Path) -> None:
    avoided: list[bool] = []

    class Avoids(FakeRouter):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            avoided.append(bool(avoid))
            return super().route(stops, avoid)

    app = an_app(tmp_path, Avoids, content(status=SHUT))
    stops = [*places(START), *places(FAR, KLAUSEN, is_public=True), *places(START)]
    with TestClient(app) as client:
        for is_ahead in (False, True):
            avoided.clear()
            body = {"stops": stops, "meeting": places(FAR)[0], "include_closed": is_ahead, **DAY}
            assert post(client, "/api/shared-stops", body).status_code == 200
            assert any(avoided) != is_ahead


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

        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            if self.fail:
                self.fail = False
                raise RoutingError("engine")
            return super().route(stops)

    router = FailsOnce()
    planner = a_planner(router, FakeContent(content(draft=True), content()), show_drafts=True)
    router.fail = True
    with pytest.raises(RoutingError):
        planner.refresh()
    assert planner.refresh() is True
    assert planner.refresh() is False


def test_qr2_the_usual_ways_are_calculated_at_the_start_and_for_new_content() -> None:
    asked: list[tuple[dict[str, Pass], dict[str, KnownStatus], tuple[Point, ...]]] = []
    closed = PassStatus("closed", "https://x.ch", date.today())
    planner = a_planner(
        FakeRouter(),
        FakeContent(content(), content(status=closed)),
        calculate_ahead=lambda *all_of_it: asked.append(all_of_it),
    )
    assert [known["klausen"].state for _, known, _ in asked] == ["unknown"]
    planner.refresh()
    planner.refresh()  # Nothing is new.
    assert [known["klausen"].state for _, known, _ in asked] == ["unknown", "closed"]


TOMORROW = (date.today() + timedelta(days=1)).isoformat()
DRY = Hour(0.0, 5.0, 15.0, 20.0, False, Wind(12.4, 225.0))


def test_fr14_each_loop_comes_with_its_weather(tmp_path: Path) -> None:
    answer = ask(an_app(tmp_path, FakeRouter, hour=DRY), date=TOMORROW).json()
    forecast = answer["loops"][0]["forecast"]
    leave = datetime.fromisoformat(f"{TOMORROW}T09:00").replace(tzinfo=ZoneInfo("Europe/Zurich"))
    assert forecast["outlook"] == "dry"
    assert datetime.fromisoformat(forecast["departure"]) == leave
    assert datetime.fromisoformat(forecast["back"]) == leave + timedelta(minutes=5)
    assert (forecast["top_height"], forecast["top_temperature"]) == (400, 15)
    assert forecast["parts"][0]["from_metres"] == 0
    assert forecast["parts"][-1]["to_metres"] == answer["loops"][0]["metres"]
    assert forecast["parts"][0]["rain_probability"] == 5
    assert forecast["parts"][0]["least_rain"] == 0
    assert (forecast["parts"][0]["wind"], forecast["parts"][0]["wind_from"]) == (12, 225)
    assert forecast["is_beyond"] is False


@pytest.mark.parametrize(("sunshine", "look"), [(1.0, "sunny"), (0.0, "cloudy"), (None, None)])
def test_fr51_qr18_each_loop_says_if_it_is_sunny(
    tmp_path: Path, sunshine: float | None, look: str | None
) -> None:
    app = an_app(tmp_path, FakeRouter, hour=replace(DRY, sunshine=sunshine))
    forecast = ask(app, date=TOMORROW).json()["loops"][0]["forecast"]
    assert forecast["parts"][0]["sun"] == look
    assert (forecast["is_sunny"], forecast["shadow_from"]) == (look == "sunny", None)
    before, penalty = forecast["rank"][-2:]  # Here, all roads are the same one.
    assert before - penalty == (-1 if look == "sunny" else 0)


def test_qr9_qr18_without_a_forecast_loops_still_appear_but_not_as_dry(tmp_path: Path) -> None:
    (loop,) = ask(an_app(tmp_path, FakeRouter), date=TOMORROW).json()["loops"]
    assert loop["forecast"]["outlook"] == "unknown"
    assert loop["forecast"]["parts"][0]["rain"] is None
    assert loop["forecast"]["parts"][0]["least_rain"] is None
    assert loop["forecast"]["parts"][0]["wind"] is None


def test_fr15_qr18_a_part_has_the_least_rain_of_all_its_places_or_none() -> None:
    now = datetime.now(UTC)

    def least(*values: float | None) -> float | None:
        spot = Spot(Point(8.5, 47.4), cell_of(Point(8.5, 47.4)), 400.0, 0.0, 0.0)
        return _part(
            [
                Weather(
                    spot, now, now, 2.0, 50.0, 9.0, 9.0, False, now, now, True, least_rain=value
                )
                for value in values
            ]
        ).least_rain

    assert least(1.0, 0.4, 2.0) == 0.4
    assert least(1.0, None, 0.4) is None


def test_fr24_qr18_a_part_has_the_strongest_wind_of_all_its_places_or_none() -> None:
    now = datetime.now(UTC)
    spot = Spot(Point(8.5, 47.4), cell_of(Point(8.5, 47.4)), 400.0, 0.0, 0.0)

    def windy(*winds: Wind | None) -> tuple[float | None, float | None]:
        part = _part(
            [
                Weather(spot, now, now, 0.0, 5.0, 9.0, 9.0, False, now, now, True, wind=wind)
                for wind in winds
            ]
        )
        return part.wind, part.wind_from

    assert windy(Wind(10.0, 0.0), Wind(40.0, 270.0), Wind(20.0, 90.0)) == (40, 270)
    assert windy(Wind(10.0, 0.0), None) == (None, None)


def test_fr44_a_date_beyond_the_forecast_is_said(tmp_path: Path) -> None:
    later = (date.today() + timedelta(days=30)).isoformat()
    answer = ask(an_app(tmp_path, FakeRouter, hour=DRY), date=later).json()
    assert answer["loops"][0]["forecast"]["is_beyond"] is True
    assert answer["loops"][0]["forecast"]["outlook"] == "unknown"


def test_fr44_the_forecast_ends_where_its_values_end(tmp_path: Path) -> None:
    class ShortForecasts(FakeForecasts):
        def get(self, cells: Collection[Cell], *_: datetime | None) -> dict[Cell, Forecast]:
            now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
            nothing = Hour(None, None, None, None, None)
            hours = {now + timedelta(hours=i): DRY if i < 60 else nothing for i in range(120)}
            return dict.fromkeys(
                cells, Forecast(400.0, datetime.now(UTC), datetime.now(UTC), hours)
            )

    def load() -> Planner:
        return Planner(
            FakeRouter(),
            AREA,
            FakeContent(content()),
            ShortForecasts(),
            lambda _: 1.0,
            NoClosures(),
        )

    in_four_days = (date.today() + timedelta(days=4)).isoformat()
    for day, beyond in ((in_four_days, True), (TOMORROW, False)):
        (loop,) = ask(create_app(tmp_path, load), date=day).json()["loops"]
        assert loop["forecast"]["is_beyond"] is beyond


def test_fr16_a_time_that_has_passed_is_refused(tmp_path: Path) -> None:
    yesterday = (date.today() - timedelta(days=2)).isoformat()
    answer = ask(an_app(tmp_path, FakeRouter), date=yesterday)
    assert answer.status_code == 422
    assert "already passed" in answer.json()["detail"]


def test_fr16_leaving_starts_now_if_the_time_has_passed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class AtTwo(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> "AtTwo":
            return cls(2027, 7, 3, 12, 2, tzinfo=UTC)  # 14:02 in Switzerland

    monkeypatch.setattr("dryline.web.datetime", AtTwo)
    (loop,) = ask(an_app(tmp_path, FakeRouter)).json()["loops"]
    assert loop["forecast"]["departure"] == "2027-07-03T12:05:00Z"
    none = ask(an_app(tmp_path, FakeRouter), back="14:06").json()
    assert none["loops"] == []


def test_fr30_today_is_left_out_if_the_ride_takes_longer_than_what_is_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class AtTwo(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> "AtTwo":
            return cls(2027, 7, 3, 12, 2, tzinfo=UTC)  # 14:02 in Switzerland

    monkeypatch.setattr("dryline.web.datetime", AtTwo)
    a, b = (
        {"lon": 8.5402, "lat": 47.3782},
        {"lon": 8.9, "lat": 47.0},
    )  # About 2 hours there and back
    body = {"rides": [[a, b, a]], "days": ["2027-07-03", "2027-07-04"], "leave": "09:00"}
    for back, days in (("15:30", ["2027-07-04"]), ("20:00", ["2027-07-03", "2027-07-04"])):
        answer = post(an_app(tmp_path, HourRouter), "/api/days", body | {"back": back}).json()
        assert [one["date"] for one in answer] == days


def test_qr9_a_hanging_weather_service_does_not_hold_up_routes(tmp_path: Path) -> None:
    release = threading.Event()
    waiting = threading.Semaphore(0)

    class Hanging(FakeForecasts):
        def get(self, cells: Collection[Cell], *_: datetime | None) -> dict[Cell, Forecast]:
            waiting.release()
            release.wait(10)
            return {}

    def load() -> Planner:
        return Planner(
            FakeRouter(), AREA, FakeContent(content()), Hanging(), lambda _: 1.0, NoClosures()
        )

    with TestClient(create_app(tmp_path, load)) as client:
        until_ready(client)
        body = RIDE | {"date": TOMORROW}
        threads = [
            threading.Thread(target=client.post, args=("/api/suggestions",), kwargs={"json": body})
            for _ in range(4)
        ]
        for thread in threads:
            thread.start()
        try:
            assert all(waiting.acquire(timeout=5) for _ in threads)  # More than the three routes.
            assert client.post("/api/route", json=STOPS).status_code == 200
            assert not release.is_set()
        finally:
            release.set()
            for thread in threads:
                thread.join()


def test_fr22_a_loop_over_an_unknown_pass_is_left_out_unless_included(tmp_path: Path) -> None:
    answer = ask(an_app(tmp_path, FakeRouter), include_unknown=False).json()
    assert answer["loops"] == []
    assert answer["unknown"] == [{"name": "Test loop", "passes": ["Klausen"]}]
    assert answer["available"] == 1
    (loop,) = ask(an_app(tmp_path, FakeRouter), include_unknown=True).json()["loops"]
    assert loop["passes"] == [UNKNOWN]


def test_fr21_an_open_pass_shows_its_source_and_age(tmp_path: Path) -> None:
    status = PassStatus("open", "https://example.org/", date(2027, 7, 1), date(2027, 7, 20))
    app = an_app(tmp_path, FakeRouter, content(status=status))
    (loop,) = ask(app, include_unknown=False).json()["loops"]
    assert loop["passes"] == [
        {
            "name": "Klausen",
            "status": "open",
            "source": "https://example.org/",
            "date": "2027-07-01",
            "expires": "2027-07-20",
            "ban": None,
            **KLAUSEN_PLACE,
        }
    ]


def test_fr21_the_traffic_feed_closes_a_pass(tmp_path: Path) -> None:
    class Feed:
        disruptions: tuple[Disruption, ...] = ()
        current = (Closure((Point(8.9, 47.0),), datetime(2027, 7, 1, tzinfo=UTC), None, NOW),)
        checked = NOW

    answer = ask(an_app(tmp_path, FakeRouter, closures=Feed())).json()
    (left_out,) = answer["closed"]
    assert (answer["loops"], left_out["name"]) == ([], "Test loop")
    (klausen,) = left_out["passes"]
    assert klausen == {
        "name": "Klausen",
        "status": "closed",
        "source": FEDRO,
        "date": "2027-07-01",
        "expires": None,
        "ban": None,
        **KLAUSEN_PLACE,
    }
    assert answer["closures_checked"] == "2027-07-01T00:00:00Z"
    assert ask(an_app(tmp_path, FakeRouter)).json()["closures_checked"] is None


def test_qr18_a_check_during_the_search_is_not_claimed(tmp_path: Path) -> None:
    """The ride was planned with the list from before, so the answer names that time."""

    class Feed:
        disruptions: tuple[Disruption, ...] = ()
        checked = NOW

        @property
        def current(self) -> tuple[Closure, ...]:
            self.checked = NOW + timedelta(hours=1)
            return ()

    answer = ask(an_app(tmp_path, FakeRouter, closures=Feed())).json()
    assert answer["closures_checked"] == "2027-07-01T00:00:00Z"


def test_qr9_qr18_the_gate_with_every_source_off(tmp_path: Path) -> None:
    """No forecast, no traffic feed, and no pass status: nothing looks open or dry."""
    answer = ask(an_app(tmp_path, FakeRouter), include_unknown=True).json()
    (loop,) = answer["loops"]
    assert {one["status"] for one in loop["passes"]} == {"unknown"}
    assert (loop["forecast"]["outlook"], loop["forecast"]["has_gaps"]) == ("unknown", True)
    assert answer["closures_checked"] is None


def test_qr19_a_closure_near_the_ride_says_where(tmp_path: Path) -> None:
    start = Point(8.5402, 47.3782)

    class Feed:
        disruptions: tuple[Disruption, ...] = ()
        current = (Closure((start,), NOW - timedelta(days=9), None, NOW),)
        checked = NOW

    (loop,) = ask(an_app(tmp_path, FakeRouter, closures=Feed()), include_unknown=True).json()[
        "loops"
    ]
    assert loop["possible_closures"] == [
        {"metres": 0.0, "updated": "2027-07-01T00:00:00Z", "is_part_time": False}
    ]


def test_c4_c9_the_notice_of_the_host_replaces_the_one_that_names_the_author(
    tmp_path: Path,
) -> None:
    (tmp_path / "privacy.html").write_text("Gabriel")
    app = an_app(tmp_path, FakeRouter)
    assert TestClient(app).get("/api/host").json() == {"legal_url": None}
    assert TestClient(app).get("/privacy").text == "Gabriel"

    app = create_app(
        tmp_path,
        lambda: a_planner(FakeRouter(), FakeContent(content())),
        legal_url="https://x.ch/legal",
        privacy_url="https://x.ch/privacy",
    )
    assert TestClient(app).get("/api/host").json() == {"legal_url": "https://x.ch/legal"}
    everywhere = ("/privacy", "/privacy/", "/privacy.html", "//privacy.html", "/./privacy.html")
    for method, path in itertools.product(("GET", "HEAD"), everywhere):
        url = f"http://testserver{path}"
        answer = TestClient(app).request(method, url, follow_redirects=False)
        assert (answer.status_code, answer.headers["location"]) == (307, "https://x.ch/privacy")


def test_c3_fr47_the_sources_and_limits_are_on_a_page_of_every_host(tmp_path: Path) -> None:
    # The real page, whose text a host can't replace.
    page = Path(__file__).parents[2] / "frontend" / "sources.html"
    (tmp_path / "sources.html").write_bytes(page.read_bytes())
    app = create_app(
        tmp_path,
        lambda: a_planner(FakeRouter(), FakeContent(content())),
        privacy_url="https://x.ch/privacy",
    )
    for path in ("/sources", "/sources/", "/sources.html"):
        text = " ".join(TestClient(app).get(path).text.split())
        assert "Dryline is a planning aid" in text
        for credit in (
            "https://www.openstreetmap.org/copyright",
            "https://www.swisstopo.admin.ch",
            "https://open-meteo.com/",
            "https://www.meteoswiss.admin.ch",
            "https://creativecommons.org/licenses/by/4.0/",
            "Rain on the map, and measured rain to check old forecasts: source MeteoSwiss",
            "under AGPL-3.0",
            FEDRO,
            "Dryline contributors",
            "https://creativecommons.org/licenses/by-sa/4.0/",
        ):
            assert credit in text
        assert 'href="/privacy"' in text  # Leads to the notice of the host


def test_c6_chat_apps_get_the_whole_address_of_the_preview_picture(tmp_path: Path) -> None:
    # The real page, so that a change there can't break this in silence.
    page = Path(__file__).parents[2] / "frontend" / "index.html"
    (tmp_path / "index.html").write_bytes(page.read_bytes())

    def picture(path: str = "/", **options: object) -> str:
        answer = TestClient(an_app(tmp_path, FakeRouter, **options)).get(  # type: ignore[arg-type]
            path, headers={"Host": "evil.example"}
        )
        assert answer.headers["content-type"].startswith("text/html")
        found = re.search(r'property="og:image" content="([^"]*)"', answer.text)
        assert found
        return found[1]

    assert picture() == "/og-image.png"
    whole = "https://dryline.example/og-image.png"
    assert picture(public_url="https://dryline.example/") == whole
    assert picture("/index.html", public_url="https://dryline.example") == whole
    app = TestClient(an_app(tmp_path, FakeRouter, public_url="https://dryline.example"))  # type: ignore[arg-type]
    assert app.head("/").status_code == 200
    assert app.post("/").status_code == 405


DAY = {"date": "2027-07-03", "leave": "09:00", "back": "17:00"}
START, FAR, KLAUSEN = [8.5402, 47.3782], [8.8, 47.0], [8.9, 47.0]


def post(app: FastAPI | TestClient, path: str, body: object) -> Response:
    if isinstance(app, TestClient):
        until_ready(app)
        return app.post(path, json=body)
    with TestClient(app) as client:
        return post(client, path, body)


def places(*points: list[float], **more: object) -> list[dict[str, object]]:
    return [{"lon": lon, "lat": lat, **more} for lon, lat in points]


def test_fr4_an_own_ride_has_the_same_warnings_as_a_suggested_one(tmp_path: Path) -> None:
    class Feed:
        disruptions: tuple[Disruption, ...] = ()
        current = (Closure((Point(8.8, 47.0),), NOW - timedelta(days=9), None, NOW),)
        checked = NOW

    body = {
        "stops": places(START, FAR, KLAUSEN, START),
        "date": "2027-07-03",
        "leave": "09:00",
        "back": "17:00",
    }
    answer = post(an_app(tmp_path, FakeRouter, closures=Feed()), "/api/rides", body).json()
    (ride,) = answer["loops"]
    assert (ride["name"], ride["passes"]) == ("Your ride", [UNKNOWN])
    assert [one["lon"] for one in ride["waypoints"]] == [8.8, 8.9]
    assert len(ride["possible_closures"]) == 1
    assert ride["forecast"]["outlook"] == "unknown"
    assert answer["closures_checked"] == "2027-07-01T00:00:00Z"


def test_fr20_qr14_a_ride_tells_what_is_closed_on_the_planned_way(tmp_path: Path) -> None:
    class Feed:
        disruptions: tuple[Disruption, ...] = ()
        current = (
            Closure((Point(8.8, 46.6), Point(8.85, 46.6)), NOW - timedelta(days=9), None, NOW),
        )
        checked = NOW

    body = {"stops": places(FAR, KLAUSEN), "date": "2027-07-03", "leave": "10:10"}
    with TestClient(an_app(tmp_path, FakeRouter, closures=Feed())) as app:
        planned = {**body, "planned": [[8.7, 46.6], [8.9, 46.6]]}
        (ride,) = post(app, "/api/rides", planned).json()["loops"]
        assert ride["closed_road"] is None
        assert ride["closed_on_plan"]["name"] is None
        assert 7000 < ride["closed_on_plan"]["metres"] < 8000
        assert post(app, "/api/rides", body).json()["loops"][0]["closed_on_plan"] is None
        for wrong in ([[8.7, 46.6]] * 801, [[8.7, 146.6]]):
            assert post(app, "/api/rides", {**body, "planned": wrong}).status_code == 422


def test_fr23_roadworks_on_the_ride_are_named(tmp_path: Path) -> None:
    class Feed:
        current = ()
        disruptions = (
            Disruption((Point(8.8, 47.0),), NOW - timedelta(days=9), None, NOW, kind="works"),
            Disruption((Point(8.8, 47.0),), NOW - timedelta(days=9), NOW, NOW, kind="jam"),
        )
        checked = NOW

    (loop,) = ask(an_app(tmp_path, FakeRouter, closures=Feed()), include_unknown=True).json()[
        "loops"
    ]
    (works,) = loop["disruptions"]
    assert works["kind"] == "works" and works["metres"] > 0
    assert (loop["possible_closures"], loop["closed_road"]) == ([], None)


def test_fr27_a_shared_ride_leaves_exactly_at_its_time(tmp_path: Path) -> None:
    body = {"stops": places(FAR, KLAUSEN, FAR), "date": "2027-07-03", "leave": "10:10"}
    with TestClient(an_app(tmp_path, FakeRouter)) as app:
        (ride,) = post(app, "/api/rides", body).json()["loops"]
        assert ride["forecast"]["departure"] == "2027-07-03T08:10:00Z"
        past = post(app, "/api/rides", {**body, "date": "2025-07-03"})
        assert (past.status_code, "already passed" in past.json()["detail"]) == (422, True)


def test_fr49_rides_and_tracks_outside_are_refused(tmp_path: Path) -> None:
    with TestClient(an_app(tmp_path, FakeRouter)) as app:
        paris = [2.35, 48.85]
        ride = {"stops": places(FAR, paris), "date": "2027-07-03", "leave": "10:10"}
        for path, body in (
            ("/api/rides", ride),
            ("/api/tracks", {"points": [FAR, paris]}),
            (
                "/api/shared-stops",
                {"stops": places(FAR, KLAUSEN, FAR), "meeting": places(paris)[0], **DAY},
            ),
        ):
            answer = post(app, path, body)
            assert (answer.status_code, "outside Switzerland" in answer.json()["detail"]) == (
                422,
                True,
            )


def test_qr14_a_ride_that_is_too_long_gets_a_clear_message(tmp_path: Path) -> None:
    ends = ([8.1, 46.6], [8.8, 47.0], [9.4, 47.5])  # 140 km, and then back again
    fits, long = places(*ends * 2), places(*ends * 5)
    with TestClient(an_app(tmp_path, FakeRouter)) as app:
        for path, body in (
            ("/api/route", {}),
            ("/api/rides", {"date": "2027-07-03", "leave": "10:10"}),
            ("/api/days", {"days": ["2027-07-03"], "leave": "09:00", "back": "17:00"}),
            ("/api/shared-stops", {"meeting": places([8.4, 46.8])[0], **DAY}),
        ):
            assert post(app, path, {**body, "stops": fits, "rides": [fits]}).status_code == 200, (
                path
            )
            answer = post(app, path, {**body, "stops": long, "rides": [long]})
            assert (answer.status_code, answer.json()["detail"]) == (422, TOO_LONG), path
        assert post(app, "/api/tracks", {"points": ends * 2}).status_code == 200
        answer = post(app, "/api/tracks", {"points": ends * 5})
        assert (answer.status_code, answer.json()["detail"]) == (422, TOO_LONG)


def test_fr25_qr14_a_track_becomes_stops_and_is_limited(tmp_path: Path) -> None:
    with TestClient(an_app(tmp_path, FakeRouter)) as app:
        answer = post(app, "/api/tracks", {"points": [FAR, [8.85, 47.0], KLAUSEN]}).json()
        assert answer == {"stops": [FAR, KLAUSEN], "missed_metres": 0.0}
        assert post(app, "/api/tracks", {"points": [FAR] * 3000}).status_code == 200
        assert post(app, "/api/tracks", {"points": [FAR] * 4001}).status_code == 422
        assert post(app, "/api/tracks", {"points": [FAR] * 9500}).status_code == 413
        assert post(app, "/api/tracks", {"points": [FAR, [8.9, None]]}).status_code == 422


def test_fr28_fr35_meeting_points_and_what_others_see(tmp_path: Path) -> None:
    with TestClient(an_app(tmp_path, FakeRouter)) as app:
        stops = [
            *places(START),
            *places(FAR, KLAUSEN, [9.0, 47.1], FAR, is_public=True),
            *places(START),
        ]
        (one,) = post(app, "/api/shared-stops", {"stops": stops, **DAY}).json()["proposed"]
        assert (one["name"], one["is_close"]) == ("Shell", False)
        meeting = {"lon": one["lon"], "lat": one["lat"]}
        answer = post(app, "/api/shared-stops", {"stops": stops, "meeting": meeting, **DAY}).json()
        assert answer["stops"] == [FAR, KLAUSEN, [9.0, 47.1], FAR]
        assert answer["seconds_to_meeting"] == 60.0
        own_start = {"stops": stops, "meeting": places(START)[0], **DAY}
        assert "starts or ends" in post(app, "/api/shared-stops", own_start).json()["detail"]
        one_way = {"stops": stops, "meeting": meeting, "end": places(START)[0], **DAY}
        assert post(app, "/api/shared-stops", one_way).status_code == 422


def test_fr4_waypoints_get_the_name_of_the_nearest_town(tmp_path: Path) -> None:
    with TestClient(an_app(tmp_path, FakeRouter)) as app:
        answer = post(app, "/api/near", {"points": places(FAR, START, [9.5, 46.8])})
        assert answer.json() == {"names": ["Zürich", "Zürich", "Chur"]}
        for wrong in ([], places(START) * 51, [{"lon": 8.5, "lat": "x"}]):
            assert app.post("/api/near", json={"points": wrong}).status_code == 422


def test_qr14_impossible_dates_are_refused(tmp_path: Path) -> None:
    with TestClient(an_app(tmp_path, FakeRouter)) as app:
        for day in ("0001-01-01", "9999-12-31"):
            ride = {"stops": places(FAR, KLAUSEN), "date": day, "leave": "00:30"}
            assert post(app, "/api/rides", ride).status_code == 422


class Remembers(HourRouter):
    """Which roads each request wanted."""

    wanted: ClassVar[list[Roads]] = []

    def preferring(self, roads: Roads) -> Router:
        self.wanted.append(roads)
        return self


def test_fr6_every_request_uses_the_roads_that_the_rider_likes(tmp_path: Path) -> None:
    likes = {"curviness": "direct", "motorways": True, "tolls": False, "unpaved": True}
    a, b = {"lon": 8.5402, "lat": 47.3782}, {"lon": 8.9, "lat": 47.1}
    times = {"date": TOMORROW, "leave": "09:00", "back": "17:00"}
    bodies: dict[str, dict[str, object]] = {
        "/api/suggestions": RIDE,
        "/api/generated": RIDE,
        "/api/rides": {"stops": [a, b], **times},
        "/api/tracks": {"points": [[8.5402, 47.3782], [8.9, 47.1]]},
        "/api/shared-stops": {"stops": [a, b, a], "meeting": {"lon": 8.6, "lat": 47.3}, **times},
    }
    Remembers.wanted.clear()
    with TestClient(an_app(tmp_path, Remembers, stations=GRID)) as client:
        until_ready(client)
        for path, body in bodies.items():
            assert client.post(path, json=body).status_code == 200, path
        assert Remembers.wanted == []
        for path, body in bodies.items():
            Remembers.wanted.clear()
            assert client.post(path, json=body | {"roads": likes}).status_code == 200, path
            wanted = {Roads("direct", motorways=True, tolls=False, unpaved=True)}
            assert set(Remembers.wanted) == wanted, path


def test_fr17_the_limits_of_the_rider_reach_the_answer(tmp_path: Path) -> None:
    damp = replace(DRY, rain=0.4)
    app = an_app(tmp_path, FakeRouter, hour=damp)
    (strict,) = ask(app, date=TOMORROW).json()["loops"]
    app = an_app(tmp_path, FakeRouter, hour=damp)
    (relaxed,) = ask(app, date=TOMORROW, limits={"rain": 0.5}).json()["loops"]
    app = an_app(tmp_path, FakeRouter, hour=damp)
    (cold,) = ask(app, date=TOMORROW, limits={"rain": 0.5, "coldest": 40}).json()["loops"]
    forecasts = [one["forecast"] for one in (strict, relaxed, cold)]
    seen = [(one["outlook"], one["over"]) for one in forecasts]
    assert seen == [("over", ["rain"]), ("within", []), ("over", ["cold"])]


def test_fr5_rides_to_another_place_end_there(tmp_path: Path) -> None:
    end = {"lon": 9.1, "lat": 47.2}
    app = an_app(tmp_path, HourRouter, stations=GRID)
    with TestClient(app) as client:
        until_ready(client)
        found = client.post("/api/generated", json=RIDE | {"end": end}).json()["loops"]
        outside = RIDE | {"end": {"lon": 11.57, "lat": 48.13}}
        assert client.post("/api/generated", json=outside).status_code == 422
    assert "Direct way" in [one["name"] for one in found]
    assert len(found) > 1
    assert all(one["line"][-1] == [9.1, 47.2] for one in found)


def test_fr30_a_saved_ride_gets_an_outlook_for_each_day(tmp_path: Path) -> None:
    a, b = {"lon": 8.5402, "lat": 47.3782}, {"lon": 8.9, "lat": 47.0}
    today = date.fromisoformat(TOMORROW) - timedelta(days=1)
    days = [str(today + timedelta(days=i)) for i in (-1, 1, 2)]
    body = {"rides": [[a, b, a]], "days": days, "leave": "09:00", "back": "17:00"}
    damp = replace(DRY, rain=0.4, temperature=2.0)
    answer = post(an_app(tmp_path, FakeRouter, hour=damp), "/api/days", body).json()
    assert [one["date"] for one in answer] == days[1:]  # Yesterday is over.
    assert answer[0]["outlook"] == "over"
    assert answer[0]["warnings"] == ["ice", "unknown"]
    assert not answer[0]["is_closed"]
    relaxed = body | {"limits": {"rain": 0.5}}
    answer = post(an_app(tmp_path, FakeRouter, hour=damp), "/api/days", relaxed).json()
    assert answer[0]["outlook"] == "within"
    closed = content(status=PassStatus("closed", "https://x.ch/", date(2026, 1, 1), None))
    answer = post(an_app(tmp_path, FakeRouter, closed), "/api/days", body).json()
    assert answer[0]["is_closed"]
    backwards = body | {"leave": "17:00", "back": "09:00"}
    assert post(an_app(tmp_path, FakeRouter), "/api/days", backwards).status_code == 422
    too_many = body | {"days": [str(today + timedelta(days=i)) for i in range(6)]}
    assert post(an_app(tmp_path, FakeRouter), "/api/days", too_many).status_code == 422


class Spotty(FakeForecasts):
    """Dry weather, except in the north and on some days, given as offsets from today."""

    def __init__(self, north: Hour | None = DRY, **days: Hour | None) -> None:
        self.north = north
        self.days = {int(name[1:]): hour for name, hour in days.items()}
        self.calls = 0

    def get(self, cells: Collection[Cell], *_: datetime | None) -> dict[Cell, Forecast]:
        self.calls += 1
        midnight = datetime.now(ZoneInfo("Europe/Zurich")).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        found = {}
        for cell in cells:
            hours = {}
            for i in range(-24, 144):
                usual = self.north if centre_of(cell).lat > 47.2 else DRY
                hour = self.days.get(i // 24, usual)
                if hour:
                    hours[(midnight + timedelta(hours=i)).astimezone(UTC)] = hour
            found[cell] = Forecast(400.0, datetime.now(UTC), datetime.now(UTC), hours)
        return found


WET_HOUR = replace(DRY, rain=2.0, rain_probability=90.0)
# The first ride starts in the north. The second one stays in the south and crosses the pass.
SOUTH, NORTH, HOME = (
    {"lon": 8.9, "lat": 47.0},
    {"lon": 8.9, "lat": 47.4},
    {"lon": 8.6, "lat": 47.0},
)
SEVERAL = {"rides": [[NORTH, HOME, NORTH], [HOME, SOUTH, HOME]], "leave": "09:00", "back": "17:00"}


def days_from(count: int) -> list[str]:
    return [str(date.fromisoformat(TOMORROW) + timedelta(days=i)) for i in range(count)]


def with_weather(
    web_dir: Path,
    forecasts: FakeForecasts,
    first: Content | None = None,
    closed: Closure | None = None,
    router: Callable[[], Engine] | None = None,
    stations: Sequence[Station] = (),
) -> FastAPI:
    class Feed(NoClosures):
        current = (closed,) if closed else ()

    def load() -> Planner:
        store = FakeContent(first or content())
        engine = (router or FakeRouter)()
        return Planner(engine, AREA, store, forecasts, lambda _: 400.0, Feed(), stations)

    return create_app(web_dir, load)


def test_fr56_a_day_is_dry_if_one_of_the_rides_is_dry_all_the_way(tmp_path: Path) -> None:
    weather = Spotty(north=WET_HOUR, d2=WET_HOUR)
    body = SEVERAL | {"days": days_from(3)}
    answer = post(with_weather(tmp_path, weather), "/api/days", body).json()
    assert [one["outlook"] for one in answer] == ["dry", "over", "dry"]
    assert answer[1]["over"] == ["rain"]
    assert weather.calls == 3  # Once for each day, however many rides there are (C11).


def test_fr56_qr18_a_day_with_gaps_is_unknown(tmp_path: Path) -> None:
    weather = Spotty(d1=None, d2=replace(DRY, rain=None))
    body = SEVERAL | {"days": days_from(3)}
    answer = post(with_weather(tmp_path, weather), "/api/days", body).json()
    assert [one["outlook"] for one in answer] == ["unknown", "unknown", "dry"]


def test_fr56_a_day_names_the_danger_on_its_best_ride(tmp_path: Path) -> None:
    weather = Spotty(d1=replace(DRY, temperature=1.0), d2=replace(DRY, thunderstorm=True))
    body = SEVERAL | {"days": days_from(3)}
    answer = post(with_weather(tmp_path, weather), "/api/days", body).json()
    assert ["ice" in one["warnings"] for one in answer] == [True, False, False]
    assert ["storm" in one["warnings"] for one in answer] == [False, True, False]


def test_fr56_fr21_a_closed_ride_is_only_the_best_if_all_are_closed(tmp_path: Path) -> None:
    second = date.fromisoformat(TOMORROW) + timedelta(days=1)
    noon = datetime.combine(second, datetime.min.time(), UTC) + timedelta(hours=12)
    pass_closed = Closure((Point(8.9, 47.0),), noon, noon, NOW)
    app = with_weather(tmp_path, Spotty(north=WET_HOUR), closed=pass_closed)
    only = {"rides": [[HOME, SOUTH, HOME]]}
    with TestClient(app) as client:
        answer = post(client, "/api/days", SEVERAL | {"days": days_from(3)}).json()
        alone = post(client, "/api/days", SEVERAL | only | {"days": days_from(3)}).json()
    # On the second day, the dry ride is closed, so the wet one is the best.
    assert [one["outlook"] for one in answer] == ["dry", "over", "dry"]
    assert [one["is_closed"] for one in answer] == [False, False, False]
    assert [one["is_closed"] for one in alone] == [False, True, False]


def test_fr14_the_same_road_still_counts_on_another_day(tmp_path: Path) -> None:
    corner = {"lon": 8.6, "lat": 47.1}
    rides = {"rides": [[HOME, NORTH, HOME], [HOME, NORTH, corner, HOME], [HOME, NORTH]]}
    asked = SEVERAL | rides | {"date": TOMORROW}
    app = with_weather(tmp_path, Spotty(), router=HourRouter)
    loops = {one["id"]: one for one in post(app, "/api/day", asked).json()["loops"]}
    assert loops["0"]["dead_end_metres"] > 1000
    assert loops["1"]["dead_end_metres"] == loops["2"]["dead_end_metres"] == 0
    penalties = [loops[name]["forecast"]["rank"][-1] for name in "012"]
    assert penalties == [2, 0, 0]


def test_fr56_all_rides_of_the_list_on_another_day(tmp_path: Path) -> None:
    app = with_weather(tmp_path, Spotty(north=WET_HOUR))
    answer = post(app, "/api/day", SEVERAL | {"date": TOMORROW}).json()
    assert [one["id"] for one in answer["loops"]] == ["1", "0"]  # Places in the request
    assert [one["forecast"]["outlook"] for one in answer["loops"]] == ["dry", "over"]
    noon = datetime.fromisoformat(f"{TOMORROW}T12:00Z")
    app = with_weather(
        tmp_path, Spotty(north=WET_HOUR), closed=Closure((Point(8.9, 47.0),), noon, noon, NOW)
    )
    yesterday = SEVERAL | {"date": str(date.today() - timedelta(days=2))}
    with TestClient(app) as client:
        answer = post(client, "/api/day", SEVERAL | {"date": TOMORROW}).json()
        assert post(client, "/api/day", yesterday).status_code == 422
    assert [one["id"] for one in answer["loops"]] == ["0", "1"]
    assert answer["loops"][1]["passes"][0]["status"] == "closed"


def test_fr56_each_route_is_calculated_only_once_for_all_days(tmp_path: Path) -> None:
    routes = []

    class Counting(FakeRouter):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            routes.append(tuple(stops))
            return super().route(stops)

    with TestClient(an_app(tmp_path, Counting, hour=DRY)) as client:
        until_ready(client)
        routes.clear()
        post(client, "/api/days", SEVERAL | {"days": days_from(5)})
    assert len(routes) == 2


def test_fr56_only_rides_that_still_fit_count_for_today(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class AtTwo(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> "AtTwo":
            return cls(2027, 7, 3, 12, 2, tzinfo=UTC)  # 14:02 in Switzerland

    monkeypatch.setattr("dryline.web.datetime", AtTwo)
    a, near, far = {"lon": 8.5402, "lat": 47.3782}, {"lon": 8.6, "lat": 47.3}, SOUTH
    body = {"rides": [[a, far, a], [a, near, a]], "leave": "09:00", "back": "15:30"}
    answer = post(an_app(tmp_path, HourRouter), "/api/day", body | {"date": "2027-07-03"}).json()
    assert [one["id"] for one in answer["loops"]] == ["1"]
    answer = post(an_app(tmp_path, HourRouter), "/api/day", body | {"date": "2027-07-04"}).json()
    assert len(answer["loops"]) == 2


@pytest.mark.parametrize("path", ["/api/suggestions", "/api/generated"])
def test_fr56_qr2_the_days_use_what_the_search_knows_about_a_ride(
    tmp_path: Path, path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = {"spots": 0, "crossed_by": 0}

    def counted(name: str) -> None:
        real = getattr(planner, name)

        def work_out(*asked: object) -> object:
            calls[name] += 1
            return real(*asked)

        monkeypatch.setattr(planner, name, work_out)

    for name in calls:
        counted(name)
    asked = RIDE | NEAR | {"date": TOMORROW}
    with TestClient(an_app(tmp_path, HourRouter, hour=DRY, stations=GRID)) as client:
        assert post(client, path, asked).json()["loops"]
        before = calls["spots"]
        calls["spots"] = calls["crossed_by"] = 0
        answer = post(client, path, asked | {"days": days_from(3)}).json()
    assert len(answer["best_days"]) == 3
    assert calls == {"spots": before, "crossed_by": len(answer["loops"])}


@pytest.mark.parametrize("path", ["/api/suggestions", "/api/generated"])
def test_fr56_qr2_a_search_rates_the_days_without_new_routes(tmp_path: Path, path: str) -> None:
    made = 0
    broken = False

    class Counting(HourRouter):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            nonlocal made
            made += 1
            if broken and avoid:
                raise RoutingError
            return super().route(stops)

    evening = datetime.fromisoformat(f"{days_from(2)[1]}T00:00Z")

    class Feed(NoClosures):
        current: tuple[Closure, ...] = ()

    app = an_app(tmp_path, Counting, hour=DRY, closures=Feed(), stations=GRID)
    asked = RIDE | NEAR | {"date": TOMORROW}
    with TestClient(app) as client:
        plain = post(client, path, asked).json()
        assert not plain["best_days"]
        before, made = made, 0
        answer = post(client, path, asked | {"days": days_from(3)}).json()
        assert made <= before
        ids = [one["id"] for one in answer["loops"]]
        assert ids == [one["id"] for one in plain["loops"]] != []
        assert [one["date"] for one in answer["best_days"]] == days_from(3)
        # The same as for the same rides on their own
        stops = [
            [asked["start"], *({"lon": p["lon"], "lat": p["lat"]} for p in its), asked["start"]]
            for its in (loop["waypoints"] for loop in answer["loops"])
        ]
        times = {one: asked[one] for one in ("leave", "back", "max_riding_minutes")}
        body = {"rides": stops, "days": days_from(3), **times}
        assert [one | {"checked": None} for one in post(client, "/api/days", body).json()] == [
            one | {"checked": None} for one in answer["best_days"]
        ]
        assert post(client, path, asked | {"days": days_from(6)}).status_code == 422

        # A way around a road that closes on the second day needs a route. The loops don't.
        line = tuple(Point(*position) for position in answer["loops"][0]["line"][:2])
        Feed.current = (Closure(line, evening, None, NOW),)
        broken = True
        answer = post(client, path, asked | {"days": days_from(2)}).json()
        assert answer["loops"]
        assert answer["best_days"] is None


@pytest.mark.parametrize("path", ["/api/suggestions", "/api/generated"])
def test_qr9_qr2_a_hanging_weather_service_delays_a_search_only_once(
    tmp_path: Path, path: str
) -> None:
    together = threading.Barrier(4)  # The rides of the search, and the bar of three days

    class Hanging(FakeForecasts):
        def get(self, cells: Collection[Cell], *_: datetime | None) -> dict[Cell, Forecast]:
            together.wait(10)
            return {}

    app = with_weather(tmp_path, Hanging(), router=HourRouter, stations=GRID)
    asked = RIDE | NEAR | {"date": TOMORROW, "days": days_from(3)}
    answer = post(app, path, asked).json()
    assert answer["loops"]
    assert [one["outlook"] for one in answer["best_days"]] == ["unknown"] * 3


def test_fr56_qr18_the_danger_is_that_of_the_best_ride(tmp_path: Path) -> None:
    windy = replace(WET_HOUR, gusts=80.0)  # Only on the ride in the north, which is wet too
    icy = replace(DRY, temperature=1.0)
    body = SEVERAL | {"days": days_from(2)}
    answer = post(with_weather(tmp_path, Spotty(north=windy, d2=icy)), "/api/days", body).json()
    assert ["gusts" in one["warnings"] for one in answer] == [False, False]
    assert ["ice" in one["warnings"] for one in answer] == [False, True]


def test_fr56_fr22_a_status_that_expires_leaves_the_ride_out_unless_asked(tmp_path: Path) -> None:
    today, last = date.today(), date.fromisoformat(TOMORROW)
    store = content(status=PassStatus("open", "https://x.ch/", today, last))
    limit = {"max_riding_minutes": 400}
    app = with_weather(tmp_path, Spotty(north=WET_HOUR), store)
    with TestClient(app) as client:

        def outlooks(**more: object) -> list[str]:
            answer = post(client, "/api/days", SEVERAL | limit | {"days": days_from(2)} | more)
            return [one["outlook"] for one in answer.json()]

        assert outlooks(include_unknown=False) == ["dry", "over"]
        assert outlooks(include_unknown=True) == ["dry", "dry"]
        south = {"rides": [[HOME, SOUTH, HOME]], "include_unknown": False}
        assert outlooks(**south) == ["dry"]
        second = {"date": days_from(2)[1]}
        answer = post(client, "/api/day", SEVERAL | limit | second | {"include_unknown": False})
        assert [one["id"] for one in answer.json()["loops"]] == ["0"]
        assert [one["passes"] for one in answer.json()["unknown"]] == [["Klausen"]]
        assert post(client, "/api/day", SEVERAL | limit | second | south).status_code == 422


def test_fr56_fr2_a_ride_that_got_too_long_is_left_out(tmp_path: Path) -> None:
    b = {"lon": 8.9, "lat": 47.4}
    # About 1:50 and 0:55 of riding
    rides = {"rides": [[HOME, NORTH, HOME], [HOME, {"lon": 8.75, "lat": 47.2}, HOME]]}
    assert b == NORTH
    body = SEVERAL | rides | {"date": TOMORROW, "break_minutes": 0}
    with TestClient(an_app(tmp_path, HourRouter, hour=DRY)) as client:
        for more, ids in (
            ({"max_riding_minutes": 90}, ["1"]),
            ({"max_riding_minutes": 400, "back": "10:30"}, ["1"]),
            ({"max_riding_minutes": 400}, ["0", "1"]),
        ):
            loops = post(client, "/api/day", body | more).json()["loops"]
            assert sorted(one["id"] for one in loops) == ids, more


@pytest.mark.parametrize("long_first", [True, False])
def test_fr56_fr21_a_ride_after_the_day_does_not_change_the_statuses(
    tmp_path: Path, *, long_first: bool
) -> None:
    """The long ride ends after the pass closes in the evening. The others don't."""
    evening = datetime.fromisoformat(f"{TOMORROW}T12:00Z")
    closed = Closure((Point(8.9, 47.0),), evening, None, NOW)

    class Feed(NoClosures):
        current = (closed,)

    south, far = [HOME, SOUTH, HOME], [HOME, NORTH, HOME, NORTH, HOME, NORTH, HOME]
    rides = [far, south] if long_first else [south, far]
    body = SEVERAL | {"rides": rides, "date": TOMORROW, "back": "12:00", "break_minutes": 0}
    app = an_app(tmp_path, HourRouter, hour=DRY, closures=Feed())
    answer = post(app, "/api/day", body | {"max_riding_minutes": 400}).json()
    assert [one["id"] for one in answer["loops"]] == [str(rides.index(south))]
    assert answer["loops"][0]["passes"][0]["status"] == "unknown"


def test_fr56_a_ride_without_a_road_does_not_stop_the_others(tmp_path: Path) -> None:
    class NoWayNorth(FakeRouter):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            if any(stop.lat == NORTH["lat"] for stop in stops):
                raise NoRouteError
            return super().route(stops)

    with TestClient(an_app(tmp_path, NoWayNorth, hour=DRY)) as client:
        answer = post(client, "/api/day", SEVERAL | {"date": TOMORROW}).json()
        assert [one["id"] for one in answer["loops"]] == ["1"]
        only = SEVERAL | {"rides": SEVERAL["rides"][:1], "date": TOMORROW}
        assert post(client, "/api/day", only).status_code == 422


def test_fr56_qr14_qr26_all_rides_together_have_a_longest_length(tmp_path: Path) -> None:
    # About 700 km. The first two ways are about as long as a ride of 12 hours.
    far = [{"lon": 8.1, "lat": 46.6}, {"lon": 9.4, "lat": 47.5}] * 3
    with TestClient(an_app(tmp_path, FakeRouter, hour=DRY)) as client:
        body = SEVERAL | {"days": [TOMORROW]}
        assert post(client, "/api/days", body | {"rides": [far[:3]] * 50}).status_code == 200
        answer = post(client, "/api/days", body | {"rides": [far] * 26})
        assert (answer.status_code, answer.json()["detail"]) == (422, TOO_LONG)


def test_fr8_fr9_fr10_places_and_fuel_plan_in_answers(tmp_path: Path) -> None:
    # Ride on Saturday 2027-07-03 leaving 09:00 CEST, using HourRouter (real distances).
    # START -> FAR (~46 km) -> KLAUSEN (~54 km) -> START (~100 km)
    route_places = [
        Place("fuel", "Closed Fuel", Point(8.8, 47.0), "Mo-Fr 08:00-18:00"),
        Place("fuel", "Unknown Fuel", Point(8.9, 47.0), None),
        Place("rest_area", "Lake Rest", Point(8.8, 47.0), None),
    ]
    app = an_app(tmp_path, HourRouter, places=route_places)
    body = {
        "stops": places(START, FAR, KLAUSEN, START),
        "date": "2027-07-03",
        "leave": "09:00",
        "back": "17:00",
    }
    with TestClient(app) as client:
        # Without fuel: places still returned, fuel is null.
        (without,) = post(client, "/api/rides", body).json()["loops"]
        assert without["fuel"] is None
        by_name = {one["name"]: one for one in without["places"]}
        assert by_name["Closed Fuel"]["is_open"] is False
        assert by_name["Unknown Fuel"]["is_open"] is None
        assert by_name["Lake Rest"]["kind"] == "rest_area"

        # With fuel: full=100 km, remaining=80 km, reserve=0.2 -> usable from start = 60 km.
        # Ride is ~100 km. Closed Fuel at ~46 km is skipped; Unknown Fuel at ~54 km is chosen!
        with_fuel = post(
            client,
            "/api/rides",
            body | {"fuel": {"full_km": 100, "remaining_km": 80}},
        ).json()["loops"][0]
        assert with_fuel["fuel"] is not None
        assert with_fuel["fuel"]["gaps"] == []
        (stop_index,) = with_fuel["fuel"]["stops"]
        assert with_fuel["places"][stop_index]["name"] == "Unknown Fuel"

        # With fuel that cannot reach Unknown Fuel (~54 km): usable = 30 km -> gap reported.
        with_gap = post(
            client,
            "/api/rides",
            body | {"fuel": {"full_km": 100, "remaining_km": 50, "reserve": 0.2}},
        ).json()["loops"][0]
        assert with_gap["fuel"]["gaps"]
        assert with_gap["fuel"]["gaps"][0]["from_metres"] == 0.0

        # Also works on /api/suggestions
        (suggested,) = post(
            client,
            "/api/suggestions",
            RIDE | NEAR | {"fuel": {"full_km": 200, "remaining_km": 150}},
        ).json()["loops"]
        assert suggested["fuel"] is not None
        assert suggested["places"]


@pytest.mark.parametrize(
    "fuel",
    [
        {"full_km": 49, "remaining_km": 40},
        {"full_km": 1001, "remaining_km": 500},
        {"full_km": 200, "remaining_km": -1},
        {"full_km": 200, "remaining_km": 201},
        {"full_km": 200, "remaining_km": 100, "reserve": -0.01},
        {"full_km": 200, "remaining_km": 100, "reserve": 0.51},
    ],
)
def test_fr9_wrong_fuel_inputs_are_refused(tmp_path: Path, fuel: dict[str, object]) -> None:
    app = an_app(tmp_path, FakeRouter)
    with TestClient(app) as client:
        assert post(client, "/api/suggestions", RIDE | {"fuel": fuel}).status_code == 422
        ride = {"stops": places(START, FAR), "date": "2027-07-03", "leave": "09:00", "fuel": fuel}
        assert post(client, "/api/rides", ride).status_code == 422


class FakeRadar:
    def __init__(self, image: RadarImage | None) -> None:
        self.current = image


def test_fr19_qr9_radar_endpoints_answer_while_loading_and_cache(tmp_path: Path) -> None:
    gate = threading.Event()

    def slow_load() -> Planner:
        gate.wait(timeout=5)
        return a_planner(FakeRouter(), FakeContent(content()))

    now = datetime.now(UTC).replace(microsecond=0)
    png = b"\x89PNG\r\n\x1a\nfake"
    image = RadarImage(measured=now - timedelta(minutes=5), png=png)
    app = create_app(tmp_path, slow_load, radar=FakeRadar(image))
    try:
        with TestClient(app) as client:
            assert client.get("/api/ready").status_code == 503
            meta = client.get("/api/radar")
            assert meta.status_code == 200
            assert meta.headers["cache-control"] == "max-age=60"
            body = meta.json()
            assert body["is_old"] is False
            kind, content_ = body["image"].split(",")
            assert (kind, b64decode(content_)) == ("data:image/png;base64", png)
            assert body["corners"] == [list(corner) for corner in CORNERS]
            assert body["steps"] == [
                {"from": step.from_mm_h, "colour": step.colour} for step in RADAR_STEPS
            ]
            assert datetime.fromisoformat(body["measured"]) == image.measured
    finally:
        gate.set()


def test_qr18_radar_marks_old_after_20_min_and_503_after_60_min_or_missing(tmp_path: Path) -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    old_img = RadarImage(measured=now - timedelta(minutes=25), png=b"\x89PNG")
    expired_img = RadarImage(measured=now - timedelta(minutes=65), png=b"\x89PNG")

    with TestClient(
        create_app(
            tmp_path,
            lambda: a_planner(FakeRouter(), FakeContent(content())),
            radar=FakeRadar(old_img),
        )
    ) as client:
        res = client.get("/api/radar")
        assert res.status_code == 200
        assert res.json()["is_old"] is True

    for radar in (None, FakeRadar(None), FakeRadar(expired_img)):
        with TestClient(
            create_app(
                tmp_path, lambda: a_planner(FakeRouter(), FakeContent(content())), radar=radar
            )
        ) as client:
            res = client.get("/api/radar")
            assert res.status_code == 503
            assert res.json()["detail"] == "The rain radar isn't available right now."


def test_fr53_qr12_the_browser_gets_all_heights_at_once(tmp_path: Path) -> None:
    """So that it never has to say where the rider looks."""
    planner = a_planner(FakeRouter(), FakeContent(content()))
    with TestClient(create_app(tmp_path, lambda: planner)) as client:
        assert client.get("/api/heights").status_code == 503
        planner.grid = gzip.compress(b"grid" * 1000)
        answer = client.get("/api/heights")
        assert answer.content == b"grid" * 1000
        assert "max-age" in answer.headers["cache-control"]


def test_qr26_all_routes_are_calculated_in_the_three_threads(tmp_path: Path) -> None:
    """Also those that check whether a motorway station can be reached."""
    threads: list[str] = []

    class Watched(HourRouter):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            threads.append(threading.current_thread().name)
            return super().route(stops)

    app = an_app(tmp_path, Watched, places=[Place("fuel", "Shell", Point(*KLAUSEN), None)])
    body = {"stops": places(START, KLAUSEN), "date": "2027-07-03", "leave": "09:00"}
    with TestClient(app) as client:
        until_ready(client)
        threads.clear()
        post(client, "/api/rides", body | {"roads": {"motorways": True}})
    assert len(threads) > 1
    assert {name.split("_")[0] for name in threads} == {"route"}


def test_qr2_without_motorways_the_places_on_a_ride_dont_wait_for_the_route_threads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    threads: list[str] = []
    along = Planner.places_along

    def watched(self: Planner, legs: Sequence[Leg], roads: Roads) -> tuple[RoutePlace, ...]:
        threads.append(threading.current_thread().name.split("_")[0])
        return along(self, legs, roads)

    monkeypatch.setattr(Planner, "places_along", watched)
    app = an_app(tmp_path, HourRouter, places=[Place("fuel", "Shell", Point(*KLAUSEN), None)])
    body = {"stops": places(START, KLAUSEN), "date": "2027-07-03", "leave": "09:00"}
    with TestClient(app) as client:
        (loop,) = post(client, "/api/rides", body).json()["loops"]
    assert [one["name"] for one in loop["places"]] == ["Shell"]
    assert threads and "route" not in threads


def test_fr35_a_ride_that_was_updated_often_can_still_be_shared(tmp_path: Path) -> None:
    body: dict[str, object] = {
        "stops": places(START, KLAUSEN, START),
        "private": places(*[START] * 10),
    }
    body |= {"date": "2027-07-03", "leave": "09:00", "back": "17:00"}
    app = an_app(tmp_path, HourRouter, stations=GRID)
    assert post(app, "/api/shared-stops", body).status_code == 200


class FakeRain:
    def hours(self, now: datetime) -> dict[datetime, RainHour]:
        start = datetime(2027, 7, 3, 9, tzinfo=UTC)
        run, checked = start - timedelta(hours=9), start - timedelta(hours=1)
        return {
            start: RainHour(b"new", False, run, checked),
            start + timedelta(hours=1): RainHour(b"old", True, run, checked),
        }


def test_fr54_qr18_all_hours_of_a_ride_at_once_and_none_is_left_out(tmp_path: Path) -> None:
    def load() -> Planner:
        return a_planner(FakeRouter(), FakeContent(content()))

    path = "/api/rain-forecast?from=2027-07-03T11:20:00%2B02:00&to=2027-07-03T{}:00:00Z"
    with TestClient(create_app(tmp_path, load, rain=FakeRain())) as client:
        answer = client.get(path.format(11))
        assert answer.headers["cache-control"] == "no-store"  # One is unknown.
        assert client.get(path.format(10)).headers["cache-control"] == "max-age=300"
        hours = answer.json()["hours"]
        assert [(one["run"], one["checked"]) for one in hours] == [
            ("2027-07-03T00:00:00Z", "2027-07-03T08:00:00Z"),
            ("2027-07-03T00:00:00Z", "2027-07-03T08:00:00Z"),
            (None, None),
        ]
        assert [(one["start"], one["state"]) for one in hours] == [
            ("2027-07-03T09:00:00Z", "new"),
            ("2027-07-03T10:00:00Z", "old"),
            ("2027-07-03T11:00:00Z", "unknown"),
        ]
        images = [b64decode(one["image"].split(",")[1]) for one in hours]
        assert images == [b"new", b"old", NO_FORECAST]
        assert answer.json()["steps"][0]["from"] == 0.1
        assert client.get(path.format("08")).status_code == 422
        for last in ("2027-08-03T11:00:00Z", "9999-12-31T23:59:59Z", "2027-07-03T11:00:00"):
            assert client.get(f"{path.split('&')[0]}&to={last}").status_code == 422
        assert (
            client.get(
                "/api/rain-forecast?from=0001-01-01T00:00:00%2B14:00&to=0001-01-01T00:00:00%2B14:00"
            ).status_code
            == 422
        )
    with TestClient(create_app(tmp_path, load)) as client:
        assert client.get(path.format(11)).status_code == 503


def test_c7_fr43_only_the_hours_of_the_ride_and_the_day_before_have_to_be_the_newest(
    tmp_path: Path,
) -> None:
    asked: list[tuple[datetime | None, ...]] = []

    class Watching(FakeForecasts):
        def get(self, cells: Collection[Cell], *hours: datetime | None) -> dict[Cell, Forecast]:
            asked.append(hours)
            return super().get(cells)

    def load() -> Planner:
        return Planner(
            FakeRouter(), AREA, FakeContent(content()), Watching(DRY), lambda _: 1.0, NoClosures()
        )

    (loop,) = ask(create_app(tmp_path, load), date=TOMORROW).json()["loops"]
    assert loop["forecast"]["checked"]
    ((first, last),) = asked
    leave, back = (
        datetime.fromisoformat(f"{TOMORROW}T{RIDE[key]}").replace(tzinfo=ZoneInfo("Europe/Zurich"))
        for key in ("leave", "back")
    )
    assert (first, last) == (leave - timedelta(hours=24), back + timedelta(minutes=45))


def test_qr2_a_thinner_line_is_never_more_than_a_metre_off() -> None:
    chance = random.Random(1)
    bends = [
        (i / 5000, math.sin(i / 40) / 300 + chance.uniform(-1, 1) / 200_000) for i in range(900)
    ]
    line = [(round(8.5 + x, 5), round(47 + y, 5)) for x, y in bends]
    for one in (line, [*line, *reversed(line[:-1])]):  # Also there and back on the same road
        thin = _thin(one)
        assert len(thin) < len(one) / 2
        assert (thin[0], thin[-1]) == (one[0], one[-1])
        steps = iter(one)
        assert all(point in steps for point in thin)  # In the same order
        kept = [Point(*point) for point in thin]
        assert max(distance_to_line_metres(Point(*point), kept) for point in one) <= 1.01
    for short in ([], line[:1], line[:2]):
        assert _thin(short) == short


def simply_thinned(line: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """One piece after the other, which is slow."""
    east = 111_195 * math.cos(math.radians(line[0][1])) if line else 0.0
    flat = [(lon * east, lat * 111_195) for lon, lat in line]

    def off(point: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
        dx, dy = b[0] - a[0], b[1] - a[1]
        px, py = point[0] - a[0], point[1] - a[1]
        along = min(max((px * dx + py * dy) / (dx * dx + dy * dy or 1.0), 0.0), 1.0)
        return (px - along * dx) ** 2 + (py - along * dy) ** 2

    keep = {0, len(line) - 1} if line else set()
    pieces = [(0, len(line) - 1)]
    while pieces:
        first, last = pieces.pop()
        between = range(first + 1, last)
        farthest = max(between, key=lambda i: off(flat[i], flat[first], flat[last]), default=0)
        if farthest and off(flat[farthest], flat[first], flat[last]) > 1:
            keep.add(farthest)
            pieces += [(first, farthest), (farthest, last)]
    return [line[i] for i in sorted(keep)]


def test_qr2_a_line_is_thinned_like_with_the_simple_calculation() -> None:
    chance = random.Random(3)
    lines: list[list[tuple[float, float]]] = [[], [(8.5, 47.0)], [(8.5, 47.0)] * 9]
    for count in (2, 3, 5, 40, 400, 3000):
        lon, lat, line = 8.5, 47.0, []
        for _ in range(count):
            lon, lat = lon + chance.uniform(-1, 2) / 5000, lat + chance.uniform(-1, 1) / 5000
            line.append((round(lon, 5), round(lat, 5)))
        lines += [line, [*line, line[0]], [*line, *reversed(line)], line * 2]
    for line in lines:
        assert _thin(line) == simply_thinned(line)


OPEN_NOW = PassStatus("open", "https://x.ch", date(2027, 7, 1), date(2027, 7, 20))


def test_fr62_the_answer_says_what_is_missing_and_what_else_is_on_the_way(tmp_path: Path) -> None:
    base = content()
    others = {
        "furka": Pass("furka", "Furka", Point(8.7, 47.2), OPEN_NOW),
        "sattel": Pass("sattel", "Sattel", Point(8.62, 47.29), OPEN_NOW),
        "far": Pass("far", "Far", Point(9.9, 46.5), OPEN_NOW),
        "shut": Pass("shut", "Shut", Point(8.4, 47.1), SHUT),
    }
    store = replace(base, passes=base.passes | others)
    with TestClient(an_app(tmp_path, HourRouter, store)) as client:
        until_ready(client)

        def search(*passes: str, **more: object) -> dict[str, Any]:
            asked = RIDE | {"passes": passes} | more
            answer = client.post("/api/generated", json=asked)
            assert answer.status_code == 200, answer.text
            found: dict[str, Any] = answer.json()
            return found

        near = search("furka", "sattel")
        assert (near["needed"], near["not_usable"]) == (None, [])
        assert near["loops"][0]["missing"] == []
        only = search("furka", "shut")
        assert [one["name"] for one in only["not_usable"]] == ["Shut"]
        assert only["not_usable"][0]["source"] == "https://x.ch"
        assert all(one["missing"] == ["Shut"] for one in only["loops"])
        assert "Sattel" in {name for one in only["loops"] for name in one["also"]}
        assert not any("Furka" in one["also"] for one in only["loops"])
        # Only one of the two directions of each ride is left.
        ids = [one["id"].removesuffix("-back") for one in near["loops"]]
        assert len({*ids}) == len(ids)
        short = search("furka", "far", max_riding_minutes=120)
        assert short["needed"]["riding_seconds"] > 7200
        assert all(one["missing"] == ["Far"] for one in short["loops"])
        # Without chosen passes, nothing is said about them.
        usual = client.post("/api/generated", json=RIDE).json()
        assert all((one["missing"], one["also"]) == ([], []) for one in usual["loops"])
        for wrong in (
            {"passes": ["furka"], "end": {"lon": 9.1, "lat": 47.2}},
            {"passes": ["nowhere"]},
            {"passes": ["furka"] * 13},
        ):
            assert client.post("/api/generated", json=RIDE | wrong).status_code == 422


def test_fr62_fr56_the_days_are_only_for_the_directions_in_the_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rated: list[list[tuple[Point, ...]]] = []
    known: list[Ways] = []
    usual = Planner.own_on_days

    def spy(self: Planner, days: Any, *more: Any) -> Any:
        rated.append([ride.stops for ride in days[0]])
        known.append(more[1])
        return usual(self, days, *more)

    monkeypatch.setattr(Planner, "own_on_days", spy)
    base = content()
    others = {
        "furka": Pass("furka", "Furka", Point(8.7, 47.2), OPEN_NOW),
        "sattel": Pass("sattel", "Sattel", Point(8.62, 47.29), OPEN_NOW),
    }
    store = replace(base, passes=base.passes | others)
    with TestClient(an_app(tmp_path, HourRouter, store, stations=GRID)) as client:
        until_ready(client)
        asked = RIDE | {"passes": ["furka", "sattel", "klausen"], "days": days_from(3)}
        answer = client.post("/api/generated", json=asked).json()
    assert answer["best_days"]
    listed = [[(stop["lon"], stop["lat"]) for stop in one["waypoints"]] for one in answer["loops"]]
    assert sorted([(p.lon, p.lat) for p in stops[1:-1]] for stops in rated[0]) == sorted(listed)
    assert len(known[0]) == len(listed) > 1
    for legs, places in known[0].values():  # Each with its own places for the forecast
        assert places == tuple(spots(legs, lambda _: 400.0))
