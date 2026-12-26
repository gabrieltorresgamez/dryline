"""The HTTP entrance to the planning core."""

import logging
import threading
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from dryline.core.routing import NoRouteError, Point, Router
from dryline.mappackage.manifest import MapPackageError

log = logging.getLogger(__name__)

RETRY_SECONDS = 60.0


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

    def load() -> None:
        nonlocal router
        while not stop.is_set():
            try:
                router = load_router()
                log.info("ready")
                return
            except MapPackageError as error:
                # Safe to show: it is about the package, never about a rider.
                log.error("%s. Trying again in %s s", error, retry_seconds)
                stop.wait(retry_seconds)
            except Exception:
                log.exception("the map data can't be loaded, trying again in %s s", retry_seconds)
                stop.wait(retry_seconds)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        threading.Thread(target=load, name="load", daemon=True).start()
        yield
        stop.set()

    # The API pages of FastAPI load scripts from another server, so they stay off (QR12).
    app = FastAPI(
        title="Dryline",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/ready")
    def ready(response: Response) -> dict[str, bool]:
        if router is None:
            response.status_code = 503
        return {"ready": router is not None}

    @app.post("/api/route")
    def route(request: RouteRequest) -> RouteAnswer:
        if router is None:
            raise HTTPException(503, "The map data is still loading. Try again in a moment.")
        try:
            legs = router.route([Point(stop.lon, stop.lat) for stop in request.stops])
        except NoRouteError:
            raise HTTPException(422, "No road connects these places.") from None
        return RouteAnswer(
            legs=[
                LegAnswer(
                    metres=leg.metres,
                    seconds=leg.seconds,
                    line=[(point.lon, point.lat) for point in leg.line],
                )
                for leg in legs
            ]
        )

    if web_dir.is_dir():
        app.mount("/", StaticFiles(directory=web_dir, html=True))
    else:
        log.warning("the web interface is missing, only the API is served")
    return app
