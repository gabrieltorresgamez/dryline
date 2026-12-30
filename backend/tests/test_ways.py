from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from test_generating import CLOSED, DAY, OPEN, START, STATIONS, StraightRoads, search

from dryline.adapters.ways import KeptWays, WithKeptWays, calculate, file_for
from dryline.core.ahead import Pair, starts, usual_pairs
from dryline.core.area import Area
from dryline.core.closures import Closure, statuses
from dryline.core.content import Pass
from dryline.core.routing import NoRouteError, Point, Roads, Router

PASSES = [Point(START.lon + 0.21, START.lat + 0.05), Point(START.lon - 0.17, START.lat + 0.13)]
AROUND = Area.from_rings([[(8.0, 46.8), (8.6, 46.8), (8.6, 47.2), (8.0, 47.2), (8.0, 46.8)]])


class Engine(StraightRoads):
    """With whole millionths of a degree, like the real one."""

    def way(self, a: Point, b: Point, avoid: Sequence[Point]) -> list[Point]:
        line = np.rint(np.array(super().way(a, b, avoid)) / 1e-6) * 1e-6
        return [Point(*one) for one in line.tolist()]

    def preferring(self, roads: Roads) -> Router:
        return self


def pairs_for(*passes: Pass) -> list[Pair]:
    known = {one.id: one for one in passes}
    froms = starts(AROUND)
    return usual_pairs(known, statuses(known, (), DAY), STATIONS, froms, lambda _: 400.0)


OPEN_PASSES = [Pass(str(i), f"Pass {i}", at, OPEN) for i, at in enumerate(PASSES)]


@pytest.fixture(scope="module")
def kept(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("ways") / "now.ways"
    calculate(path, pairs_for(*OPEN_PASSES), Engine())
    return path


def test_qr2_kept_ways_are_exactly_those_of_the_engine(kept: Path) -> None:
    ways = KeptWays(kept)
    assert len(ways) > 100
    assert all(leg == Engine().route(pair)[0] for pair, leg in ways.items())


def test_qr2_only_the_usual_way_between_two_known_places_is_read(kept: Path) -> None:
    engine = Engine()
    router = WithKeptWays(engine, kept)
    router.look_again()
    pair = next(iter(KeptWays(kept)))
    assert router.route(pair) == Engine().route(pair)
    assert engine.asked == 0
    middle = Point((pair[0].lon + pair[1].lon) / 2, (pair[0].lat + pair[1].lat) / 2)
    others: list[tuple[Router, tuple[Point, ...], tuple[Point, ...]]] = [
        (router, (START, pair[1]), ()),  # A missing pair
        (router, pair, (middle,)),  # A closed road (FR21)
        (router, (*pair, START), ()),
        (router.preferring(Roads("direct")), pair, ()),  # Other roads (FR6)
    ]
    for count, (one, stops, avoid) in enumerate(others, 1):
        assert one.route(stops, avoid) == Engine().route(stops, avoid)
        assert engine.asked == count


@pytest.mark.parametrize("hours", [3, 5])
@pytest.mark.parametrize("is_closed", [False, True])
def test_fr21_fr2_searches_with_kept_ways_find_the_same_rides(
    kept: Path, hours: float, is_closed: bool
) -> None:
    closures: list[Closure] = []
    if is_closed:  # In the middle of the ways that most starts need
        now = datetime(2027, 7, 3, tzinfo=UTC)
        for i, leg in enumerate(KeptWays(kept).values()):
            if i % 5 == 0 and i < 100:
                at = len(leg.line) // 2
                line = leg.line[at - 3 : at + 4]
                closures.append(Closure(line, now - timedelta(days=1), None, now))
    passes = [(at, OPEN) for at in PASSES]
    before, engine = Engine(), Engine()
    expected = search(hours, passes, closures=closures, router=before)
    router = WithKeptWays(engine, kept)
    router.look_again()
    assert search(hours, passes, closures=closures, router=router) == expected
    assert expected.fitting
    assert engine.asked < before.asked
    if is_closed:
        assert search(hours, passes, router=router) != expected


def test_qr2_only_passes_that_can_be_open_are_calculated_ahead() -> None:
    a, b = PASSES
    assert {a, b} <= {point for pair in pairs_for(*OPEN_PASSES) for point in pair}
    found = pairs_for(OPEN_PASSES[0], Pass("1", "Shut", b, CLOSED))
    assert a in {point for pair in found for point in pair}
    assert b not in {point for pair in found for point in pair}
    assert {(there, here) for here, there in found} == set(found)
    # It is enough that riders can choose it (FR22).
    assert b in {point for pair in pairs_for(Pass("1", "Unknown", b)) for point in pair}


def test_qr2_a_new_pass_is_added_and_the_other_ways_stay(tmp_path: Path) -> None:
    old, path = tmp_path / "old.ways", tmp_path / "now.ways"
    first, all_of_them = pairs_for(OPEN_PASSES[0]), pairs_for(*OPEN_PASSES)
    calculate(old, first, Engine())
    engine = Engine()
    calculate(path, first, engine)
    assert not old.exists()
    assert engine.asked == len(first)
    router = WithKeptWays(engine, path)
    router.look_again()
    calculate(path, all_of_them, engine)
    assert engine.asked == len(first) + len(set(all_of_them) - set(first))
    calculate(path, all_of_them, engine)  # Nothing is new.
    engine.asked = 0
    new = next(pair for pair in all_of_them if pair not in first)
    router.route(new)
    assert engine.asked == 1  # The search that runs keeps its file.
    router.look_again()
    router.route(new)
    assert engine.asked == 1


def test_qr24_without_a_whole_file_the_engine_is_asked(kept: Path, tmp_path: Path) -> None:
    engine = Engine()
    path = tmp_path / "now.ways"
    router = WithKeptWays(engine, path)
    pair = next(iter(KeptWays(kept)))
    data = kept.read_bytes()
    for i, damaged in enumerate((None, b"", data[:4], data[:1000], data[:-4]), 1):
        if damaged is not None:
            path.write_bytes(damaged)
        router.look_again()
        assert router.route(pair) == Engine().route(pair)
        assert engine.asked == i
    calculate(path, [pair], engine)  # Replaces the damaged one.
    assert list(KeptWays(path)) == [pair]


def test_qr2_a_way_that_does_not_exist_is_left_out(tmp_path: Path) -> None:
    class Island(Engine):
        def way(self, a: Point, b: Point, avoid: Sequence[Point]) -> list[Point]:
            if START in (a, b):
                raise NoRouteError
            return super().way(a, b, avoid)

    a, b = PASSES
    path = tmp_path / "now.ways"
    calculate(path, [(START, a), (a, b)], Island())
    assert list(KeptWays(path)) == [(a, b)]


def test_qr2_each_map_has_its_own_ways(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text("one")
    one = file_for(tmp_path, tmp_path)
    assert file_for(tmp_path, tmp_path) == one
    (tmp_path / "manifest.json").write_text("other")
    assert file_for(tmp_path, tmp_path) != one
