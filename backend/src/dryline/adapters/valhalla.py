"""Valhalla routing adapter (QR15, QR11, QR26, FR2)."""

from __future__ import annotations

import copy
import json
import queue
import tarfile
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import valhalla
from valhalla.midgard.utils import decode_polyline

from dryline.core.routing import Leg, NoRouteError, Point, RoutingError

TIME_FACTOR = 1.3
MAX_CONCURRENT_ROUTES = 3
USE_HIGHWAYS = 0
USE_CURVATURE = 1
SEARCH_CUTOFF_METRES = 2000
MAX_AVOIDED = 50  # The limit of Valhalla.

# Valhalla codes for unroutable stops, stops too far from a road, or stops outside the map.
_NO_ROUTE_CODES = frozenset({170, 171, 442, 444})


def _build_config(tiles: Path) -> dict[str, Any]:
    # The library returns its own defaults, not a copy, so changes would add up.
    config: dict[str, Any] = copy.deepcopy(valhalla.get_config(tile_extract=tiles, tile_dir=""))
    config["logging"]["type"] = ""
    config["mjolnir"]["logging"] = {"type": ""}
    config["loki"]["service_defaults"]["search_cutoff"] = SEARCH_CUTOFF_METRES
    limits = config["service_limits"]
    limits["allow_hard_exclusions"] = True  # Without it, exclude_ferries is ignored.
    # Straight-line limit over all stops. The default of 500 km refuses long tours.
    limits["motorcycle"]["max_distance"] = 1e9

    thor: dict[str, Any] = config["thor"]
    for key, value in list(thor.items()):
        if key.startswith("max_reserved_labels_count_"):
            thor[key] = value // 10
    thor["clear_reserved_memory"] = True
    return config


class ValhallaRouter:
    """In-process Valhalla motorcycle router with bounded concurrency and memory."""

    def __init__(self, tiles: Path) -> None:
        if not tiles.is_file():
            raise FileNotFoundError(f"tiles file not found: {tiles}")
        if tiles.stat().st_size == 0:
            raise ValueError(f"tiles file is empty: {tiles}")
        # Valhalla accepts any file, and then finds no road anywhere.
        with tarfile.open(tiles) as tar:
            if not any(member.name.endswith(".gph") for member in tar):
                raise ValueError(f"tiles file has no routing tiles: {tiles}")

        config = _build_config(tiles)
        self._actors: queue.Queue[valhalla.Actor] = queue.Queue(maxsize=MAX_CONCURRENT_ROUTES)

        # Pass a temporary file path so pyvalhalla does not leak a NamedTemporaryFile(delete=False).
        with tempfile.TemporaryDirectory() as tmp_dir:
            config_path = Path(tmp_dir) / "valhalla.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            for _ in range(MAX_CONCURRENT_ROUTES):
                self._actors.put(valhalla.Actor(config_path))

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        """Calculate one motorcycle leg per neighbouring pair of stops."""
        if len(stops) < 2:
            raise ValueError("at least two stops are required")

        request = {
            "locations": [{"lon": stop.lon, "lat": stop.lat, "type": "break"} for stop in stops],
            "costing": "motorcycle",
            "costing_options": {
                "motorcycle": {
                    "use_highways": USE_HIGHWAYS,
                    "use_curvature": USE_CURVATURE,
                    # Also car trains. Both need a ticket and a timetable.
                    "exclude_ferries": True,
                }
            },
            "exclude_locations": [{"lon": p.lon, "lat": p.lat} for p in avoid[:MAX_AVOIDED]],
            "directions_type": "none",
            "units": "kilometers",
        }

        actor = self._actors.get()
        try:
            response = actor.route(request)
        except valhalla.ValhallaError as exc:
            if exc.code in _NO_ROUTE_CODES:
                raise NoRouteError(f"no route found (code {exc.code})") from None
            raise RoutingError(f"routing failed (code {exc.code})") from None
        finally:
            self._actors.put(actor)

        return tuple(
            Leg(
                metres=float(leg["summary"]["length"]) * 1000.0,
                seconds=float(leg["summary"]["time"]) * TIME_FACTOR,
                line=tuple(
                    Point(lon=lon, lat=lat)
                    for lon, lat in decode_polyline(leg["shape"], 6, "lnglat")
                ),
            )
            for leg in response["trip"]["legs"]
        )
