"""The HTTP entrance to the planning core."""

import asyncio
import logging
import math
import threading
from base64 import b64encode
from collections.abc import AsyncIterator, Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, nullcontext, suppress
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal
from zoneinfo import ZoneInfo

import numpy as np
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, model_validator
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from dryline.adapters.radar import CORNERS as RADAR_CORNERS
from dryline.adapters.radar import (
    RADAR_STEPS,
    RadarSource,
    is_radar_expired,
    is_radar_old,
)
from dryline.adapters.rain import HOUR, NO_FORECAST, RainSource
from dryline.content import ContentError
from dryline.core.bans import Ban
from dryline.core.chosen import MOST_CHOSEN
from dryline.core.closures import (
    FEDRO,
    Closure,
    DisruptionKind,
    disruptions_on,
    during,
    metres_until,
)
from dryline.core.fuel import (
    DEFAULT_RESERVE,
    FuelStop,
    RoutePlace,
    arrival_at,
    is_open_during,
    plan,
)
from dryline.core.generating import Shown
from dryline.core.judging import (
    Assessment,
    Excess,
    Limits,
    Outlook,
    Weather,
    daylight,
    unknown_heights,
)
from dryline.core.meeting import NothingLeftError, Stop, TooCloseError
from dryline.core.own import MAX_STOPS, OwnRide, check_length
from dryline.core.places import PlaceKind
from dryline.core.planning import Ride, Suggestion
from dryline.core.routing import (
    Curviness,
    Leg,
    NoRouteError,
    Point,
    Roads,
    Router,
    RoutingError,
    TooLongError,
)
from dryline.core.sun import Look, look_of, mean, mostly_sunny
from dryline.core.weather import strongest
from dryline.limits import (
    RAIN_PATH,
    TRACK_PATH,
    AnswerHeaders,
    LimitRequests,
    Network,
    RateLimit,
)
from dryline.mappackage.manifest import MapPackageError
from dryline.planner import (
    NO_WAYS,
    Found,
    OutsideError,
    Planner,
    Ranked,
    UnknownPassError,
    Ways,
    fitting,
    is_closed,
    rank_of,
)
from dryline.settings import DEFAULT_SOURCE_URL

if TYPE_CHECKING:
    from mcp.server.streamable_http_manager import StreamableHTTPSessionManager

log = logging.getLogger(__name__)

RETRY_SECONDS = 60.0
MAX_RETRY_SECONDS = 3600.0
REFRESH_SECONDS = 900.0
SWITZERLAND = ZoneInfo("Europe/Zurich")
MOST_RAIN_HOURS = 72  # More than any ride
GENERATED_AT_ONCE = 3  # A fourth thread is for everything that must answer quickly (QR2).
MANY_SEARCHING = "Many riders are searching right now. Try again in a minute."
MOST_COMPARED = 50  # A list of up to 40 loops can get some more, but no more after that.
MOST_SHOWN = 40  # Loops in one list. The page asks for no more either.
MOST_WAITING = 20  # More would wait longer than a rider does.
MOST_OFF_METRES = 1.0  # Of the line on the screen. GPX files and saved rides add 3 m to it.
WEATHER_STEPS = 24  # Along the route, for the screen
type PlacesAlong = Callable[[Sequence[Leg]], Sequence[RoutePlace]]
type DayWarning = Literal["ice", "storm", "gusts", "wet", "dark", "unknown", "closure"]
TOO_LONG = "This ride is too long for one day. Leave out some stops, or split it."
STILL_LOADING = "The map data is still loading. Try again in a moment."


type Longitude = Annotated[float, Field(ge=-180, le=180)]
type Latitude = Annotated[float, Field(ge=-90, le=90)]


class Position(BaseModel):
    lon: Longitude
    lat: Latitude


class RouteRequest(BaseModel):
    stops: Annotated[list[Position], Field(min_length=2, max_length=20)]


class LegAnswer(BaseModel):
    metres: float
    seconds: float
    line: list[tuple[float, float]]


class RouteAnswer(BaseModel):
    legs: list[LegAnswer]


def _without_time_zone(value: time) -> time:
    if value.tzinfo:
        raise ValueError("must be a Swiss time without a time zone")
    return value


LocalTime = Annotated[time, AfterValidator(_without_time_zone)]
# Python can't change the time zone at the very first and last day it knows.
Day = Annotated[date, Field(ge=date(2000, 1, 1), le=date(2999, 12, 31))]


class RoadsRequest(BaseModel):
    """Which roads the rider likes (FR6)."""

    curviness: Curviness = "most"
    motorways: bool = False
    tolls: bool = True
    unpaved: bool = False

    @property
    def roads(self) -> Roads:
        return Roads(**self.model_dump())


class LimitsRequest(BaseModel):
    """What weather the rider accepts (FR17)."""

    rain: Annotated[float, Field(ge=0, le=50)] = 0  # mm/h
    coldest: Annotated[float, Field(ge=-20, le=40)] | None = None  # °C
    gusts: Annotated[float, Field(ge=10, le=200)] | None = None  # km/h
    is_riding_first: bool = False

    @property
    def limits(self) -> Limits:
        return Limits(**self.model_dump())


class FuelRequest(BaseModel):
    """The bike's full range, remaining range at the start, and reserve (FR9, FR10)."""

    full_km: Annotated[float, Field(ge=50, le=1000)]
    remaining_km: Annotated[float, Field(ge=0, le=1000)]
    reserve: Annotated[float, Field(ge=0, le=0.5)] = DEFAULT_RESERVE

    @model_validator(mode="after")
    def _remaining_fits(self) -> "FuelRequest":
        if self.remaining_km > self.full_km:
            raise ValueError("remaining_km must not exceed full_km")
        return self


class SuggestionRequest(BaseModel):
    start: Position
    end: Position | None = None  # Only for made rides. None: back to the start.
    date: Day
    leave: LocalTime
    back: LocalTime
    max_riding_minutes: Annotated[int, Field(ge=1, le=1440)]
    break_minutes: Annotated[int, Field(ge=0, le=1440)] | None = None
    include_unknown: bool = False
    include_closed: bool = False  # And unknown ones, to plan ahead (FR21)
    roads: RoadsRequest = RoadsRequest()
    limits: LimitsRequest = LimitsRequest()
    fuel: FuelRequest | None = None
    # How good would the best of these rides be then (FR56)?
    days: Annotated[list[Day], Field(max_length=5)] = []


class ShownRequest(BaseModel):
    name: Annotated[str, Field(max_length=300)]
    stops: Annotated[list[Position], Field(max_length=MAX_STOPS)]  # Between start and end
    is_picked: bool = False  # By hand


class GeneratedRequest(SuggestionRequest):
    """With the loops that the rider sees already, so that the answer has others (FR2)."""

    shown: Annotated[list[ShownRequest], Field(max_length=MOST_SHOWN)] = []
    # The first loops as soon as they are ready, and the others in a second line of JSON.
    in_parts: bool = False
    # Ids of passes that a round trip must include, in any order (FR62).
    passes: Annotated[
        list[Annotated[str, Field(max_length=60)]], Field(max_length=MOST_CHOSEN)
    ] = []

    @model_validator(mode="after")
    def _only_round_trips(self) -> "GeneratedRequest":
        if self.passes and self.end:
            raise ValueError("Chosen passes are only for round trips.")
        return self


class OwnRideRequest(BaseModel):
    """The rider's own stops, with the start and the end."""

    stops: Annotated[list[Position], Field(min_length=2, max_length=MAX_STOPS + 2)]
    date: Day
    leave: LocalTime
    back: LocalTime | None = None  # None: leave exactly then, such as from a meeting point.
    break_minutes: Annotated[int, Field(ge=0, le=1440)] | None = None
    include_closed: bool = False  # Stays on closed passes (FR21).
    # The rest of the ride as it was planned, to name what is closed on it (FR20).
    planned: Annotated[list[tuple[Longitude, Latitude]], Field(max_length=800)] = []
    roads: RoadsRequest = RoadsRequest()
    limits: LimitsRequest = LimitsRequest()
    fuel: FuelRequest | None = None


class SeveralRequest(BaseModel):
    """Rides with the same times, each with its start and end.

    With a longest riding time, they have to fit like in a search (FR2, FR22). Otherwise only
    today, if it has begun.
    """

    rides: Annotated[
        list[Annotated[list[Position], Field(min_length=2, max_length=MAX_STOPS + 2)]],
        Field(min_length=1, max_length=MOST_COMPARED),
    ]
    leave: LocalTime
    back: LocalTime
    max_riding_minutes: Annotated[int, Field(ge=1, le=1440)] | None = None
    break_minutes: Annotated[int, Field(ge=0, le=1440)] | None = None
    include_unknown: bool = True
    include_closed: bool = False
    roads: RoadsRequest = RoadsRequest()
    limits: LimitsRequest = LimitsRequest()


class DaysRequest(SeveralRequest):
    """On which of these days is the best of the rides good (FR30, FR56)?"""

    days: Annotated[list[Day], Field(min_length=1, max_length=5)]


class DayRequest(SeveralRequest):
    """All of the rides on another day (FR56)."""

    date: Day
    fuel: FuelRequest | None = None


class DayAnswer(BaseModel):
    """What the rider has to know about the best ride before choosing this day."""

    date: date
    outlook: Outlook
    over: list[Excess]
    is_sunny: bool
    departure: datetime
    checked: datetime | None  # When the forecast was last known to be the newest
    is_closed: bool
    warnings: list[DayWarning]
    rank: list[float]  # To compare it with the best ride of another answer. Lower is better.


class TrackRequest(BaseModel):
    points: Annotated[list[tuple[Longitude, Latitude]], Field(min_length=2, max_length=4000)]
    roads: RoadsRequest = RoadsRequest()


class TrackAnswer(BaseModel):
    stops: list[tuple[float, float]]
    missed_metres: float  # Of the track. The ride takes other roads there.


class NearRequest(BaseModel):
    points: Annotated[list[Position], Field(min_length=1, max_length=MAX_STOPS)]


class NearAnswer(BaseModel):
    names: list[str]  # Of the nearest city, town, or village to each. Empty if none is known


class StopRequest(Position):
    is_public: bool = False  # Only for the unchanged stops of a published loop.


class SharedStopsRequest(BaseModel):
    """The whole ride, from the rider's own start. The answer never contains that start."""

    stops: Annotated[list[StopRequest], Field(min_length=2, max_length=MAX_STOPS + 2)]
    private: Annotated[list[Position], Field(max_length=10)] = []  # Such as the ends of a file
    date: Day  # The times say which roads are closed.
    leave: LocalTime
    back: LocalTime
    meeting: Position | None = None
    end: Position | None = None  # Only for rides that don't come back
    roads: RoadsRequest = RoadsRequest()
    include_closed: bool = False


class MeetingPointAnswer(BaseModel):
    name: str
    lon: float
    lat: float
    metres_from_start: float
    is_close: bool


class SharedStopsAnswer(BaseModel):
    proposed: list[MeetingPointAnswer]  # Without a meeting point in the request
    stops: list[tuple[float, float]]  # With one
    seconds_to_meeting: float | None


class HostAnswer(BaseModel):
    """What whoever runs this instance adds (C4)."""

    legal_url: str | None


class RadarStepAnswer(BaseModel):
    from_mm_h: float = Field(serialization_alias="from")
    colour: str


RADAR_LEGEND = [
    RadarStepAnswer(from_mm_h=step.from_mm_h, colour=step.colour) for step in RADAR_STEPS
]


def as_url(png: bytes) -> str:
    return "data:image/png;base64," + b64encode(png).decode()


class RadarAnswer(BaseModel):
    measured: datetime
    is_old: bool
    image: str  # With its content, so that it always belongs to this time.
    corners: list[list[float]]
    steps: list[RadarStepAnswer]


class RainHourAnswer(BaseModel):
    start: datetime
    state: Literal["new", "old", "unknown"]
    run: datetime | None  # When the forecast began. null: unknown
    checked: datetime | None  # When that was last known to be the newest
    image: str  # Hatched if the rain is unknown


class RainForecastAnswer(BaseModel):
    hours: list[RainHourAnswer]
    corners: list[list[float]]
    steps: list[RadarStepAnswer]


class BanAnswer(BaseModel):
    """No motorcycles at certain times, and this ride or search is about such a time (FR61). The
    pass can be closed for everyone too, which its status says.
    """

    when: str  # Such as "on Sundays and public holidays, 09:00 to 16:00"
    source: str
    arrival: datetime | None  # Of the ride. None: the pass is avoided.
    next_day: date | None  # The first one after the ride or search without the ban
    date: date  # When somebody read the source


class PassAnswer(BaseModel):
    name: str
    status: Literal["open", "closed", "unknown"]
    source: str | None
    expires: date | None  # Only if it is open
    date: date | None
    lon: float
    lat: float
    ban: BanAnswer | None = None


class PossibleClosureAnswer(BaseModel):
    """Only nearby, at one place, or at certain hours, so it may not affect the ride."""

    metres: float  # From the start of the ride
    updated: datetime
    is_part_time: bool


class DisruptionAnswer(BaseModel):
    """Roadworks and the like on the ride (FR23)."""

    kind: DisruptionKind
    metres: float  # From the start of the ride
    updated: datetime
    is_part_time: bool


class HighPlaceAnswer(BaseModel):
    """A high road that isn't one of the known passes, so nobody knows if it is open."""

    metres: float  # From the start of the ride
    height: float


class WeatherAnswer(BaseModel):
    """The worst known values of one part of the ride. null is missing, never zero."""

    from_metres: float
    to_metres: float
    earliest: datetime
    latest: datetime
    rain: float | None
    least_rain: float | None  # The best case beside the worst. null: not fully known
    rain_probability: float | None
    temperature: float | None  # The lowest
    warmest: float | None = None  # null: not fully known
    gusts: float | None
    wind: float | None  # km/h, the strongest mean. null: not fully known
    wind_from: float | None  # Degrees clockwise from north
    sun: Look | None  # null: not known. Mountain shadows only, without trees and buildings
    thunderstorm: bool | None
    ice: bool
    strong_gusts: bool
    is_complete: bool


class WetAnswer(BaseModel):
    """Where the road may first be wet from earlier rain or snow. Nulls: that isn't known."""

    metres: float | None
    earliest: datetime | None


class ForecastAnswer(BaseModel):
    departure: datetime
    back: datetime
    outlook: Outlook
    over: list[Excess]  # Which limits of the rider (FR17)
    is_old: bool
    has_gaps: bool
    is_beyond: bool  # At least the end of the ride is too far ahead (FR44)
    fetched: datetime | None  # The oldest part
    checked: datetime | None  # When every part was last known to be the newest
    top_height: float | None
    top_temperature: float | None
    parts: list[WeatherAnswer]
    wet: WetAnswer | None  # FR43
    sunset: datetime | None  # Only if part of the ride is after it
    sunrise: datetime | None  # Only if part of the ride is before it
    is_sunny: bool  # Mostly. False also if that isn't known
    shadow_from: datetime | None  # From when on a sunny ride stays in the shadow of mountains
    rank: list[float]  # To sort loops from several answers. Lower is better (FR14).


class WaypointAnswer(BaseModel):
    name: str
    lon: float
    lat: float


class PlaceAnswer(BaseModel):
    """A fuel station or rest stop along the ride (FR8)."""

    kind: PlaceKind
    name: str
    lon: float
    lat: float
    metres: float
    opening_hours: str | None
    is_open: bool | None


class FuelGapAnswer(BaseModel):
    """A stretch without a reachable fuel station while keeping the reserve (FR10)."""

    from_metres: float
    to_metres: float


class FuelAnswer(BaseModel):
    """Recommended fuel stops (indices into places) and stretches without a reachable station."""

    stops: list[int]
    gaps: list[FuelGapAnswer]


class ClosedPlaceAnswer(BaseModel):
    name: str | None  # Of the pass. None: another road
    metres: float
    ban: BanAnswer | None  # It is only closed at certain times (FR61).


class NeededAnswer(BaseModel):
    riding_seconds: float
    break_seconds: float


class LoopAnswer(BaseModel):
    id: str
    name: str
    description: str
    draft: bool
    metres: float
    riding_seconds: float
    break_seconds: float
    dead_end_metres: float = 0.0  # On the same road out and back, one way
    passes: list[PassAnswer]
    avoided: list[
        PassAnswer
    ] = []  # With a ban, so the ride goes around them. Only own rides (FR61)
    # If the rider chose passes (FR62): the names of those that it doesn't cross, and of others that
    # it does.
    missing: list[str] = []
    also: list[str] = []
    unknown_heights: list[HighPlaceAnswer]
    possible_closures: list[PossibleClosureAnswer]
    disruptions: list[DisruptionAnswer]
    closed_road: PossibleClosureAnswer | None  # On own rides, and those planned ahead
    closed_on_plan: ClosedPlaceAnswer | None = None  # On the way as it was planned (FR20)
    waypoints: list[WaypointAnswer]  # Without the start and the end
    forecast: ForecastAnswer
    places: list[PlaceAnswer]
    fuel: FuelAnswer | None
    line: list[tuple[float, float]]


class ShortestAnswer(BaseModel):
    name: str
    riding_seconds: float
    break_seconds: float


class UnknownAnswer(BaseModel):
    """A loop that was left out, and its passes without a current status (FR22)."""

    name: str
    passes: list[str]


class ClosedAnswer(BaseModel):
    """A loop that was left out, its closed passes, and when a closed road on it was reported."""

    name: str
    passes: list[PassAnswer]
    road_updated: datetime | None


class SuggestionAnswer(BaseModel):
    loops: list[LoopAnswer]
    shortest: ShortestAnswer | None
    closed: list[ClosedAnswer]
    unknown: list[UnknownAnswer]
    avoids_unknown: bool  # There could be other loops with passes without a current status.
    available: int
    closures_checked: datetime | None  # None: never, or the traffic feed is off
    # Or with a ban. In all of Switzerland, for the map. Without what only FEDRO closes, because its
    # terms don't allow to pass on its data.
    passes_closed: list[PassAnswer]
    # Of the best of these loops, without days that none fits. None: not known, or not asked for.
    best_days: list[DayAnswer] | None = None
    has_more: bool = False  # The other loops come in the next line.
    # If the rider chose passes (FR62): those that can't be used, and what all others need together
    # if that is too long.
    not_usable: list[PassAnswer] = []
    needed: NeededAnswer | None = None
    has_others: bool = False  # Another search finds more.
    unreachable: list[str] = []  # Chosen passes without a way from the start


def _worst[Value: (float, bool)](values: Iterable[Value | None]) -> Value | None:
    return max((value for value in values if value is not None), default=None)


def _part(weather: Sequence[Weather]) -> WeatherAnswer:
    least = [one.least_rain for one in weather if one.least_rain is not None]
    warm = [one.warmest for one in weather if one.warmest is not None]
    chances = [one.rain_probability for one in weather if one.rain_probability is not None]
    wind = strongest(one.wind for one in weather)
    return WeatherAnswer(
        from_metres=weather[0].spot.metres,
        to_metres=weather[-1].spot.metres,
        earliest=min(one.earliest for one in weather),
        latest=max(one.latest for one in weather),
        rain=_worst(one.rain for one in weather),
        least_rain=min(least) if len(least) == len(weather) else None,
        rain_probability=max(chances) if len(chances) == len(weather) else None,
        temperature=min(
            (one.temperature for one in weather if one.temperature is not None), default=None
        ),
        warmest=max(warm) if len(warm) == len(weather) else None,
        gusts=_worst(one.gusts for one in weather),
        wind=round(wind.speed) if wind else None,
        wind_from=wind.direction if wind else None,
        sun=look_of(mean([one.sun for one in weather])),
        thunderstorm=_worst(one.thunderstorm for one in weather),
        ice=any(one.is_ice_possible for one in weather),
        strong_gusts=any(one.has_strong_gusts for one in weather),
        is_complete=all(one.is_complete for one in weather),
    )


def _forecast_answer(
    found: Assessment, taken: timedelta, end: datetime, rank: Sequence[float]
) -> ForecastAnswer:
    weather = found.weather
    size = max(1, math.ceil((len(weather) - 1) / WEATHER_STEPS))
    # Each part also has the first spot of the next one, so that no stretch is left out.
    parts = [weather[i : i + size + 1] for i in range(0, max(len(weather) - 1, 1), size)]
    top = max(weather, key=lambda one: one.spot.height or -math.inf)
    day = found.departure.astimezone(SWITZERLAND).date()
    morning, _ = daylight(weather[0].spot.point, day)
    _, evening = daylight(weather[-1].spot.point, day)
    is_sunny, shadow_from = (False, None) if found.is_old else mostly_sunny(weather)
    wet = found.wet
    if wet == "unknown":
        wet_answer = WetAnswer(metres=None, earliest=None)
    elif wet:
        wet_answer = WetAnswer(metres=wet.spot.metres, earliest=wet.earliest)
    return ForecastAnswer(
        departure=found.departure,
        back=found.departure + taken,
        outlook=found.outlook,
        over=list(found.over),
        is_old=found.is_old,
        has_gaps=found.has_gaps,
        is_beyond=weather[-1].latest > end,
        fetched=min((one.fetched for one in weather if one.fetched), default=None),
        checked=min((one.checked for one in weather if one.checked), default=None),
        top_height=top.spot.height,
        top_temperature=top.temperature,
        parts=[_part(part) for part in parts],
        wet=wet_answer if wet else None,
        sunset=evening if weather[-1].latest > evening else None,
        sunrise=morning if found.departure < morning else None,
        is_sunny=is_sunny,
        shadow_from=shadow_from,
        rank=list(rank),
    )


def _ban_answer(ban: Ban, leave: datetime, arrival: datetime | None = None) -> BanAnswer:
    return BanAnswer(
        when=ban.when,
        source=ban.source,
        arrival=arrival,
        next_day=ban.next_day_without(leave.astimezone(SWITZERLAND).date()),
        date=ban.date,
    )


def _pass_answer(name: str, ranked: Ranked, ride: Suggestion | None = None) -> PassAnswer:
    """On a ride, a ban only counts if it gets there at that time, or goes around it (FR61)."""
    status, one = ranked.statuses[name], ranked.passes[name]
    arrival = next((it.arrival for it in ride.banned if it.name == name), None) if ride else None
    applies = arrival or name in (ride.avoided if ride else ranked.banned)
    return PassAnswer(
        name=one.name,
        status=status.state,
        source=status.source,
        date=status.date,
        expires=status.expires,
        lon=one.point.lon,
        lat=one.point.lat,
        ban=_ban_answer(one.ban, ranked.leave, arrival) if one.ban and applies else None,
    )


def _closure_answer(closure: Closure, line: Sequence[Point]) -> PossibleClosureAnswer:
    return PossibleClosureAnswer(
        metres=metres_until(line, closure),
        updated=closure.updated,
        is_part_time=closure.is_part_time,
    )


def _thin(
    line: Sequence[tuple[float, float]], most: float = MOST_OFF_METRES
) -> list[tuple[float, float]]:
    """Without the points that are at most this far off the line between those that stay
    (Douglas-Peucker, like `thin` in gpx.ts).
    """
    if len(line) < 3:
        return list(line)
    # All parts at once with numpy, because a loop over the points holds up all other threads (QR2).
    x, y = np.array(line).T
    x, y = x * (111_195 * math.cos(math.radians(line[0][1]))), y * 111_195
    keep = np.array([0, len(line) - 1])
    while True:
        part = np.repeat(np.arange(len(keep) - 1), np.diff(keep))  # Of each point but the last
        first, last = keep[part], keep[part + 1]
        dx, dy = x[last] - x[first], y[last] - y[first]
        px, py = x[:-1] - x[first], y[:-1] - y[first]
        square = dx * dx + dy * dy
        square[square == 0] = 1.0
        along = np.clip((px * dx + py * dy) / square, 0.0, 1.0)
        off = (px - along * dx) ** 2 + (py - along * dy) ** 2
        farthest = np.maximum.reduceat(off, keep[:-1])
        is_far = np.flatnonzero((off == farthest[part]) & (off > most * most))
        if not len(is_far):
            return [line[i] for i in keep]
        _, one_each = np.unique(part[is_far], return_index=True)
        keep = np.sort(np.append(keep, is_far[one_each]))


def _loop_answer(
    found: Suggestion,
    forecast: Assessment,
    ranked: Ranked,
    limits: Limits,
    places: PlacesAlong,
    bike: FuelRequest | None = None,
) -> LoopAnswer:
    line: list[tuple[float, float]] = []
    for leg in found.legs:
        for point in leg.line:
            position = (round(point.lon, 5), round(point.lat, 5))  # About one metre.
            if not line or line[-1] != position:
                line.append(position)
    loop = found.loop
    points = [point for leg in found.legs for point in leg.line]
    metres = sum(leg.metres for leg in found.legs)
    route_spots = [one.spot for one in forecast.weather]
    place_answers = [
        PlaceAnswer(
            kind=one.place.kind,
            name=one.place.name,
            lon=one.place.point.lon,
            lat=one.place.point.lat,
            metres=one.metres,
            opening_hours=one.place.opening_hours,
            is_open=is_open_during(
                one.place.opening_hours,
                *(
                    time.astimezone(SWITZERLAND)
                    for time in arrival_at(
                        one.metres, route_spots, forecast.departure, found.riding, found.breaks
                    )
                ),
            ),
        )
        for one in places(found.legs)
    ]
    fuel_answer: FuelAnswer | None = None
    if bike is not None:
        usable = [
            FuelStop(i, one.metres)
            for i, one in enumerate(place_answers)
            if one.kind == "fuel" and one.is_open is not False
        ]
        planned = plan(metres, usable, bike.full_km * 1000, bike.remaining_km * 1000, bike.reserve)
        fuel_answer = FuelAnswer(
            stops=list(planned.stops),
            gaps=[
                FuelGapAnswer(from_metres=gap.from_metres, to_metres=gap.to_metres)
                for gap in planned.gaps
            ],
        )
    place = found.closed_on_plan
    return LoopAnswer(
        id=loop.id,
        name=loop.name,
        description=loop.description,
        draft=loop.draft,
        metres=metres,
        riding_seconds=found.riding.total_seconds(),
        break_seconds=found.breaks.total_seconds(),
        dead_end_metres=found.dead_end_metres,
        passes=[_pass_answer(name, ranked, found) for name in found.passes],
        avoided=[_pass_answer(name, ranked, found) for name in found.avoided],
        missing=[ranked.passes[name].name for name in found.missing],
        also=[ranked.passes[name].name for name in found.passes if name not in ranked.chosen]
        if ranked.chosen
        else [],
        unknown_heights=[
            HighPlaceAnswer(metres=spot.metres, height=spot.height)
            for spot in unknown_heights(
                route_spots,
                [ranked.passes[name].point for name in found.passes],
            )
            if spot.height is not None
        ],
        possible_closures=sorted(
            (_closure_answer(one, points) for one in found.possible_closures),
            key=lambda one: one.metres,
        ),
        disruptions=[
            DisruptionAnswer(
                kind=one.kind, metres=at, updated=one.updated, is_part_time=one.is_part_time
            )
            for one, at in disruptions_on(
                points,
                during(
                    ranked.disruptions,
                    forecast.departure,
                    forecast.departure + found.riding + found.breaks,
                ),
            )
        ],
        closed_road=_closure_answer(found.closed_road, points) if found.closed_road else None,
        closed_on_plan=ClosedPlaceAnswer(
            name=place.name,
            metres=place.metres,
            ban=_ban_answer(place.ban, ranked.leave) if place.ban else None,
        )
        if place
        else None,
        waypoints=[
            WaypointAnswer(name=one.name, lon=one.point.lon, lat=one.point.lat)
            for one in found.stops
        ],
        forecast=_forecast_answer(
            forecast, found.riding + found.breaks, ranked.end, rank_of(found, forecast, limits)
        ),
        places=place_answers,
        fuel=fuel_answer,
        line=_thin(line),
    )


def _suggestion_answer(
    ranked: Ranked,
    limits: Limits,
    places: PlacesAlong,
    bike: FuelRequest | None,
) -> SuggestionAnswer:
    found = ranked.others
    shortest = None
    if not found.fitting and found.too_long:
        first = found.too_long[0]
        shortest = ShortestAnswer(
            name=first.loop.name,
            riding_seconds=first.riding.total_seconds(),
            break_seconds=first.breaks.total_seconds(),
        )
    # A ride that gets there says more than one that goes around.
    rides = {name: ride for ride, _ in ranked.fitting for name in ride.avoided}
    rides |= {one.name: ride for ride, _ in ranked.fitting for one in ride.banned}
    closed = []
    for name, one in ranked.statuses.items():
        is_ours = one.state == "closed" and one.source != FEDRO
        if is_ours or name in rides or name in ranked.banned:
            answer = _pass_answer(name, ranked, rides.get(name))
            if one.source == FEDRO:
                answer.status, answer.source, answer.date = "unknown", None, None
            closed.append(answer)
    return SuggestionAnswer(
        loops=[
            _loop_answer(one, forecast, ranked, limits, places, bike)
            for one, forecast in ranked.fitting
        ],
        shortest=shortest,
        closed=[
            ClosedAnswer(
                name=one.loop.name,
                passes=[_pass_answer(name, ranked) for name in one.passes],
                road_updated=one.road.updated if one.road else None,
            )
            for one in found.closed
        ],
        unknown=[
            UnknownAnswer(
                name=one.loop.name,
                passes=[
                    ranked.passes[name].name
                    for name in one.passes
                    if ranked.statuses[name].state == "unknown"
                ],
            )
            for one in found.unknown
        ],
        avoids_unknown=found.avoids_unknown,
        available=len(found.fitting) + len(found.too_long) + len(found.closed) + len(found.unknown),
        closures_checked=ranked.closures_checked,
        passes_closed=closed,
        not_usable=[_pass_answer(name, ranked) for name in found.unusable],
        needed=NeededAnswer(
            riding_seconds=found.needed.riding.total_seconds(),
            break_seconds=found.needed.breaks.total_seconds(),
        )
        if found.needed
        else None,
        has_others=found.has_others,
        unreachable=[ranked.passes[name].name for name in found.unreachable],
    )


def _day_answer(day: date, ranked: Ranked, limits: Limits) -> DayAnswer:
    """Of the best ride."""
    ride, assessed = ranked.fitting[0]
    rank = rank_of(ride, assessed, limits)
    forecast = _forecast_answer(assessed, ride.riding + ride.breaks, ranked.end, rank)
    states = [ranked.statuses[name].state for name in ride.passes]
    weather = assessed.weather
    unsure = unknown_heights(
        [one.spot for one in weather], [ranked.passes[name].point for name in ride.passes]
    )
    warnings: dict[DayWarning, bool] = {
        "storm": any(one.thunderstorm for one in weather),
        "ice": any(one.is_ice_possible for one in weather),
        "gusts": any(one.has_strong_gusts for one in weather),
        "wet": forecast.wet is not None,  # Also if nobody knows
        "dark": bool(forecast.sunset or forecast.sunrise),
        "unknown": "unknown" in states or any(one.height is not None for one in unsure),
        "closure": bool(ride.possible_closures),
    }
    return DayAnswer(
        date=day,
        outlook=forecast.outlook,
        over=forecast.over,
        is_sunny=forecast.is_sunny,
        departure=forecast.departure,
        checked=forecast.checked,
        is_closed=is_closed(ride, ranked.statuses),
        warnings=[name for name, applies in warnings.items() if applies],
        rank=list(rank),
    )


def in_utc(day: date, clock: time) -> datetime:
    """Because the clock can change during a ride."""
    return datetime.combine(day, clock, SWITZERLAND).astimezone(UTC)


class Parts(StreamingResponse):
    """Lasts as long as the search, also if the rider leaves after the first part. Otherwise the
    address could start another one, and take all places (QR14).
    """

    def __init__(self, parts: AsyncIterator[str], searching: asyncio.Task[Any]) -> None:
        headers = {"X-Accel-Buffering": "no"}  # nginx would keep the first part.
        super().__init__(parts, media_type="application/x-ndjson", headers=headers)
        self._searching = searching

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await asyncio.wait({self._searching})


def create_app(
    web_dir: Path,
    load_planner: Callable[[], Planner],
    *,
    source_url: str = DEFAULT_SOURCE_URL,
    legal_url: str | None = None,
    privacy_url: str | None = None,
    requests_per_minute: int = 0,
    trusted_proxies: Sequence[Network] = (),
    radar: RadarSource | None = None,
    rain: RainSource | None = None,
    mcp_calls_per_hour: int = 0,
    public_url: str = "",
    retry_seconds: float = RETRY_SECONDS,
    refresh_seconds: float = REFRESH_SECONDS,
) -> FastAPI:
    """Answers at once, and loads the map data in the background, which can take minutes."""
    planner: Planner | None = None
    stop = threading.Event()
    # Routes get their own few threads. On the 40 web threads, memory grew to 1.6 GB.
    pool = ThreadPoolExecutor(GENERATED_AT_ONCE + 1, thread_name_prefix="route")
    generating = asyncio.Semaphore(GENERATED_AT_ONCE)
    comparing = asyncio.Semaphore(1)  # A long list of long rides needs about 650 MB (QR26).
    waiting = 0  # For generated loops, with the ones being calculated

    def keep_fresh(planner: Planner) -> None:
        """Until the app stops. A failure keeps the loops and pass statuses from before (C8)."""
        while not stop.is_set():
            try:
                if planner.refresh():
                    log.info("loaded new loops and pass statuses")
            except ContentError as error:
                log.error("the loops and pass statuses can't be updated: %s", error)
            except Exception:
                log.exception("the loops and pass statuses can't be updated")
            stop.wait(refresh_seconds)

    def load() -> None:
        nonlocal planner
        pause = retry_seconds
        while not stop.is_set():
            try:
                planner = load_planner()
                log.info("ready")
                keep_fresh(planner)
                return
            except (MapPackageError, ContentError) as error:
                # Safe to show: it is about the package or the loops, never about a rider.
                log.error("%s. Trying again in %.0f s", error, pause)
            except Exception:
                log.exception("the map data can't be loaded, trying again in %.0f s", pause)
            stop.wait(pause)
            pause = min(pause * 2, MAX_RETRY_SECONDS)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        threading.Thread(target=load, name="load", daemon=True).start()
        async with chatbots.run() if chatbots else nullcontext():
            yield
        stop.set()
        pool.shutdown(wait=False, cancel_futures=True)

    # The API pages of FastAPI load scripts from another server, so they stay off (QR12).
    app = FastAPI(
        title="Dryline",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(GZipMiddleware, compresslevel=6)  # 9 takes 7 times as long.
    app.add_middleware(LimitRequests, limit=RateLimit(requests_per_minute), trusted=trusted_proxies)
    app.add_middleware(AnswerHeaders)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, error: RequestValidationError) -> JSONResponse:
        """Leaves out the input, which can be private, and can be NaN, which JSON can't express."""
        details = [{"loc": item["loc"], "msg": item["msg"]} for item in error.errors()]
        return JSONResponse({"detail": details}, 422)

    # Async, so that they answer while all threads are busy.
    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/ready")
    async def ready(response: Response) -> dict[str, bool]:
        if planner is None:
            response.status_code = 503
        return {"ready": planner is not None}

    def calculate(router: Router, stops: list[Point]) -> Response:
        try:
            check_length(stops)
            legs = router.route(stops)
        except TooLongError:
            raise HTTPException(422, TOO_LONG) from None
        except NoRouteError:
            raise HTTPException(422, "No road connects these places.") from None
        answer = RouteAnswer(
            legs=[
                LegAnswer(
                    metres=leg.metres,
                    seconds=leg.seconds,
                    line=[(point.lon, point.lat) for point in leg.line],
                )
                for leg in legs
            ]
        )
        return Response(answer.model_dump_json(), media_type="application/json")

    @app.post("/api/route", response_model=RouteAnswer)
    async def route(request: RouteRequest) -> Response:
        if planner is None:
            raise HTTPException(503, STILL_LOADING)
        stops = [Point(stop.lon, stop.lat) for stop in request.stops]
        return await asyncio.get_running_loop().run_in_executor(
            pool, calculate, planner.router, stops
        )

    async def in_pool[Answer](
        work: Callable[[], Answer],
        no_road: str = "No road connects these places. Choose places closer to a road.",
    ) -> Answer:
        """Says what is wrong with the places of the rider."""
        try:
            return await asyncio.get_running_loop().run_in_executor(pool, work)
        except OutsideError:
            raise HTTPException(
                422, "Part of this is outside Switzerland. Dryline only covers Switzerland."
            ) from None
        except UnknownPassError:
            raise HTTPException(
                422, "Dryline doesn't know one of these passes any more. Reload the page."
            ) from None
        except TooLongError:
            raise HTTPException(422, TOO_LONG) from None
        except NoRouteError:
            raise HTTPException(422, no_road) from None

    def ranked(
        planner: Planner,
        found: Found,
        leave: datetime,
        back: datetime,
        now: datetime,
        request: SuggestionRequest | OwnRideRequest | DayRequest,
    ) -> SuggestionAnswer:
        limits, roads = request.limits.limits, request.roads.roads
        return _suggestion_answer(
            planner.rank(found, leave, back, now, limits),
            limits,
            # With motorways it asks for routes, so it belongs in the pool. Else it would only wait.
            lambda legs: (
                pool.submit(planner.places_along, legs, roads).result()
                if roads.motorways
                else planner.places_along(legs, roads)
            ),
            request.fuel,
        )

    def as_response(answer: SuggestionAnswer) -> Response:
        return Response(answer.model_dump_json(), media_type="application/json")

    def times(day: date, leave: time, back: time) -> tuple[datetime, datetime, datetime]:
        """When the rider can leave, has to be back, and now."""
        first, last = in_utc(day, leave), in_utc(day, back)
        if last <= first:
            raise HTTPException(422, "The time to be back must be after the time you leave.")
        now = datetime.now(UTC)
        if last <= now:
            raise HTTPException(422, "The time to be back has already passed.")
        # Nobody can leave in the past. Rounded up to five minutes.
        soon = now + (datetime.min.replace(tzinfo=UTC) - now) % timedelta(minutes=5)
        return max(first, soon), last, now

    @app.post("/api/rides", response_model=SuggestionAnswer)
    async def own_ride(request: OwnRideRequest) -> Response:
        if planner is None:
            raise HTTPException(503, STILL_LOADING)
        if request.back:
            leave, back, now = times(request.date, request.leave, request.back)
        else:
            leave = back = in_utc(request.date, request.leave)
            now = datetime.now(UTC)
            if leave < now - timedelta(hours=1):  # A group can leave a little late.
                raise HTTPException(422, "This departure time has already passed.")
        ride = OwnRide(
            stops=tuple(Point(stop.lon, stop.lat) for stop in request.stops),
            day=request.date,
            leave=leave,
            back=back,
            breaks=None
            if request.break_minutes is None
            else timedelta(minutes=request.break_minutes),
            include_closed=request.include_closed,
            planned=tuple(Point(lon, lat) for lon, lat in request.planned),
        )
        found = await in_pool(partial(planner.own, ride, request.roads.roads))
        return as_response(
            await asyncio.to_thread(ranked, planner, found, leave, back, now, request)
        )

    async def on_days(
        planner: Planner,
        request: SeveralRequest | SuggestionRequest,
        rides: Iterable[tuple[Point, ...]],
        days: Iterable[date],
        ways: Ways = NO_WAYS,
    ) -> list[tuple[date, Found, datetime, datetime, datetime]]:
        """Each day with its rides and its times. Days that are over are left out."""
        if request.back <= request.leave:
            raise HTTPException(422, "The time to be back must be after the time you leave.")
        left = []
        for day in dict.fromkeys(days):
            with suppress(HTTPException):  # It is over.
                left.append((day, *times(day, request.leave, request.back)))
        breaks = None if request.break_minutes is None else timedelta(minutes=request.break_minutes)
        rides = tuple(rides)
        asked = [
            [OwnRide(stops, day, leave, back, breaks, request.include_closed) for stops in rides]
            for day, leave, back, _ in left
        ]
        all_found = await in_pool(partial(planner.own_on_days, asked, request.roads.roads, ways))
        answer = []
        for (day, leave, back, now), found in zip(left, all_found, strict=True):
            if request.max_riding_minutes:
                longest = timedelta(minutes=request.max_riding_minutes)
                unknown = request.include_unknown or request.include_closed
                found = fitting(found, back - leave, longest, include_unknown=unknown)
            elif leave > in_utc(day, request.leave):  # Too little can be left of today.
                found = fitting(found, back - leave)
            answer.append((day, found, leave, back, now))
        return answer

    async def best_days(
        planner: Planner,
        request: SeveralRequest | SuggestionRequest,
        rides: Iterable[tuple[Point, ...]],
        days: Iterable[date],
        ways: Ways = NO_WAYS,
    ) -> list[DayAnswer]:
        limits = request.limits.limits

        def best(day: date, *found: *tuple[Found, datetime, datetime, datetime]) -> DayAnswer:
            return _day_answer(day, planner.rank(*found, limits), limits)

        # At the same time, so that a slow weather service delays them only once (QR9).
        return await asyncio.gather(
            *(
                asyncio.to_thread(best, *one)
                for one in await on_days(planner, request, rides, days, ways)
                if one[1].places
            )
        )

    async def days_of_search(
        planner: Planner, request: SuggestionRequest, found: Found
    ) -> list[DayAnswer] | None:
        """With the ways that the search has found. The rides count more than their days."""
        if not request.days or not found.places:
            return []
        first, last = request.start, request.end or request.start
        ways = {
            (
                Point(first.lon, first.lat),
                *(stop.point for stop in one.stops),
                Point(last.lon, last.lat),
            ): (one.legs, places)
            for one, places in zip(found.suggestions.fitting, found.places, strict=True)
        }
        try:
            return await best_days(planner, request, ways, request.days, ways)
        except (HTTPException, RoutingError):
            return None

    async def with_days(
        planner: Planner,
        found: Found,
        leave: datetime,
        back: datetime,
        now: datetime,
        request: SuggestionRequest,
        sent: int = 0,
    ) -> SuggestionAnswer:
        """Not in the pool: a slow weather service must not hold up the routes (QR9).

        Without the first rides if they were sent already, but the days are for all of them.
        """
        left = replace(found.suggestions, fitting=found.suggestions.fitting[sent:])
        rest = replace(found, suggestions=left, places=found.places[sent:])
        ranking = asyncio.to_thread(ranked, planner, rest, leave, back, now, request)
        if found.chosen:
            # The days are only for the directions that the rider sees (FR62).
            answer = await ranking
            kept = {one.id for one in answer.loops}
            pairs = zip(left.fitting, rest.places, strict=True)
            seen_ones = [(one, its) for one, its in pairs if one.loop.id in kept]
            fitting = tuple(one for one, _ in seen_ones)
            places = tuple(its for _, its in seen_ones)
            seen = replace(found, suggestions=replace(left, fitting=fitting), places=places)
            days = await days_of_search(planner, request, seen)
        else:
            answer, days = await asyncio.gather(ranking, days_of_search(planner, request, found))
        answer.best_days = days
        return answer

    def points(request: SeveralRequest) -> list[tuple[Point, ...]]:
        return [tuple(Point(stop.lon, stop.lat) for stop in stops) for stops in request.rides]

    @app.post("/api/days")
    async def days(request: DaysRequest) -> list[DayAnswer]:
        """The outlook of the best ride on several days. Days without a ride are left out."""
        if planner is None:
            raise HTTPException(503, STILL_LOADING)
        async with comparing:
            return await best_days(planner, request, points(request), request.days)

    @app.post("/api/day", response_model=SuggestionAnswer)
    async def one_day(request: DayRequest) -> Response:
        """All rides of a list on another day, the best first."""
        if planner is None:
            raise HTTPException(503, STILL_LOADING)
        times(request.date, request.leave, request.back)  # Says what is wrong with them.
        async with comparing:
            ((_, rides, leave, back, now),) = await on_days(
                planner, request, points(request), [request.date]
            )
            if not rides.places:
                raise HTTPException(422, "None of these rides fits this day.")
            # Also those that none of these rides comes near, as after a search (FR61)
            start = points(request)[0][0]
            rides = replace(rides, banned=planner.banned(start, leave, back))
            return as_response(
                await asyncio.to_thread(ranked, planner, rides, leave, back, now, request)
            )

    @app.post(TRACK_PATH)
    async def follow(request: TrackRequest) -> TrackAnswer:
        """The stops that lead along the track of a GPX file."""
        if planner is None:
            raise HTTPException(503, STILL_LOADING)
        track = [Point(*point) for point in request.points]
        stops, missed = await in_pool(partial(planner.follow, track, request.roads.roads))
        return TrackAnswer(stops=[(stop.lon, stop.lat) for stop in stops], missed_metres=missed)

    @app.post("/api/near")
    async def near(request: NearRequest) -> NearAnswer:
        """Only for the screen of the rider, so the names are never shared (FR35)."""
        if planner is None:
            raise HTTPException(503, STILL_LOADING)
        places = [Point(one.lon, one.lat) for one in request.points]
        return NearAnswer(names=await asyncio.to_thread(planner.names_near, places))

    @app.post("/api/shared-stops")
    async def shared(request: SharedStopsRequest) -> SharedStopsAnswer:
        """Meeting points for a ride, or what others see of it once one is chosen."""
        if planner is None:
            raise HTTPException(503, STILL_LOADING)
        stops = [Stop(Point(stop.lon, stop.lat), stop.is_public) for stop in request.stops]
        ride = OwnRide(
            stops=tuple(stop.point for stop in stops),
            day=request.date,
            leave=in_utc(request.date, request.leave),
            back=in_utc(request.date, request.back),
            include_closed=request.include_closed,
        )
        if not request.meeting:
            proposed = await in_pool(partial(planner.meeting_points, ride))
            return SharedStopsAnswer(
                proposed=[
                    MeetingPointAnswer(
                        name=one.station.name,
                        lon=one.station.point.lon,
                        lat=one.station.point.lat,
                        metres_from_start=one.metres_from_start,
                        is_close=one.is_close,
                    )
                    for one in proposed
                ],
                stops=[],
                seconds_to_meeting=None,
            )
        meeting = Point(request.meeting.lon, request.meeting.lat)
        end = Point(request.end.lon, request.end.lat) if request.end else None
        private = [Point(place.lon, place.lat) for place in request.private]
        roads = request.roads.roads
        try:
            seen, there = await in_pool(
                partial(planner.shared, ride, stops, meeting, end, private, roads)
            )
        except TooCloseError:
            raise HTTPException(
                422,
                "This is where your own ride or your file starts or ends. "
                "Choose another place, so that others don't see it.",
            ) from None
        except NothingLeftError:
            raise HTTPException(
                422,
                "All stops of this ride are close to your start or come before the meeting point. "
                "Choose a meeting point closer to the beginning of the ride.",
            ) from None
        return SharedStopsAnswer(
            proposed=[],
            stops=[(stop.lon, stop.lat) for stop in seen],
            seconds_to_meeting=there.total_seconds(),
        )

    def asked(request: SuggestionRequest) -> tuple[Ride, datetime, datetime, datetime]:
        """The ride, when the rider can leave, has to be back, and now."""
        leave, back, now = times(request.date, request.leave, request.back)
        ride = Ride(
            start=Point(request.start.lon, request.start.lat),
            day=request.date,
            window=back - leave,
            max_riding=timedelta(minutes=request.max_riding_minutes),
            breaks=None
            if request.break_minutes is None
            else timedelta(minutes=request.break_minutes),
            end=Point(request.end.lon, request.end.lat) if request.end else None,
            include_unknown=request.include_unknown,
            include_closed=request.include_closed,
        )
        return ride, leave, back, now

    @app.post("/api/suggestions", response_model=SuggestionAnswer)
    async def suggestions(request: SuggestionRequest) -> Response:
        if planner is None:
            raise HTTPException(503, STILL_LOADING)
        ride, leave, back, now = asked(request)
        found = await in_pool(
            partial(planner.find, ride, leave, request.roads.roads),
            "No road leads from your start to a ride. Choose a place closer to a road.",
        )
        return as_response(await with_days(planner, found, leave, back, now, request))

    @app.post("/api/generated", response_model=SuggestionAnswer)
    async def generated(request: GeneratedRequest, connection: Request) -> Response:
        """Loops made for this ride. Separate, because the curated ones are ready sooner (QR2)."""
        if planner is None:
            raise HTTPException(503, STILL_LOADING)
        ride, leave, back, now = asked(request)
        ride = replace(ride, chosen=tuple(request.passes))
        shown = tuple(
            Shown(one.name, tuple(Point(stop.lon, stop.lat) for stop in one.stops), one.is_picked)
            for one in request.shown
        )
        nonlocal waiting
        if waiting >= MOST_WAITING:
            raise HTTPException(503, MANY_SEARCHING)
        waiting += 1
        loop = asyncio.get_running_loop()
        first: asyncio.Future[Found] = loop.create_future()

        def arrived(some: Found) -> None:
            loop.call_soon_threadsafe(first.set_result, some)

        async def search() -> Found | None:
            """Nothing if the rider has gone on while waiting."""
            nonlocal waiting
            try:
                async with generating:
                    if await connection.is_disconnected():
                        return None
                    others = max(0, waiting - GENERATED_AT_ONCE)
                    found = await in_pool(
                        partial(
                            planner.generate,
                            ride,
                            leave,
                            request.roads.roads,
                            others_waiting=others,
                            shown=shown,
                            first=arrived if request.in_parts else None,
                        )
                    )
            finally:
                waiting -= 1
            made = found.suggestions
            is_short = shown or not made.avoids_unknown
            if others and not (ride.end or ride.chosen or made.fitting) and is_short:
                raise HTTPException(503, MANY_SEARCHING)  # With more time, there can be loops.
            return found

        # On its own, so that it still counts until its end if the rider leaves before that.
        searching = asyncio.create_task(search())
        either: set[asyncio.Future[Any]] = {searching, first}
        await asyncio.wait(either, return_when=asyncio.FIRST_COMPLETED)
        # If the others failed, the first ones are still worth showing (QR9).
        if first.done() and (not searching.done() or searching.exception()):
            if await connection.is_disconnected():  # Saves the forecast calls.
                await asyncio.wait({searching})  # See `Parts`.
                return Response(status_code=499)
            some = first.result()
            answer = await asyncio.to_thread(ranked, planner, some, leave, back, now, request)
            # Otherwise all of them can be sorted together.
            if not searching.done() or searching.exception():
                answer.has_more = True
                sent = len(some.suggestions.fitting)

                async def parts() -> AsyncIterator[str]:
                    yield answer.model_dump_json() + "\n"
                    await asyncio.wait({searching})  # Doesn't stop it if the rider leaves.
                    try:
                        if found := searching.result():
                            rest = await with_days(planner, found, leave, back, now, request, sent)
                            yield rest.model_dump_json() + "\n"
                    except Exception:  # The page notices that the second part is missing (QR9).
                        log.exception("the other rides of a search can't be shown")

                return Parts(parts(), searching)
        found = await searching
        if not found or await connection.is_disconnected():
            return Response(status_code=499)
        return as_response(await with_days(planner, found, leave, back, now, request))

    @app.get("/api/host")
    async def host() -> HostAnswer:
        return HostAnswer(legal_url=legal_url)

    @app.get("/api/radar", response_model=RadarAnswer)
    async def radar_meta(response: Response) -> RadarAnswer:
        snap = radar.current if radar is not None else None
        now = datetime.now(UTC)
        if snap is None or is_radar_expired(snap.measured, now):
            raise HTTPException(503, "The rain radar isn't available right now.")
        response.headers["Cache-Control"] = "max-age=60"
        return RadarAnswer(
            measured=snap.measured,
            is_old=is_radar_old(snap.measured, now),
            image=as_url(snap.png),
            corners=[[lon, lat] for lon, lat in RADAR_CORNERS],
            steps=RADAR_LEGEND,
        )

    @app.get(RAIN_PATH)
    async def rain_forecast(
        response: Response,
        first: Annotated[AwareDatetime, Query(alias="from")],
        last: Annotated[AwareDatetime, Query(alias="to")],
    ) -> RainForecastAnswer:
        """All hours of a ride at once, so nobody learns which place the rider looks at (QR11)."""
        if rain is None:
            raise HTTPException(503, "The rain forecast isn't available right now.")
        try:
            start = first.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
            count = (last - start) // HOUR + 1
            starts = (
                [start + i * HOUR for i in range(count)] if 0 < count <= MOST_RAIN_HOURS else []
            )
        except OverflowError:
            starts = []
        if not starts:
            raise HTTPException(422, "Choose a shorter time.")
        known = rain.hours(datetime.now(UTC))
        hours = []
        for hour in starts:
            one = known.get(hour)
            state: Literal["new", "old", "unknown"] = "unknown"
            if one:
                state = "old" if one.is_old else "new"
            hours.append(
                RainHourAnswer(
                    start=hour,
                    state=state,
                    run=one.run if one else None,
                    checked=one.checked if one else None,
                    image=as_url(one.png if one else NO_FORECAST),
                )
            )
        # An unknown hour can be there in a minute, after the server has started.
        is_whole = all(hour in known for hour in starts)
        response.headers["Cache-Control"] = "max-age=300" if is_whole else "no-store"
        corners = [[lon, lat] for lon, lat in RADAR_CORNERS]
        return RainForecastAnswer(hours=hours, corners=corners, steps=RADAR_LEGEND)

    @app.get("/api/heights")
    async def heights() -> Response:
        """For the mountain shadows on the map. The same for everybody, so no place is sent."""
        if planner is None or not planner.grid:
            raise HTTPException(503, "The heights aren't available right now.")
        headers = {"Content-Encoding": "gzip", "Cache-Control": "public, max-age=604800"}
        return Response(planner.grid, media_type="application/octet-stream", headers=headers)

    @app.get("/api/source")
    async def source() -> RedirectResponse:
        return RedirectResponse(source_url)

    chatbots: StreamableHTTPSessionManager | None = None
    if mcp_calls_per_hour:
        # Only here, because it needs memory and most instances don't use it.
        from dryline.chatbot import session_manager

        chatbots = session_manager(
            app, lambda: planner, f"{public_url.rstrip('/')}/", source_url, mcp_calls_per_hour
        )
        app.router.routes.append(Route("/mcp", chatbots.asgi_app, methods=["POST"]))

        @app.get("/mcp", include_in_schema=False)
        async def no_stream() -> Response:
            """It would keep a connection open for nothing."""
            return Response(status_code=405, headers={"Allow": "POST"})

    preview = b'content="/og-image.png"'
    page = web_dir / "index.html"
    start_page: bytes | None = None
    if public_url and page.is_file():
        # Chat apps need the whole address. It never comes from the request, which anyone can forge.
        whole = f'content="{public_url.rstrip("/")}/og-image.png"'.encode()
        start_page = page.read_bytes().replace(preview, whole)

    class Pages(StaticFiles):
        """The built-in privacy notice names the author, so that of another host replaces it (C9).

        Here, because the path is already in its shortest form, whatever the browser asked for.
        """

        async def get_response(self, path: str, scope: Scope) -> Response:
            if path in ("privacy", "privacy.html"):
                if privacy_url:
                    return RedirectResponse(privacy_url)
                path = "privacy.html"
            if path == "sources":
                path = "sources.html"
            is_read = scope["method"] in ("GET", "HEAD")
            if start_page and is_read and path in (".", "index.html"):
                return Response(start_page, media_type="text/html")
            return await super().get_response(path, scope)

    if web_dir.is_dir():
        app.mount("/", Pages(directory=web_dir, html=True))
    else:
        log.warning("the web interface is missing, only the API is served")
    return app
