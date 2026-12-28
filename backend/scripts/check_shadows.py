"""Are the heights in the map package precise enough for mountain shadows (#64)?

Compares them with the fine heights of swisstopo's profile service, at places in deep valleys, for
every ten minutes of seven days of the year. Asks swisstopo about 300 times, so run it rarely.

python scripts/check_shadows.py ../data/map
"""

import argparse
import json
import math
import random
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

from dryline.adapters.heights import HeightReader, wgs84_to_lv03
from dryline.core.routing import Point
from dryline.core.sun import MARGIN, sun_at

VALLEYS = {
    "Gondo": Point(8.1395, 46.1965),
    "Göschenen": Point(8.5870, 46.6680),
    "Lauterbrunnen": Point(7.9086, 46.5935),
    "Viamala": Point(9.4500, 46.6640),
    "Linthal": Point(8.9990, 46.9200),
    "Engelberg": Point(8.4080, 46.8200),
    "Wassen": Point(8.6000, 46.7070),
    "Airolo": Point(8.6080, 46.5280),
}
STATIONS = 16  # Others, chosen at random where mountains stand 20 degrees high
DIRECTIONS = range(90, 271, 15)  # From east over south to west
DAYS = [(2, 15), (3, 20), (4, 20), (6, 21), (9, 22), (10, 20), (12, 21)]
METRES = 20_000
STEP = timedelta(minutes=10)


def fine_horizon(point: Point, direction: float) -> float:
    east, north = wgs84_to_lv03(point.lon, point.lat)
    east, north, turned = east + 2e6, north + 1e6, math.radians(direction)
    end = [east + METRES * math.sin(turned), north + METRES * math.cos(turned)]
    line = json.dumps({"type": "LineString", "coordinates": [[east, north], end]})
    query = urllib.parse.urlencode({"geom": line, "sr": 2056, "nb_points": 800})
    url = f"https://api3.geo.admin.ch/rest/services/profile.json?{query}"
    request = urllib.request.Request(url, headers={"User-Agent": "Dryline"})
    with urllib.request.urlopen(request, timeout=30) as answer:
        first, *others = json.load(answer)
    time.sleep(0.3)
    return max(
        math.degrees(
            math.atan2(
                one["alts"]["COMB"] - first["alts"]["COMB"] - one["dist"] ** 2 / 14_650_000,
                one["dist"],
            )
        )
        for one in others
        if one["dist"] >= 25 and one["alts"]["COMB"] is not None
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("package", type=Path)
    package = parser.parse_args().package
    with HeightReader.from_package(package) as heights:

        def coarse(point: Point) -> list[float | None]:
            found = heights.horizon([(point.lon, point.lat, one) for one in DIRECTIONS])
            return [None if gap > -90 else known for known, gap in found]

        known = json.loads((package / "places.json").read_bytes())
        random.Random(1).shuffle(known)
        points = list(VALLEYS.values())
        for one in known:
            point = Point(one["lon"], one["lat"])
            found = coarse(point)
            is_deep = None not in found and max(one or 0 for one in found) > 20
            if is_deep and len(points) < len(VALLEYS) + STATIONS:
                points.append(point)
        asked = [(point, direction) for point in points for direction in DIRECTIONS]
        with ThreadPoolExecutor(3) as pool:
            fine = list(pool.map(lambda one: fine_horizon(*one), asked))
        ours = [one for point in points for one in coarse(point)]

    def between(horizons: list[float], direction: float) -> float:
        i = min(int((direction - 90) // 15), len(horizons) - 2)
        part = (direction - 90) / 15 - i
        return horizons[i] * (1 - part) + horizons[i + 1] * part

    right = false_sun = false_shadow = 0
    off: list[tuple[timedelta, timedelta]] = []  # The first and last sun of each day
    for n, point in enumerate(points):
        here = slice(n * len(DIRECTIONS), (n + 1) * len(DIRECTIONS))
        if None in ours[here]:
            print(f"left out, because heights are missing: {point}")
            continue
        mine = [one for one in ours[here] if one is not None]
        for month, day in DAYS:
            both = []
            for i in range(timedelta(days=1) // STEP):
                direction, height = sun_at(point, datetime(2027, month, day, tzinfo=UTC) + i * STEP)
                if height > 0 and 90 <= direction <= 270:
                    is_sunny = height > between(fine[here], direction)
                    both.append((is_sunny, height > between(mine, direction) + MARGIN))
            right += sum(a == b for a, b in both)
            false_sun += sum(b and not a for a, b in both)
            false_shadow += sum(a and not b for a, b in both)
            suns = [[i for i, one in enumerate(both) if one[k]] for k in (0, 1)]
            if all(suns):
                ends = abs(suns[0][0] - suns[1][0]), abs(suns[0][-1] - suns[1][-1])
            else:
                ends = max(map(len, suns)), max(map(len, suns))
            off.append((ends[0] * STEP, ends[1] * STEP))
    total = right + false_sun + false_shadow
    print(f"{len(points)} places, {total} times: {right / total:.1%} right")
    print(f"sun instead of shadow {false_sun / total:.1%}, the reverse {false_shadow / total:.1%}")
    near = [[one <= timedelta(minutes=20) for one in ends] for ends in off]
    print(
        f"first or last sun within 20 minutes: {sum(map(sum, near)) / len(near) / 2:.0%},"
        f" both on the same day: {sum(map(all, near)) / len(near):.0%} of {len(near)} days"
    )


if __name__ == "__main__":
    main()
