import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from test_generating import CLOSED, OPEN, START, RoadsToTheWest, StraightRoads, search

from dryline.adapters import processes
from dryline.adapters.two_at_once import TwoAtOnce
from dryline.adapters.ways import WithKeptWays
from dryline.core.generating import Shown
from dryline.core.routing import Leg, NoRouteError, Point, Roads, Router

A, B = Point(START.lon + 0.21, START.lat + 0.05), Point(START.lon - 0.17, START.lat + 0.13)


class Engine(StraightRoads):
    def __init__(self) -> None:
        super().__init__()
        self.threads: set[int] = set()

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        self.threads.add(threading.get_ident())
        return super().route(stops, avoid)

    def preferring(self, roads: Roads) -> Router:
        return RoadsToTheWest()


def shown() -> list[Shown]:
    return [
        Shown(one.loop.name, tuple(leg.line[-1] for leg in one.legs[:-1]))
        for one in search(5).fitting
    ]


@pytest.mark.parametrize(
    "asked",
    [
        {"hours": 3},
        {"hours": 5, "passes": [(A, OPEN), (B, CLOSED)]},
        {"hours": 5, "passes": [(A, OPEN), (B, None)]},
        {"hours": 7, "passes": [(A, OPEN), (B, None)], "include_unknown": True},
        {"hours": 4, "end": Point(START.lon + 0.5, START.lat + 0.1)},
        {"hours": 5, "shown": True},
    ],
)
def test_qr2_fr2_two_routes_at_once_give_the_same_rides(asked: dict[str, Any]) -> None:
    if "shown" in asked:
        asked = asked | {"shown": shown()}
    engine, before = Engine(), Engine()
    expected = search(**asked, router=before)
    assert expected.fitting
    assert search(**asked, router=TwoAtOnce(engine)) == expected
    assert len(engine.threads - {threading.get_ident()}) == 2
    assert engine.asked < 1.1 * before.asked  # Few are for nothing.


def test_qr3_one_route_at_a_time_while_others_wait() -> None:
    engine = Engine()
    router = TwoAtOnce(engine)
    router.is_alone = False
    assert search(5, router=router) == search(5)
    assert engine.threads == {threading.get_ident()}


def test_qr2_calculates_two_ways_at_the_same_time() -> None:
    both = threading.Barrier(2)

    class Waits(Engine):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            both.wait(10)
            return super().route(stops, avoid)

    router = TwoAtOnce(Waits())
    router.expect([(START, A), (START, B)])
    assert router.route((START, A)) == Engine().route((START, A))


def test_qr2_a_way_that_was_expected_is_only_used_if_it_fits() -> None:
    engine = Engine()
    router = TwoAtOnce(engine)
    router.expect([(START, A), (START, A)])
    middle = Point((START.lon + A.lon) / 2, (START.lat + A.lat) / 2)
    assert router.route((START, A)) == Engine().route((START, A))
    assert engine.asked == 1
    assert router.route((START, A), [middle]) == Engine().route((START, A), [middle])
    router.forget()  # The next search asks again.
    router.route((START, A))
    assert engine.asked == 3


def test_fr6_expected_ways_use_the_roads_that_the_rider_likes() -> None:
    other = TwoAtOnce(Engine()).preferring(Roads("direct"))
    other.expect([(START, A), (START, B)])  # An error only counts if the way is needed.
    assert other.route((START, B)) == Engine().route((START, B))
    with pytest.raises(NoRouteError):
        other.route((START, A))


@pytest.mark.parametrize("others_waiting", [0, 1])
def test_qr3_a_helper_process_only_calculates_ahead_if_nobody_waits(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, others_waiting: int
) -> None:
    engine = Engine()
    kept = WithKeptWays(engine, tmp_path / "none.ways")
    router = TwoAtOnce(kept)

    def fails(**_: object) -> None:
        router.expect([(START, A)])
        router.route((START, A))
        raise RuntimeError

    monkeypatch.setattr(processes, "_kept", kept, raising=False)
    monkeypatch.setattr(processes, "_router", router, raising=False)
    monkeypatch.setattr(processes, "_generator", fails, raising=False)
    for count in (1, 2):  # A search that failed leaves nothing for the next one.
        with pytest.raises(RuntimeError):
            processes._generate(None, others_waiting=others_waiting)
        assert engine.asked == count
    assert (threading.get_ident() in engine.threads) == bool(others_waiting)
