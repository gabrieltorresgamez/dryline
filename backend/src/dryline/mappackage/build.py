"""Build a Dryline map package: tiles, heights, tunnels, places, border, and manifest."""

from __future__ import annotations

import argparse
import array
import hashlib
import http.client
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import osmium

from dryline.adapters.heights import HeightReader
from dryline.content import ContentError, read_folder
from dryline.core.area import Area
from dryline.core.content import Pass, distance_metres
from dryline.core.near import Nearby
from dryline.core.routing import Point
from dryline.mappackage.border import read_border
from dryline.mappackage.exits import build_exits
from dryline.mappackage.manifest import (
    MANIFEST_FORMAT,
    MANIFEST_NAME,
    OPTIONAL_FILES,
    REQUIRED_FILES,
    HeightGrid,
    MapPackageError,
    SourceInfo,
    sha256_file,
    verify_package,
)
from dryline.mappackage.places import TOWN_SIZES
from dryline.mappackage.tunnelbuild import build_tunnels
from dryline.mappackage.tunnels import TUNNELS_NAME, read_tunnels

OSM_URL = "https://download.geofabrik.de/europe/switzerland-latest.osm.pbf"
HEIGHTS_URL = "https://data.geo.admin.ch/ch.swisstopo.digitales-hoehenmodell_25/data.zip"
HEIGHTS_ZIP_SHA256 = "9d283f198f829202e09859954d54553001f7ff1a79e3614ad47ac9cd98641887"
HEIGHTS_DATE = "2010-03-15"  # Of DHM200.asc inside the archive, fixed by the checksum.
HEIGHTS_NODATA = -32768
SWITZERLAND_RELATION_ID = 51701
RETRY_PAUSES = (10, 30, 60)
_CHUNK_SIZE = 256 * 1024
_PLACE_OPTIONAL_TAGS = ("name", "brand", "opening_hours")
_METRES_PER_DEG = 6_371_000.0 * math.pi / 180.0
_BORDER_TOLERANCE_METRES = 100.0
_FINE_CELL_METRES = 150.0
_COARSE_CELL_METRES = 1000.0
# A short piece on a paved road, such as a crossing, doesn't stop anyone.
SHORTEST_UNPAVED_METRES = 50.0
MOTORWAY_METRES = 150.0
REST_AREA_METRES = 400.0
_UNPAVED = re.compile(
    r"unpaved|gravel|compacted|dirt|earth|ground|mud|sand|soil|rock|pebblestone|woodchips|grit"
    r"|grass(?!_paver)|clay|scree"
)
_PAVED = re.compile(
    r"paved|pavement|asphalt|concrete|cement|chipseal|sett|stone|brick|metal|wood|tiles|grass_paver"
)
_Segment = tuple[float, float, float, float]


def _iso_utc(ts: float | None = None) -> str:
    dt = datetime.now(UTC) if ts is None else datetime.fromtimestamp(ts, tz=UTC)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _download_with_hash(url: str, dest: Path, algorithm: str) -> tuple[str, str]:
    """Download URL to dest, returning (final_url, hex_digest)."""
    for pause in (*RETRY_PAUSES, None):
        try:
            return _download_once(url, dest, algorithm)
        except (OSError, http.client.HTTPException) as error:
            if pause is None:
                raise MapPackageError(f"can't download {url}: {error}") from error
            print(f"download of {url} failed ({error}), trying again in {pause} s", file=sys.stderr)
            time.sleep(pause)
    raise AssertionError("unreachable")


def _download_once(url: str, dest: Path, algorithm: str) -> tuple[str, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "dryline-mapbuild/1"})
    hasher = hashlib.new(algorithm)
    received = 0
    with urllib.request.urlopen(req, timeout=60) as resp, dest.open("wb") as out:
        final_url = str(resp.geturl())
        expected = resp.headers.get("Content-Length")
        while chunk := resp.read(_CHUNK_SIZE):
            out.write(chunk)
            hasher.update(chunk)
            received += len(chunk)
    if expected and received != int(expected):
        raise OSError(f"only {received} of {expected} bytes arrived")
    return final_url, hasher.hexdigest()


def _osm_replication_date(osm_path: Path) -> str:
    reader = osmium.io.Reader(str(osm_path), osmium.osm.NOTHING)
    try:
        header = reader.header()
        date = header.get("osmosis_replication_timestamp") or header.get("timestamp") or ""
    finally:
        reader.close()
    return date or _iso_utc(osm_path.stat().st_mtime)


def _acquire_osm(osm_path: Path | None, work_dir: Path) -> tuple[Path, SourceInfo]:
    if osm_path is not None:
        if not osm_path.is_file() or osm_path.stat().st_size == 0:
            raise MapPackageError(f"OSM input file is missing or empty: {osm_path}")
        return osm_path, SourceInfo(
            name="OpenStreetMap",
            url=osm_path.name,
            date=_osm_replication_date(osm_path),
            licence="ODbL-1.0",
            credit="© OpenStreetMap contributors (https://www.openstreetmap.org/copyright)",
        )

    dest = work_dir / "switzerland.osm.pbf"
    final_url, actual_md5 = _download_with_hash(OSM_URL, dest, "md5")
    md5_file = work_dir / "switzerland.osm.pbf.md5"
    _download_with_hash(f"{final_url}.md5", md5_file, "md5")
    md5_text = md5_file.read_text(encoding="utf-8").strip()
    expected_md5 = md5_text.split()[0].lower() if md5_text else ""
    if len(expected_md5) != 32 or actual_md5 != expected_md5:
        raise MapPackageError(
            f"Geofabrik MD5 mismatch for {final_url}: expected {expected_md5}, got {actual_md5}"
        )
    return dest, SourceInfo(
        name="OpenStreetMap",
        url=final_url,
        date=_osm_replication_date(dest),
        licence="ODbL-1.0",
        credit="© OpenStreetMap contributors (https://www.openstreetmap.org/copyright)",
    )


def _acquire_heights(heights_path: Path | None, work_dir: Path) -> tuple[Path, SourceInfo]:
    if heights_path is not None:
        if not heights_path.is_file() or heights_path.stat().st_size == 0:
            raise MapPackageError(f"heights input file is missing or empty: {heights_path}")
        return heights_path, SourceInfo(
            name="swisstopo DHM25/200m",
            url=heights_path.name,
            date=_iso_utc(heights_path.stat().st_mtime),
            licence="swisstopo free geodata",
            credit="© swisstopo",
        )

    dest = work_dir / "dhm25_200m.zip"
    final_url, actual_sha = _download_with_hash(HEIGHTS_URL, dest, "sha256")
    if actual_sha != HEIGHTS_ZIP_SHA256:
        raise MapPackageError(
            f"swisstopo DHM25 sha256 mismatch: expected {HEIGHTS_ZIP_SHA256}, got {actual_sha}"
        )
    return dest, SourceInfo(
        name="swisstopo DHM25/200m",
        url=final_url,
        date=HEIGHTS_DATE,
        licence="swisstopo free geodata",
        credit="© swisstopo",
    )


def _convert_asc_lines(lines: Iterable[str], out_path: Path) -> HeightGrid:
    header: dict[str, str] = {}
    required = {"NCOLS", "NROWS", "XLLCORNER", "YLLCORNER", "CELLSIZE", "NODATA_VALUE"}
    values = array.array("h")
    valid_count = 0
    nodata_in: float | None = None

    for raw_line in lines:
        stripped = raw_line.strip()
        if not stripped:
            continue
        if len(header) < len(required):
            parts = stripped.split()
            if len(parts) == 2 and parts[0].upper() in required:
                header[parts[0].upper()] = parts[1]
                if len(header) == len(required):
                    nodata_in = float(header["NODATA_VALUE"])
                continue
            raise MapPackageError(f"unexpected header line in ASCII grid: {stripped!r}")

        assert nodata_in is not None
        for token in stripped.split():
            val = float(token)
            if val == nodata_in:
                values.append(HEIGHTS_NODATA)
            else:
                iv = round(val)
                if iv <= HEIGHTS_NODATA or iv > 32767:
                    raise MapPackageError(f"height value {iv} out of int16 range")
                values.append(iv)
                valid_count += 1

    if len(header) < len(required):
        raise MapPackageError("incomplete ESRI ASCII grid header")

    columns = int(float(header["NCOLS"]))
    rows = int(float(header["NROWS"]))
    expected = columns * rows
    if len(values) != expected:
        raise MapPackageError(
            f"ASCII grid value count mismatch: expected {expected}, got {len(values)}"
        )
    if valid_count == 0:
        raise MapPackageError("heights grid contains no valid height values")

    if sys.byteorder != "little":
        values.byteswap()
    out_path.write_bytes(values.tobytes())

    return HeightGrid(
        columns=columns,
        rows=rows,
        west=float(header["XLLCORNER"]),
        south=float(header["YLLCORNER"]),
        cell=float(header["CELLSIZE"]),
        nodata=HEIGHTS_NODATA,
    )


def _build_heights(source_path: Path, out_path: Path) -> HeightGrid:
    if source_path.suffix.lower() == ".zip":
        with zipfile.ZipFile(source_path) as zf:
            asc_names = [n for n in zf.namelist() if n.lower().endswith(".asc")]
            if not asc_names:
                raise MapPackageError(f"no .asc file found inside {source_path.name}")
            chosen = next(
                (n for n in asc_names if Path(n).name.lower() == "dhm200.asc"), asc_names[0]
            )
            with zf.open(chosen) as raw:
                return _convert_asc_lines(io.TextIOWrapper(raw, encoding="ascii"), out_path)
    with source_path.open("r", encoding="ascii") as fh:
        return _convert_asc_lines(fh, out_path)


def _place_kind(tags: osmium.osm.TagList) -> str | None:
    if tags.get("access") in ("private", "no"):
        return None
    if tags.get("amenity") == "fuel":
        return "fuel"
    if tags.get("highway") == "services":
        return "services"
    if tags.get("highway") == "rest_area":
        return "rest_area"
    if tags.get("tourism") == "picnic_site":
        return "picnic_site"
    return None


def _area_centre(area: osmium.osm.Area) -> tuple[float, float] | None:
    min_lon = float("inf")
    max_lon = float("-inf")
    min_lat = float("inf")
    max_lat = float("-inf")
    found = False
    for ring in area.outer_rings():
        for node in ring:
            if node.location.valid():
                lon = node.location.lon
                lat = node.location.lat
                if lon < min_lon:
                    min_lon = lon
                if lon > max_lon:
                    max_lon = lon
                if lat < min_lat:
                    min_lat = lat
                if lat > max_lat:
                    max_lat = lat
                found = True
    if not found:
        return None
    return (min_lon + max_lon) / 2.0, (min_lat + max_lat) / 2.0


def _mark_motorway_places(osm_path: Path, places: list[dict[str, Any]]) -> None:
    """Riders who avoid motorways can't get to their rest areas, even if they pass right beside."""
    motorways = [
        Nearby([Point(n.lon, n.lat) for n in way.nodes if n.location.valid()], MOTORWAY_METRES)
        for way in osmium.FileProcessor(osm_path)
        .with_locations("flex_mem")
        .with_filter(osmium.filter.EntityFilter(osmium.osm.WAY))
        .with_filter(osmium.filter.TagFilter(("highway", "motorway"), ("highway", "motorway_link")))
        if isinstance(way, osmium.osm.Way) and any(n.location.valid() for n in way.nodes)
    ]
    points = [Point(place["lon"], place["lat"]) for place in places]
    areas = [
        point
        for place, point in zip(places, points, strict=True)
        if place["kind"] in ("rest_area", "services")
        and any(way.metres_until(point) is not None for way in motorways)
    ]
    for place, point in zip(places, points, strict=True):
        if any(distance_metres(point, area) < REST_AREA_METRES for area in areas):
            place["motorway"] = True


def _towns(osm_path: Path) -> list[dict[str, Any]]:
    """For the names of rides (FR2)."""
    return [
        {
            "kind": node.tags["place"],
            "lon": round(node.location.lon, 6),
            "lat": round(node.location.lat, 6),
            "name": name,
        }
        for node in osmium.FileProcessor(osm_path, osmium.osm.NODE).with_filter(
            osmium.filter.TagFilter(*(("place", kind) for kind in TOWN_SIZES))
        )
        if isinstance(node, osmium.osm.Node)
        and node.location.valid()
        and (name := (node.tags.get("name") or "").strip())
    ]


def _build_places(osm_path: Path, out_path: Path) -> None:
    tag_filter = osmium.filter.TagFilter(
        ("amenity", "fuel"),
        ("highway", "rest_area"),
        ("highway", "services"),
        ("tourism", "picnic_site"),
    )
    entity_filter = osmium.filter.EntityFilter(osmium.osm.NODE | osmium.osm.AREA)
    processor = (
        osmium.FileProcessor(osm_path)
        .with_areas(tag_filter)
        .with_filter(entity_filter)
        .with_filter(tag_filter)
    )

    seen: set[tuple[str, int]] = set()
    places: list[dict[str, Any]] = []
    fuel_count = 0

    for obj in processor:
        if isinstance(obj, osmium.osm.Node):
            key = ("n", obj.id)
            if key in seen or not obj.location.valid():
                continue
            coords: tuple[float, float] | None = (obj.location.lon, obj.location.lat)
        elif isinstance(obj, osmium.osm.Area):
            key = ("w" if obj.from_way() else "r", obj.orig_id())
            if key in seen:
                continue
            coords = _area_centre(obj)
        else:
            continue

        if coords is None:
            continue
        kind = _place_kind(obj.tags)
        if kind is None:
            continue

        seen.add(key)
        entry: dict[str, Any] = {
            "kind": kind,
            "lon": round(coords[0], 6),
            "lat": round(coords[1], 6),
        }
        for tag_key in _PLACE_OPTIONAL_TAGS:
            raw_val = obj.tags.get(tag_key)
            if raw_val:
                cleaned = raw_val.strip()
                if cleaned:
                    entry[tag_key] = cleaned
        places.append(entry)
        if kind == "fuel":
            fuel_count += 1

    if fuel_count == 0:
        raise MapPackageError("places extraction found no fuel stations")
    _mark_motorway_places(osm_path, places)
    places += _towns(osm_path)

    places.sort(key=lambda p: (p["kind"], p["lat"], p["lon"], p.get("name", "")))
    out_path.write_text(
        json.dumps(places, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )


def _extract_ring(ring: osmium.osm.NodeRefList, relation_id: int) -> list[list[float]]:
    points: list[list[float]] = []
    for node in ring:
        if not node.location.valid():
            raise MapPackageError(
                f"border relation {relation_id} has a node with an invalid location"
            )
        points.append([round(node.location.lon, 5), round(node.location.lat, 5)])
    if len(points) < 4 or points[0] != points[-1]:
        raise MapPackageError(f"border relation {relation_id} has an incomplete ring")
    return points


def build_border(osm_path: Path, out_path: Path) -> None:
    """Extract the country border multipolygon into border.json."""
    relation_id = SWITZERLAND_RELATION_ID
    id_filter = osmium.filter.IdFilter([relation_id])
    tag_filter = osmium.filter.TagFilter(("ISO3166-1", "CH"))
    processor = (
        osmium.FileProcessor(osm_path)
        .with_areas(id_filter)
        .with_filter(osmium.filter.EntityFilter(osmium.osm.AREA))
        .with_filter(tag_filter)
    )

    rings: list[list[list[float]]] = []
    found = False
    for obj in processor:
        if not isinstance(obj, osmium.osm.Area):
            continue
        if obj.from_way() or obj.orig_id() != relation_id:
            continue
        found = True
        for outer in obj.outer_rings():
            rings.append(_extract_ring(outer, relation_id))
            for inner in obj.inner_rings(outer):
                rings.append(_extract_ring(inner, relation_id))
        break

    if not found or not rings:
        raise MapPackageError(
            f"border relation {relation_id} (ISO3166-1=CH) is missing or incomplete"
        )

    try:
        Area.from_rings([[(p[0], p[1]) for p in ring] for ring in rings])
    except ValueError as exc:
        raise MapPackageError(
            f"border relation {relation_id} produced invalid geometry: {exc}"
        ) from exc

    out_path.write_text(json.dumps(rings, separators=(",", ":")), encoding="utf-8")


def _point_to_segment_dist2_m(
    px: float,
    py: float,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    kx: float,
) -> float:
    dx = (x1 - x0) * kx
    dy = (y1 - y0) * _METRES_PER_DEG
    px0 = (px - x0) * kx
    py0 = (py - y0) * _METRES_PER_DEG
    length2 = dx * dx + dy * dy
    if length2 == 0.0:
        return px0 * px0 + py0 * py0
    t = (px0 * dx + py0 * dy) / length2
    if t <= 0.0:
        return px0 * px0 + py0 * py0
    if t >= 1.0:
        ex = px0 - dx
        ey = py0 - dy
        return ex * ex + ey * ey
    rx = px0 - t * dx
    ry = py0 - t * dy
    return rx * rx + ry * ry


class _BorderAllowance:
    """Fast check for whether a point is inside the border or within 100 m of it (FR49)."""

    def __init__(self, area: Area, rings: list[list[list[float]]]) -> None:
        self._area = area
        self._limit2 = _BORDER_TOLERANCE_METRES * _BORDER_TOLERANCE_METRES
        margin_lat = (_BORDER_TOLERANCE_METRES + 1.0) / _METRES_PER_DEG
        max_abs_lat = min(89.9, max(abs(area.min_lat), abs(area.max_lat)) + margin_lat)
        cos_min = max(math.cos(math.radians(max_abs_lat)), 1e-6)
        margin_lon = (_BORDER_TOLERANCE_METRES + 1.0) / (_METRES_PER_DEG * cos_min)

        self._inv_fine_lat = _METRES_PER_DEG / _FINE_CELL_METRES
        self._inv_fine_lon = (_METRES_PER_DEG * cos_min) / _FINE_CELL_METRES
        self._inv_coarse_lat = _METRES_PER_DEG / _COARSE_CELL_METRES
        self._inv_coarse_lon = (_METRES_PER_DEG * cos_min) / _COARSE_CELL_METRES

        fine_grid: dict[tuple[int, int], list[_Segment]] = defaultdict(list)
        border_coarse: set[tuple[int, int]] = set()

        for ring in rings:
            for i in range(len(ring) - 1):
                x0, y0 = ring[i]
                x1, y1 = ring[i + 1]
                seg = (x0, y0, x1, y1)
                min_x, max_x = (x0, x1) if x0 < x1 else (x1, x0)
                min_y, max_y = (y0, y1) if y0 < y1 else (y1, y0)

                fx0 = math.floor(min_x * self._inv_fine_lon)
                fx1 = math.floor(max_x * self._inv_fine_lon)
                fy0 = math.floor(min_y * self._inv_fine_lat)
                fy1 = math.floor(max_y * self._inv_fine_lat)
                for fx in range(fx0, fx1 + 1):
                    for fy in range(fy0, fy1 + 1):
                        fine_grid[(fx, fy)].append(seg)

                cx0 = math.floor((min_x - margin_lon) * self._inv_coarse_lon)
                cx1 = math.floor((max_x + margin_lon) * self._inv_coarse_lon)
                cy0 = math.floor((min_y - margin_lat) * self._inv_coarse_lat)
                cy1 = math.floor((max_y + margin_lat) * self._inv_coarse_lat)
                for cx in range(cx0, cx1 + 1):
                    for cy in range(cy0, cy1 + 1):
                        border_coarse.add((cx, cy))

        self._fine_grid = fine_grid
        self._border_coarse = border_coarse
        self._coarse_cache: dict[tuple[int, int], bool] = {}

    def allows(self, lon: float, lat: float) -> bool:
        cc = (math.floor(lon * self._inv_coarse_lon), math.floor(lat * self._inv_coarse_lat))
        if cc not in self._border_coarse:
            inside = self._coarse_cache.get(cc)
            if inside is None:
                inside = self._area.contains(Point(lon=lon, lat=lat))
                self._coarse_cache[cc] = inside
            return inside

        if self._area.contains(Point(lon=lon, lat=lat)):
            return True

        fx = math.floor(lon * self._inv_fine_lon)
        fy = math.floor(lat * self._inv_fine_lat)
        kx = _METRES_PER_DEG * math.cos(math.radians(lat))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                segs = self._fine_grid.get((fx + dx, fy + dy))
                if not segs:
                    continue
                for x0, y0, x1, y1 in segs:
                    if _point_to_segment_dist2_m(lon, lat, x0, y0, x1, y1, kx) <= self._limit2:
                        return True
        return False


def is_unpaved(tags: Mapping[str, str]) -> bool:
    """As the routing engine sees it: without a surface, only tracks are unpaved."""
    surface = tags.get("surface", "")
    if _UNPAVED.search(surface):
        return True
    if _PAVED.search(surface):
        return False
    grade = tags.get("tracktype", "grade5" if tags.get("highway") == "track" else "grade1")
    return grade != "grade1"


def _prepare_roads(osm_path: Path, border_path: Path, out_path: Path) -> None:
    """Write a copy of osm_path without highway/route ways that leave the border (FR49), and with
    the bridge tag on unpaved roads instead of bridges (FR6). The engine can leave out bridges,
    but not unpaved roads, and nothing else here uses that tag.
    """
    area = read_border(border_path.parent)
    rings: list[list[list[float]]] = json.loads(border_path.read_text(encoding="utf-8"))
    allowance = _BorderAllowance(area, rings)

    out_path.unlink(missing_ok=True)
    kept_highways = 0
    with osmium.SimpleWriter(str(out_path)) as writer:
        processor = (
            osmium.FileProcessor(osm_path)
            .with_locations("flex_mem")
            .with_filter(osmium.filter.EntityFilter(osmium.osm.WAY))
            .with_filter(osmium.filter.KeyFilter("highway", "route"))
            .handler_for_filtered(writer)
        )
        for way in processor:
            if not isinstance(way, osmium.osm.Way) or not way.nodes:
                continue
            if not all(
                node.location.valid() and allowance.allows(node.location.lon, node.location.lat)
                for node in way.nodes
            ):
                continue
            tags = dict(way.tags)
            kept_highways += "highway" in tags
            unpaved = (
                is_unpaved(tags)
                and osmium.geom.haversine_distance(way.nodes) >= SHORTEST_UNPAVED_METRES
            )
            if unpaved or "bridge" in tags:
                writer.add_way(way.replace(tags={**tags, "bridge": "yes" if unpaved else "no"}))
            else:
                writer.add_way(way)

    if kept_highways == 0:
        raise MapPackageError("border filter left no highway ways inside the covered area")


def _run_valhalla_tool(tool: str, args: list[str]) -> None:
    bin_dir = Path(sys.executable).parent
    exe = bin_dir / tool
    if not exe.exists():
        raise MapPackageError(f"Valhalla tool not found: {exe}")
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    proc = subprocess.run([str(exe), *args], env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()[-1000:]
        raise MapPackageError(f"{tool} failed (exit {proc.returncode}): {detail}")


def _build_valhalla_tiles(osm_path: Path, work_dir: Path, extract_path: Path, threads: int) -> None:
    tile_dir = work_dir / "tiles"
    admin_db = work_dir / "admins.sqlite"
    config_path = work_dir / "valhalla.json"

    if tile_dir.exists():
        shutil.rmtree(tile_dir)
    tile_dir.mkdir(parents=True, exist_ok=True)
    if admin_db.exists():
        admin_db.unlink()

    _run_valhalla_tool(
        "valhalla_build_config",
        [
            "--mjolnir-tile-dir",
            str(tile_dir),
            "--mjolnir-tile-extract",
            str(extract_path),
            "--mjolnir-admin",
            str(admin_db),
            "--mjolnir-concurrency",
            str(threads),
            "--output",
            str(config_path),
        ],
    )
    if not config_path.is_file() or config_path.stat().st_size == 0:
        raise MapPackageError("valhalla_build_config produced no config file")

    _run_valhalla_tool("valhalla_build_admins", ["-c", str(config_path), str(osm_path)])
    if not admin_db.is_file() or admin_db.stat().st_size == 0:
        raise MapPackageError("valhalla_build_admins produced no admin database")

    _run_valhalla_tool(
        "valhalla_build_tiles",
        ["-c", str(config_path), "-j", str(threads), str(osm_path)],
    )
    if not any(tile_dir.rglob("*.gph")):
        raise MapPackageError("valhalla_build_tiles produced no routing tiles")

    _run_valhalla_tool("valhalla_build_extract", ["-c", str(config_path), "-O"])
    if not extract_path.is_file() or extract_path.stat().st_size == 0:
        raise MapPackageError("valhalla_build_extract produced no tiles.tar")

    with tarfile.open(extract_path, "r") as tf:
        if not any(m.name.endswith(".gph") for m in tf.getmembers()):
            raise MapPackageError("tiles.tar contains no routing tiles")


def _swap_into_place(staging_dir: Path, out_dir: Path) -> None:
    if not out_dir.exists():
        staging_dir.rename(out_dir)
        return
    old_dir = Path(tempfile.mkdtemp(prefix=f".{out_dir.name}.old.", dir=out_dir.parent))
    old_dir.rmdir()
    out_dir.rename(old_dir)
    try:
        staging_dir.rename(out_dir)
    except Exception:
        old_dir.rename(out_dir)
        raise
    shutil.rmtree(old_dir, ignore_errors=True)


def build_package(
    out_dir: Path,
    work_dir: Path | None = None,
    osm_path: Path | None = None,
    heights_path: Path | None = None,
    threads: int = 2,
    passes: Mapping[str, Pass] | None = None,
) -> Path:
    """Build a complete, verified map package and move it atomically to out_dir."""
    if threads < 1:
        raise MapPackageError("threads must be at least 1")

    out_dir = out_dir.resolve()
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    own_work = work_dir is None
    work_path = (
        Path(tempfile.mkdtemp(prefix="dryline-mapwork-"))
        if work_dir is None
        else work_dir.resolve()
    )
    work_path.mkdir(parents=True, exist_ok=True)
    staging_dir = Path(tempfile.mkdtemp(prefix=f".{out_dir.name}.tmp.", dir=out_dir.parent))
    staging_dir.chmod(0o755)  # mkdtemp allows only the owner, but the app may run as another user.

    try:
        resolved_osm, osm_source = _acquire_osm(osm_path, work_path)
        resolved_heights, heights_source = _acquire_heights(heights_path, work_path)

        heights_grid = _build_heights(resolved_heights, staging_dir / "heights.bin")
        with HeightReader(staging_dir / "heights.bin", **asdict(heights_grid)) as reader:
            build_tunnels(resolved_osm, reader.height, staging_dir / TUNNELS_NAME)
        _build_places(resolved_osm, staging_dir / "places.json")
        border_path = staging_dir / "border.json"
        build_border(resolved_osm, border_path)
        filtered_osm = work_path / "filtered.osm.pbf"
        _prepare_roads(resolved_osm, border_path, filtered_osm)
        _build_valhalla_tiles(filtered_osm, work_path, staging_dir / "tiles.tar", threads)
        tunnels = read_tunnels(staging_dir)
        with HeightReader(
            staging_dir / "heights.bin", **asdict(heights_grid), tunnels=tunnels
        ) as reader:
            build_exits(staging_dir, reader, passes or {})

        files_meta: dict[str, dict[str, Any]] = {}
        for filename in sorted(REQUIRED_FILES | OPTIONAL_FILES):
            size, digest = sha256_file(staging_dir / filename)
            files_meta[filename] = {"size": size, "sha256": digest}

        manifest_data = {
            "format": MANIFEST_FORMAT,
            "built": _iso_utc(),
            "sources": [
                {
                    "name": s.name,
                    "url": s.url,
                    "date": s.date,
                    "licence": s.licence,
                    "credit": s.credit,
                }
                for s in (osm_source, heights_source)
            ],
            "heights": {
                "columns": heights_grid.columns,
                "rows": heights_grid.rows,
                "west": heights_grid.west,
                "south": heights_grid.south,
                "cell": heights_grid.cell,
                "nodata": heights_grid.nodata,
            },
            "files": files_meta,
        }
        (staging_dir / MANIFEST_NAME).write_text(
            json.dumps(manifest_data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

        for file in staging_dir.iterdir():
            file.chmod(0o644)
        verify_package(staging_dir)
        _swap_into_place(staging_dir, out_dir)
        return out_dir
    except Exception:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        raise
    finally:
        if own_work and work_path.exists():
            shutil.rmtree(work_path, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a Dryline map package.")
    parser.add_argument("--out", required=True, type=Path, help="Output package directory")
    parser.add_argument("--work", type=Path, default=None, help="Working directory for build files")
    parser.add_argument("--osm", type=Path, default=None, help="Local .osm.pbf input file")
    parser.add_argument(
        "--heights", type=Path, default=None, help="Local DHM200 .asc or .zip input file"
    )
    parser.add_argument(
        "--threads", type=int, default=2, help="Valhalla tile build concurrency (default: 2)"
    )
    parser.add_argument(
        "--content", type=Path, default=None, help="Content folder, for the ways out of its passes"
    )
    args = parser.parse_args(argv)
    try:
        result = build_package(
            out_dir=args.out,
            work_dir=args.work,
            osm_path=args.osm,
            heights_path=args.heights,
            threads=args.threads,
            passes=read_folder(args.content).passes if args.content else None,
        )
    except (MapPackageError, ContentError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Map package built at {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
