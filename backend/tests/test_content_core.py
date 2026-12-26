"""Tests for pure content rules and pass status evaluation (FR33, QR18)."""

from datetime import date

from dryline.core.content import (
    Pass,
    PassStatus,
    distance_to_line_metres,
    is_valid_open_expiry,
    status_on,
)
from dryline.core.routing import Point


def _pass(status: PassStatus | None) -> Pass:
    return Pass(id="klausen", name="Klausen", point=Point(lon=8.8554, lat=46.8681), status=status)


def test_fr33_open_status_lasts_seven_days_in_winter() -> None:
    assert is_valid_open_expiry(date(2026, 1, 10), date(2026, 1, 17)) is True
    assert is_valid_open_expiry(date(2026, 1, 10), date(2026, 1, 18)) is False
    assert is_valid_open_expiry(date(2026, 11, 1), date(2026, 11, 8)) is True
    assert is_valid_open_expiry(date(2026, 11, 1), date(2026, 11, 9)) is False


def test_fr33_open_status_lasts_thirty_days_june_to_september() -> None:
    assert is_valid_open_expiry(date(2026, 6, 1), date(2026, 7, 1)) is True
    assert is_valid_open_expiry(date(2026, 6, 1), date(2026, 7, 2)) is False
    assert is_valid_open_expiry(date(2026, 8, 31), date(2026, 9, 30)) is True
    assert is_valid_open_expiry(date(2026, 7, 15), date(2026, 8, 14)) is True
    assert is_valid_open_expiry(date(2026, 7, 15), date(2026, 8, 15)) is False


def test_fr33_open_status_crossing_into_october_limited_to_seven_days() -> None:
    assert is_valid_open_expiry(date(2026, 9, 25), date(2026, 10, 2)) is True
    assert is_valid_open_expiry(date(2026, 9, 25), date(2026, 10, 3)) is False
    assert is_valid_open_expiry(date(2026, 9, 15), date(2026, 10, 1)) is False


def test_fr33_open_status_starting_in_may_limited_to_seven_days() -> None:
    assert is_valid_open_expiry(date(2026, 5, 31), date(2026, 6, 7)) is True
    assert is_valid_open_expiry(date(2026, 5, 31), date(2026, 6, 8)) is False


def test_fr33_open_status_same_day_valid_and_before_date_invalid() -> None:
    assert is_valid_open_expiry(date(2026, 7, 1), date(2026, 7, 1)) is True
    assert is_valid_open_expiry(date(2026, 7, 2), date(2026, 7, 1)) is False


def test_qr18_status_on_expiry_day_counts_and_after_is_unknown() -> None:
    status = PassStatus(
        state="open",
        source="https://example.org/pass",
        date=date(2026, 7, 1),
        expires=date(2026, 7, 20),
    )
    a_pass = _pass(status)
    assert status_on(a_pass, date(2026, 7, 1)) == "open"
    assert status_on(a_pass, date(2026, 7, 20)) == "open"
    assert status_on(a_pass, date(2026, 7, 21)) == "unknown"


def test_qr18_status_on_future_date_is_unknown() -> None:
    open_pass = _pass(
        PassStatus(
            state="open",
            source="https://example.org/pass",
            date=date(2026, 7, 10),
            expires=date(2026, 7, 20),
        )
    )
    closed_pass = _pass(
        PassStatus(
            state="closed",
            source="https://example.org/pass",
            date=date(2026, 7, 10),
            expires=None,
        )
    )
    assert status_on(open_pass, date(2026, 7, 9)) == "unknown"
    assert status_on(closed_pass, date(2026, 7, 9)) == "unknown"


def test_qr18_status_on_missing_or_unexpired_closed() -> None:
    assert status_on(_pass(None), date(2026, 7, 10)) == "unknown"

    closed = _pass(
        PassStatus(
            state="closed",
            source="https://example.org/pass",
            date=date(2026, 1, 5),
            expires=None,
        )
    )
    assert status_on(closed, date(2026, 1, 5)) == "closed"
    assert status_on(closed, date(2029, 12, 31)) == "closed"


def test_qr18_open_status_without_expiry_is_never_open() -> None:
    broken = _pass(
        PassStatus(
            state="open",
            source="https://example.org/pass",
            date=date(2026, 7, 1),
            expires=None,
        )
    )
    assert status_on(broken, date(2026, 7, 1)) == "unknown"


def test_distance_to_line_handles_mid_segment_point() -> None:
    line = (Point(lon=8.5300, lat=47.3750), Point(lon=8.5450, lat=47.3750))
    midpoint = Point(lon=8.5375, lat=47.3750)
    assert distance_to_line_metres(midpoint, line) < 1.0
