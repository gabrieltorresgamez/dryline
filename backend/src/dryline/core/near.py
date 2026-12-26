"""Finds quickly what lies near a way, also for thousands of places."""

import math
from collections.abc import Sequence
from itertools import pairwise

from dryline.core.routing import Point

METRES_PER_DEGREE = 111_195.0


class Nearby:
    """A grid of squares that the way passes. "Near" means about 1 to 2 squares away or less."""

    def __init__(
        self,
        line: Sequence[Point],
        metres: float,
        *,
        repeat_metres: float | None = None,
    ) -> None:
        self._lat = metres / METRES_PER_DEGREE
        self._first: dict[tuple[int, int], float] = {}
        self._repeat = repeat_metres
        self._visits: dict[tuple[int, int], list[float]] = {}  # Later ones
        # The same width for all squares, good enough here.
        self._lon = self._lat / math.cos(math.radians(line[0].lat))
        ridden = 0.0
        self._add(line[0], ridden)
        for a, b in pairwise(line):
            # Flat, because the exact distance is slow and the squares are rough anyway.
            east = math.cos(math.radians(a.lat))
            length = METRES_PER_DEGREE * math.hypot((b.lon - a.lon) * east, b.lat - a.lat)
            steps = math.ceil(length / metres)
            for i in range(1, steps + 1):
                part = i / steps
                point = Point(a.lon + (b.lon - a.lon) * part, a.lat + (b.lat - a.lat) * part)
                self._add(point, ridden + length * part)
            ridden += length

    def _square(self, point: Point) -> tuple[int, int]:
        return math.floor(point.lon / self._lon), math.floor(point.lat / self._lat)

    def _add(self, point: Point, ridden: float) -> None:
        square = self._square(point)
        first = self._first.get(square)
        if first is None:
            self._first[square] = ridden
        elif self._repeat is not None:
            visits = self._visits.get(square)
            last = visits[-1] if visits else first
            if ridden - last >= self._repeat:
                if visits is None:
                    self._visits[square] = [ridden]
                else:
                    visits.append(ridden)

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

    def metres_all(self, point: Point, apart_metres: float) -> tuple[float, ...]:
        """Each pass near this place that is more than apart_metres after the previous one."""
        x, y = self._square(point)
        seen: list[float] = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                square = (x + dx, y + dy)
                if square in self._first:
                    seen.append(self._first[square])
                    if square in self._visits:
                        seen.extend(self._visits[square])
        if not seen:
            return ()
        seen.sort()
        kept = [seen[0]]
        for metres in seen[1:]:
            if metres - kept[-1] > apart_metres:
                kept.append(metres)
        return tuple(kept)
