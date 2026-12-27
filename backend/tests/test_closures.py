from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from dryline.content.files import read_folder
from dryline.core.closures import (
    FEDRO,
    Closure,
    Disruption,
    DisruptionKind,
    closed_passes,
    disruptions_on,
    during,
    metres_until,
    on_the_way,
    statuses,
)
from dryline.core.content import KnownStatus, Pass, PassStatus, distance_metres
from dryline.core.routing import Point

NOON = datetime(2027, 7, 3, 12, tzinfo=UTC)
H = timedelta(hours=1)
CONTENT = Path(__file__).parents[2] / "content"
VALLEY, TOP, OTHER_VALLEY = Point(8.0, 47.0), Point(8.1, 47.0), Point(8.2, 47.0)
CLOSED = Closure((VALLEY, TOP, OTHER_VALLEY), NOON - H, NOON + H, NOON - 2 * H)
PASSES = {
    "near": Pass("near", "Near", Point(8.1, 47.005)),  # 556 m
    "far": Pass("far", "Far", Point(8.1, 47.01)),  # 1.1 km
}


def test_fr21_only_closures_during_the_ride_count() -> None:
    assert during([CLOSED], NOON, NOON + 5 * H) == (CLOSED,)
    assert during([CLOSED], NOON - 5 * H, NOON) == (CLOSED,)
    assert during([CLOSED], NOON + 2 * H, NOON + 5 * H) == ()
    assert during([CLOSED], NOON - 5 * H, NOON - 2 * H) == ()


def test_qr18_a_closure_without_an_end_stays() -> None:
    endless = replace(CLOSED, ends=None)
    assert during([endless], NOON + 9000 * H, NOON + 9001 * H) == (endless,)


def test_fr21_a_closure_closes_the_pass_it_crosses() -> None:
    assert closed_passes([CLOSED], PASSES) == {"near": CLOSED}
    only_the_top = replace(CLOSED, line=(TOP,))
    assert closed_passes([only_the_top], PASSES) == {"near": only_the_top}


def beside(one: Pass, metres: float) -> Closure:
    """A made-up closure at one place, that far north of the pass."""
    place = Point(one.point.lon, one.point.lat + metres / 111_195)
    return Closure((place,), NOON - H, NOON + H, NOON - 2 * H)


@pytest.mark.parametrize(
    ("name", "metres"),
    [
        ("aecherli", 822),
        ("col-des-pontins", 833),
        ("schallenberg", 977),
        ("weissenstein", 1007),
        ("glaubenbielen", 1452),
        ("ruppen", 819),
        ("schafmatt", 890),
    ],
)
def test_fr21_a_closure_farther_down_the_road_closes_passes_with_their_own_distance(
    name: str, metres: float
) -> None:
    passes = read_folder(CONTENT).passes
    assert name in closed_passes([beside(passes[name], metres)], passes)


def test_fr21_a_closure_on_a_motorway_near_a_pass_does_not_close_it() -> None:
    passes = read_folder(CONTENT).passes
    for name in passes.keys() - {"glaubenbielen"}:  # It has no motorway within 1.5 km.
        assert name not in closed_passes([beside(passes[name], 1300)], passes)


def test_fr21_a_ride_uses_a_closed_stretch_only_if_two_places_are_on_the_way() -> None:
    along = (Point(7.9, 47.0), Point(8.15, 47.0))
    across = (Point(8.1, 46.9), Point(8.1, 47.1))
    assert on_the_way(along, [CLOSED]) == (CLOSED, ())
    assert on_the_way(across, [CLOSED]) == (None, (CLOSED,))
    second = replace(CLOSED, updated=NOON - 9 * H)
    assert on_the_way(along, [CLOSED, second]) == (CLOSED, (second,))


def test_qr19_a_ride_that_joins_or_passes_near_a_closed_road_is_warned() -> None:
    halfway = (Point(8.1, 47.2), Point(8.15, 47.01), Point(8.2, 47.0), Point(8.3, 47.0))
    assert on_the_way(halfway, [CLOSED]) == (None, (CLOSED,))
    beside = (Point(7.9, 47.002), Point(8.3, 47.002))  # 222 m
    assert on_the_way(beside, [CLOSED]) == (None, (CLOSED,))
    far = (Point(7.9, 47.01), Point(8.3, 47.01))  # 1.1 km
    assert on_the_way(far, [CLOSED]) == (None, ())


def test_fr21_both_ends_on_other_roads_are_only_a_warning() -> None:
    """The ride touches both ends of the closed road, with a long way around between them."""
    closed = replace(CLOSED, line=(VALLEY, TOP))
    around = (VALLEY, Point(8.0, 47.3), Point(8.1, 47.3), TOP)
    assert on_the_way(around, [closed]) == (None, (closed,))
    winding = (VALLEY, Point(8.03, 47.05), Point(8.07, 46.95), TOP)
    assert on_the_way(winding, [closed]) == (closed, ())


def test_qr19_the_place_of_a_closure_on_the_ride() -> None:
    line = (Point(7.9, 47.0), Point(8.0, 47.0), TOP, Point(8.3, 47.0))
    assert metres_until(line, replace(CLOSED, line=(TOP,))) == pytest.approx(15_167, rel=0.01)


def test_fr21_closures_at_one_place_or_certain_hours_are_only_possible() -> None:
    along = (Point(7.9, 47.0), Point(8.15, 47.0))
    at_night = replace(CLOSED, is_part_time=True)
    one_place = replace(CLOSED, line=(TOP,))
    elsewhere = replace(CLOSED, line=(Point(8.1, 47.01),))
    found = on_the_way(along, [at_night, one_place, elsewhere])
    assert found == (None, (at_night, one_place))


def test_fr21_qr18_the_feed_closes_a_pass_but_never_opens_one() -> None:
    day = NOON.date()
    opened = PassStatus("open", "https://example.org", date(2027, 7, 1), date(2027, 7, 20))
    passes = {name: replace(one, status=opened) for name, one in PASSES.items()}
    assert statuses(passes, [CLOSED], day) == {
        "near": KnownStatus("closed", FEDRO, day),
        "far": KnownStatus("open", "https://example.org", date(2027, 7, 1), date(2027, 7, 20)),
    }
    assert {one.state for one in statuses(PASSES, [], day).values()} == {"unknown"}


def test_fr23_disruptions_on_the_ride_in_order_and_each_only_once() -> None:
    def works(*line: Point, kind: DisruptionKind = "works") -> Disruption:
        return Disruption(line, NOON - H, None, NOON, False, kind)

    along = (VALLEY, TOP, OTHER_VALLEY)
    beside = Point(TOP.lon, TOP.lat + 0.003)  # About 330 m away
    found = disruptions_on(
        along,
        [
            works(OTHER_VALLEY),
            works(TOP, OTHER_VALLEY),
            works(TOP),
            works(beside),
            works(TOP, beside),
            works(VALLEY, kind="jam"),
        ],
    )
    assert [(one.kind, round(metres)) for one, metres in found] == [
        ("jam", 0),
        ("works", round(distance_metres(VALLEY, TOP))),
        ("works", round(distance_metres(VALLEY, TOP) + distance_metres(TOP, OTHER_VALLEY))),
    ]
