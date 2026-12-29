"""Tests for the Valhalla routing adapter (QR15, QR11, QR26, FR2)."""

from __future__ import annotations

import itertools
import json
import math
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import osmium
import pytest
import valhalla
from mapfixture import FIXTURE_LOOP_POINTS, build_test_map_package, write_fixture_heights

from dryline.adapters.valhalla import (
    MAX_CONCURRENT_ROUTES,
    SEARCH_CUTOFF_METRES,
    TIME_FACTOR,
    ValhallaRouter,
    _build_config,
)
from dryline.core.own import MAX_STOPS
from dryline.core.routing import (
    Engine,
    Leg,
    NoRouteError,
    Point,
    Roads,
    Router,
    RoutingError,
    TooLongError,
)
from dryline.mappackage.build import build_package

P0 = Point(lon=FIXTURE_LOOP_POINTS[0][0], lat=FIXTURE_LOOP_POINTS[0][1])
P1 = Point(lon=FIXTURE_LOOP_POINTS[1][0], lat=FIXTURE_LOOP_POINTS[1][1])
P2 = Point(lon=FIXTURE_LOOP_POINTS[2][0], lat=FIXTURE_LOOP_POINTS[2][1])


def _haversine_metres(a: Point, b: Point) -> float:
    r = 6_371_000.0
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    dlat = lat2 - lat1
    dlon = math.radians(b.lon - a.lon)
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _line_length_metres(line: tuple[Point, ...]) -> float:
    return sum(_haversine_metres(a, b) for a, b in itertools.pairwise(line))


@pytest.fixture(scope="module")
def tiles_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pkg = build_test_map_package(tmp_path_factory.mktemp("valhalla_pkg"))
    return pkg / "tiles.tar"


@pytest.fixture(scope="module")
def router(tiles_path: Path) -> ValhallaRouter:
    return ValhallaRouter(tiles_path)


def test_qr15_valhalla_router_satisfies_router_port(router: ValhallaRouter) -> None:
    port: Router = router
    legs = port.route([P0, P1])
    assert len(legs) == 1
    assert isinstance(legs[0], Leg)


def test_qr15_route_returns_legs_with_plausible_geometry_and_length(
    router: ValhallaRouter,
) -> None:
    stops = [P0, P1, P2]
    legs = router.route(stops)
    assert len(legs) == 2

    for start, end, leg in zip(stops, stops[1:], legs, strict=False):
        assert len(leg.line) >= 2
        assert _haversine_metres(start, leg.line[0]) < 100.0
        assert _haversine_metres(end, leg.line[-1]) < 100.0
        # Confirm lon/lat are not swapped (fixture is near Zurich: lon ~8.5, lat ~47.4).
        assert 8.0 < leg.line[0].lon < 9.0
        assert 47.0 < leg.line[0].lat < 48.0
        assert 500.0 < leg.metres < 5000.0
        line_len = _line_length_metres(leg.line)
        assert leg.metres == pytest.approx(line_len, rel=0.05)


def test_qr15_riding_time_multiplied_by_time_factor(
    tiles_path: Path, router: ValhallaRouter
) -> None:
    assert TIME_FACTOR == 1.3
    cfg = valhalla.get_config(tile_extract=tiles_path, tile_dir="")
    cfg["logging"]["type"] = ""
    with tempfile.TemporaryDirectory() as td:
        cfg_path = Path(td) / "valhalla.json"
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        plain_actor = valhalla.Actor(cfg_path)

    raw = plain_actor.route(
        {
            "locations": [
                {"lon": P0.lon, "lat": P0.lat, "type": "break"},
                {"lon": P1.lon, "lat": P1.lat, "type": "break"},
                {"lon": P2.lon, "lat": P2.lat, "type": "break"},
            ],
            "costing": "motorcycle",
            "costing_options": {"motorcycle": {"use_highways": 0, "use_curvature": 1}},
            "directions_type": "none",
            "units": "kilometers",
        }
    )
    legs = router.route([P0, P1, P2])
    raw_legs = raw["trip"]["legs"]
    assert len(legs) == len(raw_legs)
    for leg, raw_leg in zip(legs, raw_legs, strict=True):
        assert leg.seconds == pytest.approx(raw_leg["summary"]["time"] * 1.3, rel=1e-9)


def test_fr2_round_trip_returns_three_legs(router: ValhallaRouter) -> None:
    legs = router.route([P0, P1, P2, P0])
    assert len(legs) == 3
    assert all(leg.metres > 0 and leg.seconds > 0 for leg in legs)
    assert _haversine_metres(P0, legs[0].line[0]) < 100.0
    assert _haversine_metres(P0, legs[-1].line[-1]) < 100.0


def test_fr21_the_way_leaves_out_a_place_to_avoid(router: ValhallaRouter) -> None:
    stops = [Point(*FIXTURE_LOOP_POINTS[0]), Point(*FIXTURE_LOOP_POINTS[1])]
    (direct,) = router.route(stops)
    middle = Point((stops[0].lon + stops[1].lon) / 2, (stops[0].lat + stops[1].lat) / 2)
    (around,) = router.route(stops, [middle])
    assert around.metres > direct.metres * 1.5
    assert min(_haversine_metres(middle, point) for point in around.line) > 100


def test_qr15_stop_too_far_from_road_raises_no_route_error(router: ValhallaRouter) -> None:
    assert SEARCH_CUTOFF_METRES == 2000
    # ~5 km east of the tiny road loop (well within Valhalla's default 35 km search_cutoff).
    far_stop = Point(lon=8.612, lat=47.375)
    assert _haversine_metres(P1, far_stop) > 4500.0
    with pytest.raises(NoRouteError):
        router.route([P0, far_stop])


def test_qr15_stop_outside_map_raises_no_route_error(router: ValhallaRouter) -> None:
    # Near outside the tiny map (<500 km, triggers code 171) and far outside (>500 km, code 154).
    with pytest.raises(NoRouteError):
        router.route([P0, Point(lon=9.0, lat=48.0)])
    with pytest.raises(NoRouteError):
        router.route([P0, Point(lon=0.0, lat=0.0)])


def test_qr15_fewer_than_two_stops_raises_value_error(router: ValhallaRouter) -> None:
    with pytest.raises(ValueError):
        router.route([])
    with pytest.raises(ValueError):
        router.route([P0])


def test_qr26_actors_returned_to_pool_after_repeated_errors(router: ValhallaRouter) -> None:
    # Trigger more errors than MAX_CONCURRENT_ROUTES to prove no actor is ever leaked.
    for _ in range(MAX_CONCURRENT_ROUTES * 2):
        with pytest.raises(NoRouteError):
            router.route([P0, Point(lon=9.0, lat=48.0)])
    for _ in range(MAX_CONCURRENT_ROUTES * 2):
        with pytest.raises(RoutingError):
            router.route([P0, Point(lon=999.0, lat=999.0)])

    assert router._actors.qsize() == MAX_CONCURRENT_ROUTES
    legs = router.route([P0, P2])
    assert len(legs) == 1


def test_qr26_concurrency_limited_to_three_actors(tiles_path: Path) -> None:
    local_router = ValhallaRouter(tiles_path)
    lock = threading.Lock()
    active = 0
    max_active = 0

    # Drain, wrap each actor's route method to measure true overlap, then restore.
    actors = [local_router._actors.get_nowait() for _ in range(MAX_CONCURRENT_ROUTES)]
    assert local_router._actors.empty()

    def make_wrapper(
        orig: Callable[[dict[str, Any]], dict[str, Any]],
    ) -> Callable[[dict[str, Any]], dict[str, Any]]:
        def wrapped(req: dict[str, Any]) -> dict[str, Any]:
            nonlocal active, max_active
            with lock:
                active += 1
                max_active = max(max_active, active)
            try:
                time.sleep(0.02)
                return orig(req)
            finally:
                with lock:
                    active -= 1

        return wrapped

    for actor in actors:
        actor.route = make_wrapper(actor.route)
        local_router._actors.put(actor)

    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = [pool.submit(local_router.route, [P0, P2]) for _ in range(12)]
        results = [f.result() for f in futures]

    assert len(results) == 12
    assert all(len(legs) == 1 for legs in results)
    assert max_active == MAX_CONCURRENT_ROUTES
    assert active == 0


def test_qr11_unexpected_valhalla_error_hides_coordinates(tiles_path: Path) -> None:
    local_router = ValhallaRouter(tiles_path)
    secret_lon = "8.531234"
    secret_lat = "47.375678"

    # Real unexpected Valhalla error (invalid coordinates -> code 130).
    bad_stops = [P0, Point(lon=999.1234, lat=888.5678)]
    with pytest.raises(RoutingError) as real_exc:
        local_router.route(bad_stops)
    real_tb = "".join(traceback.format_exception(real_exc.value))
    assert real_exc.value.__cause__ is None
    for text in (str(real_exc.value), repr(real_exc.value), real_tb):
        assert "999.1234" not in text
        assert "888.5678" not in text

    # Simulated ValhallaError whose message contains coordinates.
    actor = local_router._actors.get_nowait()

    def failing_route(_req: dict[str, Any]) -> dict[str, Any]:
        err = valhalla.ValhallaError(f"failed near {secret_lon}, {secret_lat}")
        err.code = 199
        raise err

    actor.route = failing_route
    local_router._actors.put(actor)

    # Drain the other two actors temporarily so this call hits our failing actor.
    others = [local_router._actors.get_nowait() for _ in range(MAX_CONCURRENT_ROUTES - 1)]
    try:
        with pytest.raises(RoutingError) as exc_info:
            local_router.route([P0, P1])
    finally:
        for other in others:
            local_router._actors.put(other)

    err_val = exc_info.value
    tb = "".join(traceback.format_exception(err_val))
    assert err_val.__cause__ is None
    assert "199" in str(err_val)
    for text in (str(err_val), repr(err_val), tb):
        assert secret_lon not in text
        assert secret_lat not in text


def test_qr11_valhalla_prints_nothing_to_stdout_or_stderr(
    tiles_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    capfd.readouterr()
    local_router = ValhallaRouter(tiles_path)
    local_router.route([P0, P2])
    with pytest.raises(NoRouteError):
        local_router.route([P0, Point(lon=9.0, lat=48.0)])
    with pytest.raises(RoutingError):
        local_router.route([P0, Point(lon=999.0, lat=999.0)])

    captured = capfd.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_qr15_missing_or_empty_tiles_fails_at_construction(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        ValhallaRouter(tmp_path / "does_not_exist.tar")

    empty = tmp_path / "empty.tar"
    empty.write_bytes(b"")
    with pytest.raises(ValueError):
        ValhallaRouter(empty)


def test_fr2_request_avoids_motorways_and_ferries_and_prefers_curves(tiles_path: Path) -> None:
    local_router = ValhallaRouter(tiles_path)
    sent: list[dict[str, Any]] = []

    def record(request: dict[str, Any]) -> dict[str, Any]:
        sent.append(request)
        return {"trip": {"legs": []}}

    for actor in list(local_router._actors.queue):
        actor.route = record
    local_router.route([P0, P2])
    assert sent[0]["costing"] == "motorcycle"
    assert sent[0]["costing_options"]["motorcycle"] == {
        "use_highways": 0,
        "use_curvature": 1,
        "exclude_ferries": True,
        "exclude_tolls": False,
        "exclude_bridges": True,
    }


def test_qr26_config_keeps_memory_low_and_allows_what_the_request_needs(tiles_path: Path) -> None:
    default = valhalla.get_config(tile_extract=tiles_path, tile_dir="")["thor"]
    _build_config(tiles_path)
    config = _build_config(tiles_path)  # A second one must not divide again.
    reserved = [key for key in default if key.startswith("max_reserved_labels_count_")]
    assert reserved
    assert all(config["thor"][key] == default[key] // 10 for key in reserved)
    assert config["thor"]["clear_reserved_memory"] is True
    assert config["service_limits"]["allow_hard_exclusions"] is True


def test_long_tours_are_not_refused(tiles_path: Path) -> None:
    # The default is 500 km in straight lines, less than Geneva to St. Gallen and back.
    assert _build_config(tiles_path)["service_limits"]["motorcycle"]["max_distance"] >= 5e6


@pytest.mark.parametrize("has_a_gap", [False, True])
def test_qr26_a_ride_that_is_only_long_by_road_is_refused(
    router: ValhallaRouter, monkeypatch: pytest.MonkeyPatch, has_a_gap: bool
) -> None:
    """Also if each part is calculated on its own, because one needs an unpaved road."""
    whole = router.route([P0, P1, P2])
    if has_a_gap:
        ask = router._ask

        def with_gap(actor: Any, stops: Any, *more: Any, **options: Any) -> tuple[Leg, ...]:
            if len(stops) > 2:
                raise NoRouteError
            return ask(actor, stops, *more, **options)

        monkeypatch.setattr(router, "_ask", with_gap)
    metres = sum(leg.metres for leg in whole)
    monkeypatch.setattr("dryline.adapters.valhalla.MOST_ROAD_METRES", metres + 1)
    assert router.route([P0, P1, P2]) == whole
    monkeypatch.setattr("dryline.adapters.valhalla.MOST_ROAD_METRES", metres - 1)
    with pytest.raises(TooLongError):
        router.route([P0, P1, P2])


def test_fr8_a_ride_with_the_most_stops_is_not_refused(router: ValhallaRouter) -> None:
    stops = [P0, P1] * (MAX_STOPS // 2 + 1)
    assert len(router.route(stops)) == MAX_STOPS + 1


def test_qr24_a_file_without_routing_tiles_fails_at_construction(tmp_path: Path) -> None:
    broken = tmp_path / "tiles.tar"
    broken.write_bytes(b"not an archive" * 100)
    with pytest.raises(tarfile.TarError):
        ValhallaRouter(broken)
    with tarfile.open(broken, "w"):
        pass
    with pytest.raises(ValueError):
        ValhallaRouter(broken)


WEST, EAST = Point(8.50, 47.38), Point(8.62, 47.38)


@pytest.fixture(scope="module")
def choices(tmp_path_factory: pytest.TempPathFactory) -> ValhallaRouter:
    """Three ways from west to east: straight but unpaved, a toll motorway, and a long road.

    The unpaved road begins 2 km after the start, because the road at the start is always fine.
    """
    folder = tmp_path_factory.mktemp("choices")
    osm = folder / "choices.osm.pbf"
    nodes = {
        1: (8.50, 47.38),
        2: (8.525, 47.38),
        3: (8.595, 47.38),
        4: (8.62, 47.38),
        5: (8.56, 47.28),  # On the long road
        6: (8.56, 47.385),  # On the motorway
        11: (8.49, 47.25),
        12: (8.63, 47.25),
        13: (8.63, 47.40),
        14: (8.49, 47.40),
    }
    road = {"highway": "secondary", "surface": "asphalt", "maxspeed": "80"}
    ways = [
        (1, [1, 2], road),
        (2, [2, 3], {**road, "surface": "compacted"}),
        (3, [3, 4], road),
        (4, [2, 5, 3], {**road, "bridge": "yes"}),  # A real bridge is no reason to avoid it.
        (5, [2, 6, 3], {"highway": "motorway", "oneway": "no", "toll": "yes", "maxspeed": "120"}),
        (6, [11, 12, 13, 14, 11], {}),
    ]
    with osmium.SimpleWriter(str(osm)) as writer:
        for number, place in nodes.items():
            writer.add_node(osmium.osm.mutable.Node(id=number, location=place))
        fuel = {"amenity": "fuel", "name": "Needed for every map"}
        writer.add_node(osmium.osm.mutable.Node(id=99, location=(8.51, 47.381), tags=fuel))
        for number, line, tags in ways:
            writer.add_way(osmium.osm.mutable.Way(id=number, nodes=line, tags=tags))
        writer.add_relation(
            osmium.osm.mutable.Relation(
                id=51701,
                members=[("w", 6, "outer")],
                tags={
                    "type": "boundary",
                    "boundary": "administrative",
                    "admin_level": "2",
                    "ISO3166-1": "CH",
                },
            )
        )
    package = build_package(
        out_dir=folder / "map",
        work_dir=folder / "work",
        osm_path=osm,
        heights_path=write_fixture_heights(folder / "tiny.asc"),
        threads=1,
    )
    return ValhallaRouter(package / "tiles.tar")


def middle(router: Router) -> float:
    """The latitude in the middle, which says which of the three ways it is."""
    (leg,) = router.route([WEST, EAST])
    return min(leg.line, key=lambda point: abs(point.lon - 8.56)).lat


def test_fr6_unpaved_roads_and_motorways_are_left_out_unless_the_rider_likes_them(
    choices: ValhallaRouter,
) -> None:
    engine: Engine = choices
    assert middle(engine) == pytest.approx(47.28, abs=0.001)
    assert middle(engine.preferring(Roads(unpaved=True, curviness="direct"))) == pytest.approx(
        47.38, abs=0.001
    )
    motorways = engine.preferring(Roads(motorways=True, curviness="direct"))
    assert middle(motorways) == pytest.approx(47.385, abs=0.001)
    assert middle(engine) == pytest.approx(47.28, abs=0.001)  # Others don't change it.


def test_fr6_without_toll_roads_even_if_motorways_are_fine(choices: ValhallaRouter) -> None:
    roads = Roads(motorways=True, tolls=False, curviness="direct")
    assert middle(choices.preferring(roads)) == pytest.approx(47.28, abs=0.001)


def test_fr6_a_place_on_an_unpaved_road_can_be_reached(choices: ValhallaRouter) -> None:
    farm = Point(8.53, 47.38)
    there, on = choices.route([WEST, farm, EAST])
    assert there.metres == pytest.approx(2260, abs=60)
    assert on.metres == pytest.approx(6780, abs=100)


def test_fr6_an_unpaved_road_is_used_if_there_is_no_other(choices: ValhallaRouter) -> None:
    (leg,) = choices.route([WEST, EAST], [Point(8.56, 47.28), Point(8.56, 47.385)])
    assert min(leg.line, key=lambda point: abs(point.lon - 8.56)).lat == pytest.approx(47.38)


def test_the_engine_reports_no_leaks_if_a_thread_still_holds_it_at_the_end(
    tiles_path: Path,
) -> None:
    code = """
import sys, threading, time
from pathlib import Path
from dryline.adapters.valhalla import ValhallaRouter

def hold():
    router = ValhallaRouter(Path(sys.argv[1]))
    ready.set()
    time.sleep(60)

ready = threading.Event()
threading.Thread(target=hold, daemon=True).start()
assert ready.wait(30)
"""
    ended = subprocess.run(
        [sys.executable, "-c", code, tiles_path], capture_output=True, text=True, timeout=60
    )
    assert (ended.returncode, ended.stderr) == (0, "")
