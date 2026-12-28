"""Manifest schema, untrusted-input validation, and package verification (stdlib only)."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MANIFEST_FORMAT = 4
MANIFEST_NAME = "manifest.json"
MAX_MANIFEST_BYTES = 1_048_576
REQUIRED_FILES = frozenset(
    {"tiles.tar", "heights.bin", "tunnels.json", "places.json", "border.json"}
)
_HEX_CHARS = frozenset("0123456789abcdefABCDEF")
OPTIONAL_FILES = frozenset({"exits.json"})  # Not in packages from before 28 December 2026
_CHUNK_SIZE = 256 * 1024


class MapPackageError(Exception):
    """Raised when a map package is missing, invalid, corrupt, or cannot be built/loaded."""


@dataclass(frozen=True, slots=True)
class SourceInfo:
    name: str
    url: str
    date: str
    licence: str
    credit: str


@dataclass(frozen=True, slots=True)
class HeightGrid:
    columns: int
    rows: int
    west: float
    south: float
    cell: float
    nodata: int


@dataclass(frozen=True, slots=True)
class FileEntry:
    size: int
    sha256: str


@dataclass(frozen=True, slots=True)
class Manifest:
    format: int
    built: str
    sources: tuple[SourceInfo, ...]
    heights: HeightGrid
    files: dict[str, FileEntry]


def _require_int(obj: dict[str, Any], key: str) -> int:
    val = obj.get(key)
    if type(val) is not int:
        raise MapPackageError(f"manifest field '{key}' must be an integer")
    return val


def _require_float(obj: dict[str, Any], key: str) -> float:
    val = obj.get(key)
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise MapPackageError(f"manifest field '{key}' must be a finite number")
    return float(val)


def _require_str(obj: dict[str, Any], key: str, *, allow_empty: bool = False) -> str:
    val = obj.get(key)
    if not isinstance(val, str) or (not allow_empty and not val):
        raise MapPackageError(f"manifest field '{key}' must be a string")
    return val


def parse_manifest(raw: bytes) -> Manifest:
    """Validate and parse manifest.json bytes as untrusted input."""
    if len(raw) > MAX_MANIFEST_BYTES:
        raise MapPackageError(f"manifest exceeds maximum size of {MAX_MANIFEST_BYTES} bytes")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MapPackageError(f"invalid manifest JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise MapPackageError("manifest root must be a JSON object")

    fmt = _require_int(data, "format")
    if fmt != MANIFEST_FORMAT:
        raise MapPackageError(
            f"unsupported manifest format {fmt}, expected {MANIFEST_FORMAT}. "
            "This version of Dryline needs a new map package, see HOSTING.md"
        )

    built = _require_str(data, "built")

    raw_sources = data.get("sources")
    if not isinstance(raw_sources, list):
        raise MapPackageError("manifest field 'sources' must be a list")
    sources: list[SourceInfo] = []
    for item in raw_sources:
        if not isinstance(item, dict):
            raise MapPackageError("each manifest source must be an object")
        sources.append(
            SourceInfo(
                name=_require_str(item, "name"),
                url=_require_str(item, "url"),
                date=_require_str(item, "date", allow_empty=True),
                licence=_require_str(item, "licence"),
                credit=_require_str(item, "credit"),
            )
        )

    raw_heights = data.get("heights")
    if not isinstance(raw_heights, dict):
        raise MapPackageError("manifest field 'heights' must be an object")
    columns = _require_int(raw_heights, "columns")
    rows = _require_int(raw_heights, "rows")
    if columns <= 0 or rows <= 0:
        raise MapPackageError("manifest heights columns and rows must be positive")
    west = _require_float(raw_heights, "west")
    south = _require_float(raw_heights, "south")
    cell = _require_float(raw_heights, "cell")
    if cell <= 0:
        raise MapPackageError("manifest heights cell size must be positive")
    nodata = _require_int(raw_heights, "nodata")
    if not (-32768 <= nodata <= 32767):
        raise MapPackageError("manifest heights nodata must fit in int16")
    heights = HeightGrid(
        columns=columns, rows=rows, west=west, south=south, cell=cell, nodata=nodata
    )

    raw_files = data.get("files")
    if not isinstance(raw_files, dict):
        raise MapPackageError("manifest field 'files' must be an object")
    if set(raw_files) - OPTIONAL_FILES != REQUIRED_FILES:
        raise MapPackageError(f"manifest 'files' must contain exactly {sorted(REQUIRED_FILES)}")

    files: dict[str, FileEntry] = {}
    for name, entry in raw_files.items():
        if not isinstance(entry, dict):
            raise MapPackageError(f"manifest file entry '{name}' must be an object")
        size = _require_int(entry, "size")
        if size <= 0:
            raise MapPackageError(f"manifest file '{name}' size must be a positive integer")
        sha = _require_str(entry, "sha256")
        if len(sha) != 64 or not all(ch in _HEX_CHARS for ch in sha):
            raise MapPackageError(f"manifest file '{name}' sha256 must be 64 hex digits")
        files[name] = FileEntry(size=size, sha256=sha.lower())

    expected_heights_bytes = columns * rows * 2
    if files["heights.bin"].size != expected_heights_bytes:
        raise MapPackageError(
            f"manifest heights.bin size ({files['heights.bin'].size}) does not match "
            f"grid dimensions ({expected_heights_bytes})"
        )

    return Manifest(
        format=fmt,
        built=built,
        sources=tuple(sources),
        heights=heights,
        files=files,
    )


def sha256_file(path: Path) -> tuple[int, str]:
    """Stream a file in chunks and return (size_bytes, sha256_hex)."""
    hasher = hashlib.sha256()
    total = 0
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK_SIZE):
            total += len(chunk)
            hasher.update(chunk)
    return total, hasher.hexdigest()


def verify_package(package_dir: Path) -> Manifest:
    """Verify a package directory is complete and unaltered without writing anything."""
    manifest_path = package_dir / MANIFEST_NAME
    if not manifest_path.is_file():
        raise MapPackageError(f"missing {MANIFEST_NAME} in {package_dir}")
    manifest_size = manifest_path.stat().st_size
    if manifest_size > MAX_MANIFEST_BYTES:
        raise MapPackageError(f"{MANIFEST_NAME} exceeds maximum size of {MAX_MANIFEST_BYTES} bytes")
    manifest = parse_manifest(manifest_path.read_bytes())

    for name, entry in manifest.files.items():
        file_path = package_dir / name
        if not file_path.is_file():
            raise MapPackageError(f"missing required package file '{name}'")
        actual_size = file_path.stat().st_size
        if actual_size != entry.size:
            raise MapPackageError(
                f"package file '{name}' size mismatch: expected {entry.size}, got {actual_size}"
            )
        _, actual_sha = sha256_file(file_path)
        if actual_sha != entry.sha256:
            raise MapPackageError(f"package file '{name}' sha256 checksum mismatch")

    return manifest
