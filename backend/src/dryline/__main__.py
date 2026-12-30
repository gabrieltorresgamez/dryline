"""Starts the app: python -m dryline"""

import os
import signal
import sys
import threading

import uvicorn

from dryline.adapters.fedro import FedroClosures
from dryline.adapters.heights import HeightReader
from dryline.adapters.open_meteo import OpenMeteo
from dryline.adapters.processes import ProcessGenerator
from dryline.adapters.radar import RadarSource, RainRadar
from dryline.adapters.rain import RainForecast, RainSource
from dryline.adapters.valhalla import ValhallaRouter
from dryline.content import ContentSource, check_tracks
from dryline.core.closures import Closures, NoClosures
from dryline.logs import set_up_logs
from dryline.mappackage.border import read_border
from dryline.mappackage.load import ensure_package
from dryline.mappackage.places import read_places, read_towns, stations_of
from dryline.memory import give_back
from dryline.planner import Planner
from dryline.settings import Settings, SettingsError
from dryline.web import GENERATED_AT_ONCE, create_app


def main() -> None:
    try:
        settings = Settings.from_env(os.environ)
    except SettingsError as error:
        sys.exit(f"Dryline can't start: {error}")
    set_up_logs()
    give_back()

    forecasts = OpenMeteo(settings.weather_calls_per_day)
    if settings.weather_calls_per_day:
        threading.Thread(target=forecasts.run, args=(threading.Event(),), daemon=True).start()
    closures: Closures = NoClosures()
    if settings.fedro_token:
        feed = closures = FedroClosures(settings.fedro_token)
        threading.Thread(target=feed.run, args=(threading.Event(),), daemon=True).start()
    radar: RadarSource | None = None
    if settings.radar:
        radar_feed = radar = RainRadar()
        threading.Thread(target=radar_feed.run, args=(threading.Event(),), daemon=True).start()
    rain: RainSource | None = None
    if settings.rain_forecast:
        rain_feed = rain = RainForecast()
        threading.Thread(target=rain_feed.run, args=(threading.Event(),), daemon=True).start()

    def load_planner() -> Planner:
        package = ensure_package(settings.data_dir, settings.map_package_url)
        router = ValhallaRouter(package / "tiles.tar")
        heights = HeightReader.from_package(package)
        content = ContentSource(
            settings.content_dir,
            settings.data_dir / "content",
            settings.content_repository,
            settings.content_branch,
            lambda content: check_tracks(content, router),
        )
        area = read_border(package)
        places = read_places(package, area)
        generator = ProcessGenerator(package, GENERATED_AT_ONCE, settings.data_dir / "ways")
        try:
            return Planner(
                router,
                area,
                content,
                forecasts,
                lambda point: heights.height(point.lon, point.lat),
                closures,
                stations_of(places),
                places=places,
                show_drafts=settings.show_drafts,
                generator=generator,
                horizon=lambda asked: heights.horizon(
                    [(point.lon, point.lat, direction) for point, direction in asked]
                ),
                grid=heights.packed(),
                towns=read_towns(package),
                calculate_ahead=generator.calculate_ahead,
            )
        except Exception:
            generator.close()  # The next try starts new ones.
            raise

    # The server repeats the signal once it has stopped. This way Python ends its helpers too.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())
    uvicorn.run(
        create_app(
            settings.web_dir,
            load_planner,
            source_url=settings.source_url,
            legal_url=settings.legal_url,
            privacy_url=settings.privacy_url,
            requests_per_minute=settings.requests_per_minute,
            trusted_proxies=settings.trusted_proxies,
            radar=radar,
            rain=rain,
            mcp_calls_per_hour=settings.mcp_calls_per_hour,
            public_url=settings.public_url,
        ),
        host="0.0.0.0",
        port=settings.port,
        log_config=None,
        access_log=False,  # It would contain IP addresses (QR11).
        proxy_headers=False,
        server_header=False,
        ws="none",
        timeout_graceful_shutdown=5,  # Docker kills after 10 s.
    )


if __name__ == "__main__":
    main()
