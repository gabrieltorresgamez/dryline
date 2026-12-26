"""Read the heights of the road in tunnels from tunnels.json (FR13, FR18)."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from pathlib import Path

from dryline.mappackage.manifest import MapPackageError

TUNNELS_NAME = "tunnels.json"
_STEP = 1e-5  # Degrees, about a metre
_NOISE = 2e-6  # The routing engine moves points by up to about 20 cm.

type TunnelHeights = Mapping[tuple[int, int], float]


def read_tunnels(package_dir: Path) -> TunnelHeights:
    """By position, see tunnel_key."""
    try:
        rows = json.loads((package_dir / TUNNELS_NAME).read_text(encoding="utf-8"))
        found = {
            tunnel_key(lon + dx, lat + dy): float(height)
            for lon, lat, height in rows
            for dx in (-_NOISE, _NOISE)
            for dy in (-_NOISE, _NOISE)
        }
    except (OSError, ValueError, TypeError, OverflowError) as error:
        raise MapPackageError(f"can't read {TUNNELS_NAME}: {type(error).__name__}") from error
    if not all(math.isfinite(height) for height in found.values()):
        raise MapPackageError(f"{TUNNELS_NAME} has a height that isn't a number")
    return found


def tunnel_key(lon: float, lat: float) -> tuple[int, int]:
    return round(lon / _STEP), round(lat / _STEP)
