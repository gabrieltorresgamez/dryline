"""Tests for reading and validating content files and folders (FR31, FR32, FR33)."""

import re
from datetime import date
from pathlib import Path

import pytest

from dryline.content.files import ContentError, read_content, read_folder

VALID_PASS = b"""\
name = "Klausen"
lon = 8.8554
lat = 46.8681

[status]
state = "open"
source = "https://example.org/klausen"
date = 2026-07-01
expires = 2026-07-20
"""

VALID_PASS_CLOSED = b"""\
name = "Sattelegg"
lon = 8.8400
lat = 47.1200

[status]
state = "closed"
source = "https://example.org/sattelegg"
date = 2026-01-10
"""

VALID_PASS_NO_STATUS = b"""\
name = "Ibergeregg"
lon = 8.7320
lat = 47.0180
"""

VALID_LOOP = b"""\
name = "Central Loop"
description = "A scenic test loop over two passes."
draft = true
passes = ["klausen", "sattelegg"]

[[waypoints]]
name = "Start"
lon = 8.8000
lat = 47.0000

[[waypoints]]
name = "Klausen"
lon = 8.8554
lat = 46.8681

[[waypoints]]
name = "Sattelegg"
lon = 8.8400
lat = 47.1200
"""


def test_fr31_read_valid_content_and_ignore_readmes() -> None:
    content = read_content(
        {
            "README.md": b"# Content\n",
            "passes/README.md": b"# Passes\n",
            "loops/README.md": b"# Loops\n",
            "passes/klausen.toml": VALID_PASS,
            "passes/sattelegg.toml": VALID_PASS_CLOSED,
            "passes/ibergeregg.toml": VALID_PASS_NO_STATUS,
            "loops/central-1.toml": VALID_LOOP,
        }
    )
    assert set(content.passes) == {"klausen", "sattelegg", "ibergeregg"}
    assert set(content.loops) == {"central-1"}

    klausen = content.passes["klausen"]
    assert klausen.name == "Klausen"
    assert klausen.status is not None
    assert klausen.status.state == "open"
    assert klausen.status.date == date(2026, 7, 1)
    assert klausen.status.expires == date(2026, 7, 20)

    assert content.passes["sattelegg"].status is not None
    assert content.passes["sattelegg"].status.state == "closed"
    assert content.passes["sattelegg"].status.expires is None
    assert content.passes["ibergeregg"].status is None

    loop = content.loops["central-1"]
    assert loop.draft is True
    assert loop.passes == ("klausen", "sattelegg")
    assert len(loop.waypoints) == 3


@pytest.mark.parametrize(
    ("value", "is_fine"),
    [
        ("1500", True),
        ("2000", True),
        ("700", False),
        ("2001", False),
        ("true", False),
        ("nan", False),
    ],
)
def test_fr21_the_distance_of_closures_has_limits(value: str, is_fine: bool) -> None:
    raw = f'name = "Pass"\nlon = 8.8\nlat = 47.1\nclosure_metres = {value}\n'.encode()
    if is_fine:
        content = read_content({"passes/pass.toml": raw})
        assert content.passes["pass"].closure_metres == float(value)
    else:
        with pytest.raises(ContentError, match="closure_metres"):
            read_content({"passes/pass.toml": raw})


def test_fr31_passes_without_loops_is_valid() -> None:
    content = read_content({"passes/klausen.toml": VALID_PASS})
    assert list(content.passes) == ["klausen"]
    assert content.loops == {}


def test_fr32_empty_or_readme_only_is_error() -> None:
    with pytest.raises(ContentError):
        read_content({})
    with pytest.raises(ContentError):
        read_content({"README.md": b"hello"})


@pytest.mark.parametrize(
    ("path", "data"),
    [
        ("passes/bad.toml", b'name = "X"\nlon = 8.5\nlat = 47.0\nextra = 1\n'),
        ("passes/bad.toml", b'name = "X"\nlon = true\nlat = 47.0\n'),
        ("passes/bad.toml", b'name = ""\nlon = 8.5\nlat = 47.0\n'),
        ("passes/bad.toml", b'name = "   "\nlon = 8.5\nlat = 47.0\n'),
        ("passes/bad.toml", b'name = "X"\nlon = 5.8\nlat = 47.0\n'),
        ("passes/bad.toml", b'name = "X"\nlon = 10.7\nlat = 47.0\n'),
        ("passes/bad.toml", b'name = "X"\nlon = 8.5\nlat = 45.6\n'),
        ("passes/bad.toml", b'name = "X"\nlon = 8.5\nlat = 48.0\n'),
        ("passes/bad.toml", b"not valid toml = = ="),
        ("passes/bad.toml", b"\xff\xfe"),
        (
            "passes/bad.toml",
            b'name = "X"\nlon = 8.5\nlat = 47.0\n[status]\nstate = "open"\n'
            b'source = "ftp://example.org/x"\ndate = 2026-07-01\nexpires = 2026-07-10\n',
        ),
        (
            "passes/bad.toml",
            b'name = "X"\nlon = 8.5\nlat = 47.0\n[status]\nstate = "unknown"\n'
            b'source = "https://example.org/x"\ndate = 2026-07-01\n',
        ),
        (
            "passes/bad.toml",
            b'name = "X"\nlon = 8.5\nlat = 47.0\n[status]\nstate = "open"\n'
            b'source = "https://example.org/x"\ndate = 2026-07-01T12:00:00\nexpires = 2026-07-05\n',
        ),
        (
            "passes/bad.toml",
            b'name = "X"\nlon = 8.5\nlat = 47.0\n[status]\nstate = "open"\n'
            b'source = "https://example.org/x"\ndate = 2026-07-01\n',
        ),
        (
            "passes/bad.toml",
            b'name = "X"\nlon = 8.5\nlat = 47.0\n[status]\nstate = "open"\n'
            b'source = "https://example.org/x"\ndate = 2026-09-20\nexpires = 2026-10-05\n',
        ),
        (
            "passes/bad.toml",
            b'name = "X"\nlon = 8.5\nlat = 47.0\n[status]\nstate = "closed"\n'
            b'source = "https://example.org/x"\ndate = 2026-01-01\nexpires = 2026-01-05\n',
        ),
        (
            "passes/bad.toml",
            b'name = "X"\nlon = 8.5\nlat = 47.0\n[status]\nstate = "closed"\n'
            b'source = "https://example.org/x"\ndate = 2026-01-01\nextra = "no"\n',
        ),
        (
            "passes/bad.toml",
            b'name = "X"\nlon = 8.5\nlat = 47.0\n[status]\nstate = "closed"\n'
            b'source = "https://[x"\ndate = 2026-01-01\n',
        ),
        (
            "passes/future.toml",
            b'name = "X"\nlon = 8.5\nlat = 47.0\n[status]\nstate = "closed"\n'
            b'source = "https://example.org/x"\ndate = 2999-01-01\n',
        ),
    ],
)
def test_fr32_fr33_invalid_pass_files_name_the_file(path: str, data: bytes) -> None:
    with pytest.raises(ContentError) as exc_info:
        read_content({path: data})
    assert path in str(exc_info.value)


@pytest.mark.parametrize(
    ("path", "data"),
    [
        # Missing draft
        (
            "loops/bad.toml",
            b'name = "L"\ndescription = "D"\npasses = ["klausen"]\n'
            b'[[waypoints]]\nname = "A"\nlon = 8.5\nlat = 47.0\n'
            b'[[waypoints]]\nname = "B"\nlon = 8.6\nlat = 47.0\n'
            b'[[waypoints]]\nname = "C"\nlon = 8.6\nlat = 47.1\n',
        ),
        # Unknown field in loop
        (
            "loops/bad.toml",
            b'name = "L"\ndescription = "D"\ndraft = true\nextra = 1\npasses = ["klausen"]\n'
            b'[[waypoints]]\nname = "A"\nlon = 8.5\nlat = 47.0\n'
            b'[[waypoints]]\nname = "B"\nlon = 8.6\nlat = 47.0\n'
            b'[[waypoints]]\nname = "C"\nlon = 8.6\nlat = 47.1\n',
        ),
        # Unknown field in waypoint
        (
            "loops/bad.toml",
            b'name = "L"\ndescription = "D"\ndraft = true\npasses = ["klausen"]\n'
            b'[[waypoints]]\nname = "A"\nlon = 8.5\nlat = 47.0\nextra = 1\n'
            b'[[waypoints]]\nname = "B"\nlon = 8.6\nlat = 47.0\n'
            b'[[waypoints]]\nname = "C"\nlon = 8.6\nlat = 47.1\n',
        ),
        # Empty passes
        (
            "loops/bad.toml",
            b'name = "L"\ndescription = "D"\ndraft = true\npasses = []\n'
            b'[[waypoints]]\nname = "A"\nlon = 8.5\nlat = 47.0\n'
            b'[[waypoints]]\nname = "B"\nlon = 8.6\nlat = 47.0\n'
            b'[[waypoints]]\nname = "C"\nlon = 8.6\nlat = 47.1\n',
        ),
        # Unknown pass id
        (
            "loops/bad.toml",
            b'name = "L"\ndescription = "D"\ndraft = true\npasses = ["missing"]\n'
            b'[[waypoints]]\nname = "A"\nlon = 8.5\nlat = 47.0\n'
            b'[[waypoints]]\nname = "B"\nlon = 8.6\nlat = 47.0\n'
            b'[[waypoints]]\nname = "C"\nlon = 8.6\nlat = 47.1\n',
        ),
        # Too few waypoints (2)
        (
            "loops/bad.toml",
            b'name = "L"\ndescription = "D"\ndraft = true\npasses = ["klausen"]\n'
            b'[[waypoints]]\nname = "A"\nlon = 8.5\nlat = 47.0\n'
            b'[[waypoints]]\nname = "B"\nlon = 8.6\nlat = 47.0\n',
        ),
        # Too many waypoints (21)
        (
            "loops/bad.toml",
            (
                'name = "L"\ndescription = "D"\ndraft = true\npasses = ["klausen"]\n'
                + "".join(
                    f'[[waypoints]]\nname = "W{i}"\nlon = {8.0 + i * 0.01:.3f}\nlat = 47.0\n'
                    for i in range(21)
                )
            ).encode(),
        ),
        # Adjacent waypoints at same place
        (
            "loops/bad.toml",
            b'name = "L"\ndescription = "D"\ndraft = true\npasses = ["klausen"]\n'
            b'[[waypoints]]\nname = "A"\nlon = 8.5\nlat = 47.0\n'
            b'[[waypoints]]\nname = "B"\nlon = 8.5\nlat = 47.0\n'
            b'[[waypoints]]\nname = "C"\nlon = 8.6\nlat = 47.1\n',
        ),
        # Last and first waypoints at same place (loop closes last -> first)
        (
            "loops/bad.toml",
            b'name = "L"\ndescription = "D"\ndraft = true\npasses = ["klausen"]\n'
            b'[[waypoints]]\nname = "A"\nlon = 8.5\nlat = 47.0\n'
            b'[[waypoints]]\nname = "B"\nlon = 8.6\nlat = 47.0\n'
            b'[[waypoints]]\nname = "C"\nlon = 8.5\nlat = 47.0\n',
        ),
    ],
)
def test_fr32_invalid_loop_files_name_the_file(path: str, data: bytes) -> None:
    with pytest.raises(ContentError) as exc_info:
        read_content({"passes/klausen.toml": VALID_PASS, path: data})
    assert path in str(exc_info.value)


def test_fr32_duplicate_names_rejected() -> None:
    dup_pass = b'name = "Klausen"\nlon = 8.80\nlat = 47.00\n'
    with pytest.raises(ContentError) as exc_info:
        read_content({"passes/klausen.toml": VALID_PASS, "passes/klausen-2.toml": dup_pass})
    assert "passes/klausen-2.toml" in str(exc_info.value)

    with pytest.raises(ContentError) as exc_info:
        read_content(
            {
                "passes/klausen.toml": VALID_PASS,
                "passes/sattelegg.toml": VALID_PASS_CLOSED,
                "loops/a.toml": VALID_LOOP,
                "loops/b.toml": VALID_LOOP,
            }
        )
    assert "loops/b.toml" in str(exc_info.value)


@pytest.mark.parametrize(
    "bad_path",
    [
        "other.toml",
        "passes/Klausen.toml",
        "passes/bad_id.toml",
        "passes/-bad.toml",
        "passes/sub/klausen.toml",
        "loops/x.yaml",
    ],
)
def test_fr32_unexpected_files_and_bad_ids_rejected(bad_path: str) -> None:
    with pytest.raises(ContentError) as exc_info:
        read_content({"passes/klausen.toml": VALID_PASS, bad_path: b"x = 1\n"})
    assert bad_path in str(exc_info.value)


def test_fr32_size_and_file_count_limits() -> None:
    too_big = b'name = "Big"\nlon = 8.5\nlat = 47.0\n# ' + b"a" * (64 * 1024)
    with pytest.raises(ContentError) as exc_info:
        read_content({"passes/big.toml": too_big})
    assert "passes/big.toml" in str(exc_info.value)

    too_many = {
        f"passes/p-{i}.toml": f'name = "P{i}"\nlon = 8.5\nlat = 47.0\n'.encode() for i in range(501)
    }
    with pytest.raises(ContentError):
        read_content(too_many)


def test_fr32_collects_all_errors_in_one_exception() -> None:
    with pytest.raises(ContentError) as exc_info:
        read_content(
            {
                "passes/bad-1.toml": b'name = ""\nlon = 8.5\nlat = 47.0\n',
                "passes/bad-2.toml": b'name = "Two"\nlon = 99.0\nlat = 47.0\n',
                "unexpected.txt": b"hi",
            }
        )
    msg = str(exc_info.value)
    assert "passes/bad-1.toml" in msg
    assert "passes/bad-2.toml" in msg
    assert "unexpected.txt" in msg


def test_fr32_read_folder_valid_and_rejects_symlinks(tmp_path: Path) -> None:
    (tmp_path / "passes").mkdir()
    (tmp_path / "passes" / "klausen.toml").write_bytes(VALID_PASS)
    content = read_folder(tmp_path)
    assert "klausen" in content.passes

    # Symlink file must be rejected.
    target = tmp_path / "outside.toml"
    target.write_bytes(VALID_PASS_NO_STATUS)
    link = tmp_path / "passes" / "linked.toml"
    link.symlink_to(target)
    with pytest.raises(ContentError) as exc_info:
        read_folder(tmp_path)
    assert "passes/linked.toml" in str(exc_info.value)
    link.unlink()

    # Symlink directory must be rejected.
    dir_target = tmp_path / "ext_dir"
    dir_target.mkdir()
    dir_link = tmp_path / "loops"
    dir_link.symlink_to(dir_target)
    with pytest.raises(ContentError) as exc_info:
        read_folder(tmp_path)
    assert "loops" in str(exc_info.value)


def test_fr34_the_examples_in_the_guide_pass_the_checks() -> None:
    root = Path(__file__).parents[2]
    guide = (root / "CONTRIBUTING.md").read_text(encoding="utf-8")
    loop, a_pass = re.findall(r"```toml\n(.*?)```", guide, re.DOTALL)
    passes = {f"passes/{file.name}": file.read_bytes() for file in root.glob("content/passes/*")}
    passes["passes/sattelegg.toml"] = a_pass.encode()
    assert read_content(passes | {"loops/example.toml": loop.encode()}).loops["example"].draft
