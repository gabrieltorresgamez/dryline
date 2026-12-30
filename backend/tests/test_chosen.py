"""Round trips over the passes that the rider chose (FR62)."""

import time
from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta
from itertools import combinations, pairwise, permutations

import pytest
from test_generating import CLOSED, DAY, OPEN, START, GridRoads, StraightRoads

from dryline.core import chosen
from dryline.core.chosen import MOST_CHOSEN, better_directions, ways_over
from dryline.core.closures import statuses
from dryline.core.content import Pass, PassStatus, distance_metres
from dryline.core.generating import Shown
from dryline.core.planning import Ride, Suggestions
from dryline.core.routing import Leg, NoRouteError, Point

HOUR = timedelta(hours=1)
# About 11 km for each 0.1 of north, and 7.6 km for each 0.1 of east
PLACES = {
    "a": (0.3, 0.1),
    "b": (0.5, 0.35),
    "c": (0.2, 0.5),
    "d": (-0.2, 0.4),
    "e": (-0.4, 0.05),
    "f": (0.1, 0.25),
}


def passes(names: str = "abcde", status: PassStatus | None = OPEN) -> dict[str, Pass]:
    return {
        name: Pass(
            name,
            name.upper(),
            Point(START.lon + PLACES[name][0], START.lat + PLACES[name][1]),
            status,
        )
        for name in names
    }


def ask(
    wanted: str | Sequence[str],
    hours: float = 8.0,
    known: dict[str, Pass] | None = None,
    router: StraightRoads | None = None,
    shown: Sequence[Shown] = (),
    others_waiting: int = 0,
    **more: object,
) -> Suggestions:
    known = passes() if known is None else known
    ride = Ride(START, DAY, 2 * hours * HOUR, hours * HOUR, chosen=tuple(wanted), **more)  # type: ignore[arg-type]
    return ways_over(
        ride,
        known,
        statuses(known, [], DAY),
        [],
        [],
        router or StraightRoads(),
        lambda _: 400.0,
        shown=shown,
        others_waiting=others_waiting,
    )


def test_fr62_every_ride_has_all_chosen_passes_whatever_the_order() -> None:
    expected = ask("abcde")
    assert expected.fitting
    for one in expected.fitting:
        assert {*"abcde"} <= {*one.passes}
        assert one.missing == ()
        assert one.riding <= 8 * HOUR
    assert (expected.needed, expected.unusable) == (None, ())
    for order in ("edcba", "cabed", "aabbccdde"):
        assert ask(order) == expected


def test_fr62_the_first_one_is_the_quickest_order_of_all() -> None:
    known = passes()
    points = [one.point for one in known.values()]
    quickest = min(
        sum(distance_metres(x, y) for x, y in pairwise([START, *order, START]))
        for order in permutations(points)
    )
    found = ask("abcde").fitting[0]
    assert sum(leg.metres for leg in found.legs) == pytest.approx(quickest, rel=0.02)


def test_fr62_no_two_rides_have_the_same_name_or_the_same_road() -> None:
    found = ask("abc", known=passes("abcdef")).fitting
    names = [one.loop.name for one in found]
    assert len({*names}) == len(names)
    ways = {frozenset(stop.point for stop in one.stops) for one in found}
    orders = {tuple(stop.point for stop in one.stops) for one in found}
    assert len(ways) > 1
    assert len(orders) == len(found)
    # One of them has another pass that wasn't chosen.
    assert any({*one.passes} - {*"abc"} for one in found)


def test_fr62_both_directions_are_there_and_the_better_weather_keeps_one() -> None:
    found = ask("abc").fitting
    there, back = found[:2]
    assert back.loop.id == f"{there.loop.id}-back"
    assert [one.point for one in back.stops] == [one.point for one in there.stops][::-1]
    ranked = [(back, 0), *((one, 1) for one in found[2:]), (there, 2)]
    kept = [ranked[i][0].loop.id for i in better_directions(ranked)]
    assert kept[0] == back.loop.id
    assert there.loop.id not in kept
    assert len({one.removesuffix("-back") for one in kept}) == len(kept)


def test_fr62_if_not_all_fit_it_says_so_and_has_as_many_as_possible() -> None:
    found = ask("abcde", 3.0)
    assert found.needed and found.needed.riding > 3 * HOUR
    assert found.needed.riding == ask("abcde").fitting[0].riding
    assert found.fitting
    # No set with one more pass fits.
    size = max(len(one.passes) for one in found.fitting)
    for one in found.fitting:
        assert one.riding <= 3 * HOUR
        assert {*one.missing} | {*one.passes} == {*"abcde"}
        assert one.missing
    for more in combinations("abcde", size + 1):
        assert not any(not one.missing for one in ask(more, 3.0).fitting)


def test_fr62_nothing_fits() -> None:
    found = ask("abcde", 0.5)
    assert found.fitting == ()
    assert found.needed


@pytest.mark.parametrize("status", [CLOSED, None])
def test_fr62_fr21_fr22_a_pass_that_cannot_be_used_is_named_and_never_crossed(
    status: PassStatus | None,
) -> None:
    known = passes() | {"c": replace(passes()["c"], status=status)}
    found = ask("abc", known=known)
    assert found.unusable == ("c",)
    assert found.fitting
    for one in found.fitting:
        assert one.missing == ("c",)
        assert "c" not in one.passes
    assert found.avoids_unknown == (status is None)
    if not status:
        wanted = ask("abc", known=known, include_unknown=True)
        assert wanted.unusable == ()
        assert all("c" in one.passes for one in wanted.fitting)


def test_fr62_a_pass_without_a_road_is_missing() -> None:
    known = passes()

    class Island(StraightRoads):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            if known["b"].point in stops:
                raise NoRouteError
            return super().route(stops, avoid)

    found = ask("abc", router=Island())
    assert found.fitting
    assert all(one.missing == ("b",) for one in found.fitting)
    assert (found.unreachable, found.needed) == (("b",), None)
    alone = ask("b", router=Island())
    assert (alone.fitting, alone.unreachable) == ((), ("b",))


@pytest.mark.parametrize("metres", [0, 50])
def test_fr62_a_start_on_a_chosen_pass_has_that_pass(metres: int) -> None:
    here = Point(START.lon, START.lat + metres / 111_200)
    known = passes() | {"here": Pass("here", "HERE", here, OPEN)}
    found = ask(["here", "a", "b"], known=known)
    assert found.fitting
    assert all(one.missing == () for one in found.fitting)
    assert (found.unreachable, found.needed) == ((), None)
    alone = ask(["here"], known=known)  # Not a ride of some metres
    assert (alone.fitting, alone.unreachable, alone.needed) == ((), (), None)


def test_fr62_what_all_need_is_only_there_if_no_ride_has_all_of_them() -> None:
    class Uphill(StraightRoads):
        """One direction takes longer, so an estimate from only one of them is wrong."""

        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            legs = super().route(stops, avoid)
            return tuple(
                replace(leg, seconds=leg.seconds * (1.04 if a.lon < b.lon else 1.0))
                for leg, (a, b) in zip(legs, pairwise(stops), strict=True)
            )

    has_all = set()
    for hundredths in range(374, 400, 2):  # Around what all of them need
        found = ask("abcde", hundredths / 100, router=Uphill())
        assert found.fitting
        is_whole = any(not one.missing for one in found.fitting)
        assert (found.needed is None) == is_whole, hundredths
        assert not found.needed or found.needed.riding > hundredths / 100 * HOUR
        has_all.add(is_whole)
    assert has_all == {True, False}


def test_fr62_a_ride_is_found_if_only_its_other_direction_fits() -> None:
    class Slower(StraightRoads):
        """Legs that turn to the left around the start take 10% longer."""

        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            def turn(a: Point, b: Point) -> float:
                east, north = a.lon - START.lon, a.lat - START.lat
                return east * (b.lat - START.lat) - north * (b.lon - START.lon)

            return tuple(
                replace(leg, seconds=leg.seconds * (1.1 if turn(a, b) > 0 else 1.0))
                for leg, (a, b) in zip(super().route(stops, avoid), pairwise(stops), strict=True)
            )

    needed = ask("abcde", 3.7, router=Slower()).needed
    assert needed
    found = ask("abcde", needed.riding / HOUR * 1.02, router=Slower())
    assert any(not one.missing for one in found.fitting)
    assert found.needed is None


def test_fr62_a_further_search_has_others_and_says_when_there_are_none() -> None:
    known = passes("abcdef")
    first = ask("abc", known=known)
    shown = [Shown(one.loop.name, tuple(stop.point for stop in one.stops)) for one in first.fitting]
    more = ask("abc", known=known, shown=shown)
    assert not {one.loop.name for one in more.fitting} & {one.loop.name for one in first.fitting}
    assert not {one.loop.id for one in more.fitting} & {one.loop.id for one in first.fitting}
    if not first.has_others:
        assert more.fitting == ()


def test_fr62_further_searches_never_repeat_an_id_or_a_name() -> None:
    known = passes("abcdef")
    searches = 0
    for hours in (4.0, 6.0, 8.0, 10.0):
        for wanted in ("ab", "abc", "bcd", "abcde"):
            shown: list[Shown] = []
            ids: list[str] = []
            for _ in range(3):
                found = ask(wanted, hours, known, GridRoads(), shown)
                rides = [one for one in found.fitting if not one.loop.id.endswith("-back")]
                ids += [one.loop.id for one in found.fitting]
                shown += [Shown(one.loop.name, tuple(s.point for s in one.stops)) for one in rides]
                if not found.has_others:
                    break
                searches += 1
            assert len({*ids}) == len(ids)
            assert len({one.name for one in shown}) == len(shown)
    assert searches


def test_fr62_qr2_twelve_passes_close_together_with_much_time_are_as_fast() -> None:
    known = {
        f"p{i}": Pass(
            f"p{i}",
            f"P{i}",
            Point(START.lon + 0.12 * (i % 4 + 1), START.lat + 0.08 * (i // 4)),
            OPEN,
        )
        for i in range(MOST_CHOSEN)
    }
    router = StraightRoads()
    began = time.monotonic()
    found = ask([*known], 20.0, known, router)
    assert time.monotonic() - began < 8  # Every order would take minutes.
    assert found.fitting
    assert all(one.missing == () for one in found.fitting)
    assert router.asked <= 78 + chosen.MOST_MORE_ROUTES + 40


def test_fr62_qr3_it_looks_for_fewer_other_ways_while_others_wait() -> None:
    asked = []
    for others_waiting in (0, 9):
        router = StraightRoads()
        found = ask("ab", known=passes("abcdef"), router=router, others_waiting=others_waiting)
        assert found.fitting
        asked.append(router.asked)
    assert asked[1] < asked[0]
