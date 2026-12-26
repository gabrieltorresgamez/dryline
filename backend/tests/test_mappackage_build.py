"""Tests for building a real map package (C13, C3, QR20)."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
import valhalla
from mapfixture import (
    FIXTURE_LOOP_POINTS,
    build_test_map_package,
    write_fixture_heights,
    write_fixture_osm,
)

from dryline.adapters.heights import HeightReader
from dryline.mappackage.build import build_package
from dryline.mappackage.manifest import MapPackageError, verify_package


@pytest.fixture(scope="module")
def built_package(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_test_map_package(tmp_path_factory.mktemp("map_pkg"))


def test_c13_c3_build_creates_valid_package_and_manifest(built_package: Path) -> None:
    manifest = verify_package(built_package)
    assert manifest.format == 1
    assert set(manifest.files.keys()) == {"tiles.tar", "heights.bin", "places.json"}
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
    assert len(places) == 4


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
