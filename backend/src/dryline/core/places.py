"""Fuel stations along riding routes (FR8, FR28)."""

from collections.abc import Iterable
from dataclasses import dataclass

from dryline.core.routing import Point


@dataclass(frozen=True, slots=True)
class Station:
    """A public fuel station."""

    name: str
    point: Point


def spread(stations: Iterable[Station], kilometres: float) -> tuple[Point, ...]:
    """The first one in each square of about this size."""
    # 111 km per degree to the north, and 76 to the east in Switzerland
    found: dict[tuple[int, int], Point] = {}
    for one in stations:
        square = int(one.point.lon * 76 / kilometres), int(one.point.lat * 111 / kilometres)
        found.setdefault(square, one.point)
    return tuple(found.values())
