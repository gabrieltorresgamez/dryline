"""Read and strictly validate curated content TOML files and folders (FR31, FR32, FR33)."""

from __future__ import annotations

import datetime
import math
import os
import re
import tomllib
import urllib.parse
from collections.abc import Mapping
from pathlib import Path
from typing import Any, TypeGuard
from zoneinfo import ZoneInfo

from dryline.core.bans import WEEKDAYS, Ban
from dryline.core.closures import PASS_METRES
from dryline.core.content import (
    Content,
    Loop,
    Pass,
    PassState,
    PassStatus,
    Waypoint,
    distance_metres,
    is_valid_open_expiry,
)
from dryline.core.routing import Point

MAX_FILE_BYTES = 64 * 1024
MAX_FILES = 500
LON_MIN, LON_MAX = 5.9, 10.6
LAT_MIN, LAT_MAX = 45.7, 47.9
MIN_WAYPOINTS = 3
MAX_WAYPOINTS = 20
MOST_METRES = 2000.0  # From a pass to a closure that closes it
_SAME_PLACE_METRES = 1.0
_SWITZERLAND = ZoneInfo("Europe/Zurich")

_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_PASS_KEYS = frozenset({"name", "lon", "lat", "status", "closure_metres", "ban"})
_STATUS_KEYS = frozenset({"state", "source", "date", "expires"})
_BAN_KEYS = frozenset({"days", "holidays", "months", "from", "until", "source", "date"})
_LOOP_KEYS = frozenset({"name", "description", "draft", "passes", "waypoints"})
_WAYPOINT_KEYS = frozenset({"name", "lon", "lat"})


class ContentError(Exception):
    """One or more problems found in curated content or while loading it."""


class TemporaryContentError(ContentError):
    """The content couldn't be read this time. It says nothing about the content itself."""


def _is_number(value: Any) -> TypeGuard[int | float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_date(value: Any) -> TypeGuard[datetime.date]:
    return isinstance(value, datetime.date) and not isinstance(value, datetime.datetime)


def _check_non_empty_str(
    table: Mapping[str, Any], key: str, path: str, problems: list[str], prefix: str = ""
) -> str | None:
    label = f"{prefix}{key}"
    if key not in table:
        problems.append(f"{path}: missing required field '{label}'")
        return None
    val = table[key]
    if not isinstance(val, str) or not val.strip():
        problems.append(f"{path}: '{label}' must be a non-empty string")
        return None
    return val


def _check_point(
    table: Mapping[str, Any], path: str, problems: list[str], prefix: str = ""
) -> Point | None:
    lon_val = table.get("lon")
    lat_val = table.get("lat")
    ok = True

    if "lon" not in table:
        problems.append(f"{path}: missing required field '{prefix}lon'")
        ok = False
    elif not _is_number(lon_val):
        problems.append(f"{path}: '{prefix}lon' must be a finite number")
        ok = False
    elif not (LON_MIN <= float(lon_val) <= LON_MAX):
        problems.append(f"{path}: '{prefix}lon' must be between {LON_MIN} and {LON_MAX}")
        ok = False

    if "lat" not in table:
        problems.append(f"{path}: missing required field '{prefix}lat'")
        ok = False
    elif not _is_number(lat_val):
        problems.append(f"{path}: '{prefix}lat' must be a finite number")
        ok = False
    elif not (LAT_MIN <= float(lat_val) <= LAT_MAX):
        problems.append(f"{path}: '{prefix}lat' must be between {LAT_MIN} and {LAT_MAX}")
        ok = False

    if not ok:
        return None
    assert _is_number(lon_val) and _is_number(lat_val)
    return Point(lon=float(lon_val), lat=float(lat_val))


def _check_unknown_keys(
    table: Mapping[str, Any],
    allowed: frozenset[str],
    path: str,
    problems: list[str],
    prefix: str = "",
) -> None:
    for key in sorted(set(table) - allowed):
        problems.append(f"{path}: unknown field '{prefix}{key}'")


def _is_http_url(url: str) -> bool:
    if any(ch.isspace() or ord(ch) < 32 for ch in url):
        return False
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _parse_toml(path: str, raw: bytes, problems: list[str]) -> dict[str, Any] | None:
    if len(raw) > MAX_FILE_BYTES:
        problems.append(f"{path}: file exceeds {MAX_FILE_BYTES} bytes")
        return None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        problems.append(f"{path}: invalid UTF-8 ({exc.reason})")
        return None
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        problems.append(f"{path}: invalid TOML ({exc})")
        return None
    return data


def _check_source(
    table: Mapping[str, Any], path: str, problems: list[str], prefix: str
) -> tuple[str | None, datetime.date | None]:
    """Where it is from, and when that was read."""
    source = _check_non_empty_str(table, "source", path, problems, prefix=prefix)
    if source is not None and not _is_http_url(source):
        problems.append(f"{path}: '{prefix}source' must be an http(s) URL")

    read = table.get("date")
    if "date" not in table:
        problems.append(f"{path}: missing required field '{prefix}date'")
    elif not _is_date(read):
        problems.append(f"{path}: '{prefix}date' must be a TOML date")
    elif read > datetime.date.today() + datetime.timedelta(days=1):
        # One day of room, because the server's clock can be on another time zone.
        problems.append(
            f"{path}: '{prefix}date' is in the future, so nobody can have read the source"
        )
    else:
        return source, read
    return source, None


def _parse_ban(table: Any, path: str, problems: list[str]) -> Ban | None:
    if not isinstance(table, dict):
        problems.append(f"{path}: 'ban' must be a table")
        return None

    before = len(problems)
    _check_unknown_keys(table, _BAN_KEYS, path, problems, prefix="ban.")

    days = table.get("days", [])
    if not isinstance(days, list) or any(one not in WEEKDAYS for one in days):
        problems.append(f"{path}: 'ban.days' must be a list of days such as 'Sunday'")
        days = []
    holidays = table.get("holidays", False)
    if not isinstance(holidays, bool):
        problems.append(f"{path}: 'ban.holidays' must be a boolean")
    elif not days and not holidays:
        problems.append(f"{path}: 'ban' needs 'days' or 'holidays'")

    months = table.get("months", [])
    if not isinstance(months, list) or any(
        not isinstance(one, int) or isinstance(one, bool) or not 1 <= one <= 12 for one in months
    ):
        problems.append(f"{path}: 'ban.months' must be a list of numbers from 1 to 12")
        months = []

    starts, ends = table.get("from"), table.get("until")
    if (starts is None) != (ends is None):
        problems.append(f"{path}: 'ban.from' and 'ban.until' belong together")
    elif starts is not None and not (
        isinstance(starts, datetime.time) and isinstance(ends, datetime.time) and starts < ends
    ):
        problems.append(f"{path}: 'ban.from' and 'ban.until' must be times on the same day")

    source, read = _check_source(table, path, problems, "ban.")
    if len(problems) > before or source is None or read is None:
        return None
    return Ban(
        weekdays=tuple(i for i, one in enumerate(WEEKDAYS) if one in days),
        holidays=holidays,
        months=tuple(sorted(set(months))),
        starts=starts,
        ends=ends,
        source=source,
        date=read,
        zone=_SWITZERLAND,
    )


def _parse_status(table: Any, path: str, problems: list[str]) -> PassStatus | None:
    if not isinstance(table, dict):
        problems.append(f"{path}: 'status' must be a table")
        return None

    before = len(problems)
    _check_unknown_keys(table, _STATUS_KEYS, path, problems, prefix="status.")

    state_raw = table.get("state")
    state: PassState | None = None
    if "state" not in table:
        problems.append(f"{path}: missing required field 'status.state'")
    elif state_raw == "open":
        state = "open"
    elif state_raw == "closed":
        state = "closed"
    else:
        problems.append(f"{path}: 'status.state' must be 'open' or 'closed'")

    source, issued = _check_source(table, path, problems, "status.")

    expires: datetime.date | None = None
    if state == "open":
        if "expires" not in table:
            problems.append(f"{path}: 'status.expires' is required when status.state is 'open'")
        elif not _is_date(table["expires"]):
            problems.append(f"{path}: 'status.expires' must be a TOML date")
        else:
            expires = table["expires"]
            if issued is not None and not is_valid_open_expiry(issued, expires):
                problems.append(
                    f"{path}: 'status.expires' exceeds the FR33 limit "
                    "(at most 30 days within June to September, 7 days otherwise)"
                )
    elif state == "closed":
        if "expires" in table:
            problems.append(
                f"{path}: 'status.expires' is not allowed when status.state is 'closed'"
            )
    elif "expires" in table and not _is_date(table["expires"]):
        problems.append(f"{path}: 'status.expires' must be a TOML date")

    if len(problems) > before or state is None or source is None or issued is None:
        return None
    return PassStatus(state=state, source=source, date=issued, expires=expires)


def _parse_pass(pass_id: str, path: str, raw: bytes, problems: list[str]) -> Pass | None:
    data = _parse_toml(path, raw, problems)
    if data is None:
        return None

    before = len(problems)
    _check_unknown_keys(data, _PASS_KEYS, path, problems)
    name = _check_non_empty_str(data, "name", path, problems)
    point = _check_point(data, path, problems)

    status: PassStatus | None = None
    if "status" in data:
        status = _parse_status(data["status"], path, problems)
    ban = _parse_ban(data["ban"], path, problems) if "ban" in data else None

    metres = data.get("closure_metres")
    if metres is not None and not (_is_number(metres) and PASS_METRES < metres <= MOST_METRES):
        problems.append(
            f"{path}: 'closure_metres' must be more than {PASS_METRES:.0f} "
            f"and at most {MOST_METRES:.0f}"
        )

    if len(problems) > before or name is None or point is None:
        return None
    return Pass(id=pass_id, name=name, point=point, status=status, closure_metres=metres, ban=ban)


def _parse_loop(loop_id: str, path: str, raw: bytes, problems: list[str]) -> Loop | None:
    data = _parse_toml(path, raw, problems)
    if data is None:
        return None

    before = len(problems)
    _check_unknown_keys(data, _LOOP_KEYS, path, problems)
    name = _check_non_empty_str(data, "name", path, problems)
    description = _check_non_empty_str(data, "description", path, problems)

    draft: bool | None = None
    if "draft" not in data:
        problems.append(f"{path}: missing required field 'draft'")
    elif not isinstance(data["draft"], bool):
        problems.append(f"{path}: 'draft' must be a boolean")
    else:
        draft = data["draft"]

    passes_list: list[str] = []
    if "passes" not in data:
        problems.append(f"{path}: missing required field 'passes'")
    elif not isinstance(data["passes"], list) or len(data["passes"]) < 1:
        problems.append(f"{path}: 'passes' must be a non-empty list of pass ids")
    else:
        for idx, item in enumerate(data["passes"]):
            if not isinstance(item, str) or not item.strip():
                problems.append(f"{path}: 'passes[{idx}]' must be a non-empty string")
            elif item in passes_list:
                problems.append(f"{path}: 'passes' names '{item}' twice")
            else:
                passes_list.append(item)

    waypoints: list[Waypoint] = []
    if "waypoints" not in data:
        problems.append(f"{path}: missing required field 'waypoints'")
    elif not isinstance(data["waypoints"], list):
        problems.append(f"{path}: 'waypoints' must be a list of tables")
    else:
        raw_wps = data["waypoints"]
        if not (MIN_WAYPOINTS <= len(raw_wps) <= MAX_WAYPOINTS):
            problems.append(
                f"{path}: 'waypoints' must have between {MIN_WAYPOINTS} and {MAX_WAYPOINTS} entries"
            )
        for idx, item in enumerate(raw_wps):
            prefix = f"waypoints[{idx}]."
            if not isinstance(item, dict):
                problems.append(f"{path}: 'waypoints[{idx}]' must be a table")
                continue
            _check_unknown_keys(item, _WAYPOINT_KEYS, path, problems, prefix=prefix)
            wp_name = _check_non_empty_str(item, "name", path, problems, prefix=prefix)
            wp_point = _check_point(item, path, problems, prefix=prefix)
            if wp_name is not None and wp_point is not None:
                waypoints.append(Waypoint(name=wp_name, point=wp_point))

        if len(waypoints) == len(raw_wps) and len(waypoints) >= 2:
            for idx in range(len(waypoints)):
                nxt = (idx + 1) % len(waypoints)
                if distance_metres(waypoints[idx].point, waypoints[nxt].point) < _SAME_PLACE_METRES:
                    problems.append(
                        f"{path}: neighbouring waypoints {idx} and {nxt} are at the same place"
                    )

    if len(problems) > before or name is None or description is None or draft is None:
        return None
    return Loop(
        id=loop_id,
        name=name,
        description=description,
        draft=draft,
        passes=tuple(passes_list),
        waypoints=tuple(waypoints),
    )


def _classify_path(path: str) -> tuple[str, str] | None:
    """Return ('readme', ''), ('pass', id), ('loop', id), or None if unexpected."""
    if not path or path.startswith("/") or "\\" in path:
        return None
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    if parts[-1] == "README.md":
        return ("readme", "")
    if len(parts) != 2 or not parts[1].endswith(".toml"):
        return None
    folder, filename = parts
    item_id = filename[:-5]
    if not _ID_RE.match(item_id):
        return None
    if folder == "passes":
        return ("pass", item_id)
    if folder == "loops":
        return ("loop", item_id)
    return None


def read_content(files: Mapping[str, bytes]) -> Content:
    """Validate and parse a mapping of paths relative to `content/` into a `Content` object."""
    problems: list[str] = []
    if len(files) > MAX_FILES:
        problems.append(f"content: too many files ({len(files)} exceeds limit of {MAX_FILES})")
        raise ContentError("\n".join(problems))

    pass_files: list[tuple[str, str, bytes]] = []
    loop_files: list[tuple[str, str, bytes]] = []

    for path in sorted(files):
        raw = files[path]
        kind = _classify_path(path)
        if kind is None:
            problems.append(f"{path}: unexpected file or invalid id")
            continue
        category, item_id = kind
        if category == "readme":
            continue
        if category == "pass":
            pass_files.append((item_id, path, raw))
        else:
            loop_files.append((item_id, path, raw))

    if not pass_files and not loop_files:
        problems.append("content: no files found under 'loops/' or 'passes/'")

    passes: dict[str, Pass] = {}
    pass_names: dict[str, str] = {}
    for pass_id, path, raw in pass_files:
        parsed_pass = _parse_pass(pass_id, path, raw, problems)
        if parsed_pass is None:
            continue
        key = parsed_pass.name.strip().casefold()
        if key in pass_names:
            problems.append(
                f"{path}: duplicate pass name '{parsed_pass.name}' (already in {pass_names[key]})"
            )
        else:
            pass_names[key] = path
        passes[pass_id] = parsed_pass

    loops: dict[str, Loop] = {}
    loop_names: dict[str, str] = {}
    for loop_id, path, raw in loop_files:
        parsed_loop = _parse_loop(loop_id, path, raw, problems)
        if parsed_loop is None:
            continue
        key = parsed_loop.name.strip().casefold()
        if key in loop_names:
            problems.append(
                f"{path}: duplicate loop name '{parsed_loop.name}' (already in {loop_names[key]})"
            )
        else:
            loop_names[key] = path
        for pass_id in parsed_loop.passes:
            if pass_id not in passes:
                problems.append(f"{path}: unknown pass id '{pass_id}'")
        loops[loop_id] = parsed_loop

    if problems:
        raise ContentError("\n".join(problems))
    return Content(loops=loops, passes=passes)


def read_folder(path: Path) -> Content:
    """Read and validate a content directory on disk without following symbolic links."""
    if path.is_symlink():
        raise ContentError(f"{path}: content folder must not be a symbolic link")
    if not path.is_dir():
        raise ContentError(f"{path}: content folder does not exist or is not a directory")

    files: dict[str, bytes] = {}
    problems: list[str] = []

    def walk(directory: Path, prefix: str) -> None:
        try:
            entries = sorted(os.scandir(directory), key=lambda e: e.name)
        except OSError as exc:
            problems.append(f"{prefix or '.'}: cannot read directory ({exc.strerror})")
            return

        for entry in entries:
            rel = f"{prefix}/{entry.name}" if prefix else entry.name
            if entry.is_symlink():
                problems.append(f"{rel}: symbolic links are not allowed")
                continue
            if entry.is_dir(follow_symlinks=False):
                walk(Path(entry.path), rel)
                continue
            if not entry.is_file(follow_symlinks=False):
                problems.append(f"{rel}: not a regular file")
                continue
            if len(files) >= MAX_FILES:
                problems.append(f"content: too many files (exceeds limit of {MAX_FILES})")
                return
            try:
                size = entry.stat(follow_symlinks=False).st_size
            except OSError as exc:
                problems.append(f"{rel}: cannot stat file ({exc.strerror})")
                continue
            if size > MAX_FILE_BYTES:
                problems.append(f"{rel}: file exceeds {MAX_FILE_BYTES} bytes")
                continue
            try:
                files[rel] = Path(entry.path).read_bytes()
            except OSError as exc:
                problems.append(f"{rel}: cannot read file ({exc.strerror})")

    walk(path, "")
    if problems:
        raise ContentError("\n".join(problems))
    return read_content(files)
