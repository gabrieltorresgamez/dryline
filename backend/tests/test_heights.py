"""Tests for the swisstopo DHM25/200m binary height reader."""

from __future__ import annotations

import array
import gzip
import struct
import sys
from pathlib import Path

import pytest

from dryline.adapters.heights import HeightReader, wgs84_to_lv03
from dryline.mappackage.tunnels import tunnel_key

# Synthetic 3x3 grid centred around Bern (LV03 ~600000, ~200000).
# west=599700, south=199700, cell=200 =>
#   columns 0, 1, 2 have centres at easting  599800, 600000, 600200
#   rows    0, 1, 2 (N->S) at northing       200200, 200000, 199800
WEST = 599700.0
SOUTH = 199700.0
CELL = 200.0
NODATA = -32768


def _lv03_to_wgs84(easting: float, northing: float) -> tuple[float, float]:
    """Inverse swisstopo approximate formula for generating test coordinates."""
    y = (easting - 600000.0) / 1_000_000.0
    x = (northing - 200000.0) / 1_000_000.0
    lon = (
        2.6779094 + 4.728982 * y + 0.791484 * y * x + 0.1306 * y * x * x - 0.0436 * y * y * y
    ) * (100.0 / 36.0)
    lat = (
        16.9023892
        + 3.238272 * x
        - 0.270978 * y * y
        - 0.002528 * x * x
        - 0.0447 * y * y * x
        - 0.0140 * x * x * x
    ) * (100.0 / 36.0)
    return lon, lat


def _write_grid(path: Path, values: list[int]) -> Path:
    arr = array.array("h", values)
    if sys.byteorder != "little":
        arr.byteswap()
    path.write_bytes(arr.tobytes())
    return path


def test_heights_wgs84_to_lv03_bern() -> None:
    easting, northing = wgs84_to_lv03(7.438632495, 46.951082877)
    assert easting == pytest.approx(600000.0, abs=2.0)
    assert northing == pytest.approx(200000.0, abs=2.0)


def test_heights_cell_centres_and_bilinear_interpolation(tmp_path: Path) -> None:
    # Row 0 (north, y=200200): 1000, 1200, 1400
    # Row 1 (mid,   y=200000):  600,  800, 1000
    # Row 2 (south, y=199800):  200,  400,  600
    grid_path = _write_grid(
        tmp_path / "heights.bin",
        [
            1000,
            1200,
            1400,
            600,
            800,
            1000,
            200,
            400,
            600,
        ],
    )
    with HeightReader(
        grid_path, columns=3, rows=3, west=WEST, south=SOUTH, cell=CELL, nodata=NODATA
    ) as reader:
        # Exact centre of cell (1, 1) -> 800 m
        lon, lat = _lv03_to_wgs84(600000.0, 200000.0)
        h = reader.height(lon, lat)
        assert h is not None
        assert h == pytest.approx(800.0, abs=2.0)

        # Midpoint between (0,0)=1000, (0,1)=1200, (1,0)=600, (1,1)=800 -> 900 m
        lon_mid, lat_mid = _lv03_to_wgs84(599900.0, 200100.0)
        h_mid = reader.height(lon_mid, lat_mid)
        assert h_mid is not None
        assert h_mid == pytest.approx(900.0, abs=2.0)

        # Quarter point towards (1,2)=1000 and (2,1)=400: easting=600150, northing=199950
        # dc=0.75, dr=0.25 -> top=800*0.25+1000*0.75=950, bot=400*0.25+600*0.75=550
        # val = 950*0.75 + 550*0.25 = 850
        lon_q, lat_q = _lv03_to_wgs84(600150.0, 199950.0)
        h_q = reader.height(lon_q, lat_q)
        assert h_q is not None
        assert h_q == pytest.approx(850.0, abs=2.0)


def test_qr18_heights_nodata_returns_none_never_zero(tmp_path: Path) -> None:
    # Single nodata cell at (0, 0)
    grid_path = _write_grid(
        tmp_path / "heights.bin",
        [
            NODATA,
            1200,
            1400,
            600,
            800,
            1000,
            200,
            400,
            600,
        ],
    )
    with HeightReader(
        grid_path, columns=3, rows=3, west=WEST, south=SOUTH, cell=CELL, nodata=NODATA
    ) as reader:
        # Quadrant touching (0, 0) must return None
        lon_bad, lat_bad = _lv03_to_wgs84(599900.0, 200100.0)
        assert reader.height(lon_bad, lat_bad) is None

        # Quadrant NOT touching (0, 0) still works
        lon_ok, lat_ok = _lv03_to_wgs84(600100.0, 199900.0)
        h_ok = reader.height(lon_ok, lat_ok)
        assert h_ok is not None
        assert h_ok == pytest.approx(700.0, abs=2.0)


def test_qr18_heights_outside_cell_centres_returns_none(tmp_path: Path) -> None:
    grid_path = _write_grid(tmp_path / "heights.bin", [500] * 9)
    with HeightReader(
        grid_path, columns=3, rows=3, west=WEST, south=SOUTH, cell=CELL, nodata=NODATA
    ) as reader:
        # Outer cell west edge is 599700, outermost cell centre is 599800.
        # 599750 is inside the raster box but outside the cell centres -> None.
        for easting, northing in [
            (599750.0, 200000.0),  # west of col 0 centre
            (600250.0, 200000.0),  # east of col 2 centre
            (600000.0, 200250.0),  # north of row 0 centre
            (600000.0, 199750.0),  # south of row 2 centre
            (400000.0, 200000.0),  # far outside
        ]:
            lon, lat = _lv03_to_wgs84(easting, northing)
            assert reader.height(lon, lat) is None
        assert reader.height(float("nan"), 47.0) is None


def test_heights_wrong_file_size_raises(tmp_path: Path) -> None:
    bad_path = tmp_path / "heights.bin"
    bad_path.write_bytes(b"\x00" * 10)
    with pytest.raises(ValueError, match="size"):
        HeightReader(bad_path, columns=3, rows=3, west=WEST, south=SOUTH, cell=CELL, nodata=NODATA)


def _wide_grid(tmp_path: Path, values: dict[tuple[int, int], int], ground: int = 500) -> Path:
    """300 x 300 cells of flat land, with changes by column and row from the north west."""
    cells = [ground] * 90_000
    for (column, row), value in values.items():
        cells[row * 300 + column] = value
    return _write_grid(tmp_path / "heights.bin", cells)


def test_fr51_mountains_hide_what_is_behind_them(tmp_path: Path) -> None:
    # A wall 2 km south of the middle, 1000 m high and 10 km wide.
    wall = {(column, 160): 1500 for column in range(125, 176)}
    path = _wide_grid(tmp_path, wall)
    grid = {"columns": 300, "rows": 300, "west": 570_000.0, "south": 170_000.0, "cell": CELL}
    lon, lat = _lv03_to_wgs84(600_100.0, 199_900.0)
    with HeightReader(path, nodata=NODATA, **grid) as reader:  # type: ignore[arg-type]
        south, east, north = reader.horizon([(lon, lat, 180), (lon, lat, 90), (lon, lat, 0)])
        assert south == pytest.approx((26.6, -90), abs=0.5)  # 1000 m up in 2 km
        assert east == pytest.approx((0, -90), abs=0.1)
        assert north == pytest.approx((0, -90), abs=0.1)
        assert reader.horizon([]) == []
    with HeightReader(
        path,
        nodata=NODATA,
        tunnels={tunnel_key(lon, lat): 480.0},
        **grid,  # type: ignore[arg-type]
    ) as reader:
        assert reader.horizon([(lon, lat, 90)]) == [(90, -90)]


def test_fr51_a_mountain_in_the_east_only_hides_the_morning(tmp_path: Path) -> None:
    # 2 km east of the middle
    path = _wide_grid(tmp_path, {(160, row): 1500 for row in range(125, 176)})
    grid = {"columns": 300, "rows": 300, "west": 570_000.0, "south": 170_000.0, "cell": CELL}
    lon, lat = _lv03_to_wgs84(600_100.0, 199_900.0)
    with HeightReader(path, nodata=NODATA, **grid) as reader:  # type: ignore[arg-type]
        east, west = reader.horizon([(lon, lat, 90), (lon, lat, 270)])
    assert east == pytest.approx((26.6, -90), abs=1)
    assert west == pytest.approx((0, -90), abs=0.1)


def test_qr18_behind_missing_heights_the_highest_mountain_could_stand(tmp_path: Path) -> None:
    grid = {"columns": 300, "rows": 300, "west": 570_000.0, "south": 170_000.0, "cell": CELL}
    lon, lat = _lv03_to_wgs84(600_100.0, 199_900.0)
    near = {(150, 170): NODATA}  # 4 km south
    with HeightReader(_wide_grid(tmp_path, near), nodata=NODATA, **grid) as reader:  # type: ignore[arg-type]
        south, east = reader.horizon([(lon, lat, 180), (lon, lat, 90)])
        # 4810 m, right behind the last known height 3.8 km away
        assert south == pytest.approx((0, 48.6), abs=0.1)
        assert east == pytest.approx((0, -90), abs=0.1)
    far = {(150, 230): NODATA}  # 16 km south
    with HeightReader(_wide_grid(tmp_path, far), nodata=NODATA, **grid) as reader:  # type: ignore[arg-type]
        assert reader.horizon([(lon, lat, 180)])[0] == pytest.approx((0, -90), abs=0.1)
    # A mountain that is known counts too, in front of the gap or behind it.
    for row in (160, 190):
        both = near | {(column, row): 1500 for column in range(145, 156)}
        with HeightReader(_wide_grid(tmp_path, both), nodata=NODATA, **grid) as reader:  # type: ignore[arg-type]
            ((known, possible),) = reader.horizon([(lon, lat, 180)])
            assert known > 5
            assert possible == pytest.approx(48.6, abs=0.1)
    here = {(150, 150): NODATA}
    with HeightReader(_wide_grid(tmp_path, here), nodata=NODATA, **grid) as reader:  # type: ignore[arg-type]
        assert reader.horizon([(lon, lat, 180)])[0][1] == 90  # Its own height is missing.


def test_fr53_the_whole_grid_is_packed_for_the_browser(tmp_path: Path) -> None:
    grid = _write_grid(tmp_path / "heights.bin", [1, 2, 3, 4, 5, NODATA])
    with HeightReader(grid, columns=3, rows=2, west=WEST, south=SOUTH, cell=CELL) as heights:
        packed = gzip.decompress(heights.packed())
    assert struct.unpack("<6i6h", packed) == (
        3,
        2,
        599700,
        199700,
        200,
        NODATA,
        1,
        2,
        3,
        4,
        5,
        NODATA,
    )
