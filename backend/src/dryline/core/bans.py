"""Roads that motorcycles may not use at certain times, such as on Sundays (FR61)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date as Date
from datetime import datetime, time, timedelta, tzinfo

HOLIDAYS = {(1, 1), (1, 2), (1, 6), (3, 1), (3, 19), (5, 1), (6, 23), (6, 29), (8, 1), (8, 15)}
HOLIDAYS |= {(9, 22), (9, 25), (9, 30), (11, 1), (12, 8), (12, 24), (12, 25), (12, 26), (12, 31)}
DAYS_FROM_EASTER = {-2, 0, 1, 39, 49, 50, 60}
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = (
    *("January", "February", "March", "April", "May", "June"),
    *("July", "August", "September", "October", "November", "December"),
)
DAY = timedelta(days=1)


@dataclass(frozen=True, slots=True)
class Ban:
    """The times are on the clock of `zone`. A ban without them lasts the whole day."""

    weekdays: tuple[int, ...]  # 0 is Monday.
    holidays: bool
    months: tuple[int, ...]  # Empty: all year
    starts: time | None
    ends: time | None  # On the same day
    source: str
    date: Date
    zone: tzinfo

    def applies_on(self, day: Date) -> bool:
        """Also on a day that is only a holiday in some canton, or in some years."""
        if self.months and day.month not in self.months:
            return False
        return day.weekday() in self.weekdays or (self.holidays and may_be_holiday(day))

    def touches(self, first: datetime, last: datetime) -> bool:
        """Whether it applies at any time from the first to the last. Both need a time zone."""
        day = first.astimezone(self.zone).date()
        while day <= last.astimezone(self.zone).date():
            if self.applies_on(day):
                starts = datetime.combine(day, self.starts or time.min, self.zone)
                ends = datetime.combine(day, self.ends or time.max, self.zone)
                if starts <= last and first <= ends:
                    return True
            day += DAY
        return False

    def next_day_without(self, day: Date) -> Date | None:
        """The first day after this one without the ban, within a year."""
        days = (day + i * DAY for i in range(1, 367))
        return next((one for one in days if not self.applies_on(one)), None)

    @property
    def when(self) -> str:
        """Such as "on Sundays and public holidays, 09:00 to 16:00"."""
        names = [f"{WEEKDAYS[one]}s" for one in self.weekdays]
        text = "every day"
        if len(names) < len(WEEKDAYS):
            text = f"on {_listed([*names, *(['public holidays'] if self.holidays else [])])}"
        if self.months:
            text += f" in {_listed([MONTHS[one - 1] for one in self.months])}"
        if self.starts and self.ends:
            text += f", {self.starts:%H:%M} to {self.ends:%H:%M}"
        return text


def _listed(names: Sequence[str]) -> str:
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def may_be_holiday(day: Date) -> bool:
    """In some canton. Which one a place is in isn't known."""
    if (day.month, day.day) in HOLIDAYS:
        return True
    # The date of Easter, from https://en.wikipedia.org/wiki/Date_of_Easter (1900 to 2099)
    moon = (19 * (day.year % 19) + 24) % 30
    moon -= moon == 29 or (moon == 28 and day.year % 19 > 10)
    sunday = (2 * (day.year % 4) + 4 * (day.year % 7) + 6 * moon + 5) % 7
    easter = Date(day.year, 3, 22) + timedelta(days=moon + sunday)
    if (day - easter).days in DAYS_FROM_EASTER:
        return True
    # Glarus: the first Thursday in April, or a week later before Easter. Geneva: the Thursday
    # after the first Sunday in September. Vaud and Neuchâtel: the Monday after the third one.
    glarus = _first(3, Date(day.year, 4, 1))
    glarus += 7 * DAY * (easter - glarus == 3 * DAY)
    sunday_in_september = _first(6, Date(day.year, 9, 1))
    return day in (glarus, sunday_in_september + 4 * DAY, sunday_in_september + 15 * DAY)


def _first(weekday: int, day: Date) -> Date:
    """The first such weekday on this day or later."""
    return day + (weekday - day.weekday()) % 7 * DAY
