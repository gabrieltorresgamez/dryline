"""Point-in-polygon check for the covered riding area (FR49)."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self

from dryline.core.routing import Point

# Non-horizontal edge normalized to y_low < y_high: (y_low, y_high, x_low, slope, max_x).
_Edge = tuple[float, float, float, float, float]


@dataclass(frozen=True, slots=True)
class Area:
    """Closed polygon rings (outer and inner) indexed into latitude bands."""

    min_lon: float
    max_lon: float
    min_lat: float
    max_lat: float
    _scale: float
    _bands: tuple[tuple[_Edge, ...], ...]

    @classmethod
    def from_rings(cls, rings: Sequence[Sequence[tuple[float, float]]]) -> Self:
        if not rings:
            raise ValueError("area must have at least one ring")

        min_lon = math.inf
        max_lon = -math.inf
        min_lat = math.inf
        max_lat = -math.inf
        edges: list[_Edge] = []

        for ring in rings:
            if len(ring) < 4:
                raise ValueError("ring must have at least 4 points")
            if ring[0] != ring[-1]:
                raise ValueError("ring must be closed")
            for lon, lat in ring:
                if not (math.isfinite(lon) and math.isfinite(lat)):
                    raise ValueError("ring coordinates must be finite")
                if lon < min_lon:
                    min_lon = lon
                if lon > max_lon:
                    max_lon = lon
                if lat < min_lat:
                    min_lat = lat
                if lat > max_lat:
                    max_lat = lat

            for i in range(len(ring) - 1):
                x0, y0 = ring[i]
                x1, y1 = ring[i + 1]
                if y0 == y1:
                    continue
                if y0 > y1:
                    x0, y0, x1, y1 = x1, y1, x0, y0
                slope = (x1 - x0) / (y1 - y0)
                max_x = x0 if x0 >= x1 else x1
                edges.append((y0, y1, x0, slope, max_x))

        if not edges or min_lon >= max_lon or min_lat >= max_lat:
            raise ValueError("area has no valid rings")

        band_count = min(512, max(1, len(edges) // 32))
        scale = band_count / (max_lat - min_lat)
        buckets: list[list[_Edge]] = [[] for _ in range(band_count)]
        last_band = band_count - 1
        for edge in edges:
            b0 = min(last_band, int((edge[0] - min_lat) * scale))
            b1 = min(last_band, int((edge[1] - min_lat) * scale))
            for b in range(b0, b1 + 1):
                buckets[b].append(edge)

        return cls(
            min_lon=min_lon,
            max_lon=max_lon,
            min_lat=min_lat,
            max_lat=max_lat,
            _scale=scale,
            _bands=tuple(tuple(b) for b in buckets),
        )

    def contains(self, point: Point) -> bool:
        """True if point is inside the area (odd-even ray casting across all rings)."""
        px = point.lon
        py = point.lat
        if not (math.isfinite(px) and math.isfinite(py)):
            return False
        if px < self.min_lon or px > self.max_lon or py < self.min_lat or py >= self.max_lat:
            return False

        band_idx = min(len(self._bands) - 1, int((py - self.min_lat) * self._scale))
        inside = False
        for y0, y1, x0, slope, max_x in self._bands[band_idx]:
            if y0 <= py < y1 and px < max_x and px < x0 + (py - y0) * slope:
                inside = not inside
        return inside
