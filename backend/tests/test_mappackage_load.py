"""Tests for runtime map-package loading and verification (QR20)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from dryline.mappackage.exits import read_exits
from dryline.mappackage.load import _SafeRedirectHandler, ensure_package
from dryline.mappackage.manifest import MapPackageError

ResponseFn = Callable[[str], tuple[int, dict[str, str], bytes]]


def _make_package_files() -> dict[str, bytes]:
    tiles = b"fake-valhalla-tiles-tar-content" * 8
    heights = b"\x00\x02" * 25  # 5x5 int16
    places = b'[{"kind":"fuel","lon":8.54,"lat":47.37}]'
    tunnels = b"[]"
    border = b"[[[8.52,47.37],[8.55,47.37],[8.55,47.39],[8.52,47.39],[8.52,47.37]]]"
    files_meta = {
        name: {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        for name, data in [
            ("tiles.tar", tiles),
            ("heights.bin", heights),
            ("places.json", places),
            ("tunnels.json", tunnels),
            ("border.json", border),
        ]
    }
    manifest = {
        "format": 4,
        "built": "2026-12-26T00:00:00Z",
        "sources": [
            {
                "name": "OpenStreetMap",
                "url": "https://download.geofabrik.de/europe/switzerland-261225.osm.pbf",
                "date": "2026-12-25T00:00:00Z",
                "licence": "ODbL-1.0",
                "credit": "© OpenStreetMap contributors",
            }
        ],
        "heights": {
            "columns": 5,
            "rows": 5,
            "west": 682000.0,
            "south": 247000.0,
            "cell": 500.0,
            "nodata": -32768,
        },
        "files": files_meta,
    }
    return {
        "manifest.json": json.dumps(manifest).encode("utf-8"),
        "tiles.tar": tiles,
        "heights.bin": heights,
        "places.json": places,
        "tunnels.json": tunnels,
        "border.json": border,
    }


def _write_package(target: Path, payload: dict[str, bytes]) -> Path:
    target.mkdir(parents=True, exist_ok=True)
    for name, data in payload.items():
        (target / name).write_bytes(data)
    return target


@contextmanager
def _serve(handler_fn: ResponseFn) -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            status, headers, body = handler_fn(self.path)
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()


def _static_handler(payload: dict[str, bytes], prefix: str = "/pkg/") -> ResponseFn:
    def handle(path: str) -> tuple[int, dict[str, str], bytes]:
        if path.startswith(prefix):
            name = path[len(prefix) :]
            if name in payload:
                return 200, {"Content-Type": "application/octet-stream"}, payload[name]
        return 404, {}, b"not found"

    return handle


def test_qr20_downloads_missing_package(tmp_path: Path) -> None:
    payload = _make_package_files()
    with _serve(_static_handler(payload)) as base:
        pkg = ensure_package(tmp_path, f"{base}/pkg/manifest.json", retry_delays=(0.0, 0.0))
    assert pkg == tmp_path / "map"
    for name, data in payload.items():
        assert (pkg / name).read_bytes() == data


def test_qr20_changed_file_is_refused(tmp_path: Path) -> None:
    payload = _make_package_files()
    tampered = dict(payload)
    tampered["places.json"] = b"X" * len(payload["places.json"])
    with (
        _serve(_static_handler(tampered)) as base,
        pytest.raises(MapPackageError, match=r"sha256|checksum|mismatch"),
    ):
        ensure_package(tmp_path, f"{base}/pkg/manifest.json", retry_delays=(0.0, 0.0))
    assert not (tmp_path / "map").exists()


def test_qr20_truncated_file_is_refused(tmp_path: Path) -> None:
    payload = _make_package_files()
    truncated = dict(payload)
    truncated["tiles.tar"] = payload["tiles.tar"][:-5]
    with (
        _serve(_static_handler(truncated)) as base,
        pytest.raises(MapPackageError, match=r"size|truncated|short"),
    ):
        ensure_package(tmp_path, f"{base}/pkg/manifest.json", retry_delays=(0.0, 0.0))
    assert not (tmp_path / "map").exists()


def test_qr20_oversize_file_is_refused(tmp_path: Path) -> None:
    payload = _make_package_files()
    oversize = dict(payload)
    oversize["tiles.tar"] = payload["tiles.tar"] + b"extra-bytes" * 100
    with (
        _serve(_static_handler(oversize)) as base,
        pytest.raises(MapPackageError, match=r"exceeds|oversize|size"),
    ):
        ensure_package(tmp_path, f"{base}/pkg/manifest.json", retry_delays=(0.0, 0.0))
    assert not (tmp_path / "map").exists()


def test_qr20_wrong_format_number_is_refused(tmp_path: Path) -> None:
    payload = _make_package_files()
    manifest = json.loads(payload["manifest.json"])
    manifest["format"] = 5
    payload["manifest.json"] = json.dumps(manifest).encode("utf-8")
    with (
        _serve(_static_handler(payload)) as base,
        pytest.raises(MapPackageError, match="format"),
    ):
        ensure_package(tmp_path, f"{base}/pkg/manifest.json", retry_delays=(0.0, 0.0))


def test_qr20_format_1_package_is_refused(tmp_path: Path) -> None:
    payload = _make_package_files()
    manifest = json.loads(payload["manifest.json"])
    manifest["format"] = 1
    manifest["files"].pop("border.json")
    old_payload = {k: v for k, v in payload.items() if k != "border.json"}
    old_payload["manifest.json"] = json.dumps(manifest).encode("utf-8")
    _write_package(tmp_path / "map", old_payload)

    with pytest.raises(MapPackageError, match=r"format 1.*expected 4.*new map package"):
        ensure_package(tmp_path, None)


def test_qr20_a_package_with_and_without_the_ways_out_of_places_works(tmp_path: Path) -> None:
    payload = _make_package_files()
    _write_package(tmp_path / "old" / "map", payload)
    assert read_exits(ensure_package(tmp_path / "old", None)) == {}

    manifest = json.loads(payload["manifest.json"])
    exits = b'[[8.5,47.3,[[0.5,["a"],false,[1,2,1,3]]]]]'
    digest = hashlib.sha256(exits).hexdigest()
    manifest["files"]["exits.json"] = {"size": len(exits), "sha256": digest}
    payload |= {"exits.json": exits, "manifest.json": json.dumps(manifest).encode("utf-8")}
    with _serve(_static_handler(payload)) as base:
        package = ensure_package(tmp_path / "new", f"{base}/pkg/manifest.json")
    ((_, (way,)),) = read_exits(package).items()
    assert (way.angle, way.passes, [*way.squares]) == (0.5, frozenset("a"), [1, 2, 1, 3])


def test_qr20_path_tricks_in_manifest_are_refused(tmp_path: Path) -> None:
    payload = _make_package_files()
    manifest = json.loads(payload["manifest.json"])
    manifest["files"]["../evil.bin"] = manifest["files"].pop("places.json")
    payload["manifest.json"] = json.dumps(manifest).encode("utf-8")
    with (
        _serve(_static_handler(payload)) as base,
        pytest.raises(MapPackageError, match="files"),
    ):
        ensure_package(tmp_path, f"{base}/pkg/manifest.json", retry_delays=(0.0, 0.0))


def test_qr20_interrupted_earlier_download_is_cleaned_up(tmp_path: Path) -> None:
    part = tmp_path / "map.part"
    part.mkdir()
    (part / "stale.tmp").write_bytes(b"leftover")
    payload = _make_package_files()
    with _serve(_static_handler(payload)) as base:
        pkg = ensure_package(tmp_path, f"{base}/pkg/manifest.json", retry_delays=(0.0, 0.0))
    assert not part.exists()
    assert not (pkg / "stale.tmp").exists()
    assert (pkg / "tiles.tar").read_bytes() == payload["tiles.tar"]


def test_qr20_retries_after_server_error_and_succeeds(tmp_path: Path) -> None:
    payload = _make_package_files()
    attempts: dict[str, int] = {}

    def flaky(path: str) -> tuple[int, dict[str, str], bytes]:
        name = path.removeprefix("/pkg/")
        attempts[name] = attempts.get(name, 0) + 1
        if name == "tiles.tar" and attempts[name] == 1:
            return 503, {}, b"temporary failure"
        if name in payload:
            return 200, {}, payload[name]
        return 404, {}, b"not found"

    with _serve(flaky) as base:
        pkg = ensure_package(tmp_path, f"{base}/pkg/manifest.json", retry_delays=(0.0, 0.0))
    assert attempts["tiles.tar"] == 2
    assert (pkg / "tiles.tar").read_bytes() == payload["tiles.tar"]


def test_qr20_a_transfer_that_breaks_off_is_tried_again(tmp_path: Path) -> None:
    payload = _make_package_files()
    broken = {"tiles.tar"}

    def handle(path: str) -> tuple[int, dict[str, str], bytes]:
        name = path.removeprefix("/pkg/")
        if name in broken:
            broken.remove(name)
            return 200, {"Transfer-Encoding": "chunked"}, b"ff\r\nonly a part"
        return 200, {}, payload[name]

    with _serve(handle) as base:
        ensure_package(tmp_path, f"{base}/pkg/manifest.json", retry_delays=(0.0, 0.0))
    assert not broken


def test_qr20_server_down_raises_error(tmp_path: Path) -> None:
    # Bind and close a port so connecting immediately fails with connection refused.
    with _serve(lambda _p: (200, {}, b"")) as base:
        dead_url = f"{base}/pkg/manifest.json"
    with pytest.raises(MapPackageError):
        ensure_package(tmp_path, dead_url, timeout=2.0, retry_delays=(0.0, 0.0))


def test_qr20_corrupt_local_package_is_replaced_only_when_new_verified(tmp_path: Path) -> None:
    payload = _make_package_files()
    corrupt_dir = _write_package(tmp_path / "map", payload)
    (corrupt_dir / "places.json").write_bytes(b"corrupt")

    # Failed download must leave existing corrupt dir intact (not deleted mid-flight)
    bad_payload = dict(payload)
    bad_payload["tiles.tar"] = b"short"
    with _serve(_static_handler(bad_payload)) as base, pytest.raises(MapPackageError):
        ensure_package(tmp_path, f"{base}/pkg/manifest.json", retry_delays=(0.0, 0.0))
    assert (corrupt_dir / "places.json").read_bytes() == b"corrupt"

    # Good download replaces it cleanly
    with _serve(_static_handler(payload)) as base:
        pkg = ensure_package(tmp_path, f"{base}/pkg/manifest.json", retry_delays=(0.0, 0.0))
    assert (pkg / "places.json").read_bytes() == payload["places.json"]


def test_qr20_two_loaders_at_once_share_lock(tmp_path: Path) -> None:
    payload = _make_package_files()
    hits = {"manifest.json": 0}
    lock = threading.Lock()
    entered = threading.Event()
    release = threading.Event()

    def slow_first(path: str) -> tuple[int, dict[str, str], bytes]:
        name = path.removeprefix("/pkg/")
        if name == "manifest.json":
            with lock:
                hits["manifest.json"] += 1
                first = hits["manifest.json"] == 1
            if first:
                entered.set()
                release.wait(timeout=5.0)
        if name in payload:
            return 200, {}, payload[name]
        return 404, {}, b"not found"

    results: list[Path] = []
    errors: list[Exception] = []

    with _serve(slow_first) as base:
        url = f"{base}/pkg/manifest.json"

        def worker() -> None:
            try:
                results.append(ensure_package(tmp_path, url, retry_delays=(0.0, 0.0)))
            except Exception as exc:
                errors.append(exc)

        t1 = threading.Thread(target=worker)
        t2 = threading.Thread(target=worker)
        t1.start()
        assert entered.wait(timeout=5.0)
        t2.start()
        release.set()
        t1.join(timeout=10.0)
        t2.join(timeout=10.0)

    assert not errors
    assert results == [tmp_path / "map", tmp_path / "map"]
    # Second loader re-checked after acquiring lock and skipped downloading.
    assert hits["manifest.json"] == 1


def test_qr20_read_only_valid_package_works_without_writing(tmp_path: Path) -> None:
    payload = _make_package_files()
    pkg_dir = _write_package(tmp_path / "map", payload)
    for child in pkg_dir.iterdir():
        os.chmod(child, 0o444)
    os.chmod(pkg_dir, 0o555)
    os.chmod(tmp_path, 0o555)
    try:
        result = ensure_package(tmp_path, None)
        assert result == pkg_dir
        assert not (tmp_path / "map.lock").exists()
    finally:
        os.chmod(tmp_path, 0o755)
        os.chmod(pkg_dir, 0o755)
        for child in pkg_dir.iterdir():
            os.chmod(child, 0o644)


def test_qr20_no_url_and_missing_package_raises_clear_error(tmp_path: Path) -> None:
    with pytest.raises(MapPackageError, match=r"make map|URL|url"):
        ensure_package(tmp_path, None)


def test_qr20_non_http_url_is_refused(tmp_path: Path) -> None:
    with pytest.raises(MapPackageError, match="http"):
        ensure_package(tmp_path, "file:///etc/passwd")


def test_qr20_files_resolved_relative_to_given_url_not_redirect_target(tmp_path: Path) -> None:
    payload = _make_package_files()

    def redirecting(path: str) -> tuple[int, dict[str, str], bytes]:
        if path == "/release/manifest.json":
            return 302, {"Location": "/cdn/elsewhere/manifest-blob"}, b""
        if path == "/cdn/elsewhere/manifest-blob":
            return 200, {}, payload["manifest.json"]
        if path.startswith("/release/"):
            name = path.removeprefix("/release/")
            if name in payload:
                return 200, {}, payload[name]
        return 404, {}, b"not found"

    with _serve(redirecting) as base:
        pkg = ensure_package(tmp_path, f"{base}/release/manifest.json", retry_delays=(0.0, 0.0))
    assert (pkg / "tiles.tar").read_bytes() == payload["tiles.tar"]


def test_qr20_an_encrypted_download_never_goes_on_unencrypted() -> None:
    def redirected(url: str, to: str) -> urllib.request.Request | None:
        request = urllib.request.Request(url)
        return _SafeRedirectHandler().redirect_request(request, None, 302, "", {}, to)

    with pytest.raises(MapPackageError, match="https to http"):
        redirected("https://example.org/a", "http://example.org/b")
    for url, to in (("https", "https"), ("http", "http"), ("http", "https")):
        assert redirected(f"{url}://example.org/a", f"{to}://example.org/b")


def test_qr20_insufficient_disk_space_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = _make_package_files()
    usage_type = type(shutil.disk_usage(tmp_path))
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: usage_type(total=1000, used=990, free=10))
    with (
        _serve(_static_handler(payload)) as base,
        pytest.raises(MapPackageError, match=r"disk space|bytes|MB"),
    ):
        ensure_package(tmp_path, f"{base}/pkg/manifest.json", retry_delays=(0.0, 0.0))


def test_qr20_an_unwritable_volume_is_named(tmp_path: Path) -> None:
    os.chmod(tmp_path, 0o555)
    try:
        with pytest.raises(MapPackageError, match=r"map\.lock"):
            ensure_package(tmp_path, "http://127.0.0.1:9/manifest.json")
    finally:
        os.chmod(tmp_path, 0o755)


def test_qr20_an_unreadable_package_is_replaced(tmp_path: Path) -> None:
    payload = _make_package_files()
    package = _write_package(tmp_path / "map", payload)
    os.chmod(package / "places.json", 0)
    with _serve(_static_handler(payload)) as base:
        ensure_package(tmp_path, f"{base}/pkg/manifest.json", retry_delays=())
    assert (package / "places.json").read_bytes() == payload["places.json"]


def test_qr20_a_bad_package_fails_before_the_largest_file(tmp_path: Path) -> None:
    payload = _make_package_files()
    asked: list[str] = []
    serve = _static_handler({**payload, "places.json": b"x" * len(payload["places.json"])})

    def handle(path: str) -> tuple[int, dict[str, str], bytes]:
        asked.append(path)
        return serve(path)

    with _serve(handle) as base, pytest.raises(MapPackageError):
        ensure_package(tmp_path, f"{base}/pkg/manifest.json", retry_delays=())
    assert "/pkg/tiles.tar" not in asked
