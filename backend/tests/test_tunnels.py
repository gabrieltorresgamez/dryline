"""Heights of the road in tunnels (FR13, FR18)."""

import json
from pathlib import Path

import osmium
import pytest

from dryline.adapters.heights import HeightReader
from dryline.mappackage.manifest import MapPackageError
from dryline.mappackage.tunnelbuild import build_tunnels
from dryline.mappackage.tunnels import TUNNELS_NAME, read_tunnels


def ground(lon: float, _lat: float) -> float | None:
    """A mountain from 8.0 to 8.4, with 1000 m to the west and 1400 m to the east."""
    if lon >= 9:
        return None  # Abroad
    return 1000.0 if lon <= 8.0 else 1400.0 if lon >= 8.4 else 2500.0


def a_map(path: Path, ways: list[tuple[list[int], dict[str, str]]]) -> Path:
    """Node 80 is at 8.0, node 81 at 8.1, and so on. From 1000 on, 1 km further north."""
    with osmium.SimpleWriter(str(path)) as writer:
        for i in sorted({node for nodes, _ in ways for node in nodes}):
            north = 0.01 if i >= 1000 else 0.0
            writer.add_node(osmium.osm.mutable.Node(id=i, location=((i % 1000) / 10, 46.8 + north)))
        for i, (nodes, tags) in enumerate(ways):
            writer.add_way(osmium.osm.mutable.Way(id=i + 1, nodes=nodes, tags=tags))
    return path


ROAD = {"highway": "primary"}
TUNNEL = {"highway": "primary", "tunnel": "yes"}


def built(folder: Path, ways: list[tuple[list[int], dict[str, str]]]) -> dict[float, float]:
    out = folder / TUNNELS_NAME
    build_tunnels(a_map(folder / "map.osm.pbf", ways), ground, out)
    return {
        lon if lat == 46.8 else -lon: height for lon, lat, height in json.loads(out.read_text())
    }


def test_fr18_a_tunnel_has_an_even_slope_between_its_ends(tmp_path: Path) -> None:
    ways = [
        ([79, 80], ROAD),
        ([80, 81], TUNNEL),  # Often a tunnel consists of several parts.
        ([81, 83, 84], TUNNEL),  # The points aren't evenly spaced.
        ([84, 85], ROAD),
    ]
    assert built(tmp_path, ways) == {8.1: 1100, 8.3: 1300}


def test_fr18_what_joins_or_crosses_inside_the_mountain_is_not_an_end(tmp_path: Path) -> None:
    ways = [
        ([79, 80], ROAD),
        ([80, 81, 82, 83, 84], TUNNEL),
        ([84, 85], ROAD),
        ([82, 1082], {"highway": "service"}),  # A way for emergencies, not marked as a tunnel
        ([83, 1083], {"highway": "footway"}),
        ([1081, 1084], ROAD),  # Above, without a common point
        ([1082, 1083], {"highway": "primary", "tunnel": "avalanche_protector"}),  # Outside
    ]
    assert built(tmp_path, ways) == {8.1: 1100, 8.2: 1200, 8.3: 1300}


def test_fr18_tunnels_that_meet_underground_or_end_abroad(tmp_path: Path) -> None:
    ways = [
        ([79, 80], ROAD),
        ([80, 82, 84], TUNNEL),
        ([84, 85], ROAD),
        ([82, 1082], TUNNEL),  # Nothing known at its other end
        ([1080, 1079], ROAD),
        ([1080, 1081, 1090], TUNNEL),
        ([1090, 1091], ROAD),  # Abroad, where the height isn't known
        ([1070, 1071, 1072], TUNNEL),  # No end at all
    ]
    assert built(tmp_path, ways) == {8.2: 1200, -8.2: 1200, -8.1: 1000, -9.0: 1000}


def test_fr13_the_road_in_a_tunnel_has_its_own_height(tmp_path: Path) -> None:
    (tmp_path / TUNNELS_NAME).write_text("[[7.439584,46.951083,512]]")
    grid = tmp_path / "heights.bin"
    grid.write_bytes((900).to_bytes(2, "little") * 9)
    with HeightReader(
        grid,
        columns=3,
        rows=3,
        west=599700.0,
        south=199700.0,
        cell=200.0,
        tunnels=read_tunnels(tmp_path),
    ) as reader:
        assert reader.height(7.439584, 46.951083) == 512
        for noise in (-0.000002, 0.000002):  # From the routing engine
            assert reader.height(7.439584 + noise, 46.951083 + noise) == 512
        assert reader.height(7.439610, 46.951083) == 900  # A road above, two metres beside


@pytest.mark.parametrize(
    "text",
    [
        *("", "{", "{}", "3", "[1]", "[[8,47]]"),
        *('[["a",47,1]]', '[[8,47,"1"]]', "[[8,47,true]]", "[[8,47,NaN],[8,47,500]]"),
    ],
)
def test_qr20_wrong_tunnel_heights_are_refused(tmp_path: Path, text: str) -> None:
    (tmp_path / TUNNELS_NAME).write_text(text)
    with pytest.raises(MapPackageError):
        read_tunnels(tmp_path)
