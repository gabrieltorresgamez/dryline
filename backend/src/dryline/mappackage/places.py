"""Read and validate fuel stations from places.json in a map package (FR8, FR28, FR49)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from dryline.core.area import Area
from dryline.core.places import Station
from dryline.core.routing import Point
from dryline.mappackage.manifest import MapPackageError

PLACES_NAME = "places.json"
DEFAULT_STATION_NAME = "Fuel station"
MAX_STATION_NAME_LENGTH = 80


def _optional_text(entry: dict[str, Any], key: str) -> str:
    value = entry.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise MapPackageError(f"{PLACES_NAME} {key!r} must be a string")
    return value.strip()


def _parse_coord(entry: dict[str, Any], key: str) -> float:
    value = entry.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise MapPackageError(f"{PLACES_NAME} {key!r} must be a finite number")
    return float(value)


def read_stations(package_dir: Path, area: Area) -> tuple[Station, ...]:
    """Load public fuel stations inside area from places.json."""
    path = package_dir / PLACES_NAME
    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MapPackageError(f"can't read {PLACES_NAME} in {package_dir}: {exc}") from exc

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise MapPackageError(f"invalid {PLACES_NAME} JSON: {exc}") from exc

    if not isinstance(data, list):
        raise MapPackageError(f"{PLACES_NAME} must be a list of place objects")

    stations: list[Station] = []
    for entry in data:
        if not isinstance(entry, dict):
            raise MapPackageError(f"{PLACES_NAME} entries must be JSON objects")
        kind = entry.get("kind")
        if not isinstance(kind, str):
            raise MapPackageError(f"{PLACES_NAME} entry 'kind' must be a string")
        lon = _parse_coord(entry, "lon")
        lat = _parse_coord(entry, "lat")
        name_text = _optional_text(entry, "name")
        brand_text = _optional_text(entry, "brand")

        if kind != "fuel":
            continue
        point = Point(lon=lon, lat=lat)
        if not area.contains(point):
            continue

        label = (name_text or brand_text or DEFAULT_STATION_NAME)[:MAX_STATION_NAME_LENGTH]
        stations.append(Station(name=label, point=point))

    return tuple(stations)
