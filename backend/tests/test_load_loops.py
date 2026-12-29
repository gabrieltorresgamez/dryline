"""What the load check says about a slow machine, and about a slow app."""

import math
import runpy
from pathlib import Path

import pytest

judge = runpy.run_path(str(Path(__file__).parents[1] / "scripts/load_loops.py"))["judge"]


def test_qr2_qr3_a_slow_machine_is_named_and_not_judged() -> None:
    assert "Slow machine, 29 routes" in judge(2.4, math.inf, 1.5, 29)
    assert "Slow machine, 34 routes" in judge(2.4, 15.4, 1.5, 34)
    assert judge(2.4, 13.4, 1.5, 29) == ""


@pytest.mark.parametrize(
    ("curated", "generated", "routes"),
    [
        (2.4, 15.1, 40),  # A usual machine
        (2.4, 15.1, 35),
        (2.4, math.inf, None),  # Nobody measured the machine.
        (4.6, 5.0, 29),  # The curated ones are fast enough on any machine.
        (0.5, 6.0, 19),  # No machine is that slow.
    ],
)
def test_qr2_qr3_a_slow_app_still_fails(
    curated: float, generated: float, routes: float | None
) -> None:
    with pytest.raises(SystemExit, match="too slow"):
        judge(curated, generated, 1.5, routes)
