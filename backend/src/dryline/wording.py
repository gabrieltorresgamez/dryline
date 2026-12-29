"""The same words about weather and dangers as in the web app, for the chatbot (FR40).

`frontend/src/warnings.ts`, `outlook` in `frontend/src/weather.ts`, and `hours` in
`frontend/src/Stops.svelte` say the same. The cases in `tests/wording.json` are checked
against both.
"""

import math
from collections.abc import Callable, Sequence
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple
from zoneinfo import ZoneInfo

from dryline.web import LoopAnswer, PlaceAnswer, WeatherAnswer

SWITZERLAND = ZoneInfo("Europe/Zurich")


class Notice(NamedTuple):
    title: str
    text: str


# The most urgent first, as in the app. The others come after them.
URGENT = (
    "Closed",
    "Closed when you get there",
    "Closed road",
    "Thunderstorm possible",
    "Ice possible",
    "Strong gusts",
    "Pass status unknown",
    "Possible closure on the way",
    "High road with unknown status",
)


def _round(value: float) -> int:
    return math.floor(value + 0.5)


def _tenths(value: float) -> str:
    return str(Decimal(value).quantize(Decimal("0.1"), ROUND_HALF_UP))


def kilometres(metres: float) -> str:
    return f"{_round(metres / 1000)} km"


def duration(seconds: float) -> str:
    hours, minutes = divmod(_round(seconds / 60), 60)
    if not hours:
        return f"{minutes} min"
    return f"{hours} h {minutes} min" if minutes else f"{hours} h"


def clock(time: datetime) -> str:
    return f"{time.astimezone(SWITZERLAND):%H:%M}"


def long_date(day: date) -> str:
    """With the year, because a pass status can be old."""
    if isinstance(day, datetime):
        day = day.astimezone(SWITZERLAND)
    return f"{day.day} {day:%B %Y}"


def day_and_clock(time: datetime) -> str:
    local = time.astimezone(SWITZERLAND)
    return f"{local:%A} {local.day} {local:%B, %H:%M}"


def degrees(value: float) -> str:
    """3.4 would round to 3, where possible ice starts, and look like a missing warning."""
    text = _tenths(value) if 3 < value < 3.5 else str(_round(value))
    return f"{text} °C".replace("-", "−")  # noqa: RUF001


def opening_hours(place: PlaceAnswer) -> str:
    """Never guesses, because most stations have no hours."""
    text = place.opening_hours
    if not text:
        return "Opening hours unknown" if place.kind == "fuel" else ""
    if place.is_open is None:
        return f"Hours: {text}"
    return f"{'Open' if place.is_open else 'Closed'} when you get there ({text})"


def _worst(
    parts: Sequence[WeatherAnswer], value: Callable[[WeatherAnswer], float | None]
) -> WeatherAnswer | None:
    known = [(found, part) for part in parts if (found := value(part)) is not None]
    return max(known, key=lambda pair: pair[0])[1] if known else None


def _cold(part: WeatherAnswer) -> float | None:
    return None if part.temperature is None else -part.temperature


def _is_known(parts: Sequence[WeatherAnswer]) -> bool:
    return any(
        value is not None
        for part in parts
        for value in (part.rain, part.temperature, part.gusts, part.thunderstorm)
    )


def outlook(loop: LoopAnswer) -> str:
    """One sentence that gives the reason for the order (FR14, FR15)."""
    forecast = loop.forecast
    parts, top = forecast.parts, forecast.top_temperature
    at_the_top = "" if top is None else f" {degrees(top)} at the highest point."
    sunny = ""
    if forecast.is_sunny:
        until = forecast.shadow_from
        after = f" until around {clock(until)}, then in mountain shadow" if until else ""
        sunny = f" Mostly sunny{after}."
    if forecast.outlook == "dry":
        chances = [part.rain_probability for part in parts]
        most = max((chance or 0 for chance in chances), default=0)
        chance = (
            "but the chance of rain is unknown"
            if None in chances
            else f"with {'up to ' if most else ''}{most:g}% chance of rain"
        )
        return f"Dry all the way, {chance}.{at_the_top}{sunny}"
    gaps = ""
    if forecast.has_gaps:
        gaps = (
            " The forecast doesn't reach to the end of the ride yet."
            if forecast.is_beyond
            else " Part of the forecast is missing."
        )
    rainy = ""
    wet = next((part for part in parts if part.rain), None)
    if wet:
        most_rain = _worst(parts, lambda part: part.rain)
        assert most_rain is not None and most_rain.rain is not None
        likely = most_rain.rain_probability
        rainy = (
            f"rain from around {clock(wet.earliest)}, up to {_tenths(most_rain.rain)} mm/h "
            f"({'chance unknown' if likely is None else f'{likely:g}%'})"
        )
    if forecast.outlook == "within":
        return f"Within your limits: {rainy}.{at_the_top}{sunny}"
    if forecast.outlook == "over":
        reasons = [rainy] if "rain" in forecast.over and rainy else []
        coldest = _worst(parts, _cold)
        if "cold" in forecast.over and coldest and coldest.temperature is not None:
            reasons.append(f"down to {degrees(coldest.temperature)}")
        windiest = _worst(parts, lambda part: part.gusts)
        if "gusts" in forecast.over and windiest and windiest.gusts is not None:
            reasons.append(f"gusts up to {_round(windiest.gusts)} km/h")
        also = f" Also {rainy}." if rainy and "rain" not in forecast.over else ""
        return f"Over your limit: {'; '.join(reasons)}.{also}{at_the_top}{gaps}"
    if forecast.is_old:
        return f"The forecast is old, so it may rain.{gaps}"
    if forecast.is_beyond:
        return (
            "The forecast doesn't reach to the end of the ride yet, so it may rain."
            if _is_known(parts)
            else "No forecast is available yet."
        )
    return (
        "Part of the forecast is missing, so it may rain."
        if _is_known(parts)
        else "The forecast isn't available right now, so it may rain."
    )


def warnings(loop: LoopAnswer) -> list[Notice]:
    """Everything the rider has to know, and has to confirm before sharing (FR18, FR22, QR19)."""
    forecast = loop.forecast
    parts, wet = forecast.parts, forecast.wet
    found: list[Notice] = []

    def warn(title: str, text: str) -> None:
        found.append(Notice(title, text))

    storm = next((part for part in parts if part.thunderstorm), None)
    if storm:
        warn("Thunderstorm possible", f"From around {clock(storm.earliest)}.")
    coldest = _worst([part for part in parts if part.ice], _cold)
    if coldest and coldest.temperature is not None:
        warn(
            "Ice possible",
            f"Down to {degrees(coldest.temperature)} on the road, "
            f"around {clock(coldest.earliest)}.",
        )
    windy = _worst([part for part in parts if part.strong_gusts], lambda part: part.gusts)
    if windy and windy.gusts is not None:
        warn("Strong gusts", f"Up to {_round(windy.gusts)} km/h, around {clock(windy.earliest)}.")
    if wet and wet.metres is not None and wet.earliest is not None:
        where = (
            "right at the start"
            if wet.metres < 1000
            else f"around {kilometres(wet.metres)} from the start"
        )
        warn(
            "Wet roads possible",
            f"From rain or snow before you get there, first {where}, at {clock(wet.earliest)}.",
        )
    if forecast.sunrise:
        warn(
            "Before sunrise",
            f"The sun rises at {clock(forecast.sunrise)}, "
            f"and you leave at {clock(forecast.departure)}.",
        )
    if forecast.sunset:
        warn(
            "After sunset",
            f"The sun sets at {clock(forecast.sunset)}. "
            f"You may be on the road until {clock(parts[-1].latest)}.",
        )
    if forecast.fetched and forecast.is_old:
        warn(
            "Old forecast",
            f"It is from {day_and_clock(forecast.fetched)}. Search again to check for a newer one.",
        )
    if forecast.has_gaps or (wet and wet.metres is None):
        warn(
            "Incomplete forecast",
            "There can be rain, wet roads, ice, storms, or strong wind that isn't shown here.",
        )
    if loop.fuel and loop.fuel.gaps:
        gaps = "; ".join(
            f"from {_round(gap.from_metres / 1000)} to {kilometres(gap.to_metres)}"
            for gap in loop.fuel.gaps
        )
        warn(
            "Fuel may not last",
            "No fuel station that may be open is in reach with your reserve: "
            f"{gaps}. Look for one off your way before that.",
        )
    closed = [one for one in loop.passes if one.status == "closed" and not one.ban]
    if closed:
        names = "; ".join(
            f"{one.name}, as of {long_date(one.date)}" if one.date else one.name for one in closed
        )
        until = "they open" if len(closed) > 1 else "it opens"
        warn("Closed", f"{names}. You can't ride there until {until}.")
    banned = [
        f"{one.name}: no motorcycles {one.ban.when}, as of {long_date(one.date)}. "
        f"You arrive around {clock(one.ban.arrival)}."
        for one in loop.passes
        if one.ban and one.ban.arrival and one.date
    ]
    if banned:
        warn("Closed when you get there", " ".join(banned))
    if loop.closed_road:
        warn(
            "Closed road",
            f"Around {kilometres(loop.closed_road.metres)} from the start, reported by the "
            f"Federal Roads Office. Last change: {long_date(loop.closed_road.updated)}. "
            "You can't ride there until it opens.",
        )
    unknown = [one.name for one in loop.passes if one.status == "unknown"]
    if unknown:
        warn(
            "Pass status unknown",
            f"{', '.join(unknown)}. Check that the road is open before you leave.",
        )
    if loop.unknown_heights:
        high = "; ".join(
            f"{_round(one.height)} m, {kilometres(one.metres)} from the start"
            for one in loop.unknown_heights
        )
        warn(
            "High road with unknown status",
            f"Dryline doesn't know whether the road is open here: {high}. Check before you leave.",
        )
    closures = loop.possible_closures
    if closures:
        places = ", ".join(dict.fromkeys(kilometres(one.metres) for one in closures))
        roads = "a road" if len(closures) == 1 else f"{len(closures)} roads"
        warn(
            "Possible closure on the way",
            f"The Federal Roads Office reports {roads} closed on or near your way, around "
            f"{places} from the start. Check before you leave. "
            f"Last change: {long_date(max(one.updated for one in closures))}.",
        )
    return sorted(
        found, key=lambda one: URGENT.index(one.title) if one.title in URGENT else len(URGENT)
    )
