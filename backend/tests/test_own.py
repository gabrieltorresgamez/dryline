"""Rides from the rider's own stops, and from GPX files (FR4, FR21, FR25)."""

import math
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import pairwise

import pytest

from dryline.core.closures import Closure
from dryline.core.content import Pass, PassStatus, distance_metres
from dryline.core.near import Nearby
from dryline.core.own import MAX_STOPS, MOST_ROUTES, OwnRide, follow, own_ride
from dryline.core.planning import ClosedPlace
from dryline.core.routing import Leg, NoRouteError, Point, TooLongError

NOON = datetime(2027, 7, 3, 12, tzinfo=UTC)
A, B, TOP = Point(8.0, 47.0), Point(8.2, 47.0), Point(8.1, 47.0)
NORTH, SOUTH = Point(8.1, 47.1), Point(8.1, 46.9)


class Roads:
    """Straight roads, and a way around in the north if the straight one is to be avoided."""

    def __init__(self, has_way_around: bool = True) -> None:
        self.has_way_around = has_way_around

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        if avoid and not self.has_way_around:
            raise NoRouteError
        lines = [(a, NORTH, b) if avoid else (a, TOP, b) for a, b in pairwise(stops)]
        return tuple(Leg(1000.0, 3600.0, line) for line in lines)


CLOSED = Closure((TOP, Point(8.15, 47.0)), NOON - timedelta(days=1), None, NOON)
RIDE = OwnRide((A, B), NOON.date(), NOON, NOON)


def a_pass(state: str | None) -> dict[str, Pass]:
    status = PassStatus("closed", "https://x.ch", NOON.date()) if state else None
    return {"top": Pass("top", "Top", TOP, status)}


def test_fr4_the_ride_uses_the_stops_and_names_its_passes() -> None:
    found, known = own_ride(RIDE, a_pass(None), [], Roads())
    assert (found.passes, known["top"].state) == (("top",), "unknown")
    assert found.riding == timedelta(hours=1)
    assert found.stops == ()


def test_fr21_the_ride_goes_around_a_closed_pass_or_road() -> None:
    for passes, closures in ((a_pass("closed"), []), ({}, [CLOSED])):
        found, _ = own_ride(RIDE, passes, closures, Roads())
        assert NORTH in found.legs[0].line
        assert (found.passes, found.closed_road) == ((), None)


@pytest.mark.parametrize("has_way_around", [True, False])
def test_fr20_qr18_what_is_closed_on_the_planned_way_is_named(has_way_around: bool) -> None:
    """The rider's navigation still leads there, whatever way this ride takes."""
    router = Roads(has_way_around)

    def closed(
        passes: dict[str, Pass], closures: list[Closure], *planned: Point
    ) -> ClosedPlace | None:
        ride = replace(RIDE, planned=planned)
        return own_ride(ride, passes, closures, router)[0].closed_on_plan

    top = closed(a_pass("closed"), [CLOSED], A, B)
    assert top
    assert (top.name, round(top.metres, -2)) == ("Top", 7600)
    road = closed({}, [CLOSED], A, B)
    assert road
    assert (road.name, round(road.metres, -2)) == (None, 7600)
    assert closed(a_pass(None), [], A, B) is None  # Unknown isn't closed.
    assert closed(a_pass("closed"), [CLOSED]) is None  # Nobody asked.
    # The plan already goes around it, also right past one end of the closed road.
    assert closed(a_pass("closed"), [CLOSED], A, NORTH, B) is None
    assert closed({}, [CLOSED], A, NORTH, CLOSED.line[1], B) is None
    evening = replace(CLOSED, starts=NOON + timedelta(hours=9))
    assert closed({}, [evening], A, B) is None


def test_fr20_the_first_closed_place_counts_also_on_a_road_ridden_twice() -> None:
    def first(passes: dict[str, Pass], closures: list[Closure], *planned: Point) -> ClosedPlace:
        found = own_ride(replace(RIDE, planned=planned), passes, closures, Roads())[0]
        assert found.closed_on_plan
        return found.closed_on_plan

    # On the way back, the line is a little closer to the places.
    aside = [replace_lat(one, 47.0002) for one in (A, B)]
    for passes, closures in ((a_pass("closed"), []), ({}, [CLOSED])):
        assert round(first(passes, closures, *aside, B, A).metres, -2) == 7600
    # A closed road before the closed pass, and one after it that the feed reports first
    before, after = (
        Closure((Point(a, 47.0), Point(a + 0.02, 47.0)), CLOSED.starts, None, NOON)
        for a in (8.03, 8.15)
    )
    road = first(a_pass("closed"), [after, before], A, B)
    assert (road.name, round(road.metres, -2)) == (None, 2300)
    assert first(a_pass("closed"), [after], A, B).name == "Top"
    # The road over the pass begins before it, but the name says more.
    over = Closure((Point(8.09, 47.0), Point(8.11, 47.0)), CLOSED.starts, None, NOON)
    assert first(a_pass("closed"), [over], A, B).name == "Top"


def replace_lat(point: Point, lat: float) -> Point:
    return Point(point.lon, lat)


def test_fr20_qr18_a_rider_off_the_route_still_hears_of_a_closure_on_it() -> None:
    aside = replace(RIDE, stops=(SOUTH, B), planned=(A, B))

    class Straight(Roads):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            return tuple(Leg(1000.0, 3600.0, pair) for pair in pairwise(stops))

    found, _ = own_ride(aside, a_pass("closed"), [], Straight())
    assert found.passes == ()
    assert found.closed_on_plan
    assert found.closed_on_plan.name == "Top"


def test_qr19_without_a_way_around_the_closure_is_named() -> None:
    found, known = own_ride(RIDE, a_pass("closed"), [CLOSED], Roads(has_way_around=False))
    assert TOP in found.legs[0].line
    assert (known["top"].state, found.closed_road) == ("closed", CLOSED)


def test_fr21_a_ride_planned_ahead_stays_on_a_closed_pass_but_not_on_a_closed_road() -> None:
    ahead = replace(RIDE, include_closed=True)
    winter = replace(CLOSED, is_winter=True)
    for closures in ([], [winter]):
        found, known = own_ride(ahead, a_pass("closed"), closures, Roads())
        assert TOP in found.legs[0].line
        assert (known["top"].state, found.closed_road) == ("closed", (*closures, None)[0])
    # The feed alone closes the pass for the winter.
    found, known = own_ride(ahead, a_pass(None), [winter], Roads())
    assert (TOP in found.legs[0].line, known["top"].state) == (True, "closed")
    # Another closure, or one in winter without a pass
    for passes, closure in ((a_pass("closed"), CLOSED), ({}, winter)):
        found, _ = own_ride(ahead, passes, [closure], Roads())
        assert NORTH in found.legs[0].line


def test_fr21_only_closures_during_the_ride_count() -> None:
    later = Closure(CLOSED.line, NOON + timedelta(hours=9), None, NOON)
    found, _ = own_ride(RIDE, {}, [later], Roads())
    assert TOP in found.legs[0].line


def test_fr21_a_closure_that_starts_before_the_rider_is_back_counts() -> None:
    later = Closure(CLOSED.line, NOON + timedelta(hours=5), None, NOON)
    until_evening = replace(RIDE, back=NOON + timedelta(hours=8))
    found, _ = own_ride(until_evening, {}, [later], Roads())
    assert NORTH in found.legs[0].line


def test_fr21_a_way_around_can_lead_to_the_next_closure() -> None:
    """Three ways, and the first two are closed."""

    class ThreeWays:
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            over = next((p for p in (TOP, NORTH, SOUTH) if p not in avoid), None)
            if over is None:
                raise NoRouteError
            return (Leg(1.0, 3600.0, (A, over, B)),)

    closed = PassStatus("closed", "s", NOON.date(), None)
    passes = {str(p): Pass(str(p), str(p), p, closed) for p in (TOP, NORTH)}
    found, _ = own_ride(RIDE, passes, [], ThreeWays())
    assert (found.passes, SOUTH in found.legs[0].line) == ((), True)
    passes[str(SOUTH)] = Pass("south", "South", SOUTH, closed)
    found, _ = own_ride(RIDE, passes, [], ThreeWays())
    assert TOP in found.legs[0].line


def test_fr21_the_old_road_beside_a_closed_pass_road_is_avoided_too() -> None:
    main, old = Point(8.1, 47.00005), Point(8.1, 47.0005)  # 5 m and 55 m from the top

    class TwoRoadsOverTheTop:
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            over = next(p for p in (main, old, NORTH) if p not in avoid)
            return (Leg(1.0, 3600.0, (A, over, B)),)

    found, _ = own_ride(RIDE, a_pass("closed"), [], TwoRoadsOverTheTop())
    assert NORTH in found.legs[0].line


def test_near_counts_squares_along_the_whole_way() -> None:
    near = Nearby((A, B), 100.0)
    assert near.metres_until(Point(8.1, 47.0005)) == pytest.approx(7583, abs=200)
    assert near.metres_until(Point(8.1, 47.01)) is None


class Straight:
    """Only knows straight ways, so a bent track needs stops in its bends."""

    calls = 0

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        self.calls += 1
        return tuple(Leg(1.0, 1.0, pair) for pair in pairwise(stops))


def a_circle(points: int = 721) -> list[Point]:
    angles = [2 * math.pi * i / (points - 1) for i in range(points)]
    return [Point(8.5 + 0.1 * math.sin(a), 47.0 + 0.07 * math.cos(a)) for a in angles[:-1]] + [
        Point(8.5, 47.07)
    ]


def test_fr25_the_stops_follow_a_recorded_loop() -> None:
    track = a_circle()
    stops, missed = follow(track, Straight())
    assert (stops[0], stops[-1], missed) == (track[0], track[-1], 0)
    assert 8 < len(stops) <= MAX_STOPS + 2
    near = Nearby(stops, 200.0)
    assert all(near.metres_until(point) is not None for point in track)


def test_fr25_a_straight_track_needs_only_its_ends() -> None:
    assert follow([A, TOP, B], Straight()) == ((A, B), 0)


def test_fr25_a_part_without_a_road_costs_no_stops_and_is_missed() -> None:
    """Such as a ferry, or a walk to a viewpoint, in the middle of a track."""

    class WithLake(Straight):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            if any(stop.lat > 47.03 for stop in stops):
                raise NoRouteError
            return super().route(stops)

    up = [Point(8.1, 47.0 + i / 1000) for i in range(60)]
    stops, missed = follow([A, TOP, *up, *reversed(up), B], WithLake())
    assert all(stop.lat <= 47.03 for stop in stops)
    assert 5_000 < missed < 14_000


def test_fr25_says_how_much_of_the_track_is_missed() -> None:
    zigzag = [Point(8.0 + i / 100, 47.0 + 0.02 * (i % 2)) for i in range(200)]
    stops, missed = follow(zigzag, Straight())
    assert len(stops) == MAX_STOPS
    assert missed > 10_000


def test_fr25_a_track_without_any_road_is_missed_as_a_whole() -> None:
    class Nowhere(Straight):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            raise NoRouteError

    _, missed = follow([A, TOP, B], Nowhere())
    assert missed == pytest.approx(distance_metres(A, B))


def test_qr26_a_track_that_nothing_fits_costs_few_routes() -> None:
    """Many places beside the road, where no stop helps. What isn't known counts as missed."""

    class NoStop(Straight):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            legs = super().route(stops)
            if len(stops) > 2:
                raise NoRouteError
            return legs

    teeth = [Point(8.0 + i / 2000, 47.0 + 0.004 * (i // 4 % 2)) for i in range(4000)]
    router = NoStop()
    _, missed = follow(teeth, router)
    assert router.calls <= MOST_ROUTES
    assert missed > 10_000


def test_qr18_a_part_of_a_track_that_was_not_checked_counts_as_missed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    track = a_circle()
    assert follow(track, Straight())[1] == 0
    monkeypatch.setattr("dryline.core.own.MOST_ROUTES", 2)  # Enough for one stop, not for its parts
    stops, missed = follow(track, Straight())
    assert len(stops) == 3
    assert missed == pytest.approx(sum(distance_metres(a, b) for a, b in pairwise(track)))


def test_fr21_a_way_around_that_is_too_long_leaves_the_ride_with_its_closure() -> None:
    class LongWayAround(Roads):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            if avoid:
                raise TooLongError
            return super().route(stops)

    found, _ = own_ride(RIDE, a_pass(None), [CLOSED], LongWayAround())
    assert found.closed_road == CLOSED


def test_qr26_a_track_across_the_country_again_and_again_is_refused() -> None:
    router = Straight()
    with pytest.raises(TooLongError):
        follow([Point(6.2, 46.2), Point(9.4, 47.4)] * 3, router)
    assert router.calls == 0


def test_fr10_distances_along_a_way_to_the_north_stay_right() -> None:
    """A degree to the east is 3% shorter in Schaffhausen than in Lugano."""
    line = [Point(8.0 + 0.2 * (i % 2), 46.0 + i / 40) for i in range(69)]
    exact = sum(distance_metres(a, b) for a, b in pairwise(line))
    until = Nearby(line, 200.0).metres_until(line[-1])
    assert until == pytest.approx(exact, rel=0.001)
