"""Asks a running Dryline for routes nonstop, a few at a time, and reports the speed (QR26, QR3).

python backend/scripts/load_routes.py http://localhost:8000 --seconds 60 --at-once 3
"""

import argparse
import http.client
import itertools
import json
import threading
import time
from urllib.parse import urlsplit

# Public places: Zürich, Bern, Luzern, Basel, St. Gallen, Altdorf, Chur, Bellinzona
TOWNS = [
    (8.54, 47.37),
    (7.44, 46.95),
    (8.31, 47.05),
    (7.59, 47.55),
    (9.37, 47.42),
    (8.64, 46.88),
    (9.53, 46.85),
    (9.02, 46.19),
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--at-once", type=int, default=3)
    args = parser.parse_args()
    host = urlsplit(args.url).netloc

    pairs = itertools.cycle(itertools.permutations(TOWNS, 2))
    lock = threading.Lock()
    times: list[float] = []
    errors: list[str] = []
    end = time.monotonic() + args.seconds

    def ask() -> None:
        connection = http.client.HTTPConnection(host, timeout=60)
        while time.monotonic() < end and not errors:
            with lock:
                pair = next(pairs)
            body = json.dumps({"stops": [{"lon": lon, "lat": lat} for lon, lat in pair]})
            start = time.monotonic()
            try:
                connection.request("POST", "/api/route", body, {"Content-Type": "application/json"})
                answer = connection.getresponse()
                content = answer.read()
            except (OSError, http.client.HTTPException) as error:
                errors.append(f"no answer: {type(error).__name__}")
                return
            if answer.status != 200:
                errors.append(f"status {answer.status}")
                return
            legs = json.loads(content)["legs"]
            if len(legs) != 1 or legs[0]["metres"] <= 0 or not legs[0]["line"]:
                errors.append("an empty route")
                return
            with lock:
                times.append(time.monotonic() - start)

    threads = [threading.Thread(target=ask) for _ in range(args.at_once)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    if errors or not times:
        raise SystemExit(f"failed after {len(times)} routes: {errors}")
    times.sort()
    print(
        f"{len(times)} routes in {args.seconds:.0f} s, {args.at_once} at a time: "
        f"{len(times) / args.seconds:.0f} per second, "
        f"95% within {times[int(len(times) * 0.95)] * 1000:.0f} ms, "
        f"slowest {times[-1] * 1000:.0f} ms"
    )


if __name__ == "__main__":
    main()
