"""How the ways out of the places begin that generated loops choose from (FR2, QR2).

Calculated with the map package, because it takes longer than a search.
"""

import json
from array import array
from collections.abc import Mapping
from pathlib import Path

from dryline.adapters.heights import HeightReader
from dryline.adapters.valhalla import ValhallaRouter
from dryline.core.content import Pass
from dryline.core.generating import Exit, exits_of
from dryline.core.places import spread
from dryline.core.routing import Point
from dryline.mappackage.border import read_border
from dryline.mappackage.manifest import MapPackageError
from dryline.mappackage.places import read_places, stations_of
from dryline.planner import STOPS_KM

EXITS_NAME = "exits.json"


def build_exits(package: Path, heights: HeightReader, passes: Mapping[str, Pass]) -> None:
    stations = stations_of(read_places(package, read_border(package)))
    places = [*(one.point for one in passes.values()), *spread(stations, STOPS_KM)]
    router = ValhallaRouter(package / "tiles.tar", at_once=1)
    found = exits_of(places, router, passes, lambda point: heights.height(point.lon, point.lat))
    rows = [
        [*place, [[one.angle, sorted(one.passes), one.is_high, [*one.squares]] for one in ways]]
        for place, ways in found.items()
    ]
    (package / EXITS_NAME).write_text(json.dumps(rows, separators=(",", ":")), encoding="utf-8")


def read_exits(package: Path) -> dict[Point, tuple[Exit, ...]]:
    """None in packages from before they were added. Searches then calculate more routes."""
    path = package / EXITS_NAME
    if not path.exists():
        return {}
    try:
        return {
            Point(float(lon), float(lat)): tuple(
                Exit(float(angle), frozenset(passes), bool(is_high), array("i", squares))
                for angle, passes, is_high, squares in ways
            )
            for lon, lat, ways in json.loads(path.read_text(encoding="utf-8"))
        }
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        raise MapPackageError(f"invalid {EXITS_NAME}: {exc}") from exc
