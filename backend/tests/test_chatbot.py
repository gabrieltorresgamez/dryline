"""The entrance for chatbots (FR39, FR40, QR25)."""

import asyncio
import json
import subprocess
import sys
from base64 import urlsafe_b64decode
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from anyio import move_on_after
from fastapi.testclient import TestClient
from mcp.server.mcpserver.exceptions import ToolError
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send
from test_web import (
    OPEN_NOW,
    RIDE,
    SHUT,
    TOMORROW,
    WHEN,
    FakeContent,
    FakeRouter,
    HourRouter,
    a_planner,
    an_app,
    banned,
    content,
    days_from,
    until_ready,
)

from dryline.chatbot import (
    Chatbot,
    LinkRequest,
    TotalLimit,
    _chosen,
    _days,
    _next_five_minutes,
    _notes,
    _ride,
    to_link,
)
from dryline.core.closures import Closure, Disruption
from dryline.core.content import Pass, PassStatus
from dryline.core.planning import Ride
from dryline.core.routing import Leg, Point
from dryline.core.weather import Hour
from dryline.logs import set_up_logs
from dryline.planner import Found, Planner
from dryline.web import (
    DayAnswer,
    LoopAnswer,
    OwnRideRequest,
    PlaceAnswer,
    Position,
    SuggestionAnswer,
    SuggestionRequest,
)
from dryline.wording import opening_hours, outlook, warnings

PAGE = "https://dryline.example/"
SHARED = json.loads((Path(__file__).parent / "wording.json").read_text(encoding="utf-8"))
HEADERS = {"Accept": "application/json, text/event-stream"}
HOME = {"lon": 8.5402, "lat": 47.3782}
SHELL = {"name": "Shell", "lon": 8.8, "lat": 47.0}
STOPS = [
    HOME,
    {"lon": 8.8, "lat": 47.0},
    {"lon": 8.9, "lat": 47.1},
    {"lon": 9.0, "lat": 47.0},
    HOME,
]
WHOLE: dict[str, Any] = {"stops": STOPS, "date": "2027-07-03", "leave": "09:00", "back": "17:00"}

NEWEST = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"},
    "io.modelcontextprotocol/clientCapabilities": {},
}


@contextmanager
def a_chatbot(tmp_path: Path, calls: int = 100, **options: Any) -> Iterator[TestClient]:
    app = an_app(
        tmp_path,
        options.pop("router", FakeRouter),
        options.pop("content", None),
        mcp_calls_per_hour=calls,
        public_url=PAGE,  # type: ignore[arg-type]
        **options,
    )
    with TestClient(app, headers=HEADERS) as client:
        until_ready(client)
        yield client


def rpc(client: TestClient, method: str, params: dict[str, Any]) -> dict[str, Any]:
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    answer = client.post("/mcp", json=body)
    assert answer.status_code == 200, answer.text
    result: dict[str, Any] = answer.json()["result"]
    return result


def fails(client: TestClient, tool: str, arguments: dict[str, Any]) -> str:
    result = rpc(client, "tools/call", {"name": tool, "arguments": arguments})
    assert result["isError"]
    text: str = result["content"][0]["text"]
    return text


def call(client: TestClient, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    result = rpc(client, "tools/call", {"name": tool, "arguments": arguments})
    assert not result.get("isError"), result
    answer: dict[str, Any] = json.loads(result["content"][0]["text"])
    return answer


@pytest.mark.parametrize("case", SHARED["cases"], ids=lambda case: case["name"])
def test_fr40_the_chatbot_uses_the_words_of_the_app(case: dict[str, Any]) -> None:
    loop = LoopAnswer.model_validate(case["loop"])
    assert outlook(loop) == case["outlook"]
    assert [one._asdict() for one in warnings(loop)] == case["warnings"]


def test_fr40_the_chatbot_names_opening_hours_like_the_app() -> None:
    for case in SHARED["hours"]:
        assert opening_hours(PlaceAnswer.model_validate(case["place"])) == case["text"]


def test_fr40_fuel_stops_say_whether_they_are_open() -> None:
    fuel = {"places": [SHARED["hours"][0]["place"]], "fuel": {"stops": [0], "gaps": []}}
    loop = LoopAnswer.model_validate(SHARED["cases"][0]["loop"] | fuel)
    home = Position.model_validate(HOME)
    ride = _ride(loop, home, home, is_one_way=False, is_fixed=True)
    assert ride["fuel_stops"] == ["Shell, 1 km from the start. Opening hours unknown"]


def test_fr39_the_chatbot_makes_the_links_of_the_app() -> None:
    stops = [(8.75, 47.13), (8.851234, 46.87), (7.44, 46.95)]
    ride = LinkRequest.model_validate(
        {
            "stops": [HOME, STOPS[1]],
            "date": "2027-07-03",
            "leave": "09:00",
            "back": "17:00",
            "name": 'Über den Pass 🏍 "x"',
            "meeting": SHELL,
            "end": {"name": "Bern", "lon": 7.44, "lat": 46.95},
            "break_minutes": 0,
            "roads": {"curviness": "some", "motorways": True, "tolls": False, "unpaved": True},
        }
    )
    assert to_link(PAGE, ride, stops, time(10, 15), True, True) == SHARED["link"]
    ahead = ride.model_copy(update={"include_closed": True})
    assert to_link(PAGE, ahead, stops, time(10, 15), True, True) == SHARED["closed_link"]
    # One without closed passes needs no mark, and stays the same.
    assert to_link(PAGE, ahead, stops, time(10, 15), True, False) == SHARED["link"]


def test_qr25_it_is_off_by_default(tmp_path: Path) -> None:
    with TestClient(an_app(tmp_path, FakeRouter), headers=HEADERS) as client:
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        assert client.post("/mcp", json=body).status_code in (404, 405)
    code = "import sys, dryline.__main__; assert not any(m.startswith('mcp') for m in sys.modules)"
    subprocess.run([sys.executable, "-c", code], check=True)


def test_qr25_all_tools_are_read_only(tmp_path: Path) -> None:
    with a_chatbot(tmp_path) as client:
        tools = rpc(client, "tools/list", {})["tools"]
        assert [tool["name"] for tool in tools] == [
            "suggest_rides",
            "check_ride",
            "check_passes",
            "find_meeting_points",
            "create_link",
        ]
        assert all(tool["annotations"]["readOnlyHint"] for tool in tools)
        assert client.get("/mcp").status_code == 405
        hello = {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        }
        assert "Unknown" in rpc(client, "initialize", hello)["instructions"]


def test_qr25_all_chatbots_together_have_their_own_limit(tmp_path: Path) -> None:
    now = 0.0
    limit = TotalLimit(2, lambda: now)
    assert [limit.take() for _ in range(3)] == [True, True, False]
    now = 3600.0
    assert [limit.take() for _ in range(3)] == [True, True, False]

    with a_chatbot(tmp_path, calls=1) as client:
        call(client, "check_passes", {"date": "2027-07-03"})
        assert "Too many questions" in fails(client, "suggest_rides", {"ride": RIDE})
        # Riders in the app aren't affected.
        assert client.post("/api/suggestions", json=RIDE).status_code == 200


@pytest.mark.parametrize(
    ("tool", "change"),
    [
        ("suggest_rides", {"start": {"lon": 8.5, "lat": 95}}),
        ("suggest_rides", {"max_riding_minutes": 0}),
        ("suggest_rides", {"limits": {"rain": 51}}),
        ("suggest_rides", {"start": {"lon": 2.35, "lat": 48.85}}),
        ("check_ride", {"stops": [HOME] * 53}),
        ("check_ride", {"leave": "09:00+02:00"}),
        ("find_meeting_points", {"stops": [HOME]}),
        ("create_link", {"name": "x" * 81}),
        ("create_link", {"name": "  "}),
        ("create_link", {"end": None, "stops": STOPS[:-1]}),
    ],
)
def test_qr25_the_input_checks_are_those_of_the_app(
    tmp_path: Path, tool: str, change: dict[str, Any], capfd: pytest.CaptureFixture[str]
) -> None:
    good: dict[str, Any] = {
        "suggest_rides": RIDE,
        "create_link": {**WHOLE, "name": "Ride", "meeting": SHELL},
    }.get(tool, WHOLE)
    with a_chatbot(tmp_path) as client:
        set_up_logs()
        fails(client, tool, {"ride": {**good, **change}})
        too_large = client.post("/mcp", content=b"x" * 20_001)
        assert too_large.status_code == 413


def test_qr11_a_failure_is_logged_without_places(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    def broken(self: Planner, ride: Ride, *_: object) -> Found:
        raise RuntimeError(f"no way from {ride.start}")

    monkeypatch.setattr(Planner, "find", broken)
    with a_chatbot(tmp_path) as client:
        set_up_logs()
        answer = call(client, "suggest_rides", {"ride": RIDE})
        assert "Some rides are missing" in answer["notes"][0]
        fails(client, "8.5402", {})
    logged = "".join(capfd.readouterr())
    assert "a part of the rides can't be suggested" in logged
    assert "8.5" not in logged


def test_qr25_a_question_that_nobody_waits_for_still_counts_as_running(tmp_path: Path) -> None:
    running = most = 0

    async def slow(scope: Scope, receive: Receive, send: Send) -> None:
        nonlocal running, most
        running += 1
        most = max(most, running)
        await asyncio.sleep(0.05)
        running -= 1
        await JSONResponse({"detail": "x"}, 422)(scope, receive, send)

    async def ask() -> None:
        chatbot = Chatbot(slow, lambda: None, PAGE, "", 100)
        ride = OwnRideRequest.model_validate(WHOLE)

        async def impatient() -> None:
            with move_on_after(0.01), suppress(ToolError):
                await chatbot.check_ride(ride)

        for _ in range(3):
            await asyncio.gather(impatient(), impatient())

    asyncio.run(ask())
    assert most == 1


def test_qr25_no_connection_stays_open(tmp_path: Path) -> None:
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "subscriptions/listen",
        "params": {"notifications": {"toolsListChanged": True}, "_meta": NEWEST},
    }
    headers = {"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "subscriptions/listen"}
    with a_chatbot(tmp_path) as client:
        assert "not found" in client.post("/mcp", json=body, headers=headers).text


def test_qr25_chatbots_do_not_use_up_a_limit_for_each_other(tmp_path: Path) -> None:
    """Two requests inside the app for each question. Only the questions count."""
    with a_chatbot(tmp_path, requests_per_minute=5) as client:
        for _ in range(5):
            notes = call(client, "suggest_rides", {"ride": RIDE})["notes"]
            assert not any("Some rides are missing" in note for note in notes)
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        assert client.post("/mcp", json=body).status_code == 429


def test_fr39_a_meeting_time_exists_when_the_clocks_change() -> None:
    before = datetime(2027, 3, 28, 0, 58, tzinfo=UTC)
    assert _next_five_minutes(before) == time(3, 0)
    assert _next_five_minutes(before - timedelta(minutes=3)) == time(1, 55)


def test_fr39_a_meeting_after_midnight_is_refused(tmp_path: Path) -> None:
    ride = {**WHOLE, "leave": "23:58", "back": "23:59", "name": "x", "meeting": SHELL}
    with a_chatbot(tmp_path) as client:
        assert "on the next day" in fails(client, "create_link", {"ride": ride})


def test_qr25_other_websites_cannot_use_it(tmp_path: Path) -> None:
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    with a_chatbot(tmp_path) as client:
        evil = client.post("/mcp", json=body, headers={"Origin": "https://evil.example"})
        assert evil.status_code == 403
        own = client.post("/mcp", json=body, headers={"Origin": PAGE.rstrip("/")})
        assert own.status_code == 200


def test_fr2_a_loop_says_how_far_it_goes_there_and_back() -> None:
    home = Position.model_validate(HOME)
    for metres, expected in ((6200.0, "6 km there and back on the same road"), (0.0, None)):
        loop = LoopAnswer.model_validate(SHARED["cases"][0]["loop"] | {"dead_end_metres": metres})
        ride = _ride(loop, home, home, is_one_way=False, is_fixed=True)
        assert ride.get("dead_end") == expected


def test_fr40_suggestions_are_those_of_the_app(tmp_path: Path) -> None:
    with a_chatbot(tmp_path) as client:
        answer = call(client, "suggest_rides", {"ride": RIDE})
        (loop,) = client.post("/api/suggestions", json=RIDE).json()["loops"]
    ride = next(one for one in answer["rides"] if one["name"] == loop["name"])
    assert [one["title"] for one in ride["warnings"]] == [
        "Pass status unknown",
        "Incomplete forecast",
    ]
    assert "No forecast is available yet" in ride["summary"]
    assert ride["passes"] == [{"name": "Klausen", "status": "unknown"}]
    assert ride["stops"] == [HOME, *loop["waypoints"], HOME]
    assert any("closed roads isn't available" in note for note in answer["notes"])
    # C3 and C10
    credits = " ".join(answer["credits"])
    for name in ("OpenStreetMap", "swisstopo", "Open-Meteo", "MeteoSwiss", "FEDRO", "CC BY-SA"):
        assert name in credits
    assert answer["source_code"] == "https://github.com/gabrieltorresgamez/dryline"


def test_fr40_what_is_left_out_is_named(tmp_path: Path) -> None:
    careful = {**RIDE, "include_unknown": False}
    with a_chatbot(tmp_path) as client:
        notes = " ".join(call(client, "suggest_rides", {"ride": careful})["notes"])
    assert "whether these passes are open: Klausen" in notes
    closed = content(status=PassStatus("closed", "https://x.ch", date(2027, 1, 1)))
    with a_chatbot(tmp_path, content=closed) as client:
        notes = " ".join(call(client, "suggest_rides", {"ride": RIDE})["notes"])
    assert (
        "Left out: Test loop. Klausen is closed, as of 1 January 2027, source: https://x.ch."
        in notes
    )


def test_fr40_the_age_of_all_data_is_named(tmp_path: Path) -> None:
    class OldFeed:
        disruptions: tuple[Disruption, ...] = ()
        current: tuple[Closure, ...] = ()
        checked = datetime.now(UTC) - timedelta(hours=4)

    tomorrow = (datetime.now(UTC) + timedelta(days=1)).date().isoformat()
    rain = Hour(1.5, 80.0, 12.0, 20.0, False)
    with a_chatbot(tmp_path, closures=OldFeed(), hour=rain) as client:
        answer = call(client, "check_ride", {"ride": {**WHOLE, "date": tomorrow}})
    assert "Over your limit: rain from" in answer["ride"]["summary"]
    assert answer["ride"]["forecast_fetched"]
    assert answer["ride"]["weather"][0]["rain_mm_per_h"] == 1.5
    assert any("This list is old" in note for note in answer["notes"])


def test_fr39_a_pass_is_only_open_with_a_source(tmp_path: Path) -> None:
    ask = {"date": "2027-07-03", "names": ["klaus", "Pragel"]}
    with a_chatbot(tmp_path) as client:
        answer = call(client, "check_passes", ask)
        (klausen,) = answer["passes"]
        assert klausen["status"] == "unknown"
        assert "doesn't know a pass called 'Pragel'" in answer["notes"][0]
        assert any("Unknown means" in note for note in answer["notes"])
    status = PassStatus("open", "https://example.org/", date(2027, 7, 1), date(2027, 7, 20))
    with a_chatbot(tmp_path, content=content(status=status)) as client:
        (klausen,) = call(client, "check_passes", ask)["passes"]
        assert klausen["status"] == "open"
        assert klausen["source"] == "https://example.org/"
        assert (klausen["as_of"], klausen["valid_until"]) == ("2027-07-01", "2027-07-20")
        later = call(client, "check_passes", {"date": "2027-08-01"})["passes"]
        assert later[0]["status"] == "unknown"


def test_fr39_a_link_starts_at_the_meeting_point_and_needs_the_warnings_confirmed(
    tmp_path: Path,
) -> None:
    ride = {**WHOLE, "name": "Sunday", "meeting": SHELL}
    with a_chatbot(tmp_path) as client:
        (shell,) = call(client, "find_meeting_points", {"ride": WHOLE})["meeting_points"]
        assert (shell["name"], shell["warning"]) == ("Shell", None)
        first = call(client, "create_link", {"ride": ride})
        assert first["link"] is None
        titles = [one["title"] for one in first["warnings"]]
        assert titles == ["Pass status unknown", "Incomplete forecast"]
        some = call(client, "create_link", {"ride": {**ride, "confirmed_warnings": titles[:1]}})
        assert some["link"] is None  # QR19
        answer = call(client, "create_link", {"ride": {**ride, "confirmed_warnings": titles}})
        home = fails(client, "create_link", {"ride": {**ride, "meeting": {"name": "x", **HOME}}})
    assert answer["link"].startswith(f"{PAGE}#ride=2.")
    assert answer["forecast_fetched"] is None
    assert answer["leave_own_start_by"] == "09:04"  # A minute away, and everyone leaves at 09:05.
    assert "others don't see it" in home


def test_fr35_a_link_never_contains_the_start(tmp_path: Path) -> None:
    ride = {**WHOLE, "name": "Sunday", "meeting": SHELL}
    ride["confirmed_warnings"] = ["Incomplete forecast", "Pass status unknown"]
    with a_chatbot(tmp_path) as client:
        link = call(client, "create_link", {"ride": ride})["link"]
    text = link.split(".")[-2]
    shared = json.loads(urlsafe_b64decode(text + "=" * (-len(text) % 4)))
    assert shared[1] == "Shell"
    assert shared[6] is True  # Its stops come from a published loop, which has to be credited.
    assert shared[8][:2] == [880000, 4700000]
    assert not {854020, 4737820} & set(shared[8])


def test_c3_a_start_on_a_published_loop_does_not_make_it_that_loop(tmp_path: Path) -> None:
    corner, other = STOPS[1], {"lon": 8.85, "lat": 47.05}
    ride = {**WHOLE, "stops": [corner, other, STOPS[0], corner], "name": "x"}
    ride |= {"meeting": {"name": "Station", **other}}
    ride["confirmed_warnings"] = ["Incomplete forecast", "Pass status unknown"]
    with a_chatbot(tmp_path) as client:
        link = call(client, "create_link", {"ride": ride})["link"]
    text = link.split(".")[-2]
    assert json.loads(urlsafe_b64decode(text + "=" * (-len(text) % 4)))[6] is False


def test_c3_a_ride_over_a_pass_does_not_count_as_a_published_loop() -> None:
    base = content()
    first, second, third = (stop.point for stop in base.loops["test"].waypoints)
    on_pass = replace(base.passes["klausen"], point=first)
    store = FakeContent(replace(base, passes={"klausen": on_pass}))
    assert a_planner(FakeRouter(), store).published_stops() == (
        frozenset({second, third}),
        frozenset({first}),
    )


class AroundIt(FakeRouter):
    """Over the pass, or around it if it has to be avoided."""

    detours = 0

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        AroundIt.detours += bool(avoid)
        over = Point(8.9, 47.2 if avoid else 47.0)
        return tuple(Leg(1000.0, 60.0, (a, over, b)) for a, b in pairwise(stops))


def test_fr61_fr40_the_chatbot_says_when_a_pass_is_banned(tmp_path: Path) -> None:
    sunday = {"date": "2027-07-04"}
    with a_chatbot(tmp_path, content=banned()) as client:
        ride = {"start": HOME, "leave": "09:00", "back": "17:00", "max_riding_minutes": 360}
        ride["include_unknown"] = True
        notes = call(client, "suggest_rides", {"ride": ride | sunday})["notes"]
        assert (
            f"The rides avoid Klausen, which is closed to motorcycles {WHEN}, as of "
            "2 January 2027, source: https://x.ch. The first day without this ban is 5 July 2027, "
            "but the pass can still be closed for other reasons then." in notes
        )
        assert any(f"Klausen is closed to motorcycles {WHEN}" in note for note in notes[:1])
        over = [{"lon": 8.8, "lat": 47.0}, {"lon": 9.0, "lat": 47.0}]
        checked = call(client, "check_ride", {"ride": WHOLE | sunday | {"stops": over}})["ride"]
        assert checked["warnings"][0]["title"] == "Closed when you get there"
        assert checked["passes"][0]["closed_to_motorcycles"] == WHEN
        (one,) = call(client, "check_passes", sunday)["passes"]
        assert (one["status"], one["closed_to_motorcycles"]) == ("unknown", WHEN)
        assert (one["ban_as_of"], one["ban_source"]) == ("2027-01-02", "https://x.ch")
        (one,) = call(client, "check_passes", {"date": "2027-07-03"})["passes"]
        assert "closed_to_motorcycles" not in one
    with a_chatbot(tmp_path, content=banned(SHUT)) as client:
        notes = call(client, "suggest_rides", {"ride": ride | sunday})["notes"]
        both = "Klausen, which is closed, as of 1 January 2027, source: https://x.ch, and closed to"
        assert any(both in note for note in notes)
        # Planning ahead doesn't end a ban.
        chosen = call(client, "suggest_rides", {"ride": ride | sunday, "passes": ["Klausen"]})
        assert chosen["not_usable"][0]["closed_to_motorcycles"] == WHEN
        assert not any("include_closed" in note for note in chosen["notes"])
    with a_chatbot(tmp_path, router=AroundIt, content=banned()) as client:
        checked = call(client, "check_ride", {"ride": WHOLE | sunday | {"stops": over}})["ride"]
        assert (checked["passes"], checked["goes_around"][0]["name"]) == ([], "Klausen")


def test_fr21_fr40_qr19_a_link_stays_on_a_closed_pass_only_if_asked_and_confirmed(
    tmp_path: Path,
) -> None:
    ride = {**WHOLE, "name": "Sunday", "meeting": SHELL}
    ahead = {**ride, "include_closed": True}
    with a_chatbot(tmp_path, router=AroundIt, content=content(status=SHUT)) as client:

        def link(ride: dict[str, Any], *confirmed: str) -> dict[str, Any]:
            return call(
                client, "create_link", {"ride": {**ride, "confirmed_warnings": list(confirmed)}}
            )

        checked = call(client, "check_ride", {"ride": {**WHOLE, "include_closed": True}})["ride"]
        assert checked["passes"][0]["status"] == "closed"
        around = link(ride, "Incomplete forecast")
        assert "Closed" not in [one["title"] for one in around["warnings"]]
        asked = link(ahead, "Incomplete forecast")
        assert (asked["link"], asked["warnings"][0]["title"]) == (None, "Closed")
        AroundIt.detours = 0
        over = link(ahead, "Incomplete forecast", "Closed")
        assert AroundIt.detours == 0  # Also on the way to the meeting point
        asked = {"ride": {**WHOLE, "include_closed": True}}
        assert call(client, "find_meeting_points", asked)["meeting_points"][0]["name"] == "Shell"
    # Only a ride over something closed needs the mark.
    is_open = PassStatus("open", "https://x.ch", date(2027, 7, 1), date(2027, 7, 20))
    with a_chatbot(tmp_path, router=AroundIt, content=content(status=is_open)) as client:
        unmarked = link(ahead, "Incomplete forecast")
    shared = []
    for answer in (around, over, unmarked):
        text = answer["link"].split(".")[-2]
        shared.append(json.loads(urlsafe_b64decode(text + "=" * (-len(text) % 4))))
    assert [one[9:] for one in shared] == [[], [True], []]


def a_loop(
    name: str, *rank: float, status: str = "open", closed_road: dict[str, Any] | None = None
) -> dict[str, Any]:
    base: dict[str, Any] = SHARED["cases"][0]["loop"]
    klausen = {"name": "Klausen", "source": None, "date": None, "expires": None, "lon": 8.9}
    return base | {
        "name": name,
        "closed_road": closed_road,
        "passes": [klausen | {"lat": 47.0, "status": status}],
        "forecast": base["forecast"] | {"rank": list(rank)},
    }


def a_day(day: str, *rank: float, **more: Any) -> dict[str, Any]:
    usual = {"outlook": "dry", "over": [], "is_sunny": False, "is_closed": False, "warnings": []}
    at = "2027-07-03T07:00:00Z"
    return usual | {"date": day, "departure": at, "checked": at, "rank": list(rank)} | more


def an_answer(
    loops: list[dict[str, Any]], best_days: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    nothing: dict[str, Any] = {"shortest": None, "closed": [], "unknown": [], "passes_closed": []}
    known = {"avoids_unknown": False, "available": 1, "closures_checked": None}
    return nothing | known | {"loops": loops, "best_days": best_days}


def test_fr40_closed_rides_come_after_all_others_before_the_list_is_cut() -> None:
    closed = [a_loop(f"Closed {i}", 0, i, status="closed") for i in range(4)]
    road = {"metres": 1000, "updated": "2027-07-01T07:00:00Z", "is_part_time": False}
    closed.append(a_loop("Closed road", 0, 0, closed_road=road))
    answers = {
        "/api/suggestions": an_answer(closed),
        "/api/generated": an_answer([a_loop("Wet", 2, 5)]),
    }

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        await JSONResponse(answers[scope["path"]])(scope, receive, send)

    chatbot = Chatbot(app, lambda: None, PAGE, "", 100)
    found = asyncio.run(chatbot.suggest_rides(SuggestionRequest.model_validate(RIDE)))
    names = [one["name"] for one in found["rides"]]
    assert names == ["Wet", "Closed 0", "Closed road", "Closed 1", "Closed 2"]
    assert "days" not in found


def test_fr56_fr40_the_better_ride_of_both_searches_counts_for_each_day() -> None:
    first, second, third, fourth = (f"2027-07-0{i}" for i in range(3, 7))
    picked = an_answer(
        [a_loop("a", 0)],
        [
            a_day(first, 2, 1, outlook="over", over=["rain", "cold"]),
            a_day(second, 0, is_closed=True),
            a_day(third, 0, is_closed=True, warnings=["ice"]),
        ],
    )
    made = an_answer(
        [a_loop("b", 0)],
        [a_day(first, 2, 0, outlook="within"), a_day(second, 1, outlook="unknown", checked=None)],
    )
    asked = [date.fromisoformat(day) for day in (first, second, third, fourth, first)]
    parts = [SuggestionAnswer.model_validate(one) for one in (picked, made)]
    days, notes = _days(asked, parts)
    assert [(one["date"], one["weather"], one["is_closed"]) for one in days] == [
        (first, "Within the limits", False),
        (second, "Unknown, so it may rain", False),
        (third, "Dry", True),
    ]
    assert days[2]["warnings"] == ["Closed", "Ice possible"]
    assert days[0]["forecast_still_newest_at"] == "Saturday 3 July, 09:00"  # QR7
    assert days[1]["forecast_still_newest_at"] is days[1]["best_departure"] is None
    assert len(notes) == 1
    assert "No rating for 6 July 2027" in notes[0]
    assert _days(asked[:1], parts[:1])[0][0]["weather"] == "Over the limits: rain, cold"


def test_fr56_the_chatbot_says_if_days_could_not_be_rated() -> None:
    day = "2027-07-03"
    failed = SuggestionAnswer.model_validate(an_answer([a_loop("a", 0)]))
    rated = SuggestionAnswer.model_validate(an_answer([a_loop("b", 0)], [a_day(day, 0)]))
    empty = SuggestionAnswer.model_validate(an_answer([], []))
    asked = [DayAnswer.model_validate(a_day(day, 0)).date]
    assert _days(asked, [failed, empty]) == (
        [],
        ["The days couldn't be rated. Try again later."],
    )
    days, notes = _days(asked, [failed, rated])
    assert (len(days), "Some rides couldn't be rated" in notes[0]) == (1, True)
    # Nobody knows whether one of the rides that weren't rated fits on the second day.
    later = date(2027, 7, 4)
    assert (
        "4 July 2027: some rides couldn't be rated" in _days([*asked, later], [failed, rated])[1][1]
    )
    assert "no ride was found" in _days(asked, [empty])[1][0]
    assert _days([], [failed]) == ([], [])


def test_fr56_the_days_come_with_the_rides(tmp_path: Path) -> None:
    dry = Hour(0.0, 0.0, 15.0, 20.0, False)
    ride = {**RIDE, "date": TOMORROW, "days": days_from(2)}
    with a_chatbot(tmp_path, hour=dry) as client:
        answer = call(client, "suggest_rides", {"ride": ride})
    assert [one["date"] for one in answer["days"]] == days_from(2)
    assert answer["days"][0]["weather"] == "Dry"
    assert answer["days"][0]["warnings"][0] == "Pass or high road with unknown status"
    yesterday = date.today() - timedelta(days=2)
    with a_chatbot(tmp_path, hour=dry) as client:
        answer = call(client, "suggest_rides", {"ride": {**ride, "days": [str(yesterday)]}})
    assert answer["days"] == []
    assert any("the day is over" in note for note in answer["notes"])


def test_fr62_fr40_the_chatbot_gets_the_ways_of_the_app(tmp_path: Path) -> None:
    base = content()
    others = {
        "furka": Pass("furka", "Furka", Point(8.7, 47.2), OPEN_NOW),
        "sattel": Pass("sattel", "Sattel", Point(8.62, 47.29), OPEN_NOW),
        "far": Pass("far", "Far", Point(9.9, 46.5), OPEN_NOW),
        "shut": Pass("shut", "Shut", Point(8.4, 47.1), SHUT),
    }
    store = replace(base, passes=base.passes | others)
    short = RIDE | {"max_riding_minutes": 120}
    with a_chatbot(tmp_path, router=HourRouter, content=store) as client:
        for ride, names, ids in (
            (RIDE, ["Sattel", "FURKApass"], ["furka", "sattel"]),
            (RIDE, ["Furka", "Shut"], ["shut", "furka"]),
            (short, ["Far", "Furka"], ["furka", "far"]),
        ):
            answer = call(client, "suggest_rides", {"ride": ride, "passes": names})
            app = client.post("/api/generated", json=ride | {"passes": ids}).json()
            assert app["loops"]
            assert [
                (one["name"], one.get("missing_passes", []), one.get("also_on_the_way", []))
                for one in answer["rides"]
            ] == [(one["name"], one["missing"], one["also"]) for one in app["loops"]]
            assert [[stop["lon"] for stop in one["stops"][1:-1]] for one in answer["rides"]] == [
                [stop["lon"] for stop in one["waypoints"]] for one in app["loops"]
            ]
            for told, loop in zip(answer["rides"], app["loops"], strict=True):
                its = warnings(LoopAnswer.model_validate(loop))
                assert told["warnings"] == [one._asdict() for one in its]
            notes = " ".join(answer["notes"])
            assert ("don't all fit. Together, they need" in notes) == bool(app["needed"])
            if "Shut" in names:
                assert answer["not_usable"] == [
                    {
                        "name": "Shut",
                        "status": "closed",
                        "as_of": SHUT.date.isoformat(),
                        "source": "https://x.ch",
                    }
                ]
                assert "No ride goes over Shut" in notes
                assert "With include_closed" in notes
            else:
                assert answer["not_usable"] == []
        far = RIDE | {"max_riding_minutes": 5}
        notes = " ".join(call(client, "suggest_rides", {"ride": far, "passes": ["Far"]})["notes"])
        assert "Leave earlier, or ride longer." in notes
        assert "Each ride names" not in notes
        usual = call(client, "suggest_rides", {"ride": RIDE})
        assert "not_usable" not in usual
        assert not any(
            "missing_passes" in one or "also_on_the_way" in one for one in usual["rides"]
        )


def test_fr62_fr40_the_chatbot_names_passes_without_a_way() -> None:
    needed = {"riding_seconds": 7200, "break_seconds": 900}
    answer = an_answer([]) | {"unreachable": ["Furka"], "needed": needed}
    notes = " ".join(_notes(SuggestionAnswer.model_validate(answer)))
    assert "no open road from the start to Furka." in notes
    assert "The other chosen passes don't all fit. Together, they need 2 h of riding" in notes


def test_fr62_fr39_a_name_is_never_guessed_or_left_out(tmp_path: Path) -> None:
    known = {
        "ricken": "Ricken",
        "oberricken": "Oberricken",
        "oberer-hauenstein": "Oberer Hauenstein",
        "unterer-hauenstein": "Unterer Hauenstein",
        "bruenig": "Br\u00fcnig",
        "schwaegalp": "Schw\u00e4galp",
    }
    assert _chosen(["Rickenpass", "ricken", "Brunig Pass", "Bruenig"], known) == [
        "ricken",
        "bruenig",
    ]
    assert _chosen(["Unterer"], known) == ["unterer-hauenstein"]
    with pytest.raises(ToolError) as several:
        _chosen(["Ricken", "Hauenstein", "Brinig"], known)
    assert "'Hauenstein' can mean several passes, such as Oberer Hauenstein, Unterer" in str(
        several.value
    )
    assert "a pass called 'Brinig'. The closest names are Br\u00fcnig." in str(several.value)
    # A part of a word can be another pass.
    more = known | {"san-bernardino": "San Bernardino", "passwang": "Passwang"}
    for part, meant in (("Bernard", "San Bernardino"), ("Pass", "Passwang")):
        with pytest.raises(ToolError, match=f"closest names are {meant}"):
            _chosen([part], more)
    for nothing in ("Stelvio", "\U0001f3cd"):
        with pytest.raises(ToolError, match="doesn't know a pass called"):
            _chosen([nothing], known)


def test_fr62_qr25_qr11_the_passes_are_checked_and_not_logged(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    with a_chatbot(tmp_path) as client:
        set_up_logs()
        fails(client, "suggest_rides", {"ride": RIDE, "passes": ["Klausen"] * 13})
        fails(client, "suggest_rides", {"ride": RIDE, "passes": ["  "]})
        end = {"lon": 9.1, "lat": 47.2}
        text = fails(client, "suggest_rides", {"ride": RIDE | {"end": end}, "passes": ["Klausen"]})
        assert "only be chosen for round trips" in text
        inside = fails(client, "suggest_rides", {"ride": RIDE | {"passes": ["Klausen"]}})
        assert "beside ride, not inside it" in inside
        assert "Secretpass" in fails(
            client, "suggest_rides", {"ride": RIDE, "passes": ["Secretpass"]}
        )
    assert "Secret" not in "".join(capfd.readouterr())
