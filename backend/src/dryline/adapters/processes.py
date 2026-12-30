"""Makes loops in helper processes, because Python runs only one thread at a time (QR3).

Each one has its own routing engine, but they share the map files in memory (QR26).
"""

import logging
import multiprocessing
import os
import signal
import sys
import threading
from collections.abc import Callable, Mapping
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from itertools import count
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from multiprocessing.synchronize import Lock
from pathlib import Path
from typing import Any

from dryline.adapters.heights import HeightReader
from dryline.adapters.two_at_once import TwoAtOnce
from dryline.adapters.valhalla import ValhallaRouter
from dryline.adapters.ways import WithKeptWays, calculate, file_for
from dryline.core.ahead import starts, usual_pairs
from dryline.core.content import KnownStatus, Pass
from dryline.core.planning import Suggestions
from dryline.core.routing import Point
from dryline.logs import set_up_logs
from dryline.mappackage.border import read_border
from dryline.mappackage.places import read_towns
from dryline.memory import give_back
from dryline.planner import HereGenerator

log = logging.getLogger(__name__)

# In each helper process
_generator: HereGenerator
_router: TwoAtOnce
_kept: WithKeptWays
_early: Connection  # Rides that are ready before the others, with the number of their search
_sending: Lock


def become_helper() -> None:
    """Logs and memory like in the app (QR11, QR26), and an end when a signal ends the app."""
    set_up_logs()
    give_back()
    app = multiprocessing.parent_process()

    def wait() -> None:
        if app:
            app.join()
            os._exit(0)

    threading.Thread(target=wait, daemon=True).start()


def _start(package: Path, ways: Path, early: Connection, sending: Lock) -> None:
    become_helper()
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # The app stops its helpers itself.
    heights = HeightReader.from_package(package)
    global _generator, _router, _kept, _early, _sending
    _kept = WithKeptWays(ValhallaRouter(package / "tiles.tar", at_once=2), ways)
    _kept.look_again()
    _router = TwoAtOnce(_kept)
    _early, _sending = early, sending
    _generator = HereGenerator(
        _router, lambda point: heights.height(point.lon, point.lat), read_towns(package)
    )


def _generate(number: int | None, *asked: Any, **options: Any) -> Suggestions:
    def send(some: Suggestions) -> None:
        with _sending:
            _early.send((number, some))

    _kept.look_again()
    # While others wait, the processors are busy anyway (QR3).
    _router.is_alone = not options.get("others_waiting")
    try:
        return _generator(*asked, **options, first=None if number is None else send)
    finally:
        _router.forget()


def _calculate_ahead(
    package: Path,
    ways: Path,
    passes: Mapping[str, Pass],
    statuses: Mapping[str, KnownStatus],
    road_places: tuple[Point, ...],
) -> None:
    become_helper()
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())  # So that half a file is deleted.
    os.nice(19)  # Riders come first (QR3).
    heights = HeightReader.from_package(package)

    def height(point: Point) -> float | None:
        return heights.height(point.lon, point.lat)

    froms = starts(read_border(package))
    pairs = usual_pairs(passes, statuses, road_places, froms, height)
    calculate(ways, pairs, ValhallaRouter(package / "tiles.tar", at_once=1))


class ProcessGenerator:
    def __init__(self, package: Path, at_once: int, kept: Path) -> None:
        """`kept` is a folder for the ways that are calculated ahead."""
        self._package = package
        self._ways = file_for(kept, package)
        self._ahead: BaseProcess | None = None
        self._at_once = at_once
        self._lock = threading.Lock()
        self._numbers = count()
        self._first: dict[int, Callable[[Suggestions], None]] = {}  # Of the searches that run
        self._pool = self._started()

    def _started(self) -> ProcessPoolExecutor:
        # Not forked, because this process already has threads.
        context = multiprocessing.get_context("spawn")
        reader, self._writer = context.Pipe(duplex=False)
        started = self._package, self._ways, self._writer, context.Lock()
        pool = ProcessPoolExecutor(self._at_once, context, _start, started)
        threading.Thread(target=self._listen, args=(reader,), name="early", daemon=True).start()
        for _ in range(self._at_once):
            pool.submit(int)  # Starts a process now, not at the first search.
        return pool

    def _listen(self, reader: Connection) -> None:
        """Until its helpers are gone."""
        with reader:
            while True:
                try:
                    message = reader.recv()
                except Exception:  # A helper was stopped in the middle of a message.
                    return
                if message is None:
                    return
                number, some = message
                # Only once, also if new helpers have to start the search again.
                if first := self._first.pop(number, None):
                    try:
                        first(some)
                    except Exception:
                        log.exception("the first rides of a search can't be shown")

    def __call__(
        self, *asked: Any, first: Callable[[Suggestions], None] | None = None, **options: Any
    ) -> Suggestions:
        number = None
        if first:
            number = next(self._numbers)
            self._first[number] = first
        try:
            return self._made(number, *asked, **options)
        finally:
            if number is not None:
                self._first.pop(number, None)

    def _made(self, *asked: Any, **options: Any) -> Suggestions:
        pool = self._pool
        try:
            return pool.submit(_generate, *asked, **options).result()
        except BrokenProcessPool:  # One was stopped from outside, such as without memory.
            with self._lock:
                if self._pool is pool:
                    log.warning("a helper process stopped, starting new ones")
                    self._writer.send(None)
                    self._pool = self._started()
            return self._pool.submit(_generate, *asked, **options).result()

    def calculate_ahead(
        self,
        passes: Mapping[str, Pass],
        statuses: Mapping[str, KnownStatus],
        road_places: tuple[Point, ...],
    ) -> None:
        """The usual ways between these places, in a process of its own. Until they are ready,
        searches calculate them as before (QR24). Again if the passes change.
        """
        self._stop_ahead()
        asked = self._package, self._ways, passes, statuses, road_places
        context = multiprocessing.get_context("spawn")
        ahead = context.Process(target=_calculate_ahead, args=asked, daemon=True)
        try:
            ahead.start()
            self._ahead = ahead
        except OSError:  # The app does without (QR24).
            log.exception("the usual ways can't be calculated")

    def _stop_ahead(self) -> None:
        if self._ahead:
            self._ahead.terminate()
            self._ahead.join()
            self._ahead = None

    def close(self) -> None:
        self._stop_ahead()
        self._pool.shutdown(cancel_futures=True)
        self._writer.send(None)
