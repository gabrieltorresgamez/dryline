"""The gate of milestone 5: do generated loops work, and are they ready in time (FR2, QR2, QR3)?

First 36 searches one after the other: 6 towns, for 3, 5, and 7 hours, with and without unknown
passes. Then many riders at once.

The day is beyond the forecast, so the weather isn't part of this, and neither are closed roads.
With --made-up-weather, the many riders search for tomorrow, with the bar of the next 5 days. Only
use it with an app that made_up_weather.py started, or it asks Open-Meteo a lot.

python backend/scripts/load_loops.py http://localhost:8000 --seconds 60 --per-second 2

With --only, one of the two parts. With --routes-per-second from load_routes.py, 3 at a time, a slow
machine isn't mistaken for a slow app. With --tries 2, being too slow only counts if it happens
twice, because a machine can also get slow for a moment.
"""

import argparse
import http.client
import json
import math
import random
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from itertools import combinations, pairwise
from urllib.parse import urlsplit

TOWNS = {
    "Zürich": (8.5402, 47.3782),
    "Bern": (7.4391, 46.9490),
    "Luzern": (8.3100, 47.0500),
    "Basel": (7.5896, 47.5476),
    "St. Gallen": (9.3700, 47.4235),
    "Chur": (9.5293, 46.8530),
}
HOURS = (3, 5, 7)
DAYS = [(date.today() + timedelta(days=30 + i)).isoformat() for i in range(5)]
# In UTC, as the forecast. After midnight, the Swiss date is one day ahead of it.
SOON = [(datetime.now(UTC).date() + timedelta(days=1 + i)).isoformat() for i in range(5)]
DAY = DAYS[0]
USERS = 100
ENOUGH = 16  # Rides with a loop at all. On this day, no pass has a status.
WANTED = 5
ENOUGH_WANTED = 13  # Rides with that many
MOST_REPEATED = 0.25
MOST_SHARED = 0.8  # Lists with fewer than 5 clearly different loops may have similar ones.
FEW = 3  # Below, rides to a pass and back on the same road fill the list.
CURATED_SECONDS = 3.0
GENERATED_SECONDS = 10.0
USUAL_ROUTES = 35  # Per second. With 28 to 33, GitHub's machines can be too slow for the same app.
SLOW_MACHINE = 2.5  # Times the limit of curated loops there. They took up to 5.3 s with 32 (#242).
LEAST_KNOWN = 0.9  # Of the rides. With less, the test would say little about the weather.
LEAST_ROUTES = 20  # No machine was that slow, so it is the app.


def ask(host: str, path: str, ride: dict[str, object]) -> tuple[list[dict[str, object]], float]:
    start = time.monotonic()
    connection = http.client.HTTPConnection(host, timeout=120)
    connection.request("POST", path, json.dumps(ride), {"Content-Type": "application/json"})
    answer = connection.getresponse()
    parts = answer.read().splitlines()  # The first loops can come before the others.
    connection.close()
    if answer.status == 503:
        return [], math.inf  # Too many were waiting.
    if answer.status != 200:
        raise SystemExit(f"{path}: status {answer.status}")
    return [loop for part in parts for loop in json.loads(part)["loops"]], time.monotonic() - start


def ride(place: tuple[float, float], hours: float, *, include_unknown: bool) -> dict[str, object]:
    return {
        "start": {"lon": place[0], "lat": place[1]},
        "date": DAY,
        "leave": "09:00",
        "back": f"{9 + math.ceil(hours) + 2}:00",
        "max_riding_minutes": round(hours * 60),
        "include_unknown": include_unknown,
        "in_parts": True,
    }


def repeated(line: list[tuple[float, float]]) -> float:
    """The share that is within about 60 m of another part, more than 1 km before or after.

    Measured in another way than the app does it. Bends of the same road don't count.
    """
    size = 60.0
    east, north = 111_195 * math.cos(math.radians(line[0][1])), 111_195
    spots: list[tuple[float, float, float]] = []
    metres = 0.0
    for (lon, lat), (to_lon, to_lat) in pairwise(line):
        length = math.hypot((to_lon - lon) * east, (to_lat - lat) * north)
        count = max(1, round(length / 50))
        for i in range(count):
            part = (i + 0.5) / count
            x = (lon + (to_lon - lon) * part) * east
            y = (lat + (to_lat - lat) * part) * north
            spots.append((x, y, metres + length * part))
        metres += length
    near: dict[tuple[int, int], list[float]] = {}
    for x, y, at in spots:
        near.setdefault((int(x // size), int(y // size)), []).append(at)
    twice = 0.0
    for (x, y, at), (_, _, after) in pairwise(spots):
        column, row = int(x // size), int(y // size)
        others = (
            other
            for i in (-1, 0, 1)
            for j in (-1, 0, 1)
            for other in near.get((column + i, row + j), ())
        )
        if any(abs(at - other) > 1000 for other in others):
            twice += after - at
    return twice / metres


def dead_ends(line: list[tuple[float, float]]) -> float:
    """The metres of all places where the ride turns and goes back at least 1 km on the same road.

    Measured in another way than the app does it: from every place, not only from the stops. The
    way back may be up to 60 m beside the way there, and up to 300 m longer or shorter. It misses
    those that end in a small loop, which the app counts too.
    """
    east, north = 111_195 * math.cos(math.radians(line[0][1])), 111_195
    spots: list[tuple[float, float]] = []
    left = 0.0
    for (lon, lat), (to_lon, to_lat) in pairwise(line):
        length = math.hypot((to_lon - lon) * east, (to_lat - lat) * north)
        while left < length:
            part = left / length
            x, y = lon + (to_lon - lon) * part, lat + (to_lat - lat) * part
            spots.append((x * east, y * north))
            left += 50
        left -= length

    def ends_after(turn: int) -> int:
        """In steps of 50 m, until the two ways are apart for more than 300 m."""
        there, last = turn, 0
        for back in range(turn, len(spots)):
            close = min(
                range(max(0, there - 7), min(turn, there + 1) + 1),
                key=lambda i: math.dist(spots[i], spots[back]),
            )
            if math.dist(spots[close], spots[back]) < 60:
                there, last = close, back - turn
            elif back - turn - last > 6:
                break
            if not there:
                break
        return min(last, turn - there)

    total, turn = 0.0, 1
    while turn < len(spots):
        if ends_after(turn) >= 20:
            # The best place to turn is close by.
            most, best = max((ends_after(one), one) for one in range(turn, turn + 40))
            total += most * 50
            turn = best + most
        turn += 1
    return total


def shared(line: list[tuple[float, float]], other: list[tuple[float, float]]) -> float:
    """The share within about 50 m of another loop."""
    north = 111_195
    east = north * math.cos(math.radians(line[0][1]))

    def dots(its: list[tuple[float, float]]) -> list[tuple[float, float, float]]:
        """With the metres that each one stands for."""
        found = []
        for (lon, lat), (to_lon, to_lat) in pairwise(its):
            x, y = (to_lon - lon) * east, (to_lat - lat) * north
            metres = math.hypot(x, y)
            count = math.ceil(metres / 40)
            found += [
                (lon * east + x * i / count, lat * north + y * i / count, metres / count)
                for i in range(count)
            ]
        return found

    near: dict[tuple[int, int], list[tuple[float, float]]] = {}
    for x, y, _ in dots(other):
        near.setdefault((int(x // 50), int(y // 50)), []).append((x, y))
    mine = dots(line)
    same = sum(
        metres
        for x, y, metres in mine
        if any(
            math.dist((x, y), one) < 50
            for i in (-1, 0, 1)
            for j in (-1, 0, 1)
            for one in near.get((int(x // 50) + i, int(y // 50) + j), ())
        )
    )
    return same / sum(metres for *_, metres in mine)


def cases(host: str, *, include_unknown: bool) -> tuple[int, int, float]:
    """How many of the 18 rides get a loop, how many get enough, and the most repeated share."""
    good, many, most = 0, 0, 0.0
    for town, place in TOWNS.items():
        for hours in HOURS:
            asked = ride(place, hours, include_unknown=include_unknown)
            loops, seconds = ask(host, "/api/generated", asked)
            backs = [str(loop["id"]).startswith("back-") for loop in loops]
            if any(backs) and backs.count(False) >= FEW:
                raise SystemExit(f"{town}, {hours} h: a ride there and back that isn't needed")
            # What the app says about the same road out and back doesn't count.
            outs = [
                2 * loop["dead_end_metres"] / loop["metres"]  # type: ignore[operator]
                for loop in loops
            ]
            shares = [
                0.0 if is_back else (repeated(loop["line"]) - out) / (1 - out)  # type: ignore[arg-type]
                for loop, out, is_back in zip(loops, outs, backs, strict=True)
            ]
            riding = [loop["riding_seconds"] / 3600 / hours for loop in loops]  # type: ignore[operator]
            if any(not 0.45 <= share <= 1 for share in riding):
                raise SystemExit(f"{town}, {hours} h: the riding time is wrong")
            ends = [dead_ends(loop["line"]) for loop in loops]  # type: ignore[arg-type]
            if any(
                end >= 1000 and not loop["dead_end_metres"]
                for end, loop in zip(ends, loops, strict=True)
            ):
                raise SystemExit(f"{town}, {hours} h: a dead end that the app doesn't mention")
            if len(loops) > WANTED or (len(loops) == WANTED and min(ends) >= 1000):
                raise SystemExit(f"{town}, {hours} h: dead ends should only fill the list")
            # A ride there and back is compared as a whole.
            left_out = [0.0 if is_back else out for out, is_back in zip(outs, backs, strict=True)]
            pairs = combinations(zip(loops, left_out, strict=True), 2)
            same = max(
                (
                    (shared(one["line"], other["line"]) - out) / (1 - out)  # type: ignore[arg-type]
                    for pair in pairs
                    for (one, out), (other, _) in (pair, pair[::-1])
                ),
                default=0.0,
            )
            if same > MOST_SHARED + 0.05 or len({loop["name"] for loop in loops}) < len(loops):
                raise SystemExit(f"{town}, {hours} h: two loops are too similar ({same:.0%})")
            good += bool(loops)
            many += len(loops) >= WANTED
            most = max([most, *shares])
            print(
                f"{town}, {hours} h: {len(loops)} loops in {seconds:.1f} s, "
                f"repeated {', '.join(f'{share:.0%}' for share in shares) or '-'}, "
                f"shared at most {same:.0%}, "
                f"dead ends {', '.join(f'{end / 1000:.0f} km' for end in ends if end) or '-'}, "
                f"there and back {', '.join(f'{out:.0%}' for out in outs if out) or '-'}"
            )
    print(
        f"{good} of 18, {many} with {WANTED} or more, at most {most:.0%} repeated, "
        f"unknown passes used: {include_unknown}"
    )
    return good, many, most


def many(host: str, seconds: float, per_second: float, days: list[str]) -> tuple[float, float]:
    """The time within which 95% are ready, for curated and generated loops.

    New searches start on time, also while the ones before are still running.
    """
    chance = random.Random(1)
    towns = list(TOWNS.values())
    curated: list[float] = []
    generated: list[float] = []
    outlooks: list[str] = []

    def search(asked: dict[str, object]) -> None:
        # Like the page, which asks for the generated ones once the curated ones are there.
        loops, first = ask(host, "/api/suggestions", asked)
        curated.append(first)
        more, then = ask(host, "/api/generated", asked)
        generated.append(first + then)
        outlooks.extend(loop["forecast"]["outlook"] for loop in loops + more)  # type: ignore[index]

    count = round(seconds * per_second)
    begin = time.monotonic()
    with ThreadPoolExecutor(USERS) as users:
        jobs = []
        for number in range(count):
            time.sleep(max(0.0, begin + number / per_second - time.monotonic()))
            lon, lat = chance.choice(towns)
            place = lon + chance.uniform(-0.03, 0.03), lat + chance.uniform(-0.03, 0.03)
            asked = ride(
                place, chance.choice((3, 4, 5, 6, 7)), include_unknown=chance.random() < 0.5
            ) | {"date": days[0], "days": days}  # For the bar with the best days (FR56)
            jobs.append(users.submit(search, asked))
        for job in jobs:
            job.result()
    results = []
    for name, times in (("curated", curated), ("generated", generated)):
        times.sort()
        results.append(times[math.ceil(len(times) * 0.95) - 1])
        print(
            f"{len(times)} {name} searches, {per_second:g} per second: half within "
            f"{times[len(times) // 2]:.1f} s, 95% within {results[-1]:.1f} s, "
            f"slowest {times[-1]:.1f} s"
        )
    known = sum(one != "unknown" for one in outlooks) / max(1, len(outlooks))
    print(
        f"All ready after {time.monotonic() - begin:.0f} s, {known:.0%} of the rides with weather"
    )
    if days == SOON and known < LEAST_KNOWN:
        raise SystemExit("too little weather for this test")
    return results[0], results[1]


def judge(
    curated: float, generated: float, tolerance: float = 1, routes: float | None = None
) -> str:
    """What to say about a slow machine. Stops if the app is too slow."""
    if routes is not None and routes < LEAST_ROUTES:
        raise SystemExit(f"too slow: only {routes:g} routes per second")
    is_slow_machine = routes is not None and routes < USUAL_ROUTES
    if curated > CURATED_SECONDS * (max(tolerance, SLOW_MACHINE) if is_slow_machine else tolerance):
        raise SystemExit("too slow")
    if generated <= GENERATED_SECONDS * tolerance:
        return ""
    if not is_slow_machine:
        raise SystemExit("too slow")
    return f"Slow machine, {routes:g} routes per second: generated searches not judged"


def judge_again(
    measure: Callable[[], tuple[float, float]],
    tries: int,
    tolerance: float = 1,
    routes: float | None = None,
) -> str:
    """Like `judge`, but stops only if every try is too slow."""
    while True:
        try:
            return judge(*measure(), tolerance, routes)
        except SystemExit as slow:
            tries -= 1
            if tries < 1:
                raise
            print(f"{slow}, so it is measured again")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--per-second", type=float, default=2)
    parser.add_argument("--tolerance", type=float, default=1, help="times the limits of QR2")
    parser.add_argument("--routes-per-second", type=float)
    parser.add_argument("--tries", type=int, default=1, help="until the riders aren't too slow")
    parser.add_argument("--made-up-weather", action="store_true", help="for the many riders")
    parser.add_argument("--only", choices=("searches", "riders"))
    args = parser.parse_args()
    host = urlsplit(args.url).netloc

    found = []
    if args.only != "riders":
        found = [cases(host, include_unknown=unknown) for unknown in (True, False)]
    if any(good < ENOUGH or most > MOST_REPEATED for good, _, most in found):
        raise SystemExit("too few good loops")
    if any(with_enough < ENOUGH_WANTED for _, with_enough, _ in found):
        raise SystemExit(f"too few rides with {WANTED} loops")
    if args.only != "searches":
        print(
            judge_again(
                lambda: many(
                    host, args.seconds, args.per_second, SOON if args.made_up_weather else DAYS
                ),
                args.tries,
                args.tolerance,
                args.routes_per_second,
            )
        )


if __name__ == "__main__":
    main()
