"""Read and validate fuel stations and rest stops from places.json (FR8, FR28, FR49)."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from dryline.core.area import Area
from dryline.core.places import Place, PlaceKind, Station
from dryline.core.routing import Point
from dryline.mappackage.manifest import MapPackageError

PLACES_NAME = "places.json"
DEFAULT_STATION_NAME = "Fuel station"
MAX_STATION_NAME_LENGTH = 80
MAX_OPENING_HOURS_LENGTH = 200
DEFAULT_PLACE_NAMES: dict[PlaceKind, str] = {
    "fuel": DEFAULT_STATION_NAME,
    "rest_area": "Rest area",
    "services": "Services",
    "picnic_site": "Picnic site",
}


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


def read_places(package_dir: Path, area: Area) -> tuple[Place, ...]:
    """Load public fuel stations and rest stops inside area from places.json."""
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

    places: list[Place] = []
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
        hours_text = _optional_text(entry, "opening_hours")

        if kind not in DEFAULT_PLACE_NAMES:
            continue
        place_kind: PlaceKind = kind
        point = Point(lon=lon, lat=lat)
        if not area.contains(point):
            continue

        label = (name_text or brand_text or DEFAULT_PLACE_NAMES[place_kind])[
            :MAX_STATION_NAME_LENGTH
        ]
        hours = hours_text[:MAX_OPENING_HOURS_LENGTH] if hours_text else None
        places.append(Place(place_kind, label, point, hours, entry.get("motorway") is True))

    return tuple(places)


def stations_of(places: Iterable[Place]) -> tuple[Station, ...]:
    """Where rides can lead and groups can meet."""
    return tuple(
        Station(name=one.name, point=one.point)
        for one in places
        if one.kind == "fuel" and not one.is_on_motorway
    )
