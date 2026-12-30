"""Routes as the core sees them. The routing engine behind the port can be replaced (QR15)."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal, NamedTuple, Protocol, runtime_checkable

type Curviness = Literal["direct", "some", "most"]


class Point(NamedTuple):
    """A position in WGS84 degrees. A tuple, because a search makes 100,000 of them."""

    lon: float
    lat: float


@dataclass(frozen=True, slots=True)
class Leg:
    """The way from one stop to the next."""

    metres: float
    seconds: float
    line: tuple[Point, ...]


@dataclass(frozen=True, slots=True)
class Roads:
    """Which roads the rider likes (FR6)."""

    curviness: Curviness = "most"
    motorways: bool = False
    tolls: bool = True  # In Switzerland, nearly only roads that need the motorway sticker.
    unpaved: bool = False


MOST_STRAIGHT_METRES = 1_000_000.0  # Between the stops of one ride, as the crow flies
MOST_ROAD_METRES = 2_500_000.0  # In the mountains, 15 km can be 270 km by road.


class TooLongError(Exception):
    """The ride is longer than any day allows, and would need too much memory (QR26)."""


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


@runtime_checkable
class Expecting(Protocol):
    """A router that can calculate ways before they are needed."""

    def expect(self, ways: Iterable[tuple[Point, ...]]) -> None:
        """They will probably be asked for soon, without places to avoid."""
        ...


class Engine(Router, Protocol):
    """The router with the usual roads, and others for riders who like something else."""

    def preferring(self, roads: Roads) -> Router:
        """The same roads, chosen by what this rider likes."""
        ...
