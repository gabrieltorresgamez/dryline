"""Which ways between passes and fuel stations searches will probably need (QR2).

They don't depend on the rider, so they can be calculated before anyone asks. Here, the network of
a search is made for places all over the country, with straight lines instead of roads. Nothing is
learned from riders (QR11).
"""

import math
from collections.abc import Collection, Iterable, Mapping, Sequence

from dryline.core.area import Area
from dryline.core.content import KnownStatus, Pass, Waypoint, distance_metres
from dryline.core.generating import FIRST_PACE, PLACES, flat_from, network
from dryline.core.judging import Height
from dryline.core.routing import Leg, Point

STEP_KM = 12.0  # Between the starts. With 7 km, only 1% more of the ways of real searches is known.
HOURS = (3, 4, 5, 6, 7)
MOST = 6000  # Of 10,400, which would need twice the memory for 6% more of the ways of a search.

type Pair = tuple[Point, Point]


class _Straight:
    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        a, b = stops
        metres = distance_metres(a, b)
        return (Leg(metres, metres / 1000 / FIRST_PACE * 3600, (a, b)),)


def starts(area: Area) -> list[Point]:
    """All over the area, in rows."""

    def spread(low: float, high: float, step: float) -> list[float]:
        count = math.ceil((high - low) / step)
        return [low + (high - low) * (i + 0.5) / count for i in range(count)]

    north = STEP_KM / 111.2
    return [
        Point(lon, lat)
        for lat in spread(area.min_lat, area.max_lat, north)
        for lon in spread(area.min_lon, area.max_lon, north / math.cos(math.radians(lat)))
        if area.contains(Point(lon, lat))
    ]


def usual_pairs(
    passes: Mapping[str, Pass],
    statuses: Mapping[str, KnownStatus],
    road_places: Collection[Point],
    froms: Iterable[Point],
    height: Height,
) -> list[Pair]:
    """In both directions, those that most starts need first."""
    counted: dict[Pair, int] = {}
    # With and without unknown passes, like the riders choose (FR22)
    kinds = [
        [one for name, one in passes.items() if statuses[name].state in states]
        for states in ({"open", "unknown"}, {"open"})
    ]
    for start in froms:
        for usable in kinds:
            places = [Waypoint("", start), *(Waypoint("", one.point) for one in usable)]
            first_other = len(places)
            places += [Waypoint("", point) for point in road_places]
            flat = flat_from(start, places)
            for hours in HOURS:
                for i, j in network(_Straight(), places, first_other, flat, hours, PLACES, height):
                    pair = places[i].point, places[j].point
                    counted[pair] = counted.get(pair, 0) + 1
    both: dict[Pair, int] = {}
    for (a, b), count in counted.items():
        for pair in ((a, b), (b, a)):
            both[pair] = both.get(pair, 0) + count
    return sorted(both, key=lambda pair: (-both[pair], pair))[:MOST]
