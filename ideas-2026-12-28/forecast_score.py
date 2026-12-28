"""How often did it stay dry when the forecast of the day before said so? For issue #171.

Compares old forecasts (Open-Meteo, from MeteoSwiss models) with rain measured at 44 stations
(MeteoSwiss), from 9 to 17 summer time. A first version, not reviewed. Needs only Python.

python forecast_score.py FOLDER [2026-04-01 2026-10-31]    The downloads are kept in FOLDER.
"""

import csv
import json
import sys
import time
import urllib.request
from collections import defaultdict
from datetime import datetime
from pathlib import Path

STATIONS = (
    "SMA KLO LUZ BER GVE BAS STG CHU ALT GLA EIN ENG INT DAV SAM BEH GRH GUE ANT DIS SBE PIO LUG "
    "OTL SIO VIS ULR ZER CHA CDF FRE NAP PIL SAE SCU ROB BUF WFJ ABO CHD PUY PAY NEU WYN"
).split()
MEASURED = "https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn"
FORECAST = "https://previous-runs-api.open-meteo.com/v1/forecast"
DAY_BEFORE = "precipitation_previous_day1"
HOURS = range(8, 16)  # UTC. In this comparison, the same time stamps fitted best.


def load(url: str, path: Path) -> str:
    if not path.exists():
        request = urllib.request.Request(url, headers={"User-Agent": "forecast-score/1.0"})
        with urllib.request.urlopen(request, timeout=90) as answer:
            path.write_bytes(answer.read())
        time.sleep(0.5)
    return path.read_text(encoding="latin1")


def main() -> None:
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    first, last = sys.argv[2:4] or ("2026-04-01", "2026-10-31")
    listed = load(f"{MEASURED}/ogd-smn_meta_stations.csv", folder / "stations.csv")
    places = {row["station_abbr"]: row for row in csv.DictReader(listed.splitlines(), delimiter=";")}
    months: dict[int, list[int]] = defaultdict(lambda: [0, 0, 0])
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
        said = dict(zip(map(datetime.fromisoformat, hourly["time"]), hourly[DAY_BEFORE], strict=True))
        for day in (at for at in said if at.hour == 0):
            hours = [day.replace(hour=hour) for hour in HOURS]
            rain, real = [said.get(at) for at in hours], [measured.get(at) for at in hours]
            if None in rain or None in real or any(round(one, 1) for one in rain):
                continue  # Something is missing, or it wasn't said to be dry.
            count = months[day.month]
            count[0] += 1
            count[1] += sum(real) < 0.1
            count[2] += sum(real) >= 1
    for month, (days, dry, wet) in sorted(months.items()):
        print(f"Month {month:2}: {dry} of {days} stayed dry ({dry / days:.1%}), 1 mm or more: {wet}")
    days, dry, wet = map(sum, zip(*months.values(), strict=True))
    print(f"All:      {dry} of {days} stayed dry ({dry / days:.1%}), 1 mm or more: {wet} ({wet / days:.1%})")


if __name__ == "__main__":
    main()
