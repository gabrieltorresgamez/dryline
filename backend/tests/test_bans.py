"""Roads that are closed to motorcycles at certain times (FR61)."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from test_own import NORTH, TOP, A, B, Roads

from dryline.content.files import ContentError, read_content
from dryline.core.bans import Ban, may_be_holiday
from dryline.core.closures import banned_passes
from dryline.core.content import Pass, PassStatus
from dryline.core.own import OwnRide, own_ride, with_banned
from dryline.core.routing import Leg, Point

ZONE = ZoneInfo("Europe/Zurich")
READ = date(2027, 1, 2)
BAN = Ban((6,), True, (), time(9), time(16), "https://x.ch", READ, ZONE)
SATURDAY, SUNDAY = date(2027, 7, 3), date(2027, 7, 4)
MINUTE = timedelta(minutes=1)


def at(day: date, hour: int, minute: int = 0) -> datetime:
    """In UTC, as everywhere in the core."""
    return datetime.combine(day, time(hour, minute), ZONE).astimezone(UTC)


@pytest.mark.parametrize(
    ("first", "last", "is_banned"),
    [
        (at(SUNDAY, 10), at(SUNDAY, 11), True),
        (at(SUNDAY, 7), at(SUNDAY, 8, 59), False),
        (at(SUNDAY, 7), at(SUNDAY, 9), True),  # Only touches it
        (at(SUNDAY, 16), at(SUNDAY, 18), True),
        (at(SUNDAY, 16, 1), at(SUNDAY, 18), False),
        (at(SUNDAY, 8), at(SUNDAY, 17), True),
        (at(SATURDAY, 10), at(SATURDAY, 11), False),
        (at(SATURDAY, 20), at(SUNDAY, 10), True),
    ],
)
def test_fr61_a_ban_counts_if_the_arrival_touches_it(
    first: datetime, last: datetime, is_banned: bool
) -> None:
    assert BAN.touches(first, last) is is_banned


def test_fr61_a_ban_without_hours_lasts_the_whole_day() -> None:
    whole = replace(BAN, weekdays=(5, 6), holidays=False, starts=None, ends=None)
    assert whole.touches(at(SATURDAY, 0), at(SATURDAY, 0))
    assert whole.touches(at(SUNDAY, 23, 59), at(SUNDAY, 23, 59))
    assert not whole.touches(at(SUNDAY + timedelta(days=1), 0), at(SUNDAY + timedelta(days=1), 9))


def test_fr61_a_ban_can_be_limited_to_some_months() -> None:
    summer = replace(BAN, months=(5, 6))
    assert not summer.applies_on(SUNDAY)
    assert summer.applies_on(date(2027, 6, 27))


@pytest.mark.parametrize(
    "day",
    [
        date(2027, 1, 1),
        date(2027, 3, 26),  # Good Friday
        date(2027, 4, 1),  # Glarus
        date(2026, 4, 9),  # Glarus, a week later because of Easter
        date(2027, 5, 6),  # Ascension
        date(2027, 5, 27),  # Corpus Christi, only in some cantons
        date(2027, 9, 9),  # Geneva
        date(2027, 9, 20),  # Vaud
        date(2027, 9, 22),  # Appenzell Innerrhoden
        date(2027, 9, 30),  # The town of Solothurn
        date(2027, 11, 1),
    ],
)
def test_fr61_a_holiday_in_any_canton_counts(day: date) -> None:
    assert may_be_holiday(day)
    assert BAN.applies_on(day)
    assert not replace(BAN, holidays=False).applies_on(day)


def test_fr61_the_day_offered_is_the_first_one_without_the_ban() -> None:
    assert BAN.next_day_without(SUNDAY) == date(2027, 7, 5)
    # Easter Monday also counts.
    assert BAN.next_day_without(date(2027, 3, 28)) == date(2027, 3, 30)
    assert replace(BAN, weekdays=tuple(range(7))).next_day_without(SUNDAY) is None


@pytest.mark.parametrize(
    ("ban", "text"),
    [
        (BAN, "on Sundays and public holidays, 09:00 to 16:00"),
        (
            replace(BAN, weekdays=(5, 6), holidays=False, starts=None, ends=None),
            "on Saturdays and Sundays",
        ),
        (
            replace(BAN, weekdays=(5, 6), months=(5, 6)),
            "on Saturdays, Sundays and public holidays in May and June, 09:00 to 16:00",
        ),
        (replace(BAN, weekdays=tuple(range(7)), starts=None, ends=None), "every day"),
    ],
)
def test_fr61_a_ban_is_named_in_words(ban: Ban, text: str) -> None:
    assert ban.when == text


def passes(ban: Ban | None = BAN, status: PassStatus | None = None) -> dict[str, Pass]:
    return {"top": Pass("top", "Top", TOP, status, ban=ban)}


def test_fr61_a_search_avoids_the_pass_if_a_ride_can_get_there_during_the_ban() -> None:
    far = Point(8.1, 47.9)  # 100 km, so more than an hour

    def is_banned(start: Point, leave: datetime, back: datetime) -> bool:
        return "top" in banned_passes(passes(), start, leave, back)

    assert is_banned(A, at(SUNDAY, 8), at(SUNDAY, 12))
    assert not is_banned(A, at(SATURDAY, 8), at(SATURDAY, 12))
    assert not is_banned(A, at(SUNDAY, 6), at(SUNDAY, 8, 30))
    assert is_banned(A, at(SUNDAY, 15, 30), at(SUNDAY, 20))
    assert not is_banned(far, at(SUNDAY, 15, 30), at(SUNDAY, 20))
    assert not banned_passes(passes(None), A, at(SUNDAY, 8), at(SUNDAY, 12))


def an_own_ride(leave: datetime, back: datetime, **changes: object) -> OwnRide:
    ride = OwnRide((A, B), leave.astimezone(ZONE).date(), leave, back, timedelta(0))
    return replace(ride, **changes)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("leave", "is_banned"),
    [
        (at(SUNDAY, 7), False),
        (at(SUNDAY, 8, 20), False),  # There at 8:50, or up to 5 minutes later
        (at(SUNDAY, 8, 26), True),  # There at 8:56, or up to 5 minutes later
        (at(SUNDAY, 12), True),
        (at(SUNDAY, 15, 40), False),
        (at(SATURDAY, 12), False),
        (at(date(2027, 11, 1), 12), True),
    ],
)
def test_fr61_an_own_ride_stays_and_names_the_ban_at_the_arrival(
    leave: datetime, is_banned: bool
) -> None:
    found, known = own_ride(an_own_ride(leave, leave), passes(), [], Roads(has_way_around=False))
    assert found.passes == ("top",)
    assert known["top"].state == "unknown"
    # The pass is in the middle of a ride of one hour.
    expected = [("top", leave + 30 * MINUTE)] if is_banned else []
    assert [(one.name, one.arrival) for one in found.banned] == expected


def test_fr61_an_own_ride_goes_around_a_ban_if_it_can() -> None:
    during = at(SUNDAY, 12)
    found, _ = own_ride(an_own_ride(during, during), passes(), [], Roads())
    assert (NORTH in found.legs[0].line, found.banned, found.avoided) == (True, (), ("top",))
    # One that is planned over closed passes keeps its way, as others who open its link do.
    found, _ = own_ride(an_own_ride(during, during, include_closed=True), passes(), [], Roads())
    assert ([one.name for one in found.banned], found.avoided) == (["top"], ())
    # One that goes around it anyway, or that has no other way, avoids nothing.
    early = at(SUNDAY, 6)
    assert own_ride(an_own_ride(early, early), passes(), [], Roads())[0].avoided == ()
    found, _ = own_ride(an_own_ride(during, during), passes(), [], Roads(has_way_around=False))
    assert found.avoided == ()


def test_fr61_without_a_fixed_departure_the_chosen_one_decides() -> None:
    ride = an_own_ride(at(SUNDAY, 6), at(SUNDAY, 20))
    found, _ = own_ride(ride, passes(), [], Roads(has_way_around=False))
    assert found.banned
    early, noon = at(SUNDAY, 6), at(SUNDAY, 12)
    assert with_banned(found, passes(), early, early).banned == ()
    assert with_banned(found, passes(), noon, noon).banned[0].arrival == noon + 30 * MINUTE


def test_fr61_fr20_a_ban_on_the_planned_way_is_named() -> None:
    during = at(SUNDAY, 12)
    ride = an_own_ride(during, during, planned=(A, TOP, B))
    found, _ = own_ride(ride, passes(), [], Roads())
    assert found.closed_on_plan and found.closed_on_plan.name == "Top"
    early = an_own_ride(at(SUNDAY, 6), at(SUNDAY, 6), planned=(A, TOP, B))
    assert own_ride(early, passes(), [], Roads())[0].closed_on_plan is None


@pytest.mark.parametrize("leave", [at(SUNDAY, 15, 25), at(SUNDAY, 8, 26)])
def test_fr61_fr20_a_ban_on_the_planned_way_is_named_also_if_the_way_around_is_long(
    leave: datetime,
) -> None:
    """The time on the new way says little about when the rider would be at the pass."""

    class Slow(Roads):
        def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
            return tuple(
                replace(leg, seconds=5 * 3600.0) if avoid else leg
                for leg in super().route(stops, avoid)
            )

    ride = an_own_ride(leave, leave, planned=(A, TOP, B))
    found, _ = own_ride(ride, passes(), [], Slow())
    assert NORTH in found.legs[0].line
    assert found.closed_on_plan and found.closed_on_plan.name == "Top"


GOOD = """
name = "Top"
lon = 8.1
lat = 47.0

[ban]
days = ["Sunday"]
holidays = true
from = 09:00:00
until = 16:00:00
source = "https://x.ch"
date = 2026-01-02
"""


def test_fr33_fr61_a_pass_file_can_hold_a_ban() -> None:
    found = read_content({"passes/top.toml": GOOD.encode()}).passes["top"].ban
    assert found == replace(BAN, date=date(2026, 1, 2))
    whole = GOOD.replace("from = 09:00:00\nuntil = 16:00:00\n", "months = [6, 5]\n")
    found = read_content({"passes/top.toml": whole.encode()}).passes["top"].ban
    assert found and (found.months, found.starts, found.ends) == ((5, 6), None, None)


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ('["Sunday"]', '["Sundays"]', "ban.days"),
        ('["Sunday"]', '"Sunday"', "ban.days"),
        ('["Sunday"]', "[[1]]", "ban.days"),
        ('days = ["Sunday"]\nholidays = true', "", "'days' or 'holidays'"),
        ("true", '"yes"', "ban.holidays"),
        ("until = 16:00:00\n", "", "belong together"),
        ("16:00:00", "08:00:00", "same day"),
        ("16:00:00", '"16:00"', "same day"),
        ("holidays = true", "months = [0]", "ban.months"),
        ("holidays = true", "months = 5", "ban.months"),
        ('source = "https://x.ch"\n', "", "ban.source"),
        ("https://", "ftp://", "ban.source"),
        ("date = 2026-01-02", "", "ban.date"),
        ("2026-01-02", "2999-01-02", "in the future"),
        ("holidays = true", "holidays = true\nextra = 1", "unknown field 'ban.extra'"),
    ],
)
def test_fr32_fr61_a_wrong_ban_is_refused(old: str, new: str, problem: str) -> None:
    assert old in GOOD
    with pytest.raises(ContentError, match=r"passes/top\.toml") as caught:
        read_content({"passes/top.toml": GOOD.replace(old, new).encode()})
    assert problem in str(caught.value)
