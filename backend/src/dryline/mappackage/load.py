"""Runtime map-package loader and verifier (QR20, stdlib only)."""

from __future__ import annotations

import fcntl
import hashlib
import http.client
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from dryline.mappackage.manifest import (
    MANIFEST_NAME,
    MAX_MANIFEST_BYTES,
    FileEntry,
    MapPackageError,
    parse_manifest,
    verify_package,
)

_CHUNK_SIZE = 256 * 1024
_ALLOWED_SCHEMES = frozenset({"http", "https"})


def _validate_url(url: str) -> None:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in _ALLOWED_SCHEMES or not parsed.netloc:
        raise MapPackageError(f"map package URL must use http or https: {url!r}")


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Allow HTTP redirects only to http/https URLs, and never from https to http."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        _validate_url(newurl)
        # The checksums come from the same place, so they wouldn't show a swapped package.
        if req.type == "https" and urllib.parse.urlsplit(newurl).scheme != "https":
            raise _NonRetryableError("the map package can't be redirected from https to http")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _NonRetryableError(MapPackageError):
    """Integrity or client error that should not be retried."""


def _open_url(url: str, timeout: float) -> Any:
    _validate_url(url)
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    req = urllib.request.Request(url, headers={"User-Agent": "dryline-mappackage/1"})
    return opener.open(req, timeout=timeout)


def _fetch_manifest(url: str, timeout: float, retry_delays: tuple[float, ...]) -> bytes:
    attempts = 1 + len(retry_delays)
    last_err: Exception | None = None
    for attempt in range(attempts):
        try:
            with _open_url(url, timeout) as resp:
                buf = bytearray()
                while chunk := resp.read(_CHUNK_SIZE):
                    buf.extend(chunk)
                    if len(buf) > MAX_MANIFEST_BYTES:
                        raise _NonRetryableError(
                            f"manifest exceeds maximum size of {MAX_MANIFEST_BYTES} bytes"
                        )
                return bytes(buf)
        except _NonRetryableError:
            raise
        except urllib.error.HTTPError as exc:
            last_err = exc
            if 400 <= exc.code < 500:
                raise MapPackageError(f"failed to fetch manifest: HTTP {exc.code}") from exc
        except (OSError, http.client.HTTPException) as exc:
            last_err = exc

        if attempt < len(retry_delays) and retry_delays[attempt] > 0:
            time.sleep(retry_delays[attempt])

    raise MapPackageError(f"failed to download manifest after {attempts} attempts: {last_err}")


def _download_file(
    url: str,
    dest: Path,
    entry: FileEntry,
    timeout: float,
    retry_delays: tuple[float, ...],
) -> None:
    attempts = 1 + len(retry_delays)
    last_err: Exception | None = None
    for attempt in range(attempts):
        try:
            with _open_url(url, timeout) as resp, dest.open("wb") as out:
                hasher = hashlib.sha256()
                received = 0
                while chunk := resp.read(_CHUNK_SIZE):
                    received += len(chunk)
                    if received > entry.size:
                        raise _NonRetryableError(
                            f"file '{dest.name}' exceeds declared size of {entry.size} bytes"
                        )
                    out.write(chunk)
                    hasher.update(chunk)
            if received != entry.size:
                raise MapPackageError(
                    f"file '{dest.name}' truncated: expected {entry.size} bytes, got {received}"
                )
            digest = hasher.hexdigest()
            if digest != entry.sha256:
                raise _NonRetryableError(f"file '{dest.name}' sha256 checksum mismatch")
            return
        except _NonRetryableError:
            if dest.exists():
                dest.unlink()
            raise
        except urllib.error.HTTPError as exc:
            last_err = exc
            if 400 <= exc.code < 500:
                raise MapPackageError(f"failed to fetch '{dest.name}': HTTP {exc.code}") from exc
        except (OSError, http.client.HTTPException, MapPackageError) as exc:
            last_err = exc

        if dest.exists():
            dest.unlink()
        if attempt < len(retry_delays) and retry_delays[attempt] > 0:
            time.sleep(retry_delays[attempt])

    raise MapPackageError(f"failed to download '{dest.name}' after {attempts} attempts: {last_err}")


def _swap_into_place(part_dir: Path, pkg_dir: Path, old_dir: Path) -> None:
    if not pkg_dir.exists():
        part_dir.rename(pkg_dir)
        return
    pkg_dir.rename(old_dir)
    try:
        part_dir.rename(pkg_dir)
    except Exception:
        old_dir.rename(pkg_dir)
        raise
    shutil.rmtree(old_dir, ignore_errors=True)


def ensure_package(
    data_dir: Path,
    url: str | None,
    *,
    timeout: float = 30.0,
    retry_delays: tuple[float, ...] = (1.0, 3.0),
) -> Path:
    """Return a verified map package directory, downloading it if missing or corrupt."""
    try:
        return _ensure_package(data_dir, url, timeout, retry_delays)
    except OSError as exc:  # Such as a full disk, or a volume that belongs to another user.
        raise MapPackageError(f"can't use {exc.filename or data_dir}: {exc.strerror}") from exc


def _ensure_package(
    data_dir: Path, url: str | None, timeout: float, retry_delays: tuple[float, ...]
) -> Path:
    pkg_dir = data_dir / "map"

    # Fast, strictly read-only path so a shared read-only volume works without writes.
    try:
        verify_package(pkg_dir)
        return pkg_dir
    except (MapPackageError, OSError) as initial_err:
        if not url:
            raise MapPackageError(
                f"map package at {pkg_dir} is missing or invalid ({initial_err}); "
                "build one with 'make map' or set MAP_PACKAGE_URL"
            ) from initial_err

    _validate_url(url)
    data_dir.mkdir(parents=True, exist_ok=True)
    lock_path = data_dir / "map.lock"

    with lock_path.open("a+b") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            # Another instance sharing the volume may have finished while we waited.
            try:
                verify_package(pkg_dir)
                return pkg_dir
            except (MapPackageError, OSError):
                pass

            part_dir = data_dir / "map.part"
            old_dir = data_dir / "map.old"
            if part_dir.exists():
                shutil.rmtree(part_dir)
            if old_dir.exists():
                shutil.rmtree(old_dir)

            manifest_bytes = _fetch_manifest(url, timeout, retry_delays)
            manifest = parse_manifest(manifest_bytes)

            needed = len(manifest_bytes) + sum(e.size for e in manifest.files.values())
            free = shutil.disk_usage(data_dir).free
            if free < needed:
                raise MapPackageError(
                    f"not enough free disk space in {data_dir}: "
                    f"need {needed} bytes ({needed / (1024 * 1024):.1f} MB), "
                    f"have {free} bytes ({free / (1024 * 1024):.1f} MB)"
                )

            part_dir.mkdir(parents=True, exist_ok=False)
            try:
                (part_dir / MANIFEST_NAME).write_bytes(manifest_bytes)
                # Smallest first, so a bad package fails before the 660 MB file.
                for filename, entry in sorted(manifest.files.items(), key=lambda f: f[1].size):
                    file_url = urllib.parse.urljoin(url, filename)
                    _download_file(file_url, part_dir / filename, entry, timeout, retry_delays)
                verify_package(part_dir)
                _swap_into_place(part_dir, pkg_dir, old_dir)
            except Exception:
                if part_dir.exists():
                    shutil.rmtree(part_dir, ignore_errors=True)
                raise

            return pkg_dir
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
