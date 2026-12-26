"""Valhalla routing adapter (QR15, QR11, QR26, FR2)."""

from __future__ import annotations

import copy
import json
import math
import queue
import tarfile
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import valhalla
from valhalla.midgard.utils import decode_polyline

from dryline.core.content import distance_metres
from dryline.core.routing import Curviness, Leg, NoRouteError, Point, Roads, RoutingError

TIME_FACTOR = 1.3
MAX_CONCURRENT_ROUTES = 3
# Measured on 26 December 2026: up to 0.5 has no effect at all.
USE_CURVATURE: dict[Curviness, float] = {"direct": 0, "some": 0.75, "most": 1}
SEARCH_CUTOFF_METRES = 2000
MAX_AVOIDED = 50  # The limit of Valhalla.
UNPAVED_METRES = 50.0  # Less is a crossing or a yard.
WAYS_AROUND = 3  # A way around one unpaved road can lead to the next.
END_METRES = 500.0  # The rider chose a place there, so its own road is fine.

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


type _Avoid = tuple[Point, ...]


def _middle(line: Sequence[Point], first: int, last: int) -> Point:
    """On the road, but never at its end, where other roads begin."""
    a, b = line[(first + last) // 2], line[(first + last + 1) // 2]
    return Point((a.lon + b.lon) / 2, (a.lat + b.lat) / 2)


class ValhallaRouter:
    """In-process Valhalla motorcycle router with bounded concurrency and memory."""

    _actors: queue.Queue[valhalla.Actor]
    _roads: Roads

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
        self._roads = Roads()
        self._actors = queue.Queue(maxsize=MAX_CONCURRENT_ROUTES)

        # Pass a temporary file path so pyvalhalla does not leak a NamedTemporaryFile(delete=False).
        with tempfile.TemporaryDirectory() as tmp_dir:
            config_path = Path(tmp_dir) / "valhalla.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            for _ in range(MAX_CONCURRENT_ROUTES):
                self._actors.put(valhalla.Actor(config_path))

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
            legs = self._ask(actor, stops, tuple(avoid))
            if self._roads.unpaved:
                return tuple(leg for leg, _ in legs)
            # Each on its own, so that the same two stops always get the same way.
            return tuple(
                self._paved(actor, stops[i : i + 2], tuple(avoid), leg, shape)
                for i, (leg, shape) in enumerate(legs)
            )
        finally:
            self._actors.put(actor)

    def _options(self) -> dict[str, Any]:
        return {
            "use_highways": 1 if self._roads.motorways else 0,
            "use_curvature": USE_CURVATURE[self._roads.curviness],
            # Also car trains. Both need a ticket and a timetable.
            "exclude_ferries": True,
            "exclude_tolls": not self._roads.tolls,
        }

    def _ask(
        self, actor: valhalla.Actor, stops: Sequence[Point], avoid: _Avoid
    ) -> list[tuple[Leg, str]]:
        """Each leg with its line as the engine writes it."""
        request = {
            "locations": [{"lon": stop.lon, "lat": stop.lat, "type": "break"} for stop in stops],
            "costing": "motorcycle",
            "costing_options": {"motorcycle": self._options()},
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
        return [
            (
                Leg(
                    metres=float(leg["summary"]["length"]) * 1000.0,
                    seconds=float(leg["summary"]["time"]) * TIME_FACTOR,
                    line=tuple(
                        Point(lon=lon, lat=lat)
                        for lon, lat in decode_polyline(leg["shape"], 6, "lnglat")
                    ),
                ),
                leg["shape"],
            )
            for leg in response["trip"]["legs"]
        ]

    def _paved(
        self, actor: valhalla.Actor, ends: Sequence[Point], avoid: _Avoid, leg: Leg, shape: str
    ) -> Leg:
        """The way with the least unpaved road (FR6). The engine can't leave it out by itself:
        its own setting has no effect for motorcycles.
        """
        best, least = leg, math.inf
        for left in range(WAYS_AROUND, -1, -1):
            metres, places = self._unpaved(actor, leg, shape)
            if metres < least:
                best, least = leg, metres
            if metres < UNPAVED_METRES or not places or not left:
                break
            avoid += places
            try:
                ((leg, shape),) = self._ask(actor, ends, avoid)
            except NoRouteError:
                break
        return best

    def _unpaved(self, actor: valhalla.Actor, leg: Leg, shape: str) -> tuple[float, _Avoid]:
        """How long the unpaved roads are, and a place on each that isn't close to the ends."""
        try:
            answer = actor.trace_attributes(
                {
                    "encoded_polyline": shape,
                    "costing": "motorcycle",
                    "costing_options": {"motorcycle": self._options()},
                    "shape_match": "edge_walk",
                    "filters": {
                        "attributes": [
                            "edge.length",
                            "edge.unpaved",
                            "edge.begin_shape_index",
                            "edge.end_shape_index",
                        ],
                        "action": "include",
                    },
                }
            )
        except valhalla.ValhallaError:
            return 0.0, ()  # About one way in 400. It stays as it is.
        unpaved = [edge for edge in answer["edges"] if edge.get("unpaved")]
        places = [
            _middle(leg.line, edge["begin_shape_index"], edge["end_shape_index"])
            for edge in unpaved
        ]
        first, last = leg.line[0], leg.line[-1]
        return sum(edge["length"] for edge in unpaved) * 1000, tuple(
            place
            for place in places
            if min(distance_metres(place, first), distance_metres(place, last)) > END_METRES
        )
