"""Settings from environment variables (C6). Each feature adds its own here."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


class SettingsError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Settings:
    port: int
    data_dir: Path
    web_dir: Path
    map_package_url: str | None

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Settings":
        port = env.get("PORT") or "8000"
        if not port.isdecimal() or not 0 < int(port) < 65536:
            raise SettingsError("PORT must be a number from 1 to 65535")
        url = env.get("MAP_PACKAGE_URL") or None
        if url and not url.startswith(("https://", "http://")):
            raise SettingsError("MAP_PACKAGE_URL must start with https:// or http://")
        return cls(
            port=int(port),
            data_dir=Path(env.get("DATA_DIR") or "data"),
            web_dir=Path(env.get("WEB_DIR") or "../frontend/dist"),
            map_package_url=url,
        )
