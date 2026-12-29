from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from typing import Any

import pytest

from dryline.core.closures import Closure, statuses
from dryline.core.content import Loop, Pass, PassStatus, Waypoint
from dryline.core.judging import DEFAULT_LIMITS, Limits, Spot, Weather, assess
from dryline.core.planning import (
    Ride,
    Suggestion,
    Suggestions,
    Track,
    default_breaks,
    suggest,
    track,
)
from dryline.core.routing import Leg, NoRouteError, Point, Router
from dryline.core.weather import Sun
from dryline.planner import rank_of

DAY = date(2027, 7, 3)
HOUR = timedelta(hours=1)
CORNERS = (Point(8.0, 47.0), Point(8.4, 47.0), Point(8.4, 47.2), Point(8.0, 47.2))


class StraightRouter:
    """An hour per 0.1 degrees of latitude or longitude."""

    def __init__(self, no_road_at: Point | None = None) -> None:
        self.no_road_at = no_road_at

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        if self.no_road_at in stops:
            raise NoRouteError
        return tuple(
            Leg(1000.0, round((abs(a.lon - b.lon) + abs(a.lat - b.lat)) * 36_000), (a, b))
            for a, b in pairwise(stops)
        )


def loop(name: str = "test", corners: Sequence[Point] = CORNERS) -> Loop:
    waypoints = tuple(Waypoint(str(i), point) for i, point in enumerate(corners))
    return Loop(name, name, "A test loop", False, ("pass",), waypoints)


def plan(
    ride: Ride,
    tracks: Sequence[Track],
    passes: dict[str, Pass],
    router: Router,
    closures: Sequence[Closure] = (),
) -> Suggestions:
    return suggest(ride, tracks, passes, statuses(passes, closures, ride.day), closures, router)


def a_pass(status: PassStatus | None = None) -> dict[str, Pass]:
    return {"pass": Pass("pass", "Pass", CORNERS[1], status)}


def ride(window: float, riding: float, breaks: float | None = None) -> Ride:
    # One hour west of the first corner. The loop itself takes 12 hours.
    pause = None if breaks is None else breaks * HOUR
    return Ride(Point(7.9, 47.0), DAY, window * HOUR, riding * HOUR, pause, include_unknown=True)


ROUTER = StraightRouter()
TRACKS = [track(loop(), a_pass(), ROUTER)]


def test_fr3_ride_includes_the_way_there_and_back() -> None:
    (found,) = plan(ride(20, 20), TRACKS, a_pass(), ROUTER).fitting
    assert found.riding == 14 * HOUR
    assert found.legs[0].line[0] == found.legs[-1].line[-1] == Point(7.9, 47.0)
    for before, after in zip(found.legs, found.legs[1:], strict=False):
        assert before.line[-1] == after.line[0]
    assert {leg.line[0] for leg in found.legs} >= set(CORNERS)


@pytest.mark.parametrize(
    ("window", "riding", "breaks", "fits"),
    [
        (16, 14, 2, True),  # Exactly both limits
        (15.9, 14, 2, False),  # The breaks no longer fit the window
        (16, 13.9, 2, False),  # Longer than the rider wants to ride
        (14, 14, 0, True),
        (14, 14, None, False),  # The default break doesn't fit
    ],
)
def test_fr3_fr1_riding_and_breaks_must_fit(
    window: float, riding: float, breaks: float | None, fits: bool
) -> None:
    found = plan(ride(window, riding, breaks), TRACKS, a_pass(), ROUTER)
    assert (len(found.fitting), len(found.too_long)) == ((1, 0) if fits else (0, 1))


def test_fr1_default_break_is_a_quarter_hour_per_hour_and_a_half() -> None:
    assert default_breaks(timedelta(minutes=89)) == timedelta(0)
    assert default_breaks(timedelta(minutes=90)) == timedelta(minutes=15)
    assert default_breaks(timedelta(hours=5)) == timedelta(minutes=45)


def test_fr3_joins_the_loop_where_the_way_is_shortest() -> None:
    near_third = Ride(Point(8.4, 47.3), DAY, 20 * HOUR, 20 * HOUR, include_unknown=True)
    (found,) = plan(near_third, TRACKS, a_pass(), ROUTER).fitting
    assert found.legs[1].line[0] == CORNERS[2]
    assert found.riding == 14 * HOUR


def test_fr3_another_entry_is_used_if_the_nearest_has_no_road() -> None:
    router = StraightRouter(no_road_at=CORNERS[0])
    (found,) = plan(ride(40, 40), TRACKS, a_pass(), router).fitting
    assert found.legs[1].line[0] != CORNERS[0]


@pytest.mark.parametrize(("extra_hours", "tried"), [(1, 2), (4, 1)])
def test_qr2_another_entry_is_only_tried_if_the_first_is_nearly_short_enough(
    extra_hours: float, tried: int
) -> None:
    """The way to the first corner takes longer than its distance suggests."""
    starts: list[Point] = []

    class SlowThere(StraightRouter):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            legs = super().route(stops, avoid)
            if stops[0] == Point(7.9, 47.0):
                starts.append(stops[1])
                if stops[1] == CORNERS[0]:
                    return (replace(legs[0], seconds=legs[0].seconds + extra_hours * 3600),)
            return legs

    found = plan(ride(20, 14, 0), TRACKS, a_pass(), SlowThere())
    assert len(set(starts)) == tried
    assert not found.fitting and len(found.too_long) == 1


def test_a_start_without_a_road_is_an_error_and_not_an_empty_answer() -> None:
    router = StraightRouter(no_road_at=Point(7.9, 47.0))
    with pytest.raises(NoRouteError):
        plan(ride(20, 20), TRACKS, a_pass(), router)


def test_fr21_a_loop_over_a_closed_pass_is_left_out() -> None:
    closed = PassStatus("closed", "https://example.org/", date(2027, 7, 1), None)
    found = plan(ride(20, 20), TRACKS, a_pass(closed), ROUTER)
    assert not found.fitting and not found.too_long
    assert [entry.loop.id for entry in found.closed] == ["test"]


def test_fr3_longest_fitting_loop_first_and_shortest_too_long_first() -> None:
    small = track(loop("small", (*CORNERS[:2], Point(8.2, 47.1))), a_pass(), ROUTER)
    both = [small, *TRACKS]
    found = plan(ride(20, 20), both, a_pass(), ROUTER)
    assert [s.loop.id for s in found.fitting] == ["test", "small"]
    found = plan(ride(1, 1), both, a_pass(), ROUTER)
    assert [s.loop.id for s in found.too_long] == ["small", "test"]


def test_no_loops_give_an_empty_answer() -> None:
    found = plan(ride(20, 20), [], {}, ROUTER)
    assert not found.fitting and not found.too_long and not found.closed


CLOSED = PassStatus("closed", "https://example.org/", date(2027, 7, 1), None)
ON_THE_WAY = Point(7.95, 47.0)  # Between the start and the first corner.


def test_qr18_a_pass_on_the_way_to_the_loop_is_named() -> None:
    passes = a_pass() | {"way": Pass("way", "Way", ON_THE_WAY, None)}
    (found,) = plan(ride(20, 20), TRACKS, passes, ROUTER).fitting
    assert found.passes == ("pass", "way")


def test_fr21_the_way_avoids_a_closed_pass() -> None:
    passes = a_pass() | {"way": Pass("way", "Way", ON_THE_WAY, CLOSED)}
    (found,) = plan(ride(40, 40), TRACKS, passes, ROUTER).fitting
    assert found.legs[1].line[0] != CORNERS[0]
    assert found.passes == ("pass",)


def test_fr21_a_loop_that_is_only_reached_over_a_closed_pass_is_left_out() -> None:
    passes = a_pass() | {"way": Pass("way", "Way", Point(7.9, 47.0), CLOSED)}
    found = plan(ride(40, 40), TRACKS, passes, ROUTER)
    assert not found.fitting and not found.too_long and len(found.closed) == 1


def test_fr21_a_closed_pass_that_the_loop_crosses_without_naming_it_counts() -> None:
    passes = a_pass() | {"hidden": Pass("hidden", "Hidden", Point(8.4, 47.1), CLOSED)}
    found = plan(ride(20, 20), [track(loop(), passes, ROUTER)], passes, ROUTER)
    assert not found.fitting and len(found.closed) == 1


SINCE = datetime(2027, 7, 1, tzinfo=UTC)
CLOSED_ROAD = Closure((CORNERS[2], CORNERS[3]), SINCE, None, SINCE)


def test_fr21_a_loop_over_a_closed_road_is_left_out() -> None:
    found = plan(ride(40, 40), TRACKS, a_pass(), ROUTER, [CLOSED_ROAD])
    assert not found.fitting and [(one.loop.id, one.road) for one in found.closed] == [
        ("test", CLOSED_ROAD)
    ]


def test_fr21_the_way_avoids_a_closed_road() -> None:
    on_the_way = replace(CLOSED_ROAD, line=(ride(1, 1).start, CORNERS[0]))
    (found,) = plan(ride(40, 40), TRACKS, a_pass(), ROUTER, [on_the_way]).fitting
    assert found.legs[1].line[0] != CORNERS[0]


def test_fr21_a_closure_at_one_place_is_named_but_does_not_leave_out_the_loop() -> None:
    one_place = replace(CLOSED_ROAD, line=(CORNERS[2],))
    (found,) = plan(ride(40, 40), TRACKS, a_pass(), ROUTER, [one_place]).fitting
    assert found.possible_closures == (one_place,)


def test_fr21_a_closed_road_across_the_place_where_the_loop_is_joined_counts() -> None:
    """One end is on the way there, the other on the loop."""
    router = StraightRouter()
    start = ride(1, 1).start
    across = replace(CLOSED_ROAD, line=(Point(7.95, 47.0), Point(8.1, 47.0)))
    found = plan(ride(40, 40), TRACKS, a_pass(), router, [across])
    for one in found.fitting:
        ends = [(leg.line[0], leg.line[1]) for leg in one.legs]
        assert (start, CORNERS[0]) not in ends


def test_fr22_a_fitting_way_over_an_unknown_pass_beats_a_known_one_that_is_too_long() -> None:
    fresh = PassStatus("open", "https://example.org/", DAY, DAY)
    passes = a_pass(fresh) | {"way": Pass("way", "Way", ON_THE_WAY, None)}
    asked = ride(14, 14, 0)  # Only the quickest way fits.
    (found,) = plan(asked, TRACKS, passes, ROUTER).fitting
    assert found.passes == ("pass", "way")
    found_without = plan(replace(asked, include_unknown=False), TRACKS, passes, ROUTER)
    assert not found_without.fitting and len(found_without.unknown) == 1


def test_fr22_a_way_over_known_passes_is_preferred_to_an_unknown_one() -> None:
    fresh = PassStatus("open", "https://example.org/", DAY, DAY)
    passes = a_pass(fresh) | {"way": Pass("way", "Way", ON_THE_WAY, None)}
    asked = replace(ride(40, 40), include_unknown=False)
    (found,) = plan(asked, TRACKS, passes, ROUTER).fitting
    assert found.passes == ("pass",)


def test_fr3_a_loop_is_left_out_if_most_of_the_ride_is_the_way_there_and_back() -> None:
    def found(hours_away: float) -> Suggestions:
        start = Point(8.0 - hours_away / 10, 47.0)
        asked = Ride(start, DAY, 60 * HOUR, 60 * HOUR, 0 * HOUR, include_unknown=True)
        return plan(asked, TRACKS, a_pass(), ROUTER)

    assert found(6).fitting  # The loop takes 12 hours.
    assert found(6.1) == Suggestions((), (), (), ())  # Not "too long" either.


@pytest.mark.parametrize(
    ("hours_away", "tried"),
    [
        (6.1, 3),  # Joining it elsewhere could still help
        (9.1, 1),
    ],
)
def test_qr2_a_loop_that_is_much_too_far_needs_few_routes(hours_away: float, tried: int) -> None:
    starts: list[Point] = []
    start = Point(8.0 - hours_away / 10, 47.0)

    class Router(StraightRouter):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            if stops[0] == start:
                starts.append(stops[1])
            return super().route(stops)

    asked = Ride(start, DAY, 90 * HOUR, 90 * HOUR, 0 * HOUR, include_unknown=True)
    assert plan(asked, TRACKS, a_pass(), Router()) == Suggestions((), (), (), ())
    assert len(starts) == tried


class SlowNear(StraightRouter):
    """The way to each corner takes these hours, whatever its distance."""

    def __init__(self, start: Point, hours: Sequence[float]) -> None:
        super().__init__()
        self.hours = {
            frozenset((start, corner)): one for corner, one in zip(NEAREST, hours, strict=True)
        }

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        hours = self.hours.get(frozenset(stops))
        if hours is None:
            return super().route(stops)
        # Only the way to the nearest corner is straight.
        around = () if CORNERS[0] in stops else (Point(8.2, 46.9),)
        return (Leg(1000.0, hours * 3600, (stops[0], *around, stops[1])),)


NEAREST = (CORNERS[0], CORNERS[3], CORNERS[1])  # From the start of `ride`


def test_fr3_with_motorways_a_loop_that_seems_much_too_far_is_joined_elsewhere() -> None:
    asked = ride(40, 40)  # The loop takes 12 hours, so 18 there and back is 1.5 times that.
    router = SlowNear(asked.start, (10, 10, 5))
    known = statuses(a_pass(), (), DAY)
    found = suggest(asked, TRACKS, a_pass(), known, (), router, motorways=True)
    assert found.fitting[0].legs[1].line[0] == CORNERS[1]
    assert not suggest(asked, TRACKS, a_pass(), known, (), router).fitting


def test_fr3_fr21_after_a_closed_way_a_far_one_does_not_end_the_search() -> None:
    asked = ride(40, 40)
    passes = a_pass() | {"way": Pass("way", "Way", ON_THE_WAY, PassStatus("closed", "x", DAY))}
    found = plan(asked, TRACKS, passes, SlowNear(asked.start, (2, 10, 5)))
    assert found.fitting[0].legs[1].line[0] == CORNERS[1]


def test_fr3_fr14_a_loop_says_how_far_the_way_there_and_back_is_the_same() -> None:
    (found,) = plan(ride(20, 20), TRACKS, a_pass(), ROUTER).fitting
    # 7.6 km there, and nearly 100 km around. The router says 1 km for each way, but draws more.
    assert found.dead_end_metres == pytest.approx(7600, abs=300)
    start = Point(8.0, 47.003)  # Too close to say anything
    near = Ride(start, DAY, 20 * HOUR, 20 * HOUR, include_unknown=True)
    assert plan(near, TRACKS, a_pass(), ROUTER).fitting[0].dead_end_metres == 0


def test_fr14_fr51_the_same_road_counts_less_than_the_weather_and_is_weighed_against_sun() -> None:
    now = datetime(2027, 7, 3, 9, tzinfo=UTC)
    spot = Spot(Point(8.0, 47.0), (0, 0), 400.0, 0.0, 0.0)
    dry = Weather(spot, now, now, 0.0, 0.0, 15.0, 10.0, False, now, now, True)

    def ride(share: float, limits: Limits = DEFAULT_LIMITS, **weather: Any) -> tuple[float, ...]:
        legs = (Leg(100_000.0, 7200.0, (Point(8.0, 47.0), Point(8.1, 47.0))),)
        found = Suggestion(Loop("x", "X", "", False, (), ()), (), legs, 2 * HOUR, 0 * HOUR, ())
        found = replace(found, dead_end_metres=share * 50_000)
        return rank_of(found, assess((replace(dry, **weather),), now, now, limits), limits)

    for limits in (Limits(rain=1), Limits(rain=1, is_riding_first=True)):
        assert ride(0, limits) < ride(0.2, limits) < ride(0.5, limits) < ride(1, limits)
    # Without the sun: 20%: 0.08, 50%: 0.5, 70%: 0.98, all of it: 2
    assert [ride(share)[-1] for share in (0.2, 0.5, 0.7, 1, 1.2)] == [0.08, 0.5, 0.98, 2, 2]
    # The sun makes up for some of the same road, but not for much more.
    assert ride(0.6, sun=Sun(1.0, 0.0, 0.0)) < ride(0) < ride(0.8, sun=Sun(1.0, 0.0, 0.0))
    # All of it on the same road is still better than rain, a danger, or missing data.
    for worse in ({"rain": 0.1}, {"temperature": 1.0}, {"gusts": 70.0}, {"is_complete": False}):
        assert ride(1) < ride(0, sun=Sun(1.0, 0.0, 0.0), **worse)


def test_fr17_riding_first_puts_more_passes_before_less_rain_but_never_before_the_limit() -> None:
    def ride(passes: int, rain: float, limits: Limits) -> tuple[float, ...]:
        names = tuple(str(i) for i in range(passes))
        legs = (Leg(1000.0, 60.0, (Point(8.0, 47.0), Point(8.1, 47.0))),)
        loop = Loop("x", "X", "", False, names, ())
        found = Suggestion(loop, names, legs, timedelta(hours=1), timedelta(), ())
        now = datetime(2027, 7, 3, 9, tzinfo=UTC)
        spot = Spot(Point(8.0, 47.0), (0, 0), 400.0, 0.0, 0.0)
        weather = Weather(spot, now, now, rain, 50.0, 15.0, 10.0, False, now, now, True)
        return rank_of(found, assess((weather,), now, now, limits), limits)

    riding, weather = Limits(rain=1, is_riding_first=True), Limits(rain=1)
    assert ride(3, 0.8, riding) < ride(1, 0.0, riding)
    assert ride(3, 0.8, weather) > ride(1, 0.0, weather)
    assert ride(3, 2.0, riding) > ride(1, 0.0, riding)
    assert ride(3, 2.0, riding) > ride(1, 1.5, riding)
