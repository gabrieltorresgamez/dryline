"""Routes as the core sees them. The routing engine behind the port can be replaced (QR15)."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Point:
    """A position in WGS84 degrees."""

    lon: float
    lat: float


@dataclass(frozen=True, slots=True)
class Leg:
    """The way from one stop to the next."""

    metres: float
    seconds: float
    line: tuple[Point, ...]


class NoRouteError(Exception):
    """No road connects the stops, or a stop is too far from any road."""


class RoutingError(Exception):
    """The routing engine failed. The message never contains a position (QR11)."""


class Router(Protocol):
    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        """One leg between each pair of neighbouring stops, with realistic riding times.

        The roads at the places to avoid are not used.
        """
        ...
