"""What the planning core needs to know about the weather (FR13, QR18)."""

from collections.abc import Collection, Iterable, Mapping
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
class Wind:
    speed: float  # km/h, the mean at 10 m. Gusts are stronger.
    direction: float  # Where it blows from, in degrees clockwise from north


@dataclass(frozen=True, slots=True)
class Sun:
    """How much of a time or stretch has sun, 0 to 1. The rest is cloudy."""

    shining: float | None
    hidden: float  # Behind a mountain
    down: float  # Before sunrise or after sunset


@dataclass(frozen=True, slots=True)
class Hour:
    """One forecast hour. None means that the value is missing, never zero."""

    rain: float | None  # mm in this hour
    rain_probability: float | None  # %
    temperature: float | None  # °C at the height of the forecast, not of the road
    gusts: float | None  # km/h
    thunderstorm: bool | None
    wind: Wind | None = None
    sunshine: float | None = None  # The share of the hour, 0 to 1


def strongest(winds: Iterable[Wind | None]) -> Wind | None:
    """Unknown if one is missing, because that could be the strongest."""
    every = list(winds)
    known = [wind for wind in every if wind is not None]
    if not known or len(known) < len(every):
        return None
    return max(known, key=lambda wind: wind.speed)


@dataclass(frozen=True, slots=True)
class Forecast:
    height: float  # Metres above sea level that the temperatures are for
    fetched: datetime  # UTC
    checked: datetime  # UTC, when it was last known to be the newest (QR18)
    hours: Mapping[datetime, Hour]  # By the start of the hour, in UTC


class Forecasts(Protocol):
    def get(
        self,
        cells: Collection[Cell],
        first: datetime | None = None,
        last: datetime | None = None,
    ) -> Mapping[Cell, Forecast]:
        """Leaves out cells without a forecast. Never raises because a source fails (QR9).

        Only the hours from first to last have to be from the newest forecast. None: every hour.
        """
        ...
