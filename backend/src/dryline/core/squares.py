"""Ways as squares of 75 m, to find out quickly which of them use the same road."""

import math
from bisect import bisect_left, bisect_right
from collections.abc import Collection, Iterable, Sequence, Set

from dryline.core.routing import Point

STEP_METRES = 100.0
CELL_METRES = 75.0
NORTH = 111_195 / CELL_METRES  # Squares per degree
EAST = NORTH * 0.6845  # At 46.8 degrees, the middle of Switzerland
DRIFT = 3  # Steps by which the way out can be ahead of the way in, or behind it
GAP = 3  # Steps on other roads that don't end the same road, such as one-way ones in a village
LEAST_SHARED = 0.1  # Of the ride, there and back. Most rides start and end on the same few roads.

# FR2: a round trip looks like several joined together if it comes this close to itself again,
NECK = round(2_000 / CELL_METRES)
LEAST_PART = 0.2  # with at least this much of the ride on both sides of that place.
EVERY = 3  # Steps between those that are compared
TOWN = 20  # Like GAP and DRIFT, but also for the one-way roads of a town

type Cell = tuple[int, int]


def squares(line: Sequence[Point]) -> list[Cell]:
    """The square of every 100 m of the way. All ways of one country share the same squares."""
    found = []
    left = 0.0
    x, y = line[0].lon * EAST, line[0].lat * NORTH
    for point in line[1:]:
        to_x, to_y = point.lon * EAST, point.lat * NORTH
        length = math.hypot(to_x - x, to_y - y) * CELL_METRES
        while left < length:
            part = left / length
            found.append((math.floor(x + (to_x - x) * part), math.floor(y + (to_y - y) * part)))
            left += STEP_METRES
        left -= length
        x, y = to_x, to_y
    return found or [(math.floor(x), math.floor(y))]


def wide(cells: Iterable[Cell]) -> set[Cell]:
    """With the squares around, because the steps along the same road can start elsewhere."""
    return {(x + i, y + j) for x, y in cells for i in (-1, 0, 1) for j in (-1, 0, 1)}


def same(cells: Collection[Cell], around: Set[Cell]) -> float:
    """The share of these squares that lie on or beside the others."""
    return sum(cell in around for cell in cells) / max(1, len(cells))


def same_from(
    back: Sequence[Cell],
    out: Sequence[Cell],
    there: int,
    same: int,
    gap: int = GAP,
    drift: int = DRIFT,
) -> int:
    """For how many steps two ways use the same road, after this many steps on both. Their steps
    drift apart, because both ways are never drawn exactly the same.
    """
    nearest_first = sorted(range(-drift, drift + 1), key=abs)
    for number in range(same + 1, len(out) + 1):
        if number - same > gap + 1:
            break
        x, y = out[number - 1]
        about = there + number - same
        for off in nearest_first:
            i = about + off
            if 0 < i <= len(back):
                to_x, to_y = back[i - 1]
                if -1 <= to_x - x <= 1 and -1 <= to_y - y <= 1:
                    there, same = i, number
                    break
    return min(there, same)


def in_common(first: Sequence[Cell], last: Sequence[Cell]) -> int:
    """How many steps of the way out of a round trip are also on its way home."""
    home = wide(last)
    return sum(cell in home for cell in first)


def out_metres(steps: Sequence[Sequence[Cell]]) -> float:
    """The road out of the valley, one way, from the steps of all ways of a round trip. 0 if it
    hardly matters.
    """
    out = in_common(steps[0], steps[-1])
    return out * STEP_METRES if 2 * out >= LEAST_SHARED * sum(map(len, steps)) else 0.0


def is_joined(cells: Sequence[Cell]) -> bool:
    """Whether a round trip looks like several rides joined together. The road out of the valley
    doesn't count, but the place where it ends does, and so does the start.
    """
    least = math.ceil(LEAST_PART * len(cells))
    if any(math.dist(cells[0], one) <= NECK for one in cells[least : len(cells) - least : EVERY]):
        return True
    back = cells[::-1]
    # From both ends, because a detour in a town can be much longer than the way through.
    out = max(same_from(*both, 0, 0, TOWN, TOWN) for both in ((back, cells), (cells, back)))
    out = max(0, out - 1)
    own = cells[out : len(cells) - out : EVERY]
    least = math.ceil(LEAST_PART * len(own))
    blocks: dict[Cell, list[int]] = {}
    for i, (x, y) in enumerate(own):
        blocks.setdefault((x // NECK, y // NECK), []).append(i)

    def meets(i: int, others: Sequence[int]) -> bool:
        x, y = own[i]
        apart = others[bisect_left(others, i + least) : bisect_right(others, i + len(own) - least)]
        return any((own[j][0] - x) ** 2 + (own[j][1] - y) ** 2 <= NECK**2 for j in apart)

    return any(
        others[-1] - its[0] >= least and any(meets(i, others) for i in its)
        for (x, y), its in blocks.items()
        for a in (-1, 0, 1)
        for b in (-1, 0, 1)
        if (others := blocks.get((x + a, y + b)))
    )
