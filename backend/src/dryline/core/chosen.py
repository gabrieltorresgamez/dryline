"""Different round trips over the passes that the rider chose, in any order (FR62).

Trying every order would take minutes for 12 passes. Instead, it keeps the quickest few ways for
each set of passes and the last one of them. That also gives the best rides with fewer passes, for
when not all of them fit.
"""

import math
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import replace
from datetime import timedelta
from itertools import combinations, count, pairwise

from dryline.core.closures import Closure
from dryline.core.content import KnownStatus, Pass, Waypoint
from dryline.core.generating import (
    HOUR,
    MOST_SHOWN_STEPS,
    REACH_PACE,
    Shown,
    _dead_ends,
    _finished,
    _Flat,
    _flat,
    _Guess,
    _in_riding_order,
    _is_different,
    _learn,
    _Learned,
    _legs_of,
    _line,
    _out_and_back,
    _road,
    _Roads,
    _towns_on,
    most_riding,
)
from dryline.core.judging import Height
from dryline.core.network import Way
from dryline.core.places import Town
from dryline.core.planning import Needed, Ride, Suggestion, Suggestions
from dryline.core.routing import Point, Router
from dryline.core.squares import Cell, squares, wide

MOST_CHOSEN = 12
WANTED = 5  # Different ones in one answer
KEPT = 5  # Ways for each set of passes and the last one of them
# How much of its road a ride can share with another one, the most different ones first. They all
# cross the same passes, so more than for other round trips.
MOST_SAME = (0.5, 0.8, 0.9)
TRIED = 40  # Rides that are compared, the quickest first
VARIED = 4  # Of those, how many also get another way between two places
MOST_MORE_ROUTES = 60  # For those other ways. Shared by the riders who search or wait
LEAST_DETOUR = 1.1  # Of the straight line. A place closer to it hardly changes the way.
MOST_DETOUR = 2.0
PLACES_BETWEEN = 3  # Tried for each part of a ride
# The other direction of a ride can be quicker than the one that is estimated. For 99 of 100 rides
# over one to four passes, they differ by less than 9%.
ROUGHLY = 1.1
AT_START = 0.1  # Kilometres. The ride is on such a pass already.

type _Order = tuple[int, ...]


def ways_over(
    ride: Ride,
    passes: Mapping[str, Pass],
    statuses: Mapping[str, KnownStatus],
    closures: Sequence[Closure],
    road_places: Iterable[Point],
    router: Router,
    height: Height,
    *,
    others_waiting: int = 0,
    towns: Sequence[Town] = (),
    shown: Sequence[Shown] = (),
) -> Suggestions:
    """Each ride comes in both directions if both fit, one after the other. The weather decides
    later which one is better, see `better_directions`.

    Never over a closed pass, and over an unknown one only if the rider wants that (FR21, FR22).
    """
    most = most_riding(ride)
    if most <= timedelta():
        return Suggestions((), (), (), ())
    states = {"open", "unknown"} if ride.include_unknown else {"open"}
    unusable = {name: one for name, one in passes.items() if statuses[name].state not in states}
    chosen = [name for name in dict.fromkeys(ride.chosen) if name in passes]
    chosen.sort()  # The order in which they were chosen doesn't matter.
    away = {
        name
        for name, one in passes.items()
        if name not in unusable and math.hypot(*_flat(one.point, ride.start)) > AT_START
    }
    wanted = [name for name in chosen if name in away]
    others = [one for name, one in passes.items() if name in away and name not in wanted]
    places = [Waypoint("", ride.start)]
    places += [Waypoint(passes[name].name, passes[name].point) for name in wanted]
    first_other = len(places)
    places += [Waypoint(one.name, one.point) for one in others]
    places += [Waypoint("", point) for point in road_places]
    roads = _Roads(
        router, places, passes, unusable, closures, None if ride.include_unknown else height
    )
    flat = [_flat(place.point, ride.start) for place in places]
    has_unknown = any(statuses[name].state == "unknown" for name in chosen if name in unusable)

    hours: dict[tuple[int, int], float] = {}
    reached = [i for i in range(1, first_other) if _hours(roads, hours, 0, i) < math.inf]
    for a, b in combinations(reached, 2):
        _hours(roads, hours, a, b)
    best = _quickest(reached, hours)
    most_hours = most / HOUR
    learned = _Learned(flat)
    taken = []
    steps_left = MOST_SHOWN_STEPS
    for one in shown:
        if steps_left <= 0:
            break  # A new ride can then be like one of the others.
        if legs := _legs_of([ride.start, *one.stops, ride.start], router):
            taken.append(_road(steps := [squares(leg.line) for leg in legs]))
            steps_left -= sum(map(len, steps))
    numbers = count()

    def ridden(order: _Order, name: str) -> Suggestion | None:
        guess = _Guess(order, 0, 0.0)
        parts = [roads.along(way) for way in guess.ways]
        one = _finished(roads, ride, guess.ways, parts, name) if all(parts) else None
        if not one:
            return None
        whole = [roads.whole(way) for way in guess.ways]
        steps = [cells for _, cells in whole]
        _, repeated = _learn(learned, guess, [leg for leg, _ in whole], steps)
        ends = _dead_ends([squares(leg.line) for its in parts for leg in its])
        return replace(
            one,
            dead_end_metres=_out_and_back(steps, ends, repeated),
            missing=tuple(name for name in chosen if name not in one.passes),
            passes=_in_riding_order(one.passes, passes, _line(one.legs)),
        )

    around: dict[Way, set[Cell]] = {}
    shared: dict[tuple[Way, Way], int] = {}

    def cells_of(way: Way) -> list[Cell]:
        """In any direction, because it is only for comparing rides."""
        a, b = sorted(way)
        return roads.whole((a, b) if roads.along((a, b)) else (b, a))[1]

    def rate(order: _Order) -> float:
        """Its hours, and once more those on roads that it uses twice."""
        ways = [(min(way), max(way)) for way in pairwise(order)]
        for way in ways:
            if way not in around:
                around[way] = wide(cells_of(way))
        for a, b in combinations(ways, 2):
            if (a, b) not in shared:
                shared[a, b] = sum(cell in around[b] for cell in cells_of(a))
        length = sum(len(cells_of(way)) for way in ways)
        twice = 2 * sum(shared[pair] for pair in combinations(ways, 2)) / length
        return sum(_hours(roads, hours, *way) for way in ways) * (1 + twice)

    needed = None
    found: list[tuple[Suggestion, ...]] = []
    has_others = False
    for size in range(len(reached), 0, -1):
        orders = sorted(way for ways in best[size].values() for way in ways)
        if not orders:
            continue
        fitting = _once(order for time, order in orders if time <= ROUGHLY * most_hours)[:TRIED]
        more = MOST_MORE_ROUTES // (others_waiting + 1) if size == len(reached) else 0
        fitting += _varied(roads, hours, flat, fitting[:VARIED], first_other, most_hours, more)
        is_like_shown = False
        # The quickest one first, and then those that use few roads twice.
        fitting[1:] = sorted(fitting[1:], key=rate)
        for most_same in MOST_SAME:
            for order in [*fitting]:
                road = _road([cells_of(way) for way in pairwise(order)])
                if not _is_different(road, taken, most_same):
                    is_like_shown |= most_same == MOST_SAME[-1]
                    continue
                if len(found) == WANTED:
                    has_others = True
                    break
                fitting.remove(order)
                name = f"passes-{len(shown)}-{next(numbers)}"
                both = [ridden(order, name), ridden(order[::-1], f"{name}-back")]
                if its := tuple(one for one in both if one and one.riding <= most):
                    taken.append(road)
                    found.append(its)
        if found or is_like_shown:
            break
        if size == len(reached) and not shown:
            quickest = orders[0][1]
            both = [ridden(order, "") for order in (quickest, quickest[::-1])]
            needed = min(
                (Needed(one.riding, one.breaks) for one in both if one and one.riding > most),
                key=lambda one: one.riding,
                default=None,
            )
    return Suggestions(
        tuple(_named([one for its in found for one in its], passes, chosen, towns, shown)),
        (),
        (),
        (),
        roads.has_unknown_height or has_unknown,
        tuple(name for name in chosen if name in unusable),
        needed,
        has_others,
        tuple(wanted[i - 1] for i in range(1, first_other) if i not in reached),
    )


def better_directions[Ranked](ranked: Iterable[tuple[Suggestion, Ranked]]) -> Iterator[int]:
    """Which ones to keep, if they have the best weather first."""
    seen = set()
    for i, (one, _) in enumerate(ranked):
        ride = one.loop.id.removesuffix("-back")
        if ride not in seen or not one.loop.id.startswith("passes-"):
            yield i
        seen.add(ride)


def _hours(roads: _Roads, known: dict[tuple[int, int], float], a: int, b: int) -> float:
    """In the direction that is calculated first. The finished rides have their own times."""
    way = min(a, b), max(a, b)
    if way not in known:
        legs = roads.along(way) or roads.along(way[::-1])
        known[way] = sum(leg.seconds for leg in legs) / 3600 if legs else math.inf
    return known[way]


def _quickest(
    places: Sequence[int], hours: Mapping[tuple[int, int], float]
) -> list[dict[int, list[tuple[float, _Order]]]]:
    """Round trips by how many of the places they have, and then by the set of them."""
    n = len(places)
    way = [[0.0 if a == b else hours[min(a, b), max(a, b)] for b in places] for a in places]
    home = [hours[0, one] for one in places]
    # For each set, as bits, and each last place: the hours, and the place before with its number
    # there.
    kept: list[dict[int, list[tuple[float, int, int]]]] = [{} for _ in range(1 << n)]
    found: list[dict[int, list[tuple[float, _Order]]]] = [{} for _ in range(n + 1)]
    for its in range(1, 1 << n):
        size = its.bit_count()
        inside = [i for i in range(n) if its >> i & 1]
        for last in inside:
            before = kept[its ^ 1 << last]
            kept[its][last] = (
                sorted(
                    [
                        (time + way[one][last], one, i)
                        for one, ways in before.items()
                        for i, (time, _, _) in enumerate(ways)
                    ],
                )[:KEPT]
                if size > 1
                else [(home[last], -1, 0)]
            )
        ends = sorted(
            [
                (time + home[last], last, i)
                for last, ways in kept[its].items()
                for i, (time, _, _) in enumerate(ways)
            ],
        )[: 2 * KEPT]  # Each ride is there in both directions.
        rides = []
        for time, last, i in ends:
            if time == math.inf:
                continue
            order = [0]
            rest = its
            while last >= 0:
                order.append(places[last])
                _, one, j = kept[rest][last][i]
                rest, last, i = rest ^ 1 << last, one, j
            rides.append((time, (*order, 0)))
        found[size][its] = rides
    return found


def _once(orders: Iterable[_Order]) -> list[_Order]:
    """Each ride only in one direction."""
    return list(dict.fromkeys(min(one, one[::-1]) for one in orders))


def _varied(
    roads: _Roads,
    hours: dict[tuple[int, int], float],
    flat: Sequence[_Flat],
    orders: Sequence[_Order],
    first_other: int,
    most_hours: float,
    most_routes: int,
) -> list[_Order]:
    """The same rides with one more pass on the way, or another way there or home."""
    found: list[_Order] = []
    asked = roads.asked
    last_pass = first_other + sum(1 for one in roads.places[first_other:] if one.name)
    for order in orders:
        time = sum(_hours(roads, hours, *way) for way in pairwise(order))
        for at, (a, b) in enumerate(pairwise(order), start=1):
            straight = math.dist(flat[a], flat[b])
            is_end = 0 in (a, b)
            rated = []
            for i in range(first_other, len(flat) if is_end else last_pass):
                far = math.dist(flat[a], flat[i]) + math.dist(flat[i], flat[b])
                if (
                    LEAST_DETOUR * straight < far < MOST_DETOUR * straight
                    and time + (far - straight) / REACH_PACE < most_hours
                ):
                    # A pass is worth more of a detour than a place that only changes the road.
                    rated.append((i >= last_pass, far, i))
            for *_, i in sorted(rated)[:PLACES_BETWEEN]:
                if roads.asked - asked + 2 > most_routes:
                    return _once(found)
                more = _hours(roads, hours, a, i) + _hours(roads, hours, i, b)
                if time - _hours(roads, hours, a, b) + more <= ROUGHLY * most_hours:
                    found.append((*order[:at], i, *order[at:]))
    return _once(found)


def _named(
    found: Sequence[Suggestion],
    passes: Mapping[str, Pass],
    chosen: Sequence[str],
    towns: Sequence[Town],
    shown: Sequence[Shown],
) -> Iterator[Suggestion]:
    """By the chosen passes in riding order. If others have the same ones, then also by something
    on the way that they don't have.
    """
    used = {one.name for one in shown}
    usual = [
        _order_of([passes[one].name for one in ride.passes if one in chosen]) for ride in found
    ]
    also = [
        [
            *(passes[one].name for one in ride.passes if one not in chosen),
            *(town.name for town, _ in _towns_on(_line(ride.legs), towns)),
        ]
        for ride in found
    ]
    alike = Counter(usual)
    has = Counter((name, one) for name, its in zip(usual, also, strict=True) for one in {*its})
    for ride, name, its in zip(found, usual, also, strict=True):
        names = [] if alike[name] > 1 else [name]
        names += [f"{name}, via {one}" for one in its if has[name, one] == 1]
        names += [name, *(f"{name}, via {one}" for one in its)]
        new = next((one for one in names if one not in used), None)
        new = new or next(one for i in count(2) if (one := f"{name} ({i})") not in used)
        used.add(new)
        yield replace(ride, loop=replace(ride.loop, name=new, passes=ride.passes))


def _order_of(names: Sequence[str]) -> str:
    dash = " \N{EN DASH} "
    if len(names) > 5:
        return f"{dash.join(names[:4])} and {len(names) - 4} more"
    return dash.join(names)
