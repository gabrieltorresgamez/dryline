"""Heights of the road in tunnels, where the height model only knows the mountain (FR13, FR18)."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from collections.abc import Callable, Mapping
from itertools import pairwise
from pathlib import Path

import numpy as np
import osmium

from dryline.core.content import distance_metres
from dryline.core.routing import Point
from dryline.mappackage.manifest import MapPackageError

TUNNELS_NAME = "tunnels.json"
# Without service roads: they branch off inside tunnels, often without being marked as one.
_CLASSES = (
    *("motorway", "trunk", "primary", "secondary", "tertiary"),
    *("motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link"),
    *("unclassified", "residential", "living_street", "road"),
)
_STEP = 1e-5  # Degrees, about a metre
_NOISE = 2e-6  # The routing engine moves points by up to about 20 cm.

type TunnelHeights = Mapping[tuple[int, int], float]


def build_tunnels(
    osm_path: Path, ground: Callable[[float, float], float | None], out_path: Path
) -> None:
    """Write a height for each point inside a tunnel, from the ground at its open ends.

    Points instead of lines, so that a road that crosses above keeps its own height.
    """
    at: dict[int, Point] = {}
    beside: dict[int, dict[int, float]] = defaultdict(dict)  # The neighbours, in metres
    for way in (
        osmium.FileProcessor(osm_path)
        .with_locations("flex_mem")
        .with_filter(osmium.filter.EntityFilter(osmium.osm.WAY))
        .with_filter(osmium.filter.TagFilter(("tunnel", "yes")))
    ):
        if not isinstance(way, osmium.osm.Way) or way.tags.get("highway") not in _CLASSES:
            continue
        nodes = [node for node in way.nodes if node.location.valid()]
        for node in nodes:
            at[node.ref] = Point(node.lon, node.lat)
        for a, b in pairwise(nodes):
            if a.ref != b.ref:
                metres = max(distance_metres(at[a.ref], at[b.ref]), 0.1)
                beside[a.ref][b.ref] = beside[b.ref][a.ref] = metres

    ends: dict[int, float] = {}
    for way in (
        osmium.FileProcessor(osm_path)
        .with_filter(osmium.filter.EntityFilter(osmium.osm.WAY))
        .with_filter(osmium.filter.TagFilter(*(("highway", one) for one in _CLASSES)))
    ):
        if not isinstance(way, osmium.osm.Way) or way.tags.get("tunnel") == "yes":
            continue
        for node in way.nodes:
            if (point := at.get(node.ref)) and (height := ground(point.lon, point.lat)) is not None:
                ends[node.ref] = height

    inside = _between(beside, ends)
    rows = sorted((round(at[i].lon, 6), round(at[i].lat, 6), round(h)) for i, h in inside.items())
    out_path.write_text(json.dumps(rows, separators=(",", ":")), encoding="utf-8")


def _between(
    beside: Mapping[int, Mapping[int, float]], ends: Mapping[int, float]
) -> dict[int, float]:
    """An even slope between the ends, also if tunnels meet underground.

    Each point gets the mean of its neighbours, and closer ones count more. Tunnels without any
    end are left out.
    """
    found: dict[int, float] = {}
    seen = set(ends)
    for start in beside:
        if start in seen:
            continue
        seen.add(start)
        tunnel = [start]
        for one in tunnel:  # Grows while it runs.
            new = [other for other in beside[one] if other not in seen]
            seen.update(new)
            tunnel += new
        if not any(other in ends for one in tunnel for other in beside[one]):
            continue
        index = {one: i for i, one in enumerate(tunnel)}
        weights = np.zeros((len(tunnel), len(tunnel)))
        known = np.zeros(len(tunnel))
        for one, i in index.items():
            for other, metres in beside[one].items():
                weights[i, i] += 1 / metres
                if other in ends:
                    known[i] += ends[other] / metres
                else:
                    weights[i, index[other]] -= 1 / metres
        found.update(zip(tunnel, np.linalg.solve(weights, known).tolist(), strict=True))
    return found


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
