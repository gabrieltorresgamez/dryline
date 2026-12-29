"""Valhalla routing adapter (QR15, QR11, QR26, FR2)."""

from __future__ import annotations

import copy
import json
import queue
import tarfile
import tempfile
import weakref
from collections.abc import Sequence
from itertools import pairwise
from pathlib import Path
from typing import Any

import valhalla
from valhalla.midgard.utils import decode_polyline

from dryline.core.own import MAX_STOPS
from dryline.core.routing import (
    MOST_ROAD_METRES,
    Curviness,
    Leg,
    NoRouteError,
    Point,
    Roads,
    RoutingError,
    TooLongError,
)

TIME_FACTOR = 1.3
MAX_CONCURRENT_ROUTES = 3
# Measured on 26 December 2026: up to 0.5 has no effect at all.
USE_CURVATURE: dict[Curviness, float] = {"direct": 0, "some": 0.75, "most": 1}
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
    limits["motorcycle"]["max_locations"] = MAX_STOPS + 2  # With the start and the end

    thor: dict[str, Any] = config["thor"]
    for key, value in list(thor.items()):
        if key.startswith("max_reserved_labels_count_"):
            thor[key] = value // 10
    thor["clear_reserved_memory"] = True
    return config


class ValhallaRouter:
    """In-process Valhalla motorcycle router with bounded concurrency and memory."""

    _actors: queue.Queue[valhalla.Actor]
    _roads: Roads

    def __init__(self, tiles: Path, *, at_once: int = MAX_CONCURRENT_ROUTES) -> None:
        if not tiles.is_file():
            raise FileNotFoundError(f"tiles file not found: {tiles}")
        if tiles.stat().st_size == 0:
            raise ValueError(f"tiles file is empty: {tiles}")
        # Valhalla accepts any file, and then finds no road anywhere.
        with tarfile.open(tiles) as tar:
            if not any(member.name.endswith(".gph") for member in tar):
                raise ValueError(f"tiles file has no routing tiles: {tiles}")

        config = _build_config(tiles)
        self._roads = Roads()
        self._actors = queue.Queue(maxsize=at_once)

        # Pass a temporary file path so pyvalhalla does not leak a NamedTemporaryFile(delete=False).
        with tempfile.TemporaryDirectory() as tmp_dir:
            config_path = Path(tmp_dir) / "valhalla.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            for _ in range(at_once):
                self._actors.put(valhalla.Actor(config_path))
        # Also when Python ends. Threads can still hold this router then, and the engine would
        # report its parts as leaked (#245).
        weakref.finalize(self._actors, self._actors.queue.clear)

    def preferring(self, roads: Roads) -> ValhallaRouter:
        """Shares the engine, so that the limits of memory and concurrency stay."""
        other = copy.copy(self)
        other._roads = roads
        return other

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        """Calculate one motorcycle leg per neighbouring pair of stops."""
        if len(stops) < 2:
            raise ValueError("at least two stops are required")
        actor = self._actors.get()
        try:
            return self._legs(actor, stops, avoid)
        finally:
            self._actors.put(actor)

    def _legs(
        self, actor: valhalla.Actor, stops: Sequence[Point], avoid: Sequence[Point]
    ) -> tuple[Leg, ...]:
        """Better an unpaved road than no way at all (FR6), but only between the stops that need it,
        so that the same two stops always get the same way.
        """
        if self._roads.unpaved:
            return self._ask(actor, stops, avoid, unpaved=True)
        try:
            return self._ask(actor, stops, avoid, unpaved=False)
        except NoRouteError:
            if len(stops) == 2:
                return self._ask(actor, stops, avoid, unpaved=True)
        legs: list[Leg] = []
        for pair in pairwise(stops):
            legs += self._legs(actor, pair, avoid)
            if sum(leg.metres for leg in legs) > MOST_ROAD_METRES:
                raise TooLongError
        return tuple(legs)

    def _options(self, unpaved: bool) -> dict[str, Any]:
        return {
            "use_highways": 1 if self._roads.motorways else 0,
            "use_curvature": USE_CURVATURE[self._roads.curviness],
            # Also car trains. Both need a ticket and a timetable.
            "exclude_ferries": True,
            "exclude_tolls": not self._roads.tolls,
            # The map package marks unpaved roads as bridges, and nothing else. The engine's own
            # setting for unpaved roads has no effect for motorcycles.
            "exclude_bridges": not unpaved,
        }

    def _ask(
        self, actor: valhalla.Actor, stops: Sequence[Point], avoid: Sequence[Point], unpaved: bool
    ) -> tuple[Leg, ...]:
        request = {
            "locations": [{"lon": stop.lon, "lat": stop.lat, "type": "break"} for stop in stops],
            "costing": "motorcycle",
            "costing_options": {"motorcycle": self._options(unpaved)},
            "exclude_locations": [{"lon": p.lon, "lat": p.lat} for p in avoid[:MAX_AVOIDED]],
            "directions_type": "none",
            "units": "kilometers",
        }
        try:
            response = actor.route(request)
        except valhalla.ValhallaError as exc:
            if exc.code in _NO_ROUTE_CODES:
                raise NoRouteError(f"no route found (code {exc.code})") from None
            raise RoutingError(f"routing failed (code {exc.code})") from None
        # Before the points are read, because they need the most memory.
        kilometres = sum(float(leg["summary"]["length"]) for leg in response["trip"]["legs"])
        if kilometres * 1000.0 > MOST_ROAD_METRES:
            raise TooLongError
        return tuple(
            Leg(
                metres=float(leg["summary"]["length"]) * 1000.0,
                seconds=float(leg["summary"]["time"]) * TIME_FACTOR,
                line=tuple(map(Point._make, decode_polyline(leg["shape"], 6, "lnglat"))),
            )
            for leg in response["trip"]["legs"]
        )
