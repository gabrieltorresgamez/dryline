"""Curated loops, passes, and pass-status rules (FR31, FR33, QR18)."""

import datetime
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from math import asin, cos, inf, radians, sin, sqrt
from typing import Literal

from dryline.core.bans import Ban
from dryline.core.routing import Point

type PassState = Literal["open", "closed"]
type StatusResult = Literal["open", "closed", "unknown"]

_EARTH_RADIUS_METRES = 6_371_000.0
MAX_PASS_DISTANCE_METRES = 300.0
_WINTER_MAX_DAYS = 7
_SUMMER_MAX_DAYS = 30


@dataclass(frozen=True, slots=True)
class PassStatus:
    """A manual pass status with its source and validity dates (FR33)."""

    state: PassState
    source: str
    date: datetime.date
    expires: datetime.date | None = None


@dataclass(frozen=True, slots=True)
class Pass:
    """A mountain pass that curated loops can cross."""

    id: str
    name: str
    point: Point
    status: PassStatus | None = None
    closure_metres: float | None = None  # If a closure so far away also closes the pass
    ban: Ban | None = None  # At certain times (FR61)


@dataclass(frozen=True, slots=True)
class Waypoint:
    """A hand-picked stop along a curated loop."""

    name: str
    point: Point


@dataclass(frozen=True, slots=True)
class Loop:
    """A curated motorcycle loop defined by waypoints and named passes."""

    id: str
    name: str
    description: str
    draft: bool
    passes: tuple[str, ...]
    waypoints: tuple[Waypoint, ...]


@dataclass(frozen=True, slots=True)
class Content:
    """All validated curated loops and passes, indexed by id."""

    loops: dict[str, Loop]
    passes: dict[str, Pass]


def is_valid_open_expiry(issued: datetime.date, expires: datetime.date) -> bool:
    """Check the FR33 expiry limit for an 'open' manual pass status."""
    days = (expires - issued).days
    if days < 0:
        return False
    if days <= _WINTER_MAX_DAYS:
        return True
    summer_start = datetime.date(issued.year, 6, 1)
    summer_end = datetime.date(issued.year, 9, 30)
    return issued >= summer_start and expires <= summer_end and days <= _SUMMER_MAX_DAYS


@dataclass(frozen=True, slots=True)
class KnownStatus:
    """What is known about a pass for the ride, where it comes from, and how old it is (FR21)."""

    state: StatusResult
    source: str | None = None
    date: datetime.date | None = None
    expires: datetime.date | None = None
    ban: Ban | None = None  # Why it is closed, if it is closed only at certain times (FR61)


def status_on(a_pass: Pass, day: datetime.date) -> StatusResult:
    """Return a pass's status on `day`. Missing, expired, or future data is 'unknown' (QR18)."""
    status = a_pass.status
    if status is None or status.date > day:
        return "unknown"
    if status.state == "closed":
        return "closed"
    if (
        status.expires is None
        or day > status.expires
        or not is_valid_open_expiry(status.date, status.expires)
    ):
        return "unknown"
    return "open"


def distance_metres(a: Point, b: Point) -> float:
    """Great-circle distance between two WGS84 points in metres."""
    lat1, lat2 = radians(a.lat), radians(b.lat)
    dlat = lat2 - lat1
    dlon = radians(b.lon - a.lon)
    h = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 2.0 * _EARTH_RADIUS_METRES * asin(min(1.0, sqrt(h)))


def passes_on(line: Sequence[Point], passes: Mapping[str, Pass]) -> tuple[str, ...]:
    """The passes that a way crosses, by id."""
    parts = parts_of(line)
    return tuple(
        name
        for name, one in passes.items()
        if metres_if_near(one.point, parts) <= MAX_PASS_DISTANCE_METRES
    )


# A piece of a way, and the box around it: west, east, south, north
type Part = tuple[Sequence[Point], float, float, float, float]


def parts_of(line: Sequence[Point]) -> list[Part]:
    """For `metres_if_near`, which skips the parts that are far away."""
    margin = 0.01  # Degrees, more than 700 m
    parts: list[Part] = []
    if not line:
        return parts
    for i in range(0, max(len(line) - 1, 1), 64):
        part = line[i : i + 65]  # With the first point of the next one
        lons, lats = [p.lon for p in part], [p.lat for p in part]
        box = min(lons) - margin, max(lons) + margin, min(lats) - margin, max(lats) + margin
        parts.append((part, *box))
    return parts


def metres_if_near(point: Point, parts: Sequence[Part]) -> float:
    """The exact distance to the way if it is up to 700 m. Otherwise it can be too large."""
    lon, lat = point
    return min(
        (
            distance_to_line_metres(point, part)
            for part, west, east, south, north in parts
            if west <= lon <= east and south <= lat <= north
        ),
        default=inf,
    )


def _point_to_segment_metres(p: Point, a: Point, b: Point) -> float:
    """Shortest distance in metres from point `p` to segment `a`-`b` using local projection."""
    cos_lat = cos(radians(p.lat))
    m_per_deg_lat = _EARTH_RADIUS_METRES * radians(1.0)
    m_per_deg_lon = m_per_deg_lat * cos_lat

    ax, ay = (a.lon - p.lon) * m_per_deg_lon, (a.lat - p.lat) * m_per_deg_lat
    bx, by = (b.lon - p.lon) * m_per_deg_lon, (b.lat - p.lat) * m_per_deg_lat

    dx, dy = bx - ax, by - ay
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq == 0.0:
        return sqrt(ax * ax + ay * ay)

    t = max(0.0, min(1.0, -(ax * dx + ay * dy) / seg_len_sq))
    cx, cy = ax + t * dx, ay + t * dy
    return sqrt(cx * cx + cy * cy)


def distance_to_line_metres(point: Point, line: Sequence[Point]) -> float:
    """Shortest distance in metres from `point` to a polyline."""
    if not line:
        return inf
    if len(line) == 1:
        return distance_metres(point, line[0])
    return min(_point_to_segment_metres(point, a, b) for a, b in pairwise(line))
