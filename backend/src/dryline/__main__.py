"""Starts the app: python -m dryline"""

import os
import sys

import uvicorn

from dryline.adapters.valhalla import ValhallaRouter
from dryline.logs import set_up_logs
from dryline.mappackage.load import ensure_package
from dryline.settings import Settings, SettingsError
from dryline.web import create_app


def main() -> None:
    try:
        settings = Settings.from_env(os.environ)
    except SettingsError as error:
        sys.exit(f"Dryline can't start: {error}")
    set_up_logs()

    def load_router() -> ValhallaRouter:
        package = ensure_package(settings.data_dir, settings.map_package_url)
        return ValhallaRouter(package / "tiles.tar")

    uvicorn.run(
        create_app(settings.web_dir, load_router),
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
