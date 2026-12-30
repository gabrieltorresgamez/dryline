"""Fuel stations and rest stops along riding routes (FR8, FR28)."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from dryline.core.routing import Point

type PlaceKind = Literal["fuel", "rest_area", "services", "picnic_site"]


@dataclass(frozen=True, slots=True)
class Station:
    """A public fuel station."""

    name: str
    point: Point


@dataclass(frozen=True, slots=True)
class Place:
    """A public fuel station or rest stop along the road."""

    kind: PlaceKind
    name: str
    point: Point
    opening_hours: str | None = None
    is_on_motorway: bool = False  # Not reachable from any other road


def spread(stations: Iterable[Station], kilometres: float) -> tuple[Point, ...]:
    """The first one in each square of about this size."""
    # 111 km per degree to the north, and 76 to the east in Switzerland
    found: dict[tuple[int, int], Point] = {}
    for one in stations:
        square = int(one.point.lon * 76 / kilometres), int(one.point.lat * 111 / kilometres)
        found.setdefault(square, one.point)
    return tuple(found.values())


@dataclass(frozen=True, slots=True)
class Town:
    """For the names of rides."""

    name: str
    point: Point
    size: int  # 0: village, 1: town, 2: city


def nearest(towns: Iterable[Town], point: Point) -> str:
    """The name of the nearest one of any size. Empty if there are none."""

    def away(one: Town) -> float:
        # As above. Exact enough to compare, and quick for thousands of them
        return ((one.point.lon - point.lon) * 76) ** 2 + ((one.point.lat - point.lat) * 111) ** 2

    found = min(towns, key=away, default=None)
    return found.name if found else ""
