"""The HTTP entrance to the planning core."""

import asyncio
import logging
import threading
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, Field

from dryline.content import ContentError
from dryline.core.content import Pass, status_on
from dryline.core.planning import Ride, Suggestion
from dryline.core.routing import NoRouteError, Point, Router
from dryline.mappackage.manifest import MapPackageError
from dryline.planner import OutsideError, Planner
from dryline.settings import DEFAULT_SOURCE_URL

log = logging.getLogger(__name__)

RETRY_SECONDS = 60.0
MAX_RETRY_SECONDS = 3600.0
REFRESH_SECONDS = 900.0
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


class PassAnswer(BaseModel):
    name: str
    status: Literal["open", "closed", "unknown"]


class LoopAnswer(BaseModel):
    id: str
    name: str
    description: str
    draft: bool
    metres: float
    riding_seconds: float
    break_seconds: float
    passes: list[PassAnswer]
    line: list[tuple[float, float]]


class ShortestAnswer(BaseModel):
    name: str
    riding_seconds: float
    break_seconds: float


class SuggestionAnswer(BaseModel):
    loops: list[LoopAnswer]
    shortest: ShortestAnswer | None
    closed: list[str]
    available: int


def _loop_answer(found: Suggestion, passes: dict[str, Pass], day: date) -> LoopAnswer:
    line: list[tuple[float, float]] = []
    for leg in found.legs:
        for point in leg.line:
            position = (round(point.lon, 5), round(point.lat, 5))  # About one metre.
            if not line or line[-1] != position:
                line.append(position)
    loop = found.loop
    return LoopAnswer(
        id=loop.id,
        name=loop.name,
        description=loop.description,
        draft=loop.draft,
        metres=sum(leg.metres for leg in found.legs),
        riding_seconds=found.riding.total_seconds(),
        break_seconds=found.breaks.total_seconds(),
        passes=[
            PassAnswer(name=passes[name].name, status=status_on(passes[name], day))
            for name in found.passes
        ],
        line=line,
    )


def create_app(
    web_dir: Path,
    load_planner: Callable[[], Planner],
    *,
    source_url: str = DEFAULT_SOURCE_URL,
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

    def suggest(planner: Planner, ride: Ride) -> Response:
        try:
            found, passes = planner.suggest(ride)
        except OutsideError:
            raise HTTPException(
                422, "Your start is outside Switzerland. Dryline only covers Switzerland."
            ) from None
        except NoRouteError:
            raise HTTPException(
                422, "No road leads from your start to a loop. Choose a place closer to a road."
            ) from None
        shortest = None
        if not found.fitting and found.too_long:
            first = found.too_long[0]
            shortest = ShortestAnswer(
                name=first.loop.name,
                riding_seconds=first.riding.total_seconds(),
                break_seconds=first.breaks.total_seconds(),
            )
        answer = SuggestionAnswer(
            loops=[_loop_answer(one, passes, ride.day) for one in found.fitting],
            shortest=shortest,
            closed=[loop.name for loop in found.closed],
            available=len(found.fitting) + len(found.too_long) + len(found.closed),
        )
        return Response(answer.model_dump_json(), media_type="application/json")

    @app.post("/api/suggestions", response_model=SuggestionAnswer)
    async def suggestions(request: SuggestionRequest) -> Response:
        if planner is None:
            raise HTTPException(503, STILL_LOADING)
        window = datetime.combine(request.date, request.back) - datetime.combine(
            request.date, request.leave
        )
        if window <= timedelta():
            raise HTTPException(422, "The time to be back must be after the time you leave.")
        ride = Ride(
            start=Point(request.start.lon, request.start.lat),
            day=request.date,
            window=window,
            max_riding=timedelta(minutes=request.max_riding_minutes),
            breaks=None
            if request.break_minutes is None
            else timedelta(minutes=request.break_minutes),
        )
        return await asyncio.get_running_loop().run_in_executor(pool, suggest, planner, ride)

    @app.get("/api/source")
    async def source() -> RedirectResponse:
        return RedirectResponse(source_url)

    if web_dir.is_dir():
        app.mount("/", StaticFiles(directory=web_dir, html=True))
    else:
        log.warning("the web interface is missing, only the API is served")
    return app
