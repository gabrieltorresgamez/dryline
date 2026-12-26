"""Are the predicted arrival times right (QR1)? Compares them with recorded rides.

Everything stays on this machine. Never commit the rides, because they show where people live.
The folder data isn't part of the repository.

python scripts/check_arrivals.py ../data/rides/*.gpx --tiles ../data/map/tiles.tar
"""

import argparse
from datetime import datetime, timedelta
from itertools import pairwise
from pathlib import Path
from xml.etree import ElementTree

from dryline.adapters.valhalla import ValhallaRouter
from dryline.core.content import distance_metres
from dryline.core.fuel import arrival_at
from dryline.core.judging import spots
from dryline.core.own import follow
from dryline.core.planning import default_breaks
from dryline.core.routing import Point, Roads, Router

PARTS = 4  # Arrivals at a quarter, half, and three quarters of the ride, and at the end
APART_METRES = 50.0
MOST_MISSED = 0.1  # Of the way. Otherwise the times belong to other roads.

type Track = list[tuple[Point, datetime]]


def read(path: Path) -> Track:
    """The points with a time, without those where the rider stood still."""
    track: Track = []
    for one in ElementTree.parse(path).iterfind(".//{*}trkpt"):
        if clock := one.findtext("{*}time"):
            point = Point(float(one.attrib["lon"]), float(one.attrib["lat"]))
            if not track or distance_metres(track[-1][0], point) >= APART_METRES:
                track.append((point, datetime.fromisoformat(clock)))
    return track


def compare(track: Track, router: Router) -> list[tuple[timedelta, bool]] | None:
    """How much later than expected the rider was, and if it was in the window. None: other roads.

    The ride starts at the second point, because the first can be long before leaving.
    """
    points = [point for point, _ in track]
    ridden = [0.0]
    for a, b in pairwise(points):
        ridden.append(ridden[-1] + distance_metres(a, b))
    stops, missed = follow(points, router)
    if missed > MOST_MISSED * ridden[-1]:
        return None
    legs = router.route(stops)
    riding = timedelta(seconds=sum(leg.seconds for leg in legs))
    metres = sum(leg.metres for leg in legs)
    places = spots(legs, lambda _: None)
    found = []
    for part in range(1, PARTS + 1):
        share = part / PARTS
        actual = next(
            at for (_, at), far in zip(track, ridden, strict=True) if far >= share * ridden[-1]
        )
        first, last = arrival_at(
            share * metres, places, track[1][1], riding, default_breaks(riding)
        )
        found.append((actual - (first + (last - first) / 2), first <= actual <= last))
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rides", type=Path, nargs="+")
    parser.add_argument("--tiles", type=Path, required=True)
    args = parser.parse_args()
    # Riders use motorways too, whatever they would choose in the app.
    router = ValhallaRouter(args.tiles).preferring(Roads(motorways=True))

    results: list[bool] = []
    used = 0
    for path in args.rides:
        track = read(path)
        found = compare(track, router) if len(track) > 2 else None
        if found is None:
            print(f"{path.name}: left out, without times or on roads that Dryline doesn't follow")
            continue
        used += 1
        results += [is_inside for _, is_inside in found]
        print(
            f"{path.name}: "
            + ", ".join(
                f"{late.total_seconds() / 60:+.0f} min{'' if is_inside else ' (outside)'}"
                for late, is_inside in found
            )
        )
    if not results:
        raise SystemExit("no ride could be used")
    print(
        f"{used} rides (QR1 needs 20), {sum(results) / len(results):.0%} in the window (goal 80%)"
    )


if __name__ == "__main__":
    main()
