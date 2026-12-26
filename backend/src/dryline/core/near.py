"""Finds quickly what lies near a way, also for thousands of places."""

import math
from collections.abc import Sequence
from itertools import pairwise

from dryline.core.content import distance_metres
from dryline.core.routing import Point

METRES_PER_DEGREE = 111_195.0


class Nearby:
    """A grid of squares that the way passes. "Near" means about 1 to 2 squares away or less."""

    def __init__(self, line: Sequence[Point], metres: float) -> None:
        self._lat = metres / METRES_PER_DEGREE
        middle = math.radians(line[0].lat)  # The same for the whole way, good enough here.
        self._lon = self._lat / math.cos(middle)
        self._first: dict[tuple[int, int], float] = {}
        ridden = 0.0
        self._add(line[0], ridden)
        for a, b in pairwise(line):
            length = distance_metres(a, b)
            steps = math.ceil(length / metres)
            for i in range(1, steps + 1):
                part = i / steps
                point = Point(a.lon + (b.lon - a.lon) * part, a.lat + (b.lat - a.lat) * part)
                self._add(point, ridden + length * part)
            ridden += length

    def _square(self, point: Point) -> tuple[int, int]:
        return math.floor(point.lon / self._lon), math.floor(point.lat / self._lat)

    def _add(self, point: Point, ridden: float) -> None:
        self._first.setdefault(self._square(point), ridden)

    def metres_until(self, point: Point) -> float | None:
        """How far along the way it first comes near this place. None: never."""
        x, y = self._square(point)
        return min(
            (
                self._first[x + dx, y + dy]
                for dx in (-1, 0, 1)
                for dy in (-1, 0, 1)
                if (x + dx, y + dy) in self._first
            ),
            default=None,
        )
