"""The HTTP entrance to the planning core."""

import asyncio
import logging
import math
import threading
from collections.abc import AsyncIterator, Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, Field

from dryline.content import ContentError
from dryline.core.closures import metres_until
from dryline.core.judging import Assessment, Outlook, Weather
from dryline.core.planning import Ride, Suggestion
from dryline.core.routing import NoRouteError, Point, Router
from dryline.limits import LimitRequests, Network, RateLimit
from dryline.mappackage.manifest import MapPackageError
from dryline.planner import Found, OutsideError, Planner, Ranked
from dryline.settings import DEFAULT_SOURCE_URL

log = logging.getLogger(__name__)

RETRY_SECONDS = 60.0
MAX_RETRY_SECONDS = 3600.0
REFRESH_SECONDS = 900.0
SWITZERLAND = ZoneInfo("Europe/Zurich")
WEATHER_STEPS = 24  # Along the route, for the screen
STILL_LOADING = "The map data is still loading. Try again in a moment."


class Position(BaseModel):
    lon: Annotated[float, Field(ge=-180, le=180)]
    lat: Annotated[float, Field(ge=-90, le=90)]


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


class SuggestionRequest(BaseModel):
    start: Position
    date: date
    leave: LocalTime
    back: LocalTime
    max_riding_minutes: Annotated[int, Field(ge=1, le=1440)]
    break_minutes: Annotated[int, Field(ge=0, le=1440)] | None = None
    include_unknown: bool = False


class HostAnswer(BaseModel):
    """The notices of whoever runs this instance (C4)."""

    legal_url: str | None
    privacy_url: str | None


class PassAnswer(BaseModel):
    name: str
    status: Literal["open", "closed", "unknown"]
    source: str | None
    date: date | None


class PossibleClosureAnswer(BaseModel):
    """Only nearby, at one place, or at certain hours, so it may not affect the ride."""

    metres: float  # From the start of the ride
    updated: datetime
    is_part_time: bool


class WeatherAnswer(BaseModel):
    """The worst known values of one part of the ride. null is missing, never zero."""

    from_metres: float
    to_metres: float
    earliest: datetime
    latest: datetime
    rain: float | None
    rain_probability: float | None
    temperature: float | None
    gusts: float | None
    thunderstorm: bool | None
    ice: bool
    strong_gusts: bool
    is_complete: bool


class ForecastAnswer(BaseModel):
    departure: datetime
    back: datetime
    outlook: Outlook
    is_old: bool
    has_gaps: bool
    is_beyond: bool  # At least the end of the ride is too far ahead (FR44)
    fetched: datetime | None  # The oldest part
    top_height: float | None
    top_temperature: float | None
    parts: list[WeatherAnswer]


class LoopAnswer(BaseModel):
    id: str
    name: str
    description: str
    draft: bool
    metres: float
    riding_seconds: float
    break_seconds: float
    passes: list[PassAnswer]
    possible_closures: list[PossibleClosureAnswer]
    forecast: ForecastAnswer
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
    available: int
    closures_checked: datetime | None  # None: never, or the traffic feed is off


def _worst[Value: (float, bool)](values: Iterable[Value | None]) -> Value | None:
    return max((value for value in values if value is not None), default=None)


def _part(weather: Sequence[Weather]) -> WeatherAnswer:
    chances = [one.rain_probability for one in weather if one.rain_probability is not None]
    return WeatherAnswer(
        from_metres=weather[0].spot.metres,
        to_metres=weather[-1].spot.metres,
        earliest=min(one.earliest for one in weather),
        latest=max(one.latest for one in weather),
        rain=_worst(one.rain for one in weather),
        rain_probability=max(chances) if len(chances) == len(weather) else None,
        temperature=min(
            (one.temperature for one in weather if one.temperature is not None), default=None
        ),
        gusts=_worst(one.gusts for one in weather),
        thunderstorm=_worst(one.thunderstorm for one in weather),
        ice=any(one.is_ice_possible for one in weather),
        strong_gusts=any(one.has_strong_gusts for one in weather),
        is_complete=all(one.is_complete for one in weather),
    )


def _forecast_answer(found: Assessment, taken: timedelta, end: datetime) -> ForecastAnswer:
    weather = found.weather
    size = max(1, math.ceil((len(weather) - 1) / WEATHER_STEPS))
    # Each part also has the first spot of the next one, so that no stretch is left out.
    parts = [weather[i : i + size + 1] for i in range(0, max(len(weather) - 1, 1), size)]
    top = max(weather, key=lambda one: one.spot.height or -math.inf)
    return ForecastAnswer(
        departure=found.departure,
        back=found.departure + taken,
        outlook=found.outlook,
        is_old=found.is_old,
        has_gaps=found.has_gaps,
        is_beyond=weather[-1].latest > end,
        fetched=min((one.fetched for one in weather if one.fetched), default=None),
        top_height=top.spot.height,
        top_temperature=top.temperature,
        parts=[_part(part) for part in parts],
    )


def _pass_answer(name: str, ranked: Ranked) -> PassAnswer:
    status = ranked.statuses[name]
    return PassAnswer(
        name=ranked.passes[name].name, status=status.state, source=status.source, date=status.date
    )


def _loop_answer(found: Suggestion, forecast: Assessment, ranked: Ranked) -> LoopAnswer:
    line: list[tuple[float, float]] = []
    for leg in found.legs:
        for point in leg.line:
            position = (round(point.lon, 5), round(point.lat, 5))  # About one metre.
            if not line or line[-1] != position:
                line.append(position)
    loop = found.loop
    points = [point for leg in found.legs for point in leg.line]
    metres = sum(leg.metres for leg in found.legs)
    return LoopAnswer(
        id=loop.id,
        name=loop.name,
        description=loop.description,
        draft=loop.draft,
        metres=metres,
        riding_seconds=found.riding.total_seconds(),
        break_seconds=found.breaks.total_seconds(),
        passes=[_pass_answer(name, ranked) for name in found.passes],
        possible_closures=sorted(
            (
                PossibleClosureAnswer(
                    metres=metres_until(points, one),
                    updated=one.updated,
                    is_part_time=one.is_part_time,
                )
                for one in found.possible_closures
            ),
            key=lambda one: one.metres,
        ),
        forecast=_forecast_answer(forecast, found.riding + found.breaks, ranked.end),
        line=line,
    )


def _suggestion_answer(ranked: Ranked) -> SuggestionAnswer:
    found = ranked.others
    shortest = None
    if not found.fitting and found.too_long:
        first = found.too_long[0]
        shortest = ShortestAnswer(
            name=first.loop.name,
            riding_seconds=first.riding.total_seconds(),
            break_seconds=first.breaks.total_seconds(),
        )
    return SuggestionAnswer(
        loops=[_loop_answer(one, forecast, ranked) for one, forecast in ranked.fitting],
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
        available=len(found.fitting) + len(found.too_long) + len(found.closed) + len(found.unknown),
        closures_checked=ranked.closures_checked,
    )


def create_app(
    web_dir: Path,
    load_planner: Callable[[], Planner],
    *,
    source_url: str = DEFAULT_SOURCE_URL,
    legal_url: str | None = None,
    privacy_url: str | None = None,
    requests_per_minute: int = 0,
    trusted_proxies: Sequence[Network] = (),
    retry_seconds: float = RETRY_SECONDS,
    refresh_seconds: float = REFRESH_SECONDS,
) -> FastAPI:
    """Answers at once, and loads the map data in the background, which can take minutes."""
    planner: Planner | None = None
    stop = threading.Event()
    # Routes get their own three threads. On the 40 web threads, memory grew to 1.6 GB.
    pool = ThreadPoolExecutor(3, thread_name_prefix="route")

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
    app.add_middleware(GZipMiddleware)
    app.add_middleware(LimitRequests, limit=RateLimit(requests_per_minute), trusted=trusted_proxies)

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
            legs = router.route(stops)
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

    def find(planner: Planner, ride: Ride, leave: datetime) -> Found:
        try:
            return planner.find(ride, leave)
        except OutsideError:
            raise HTTPException(
                422, "Your start is outside Switzerland. Dryline only covers Switzerland."
            ) from None
        except NoRouteError:
            raise HTTPException(
                422, "No road leads from your start to a loop. Choose a place closer to a road."
            ) from None

    def rank(
        planner: Planner, found: Found, leave: datetime, back: datetime, now: datetime
    ) -> Response:
        answer = _suggestion_answer(planner.rank(found, leave, back, now))
        return Response(answer.model_dump_json(), media_type="application/json")

    @app.post("/api/suggestions", response_model=SuggestionAnswer)
    async def suggestions(request: SuggestionRequest) -> Response:
        if planner is None:
            raise HTTPException(503, STILL_LOADING)
        # In UTC, because the clock can change during a ride.
        leave, back = (
            datetime.combine(request.date, clock, SWITZERLAND).astimezone(UTC)
            for clock in (request.leave, request.back)
        )
        if back <= leave:
            raise HTTPException(422, "The time to be back must be after the time you leave.")
        now = datetime.now(UTC)
        if back <= now:
            raise HTTPException(422, "The time to be back has already passed.")
        # Nobody can leave in the past. Rounded up to five minutes.
        leave = max(leave, now + (datetime.min.replace(tzinfo=UTC) - now) % timedelta(minutes=5))
        ride = Ride(
            start=Point(request.start.lon, request.start.lat),
            day=request.date,
            window=back - leave,
            max_riding=timedelta(minutes=request.max_riding_minutes),
            breaks=None
            if request.break_minutes is None
            else timedelta(minutes=request.break_minutes),
            include_unknown=request.include_unknown,
        )
        found = await asyncio.get_running_loop().run_in_executor(pool, find, planner, ride, leave)
        # Not in the pool: a slow weather service must not hold up the routes (QR9).
        return await asyncio.to_thread(rank, planner, found, leave, back, now)

    @app.get("/api/host")
    async def host() -> HostAnswer:
        return HostAnswer(legal_url=legal_url, privacy_url=privacy_url)

    @app.get("/api/source")
    async def source() -> RedirectResponse:
        return RedirectResponse(source_url)

    if web_dir.is_dir():
        app.mount("/", StaticFiles(directory=web_dir, html=True))
    else:
        log.warning("the web interface is missing, only the API is served")
    return app
