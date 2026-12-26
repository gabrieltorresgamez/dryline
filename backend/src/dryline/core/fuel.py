"""Fuel stations, rest stops, opening hours, and fuel stop planning (FR8, FR9, FR10)."""

from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import accumulate, pairwise

from dryline.core.content import distance_metres
from dryline.core.judging import Spot, arrival
from dryline.core.near import Nearby
from dryline.core.places import Place
from dryline.core.routing import Leg, NoRouteError, Router

DEFAULT_RESERVE = 0.2
NEAR_METRES = 150.0  # Up to twice as far, because of the squares
REPEAT_METRES = 2000.0
MAX_REST_STOPS = 30
AROUND_METRES = 1000.0  # Before and after a place, to see whether the way over it is longer.
MOST_DETOUR_METRES = 3000.0
_MARGIN_DEGREES = 0.01  # About 1 km; skips places far from the ride quickly.

_DAYS = {"Mo": 0, "Tu": 1, "We": 2, "Th": 3, "Fr": 4, "Sa": 5, "Su": 6}
_DAY_MINUTES = 24 * 60
_HOLIDAYS = {(1, 1), (1, 2), (1, 6), (3, 1), (3, 19), (5, 1), (6, 23), (6, 29), (8, 1), (8, 15)}
_HOLIDAYS |= {(9, 25), (11, 1), (12, 8), (12, 24), (12, 25), (12, 26), (12, 31)}
_DAYS_FROM_EASTER = {-2, 0, 1, 39, 49, 50, 60}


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


def without_detour(
    legs: Sequence[Leg], found: Sequence[RoutePlace], router: Router
) -> tuple[RoutePlace, ...]:
    """Without those that are close, but can't be reached from this road, such as a station on the
    other side of the motorway, or on a road that crosses it.
    """
    line = [point for leg in legs for point in leg.line]
    ridden = [0.0, *accumulate(distance_metres(a, b) for a, b in pairwise(line))]
    kept = []
    for one in found:
        before = max(bisect_right(ridden, one.metres - AROUND_METRES) - 1, 0)
        after = min(bisect_left(ridden, one.metres + AROUND_METRES), len(line) - 1)
        try:
            there = router.route([line[before], one.place.point, line[after]])
        except NoRouteError:
            continue
        extra = sum(leg.metres for leg in there) - (ridden[after] - ridden[before])
        if extra <= MOST_DETOUR_METRES:
            kept.append(one)
    return tuple(kept)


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
) -> tuple[datetime, datetime]:
    """The arrival window at this distance along the ride."""
    return arrival(departure, _share_at(metres, spots), riding, breaks)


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
    """The fewest stops that keep the reserve, also at the end. Each time, the last in reach."""
    stations = sorted(fuel_stops, key=lambda one: one.metres)
    reserve_metres = reserve * full_metres
    chosen: list[int] = []
    gaps: list[FuelGap] = []
    pos = -1.0  # A station right at the start can be used too.
    reach = max(0.0, remaining_metres - reserve_metres)
    while reach < total_metres:
        later = [one for one in stations if pos < one.metres <= total_metres]
        within = [one for one in later if one.metres <= reach]
        if not later:
            gaps.append(FuelGap(max(pos, 0.0), total_metres))
            break
        best = within[-1] if within else later[0]
        if not within:
            gaps.append(FuelGap(max(pos, 0.0), best.metres))
        chosen.append(best.index)
        pos = best.metres
        reach = pos + full_metres - reserve_metres
    return FuelPlan(tuple(chosen), tuple(gaps))


def is_open_during(hours: str | None, first: datetime, last: datetime) -> bool | None:
    """Whether it is open or closed for the whole arrival window. None: unknown."""
    seen = {is_open(hours, last)}
    while first < last and len(seen) == 1:
        seen.add(is_open(hours, first))
        first += timedelta(minutes=15)  # No lunch break is shorter.
    return seen.pop() if len(seen) == 1 else None


def _may_be_holiday(day: date) -> bool:
    """In some canton. Which one the place is in isn't known, and few places give their hours."""
    if (day.month, day.day) in _HOLIDAYS:
        return True
    # The date of Easter, from https://en.wikipedia.org/wiki/Date_of_Easter (1900 to 2099)
    moon = (19 * (day.year % 19) + 24) % 30
    moon -= moon == 29 or (moon == 28 and day.year % 19 > 10)
    sunday = (2 * (day.year % 4) + 4 * (day.year % 7) + 6 * moon + 5) % 7
    easter = date(day.year, 3, 22) + timedelta(days=moon + sunday)
    return (day - easter).days in _DAYS_FROM_EASTER


def is_open(hours: str | None, local_time: datetime) -> bool | None:
    """Whether a place is open at local_time (Swiss local time). None: unknown."""
    if not hours:
        return None
    if hours.strip() != "24/7" and _may_be_holiday(local_time.date()):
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
