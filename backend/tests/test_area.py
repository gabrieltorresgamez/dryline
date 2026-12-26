"""Tests for Swiss border containment and border.json loading (FR49)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from dryline.core.area import Area
from dryline.core.routing import Point
from dryline.mappackage.border import read_border
from dryline.mappackage.manifest import MapPackageError

# Outer square [0, 10] x [0, 10] with a vertex on the right edge at y=5
# and a concave notch on the top edge (dipping to (5, 8)) plus an inner hole [3, 7] x [3, 6].
_OUTER = (
    (0.0, 0.0),
    (10.0, 0.0),
    (10.0, 5.0),
    (10.0, 10.0),
    (7.0, 10.0),
    (5.0, 8.0),
    (3.0, 10.0),
    (0.0, 10.0),
    (0.0, 0.0),
)
_HOLE = (
    (3.0, 3.0),
    (7.0, 3.0),
    (7.0, 6.0),
    (3.0, 6.0),
    (3.0, 3.0),
)


@pytest.fixture
def sample_area() -> Area:
    return Area.from_rings([_OUTER, _HOLE])


def test_fr49_point_inside_area(sample_area: Area) -> None:
    assert sample_area.contains(Point(1.5, 1.5)) is True
    assert sample_area.contains(Point(8.5, 5.5)) is True
    assert sample_area.contains(Point(2.0, 9.0)) is True


def test_fr49_enclave_is_outside(sample_area: Area) -> None:
    assert sample_area.contains(Point(5.0, 4.5)) is False
    assert sample_area.contains(Point(3.1, 3.1)) is False
    assert sample_area.contains(Point(6.9, 5.9)) is False


def test_fr49_point_outside_area(sample_area: Area) -> None:
    assert sample_area.contains(Point(-1.0, 5.0)) is False
    assert sample_area.contains(Point(11.0, 5.0)) is False
    assert sample_area.contains(Point(5.0, -1.0)) is False
    assert sample_area.contains(Point(5.0, 11.0)) is False
    # Inside the concave notch at the top
    assert sample_area.contains(Point(5.0, 9.5)) is False


def test_fr49_point_near_corner(sample_area: Area) -> None:
    assert sample_area.contains(Point(0.0001, 0.0001)) is True
    assert sample_area.contains(Point(-0.0001, 0.0001)) is False
    assert sample_area.contains(Point(9.9999, 9.9999)) is True
    assert sample_area.contains(Point(10.0001, 9.9999)) is False
    # Near hole corner
    assert sample_area.contains(Point(2.9999, 3.0001)) is True
    assert sample_area.contains(Point(3.0001, 3.0001)) is False


def test_fr49_point_on_vertex_level(sample_area: Area) -> None:
    # Ray at y=5 passes through the vertex (10, 5) on the right edge.
    assert sample_area.contains(Point(1.5, 5.0)) is True
    assert sample_area.contains(Point(8.5, 5.0)) is True
    assert sample_area.contains(Point(-1.0, 5.0)) is False
    assert sample_area.contains(Point(5.0, 5.0)) is False  # inside hole

    # Ray at y=8 passes through the local-minimum vertex (5, 8) of the top notch.
    assert sample_area.contains(Point(2.0, 8.0)) is True
    assert sample_area.contains(Point(8.0, 8.0)) is True
    assert sample_area.contains(Point(-1.0, 8.0)) is False

    # Ray at y=3 passes along the horizontal bottom edge of the hole.
    assert sample_area.contains(Point(1.5, 3.0)) is True
    assert sample_area.contains(Point(8.5, 3.0)) is True
    assert sample_area.contains(Point(-1.0, 3.0)) is False

    # Ray at y=6 passes along the horizontal top edge of the hole.
    assert sample_area.contains(Point(1.5, 6.0)) is True
    assert sample_area.contains(Point(8.5, 6.0)) is True
    assert sample_area.contains(Point(-1.0, 6.0)) is False


def test_fr49_nan_and_non_finite_are_outside(sample_area: Area) -> None:
    assert sample_area.contains(Point(math.nan, 5.0)) is False
    assert sample_area.contains(Point(5.0, math.nan)) is False
    assert sample_area.contains(Point(math.nan, math.nan)) is False
    assert sample_area.contains(Point(math.inf, 5.0)) is False
    assert sample_area.contains(Point(5.0, -math.inf)) is False


def test_fr49_invalid_rings_are_rejected() -> None:
    with pytest.raises(ValueError, match="ring"):
        Area.from_rings([])
    with pytest.raises(ValueError, match="closed"):
        Area.from_rings([[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]])
    with pytest.raises(ValueError, match="points"):
        Area.from_rings([[(0.0, 0.0), (1.0, 0.0), (0.0, 0.0)]])
    with pytest.raises(ValueError, match="finite"):
        Area.from_rings([[(0.0, 0.0), (math.nan, 0.0), (1.0, 1.0), (0.0, 0.0)]])


def test_fr49_read_border_loads_valid_file(tmp_path: Path) -> None:
    (tmp_path / "border.json").write_text(
        json.dumps([list(map(list, _OUTER)), list(map(list, _HOLE))]),
        encoding="utf-8",
    )
    area = read_border(tmp_path)
    assert area.contains(Point(1.5, 1.5)) is True
    assert area.contains(Point(5.0, 4.5)) is False
    assert area.contains(Point(-1.0, 5.0)) is False


def test_fr49_read_border_rejects_missing_or_corrupt_files(tmp_path: Path) -> None:
    with pytest.raises(MapPackageError, match=r"border\.json"):
        read_border(tmp_path)

    (tmp_path / "border.json").write_text("not json", encoding="utf-8")
    with pytest.raises(MapPackageError, match=r"border\.json"):
        read_border(tmp_path)

    (tmp_path / "border.json").write_text("[]", encoding="utf-8")
    with pytest.raises(MapPackageError, match="border"):
        read_border(tmp_path)

    (tmp_path / "border.json").write_text(
        json.dumps([[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]]]),
        encoding="utf-8",
    )
    with pytest.raises(MapPackageError, match="border"):
        read_border(tmp_path)

    (tmp_path / "border.json").write_text(
        json.dumps([[[True, 0.0], [1.0, 0.0], [1.0, 1.0], [True, 0.0]]]),
        encoding="utf-8",
    )
    with pytest.raises(MapPackageError, match="border"):
        read_border(tmp_path)
