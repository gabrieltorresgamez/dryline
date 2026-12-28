import os
import socket
import time
from collections.abc import Iterator
from typing import Any

import pytest

# The app counts days in Swiss time. On a machine in UTC, it is still yesterday after midnight.
os.environ["TZ"] = "Europe/Zurich"
time.tzset()

LOCAL = (None, "", "localhost", "127.0.0.1", "::1", "0.0.0.0", "testserver")


@pytest.fixture(autouse=True, scope="session")
def no_network() -> Iterator[None]:
    """QR16: a test may talk to this machine, never to the outside."""

    def guard(owner: Any, name: str, host_of: Any) -> None:
        original = getattr(owner, name)

        def guarded(*args: Any, **kwargs: Any) -> Any:
            if (host := host_of(*args)) not in LOCAL:
                raise AssertionError(f"test tried to reach {host}")
            return original(*args, **kwargs)

        patch.setattr(owner, name, guarded)

    def address(sock: socket.socket, target: Any) -> Any:
        return None if sock.family == socket.AF_UNIX else target[0]

    with pytest.MonkeyPatch.context() as patch:
        guard(socket.socket, "connect", address)
        guard(socket.socket, "connect_ex", address)
        guard(socket, "getaddrinfo", lambda host, *_: host)
        yield
