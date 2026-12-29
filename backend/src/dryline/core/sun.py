"""Where the sun shines on a ride, and where a mountain is in the way (FR51, QR18).

Mountains only. Trees, buildings, and the walls beside a road aren't in the heights.
"""

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Literal

from dryline.core.judging import NOTHING, Assessment, Weather
from dryline.core.routing import Point
from dryline.core.weather import Cell, Forecast, Sun

# How high the mountains stand above each point in a direction, both in degrees, and how high one
# could stand where heights are missing, such as abroad. The direction is clockwise from north.
type Horizon = Callable[[Sequence[tuple[Point, float]]], Sequence[tuple[float, float]]]
type Look = Literal["sunny", "mixed", "cloudy", "part_shadow", "shadow", "dark"]

# The 200 m grid cuts off ridges. With this, sun and shadow were right at 98% of the times at 23
# places in deep valleys, see scripts/check_shadows.py.
MARGIN = 0.5
MOST = 0.7
SOME = 0.2
SHORTEST_SHADOW = 0.1  # Of the ride, to be named in the reason
LIKELY_RAIN = 30.0  # %, the same as for the mark in the chart


def sun_at(point: Point, time: datetime) -> tuple[float, float]:
    """The direction and height of the sun in degrees, to about half a degree.

    https://gml.noaa.gov/grad/solcalc/solareqns.PDF
    """
    time = time.astimezone(UTC)
    hour = time.hour + time.minute / 60
    year = math.tau / 365 * (time.timetuple().tm_yday - 1 + (hour - 12) / 24)
    minutes = 229.18 * (
        0.000075
        + 0.001868 * math.cos(year)
        - 0.032077 * math.sin(year)
        - 0.014615 * math.cos(2 * year)
        - 0.040849 * math.sin(2 * year)
    )
    tilt = (
        0.006918
        - 0.399912 * math.cos(year)
        + 0.070257 * math.sin(year)
        - 0.006758 * math.cos(2 * year)
        + 0.000907 * math.sin(2 * year)
        - 0.002697 * math.cos(3 * year)
        + 0.00148 * math.sin(3 * year)
    )
    turned = math.radians((hour * 60 + minutes + 4 * point.lon) / 4 - 180)
    lat = math.radians(point.lat)
    height = math.asin(
        math.sin(lat) * math.sin(tilt) + math.cos(lat) * math.cos(tilt) * math.cos(turned)
    )
    direction = math.atan2(
        math.sin(turned), math.cos(turned) * math.sin(lat) - math.tan(tilt) * math.cos(lat)
    )
    return (math.degrees(direction) + 180) % 360, math.degrees(height)


def with_sun(
    found: Sequence[Assessment], forecasts: Mapping[Cell, Forecast], horizon: Horizon
) -> list[Assessment]:
    """Looks at the start, the middle, and the end of each arrival window (FR12).

    All rides at once, because each call of `horizon` waits for the other threads many times.
    """
    times = [
        (one, time)
        for ride in found
        for one in ride.weather
        for time in (one.earliest, one.earliest + (one.latest - one.earliest) / 2, one.latest)
    ]
    suns = [sun_at(one.spot.point, time) for one, time in times]
    is_up = [height > 0 for _, height in suns]
    asked = [
        (one.spot.point, direction)
        for (one, _), (direction, _), up in zip(times, suns, is_up, strict=True)
        if up
    ]
    horizons = iter(horizon(asked))
    seen: list[Sun | None] = []
    for (one, time), (_, height), up in zip(times, suns, is_up, strict=True):
        if not up:
            seen.append(Sun(0.0, 0.0, 1.0))
            continue
        mountains, possible = next(horizons)
        if height <= mountains + MARGIN:  # A gap can't change that.
            seen.append(Sun(0.0, 1.0, 0.0))
        elif height <= possible + MARGIN:
            seen.append(None)
        else:
            forecast = forecasts.get(one.spot.cell)
            hours = forecast.hours if forecast else {}
            # A window that ends at 15:00 doesn't reach into the hour after it.
            within = max(one.earliest, time - timedelta.resolution).astimezone(UTC)
            start = within.replace(minute=0, second=0, microsecond=0)
            seen.append(Sun(hours.get(start, NOTHING).sunshine, 0.0, 0.0))
    suns_of = (mean(seen[i : i + 3]) for i in range(0, len(seen), 3))
    return [
        replace(ride, weather=tuple(replace(one, sun=next(suns_of)) for one in ride.weather))
        for ride in found
    ]


def mean(suns: Sequence[Sun | None]) -> Sun | None:
    """Unknown if one is, because it could be darker there."""
    known = [sun for sun in suns if sun is not None]
    if not known or len(known) < len(suns):
        return None
    shining = [sun.shining for sun in known if sun.shining is not None]
    return Sun(
        sum(shining) / len(known) if len(shining) == len(known) else None,
        sum(sun.hidden for sun in known) / len(known),
        sum(sun.down for sun in known) / len(known),
    )


def look_of(sun: Sun | None) -> Look | None:
    """In one word. A mountain shadow is known without a forecast."""
    if sun is None:
        return None
    if sun.down >= MOST:
        return "dark"
    if sun.hidden + sun.down >= MOST:
        return "shadow"
    if sun.shining is None:
        return None
    if sun.shining >= MOST:
        return "sunny"
    if sun.shining < SOME:
        return "cloudy"
    return "part_shadow" if sun.hidden >= SOME else "mixed"


def sunshine(weather: Sequence[Weather]) -> float:
    """From 0 to 1. Unknown counts as none, never as sunny (QR18)."""
    sun = mean([one.sun for one in weather])
    return sun.shining if sun and sun.shining is not None else 0.0


def advantage(found: Assessment) -> float:
    """What the sun adds when choosing between rides, 0 to 1.

    Nothing if it may rain or the road may be wet, so that it never outweighs them (FR15, FR43).
    """
    may_rain = found.outlook != "dry" or any(
        one.rain_probability is None or one.rain_probability >= LIKELY_RAIN for one in found.weather
    )
    return 0.0 if may_rain or found.wet else round(sunshine(found.weather), 1)


def mostly_sunny(weather: Sequence[Weather]) -> tuple[bool, datetime | None]:
    """Whether the ride is, and from when on it stays in the shadow of mountains, if it does."""
    looks = [look_of(one.sun) for one in weather]
    end = len(looks)
    while end and looks[end - 1] in ("shadow", "dark"):
        end -= 1
    is_long = len(looks) - end >= SHORTEST_SHADOW * len(looks)
    is_most = end >= len(looks) / 2
    is_shadow = end < len(looks) and looks[end] == "shadow"
    if is_shadow and is_long and is_most and sunshine(weather[:end]) >= MOST:
        first = weather[end]
        return True, first.earliest + (first.latest - first.earliest) / 2
    return sunshine(weather) >= MOST, None
