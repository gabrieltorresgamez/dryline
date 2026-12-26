from pathlib import Path

import pytest

from dryline.settings import Settings, SettingsError


def test_c6_defaults_work_without_any_variable() -> None:
    settings = Settings.from_env({})
    assert settings.port == 8000
    assert settings.map_package_url is None
    assert settings.show_drafts is False
    assert settings.weather_calls_per_day == 9000


def test_c6_settings_come_from_the_environment() -> None:
    settings = Settings.from_env(
        {
            "PORT": "9000",
            "DATA_DIR": "/data",
            "MAP_PACKAGE_URL": "https://example.org/manifest.json",
            "WEATHER_CALLS_PER_DAY": "0",
        }
    )
    assert settings.port == 9000
    assert settings.data_dir == Path("/data")
    assert settings.map_package_url == "https://example.org/manifest.json"
    assert settings.weather_calls_per_day == 0


@pytest.mark.parametrize(
    "env",
    [
        {"PORT": "http"},
        {"PORT": "0"},
        {"PORT": "70000"},
        {"MAP_PACKAGE_URL": "file:///x"},
        {"CONTENT_REPOSITORY": "ssh://example.org/x"},
        {"CONTENT_REPOSITORY": "https://[x"},
        {"CONTENT_BRANCH": "--x", "CONTENT_REPOSITORY": "https://example.org/x"},
        {"SHOW_DRAFTS": "maybe"},
        {"SOURCE_URL": "javascript:x"},
        {"WEATHER_CALLS_PER_DAY": "-1"},
        {"WEATHER_CALLS_PER_DAY": "10001"},
        {"WEATHER_CALLS_PER_DAY": "many"},
    ],
)
def test_c6_wrong_settings_name_the_variable(env: dict[str, str]) -> None:
    with pytest.raises(SettingsError, match=next(iter(env))):
        Settings.from_env(env)
