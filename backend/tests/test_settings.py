from pathlib import Path

import pytest

from dryline.settings import Settings, SettingsError


def test_c6_defaults_work_without_any_variable() -> None:
    settings = Settings.from_env({})
    assert settings.port == 8000
    assert settings.map_package_url is None
    assert settings.show_drafts is False
    assert settings.weather_calls_per_day == 9000
    assert settings.requests_per_minute == 60
    assert settings.trusted_proxies == ()
    assert settings.radar is True
    assert settings.rain_forecast is True
    assert settings.mcp_calls_per_hour == 0  # QR25


def test_c6_settings_come_from_the_environment() -> None:
    settings = Settings.from_env(
        {
            "PORT": "9000",
            "DATA_DIR": "/data",
            "MAP_PACKAGE_URL": "https://example.org/manifest.json",
            "WEATHER_CALLS_PER_DAY": "0",
            "TRUSTED_PROXIES": "10.0.0.1, 172.16.0.0/12",
            "FEDRO_TOKEN": "secret",
            "RADAR": "false",
            "RAIN_FORECAST": "false",
            "MCP_CALLS_PER_HOUR": "60",
            "PUBLIC_URL": "https://dryline.example",
        }
    )
    assert settings.port == 9000
    assert settings.data_dir == Path("/data")
    assert settings.map_package_url == "https://example.org/manifest.json"
    assert settings.weather_calls_per_day == 0
    assert [str(one) for one in settings.trusted_proxies] == ["10.0.0.1/32", "172.16.0.0/12"]
    assert settings.fedro_token == "secret"
    assert "secret" not in repr(settings)
    assert settings.radar is False
    assert settings.rain_forecast is False
    assert settings.mcp_calls_per_hour == 60
    assert settings.public_url == "https://dryline.example"


@pytest.mark.parametrize(
    "env",
    [
        {"PORT": "http"},
        {"PORT": "0"},
        {"PORT": "70000"},
        {"MAP_PACKAGE_URL": "file:///x"},
        {"MAP_PACKAGE_URL": "http://user@example.org/manifest.json"},
        {"CONTENT_REPOSITORY": "ssh://example.org/x"},
        {"CONTENT_REPOSITORY": "https://[x"},
        {"CONTENT_BRANCH": "--x", "CONTENT_REPOSITORY": "https://example.org/x"},
        {"SHOW_DRAFTS": "maybe"},
        {"SOURCE_URL": "javascript:x"},
        {"WEATHER_CALLS_PER_DAY": "-1"},
        {"WEATHER_CALLS_PER_DAY": "10001"},
        {"WEATHER_CALLS_PER_DAY": "many"},
        {"REQUESTS_PER_MINUTE": "-1"},
        {"TRUSTED_PROXIES": "proxy"},
        {"LEGAL_NOTICE_URL": "javascript:x"},
        {"PRIVACY_NOTICE_URL": "javascript:x"},
        {"RADAR": "maybe"},
        {"RAIN_FORECAST": "maybe"},
        {"MCP_CALLS_PER_HOUR": "60"},
        {"MCP_CALLS_PER_HOUR": "-1", "PUBLIC_URL": "https://x.example"},
        {"PUBLIC_URL": "x.example"},
        {"PUBLIC_URL": 'https://x.example"'},
        {"PUBLIC_URL": "https://x.example<b>"},
        {"PUBLIC_URL": "https://x.example/rides"},
        {"PUBLIC_URL": "https://x.example/?a=b"},
        {"PUBLIC_URL": "https://x.example#a"},
    ],
)
def test_c6_wrong_settings_name_the_variable(env: dict[str, str]) -> None:
    with pytest.raises(SettingsError, match=next(iter(env))):
        Settings.from_env(env)


def test_qr20_a_password_in_the_map_package_address_is_refused_and_not_shown() -> None:
    with pytest.raises(SettingsError) as error:
        Settings.from_env({"MAP_PACKAGE_URL": "https://user:s3cret@example.org/manifest.json"})
    assert "MAP_PACKAGE_URL" in str(error.value)
    assert "s3cret" not in str(error.value)
    plain = "https://example.org/a@b/manifest.json?to=me@example.org"
    assert Settings.from_env({"MAP_PACKAGE_URL": plain}).map_package_url == plain
