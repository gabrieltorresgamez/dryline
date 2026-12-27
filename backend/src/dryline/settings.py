"""Settings from environment variables (C6). Each feature adds its own here."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from ipaddress import ip_network
from pathlib import Path

from dryline.content.files import ContentError
from dryline.content.git import check_branch, check_repository
from dryline.limits import Network

DEFAULT_SOURCE_URL = "https://github.com/gabrieltorresgamez/dryline"


class SettingsError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Settings:
    port: int
    data_dir: Path
    web_dir: Path
    map_package_url: str | None
    content_dir: Path
    content_repository: str | None
    content_branch: str
    show_drafts: bool
    source_url: str
    weather_calls_per_day: int
    fedro_token: str | None = field(repr=False)
    legal_url: str | None
    privacy_url: str | None
    requests_per_minute: int
    trusted_proxies: tuple[Network, ...]
    radar: bool
    rain_forecast: bool
    mcp_calls_per_hour: int
    public_url: str

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Settings":
        port = env.get("PORT") or "8000"
        if not port.isdecimal() or not 0 < int(port) < 65536:
            raise SettingsError("PORT must be a number from 1 to 65535")
        url = env.get("MAP_PACKAGE_URL") or None
        source_url = env.get("SOURCE_URL") or DEFAULT_SOURCE_URL
        legal_url = env.get("LEGAL_NOTICE_URL") or None
        privacy_url = env.get("PRIVACY_NOTICE_URL") or None
        public_url = env.get("PUBLIC_URL") or ""
        for name, address in (
            ("PUBLIC_URL", public_url),
            ("MAP_PACKAGE_URL", url),
            ("SOURCE_URL", source_url),
            ("LEGAL_NOTICE_URL", legal_url),
            ("PRIVACY_NOTICE_URL", privacy_url),
        ):
            if address and not address.startswith(("https://", "http://")):
                raise SettingsError(f"{name} must start with https:// or http://")
        if url and re.match(r"https?://[^/?#]*@", url):
            # Errors about the download can show the address in the log.
            raise SettingsError("MAP_PACKAGE_URL can't contain a user name or password")
        if public_url and not re.fullmatch(r"https?://[^/?#@\s\"'<>&\\]+/?", public_url):
            raise SettingsError(
                "PUBLIC_URL must be without a path, such as https://dryline.example"
            )
        repository = env.get("CONTENT_REPOSITORY") or None
        branch = env.get("CONTENT_BRANCH") or "main"
        if repository:
            try:
                check_repository(repository)
            except ContentError as error:
                raise SettingsError(f"CONTENT_REPOSITORY: {error}") from None
            try:
                check_branch(branch)
            except ContentError as error:
                raise SettingsError(f"CONTENT_BRANCH: {error}") from None
        drafts = env.get("SHOW_DRAFTS") or "false"
        if drafts not in ("true", "false"):
            raise SettingsError("SHOW_DRAFTS must be true or false")
        radar = env.get("RADAR") or "true"
        if radar not in ("true", "false"):
            raise SettingsError("RADAR must be true or false")
        rain_forecast = env.get("RAIN_FORECAST") or "true"
        if rain_forecast not in ("true", "false"):
            raise SettingsError("RAIN_FORECAST must be true or false")
        weather_calls = env.get("WEATHER_CALLS_PER_DAY") or "9000"
        if not weather_calls.isdecimal() or not 0 <= int(weather_calls) <= 10000:
            raise SettingsError("WEATHER_CALLS_PER_DAY must be a number from 0 to 10000")
        requests = env.get("REQUESTS_PER_MINUTE") or "60"
        if not requests.isdecimal() or int(requests) > 100_000:
            raise SettingsError("REQUESTS_PER_MINUTE must be a number from 0 to 100000")
        mcp_calls = env.get("MCP_CALLS_PER_HOUR") or "0"
        if not mcp_calls.isdecimal() or int(mcp_calls) > 100_000:
            raise SettingsError("MCP_CALLS_PER_HOUR must be a number from 0 to 100000")
        if int(mcp_calls) and not public_url:
            raise SettingsError("MCP_CALLS_PER_HOUR needs PUBLIC_URL, for links to shared rides")
        try:
            proxies = tuple(
                ip_network(part.strip())
                for part in env.get("TRUSTED_PROXIES", "").split(",")
                if part.strip()
            )
        except ValueError:
            raise SettingsError(
                "TRUSTED_PROXIES must be IP addresses or networks such as 10.0.0.0/8, with commas"
            ) from None
        return cls(
            port=int(port),
            data_dir=Path(env.get("DATA_DIR") or "data"),
            web_dir=Path(env.get("WEB_DIR") or "../frontend/dist"),
            map_package_url=url,
            content_dir=Path(env.get("CONTENT_DIR") or "../content"),
            content_repository=repository,
            content_branch=branch,
            show_drafts=drafts == "true",
            source_url=source_url,
            weather_calls_per_day=int(weather_calls),
            fedro_token=env.get("FEDRO_TOKEN", "").strip() or None,
            legal_url=legal_url,
            privacy_url=privacy_url,
            requests_per_minute=int(requests),
            trusted_proxies=proxies,
            radar=radar == "true",
            rain_forecast=rain_forecast == "true",
            mcp_calls_per_hour=int(mcp_calls),
            public_url=public_url,
        )
