"""Places along the road from the map package (FR28)."""

from dataclasses import dataclass

from dryline.core.routing import Point


@dataclass(frozen=True, slots=True)
class Station:
    """A fuel station."""

    name: str
    point: Point
