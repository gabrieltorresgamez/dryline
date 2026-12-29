"""Round trips that look like several rides joined together (FR2)."""

import math
from itertools import pairwise

import pytest

from dryline.core.routing import Point
from dryline.core.squares import is_joined, squares

type Flat = tuple[float, float]  # Kilometres


def joined(*corners: Flat) -> bool:
    line = [Point(8 + x / 76.11, 47 + y / 111.195) for x, y in corners]
    assert corners[0] == corners[-1]
    assert is_joined(squares(line)) == is_joined(squares(line[::-1]))
    return is_joined(squares(line))


def length(*corners: Flat) -> float:
    return sum(math.dist(a, b) for a, b in pairwise(corners))


HOME: Flat = (0.0, 0.0)
EAST = ((20.0, 10.0), (20.0, -10.0))
WEST = ((-20.0, -10.0), (-20.0, 10.0))


def test_fr2_a_ring_is_not_joined() -> None:
    assert not joined(HOME, *EAST, HOME)
    assert not joined(HOME, (10, 20), (40, 20), (50, 0), (40, -20), (10, -20), HOME)


def test_fr2_a_figure_eight_through_the_start_is_joined() -> None:
    assert joined(HOME, *EAST, HOME, *WEST, HOME)
    # Also without the very same place, up to 2 km away
    assert joined(HOME, *EAST, (0, 1.8), *WEST, HOME)
    assert not joined(HOME, *EAST, (0, -5), (-20, -15), (-20, 10), HOME)


def test_fr2_two_rings_that_meet_elsewhere_are_joined() -> None:
    assert joined(HOME, (20, 1), (40, 15), (40, -15), (20, -1), HOME)


@pytest.mark.parametrize(("far", "is_one"), [(4.0, False), (14.0, True)])
def test_fr2_a_ride_that_only_crosses_itself_near_its_end_is_not_joined(
    far: float, is_one: bool
) -> None:
    ring = ((far, far), (60.0, 30.0), (60.0, -30.0), (far, far))
    crossing = (HOME, *ring, (0.0, 2 * far), HOME)
    lobe = length(HOME, (far, far), (0.0, 2 * far), HOME)
    assert (lobe / length(*crossing) >= 0.2) == is_one
    assert joined(*crossing) == is_one


def test_fr2_the_shared_road_out_does_not_make_a_ride_joined() -> None:
    fork, ring = (30.0, 0.0), ((50.0, 15.0), (50.0, -15.0))
    assert not joined(HOME, fork, *ring, fork, HOME)
    # Also if the way home uses other streets in the town where the ride starts, or on the way
    town = ((29.0, 0.0), (17.0, 0.0), (16.8, 0.7), (16.2, 0.7), (16.0, 0.0), (1.0, 0.0))
    assert not joined(HOME, fork, *ring, *town, (0.8, 0.5), (0.0, 0.5), HOME)


def test_fr2_the_place_where_the_shared_road_ends_counts() -> None:
    fork = (30.0, 0.0)
    assert joined(HOME, fork, (50, 15), (50, 5), fork, (50, -5), (50, -15), fork, HOME)


def test_fr2_a_ring_that_leads_past_the_start_again_is_joined() -> None:
    """The road out is shared, and the ring behind it comes back to the start halfway."""
    fork = (30.0, 0.0)
    assert joined(HOME, fork, (30, 20), (0, 1), (0, -1), (30, -20), fork, HOME)
