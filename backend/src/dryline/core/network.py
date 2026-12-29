"""Finds round trips on a small network of real roads, and chooses different ones (FR2).

A road is a set of numbered pieces, kept as the bits of one number. So it takes about a
microsecond to find out how much of two rides is on the same road.
"""

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence, Set
from dataclasses import dataclass, field
from itertools import combinations, pairwise

from dryline.core.routing import Point
from dryline.core.squares import is_joined, squares

PIECE_KM = 0.1
MOST_STOPS = 7
SPUR_KM = 1.0  # On the same road into a place and back out, both ways together
MOST_TWICE_PER_HOUR = 5.4  # Kilometres. Ends hopeless rides early.
MOST_SHARED_OUT = 0.7  # Of the ride: the road out of the valley, there and back
BEST_USE = 0.925  # Of an aimed time. Between 85% and all of it, for the usual aims
SIDES = 8
PER_SIDE = 10  # Round trips kept for each direction and length, and as many joined ones
SEEDS = 40  # Rides that a choice is started with

type Way = tuple[int, int]  # From one place to the next. The start is number 0.


@dataclass(frozen=True, slots=True)
class Link:
    """The usual way between two places. It counts the same in both directions."""

    hours: float
    metres: float
    line: Sequence[Point]
    bends: float  # Degrees per kilometre, divided by 100
    passes: Set[str]
    beside: Set[int] = frozenset()  # Other places that lie on it


@dataclass(frozen=True, slots=True)
class Pieced:
    """One ride. Its own part is without the road that it uses to leave and to come back."""

    whole: int
    own: int
    count: int  # Pieces of its own part, also those on other roads than the network's


@dataclass(slots=True)
class Pieces:
    """Numbers the pieces of about 100 m between the drawn corners of all roads."""

    _of: dict[tuple[Point, Point], range] = field(default_factory=dict)
    _count: int = 0
    _left: float = 0.0

    def add(self, line: Sequence[Point]) -> int:
        """The same road gets the same bits in both directions, if it is drawn the same."""
        for a, b in pairwise(line):
            corner = (a, b) if a < b else (b, a)
            if corner not in self._of:
                # Short ones get a piece only sometimes, so that the sum is right.
                east = (a.lon - b.lon) * 0.6845
                self._left += math.hypot(east, a.lat - b.lat) * 111.195 / PIECE_KM
                count = int(self._left)
                self._left -= count
                self._of[corner] = range(self._count, self._count + count)
                self._count += count
        return self.on(line)

    def on(self, line: Sequence[Point]) -> int:
        """Only the pieces that are known. All of another ride would need much memory (QR26)."""
        bits = bytearray(self._count // 8 + 1)
        for a, b in pairwise(line):
            for one in self._of.get((a, b) if a < b else (b, a), ()):
                bits[one >> 3] |= 1 << (one & 7)
        return int.from_bytes(bits, "little")


@dataclass(frozen=True, slots=True, eq=False)
class RoundTrip:
    order: tuple[int, ...]  # From the start to the start
    use: float  # Hours, as a share of the longest time
    twice: float  # The share of the ride on roads ridden twice, without the road out
    out: float  # The share that is the road out and the same one home. 0 if it hardly matters.
    quality: float  # Passes and bends
    road: Pieced
    passes: int = 0
    is_joined: bool = False  # Looks like several rides joined together


def share(one: Pieced, other: Pieced) -> float:
    """The larger part of one of them that is on the road of the other."""
    return max(
        (one.own & other.whole).bit_count() / max(1, one.count),
        (other.own & one.whole).bit_count() / max(1, other.count),
    )


def round_trips(
    links: Mapping[Way, Link],
    flat: Sequence[tuple[float, float]],
    pieces: Pieces,
    most_hours: float,
    shortest: float,
    most_repeated: float,
    aims: Sequence[float],
) -> list[RoundTrip]:
    """The best ones of each direction, so that they don't all lead to the same passes.

    Each link is there once, from the lower number. A place on the shared road out can't be the
    first or the last stop, because the same ride exists without it.
    """
    ways = _without_detours(links)
    keys = list(ways)
    number = {way: n for n, way in enumerate(keys)}
    roads = [pieces.add(ways[way].line) for way in keys]
    hours = [ways[way].hours for way in keys]
    kilometres = [ways[way].metres / 1000 for way in keys]
    both = [[0.0] * len(keys) for _ in keys]  # Kilometres ridden twice, both times together
    for m, n in combinations(range(len(keys)), 2):
        both[m][n] = both[n][m] = (roads[m] & roads[n]).bit_count() * 2 * PIECE_KM
    nexts: dict[int, list[tuple[int, int]]] = {}
    for (a, b), n in number.items():
        nexts.setdefault(a, []).append((b, n))
        nexts.setdefault(b, []).append((a, n))
    home = {b: hours[n] for (a, b), n in number.items() if not a}
    beside = [ways[way].beside for way in keys]
    found: dict[frozenset[int], tuple[tuple[int, ...], tuple[int, ...], float, float, float]] = {}

    def go(
        order: tuple[int, ...], used: tuple[int, ...], spent: float, far: float, twice: float
    ) -> None:
        here = order[-1]
        for to, n in nexts.get(here, ()):
            if to:
                if to in order or len(order) > MOST_STOPS or to not in home:
                    continue
            elif len(order) < 3 or order[1] > here:  # The other direction is the same ride.
                continue
            now = spent + hours[n]
            if now + (home[to] if to else 0.0) > most_hours:
                continue
            shared = both[n]
            if used and shared[used[-1]] > SPUR_KM and (to or len(used) > 1):
                continue
            more = twice + sum([shared[m] for m in used])
            long = far + kilometres[n]
            if to:
                if more <= MOST_TWICE_PER_HOUR * most_hours:
                    go((*order, to), (*used, n), now, long, more)
                continue
            if order[1] in beside[n] or here in beside[used[0]]:
                continue
            out = shared[used[0]]
            more -= out
            if now < shortest * most_hours or out > MOST_SHARED_OUT * long:
                continue
            if out + more <= most_repeated * long:
                out = 0.0  # A usual round trip
            elif more > most_repeated * (long - out):
                continue
            every = (*used, n)
            found[frozenset(every)] = (*order, 0), every, now, more / long, out / long

    go((0,), (), 0.0, 0.0, 0.0)
    kept: dict[frozenset[int], RoundTrip] = {}
    joined: dict[frozenset[int], bool] = {}  # Only those that are looked at, because it takes time
    steps = [squares(ways[way].line) for way in keys]

    def looks_joined(order: tuple[int, ...], used: tuple[int, ...]) -> bool:
        cells = []
        for (a, b), n in zip(pairwise(order), used, strict=True):
            cells += steps[n] if a < b else steps[n][::-1]
        return is_joined(cells)

    rated = []
    for key, (order, used, spent, twice, out) in found.items():
        long = sum([kilometres[n] for n in used])
        passes = frozenset().union(*(ways[keys[n]].passes for n in used))
        bends = sum([ways[keys[n]].bends * kilometres[n] for n in used]) / long
        use = spent / most_hours
        rated.append((key, order, used, use, twice, out, len(passes) + bends, len(passes)))
    for has_out in (False, True):
        those = [one for one in rated if (one[5] > 0) == has_out]
        for aim in aims:
            count_of: Counter[tuple[int, bool]] = Counter()
            those.sort(
                key=lambda one: 8 * abs(one[3] - aim * BEST_USE) + 4 * (one[4] + one[5]) - one[6]
            )
            for key, order, used, use, twice, out, quality, many in those:
                east = sum([flat[i][0] for i in order])
                north = sum([flat[i][1] for i in order])
                side = round(math.atan2(north, east) / math.tau * SIDES) % SIDES
                if all(count_of[side, one] >= PER_SIDE for one in (False, True)):
                    continue
                if key not in joined:
                    joined[key] = looks_joined(order, used)
                if count_of[side, joined[key]] >= PER_SIDE:
                    continue
                count_of[side, joined[key]] += 1
                if key not in kept:
                    whole = 0
                    for n in used:
                        whole |= roads[n]
                    own = whole & ~(roads[used[0]] & roads[used[-1]])
                    road = Pieced(whole, own, own.bit_count())
                    kept[key] = RoundTrip(order, use, twice, out, quality, road, many, joined[key])
    return list(kept.values())


def _without_detours(links: Mapping[Way, Link]) -> dict[Way, Link]:
    """Without ways that only lead past a third place, which has shorter ones to both."""
    linked: dict[int, set[int]] = {}
    for a, b in links:
        linked.setdefault(a, set()).add(b)
        linked.setdefault(b, set()).add(a)

    def is_past(way: Way) -> bool:
        a, b = way
        most = links[way].hours
        return any(
            place in linked[a]
            and place in linked[b]
            and links[min(a, place), max(a, place)].hours < most
            and links[min(b, place), max(b, place)].hours < most
            for place in links[way].beside
        )

    return {way: link for way, link in links.items() if not way[0] or not is_past(way)}


def choose(
    trips: Sequence[RoundTrip],
    taken: Iterable[Pieced],
    wanted: int,
    most_same: float,
    aims: Sequence[float],
    least_full: float | None,
) -> list[RoundTrip]:
    """As many different rides as possible, then the best. One large ride can stand in the way of
    two smaller ones, so the choice is started with many of them.

    With `least_full`, one that uses this share of the time comes first, if there is any. The road
    out of the valley is only shared if that gives more rides.
    """
    others = list(taken)
    free = [one for one in trips if all(share(one.road, road) < most_same for road in others)]
    worth = [one.quality - 4 * one.twice - 8 * one.out**2 for one in free]
    alike: dict[int, list[float]] = {}  # Of a chosen one with each of them

    def with_all(n: int) -> list[float]:
        if n not in alike:
            alike[n] = [share(free[n].road, one.road) for one in free]
        return alike[n]

    def best_of(usable: list[int]) -> list[int]:
        first = [n for n in usable if least_full is not None and free[n].use >= least_full]
        best: list[int] = []
        most = 0, 0.0
        for seed in sorted(first or usable, key=lambda n: -worth[n])[:SEEDS]:
            chosen, total = [seed], worth[seed]
            near = with_all(seed)
            left = [n for n in usable if near[n] < most_same]
            while left and len(chosen) < wanted:
                aim = BEST_USE * aims[len(chosen) % len(aims)]
                value, n = max(
                    (worth[n] - 8 * near[n] - 8 * abs(free[n].use - aim), -n) for n in left
                )
                chosen.append(-n)
                total += value
                other = with_all(-n)
                near = list(map(max, near, other))
                left = [one for one in left if other[one] < most_same]
            if (len(chosen), total) > most:
                best, most = chosen, (len(chosen), total)
        return best

    best = best_of([n for n, one in enumerate(free) if not one.out])
    if len(best) < wanted and any(one.out for one in free):
        best = max(best, best_of(list(range(len(free)))), key=len)
    return [free[n] for n in best]
