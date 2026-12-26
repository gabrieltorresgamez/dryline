"""Read and validate border.json from a map package (FR49)."""

from __future__ import annotations

import json
from pathlib import Path

from dryline.core.area import Area
from dryline.mappackage.manifest import MapPackageError

BORDER_NAME = "border.json"


def read_border(package_dir: Path) -> Area:
    """Load border.json from package_dir as a validated Area."""
    path = package_dir / BORDER_NAME
    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MapPackageError(f"can't read {BORDER_NAME} in {package_dir}: {exc}") from exc

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise MapPackageError(f"invalid {BORDER_NAME} JSON: {exc}") from exc

    if not isinstance(data, list) or not data:
        raise MapPackageError(f"{BORDER_NAME} must be a non-empty list of rings")

    rings: list[list[tuple[float, float]]] = []
    for raw_ring in data:
        if not isinstance(raw_ring, list):
            raise MapPackageError(f"{BORDER_NAME} rings must be lists of [lon, lat] pairs")
        ring: list[tuple[float, float]] = []
        for pair in raw_ring:
            if not isinstance(pair, list) or len(pair) != 2:
                raise MapPackageError(f"{BORDER_NAME} points must be [lon, lat] pairs")
            lon, lat = pair
            if (
                isinstance(lon, bool)
                or isinstance(lat, bool)
                or not isinstance(lon, (int, float))
                or not isinstance(lat, (int, float))
            ):
                raise MapPackageError(f"{BORDER_NAME} coordinates must be numbers")
            ring.append((float(lon), float(lat)))
        rings.append(ring)

    try:
        return Area.from_rings(rings)
    except ValueError as exc:
        raise MapPackageError(f"invalid {BORDER_NAME}: {exc}") from exc
