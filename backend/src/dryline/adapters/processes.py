"""Makes loops in helper processes, because Python runs only one thread at a time (QR3).

Each one has its own routing engine, but they share the map files in memory (QR26).
"""

import logging
import multiprocessing
import os
import signal
import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from typing import Any

from dryline.adapters.heights import HeightReader
from dryline.adapters.valhalla import ValhallaRouter
from dryline.core.planning import Suggestions
from dryline.logs import set_up_logs
from dryline.mappackage.exits import read_exits
from dryline.mappackage.places import read_towns
from dryline.planner import HereGenerator

log = logging.getLogger(__name__)

_generator: HereGenerator  # In each helper process


def become_helper() -> None:
    """Private logs like in the app (QR11), and an end when a signal ends the app."""
    set_up_logs()
    app = multiprocessing.parent_process()

    def wait() -> None:
        if app:
            app.join()
            os._exit(0)

    threading.Thread(target=wait, daemon=True).start()


def _start(package: Path) -> None:
    become_helper()
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # The app stops its helpers itself.
    heights = HeightReader.from_package(package)
    router = ValhallaRouter(package / "tiles.tar", at_once=1)
    global _generator
    _generator = HereGenerator(
        router,
        lambda point: heights.height(point.lon, point.lat),
        read_towns(package),
        read_exits(package),
    )


def _generate(*asked: Any, **options: Any) -> Suggestions:
    return _generator(*asked, **options)


class ProcessGenerator:
    def __init__(self, package: Path, at_once: int) -> None:
        self._package = package
        self._at_once = at_once
        self._lock = threading.Lock()
        self._pool = self._started()

    def _started(self) -> ProcessPoolExecutor:
        # Not forked, because this process already has threads.
        pool = ProcessPoolExecutor(
            self._at_once, multiprocessing.get_context("spawn"), _start, (self._package,)
        )
        for _ in range(self._at_once):
            pool.submit(int)  # Starts a process now, not at the first search.
        return pool

    def __call__(self, *asked: Any, **options: Any) -> Suggestions:
        pool = self._pool
        try:
            return pool.submit(_generate, *asked, **options).result()
        except BrokenProcessPool:  # One was stopped from outside, such as without memory.
            with self._lock:
                if self._pool is pool:
                    log.warning("a helper process stopped, starting new ones")
                    self._pool = self._started()
            return self._pool.submit(_generate, *asked, **options).result()

    def close(self) -> None:
        self._pool.shutdown(cancel_futures=True)
