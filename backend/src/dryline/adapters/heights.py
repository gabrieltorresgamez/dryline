"""Read road heights from the map package: swisstopo's DHM25/200m grid, and tunnels."""

from __future__ import annotations

import gzip
import math
import mmap
import struct
from collections.abc import Sequence
from pathlib import Path
from typing import BinaryIO, Self

import numpy as np
from numpy.typing import NDArray

from dryline.mappackage.manifest import MANIFEST_NAME, parse_manifest
from dryline.mappackage.tunnels import TunnelHeights, read_tunnels, tunnel_key


def wgs84_to_lv03[T: (float, NDArray[np.float64])](lon: T, lat: T) -> tuple[T, T]:
    """Convert WGS84 (lon, lat) in degrees to Swiss LV03 (easting, northing) in metres.

    Uses swisstopo's published approximate transformation (accurate to ~1 m in Switzerland).
    """
    phi = (lat * 3600.0 - 169028.66) / 10000.0
    lam = (lon * 3600.0 - 26782.5) / 10000.0
    easting = (
        600072.37
        + 211455.93 * lam
        - 10938.51 * lam * phi
        - 0.36 * lam * phi * phi
        - 44.54 * lam * lam * lam
    )
    northing = (
        200147.07
        + 308807.95 * phi
        + 3745.25 * lam * lam
        + 76.63 * phi * phi
        - 194.56 * lam * lam * phi
        + 119.79 * phi * phi * phi
    )
    return easting, northing


# Close by in steps of half a cell, further away in whole ones. No mountain beyond 20 km hides a
# sun that is still worth riding for.
_DISTANCES = np.concatenate([np.arange(100.0, 3000.0, 100.0), np.arange(3000.0, 20001.0, 200.0)])
_NEEDED_METRES = 10_000.0  # Without the heights up to here, a mountain could be missed.
_HIGHEST_METRES = 4810.0  # Mont Blanc. No mountain that is missing can be higher (QR18).
_METRES_PER_DEGREE = 111_200.0
# The earth curves away under a line of sight, and the air bends the light back a little.
_DROP = _DISTANCES**2 / (2 * 6_371_000.0) * 0.87


class HeightReader:
    """Memory-mapped reader for heights.bin with bilinear interpolation between cell centres."""

    def __init__(
        self,
        path: Path,
        *,
        columns: int,
        rows: int,
        west: float,
        south: float,
        cell: float,
        nodata: int = -32768,
        tunnels: TunnelHeights | None = None,
    ) -> None:
        if columns <= 0 or rows <= 0 or cell <= 0:
            raise ValueError("columns, rows, and cell must be positive")
        expected_size = columns * rows * 2
        actual_size = path.stat().st_size
        if actual_size != expected_size:
            raise ValueError(
                f"heights.bin size mismatch: expected {expected_size} bytes, got {actual_size}"
            )
        self._columns = columns
        self._rows = rows
        self._west = west
        self._north = south + rows * cell
        self._cell = cell
        self._nodata = nodata
        self._tunnels = tunnels or {}
        self._file: BinaryIO | None = path.open("rb")
        self._mm: mmap.mmap | None = mmap.mmap(self._file.fileno(), 0, access=mmap.ACCESS_READ)

    @classmethod
    def from_package(cls, package_dir: Path) -> Self:
        manifest = parse_manifest((package_dir / MANIFEST_NAME).read_bytes())
        g = manifest.heights
        return cls(
            package_dir / "heights.bin",
            columns=g.columns,
            rows=g.rows,
            west=g.west,
            south=g.south,
            cell=g.cell,
            nodata=g.nodata,
            tunnels=read_tunnels(package_dir),
        )

    def close(self) -> None:
        if self._mm is not None:
            self._mm.close()
            self._mm = None
        if self._file is not None:
            self._file.close()
            self._file = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def packed(self) -> bytes:
        """The whole grid for the browser, which draws the mountain shadows itself (FR53).

        Compressed: columns, rows, west, south, cell, and nodata as 32-bit integers, then the
        heights as 16-bit integers from north to south, all with the smallest byte first.
        """
        assert self._mm is not None, "HeightReader is closed"
        south = self._north - self._rows * self._cell
        numbers = (self._columns, self._rows, self._west, south, self._cell, self._nodata)
        return gzip.compress(struct.pack("<6i", *map(round, numbers)) + self._mm[:], 6)

    def _cell_value(self, row: int, col: int) -> int:
        assert self._mm is not None, "HeightReader is closed"
        offset = (row * self._columns + col) * 2
        value: int = struct.unpack_from("<h", self._mm, offset)[0]
        return value

    def horizon(self, asked: Sequence[tuple[float, float, float]]) -> list[tuple[float, float]]:
        """How high the mountains stand above each lon and lat in a direction, in degrees.

        The second value is how high one could stand where heights are missing, or -90 if none are.
        In a tunnel, the mountain is overhead.
        """
        assert self._mm is not None, "HeightReader is closed"
        if not asked:
            return []
        lon, lat, direction = (np.array(values)[:, None] for values in zip(*asked, strict=True))
        turned = np.radians(direction)
        # The first place is the road itself, from the same grid, so that both are smoothed alike.
        away = np.concatenate([[0.0], _DISTANCES])
        north = away * np.cos(turned) / _METRES_PER_DEGREE
        east = away * np.sin(turned) / (_METRES_PER_DEGREE * np.cos(np.radians(lat)))
        heights = self._heights(lon + east, lat + north)
        there = heights[:, 1:]
        angles = np.degrees(np.arctan2(there - heights[:, :1] - _DROP, _DISTANCES))
        highest = np.where(np.isnan(angles), -90.0, angles).max(axis=1)
        is_missing = np.isnan(heights[:, away <= _NEEDED_METRES])
        # The gap can begin right behind the last known height before it.
        begin = away[np.maximum(is_missing.argmax(axis=1) - 1, 0)]
        possible = np.degrees(np.arctan2(_HIGHEST_METRES - heights[:, 0], begin))
        possible = np.where(is_missing.any(axis=1), possible, -90.0)
        possible = np.where(is_missing[:, 0], 90.0, possible)  # Not even its own height is known.
        return [
            (90.0, -90.0)
            if tunnel_key(place[0], place[1]) in self._tunnels
            else (float(known), float(gap))
            for place, known, gap in zip(asked, highest, possible, strict=True)
        ]

    def _heights(self, lon: NDArray[np.float64], lat: NDArray[np.float64]) -> NDArray[np.float64]:
        """Like height(), for many places at once and without tunnels. NaN: missing."""
        assert self._mm is not None, "HeightReader is closed"
        easting, northing = wgs84_to_lv03(lon, lat)
        column = (easting - self._west) / self._cell - 0.5
        row = (self._north - northing) / self._cell - 0.5
        is_inside = (
            (column >= 0) & (column <= self._columns - 1) & (row >= 0) & (row <= self._rows - 1)
        )
        column, row = np.where(is_inside, column, 0.0), np.where(is_inside, row, 0.0)
        left, top = np.floor(column).astype(int), np.floor(row).astype(int)
        right, bottom = np.ceil(column).astype(int), np.ceil(row).astype(int)
        grid = np.frombuffer(self._mm, "<i2").reshape(self._rows, self._columns)

        def at(row: NDArray[np.int64], column: NDArray[np.int64]) -> NDArray[np.float64]:
            values = grid[row, column]
            return np.where(values == self._nodata, np.nan, values)

        across, down = column - left, row - top
        above = at(top, left) * (1 - across) + at(top, right) * across
        below = at(bottom, left) * (1 - across) + at(bottom, right) * across
        return np.where(is_inside, above * (1 - down) + below * down, np.nan)

    def height(self, lon: float, lat: float) -> float | None:
        """Return the elevation of the road in metres, or None if outside grid or nodata."""
        easting, northing = wgs84_to_lv03(lon, lat)
        # Cell centres are inset by 0.5 * cell from the outer raster corners.
        col_f = (easting - self._west) / self._cell - 0.5
        row_f = (self._north - northing) / self._cell - 0.5
        # Written so that NaN counts as outside.
        if not (0.0 <= col_f <= self._columns - 1 and 0.0 <= row_f <= self._rows - 1):
            return None
        if (in_tunnel := self._tunnels.get(tunnel_key(lon, lat))) is not None:
            return in_tunnel

        c0 = math.floor(col_f)
        r0 = math.floor(row_f)
        dc = col_f - c0
        dr = row_f - r0
        c1 = c0 if dc == 0.0 else c0 + 1
        r1 = r0 if dr == 0.0 else r0 + 1

        h00 = self._cell_value(r0, c0)
        h01 = self._cell_value(r0, c1)
        h10 = self._cell_value(r1, c0)
        h11 = self._cell_value(r1, c1)
        if self._nodata in (h00, h01, h10, h11):
            return None

        top = h00 * (1.0 - dc) + h01 * dc
        bottom = h10 * (1.0 - dc) + h11 * dc
        return top * (1.0 - dr) + bottom * dr
