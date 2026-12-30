"""The usual ways between passes and fuel stations, calculated ahead and kept in a file (QR2).

Only what the engine says without any closures and with the usual roads. Each search still checks
every way against the closures and statuses of its own day (FR21, FR22). All helpers read the same
file, so it is in memory once, and the system can drop it (QR26).
"""

import hashlib
import logging
import os
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import suppress
from importlib.metadata import version
from pathlib import Path

import numpy as np

from dryline.adapters import valhalla
from dryline.core.ahead import Pair
from dryline.core.routing import Engine, Leg, NoRouteError, Point, Roads, Router, RoutingError

log = logging.getLogger(__name__)

DEGREES = 1e-6  # The engine gives whole numbers of these.
ROW = 7  # Both places, metres, seconds, and where the line ends
type Ways = Mapping[Pair, Leg]


def file_for(folder: Path, package: Path) -> Path:
    """Another one for each map and each version of the engine and how it is asked."""
    known = hashlib.sha256((package / "manifest.json").read_bytes())
    known.update(Path(valhalla.__file__).read_bytes())
    known.update(Path(__file__).read_bytes())
    known.update(version("pyvalhalla").encode())
    return folder / f"{known.hexdigest()[:16]}.ways"


class KeptWays(Mapping[Pair, Leg]):
    """The file has all lines, then a row about each way, and last how many ways there are."""

    def __init__(self, path: Path) -> None:
        size = path.stat().st_size
        (count,) = np.fromfile(path, np.int64, offset=max(0, size - 8)).tolist()
        end = size - 8 - count * ROW * 8
        if end < 0:
            raise ValueError("the file of the ways isn't complete")
        rows = np.fromfile(path, np.float64, count * ROW, offset=end).reshape(-1, ROW)
        self._at: dict[Pair, tuple[float, float, int, int]] = {}
        first = 0
        for *places, metres, seconds, last in rows.tolist():
            self._at[Point(*places[:2]), Point(*places[2:])] = metres, seconds, first, int(last)
            first = int(last)
        if first * 8 != end:
            raise ValueError("the file of the ways isn't complete")
        self._lines = np.memmap(path, np.int32, "r", shape=(first, 2))

    def __getitem__(self, pair: Pair) -> Leg:
        metres, seconds, first, last = self._at[pair]
        line = (self._lines[first:last] * DEGREES).tolist()
        return Leg(metres, seconds, tuple(map(Point._make, line)))

    def __iter__(self) -> Iterator[Pair]:
        return iter(self._at)

    def __len__(self) -> int:
        return len(self._at)


def write(path: Path, ways: Iterable[tuple[Pair, Leg]]) -> int:
    """All at once, so that a search never sees half of it. Says how many."""
    rows = []
    last = 0
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(f".{os.getpid()}.part")
    with part.open("wb") as file:
        for (a, b), leg in ways:
            exact = np.array(leg.line)
            line = np.rint(exact / DEGREES).astype(np.int32)
            if (line * DEGREES == exact).all():  # Otherwise the search calculates it as before.
                line.tofile(file)
                last += len(line)
                rows.append((*a, *b, leg.metres, leg.seconds, last))
        np.array(rows, np.float64).tofile(file)
        np.array([len(rows)], np.int64).tofile(file)
    part.replace(path)
    return len(rows)


def calculate(path: Path, pairs: Sequence[Pair], router: Router) -> None:
    """Keeps those that are there. Older files are of no use any more."""
    before: Ways = {}
    with suppress(OSError, ValueError):  # There is none yet.
        before = KeptWays(path)
    if before.keys() == set(pairs):
        return

    def ways() -> Iterable[tuple[Pair, Leg]]:
        for pair in pairs:
            with suppress(NoRouteError, RoutingError):
                yield pair, before[pair] if pair in before else router.route(pair)[0]

    count = write(path, ways())
    for other in path.parent.iterdir():
        if other != path:
            other.unlink(missing_ok=True)
    log.info("the usual ways are ready: %d", count)


class WithKeptWays:
    """The same engine, which only reads what is known already."""

    def __init__(self, engine: Engine, path: Path) -> None:
        self._engine = engine
        self._path = path
        self._ways: Ways = {}
        self._seen: object = None

    def look_again(self) -> None:
        """Before a search, whether there is a new file."""
        try:
            now = self._path.stat()
            if (now.st_ino, now.st_mtime_ns) != self._seen:
                self._seen = now.st_ino, now.st_mtime_ns
                self._ways = KeptWays(self._path)
        except (OSError, ValueError):
            self._ways = {}

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        if not avoid and len(stops) == 2 and (pair := (stops[0], stops[1])) in self._ways:
            return (self._ways[pair],)
        return self._engine.route(stops, avoid)

    def preferring(self, roads: Roads) -> Router:
        """Other roads give other ways (FR6)."""
        return self._engine.preferring(roads)
