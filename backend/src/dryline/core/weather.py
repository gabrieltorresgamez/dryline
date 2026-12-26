"""What the planning core needs to know about the weather (FR13, QR18)."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from dryline.core.routing import Point

CELL_LON = 0.04  # Both are about 3 km. The best forecast model has a point every 1 to 2 km.
CELL_LAT = 0.03

type Cell = tuple[int, int]


def cell_of(point: Point) -> Cell:
    """Forecasts are shared by everyone who rides through the same cell."""
    return round(point.lon / CELL_LON), round(point.lat / CELL_LAT)


def centre_of(cell: Cell) -> Point:
    return Point(round(cell[0] * CELL_LON, 2), round(cell[1] * CELL_LAT, 2))


@dataclass(frozen=True, slots=True)
class Hour:
    """One forecast hour. None means that the value is missing, never zero."""

    rain: float | None  # mm in this hour
    rain_probability: float | None  # %
    temperature: float | None  # °C at the height of the forecast, not of the road
    gusts: float | None  # km/h
    thunderstorm: bool | None


@dataclass(frozen=True, slots=True)
class Forecast:
    height: float  # Metres above sea level that the temperatures are for
    fetched: datetime  # UTC
    hours: Mapping[datetime, Hour]  # By the start of the hour, in UTC


class Forecasts(Protocol):
    def get(self, cells: Collection[Cell]) -> Mapping[Cell, Forecast]:
        """Leaves out cells without a forecast. Never raises because a source fails (QR9)."""
        ...
