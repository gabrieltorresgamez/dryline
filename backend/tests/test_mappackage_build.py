"""Tests for building a real map package (C13, C3, QR20)."""

from __future__ import annotations

import hashlib
import json
import multiprocessing
import os
import shutil
import threading
import zipfile
from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from multiprocessing.process import BaseProcess
from pathlib import Path
from typing import Any

import osmium
import pytest
import valhalla
from mapfixture import (
    FIXTURE_ABROAD_POINTS,
    FIXTURE_LOOP_POINTS,
    build_test_map_package,
    write_fixture_heights,
    write_fixture_osm,
)

from dryline.adapters import processes
from dryline.adapters.heights import HeightReader
from dryline.adapters.processes import ProcessGenerator
from dryline.adapters.valhalla import ValhallaRouter
from dryline.adapters.ways import file_for, write
from dryline.core.planning import Ride
from dryline.core.routing import NoRouteError, Point, Roads
from dryline.mappackage import build
from dryline.mappackage.border import read_border
from dryline.mappackage.build import (
    _mark_motorway_places,
    _prepare_roads,
    build_border,
    build_package,
    is_unpaved,
)
from dryline.mappackage.manifest import REQUIRED_FILES, MapPackageError, verify_package
from dryline.planner import HereGenerator


@pytest.fixture(scope="module")
def built_package(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("map_pkg")
    before = os.umask(0o077)  # The strictest a host may use.
    try:
        return build_test_map_package(base)
    finally:
        os.umask(before)


def test_c13_c3_build_creates_valid_package_and_manifest(built_package: Path) -> None:
    manifest = verify_package(built_package)
    assert manifest.format == 4
    assert set(manifest.files.keys()) == REQUIRED_FILES
    assert manifest.heights.columns == 5
    assert manifest.heights.rows == 5
    assert manifest.heights.nodata == -32768

    credits = " ".join(s.credit for s in manifest.sources)
    licences = " ".join(s.licence for s in manifest.sources)
    assert "OpenStreetMap" in credits
    assert "ODbL" in licences
    assert "swisstopo" in credits


def test_c13_other_users_can_read_the_package(built_package: Path) -> None:
    assert built_package.stat().st_mode & 0o055 == 0o055
    assert all(file.stat().st_mode & 0o044 == 0o044 for file in built_package.iterdir())


def test_c13_build_extracts_places_without_private_or_duplicates(built_package: Path) -> None:
    places = json.loads((built_package / "places.json").read_text(encoding="utf-8"))
    by_name = {p.get("name"): p for p in places}

    # Node fuel station keeps all present tags
    nord = by_name["Garage Nord"]
    assert nord["kind"] == "fuel"
    assert nord["brand"] == "Shell"
    assert nord["opening_hours"] == "24/7"

    # Closed-way fuel station has centre coords and omits missing optional tags
    sued = by_name["Tankstelle Süd"]
    assert sued["kind"] == "fuel"
    assert sued["lon"] == pytest.approx(8.5447, abs=1e-4)
    assert sued["lat"] == pytest.approx(47.3757, abs=1e-4)
    assert "brand" not in sued
    assert "opening_hours" not in sued

    # Picnic site and public rest area present
    assert by_name["Waldrast"]["kind"] == "picnic_site"
    assert by_name["Aussicht"]["kind"] == "rest_area"

    # access=private and access=no skipped
    assert "Private Depot" not in by_name
    assert "Closed Rest" not in by_name
    # For the names of loops (FR2)
    assert by_name["Musterdorf"]["kind"] == "village"
    assert len(places) == 5


def test_c13_build_tiles_are_routable_by_motorcycle(built_package: Path) -> None:
    config = valhalla.get_config(tile_extract=built_package / "tiles.tar", tile_dir="")
    actor = valhalla.Actor(config)
    start_lon, start_lat = FIXTURE_LOOP_POINTS[0]
    mid_lon, mid_lat = FIXTURE_LOOP_POINTS[2]
    result = actor.route(
        {
            "locations": [
                {"lon": start_lon, "lat": start_lat},
                {"lon": mid_lon, "lat": mid_lat},
                {"lon": start_lon, "lat": start_lat},
            ],
            "costing": "motorcycle",
        }
    )
    assert result["trip"]["summary"]["length"] > 1.0
    assert result["trip"]["summary"]["time"] > 0


def test_c13_build_heights_readable_from_package(built_package: Path) -> None:
    with HeightReader.from_package(built_package) as reader:
        # Zürich HB is inside our tiny 5x5 grid
        h = reader.height(8.5402, 47.3782)
        assert h is not None
        assert 390.0 <= h <= 480.0


def test_fr13_the_app_uses_the_tunnels_of_the_package(built_package: Path, tmp_path: Path) -> None:
    for name in ("manifest.json", "heights.bin"):
        shutil.copy(built_package / name, tmp_path)
    (tmp_path / "tunnels.json").write_text("[[8.5375,47.38,77]]")
    with HeightReader.from_package(tmp_path) as reader:
        assert reader.height(8.5375, 47.38) == 77


def test_fr49_build_border_readable_from_package(built_package: Path) -> None:
    area = read_border(built_package)
    assert area.contains(Point(8.5375, 47.3800)) is True
    assert area.contains(Point(8.6000, 47.4000)) is False


def test_fr49_filter_keeps_inside_near_border_and_admin_drops_abroad(tmp_path: Path) -> None:
    osm = write_fixture_osm(tmp_path / "tiny.osm.pbf")
    border_path = tmp_path / "border.json"
    build_border(osm, border_path)
    filtered = tmp_path / "filtered.osm.pbf"
    _prepare_roads(osm, border_path, filtered)

    way_ids: set[int] = set()
    rel_ids: set[int] = set()
    for obj in osmium.FileProcessor(filtered):
        if isinstance(obj, osmium.osm.Way):
            way_ids.add(obj.id)
        elif isinstance(obj, osmium.osm.Relation):
            rel_ids.add(obj.id)

    # Roads inside and grazing the border within 100 m stay; non-road ways and admin relation stay.
    assert {10, 11, 12, 13, 14, 15, 20, 30, 41}.issubset(way_ids)
    assert 51701 in rel_ids
    # Road well abroad and ferry leaving the border are dropped.
    assert 40 not in way_ids
    assert 42 not in way_ids


def test_fr49_built_tiles_exclude_abroad_roads(built_package: Path) -> None:
    router = ValhallaRouter(built_package / "tiles.tar")
    stops = [Point(lon=lon, lat=lat) for lon, lat in FIXTURE_ABROAD_POINTS]
    with pytest.raises(NoRouteError):
        router.route(stops)


def test_fr49_filter_drops_way_with_missing_node_location(tmp_path: Path) -> None:
    osm = tmp_path / "missing_node.osm.pbf"
    writer = osmium.SimpleWriter(str(osm))
    try:
        for nid, lon, lat in (
            (1, 8.53, 47.375),
            (2, 8.54, 47.375),
            (301, 8.52, 47.37),
            (302, 8.555, 47.37),
            (303, 8.555, 47.39),
            (304, 8.52, 47.39),
        ):
            writer.add_node(osmium.osm.mutable.Node(id=nid, location=(lon, lat)))
        writer.add_way(osmium.osm.mutable.Way(id=10, nodes=[1, 2], tags={"highway": "secondary"}))
        # References node 999 which does not exist -> no location -> counts as abroad.
        writer.add_way(osmium.osm.mutable.Way(id=11, nodes=[1, 999], tags={"highway": "secondary"}))
        writer.add_way(osmium.osm.mutable.Way(id=30, nodes=[301, 302, 303, 304, 301]))
        writer.add_relation(
            osmium.osm.mutable.Relation(
                id=51701,
                members=[("w", 30, "outer")],
                tags={"type": "boundary", "ISO3166-1": "CH"},
            )
        )
    finally:
        writer.close()

    border_path = tmp_path / "border.json"
    build_border(osm, border_path)
    filtered = tmp_path / "filtered.osm.pbf"
    _prepare_roads(osm, border_path, filtered)

    way_ids = {obj.id for obj in osmium.FileProcessor(filtered) if isinstance(obj, osmium.osm.Way)}
    assert 10 in way_ids
    assert 11 not in way_ids


def test_fr49_filter_aborts_when_no_highway_ways_remain(tmp_path: Path) -> None:
    osm = tmp_path / "only_abroad.osm.pbf"
    writer = osmium.SimpleWriter(str(osm))
    try:
        for nid, lon, lat in (
            (1, 8.60, 47.375),
            (2, 8.61, 47.375),
            (301, 8.52, 47.37),
            (302, 8.555, 47.37),
            (303, 8.555, 47.39),
            (304, 8.52, 47.39),
        ):
            writer.add_node(osmium.osm.mutable.Node(id=nid, location=(lon, lat)))
        writer.add_way(osmium.osm.mutable.Way(id=10, nodes=[1, 2], tags={"highway": "secondary"}))
        writer.add_way(osmium.osm.mutable.Way(id=30, nodes=[301, 302, 303, 304, 301]))
        writer.add_relation(
            osmium.osm.mutable.Relation(
                id=51701,
                members=[("w", 30, "outer")],
                tags={"type": "boundary", "ISO3166-1": "CH"},
            )
        )
    finally:
        writer.close()

    border_path = tmp_path / "border.json"
    build_border(osm, border_path)
    with pytest.raises(MapPackageError, match="no highway ways"):
        _prepare_roads(osm, border_path, tmp_path / "filtered.osm.pbf")


def test_fr49_build_aborts_when_border_relation_is_missing(tmp_path: Path) -> None:
    osm = write_fixture_osm(tmp_path / "no_border.osm.pbf", include_border=False)
    asc = write_fixture_heights(tmp_path / "tiny.asc")
    with pytest.raises(MapPackageError, match=r"51701|border"):
        build_package(
            out_dir=tmp_path / "map",
            work_dir=tmp_path / "work",
            osm_path=osm,
            heights_path=asc,
            threads=1,
        )
    assert not (tmp_path / "map").exists()


def test_fr49_build_aborts_when_border_relation_is_incomplete(tmp_path: Path) -> None:
    osm = tmp_path / "broken_border.osm.pbf"
    writer = osmium.SimpleWriter(str(osm))
    try:
        writer.add_node(osmium.osm.mutable.Node(id=1, location=(8.52, 47.37)))
        writer.add_node(osmium.osm.mutable.Node(id=2, location=(8.55, 47.37)))
        writer.add_node(osmium.osm.mutable.Node(id=3, location=(8.55, 47.39)))
        # Open way: cannot form a closed polygon area.
        writer.add_way(osmium.osm.mutable.Way(id=10, nodes=[1, 2, 3]))
        writer.add_relation(
            osmium.osm.mutable.Relation(
                id=51701,
                members=[("w", 10, "outer")],
                tags={"type": "boundary", "ISO3166-1": "CH"},
            )
        )
    finally:
        writer.close()

    with pytest.raises(MapPackageError, match=r"51701|border"):
        build_border(osm, tmp_path / "border.json")


def test_c13_build_accepts_zipped_heights_and_replaces_existing_out(tmp_path: Path) -> None:
    osm = write_fixture_osm(tmp_path / "tiny.osm.pbf")
    asc = write_fixture_heights(tmp_path / "DHM200.asc")
    zip_path = tmp_path / "data.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.write(asc, arcname="DHM200.asc")

    out_dir = tmp_path / "map"
    out_dir.mkdir()
    (out_dir / "old_file.txt").write_text("stale", encoding="utf-8")

    pkg = build_package(
        out_dir=out_dir,
        work_dir=tmp_path / "work",
        osm_path=osm,
        heights_path=zip_path,
        threads=1,
    )
    assert pkg == out_dir
    assert not (out_dir / "old_file.txt").exists()
    verify_package(out_dir)


def test_c13_build_aborts_when_all_heights_are_nodata(tmp_path: Path) -> None:
    osm = write_fixture_osm(tmp_path / "tiny.osm.pbf")
    asc = tmp_path / "empty.asc"
    asc.write_text(
        "NCOLS 2\nNROWS 2\nXLLCORNER 682000.\nYLLCORNER 247000.\nCELLSIZE 200.\n"
        "NODATA_VALUE -9999.\n-9999. -9999.\n-9999. -9999.\n",
        encoding="ascii",
    )
    with pytest.raises(MapPackageError, match="valid height"):
        build_package(
            out_dir=tmp_path / "map",
            work_dir=tmp_path / "work",
            osm_path=osm,
            heights_path=asc,
            threads=1,
        )
    assert not (tmp_path / "map").exists()


def test_c13_a_source_that_breaks_off_is_downloaded_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lengths = iter([10, 4])  # The first answer promises more than it sends.

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(next(lengths)))
            self.end_headers()
            self.wfile.write(b"data")

        def log_message(self, format: str, *args: object) -> None:
            pass

    monkeypatch.setattr(build, "RETRY_PAUSES", (0,))
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/file"
        assert build._download_with_hash(url, tmp_path / "file", "md5") == (
            url,
            hashlib.md5(b"data").hexdigest(),
        )
        server.shutdown()


@pytest.mark.parametrize(
    ("tags", "unpaved"),
    [
        ({"highway": "tertiary"}, False),
        ({"highway": "track"}, True),
        ({"highway": "track", "tracktype": "grade1"}, False),
        ({"highway": "service", "tracktype": "grade2"}, True),
        ({"highway": "track", "surface": "asphalt"}, False),
        ({"highway": "track", "surface": "grass_paver"}, False),
        ({"highway": "tertiary", "surface": "wood"}, False),  # A covered bridge
        ({"highway": "tertiary", "surface": "cobblestone"}, False),
        ({"highway": "tertiary", "surface": "unpaved"}, True),
        ({"highway": "tertiary", "surface": "fine_gravel"}, True),
        ({"highway": "tertiary", "surface": "asphalt;gravel"}, True),
        ({"highway": "tertiary", "surface": "?"}, False),
    ],
)
def test_fr6_which_roads_are_unpaved(tags: dict[str, str], unpaved: bool) -> None:
    assert is_unpaved(tags) is unpaved


def test_fr8_places_that_only_a_motorway_reaches_are_marked(tmp_path: Path) -> None:
    osm = tmp_path / "motorway.osm.pbf"
    with osmium.SimpleWriter(str(osm)) as writer:
        for number, lon in ((1, 8.50), (2, 8.60)):
            writer.add_node(osmium.osm.mutable.Node(id=number, location=(lon, 47.38)))
        writer.add_way(osmium.osm.mutable.Way(id=1, nodes=[1, 2], tags={"highway": "motorway"}))
    places: list[dict[str, Any]] = [
        {"kind": "services", "lon": 8.55, "lat": 47.381},
        {"kind": "fuel", "lon": 8.552, "lat": 47.381},  # In the rest area
        {"kind": "fuel", "lon": 8.57, "lat": 47.381},  # In a village beside the motorway
        {"kind": "rest_area", "lon": 8.55, "lat": 47.40},  # On another road
    ]
    _mark_motorway_places(osm, places)
    assert [place.get("motorway", False) for place in places] == [True, True, False, False]


def early_and_all(*_: object, first: Callable[[Any], None], **__: object) -> str:
    first("early")
    first("early")  # The second time, nobody waits.
    return "all"


def make_early() -> None:
    """Runs in a helper process. The small map has no round trips."""
    processes._generator = early_and_all  # type: ignore[assignment]


def test_fr2_helper_processes_can_send_rides_before_the_search_is_over(
    built_package: Path, tmp_path: Path
) -> None:
    generator = ProcessGenerator(built_package, 1, tmp_path)

    def check_early() -> None:
        generator._pool.submit(make_early).result()
        came: list[Any] = []
        arrived = threading.Event()

        def first(some: object) -> None:
            came.append(some)
            arrived.set()

        # The search ends right after the first rides here, so they can come too late.
        for _ in range(50):
            every: Any = generator(first=first)
            assert every == "all"
            if arrived.wait(0.05):
                break
        assert came == ["early"]

    try:
        check_early()
        for helper in multiprocessing.active_children():
            helper.kill()
        a, b = (Point(*FIXTURE_LOOP_POINTS[i]) for i in (0, 2))
        ride = Ride(a, date(2027, 7, 3), timedelta(hours=5), timedelta(hours=3), end=b)
        early: list[object] = []
        options: dict[str, Any] = {"others_waiting": 0, "first": early.append}
        assert generator(ride, {}, {}, (), (), Roads(), **options).fitting
        assert not early  # Not on the way to another place
        assert not generator._first
        check_early()
    finally:
        generator.close()


def test_qr3_helper_processes_make_the_same_rides_also_after_one_was_killed(
    built_package: Path, tmp_path: Path
) -> None:
    (a, b) = (Point(*FIXTURE_LOOP_POINTS[i]) for i in (0, 2))
    ride = Ride(a, date(2027, 7, 3), timedelta(hours=5), timedelta(hours=3), end=b)
    heights = HeightReader.from_package(built_package)
    here = HereGenerator(
        ValhallaRouter(built_package / "tiles.tar"),
        lambda point: heights.height(point.lon, point.lat),
    )
    expected = here(ride, {}, {}, (), (), Roads(), others_waiting=0)
    assert [one.loop.name for one in expected.fitting] == ["Direct way"]

    generator = ProcessGenerator(built_package, 1, tmp_path)
    try:
        assert generator(ride, {}, {}, (), (), Roads(), others_waiting=0) == expected
        for helper in multiprocessing.active_children():
            helper.kill()
        assert generator(ride, {}, {}, (), (), Roads(), others_waiting=0) == expected
    finally:
        generator.close()


def test_qr2_helper_processes_read_the_ways_that_another_one_calculated(
    built_package: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = (Point(*FIXTURE_LOOP_POINTS[i]) for i in (0, 2))
    ride = Ride(a, date(2027, 7, 3), timedelta(hours=5), timedelta(hours=3), end=b)
    generator = ProcessGenerator(built_package, 1, tmp_path)

    def minutes() -> float:
        (found,) = generator(ride, {}, {}, (), (), Roads(), others_waiting=0).fitting
        return sum(leg.seconds for leg in found.legs) / 60

    try:
        usual = minutes()
        path = file_for(tmp_path, built_package)
        (leg,) = ValhallaRouter(built_package / "tiles.tar").route((a, b))
        write(path, [((a, b), replace(leg, seconds=leg.seconds + 600))])
        assert minutes() == pytest.approx(usual + 10)
        with monkeypatch.context() as patch:

            def fails(_: object) -> None:
                raise OSError("too many processes")

            patch.setattr(BaseProcess, "start", fails)
            generator.calculate_ahead({}, {}, ())  # The app does without (QR24).
        assert not generator._ahead
        # The small map has no usual ways, so this one is dropped.
        generator.calculate_ahead({}, {}, ())
        assert generator._ahead
        generator._ahead.join(60)
        assert generator._ahead.exitcode == 0
        assert minutes() == usual
    finally:
        generator.close()
