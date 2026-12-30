"""QR11 against the real server process, because uvicorn adds its own logs."""

import json
import os
import socket
import subprocess
import sys
import textwrap
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

SERVER = """
    import logging
    import sys
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context
    from unittest import mock
    import dryline.__main__ as app
    from dryline.adapters.processes import become_helper

    class Failing:
        def route(self, stops):
            if stops[0] == stops[-1]:  # The loops themselves, at the start.
                return ()
            raise ValueError(f"no idea about {stops}")

    class FailingHelper:
        def __init__(self, *_):
            self.pool = ProcessPoolExecutor(1, get_context("spawn"), become_helper)

        def calculate_ahead(self, *_):
            pass

        def __call__(self, ride, *_, **__):
            self.pool.submit(logging.warning, "no idea about %s", ride).result()
            return self.pool.submit(int, f"no idea about {ride}").result()

    with mock.patch.object(app, "ensure_package"), \\
         mock.patch.object(app, "read_border"), \\
         mock.patch.object(app, "read_places", return_value=()), \\
         mock.patch.object(app, "read_towns", return_value=()), \\
         mock.patch.object(app, "check_tracks"), \\
         mock.patch.object(app, "HeightReader"), \\
         mock.patch.object(app, "ProcessGenerator", FailingHelper), \\
         mock.patch.object(app, "ValhallaRouter", lambda _: Failing()):
        app.main()
"""


def test_qr11_a_failing_request_leaves_no_trace_of_the_rider(tmp_path: Path) -> None:
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    server = subprocess.Popen(
        [sys.executable, "-c", textwrap.dedent(SERVER)],
        env={**os.environ, "PORT": str(port), "DATA_DIR": str(tmp_path)},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(500):
            try:
                urllib.request.urlopen(f"{url}/api/ready")
                break
            except OSError:
                time.sleep(0.02)
        stops = [{"lon": 8.5402, "lat": 47.3782}, {"lon": 8.8554, "lat": 46.8681}]
        day = {"date": "2027-07-03", "leave": "09:00", "back": "17:00"}
        tomorrow = str(date.today() + timedelta(days=1))
        ride = {**day, "max_riding_minutes": 360}
        for path, body in (
            ("route", {"stops": stops}),
            ("route", {"stops": [*stops, {"lon": 8.5402, "lat": 4737.0}]}),
            ("suggestions", {"start": stops[0], **ride}),
            ("suggestions", {"start": {"lon": 8.5402, "lat": 4737.0}, **ride}),
            ("generated", {"start": stops[0], **ride}),
            ("rides", {"stops": stops, "date": "2027-07-03", "leave": "09:00"}),
            ("rides", {"stops": [stops[0], {"lon": 8.5402, "lat": 4737.0}]}),
            ("days", {"rides": [stops], "days": [tomorrow], "leave": "09:00", "back": "17:00"}),
            ("day", {"rides": [stops], "date": tomorrow, "leave": "09:00", "back": "17:00"}),
            ("tracks", {"points": [[8.5402, 47.3782], [8.8554, 46.8681]]}),
            ("tracks", {"points": [[8.5402, 47.3782], [8.8554, 4737.0]]}),
            ("near", {"points": [stops[0], {"lon": 8.5402, "lat": 4737.0}]}),
            ("shared-stops", {"stops": [stops[0], {"lon": 8.5402, "lat": 4737.0}], **day}),
            ("shared-stops", {"stops": stops, "meeting": stops[1], **day}),
        ):
            request = urllib.request.Request(
                f"{url}/api/{path}",
                json.dumps(body).encode(),
                {"Content-Type": "application/json", "X-Forwarded-For": "203.0.113.7"},
            )
            try:
                urllib.request.urlopen(request)
                raise AssertionError("the request should fail")
            except urllib.error.HTTPError as error:
                assert error.code in (422, 500)
        with socket.create_connection(("127.0.0.1", port)) as broken:
            broken.sendall(b"nonsense 47.3782\r\n\r\n")
            broken.recv(1000)
    finally:
        server.terminate()
        output, _ = server.communicate(timeout=20)
    assert "builtins.ValueError" in output  # The failure itself is logged.
    assert "(message hidden for privacy)" in output  # From the helper
    for private in ("8.54", "47.37", "4737", "8.85", "203.0.113.7", "127.0.0.1"):
        assert private not in output, output
    assert server.returncode in (0, -15)
