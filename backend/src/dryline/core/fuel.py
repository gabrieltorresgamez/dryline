"""Fuel stations, rest stops, opening hours, and fuel stop planning (FR8, FR9, FR10)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from dryline.core.judging import Spot, arrival
from dryline.core.near import Nearby
from dryline.core.places import Place
from dryline.core.routing import Leg

DEFAULT_RESERVE = 0.2
NEAR_METRES = 150.0  # Up to twice as far, because of the squares
REPEAT_METRES = 2000.0
MAX_REST_STOPS = 30
_MARGIN_DEGREES = 0.01  # About 1 km; skips places far from the ride quickly.

_DAYS = {"Mo": 0, "Tu": 1, "We": 2, "Th": 3, "Fr": 4, "Sa": 5, "Su": 6}
_DAY_MINUTES = 24 * 60


@dataclass(frozen=True, slots=True)
class BikeFuel:
    """The bike's full range, remaining range at the start, and reserve share."""

    full_metres: float
    remaining_metres: float
    reserve: float = DEFAULT_RESERVE


@dataclass(frozen=True, slots=True)
class RoutePlace:
    """A fuel station or rest stop along the ride, with its distance from the start."""

    place: Place
    metres: float


@dataclass(frozen=True, slots=True)
class FuelStop:
    """A usable fuel station along the ride, identified by its index into the places list."""

    index: int
    metres: float


@dataclass(frozen=True, slots=True)
class FuelGap:
    """A stretch where no usable station is reachable while keeping the reserve."""

    from_metres: float
    to_metres: float


@dataclass(frozen=True, slots=True)
class FuelPlan:
    """Recommended fuel stops (indices into places) and stretches without a reachable station."""

    stops: tuple[int, ...]
    gaps: tuple[FuelGap, ...]


def places_along(legs: Sequence[Leg], places: Sequence[Place]) -> tuple[RoutePlace, ...]:
    """Those within about 150 to 300 m, in riding order.

    Fuel stations passed again more than 2 km later appear again. Rest stops appear once,
    capped at 30 evenly spread along the ride, preferring rest_area and services.
    """
    points = [point for leg in legs for point in leg.line]
    if not points or not places:
        return ()
    west = min(p.lon for p in points) - _MARGIN_DEGREES
    east = max(p.lon for p in points) + _MARGIN_DEGREES
    south = min(p.lat for p in points) - _MARGIN_DEGREES
    north = max(p.lat for p in points) + _MARGIN_DEGREES

    near = Nearby(points, NEAR_METRES, repeat_metres=REPEAT_METRES / 2)
    fuel_found: list[RoutePlace] = []
    rest_found: list[RoutePlace] = []
    for place in places:
        lon, lat = place.point.lon, place.point.lat
        if not (west <= lon <= east and south <= lat <= north):
            continue
        if place.kind == "fuel":
            for metres in near.metres_all(place.point, REPEAT_METRES):
                fuel_found.append(RoutePlace(place, metres))
        else:
            metres_first = near.metres_until(place.point)
            if metres_first is not None:
                rest_found.append(RoutePlace(place, metres_first))

    total_metres = sum(leg.metres for leg in legs)
    kept_rest = _spread_rests(rest_found, total_metres, MAX_REST_STOPS)
    combined = [*fuel_found, *kept_rest]
    combined.sort(key=lambda one: (one.metres, one.place.kind != "fuel", one.place.name))
    return tuple(combined)


def _spread_rests(rests: list[RoutePlace], total_metres: float, limit: int) -> list[RoutePlace]:
    if len(rests) <= limit:
        return rests
    if total_metres <= 0:
        ranked = sorted(rests, key=lambda one: (one.place.kind == "picnic_site", one.metres))
        return sorted(ranked[:limit], key=lambda one: one.metres)
    step = total_metres / limit
    buckets: dict[int, list[RoutePlace]] = {}
    for one in rests:
        index = min(max(int(one.metres / step), 0), limit - 1)
        buckets.setdefault(index, []).append(one)
    chosen: list[RoutePlace] = []
    for index, group in sorted(buckets.items()):
        centre = (index + 0.5) * step
        best = min(
            group,
            key=lambda one: (one.place.kind == "picnic_site", abs(one.metres - centre)),
        )
        chosen.append(best)
    return chosen


def arrival_at(
    metres: float,
    spots: Sequence[Spot],
    departure: datetime,
    riding: timedelta,
    breaks: timedelta,
) -> datetime:
    """Middle of the arrival window at this distance along the ride."""
    share = _share_at(metres, spots)
    earliest, latest = arrival(departure, share, riding, breaks)
    return earliest + (latest - earliest) / 2


def _share_at(metres: float, spots: Sequence[Spot]) -> float:
    if not spots:
        return 0.0
    if metres <= spots[0].metres:
        return spots[0].share
    if metres >= spots[-1].metres:
        return spots[-1].share
    lo, hi = 0, len(spots) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if spots[mid].metres <= metres:
            lo = mid
        else:
            hi = mid
    a, b = spots[lo], spots[hi]
    span = b.metres - a.metres
    part = (metres - a.metres) / span if span > 0 else 0.0
    return a.share + (b.share - a.share) * part


def plan(
    total_metres: float,
    fuel_stops: Sequence[FuelStop],
    full_metres: float,
    remaining_metres: float,
    reserve: float = DEFAULT_RESERVE,
) -> FuelPlan:
    """Greedy minimum fuel stops while keeping the reserve, including at the end."""
    if total_metres <= 0:
        return FuelPlan((), ())
    stations = sorted(
        (one for one in fuel_stops if 0.0 <= one.metres <= total_metres),
        key=lambda one: one.metres,
    )
    reserve_metres = reserve * full_metres
    full_step = (1.0 - reserve) * full_metres
    pos = 0.0
    reach = max(0.0, remaining_metres - reserve_metres)
    filled = False
    chosen: list[int] = []
    gaps: list[FuelGap] = []
    cursor = 0

    while reach < total_metres:
        if filled:
            while cursor < len(stations) and stations[cursor].metres <= pos:
                cursor += 1
        best: FuelStop | None = None
        scan = cursor
        while scan < len(stations) and stations[scan].metres <= reach:
            if not filled or stations[scan].metres > pos:
                best = stations[scan]
            scan += 1
        if best is not None:
            chosen.append(best.index)
            pos = best.metres
            filled = True
            reach = pos + full_step
            cursor = scan
            continue
        if cursor < len(stations):
            nxt = stations[cursor]
            gaps.append(FuelGap(pos, nxt.metres))
            chosen.append(nxt.index)
            pos = nxt.metres
            filled = True
            reach = pos + full_step
            cursor += 1
        else:
            gaps.append(FuelGap(pos, total_metres))
            break

    return FuelPlan(tuple(chosen), tuple(gaps))


def is_open(hours: str | None, local_time: datetime) -> bool | None:
    """Whether a place is open at local_time (Swiss local time). None: unknown."""
    if not hours:
        return None
    text = hours.strip()
    if not text:
        return None
    segments = [part.strip() for part in text.split(";") if part.strip()]
    if not segments:
        return None

    schedule: list[list[tuple[int, int, bool]]] = [[] for _ in range(7)]
    mentioned: set[int] = set()
    has_open_rule = False
    has_any_rule = False

    for segment in segments:
        if segment.lower() == "24/7":
            for day in range(7):
                schedule[day] = [(0, _DAY_MINUTES, False)]
                mentioned.add(day)
            has_open_rule = True
            has_any_rule = True
            continue
        parsed = _parse_rule(segment)
        if parsed is None:
            return None
        days, ranges = parsed
        if not days:
            # PH-only rule: ignore because public holidays are unknown.
            continue
        has_any_rule = True
        if ranges:
            has_open_rule = True
        for day in days:
            schedule[day] = list(ranges)
            mentioned.add(day)

    if not has_any_rule:
        return None
    day = local_time.weekday()
    if not has_open_rule and day not in mentioned:
        return None
    minute = local_time.hour * 60 + local_time.minute
    prev = (day - 1) % 7

    for start, end, _ in schedule[day]:
        if start <= minute < end:
            return True
    for start, end, _ in schedule[prev]:
        if start <= minute + _DAY_MINUTES < end:
            return True
    for _, end, plus in schedule[day]:
        if plus and minute >= end:
            return None
    for _, end, plus in schedule[prev]:
        if plus and end > _DAY_MINUTES and minute + _DAY_MINUTES >= end:
            return None
    return False


def _parse_rule(segment: str) -> tuple[list[int], list[tuple[int, int, bool]]] | None:
    parts = segment.split(None, 1)
    first = parts[0]
    if first[0].isdigit() or first.lower() in ("off", "closed", "open", "24/7"):
        days = list(range(7))
        time_part = segment
    else:
        if len(parts) < 2:
            return None
        parsed_days = _parse_days(first)
        if parsed_days is None:
            return None
        days = parsed_days
        time_part = parts[1].strip()

    ranges = _parse_times(time_part)
    if ranges is None:
        return None
    return days, ranges


def _parse_days(text: str) -> list[int] | None:
    days: list[int] = []
    saw_ph = False
    for token in text.split(","):
        item = token.strip()
        if not item:
            return None
        if item == "PH":
            saw_ph = True
            continue
        if item in _DAYS:
            days.append(_DAYS[item])
            continue
        if "-" in item:
            bounds = item.split("-")
            if len(bounds) != 2 or bounds[0] not in _DAYS or bounds[1] not in _DAYS:
                return None
            start, end = _DAYS[bounds[0]], _DAYS[bounds[1]]
            day = start
            while True:
                days.append(day)
                if day == end:
                    break
                day = (day + 1) % 7
            continue
        return None
    if not days and not saw_ph:
        return None
    return days


def _parse_times(text: str) -> list[tuple[int, int, bool]] | None:
    lower = text.lower()
    if lower in ("off", "closed"):
        return []
    if lower in ("24/7", "open"):
        return [(0, _DAY_MINUTES, False)]
    ranges: list[tuple[int, int, bool]] = []
    for token in text.split(","):
        piece = token.strip()
        if not piece:
            return None
        plus = piece.endswith("+")
        body = piece[:-1] if plus else piece
        if "-" in body:
            bounds = body.split("-")
            if len(bounds) != 2:
                return None
            start = _parse_minutes(bounds[0])
            end = _parse_minutes(bounds[1])
            if start is None or end is None:
                return None
            if start == 0 and end == 0:
                end = _DAY_MINUTES
            elif end == start:
                return None
            elif end < start:
                end += _DAY_MINUTES
            ranges.append((start, end, plus))
        elif plus:
            start = _parse_minutes(body)
            if start is None or start >= _DAY_MINUTES:
                return None
            ranges.append((start, _DAY_MINUTES, False))
        else:
            return None
    return ranges


def _parse_minutes(text: str) -> int | None:
    parts = text.split(":")
    if len(parts) != 2:
        return None
    hour_text, minute_text = parts
    if not (1 <= len(hour_text) <= 2 and len(minute_text) == 2):
        return None
    if not (hour_text.isdigit() and minute_text.isdigit()):
        return None
    hour, minute = int(hour_text), int(minute_text)
    if hour == 24 and minute == 0:
        return _DAY_MINUTES
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return hour * 60 + minute
    return None
