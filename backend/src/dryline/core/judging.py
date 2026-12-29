"""When the rider arrives where, and what the weather does there (FR12, FR13, FR15, FR18)."""

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal, NamedTuple, Protocol

from dryline.core.content import distance_metres
from dryline.core.near import METRES_PER_DEGREE
from dryline.core.routing import Leg, Point
from dryline.core.weather import Cell, Forecast, Hour, Sun, Wind, cell_of, strongest

type Height = Callable[[Point], float | None]

SPREAD = 0.15  # QR1: at most 15% of the time since departure, including breaks.
MAX_SPREAD = timedelta(minutes=45)
SPOT_SECONDS = 120.0  # Of riding between two checked spots, about 1.5 km.
COOLING_PER_METRE = 0.0065  # °C, the standard atmosphere.
ICE_CELSIUS = 3.0
STRONG_GUSTS = 60.0  # km/h
OLD_AFTER = timedelta(hours=3)
HOUR = timedelta(hours=1)
HIGH_METRES = 1400.0  # Many roads above this close in winter.
CLIMB_METRES = 200.0  # Less up and down is still the same height.
END_CLIMB_METRES = 50.0  # The same between a top and a start or end that is high itself.
KNOWN_METRES = 2000.0  # From the point of a pass to the highest place of its road.
HEIGHT_STEP_METRES = 100.0  # The height model has a value every 200 m.
DEPARTURE_STEP = timedelta(minutes=30)
WET_MM = 0.1  # In an hour. Less doesn't show in the forecast either.
DRY_HOURS = 3  # Roads dry in about this time after rain,
COLD_DRY_HOURS = 12  # or in this one if it is colder than
WARM_CELSIUS = 10.0
SNOW_HOURS = 24  # Melting snow keeps roads wet for longer.
NOTHING = Hour(None, None, None, None, None)


@dataclass(frozen=True, slots=True)
class Spot:
    """A place on the ride. The share is how much of the riding time is done there, 0 to 1."""

    point: Point
    cell: Cell
    height: float | None
    share: float
    metres: float  # From the start. Not the share of the distance, because passes are slow.


@dataclass(frozen=True, slots=True)
class Weather:
    """The worst that is known for one spot during its arrival window.

    If it isn't complete, something worse may be missing, so it may not count as dry or safe.
    """

    spot: Spot
    earliest: datetime
    latest: datetime
    rain: float | None  # mm/h, rounded to 0.1
    rain_probability: float | None
    temperature: float | None  # The lowest, at the height of the road, rounded to 0.1
    gusts: float | None  # km/h, rounded to 1
    thunderstorm: bool | None
    fetched: datetime | None
    checked: datetime | None  # When that was last known to be the newest
    is_complete: bool
    # Only shown, never judged. None if an hour is missing, because it could be lower there.
    least_rain: float | None = None
    wind: Wind | None = None  # The strongest. Only shown, because the gusts decide.
    sun: Sun | None = None  # Never a reason to call a ride dry or safe
    warmest: float | None = None  # As the lowest. Only for what to take, never judged (FR59).

    @property
    def is_ice_possible(self) -> bool:
        return self.temperature is not None and self.temperature <= ICE_CELSIUS

    @property
    def has_strong_gusts(self) -> bool:
        return self.gusts is not None and self.gusts >= STRONG_GUSTS


def spots(legs: Sequence[Leg], height: Height) -> tuple[Spot, ...]:
    """Places about two minutes apart, always with the start, the end, and each top and bottom."""
    total = sum(leg.seconds for leg in legs)
    every: list[tuple[Point, float, float]] = []  # With the seconds and metres so far.
    done = metres = 0.0
    for leg in legs:
        steps = [_flat_distance(a, b) for a, b in zip(leg.line, leg.line[1:], strict=False)]
        whole = sum(steps)
        gone = 0.0
        for point, step in zip(leg.line, (0.0, *steps), strict=True):
            gone += step
            part = gone / whole if whole else 0.0
            every.append((point, done + leg.seconds * part, metres + leg.metres * part))
        done += leg.seconds
        metres += leg.metres

    heights: list[float | None] = []
    measured = -math.inf
    for point, _, so_far in every:
        if so_far - measured >= HEIGHT_STEP_METRES:
            heights.append(height(point))
            measured = so_far
        else:
            heights.append(heights[-1])
    highest = max(
        range(len(every)),
        key=lambda i: -math.inf if (value := heights[i]) is None else value,
        default=0,
    )
    tops, bottoms = _turns(heights)
    always = {highest, len(every) - 1, *tops, *bottoms}
    found: list[Spot] = []
    last = -math.inf
    for i, (point, seconds, so_far) in enumerate(every):
        if seconds - last >= SPOT_SECONDS or i in always:
            share = seconds / total if total else 0.0
            found.append(Spot(point, cell_of(point), heights[i], share, so_far))
            last = seconds
    return tuple(found)


def may_be_high(line: Sequence[Point], height: Height) -> bool:
    """Quicker than looking for high places. No road climbs 200 m within the 450 m between two."""
    moved = math.inf
    last = line[0]
    for point in line:
        moved += abs(point.lon - last.lon) + abs(point.lat - last.lat)
        last = point
        if moved > 0.004:  # Degrees
            moved = 0.0
            if (height(point) or 0) > HIGH_METRES - 200:
                return True
    return False


class HighPoint(Protocol):
    @property
    def point(self) -> Point: ...
    @property
    def height(self) -> float | None: ...


class _Sample(NamedTuple):
    point: Point
    height: float | None


def heights_along(line: Sequence[Point], height: Height) -> list[_Sample]:
    """Enough for `unknown_heights`, and ten times as fast as `spots`, but not at exactly the same
    places. So a finished ride is checked with `spots`, like the warnings that the rider sees.
    """
    found: list[_Sample] = []
    moved = math.inf
    last = line[0]
    east = math.cos(math.radians(last.lat))
    for point in line:
        moved += math.hypot((point.lon - last.lon) * east, point.lat - last.lat) * METRES_PER_DEGREE
        last = point
        if moved >= HEIGHT_STEP_METRES:
            moved = 0.0
            found.append(_Sample(point, height(point)))
    return [*found, _Sample(last, found[-1].height)]


def unknown_heights[Place: HighPoint](
    places: Sequence[Place], passes: Sequence[Point]
) -> tuple[Place, ...]:
    """High places of the ride that aren't one of these passes, so nobody knows if they are open.

    The ends of the ride don't count.
    """
    tops, _ = _turns([one.height for one in places])
    explained = [*passes, *(one.point for one in (places[0], places[-1]))] if places else []
    return tuple(
        places[i]
        for i in tops
        if (places[i].height or 0) >= HIGH_METRES
        and all(distance_metres(places[i].point, point) > KNOWN_METRES for point in explained)
    )


def _turns(heights: Sequence[float | None]) -> tuple[list[int], list[int]]:
    """The highest place of each climb, and the lowest between two climbs.

    Close to a high start or end, there may be less up and down.
    """
    known = [(height, -i) for i, height in enumerate(heights) if height is not None]
    if not known:
        return [], []
    tops: list[int] = []
    bottoms: list[int] = []
    first = last = known[0][0]
    top = bottom = known[0]
    is_up: bool | None = None  # None: not yet clear
    for one in known:
        last = one[0]
        if is_up is not False:
            top = max(top, one)
        if is_up is not True:
            bottom = min(bottom, one)
        if is_up is not False and last < top[0] - CLIMB_METRES:
            if is_up or top[0] - first >= END_CLIMB_METRES:
                tops.append(-top[1])
            is_up, bottom = False, one
        elif is_up is not True and last > bottom[0] + CLIMB_METRES:
            bottoms.append(-bottom[1])
            is_up, top = True, one
    is_over = top[0] - last >= END_CLIMB_METRES
    if is_up or (is_up is None and top[0] - first >= END_CLIMB_METRES):
        tops += [-top[1]] if is_over else []
    return tops, bottoms


def _flat_distance(a: Point, b: Point) -> float:
    return math.hypot((a.lon - b.lon) * math.cos(math.radians(a.lat)), a.lat - b.lat)


def arrival(
    departure: datetime, share: float, riding: timedelta, breaks: timedelta
) -> tuple[datetime, datetime]:
    """The breaks count as spread evenly over the ride."""
    since = (riding + breaks) * share
    spread = min(since * SPREAD, MAX_SPREAD)
    return departure + since - spread, departure + since + spread


def judge(
    places: Iterable[Spot],
    departure: datetime,
    riding: timedelta,
    breaks: timedelta,
    forecasts: Mapping[Cell, Forecast],
) -> tuple[Weather, ...]:
    """The departure needs a time zone, because forecasts are in UTC."""
    departure = departure.astimezone(UTC)
    return tuple(
        _worst(spot, *arrival(departure, spot.share, riding, breaks), forecasts.get(spot.cell))
        for spot in places
    )


def _worst(spot: Spot, earliest: datetime, latest: datetime, forecast: Forecast | None) -> Weather:
    if forecast is None:
        return Weather(spot, earliest, latest, None, None, None, None, None, None, None, False)
    first = earliest.replace(minute=0, second=0, microsecond=0)
    count = max(math.ceil((latest - first) / HOUR), 1)
    hours = [forecast.hours.get(first + i * HOUR, NOTHING) for i in range(count)]
    rain = _known(hour.rain for hour in hours)
    probability = _known(hour.rain_probability for hour in hours)
    gusts = _known(hour.gusts for hour in hours)
    temperatures = _known(hour.temperature for hour in hours) if spot.height is not None else []
    storms = [hour.thunderstorm for hour in hours if hour.thunderstorm is not None]
    correction = ((spot.height or 0.0) - forecast.height) * COOLING_PER_METRE
    return Weather(
        spot,
        earliest,
        latest,
        rain=round(max(rain), 1) if rain else None,
        # What to take depends on it, so a missing hour can't count as a low chance (FR59).
        rain_probability=max(probability) if len(probability) == count else None,
        temperature=round(min(temperatures) - correction, 1) if temperatures else None,
        gusts=round(max(gusts)) if gusts else None,
        thunderstorm=any(storms) if storms else None,
        fetched=forecast.fetched,
        checked=forecast.checked,
        # The probability only stands beside the rain, so it may be missing.
        is_complete=all(len(known) == count for known in (rain, gusts, temperatures, storms)),
        least_rain=round(min(rain), 1) if len(rain) == count else None,
        wind=strongest(hour.wind for hour in hours),
        warmest=round(max(temperatures) - correction, 1) if len(temperatures) == count else None,
    )


def _known(values: Iterable[float | None]) -> list[float]:
    return [value for value in values if value is not None]


def wet_road(
    weather: Iterable[Weather], forecasts: Mapping[Cell, Forecast]
) -> Weather | Literal["unknown"] | None:
    """The first place where it is dry, but the road may still be wet from before (FR43).

    Unknown only if there is no such place among those with a full forecast.
    """
    is_unknown = False
    for one in weather:
        forecast = forecasts.get(one.spot.cell)
        if one.rain:
            continue  # The rain itself is shown.
        if forecast is None or one.temperature is None:
            is_unknown = True
            continue
        correction = ((one.spot.height or 0.0) - forecast.height) * COOLING_PER_METRE
        stays_wet = DRY_HOURS if one.temperature >= WARM_CELSIUS else COLD_DRY_HOURS
        first = one.earliest.replace(minute=0, second=0, microsecond=0)
        for since in range(1, SNOW_HOURS + 1):
            hour = forecast.hours.get(first - since * HOUR)
            if hour is None or hour.rain is None:
                is_unknown = True
            elif hour.rain >= WET_MM:
                if since <= stays_wet:
                    return one
                if hour.temperature is None:
                    is_unknown = True
                elif hour.temperature - correction <= ICE_CELSIUS:  # Snow
                    return one
    return "unknown" if is_unknown else None


def daylight(point: Point, day: date) -> tuple[datetime, datetime]:
    """Sunrise and sunset, to about two minutes. Not for places near the poles (FR43).

    https://en.wikipedia.org/wiki/Sunrise_equation
    """
    since_2000 = day.toordinal() - date(2000, 1, 1).toordinal()
    noon = since_2000 + 0.0009 - point.lon / 360
    mean = math.radians((357.5291 + 0.98560028 * noon) % 360)
    centre = 1.9148 * math.sin(mean) + 0.02 * math.sin(2 * mean) + 0.0003 * math.sin(3 * mean)
    sun = mean + math.radians(centre + 180 + 102.9372)
    transit = noon + 0.0053 * math.sin(mean) - 0.0069 * math.sin(2 * sun)
    tilt = math.asin(math.sin(sun) * math.sin(math.radians(23.4397)))
    lat = math.radians(point.lat)
    half_day = math.acos(
        (math.sin(math.radians(-0.833)) - math.sin(lat) * math.sin(tilt))
        / (math.cos(lat) * math.cos(tilt))
    )
    midday = datetime(2000, 1, 1, 12, tzinfo=UTC) + timedelta(days=transit)
    half = timedelta(days=half_day / math.tau)
    return midday - half, midday + half


type Outlook = Literal["dry", "within", "unknown", "over"]
type Excess = Literal["rain", "cold", "gusts"]
_ORDER: dict[Outlook, int] = {"dry": 0, "within": 0, "unknown": 1, "over": 2}


@dataclass(frozen=True, slots=True)
class Limits:
    """What weather the rider accepts (FR15, FR17). None: any."""

    rain: float = 0.0  # mm/h
    coldest: float | None = None  # °C
    gusts: float | None = None  # km/h
    is_riding_first: bool = False  # Between rides within the limits, the roads decide.

    def exceeded(self, weather: Iterable[Weather]) -> tuple[Excess, ...]:
        """Only what is known. Missing values are gaps, not good weather."""
        every = tuple(weather)
        over: dict[Excess, bool] = {
            "rain": any((one.rain or 0) > self.rain for one in every),
            "cold": self.coldest is not None
            and any(
                one.temperature is not None and one.temperature < self.coldest for one in every
            ),
            "gusts": self.gusts is not None and any((one.gusts or 0) > self.gusts for one in every),
        }
        return tuple(kind for kind, is_over in over.items() if is_over)


DEFAULT_LIMITS = Limits()


@dataclass(frozen=True, slots=True)
class Assessment:
    """The weather of a whole ride at one departure time."""

    departure: datetime
    # Dry only if every spot has a complete and current forecast without rain. Within: the same,
    # with some rain that the rider accepts.
    outlook: Outlook
    is_old: bool
    has_gaps: bool
    weather: tuple[Weather, ...]
    over: tuple[Excess, ...] = ()  # Which limits of the rider
    wet: Weather | Literal["unknown"] | None = None  # Where the road may still be wet

    @property
    def hazards(self) -> int:
        """How many kinds of hazard are known."""
        return sum(
            (
                any(one.is_ice_possible for one in self.weather),
                any(one.has_strong_gusts for one in self.weather),
                any(one.thunderstorm for one in self.weather),
            )
        )

    @property
    def rank(self) -> tuple[int, float, int, float]:
        """Lower is better. Between equal ones, the riding decides.

        Gaps come before hazards and rain, so that missing data never looks like better weather.
        """
        count = max(len(self.weather), 1)
        gaps = sum(not one.is_complete for one in self.weather) / count
        rain = _known(one.rain for one in self.weather)
        average = sum(rain) / max(len(rain), 1)
        # Cold and wind over a limit count like a hazard. Rain counts by its amount.
        bad = self.hazards + sum(kind != "rain" for kind in self.over)
        return _ORDER[self.outlook], round(gaps, 2), bad, round(average, 2)


def assess(
    weather: tuple[Weather, ...],
    departure: datetime,
    now: datetime,
    limits: Limits = DEFAULT_LIMITS,
) -> Assessment:
    old = any(one.checked is not None and now - one.checked > OLD_AFTER for one in weather)
    gaps = not weather or any(not one.is_complete for one in weather)
    over = limits.exceeded(weather)
    outlook: Outlook
    if over:
        outlook = "over"
    elif old or gaps:
        outlook = "unknown"
    else:
        outlook = "within" if any(one.rain for one in weather) else "dry"
    return Assessment(departure, outlook, old, gaps, weather, over)


def best_departure(
    places: Sequence[Spot],
    leave: datetime,
    back: datetime,
    riding: timedelta,
    breaks: timedelta,
    forecasts: Mapping[Cell, Forecast],
    now: datetime,
    end: datetime,
    limits: Limits = DEFAULT_LIMITS,
) -> Assessment:
    """The best time to leave so that the ride still ends in the window (FR16).

    Between equal times, the earliest wins, because that is when the rider wanted to leave.
    Times that reach past the end of the forecast don't compete, because what isn't known there
    would look better than the known rain or ice before it (FR44).
    """
    room = max(back - leave - riding - breaks, timedelta())
    times = [leave + i * DEPARTURE_STEP for i in range(room // DEPARTURE_STEP + 1)]
    times = [time for time in times if time >= now] or times[:1]
    covered = [time for time in times if arrival(time, 1, riding, breaks)[1] <= end]
    options = [
        assess(judge(places, time, riding, breaks, forecasts), time, now, limits)
        for time in covered or times[:1]
    ]
    return min(options, key=lambda option: option.rank)
