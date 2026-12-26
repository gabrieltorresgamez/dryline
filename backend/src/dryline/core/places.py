"""Fuel stations along riding routes (FR8, FR28)."""

from dataclasses import dataclass

from dryline.core.routing import Point


@dataclass(frozen=True, slots=True)
class Station:
    """A public fuel station."""

    name: str
    point: Point
