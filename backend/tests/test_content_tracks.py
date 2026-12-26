"""Tests for track validation and the content CLI (FR32)."""

import itertools
from collections.abc import Sequence
from pathlib import Path

import pytest
from mapfixture import FIXTURE_LOOP_POINTS, build_test_map_package

from dryline.adapters.valhalla import ValhallaRouter
from dryline.content.__main__ import main as cli_main
from dryline.content.files import ContentError
from dryline.content.tracks import check_tracks
from dryline.core.content import Content, Loop, Pass, Waypoint
from dryline.core.routing import Leg, NoRouteError, Point


class _FakeRouter:
    def __init__(self, *, fail_on: Point | None = None, offset_lat: float = 0.0) -> None:
        self.calls: list[list[Point]] = []
        self._fail_on = fail_on
        self._offset_lat = offset_lat

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        self.calls.append(list(stops))
        if self._fail_on and self._fail_on in stops:
            raise NoRouteError("no road")
        legs: list[Leg] = []
        for start, end in itertools.pairwise(stops):
            legs.append(
                Leg(
                    metres=1000.0,
                    seconds=60.0,
                    line=(
                        Point(lon=start.lon, lat=start.lat + self._offset_lat),
                        Point(lon=end.lon, lat=end.lat + self._offset_lat),
                    ),
                )
            )
        return tuple(legs)


def _sample_content() -> Content:
    p_a = Point(lon=8.5300, lat=47.3750)
    p_b = Point(lon=8.5450, lat=47.3750)
    p_c = Point(lon=8.5450, lat=47.3850)
    mid_ab = Point(lon=8.5375, lat=47.3750)  # On the segment between A and B.
    return Content(
        passes={"mid-pass": Pass(id="mid-pass", name="Mid Pass", point=mid_ab)},
        loops={
            "loop-1": Loop(
                id="loop-1",
                name="Loop 1",
                description="Test loop.",
                draft=True,
                passes=("mid-pass",),
                waypoints=(
                    Waypoint(name="A", point=p_a),
                    Waypoint(name="B", point=p_b),
                    Waypoint(name="C", point=p_c),
                ),
            )
        },
    )


def test_fr32_check_tracks_closes_loop_and_accepts_pass_within_300m() -> None:
    content = _sample_content()
    router = _FakeRouter()
    check_tracks(content, router)

    assert len(router.calls) == 1
    stops = router.calls[0]
    assert len(stops) == 4
    assert stops[0] == stops[-1]


def test_fr32_check_tracks_rejects_pass_farther_than_300m() -> None:
    content = _sample_content()
    # 0.005 deg lat is ~555 m > 300 m.
    router = _FakeRouter(offset_lat=0.005)
    with pytest.raises(ContentError) as exc_info:
        check_tracks(content, router)
    msg = str(exc_info.value)
    assert "loop-1" in msg
    assert "mid-pass" in msg


def test_fr32_check_tracks_names_all_bad_loops() -> None:
    p0 = Point(lon=8.5300, lat=47.3750)
    p1 = Point(lon=8.5450, lat=47.3750)
    p2 = Point(lon=8.5450, lat=47.3850)
    far = Point(lon=8.6000, lat=47.4500)

    class _MixedRouter:
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            if stops[0] == far:
                raise NoRouteError("no road")
            return (Leg(metres=100.0, seconds=10.0, line=(p0, p1)),)

    content = Content(
        passes={"far-pass": Pass(id="far-pass", name="Far", point=far)},
        loops={
            "bad-route": Loop(
                id="bad-route",
                name="Bad Route",
                description="Fails routing.",
                draft=True,
                passes=("far-pass",),
                waypoints=(
                    Waypoint(name="F", point=far),
                    Waypoint(name="B", point=p1),
                    Waypoint(name="C", point=p2),
                ),
            ),
            "misses-pass": Loop(
                id="misses-pass",
                name="Misses Pass",
                description="Too far from pass.",
                draft=True,
                passes=("far-pass",),
                waypoints=(
                    Waypoint(name="A", point=p0),
                    Waypoint(name="B", point=p1),
                    Waypoint(name="C", point=p2),
                ),
            ),
        },
    )
    with pytest.raises(ContentError) as exc_info:
        check_tracks(content, _MixedRouter())
    msg = str(exc_info.value)
    assert "bad-route" in msg
    assert "misses-pass" in msg


@pytest.fixture(scope="module")
def fixture_tiles(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pkg = build_test_map_package(tmp_path_factory.mktemp("content_tracks_map"))
    return pkg / "tiles.tar"


def test_fr32_check_tracks_with_real_valhalla_on_tiny_map(fixture_tiles: Path) -> None:
    router = ValhallaRouter(fixture_tiles)
    pts = [Point(lon=lon, lat=lat) for lon, lat in FIXTURE_LOOP_POINTS]
    on_road_pass = Pass(id="south-mid", name="South Mid", point=Point(lon=8.5375, lat=47.3750))
    off_road_pass = Pass(id="far-away", name="Far Away", point=Point(lon=8.5600, lat=47.3900))
    loop = Loop(
        id="tiny-loop",
        name="Tiny Loop",
        description="On the fixture map.",
        draft=True,
        passes=("south-mid",),
        waypoints=(
            Waypoint(name="SW", point=pts[0]),
            Waypoint(name="SE", point=pts[1]),
            Waypoint(name="NE", point=pts[2]),
            Waypoint(name="NW", point=pts[3]),
        ),
    )
    check_tracks(Content(loops={"tiny-loop": loop}, passes={"south-mid": on_road_pass}), router)

    bad_loop = Loop(
        id="tiny-miss",
        name="Tiny Miss",
        description="Names a pass off the track.",
        draft=True,
        passes=("far-away",),
        waypoints=loop.waypoints,
    )
    with pytest.raises(ContentError) as exc_info:
        check_tracks(
            Content(loops={"tiny-miss": bad_loop}, passes={"far-away": off_road_pass}), router
        )
    assert "tiny-miss" in str(exc_info.value)


def test_fr32_cli_checks_folder_and_optional_tiles(
    tmp_path: Path, fixture_tiles: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "content"
    (folder / "passes").mkdir(parents=True)
    (folder / "loops").mkdir()
    (folder / "passes" / "south-mid.toml").write_text(
        'name = "South Mid"\nlon = 8.5375\nlat = 47.3750\n', encoding="utf-8"
    )
    (folder / "loops" / "tiny-loop.toml").write_text(
        'name = "Tiny Loop"\ndescription = "Test."\ndraft = true\npasses = ["south-mid"]\n'
        '[[waypoints]]\nname = "SW"\nlon = 8.5300\nlat = 47.3750\n'
        '[[waypoints]]\nname = "SE"\nlon = 8.5450\nlat = 47.3750\n'
        '[[waypoints]]\nname = "NE"\nlon = 8.5450\nlat = 47.3850\n',
        encoding="utf-8",
    )

    assert cli_main([str(folder)]) == 0
    assert cli_main([str(folder), "--tiles", str(fixture_tiles)]) == 0

    # Break a file and verify exit 1 and error output.
    (folder / "passes" / "bad.toml").write_text('name = ""\nlon = 8.5\nlat = 47.0\n')
    assert cli_main([str(folder)]) == 1
    captured = capsys.readouterr()
    assert "passes/bad.toml" in (captured.out + captured.err)
