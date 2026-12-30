"""Two routes at once while a search is alone (QR2)."""

from __future__ import annotations

import copy
from collections.abc import Iterable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor

from dryline.core.routing import Engine, Leg, Point, Roads, Router

type Stops = tuple[Point, ...]


class TwoAtOnce:
    """The same engine. It starts with the ways that a search will soon ask for.

    For one search at a time. The engine must allow two calls at once.
    """

    def __init__(self, engine: Engine) -> None:
        self._engine: Router = engine
        self._preferring = engine.preferring
        self._threads = ThreadPoolExecutor(2)
        self._started: dict[Stops, Future[tuple[Leg, ...]]] = {}
        self.is_alone = True

    def expect(self, ways: Iterable[Stops]) -> None:
        if self.is_alone:
            for stops in ways:
                if stops not in self._started:
                    self._started[stops] = self._threads.submit(self._engine.route, stops)

    def route(self, stops: Sequence[Point], avoid: Sequence[Point] = ()) -> tuple[Leg, ...]:
        started = None if avoid else self._started.get(tuple(stops))
        return started.result() if started else self._engine.route(stops, avoid)

    def forget(self) -> None:
        """After each search."""
        for one in self._started.values():
            one.cancel()
        self._started.clear()

    def preferring(self, roads: Roads) -> TwoAtOnce:
        """For the same search, so `forget` is for both."""
        other = copy.copy(self)
        other._engine = self._preferring(roads)
        return other
