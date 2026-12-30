"""Tests for reading fuel stations from places.json (FR8, FR28, FR49)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dryline.core.area import Area
from dryline.core.places import Place, Station, Town, nearest, spread
from dryline.core.routing import Point
from dryline.mappackage.manifest import MapPackageError
from dryline.mappackage.places import (
    MAX_OPENING_HOURS_LENGTH,
    MAX_STATION_NAME_LENGTH,
    read_places,
    read_towns,
    stations_of,
)

_BOX = (
    (8.50, 47.35),
    (8.60, 47.35),
    (8.60, 47.45),
    (8.50, 47.45),
    (8.50, 47.35),
)


@pytest.fixture
def sample_area() -> Area:
    return Area.from_rings([_BOX])


def test_fr28_fr49_read_stations_filters_kind_area_and_names(
    tmp_path: Path, sample_area: Area
) -> None:
    long_name = "A" * 100
    places = [
        {"kind": "fuel", "lon": 8.54, "lat": 47.38, "name": "Garage Nord", "brand": "Shell"},
        {"kind": "fuel", "lon": 8.55, "lat": 47.39, "brand": "Avia"},
        {"kind": "fuel", "lon": 8.56, "lat": 47.40, "name": "   ", "brand": "BP"},
        {"kind": "fuel", "lon": 8.57, "lat": 47.41},
        {"kind": "fuel", "lon": 8.58, "lat": 47.42, "name": long_name},
        # Outside area -> skipped
        {"kind": "fuel", "lon": 8.70, "lat": 47.40, "name": "Abroad Fuel"},
        # Only reachable from the motorway -> skipped
        {"kind": "fuel", "lon": 8.54, "lat": 47.37, "name": "Raststätte", "motorway": True},
        # Non-fuel kinds -> skipped
        {"kind": "services", "lon": 8.54, "lat": 47.38, "name": "Raststätte"},
        {"kind": "rest_area", "lon": 8.54, "lat": 47.38, "name": "Aussicht"},
        {"kind": "picnic_site", "lon": 8.54, "lat": 47.38, "name": "Waldrast"},
    ]
    (tmp_path / "places.json").write_text(json.dumps(places), encoding="utf-8")

    stations = stations_of(read_places(tmp_path, sample_area))
    assert stations == (
        Station(name="Garage Nord", point=Point(lon=8.54, lat=47.38)),
        Station(name="Avia", point=Point(lon=8.55, lat=47.39)),
        Station(name="BP", point=Point(lon=8.56, lat=47.40)),
        Station(name="Fuel station", point=Point(lon=8.57, lat=47.41)),
        Station(name="A" * MAX_STATION_NAME_LENGTH, point=Point(lon=8.58, lat=47.42)),
    )


def test_fr2_towns_are_read_for_the_names_of_loops(tmp_path: Path, sample_area: Area) -> None:
    places = [
        {"kind": "village", "lon": 8.54, "lat": 47.38, "name": "Dorf"},
        {"kind": "city", "lon": 8.55, "lat": 47.39, "name": "Stadt"},
        {"kind": "fuel", "lon": 8.54, "lat": 47.38, "name": "Garage Nord"},
    ]
    (tmp_path / "places.json").write_text(json.dumps(places), encoding="utf-8")
    assert read_towns(tmp_path) == (
        Town("Dorf", Point(8.54, 47.38), 0),
        Town("Stadt", Point(8.55, 47.39), 2),
    )
    assert len(read_places(tmp_path, sample_area)) == 1


def test_fr4_the_nearest_town_of_any_size_names_a_place() -> None:
    towns = [
        Town("City", Point(8.54, 47.38), 2),
        Town("Village", Point(8.72, 47.35), 0),
    ]
    assert nearest(towns, Point(8.70, 47.35)) == "Village"
    # A degree to the east is shorter than one to the north.
    sides = [Town("North", Point(8.70, 47.39), 0), Town("East", Point(8.75, 47.35), 0)]
    assert nearest(sides, Point(8.70, 47.35)) == "East"
    assert nearest([], Point(8.7, 47.35)) == ""


def test_fr28_read_stations_accepts_empty_list(tmp_path: Path, sample_area: Area) -> None:
    (tmp_path / "places.json").write_text("[]", encoding="utf-8")
    assert stations_of(read_places(tmp_path, sample_area)) == ()


@pytest.mark.parametrize(
    "payload",
    [
        "not json",
        "{}",
        "[123]",
        json.dumps([{"lon": 8.54, "lat": 47.38}]),
        json.dumps([{"kind": 1, "lon": 8.54, "lat": 47.38}]),
        json.dumps([{"kind": "fuel", "lon": True, "lat": 47.38}]),
        json.dumps([{"kind": "fuel", "lon": "8.54", "lat": 47.38}]),
        json.dumps([{"kind": "fuel", "lon": 8.54}]),
        json.dumps([{"kind": "fuel", "lon": 8.54, "lat": 47.38, "name": 42}]),
        json.dumps([{"kind": "fuel", "lon": 8.54, "lat": 47.38, "brand": ["Shell"]}]),
        '[{"kind":"fuel","lon":NaN,"lat":47.38}]',
        '[{"kind":"fuel","lon":8.54,"lat":Infinity}]',
    ],
)
def test_fr28_read_stations_rejects_broken_files(
    tmp_path: Path, sample_area: Area, payload: str
) -> None:
    (tmp_path / "places.json").write_text(payload, encoding="utf-8")
    with pytest.raises(MapPackageError, match=r"places\.json"):
        stations_of(read_places(tmp_path, sample_area))


def test_fr28_read_stations_rejects_missing_file(tmp_path: Path, sample_area: Area) -> None:
    with pytest.raises(MapPackageError, match=r"places\.json"):
        stations_of(read_places(tmp_path, sample_area))


def test_fr2_spread_takes_one_station_of_each_square() -> None:
    close = [Station(str(i), Point(8.501 + i / 1000, 47.001)) for i in range(5)]
    far = Station("far", Point(9.0, 47.5))
    assert spread([*close, far], 8) == (close[0].point, far.point)


def test_fr8_fr49_read_places_loads_all_kinds_and_opening_hours(
    tmp_path: Path, sample_area: Area
) -> None:
    long_hours = "Mo-Fr 08:00-18:00; " * 20
    places = [
        {
            "kind": "fuel",
            "lon": 8.54,
            "lat": 47.38,
            "name": "Shell",
            "opening_hours": "24/7",
        },
        {"kind": "services", "lon": 8.55, "lat": 47.39, "opening_hours": "   "},
        {"kind": "rest_area", "lon": 8.56, "lat": 47.40, "name": "Aussicht"},
        {"kind": "picnic_site", "lon": 8.57, "lat": 47.41, "opening_hours": long_hours},
        # Unknown kind and outside area are skipped
        {"kind": "bench", "lon": 8.54, "lat": 47.38, "name": "Bench"},
        {"kind": "fuel", "lon": 8.70, "lat": 47.40, "name": "Abroad"},
    ]
    (tmp_path / "places.json").write_text(json.dumps(places), encoding="utf-8")

    assert read_places(tmp_path, sample_area) == (
        Place("fuel", "Shell", Point(8.54, 47.38), "24/7"),
        Place("services", "Services", Point(8.55, 47.39), None),
        Place("rest_area", "Aussicht", Point(8.56, 47.40), None),
        Place(
            "picnic_site",
            "Picnic site",
            Point(8.57, 47.41),
            long_hours.strip()[:MAX_OPENING_HOURS_LENGTH],
        ),
    )


def test_fr8_read_places_rejects_non_string_opening_hours(
    tmp_path: Path, sample_area: Area
) -> None:
    payload = [{"kind": "fuel", "lon": 8.54, "lat": 47.38, "opening_hours": 24}]
    (tmp_path / "places.json").write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(MapPackageError, match=r"places\.json"):
        read_places(tmp_path, sample_area)
