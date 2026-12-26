"""The HTTP entrance to the planning core."""

import asyncio
import logging
import threading
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from dryline.core.routing import NoRouteError, Point, Router
from dryline.mappackage.manifest import MapPackageError

log = logging.getLogger(__name__)

RETRY_SECONDS = 60.0
MAX_RETRY_SECONDS = 3600.0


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


def create_app(
    web_dir: Path, load_router: Callable[[], Router], retry_seconds: float = RETRY_SECONDS
) -> FastAPI:
    """Answers at once, and loads the map data in the background, which can take minutes."""
    router: Router | None = None
    stop = threading.Event()
    # Routes get their own three threads. On the 40 web threads, memory grew to 1.6 GB.
    pool = ThreadPoolExecutor(3, thread_name_prefix="route")

    def load() -> None:
        nonlocal router
        pause = retry_seconds
        while not stop.is_set():
            try:
                router = load_router()
                log.info("ready")
                return
            except MapPackageError as error:
                # Safe to show: it is about the package, never about a rider.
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
        if router is None:
            response.status_code = 503
        return {"ready": router is not None}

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
        if router is None:
            raise HTTPException(503, "The map data is still loading. Try again in a moment.")
        stops = [Point(stop.lon, stop.lat) for stop in request.stops]
        return await asyncio.get_running_loop().run_in_executor(pool, calculate, router, stops)

    if web_dir.is_dir():
        app.mount("/", StaticFiles(directory=web_dir, html=True))
    else:
        log.warning("the web interface is missing, only the API is served")
    return app
