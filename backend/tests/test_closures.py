from dataclasses import replace
from datetime import UTC, datetime, timedelta

from dryline.core.closures import Closure, closed_passes, closure_on, during
from dryline.core.content import Pass
from dryline.core.routing import Point

NOON = datetime(2027, 7, 3, 12, tzinfo=UTC)
H = timedelta(hours=1)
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


def test_fr21_a_ride_uses_a_closed_stretch_only_if_two_places_are_on_the_way() -> None:
    along = (Point(7.9, 47.0), Point(8.15, 47.0))
    across = (Point(8.1, 46.9), Point(8.1, 47.1))
    assert closure_on(along, [CLOSED]) == CLOSED
    assert closure_on(across, [CLOSED]) is None
