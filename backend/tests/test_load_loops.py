"""What the load check says about a slow machine, and about a slow app."""

import math
import runpy
from pathlib import Path

import pytest

SCRIPT = runpy.run_path(str(Path(__file__).parents[1] / "scripts/load_loops.py"))
judge, judge_again = SCRIPT["judge"], SCRIPT["judge_again"]


def test_qr2_qr3_a_slow_machine_is_named_and_not_judged() -> None:
    assert "Slow machine, 29 routes" in judge(2.4, math.inf, 1.5, 29)
    assert "Slow machine, 34 routes" in judge(2.4, 15.4, 1.5, 34)
    assert judge(2.4, 13.4, 1.5, 29) == ""
    assert judge(7.4, 13.4, 1.5, 34) == ""  # The curated ones may take longer there.


@pytest.mark.parametrize(
    ("curated", "generated", "routes"),
    [
        (2.4, 15.1, 40),  # A usual machine
        (2.4, 15.1, 35),
        (2.4, math.inf, None),  # Nobody measured the machine.
        (4.6, 5.0, 35),  # The curated ones
        (4.6, 5.0, None),
        (7.6, 5.0, 34),  # Also on a slow machine
        (0.5, 6.0, 19),  # No machine is that slow.
    ],
)
def test_qr2_qr3_a_slow_app_still_fails(
    curated: float, generated: float, routes: float | None
) -> None:
    with pytest.raises(SystemExit, match="too slow"):
        judge(curated, generated, 1.5, routes)


def test_qr2_qr3_only_an_app_that_is_too_slow_twice_fails() -> None:
    slow, fine = (2.4, 15.8), (2.4, 12.0)
    times = iter([slow, fine, slow, slow, fine, slow])
    assert judge_again(lambda: next(times), 2, 1.5, 37) == ""
    with pytest.raises(SystemExit, match="too slow"):
        judge_again(lambda: next(times), 2, 1.5, 37)
    assert judge_again(lambda: next(times), 2, 1.5, 37) == ""  # Not measured again
    with pytest.raises(SystemExit, match="too slow"):
        judge_again(lambda: next(times), 1, 1.5, 37)
