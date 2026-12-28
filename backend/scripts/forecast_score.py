"""How often did it stay dry when the forecast of the day before said so (FR60)?

Compares old forecasts (Open-Meteo, from MeteoSwiss models) with rain measured at 44 stations
(source: MeteoSwiss), from 9 to 17 summer time. Writes the result to the app, which shows it.

Run it by hand after a season, and before the end of the year, because the file with the hourly
measurements begins on 1 January. The downloads are kept in FOLDER.

python scripts/forecast_score.py FOLDER 2026-04-01 2026-10-31
"""

import argparse
import csv
import json
import time
import urllib.request
from collections import defaultdict
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path

STATIONS = (  # noqa: SIM905
    "SMA KLO LUZ BER GVE BAS STG CHU ALT GLA EIN ENG INT DAV SAM BEH GRH GUE ANT DIS SBE PIO LUG "
    "OTL SIO VIS ULR ZER CHA CDF FRE NAP PIL SAE SCU ROB BUF WFJ ABO CHD PUY PAY NEU WYN"
).split()
MEASURED = "https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn"
FORECAST = "https://previous-runs-api.open-meteo.com/v1/forecast"
DAY_BEFORE = "precipitation_previous_day1"
# UTC. Both sources give the rain of the hour that ends then, so this is 7 to 15, or 9 to 17 in
# summer. After the clocks change in October, it is 8 to 16.
HOURS = range(8, 16)
RESULT = Path(__file__).parents[2] / "frontend/src/forecast-score.json"


def load(url: str, path: Path) -> str:
    if not path.exists():
        request = urllib.request.Request(url, headers={"User-Agent": "forecast-score/1.0"})
        with urllib.request.urlopen(request, timeout=90) as answer:
            path.write_bytes(answer.read())
        time.sleep(0.5)
    return path.read_text(encoding="latin1")


def compare(
    said: dict[datetime, float | None], measured: dict[datetime, float]
) -> Iterator[tuple[int, float]]:
    """The month and the measured rain of each day that was said to be dry.

    Without the days on which something is missing.
    """
    for day in (at for at in said if at.hour == 0):
        hours = [day.replace(hour=hour) for hour in HOURS]
        rain, real = [said.get(at) for at in hours], [measured.get(at) for at in hours]
        if all(one is not None and round(one, 1) == 0 for one in rain) and None not in real:
            yield day.month, sum(one or 0 for one in real)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("first", type=date.fromisoformat)
    parser.add_argument("last", type=date.fromisoformat)
    args = parser.parse_args()
    folder, first, last = args.folder, args.first, args.last
    folder.mkdir(parents=True, exist_ok=True)
    listed = load(f"{MEASURED}/ogd-smn_meta_stations.csv", folder / "stations.csv")
    places = {
        row["station_abbr"]: row for row in csv.DictReader(listed.splitlines(), delimiter=";")
    }
    months: dict[int, list[int]] = defaultdict(lambda: [0, 0, 0])
    stations = 0
    for name in STATIONS:
        low, place = name.lower(), places[name]
        text = load(f"{MEASURED}/{low}/ogd-smn_{low}_h_recent.csv", folder / f"{low}.csv")
        measured = {
            datetime.strptime(row["reference_timestamp"], "%d.%m.%Y %H:%M"): float(row["rre150h0"])
            for row in csv.DictReader(text.splitlines(), delimiter=";")
            if row["rre150h0"]
        }
        url = (
            f"{FORECAST}?latitude={place['station_coordinates_wgs84_lat']}"
            f"&longitude={place['station_coordinates_wgs84_lon']}&hourly={DAY_BEFORE}"
            f"&models=meteoswiss_icon_seamless&start_date={first}&end_date={last}&timezone=GMT"
        )
        hourly = json.loads(load(url, folder / f"{low}-{first}-{last}.json"))["hourly"]
        said = dict(
            zip(map(datetime.fromisoformat, hourly["time"]), hourly[DAY_BEFORE], strict=True)
        )
        days = list(compare(said, measured))
        stations += bool(days)
        for month, rain in days:
            count = months[month]
            count[0] += 1
            count[1] += rain < 0.1
            count[2] += rain >= 1
    for month, (all_days, dry, wet) in sorted(months.items()):
        share = f"{dry / all_days:.1%}"
        print(f"Month {month:2}: {dry} of {all_days} stayed dry ({share}), 1 mm or more: {wet}")
    all_days, dry, wet = map(sum, zip(*months.values(), strict=True))
    share = f"{dry / all_days:.1%}"
    print(f"All:      {dry} of {all_days} stayed dry ({share}), 1 mm or more: {wet}")
    result = {"first": str(first), "last": str(last), "stations": stations}
    RESULT.write_text(json.dumps(result | {"days": all_days, "dry": dry}, indent=2) + "\n")


if __name__ == "__main__":
    main()
