"""FEDRO DATEX II 2.2.3 closures, roadworks, and disruptions (FR21, FR23, QR9, QR11, QR18, C11).

The feed only ever adds closures. A pass missing from it is unknown, never open.
"""

from __future__ import annotations

import csv
import email.utils
import io
import logging
import math
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from itertools import product
from pathlib import PurePosixPath

from dryline.adapters.answers import (
    InvalidResponseError,
    ResponseTooLargeError,
    error_kind,
    parse_retry_after,
    read_limited,
)
from dryline.core.closures import Closure, Disruption, DisruptionKind
from dryline.core.content import distance_metres
from dryline.core.routing import Point

logger = logging.getLogger(__name__)

DEFAULT_TABLE_URL = (
    "https://data.opentransportdata.swiss/dataset/70c603be-92c8-4581-bab7-d97ab06bb490"
    "/resource/92268dac-e915-48e6-9b4e-8b7ca61192b6/download/tmc_location_codes_v7-6.zip"
)
FEED_URL = "https://api.opentransportdata.swiss/TDP/Soap_Datex2/TrafficSituations/Pull"
SOAP_ACTION = "http://opentransportdata.swiss/TDP/Soap_Datex2/Pull/v1/pullTrafficMessages"
USER_AGENT = "Dryline"

SOAP_BODY = (
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">'
    b"<soap:Body>"
    b'<d2LogicalModel xmlns="http://datex2.eu/schema/2/2_0" modelBaseVersion="2">'
    b"<exchange>"
    b"<supplierIdentification><country>ch</country>"
    b"<nationalIdentifier>FEDRO</nationalIdentifier></supplierIdentification>"
    b"<subscription><operatingMode>operatingMode1</operatingMode>"
    b"<subscriptionStartTime>2025-05-01T08:00:00.00+01:00</subscriptionStartTime>"
    b"<subscriptionState>active</subscriptionState>"
    b"<updateMethod>singleElementUpdate</updateMethod>"
    b"<target><address></address><protocol>http</protocol></target>"
    b"</subscription></exchange></d2LogicalModel></soap:Body></soap:Envelope>"
)

FULL_REFRESH_INTERVAL_S = 86_400.0
CHANGE_INTERVAL_S = 180.0  # With the overlap, FEDRO wants at most 5 minutes (C11).
IMS_OVERLAP_S = 110.0  # Our clock can be ahead of FEDRO's, and nothing may be skipped (FR21).
MAX_INCREMENTAL_GAP_S = 3_000.0
MAX_CALLS_PER_MINUTE = 5
FAILURE_PAUSE_S = 60.0
TABLE_RETRY_S = 300.0
MAX_PAUSE_S = 3_600.0
DEFAULT_HTTP_TIMEOUT_S = 15.0
MAX_DOWNLOAD_S = 30.0
MAX_FEED_DOWNLOAD_BYTES = 30 * 1024 * 1024
MAX_FEED_UNPACKED_BYTES = 30 * 1024 * 1024
MAX_TABLE_ZIP_BYTES = 10 * 1024 * 1024
MAX_TABLE_MEMBER_BYTES = 20 * 1024 * 1024
MAX_CHAIN_STEPS = 200
MAX_LINE_METRES = 60_000.0  # Two points farther apart aren't one stretch of road.
_CHUNK_SIZE = 64 * 1024

_CLOSURE_TYPES = frozenset({"roadClosed", "closedPermanentlyForTheWinter", "carriagewayClosures"})
# By the type of the record, and for some also by what it says. "Other" traffic problems only repeat
# the roadworks that they belong to.
_DISRUPTIONS: dict[str, DisruptionKind] = {
    "MaintenanceWorks": "works",
    "ConstructionWorks": "works",
    "contraflow": "works",
    "laneClosures": "works",
    "narrowLanes": "works",
    "newRoadworksLayout": "works",
    "singleAlternateLineTraffic": "works",
    "temporaryTrafficLights": "works",
    "queuingTraffic": "jam",
    "slowTraffic": "jam",
    "stationaryTraffic": "jam",
    "Accident": "hazard",
    "AnimalPresenceObstruction": "hazard",
    "DisturbanceActivity": "hazard",
    "EnvironmentalObstruction": "hazard",
    "GeneralObstruction": "hazard",
    "InfrastructureDamageObstruction": "hazard",
    "VehicleObstruction": "hazard",
    "WeatherRelatedRoadConditions": "hazard",
}
_KIND_TAGS = (
    "roadOrCarriagewayOrLaneManagementType",
    "generalNetworkManagementType",
    "abnormalTrafficType",
)
OPEN_END = timedelta(days=1)  # How long a jam or a hazard counts if nobody says when it ends.
_ACTIVE_VALIDITY = frozenset({"active", "definedByValidityTimeSpec"})
# Anything else, also an unknown type, counts as closed for motorcycles.
_OTHER_VEHICLES = frozenset(
    {
        "agriculturalVehicle",
        "articulatedVehicle",
        "bicycle",
        "bus",
        "car",
        "carOrLightVehicle",
        "carWithCaravan",
        "carWithTrailer",
        "constructionOrMaintenanceVehicle",
        "fourWheelDrive",
        "highSidedVehicle",
        "lorry",
        "tanker",
        "threeWheeledVehicle",
        "trailer",
        "tram",
        "van",
        "vehicleWithCaravan",
        "vehicleWithTrailer",
    }
)
_PART_TIME_STATUSES = frozenset({"duringTheNight", "duringTheDayTime"})
_PRIMARY_LOC_TAGS = frozenset(
    {"alertCMethod4PrimaryPointLocation", "alertCMethod2PrimaryPointLocation"}
)
_SECONDARY_LOC_TAGS = frozenset(
    {"alertCMethod4SecondaryPointLocation", "alertCMethod2SecondaryPointLocation"}
)

type TableFetchFn = Callable[[str, float], bytes]
type FeedFetchFn = Callable[[str, dict[str, str], bytes, float], bytes]
type _RecordKey = tuple[str, str]  # The ids of the message and of its part


@dataclass(frozen=True, slots=True)
class _LocationTable:
    points: dict[int, Point]
    neg: dict[int, int]
    pos: dict[int, int]


@dataclass(frozen=True, slots=True)
class _AlertCLoc:
    primary: int
    secondary: int | None


@dataclass(frozen=True, slots=True)
class _CoordsLoc:
    points: tuple[Point, ...]


type _ParsedLoc = _AlertCLoc | _CoordsLoc


@dataclass(frozen=True, slots=True)
class _ParsedRecord:
    locations: tuple[_ParsedLoc, ...]
    periods: tuple[tuple[datetime, datetime | None], ...]
    updated: datetime
    is_part_time: bool
    is_winter: bool
    disruption: DisruptionKind | None = None  # None: closed


def _http_get_table(url: str, timeout: float) -> bytes:
    deadline = time.monotonic() + MAX_DOWNLOAD_S
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return read_limited(resp, MAX_TABLE_ZIP_BYTES, deadline)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Otherwise the token would go to the other address too."""

    def redirect_request(self, *_: object) -> None:
        return None


def _http_post_feed(url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
    deadline = time.monotonic() + MAX_DOWNLOAD_S
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as resp:
        return read_limited(resp, MAX_FEED_DOWNLOAD_BYTES, deadline)


def _unpack_feed(raw: bytes, max_bytes: int) -> bytes:
    if not raw.startswith(b"\x1f\x8b"):
        if len(raw) > max_bytes:
            raise ResponseTooLargeError
        return raw

    decomp = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = bytearray()
    try:
        for i in range(0, len(raw), _CHUNK_SIZE):
            remaining = max_bytes + 1 - len(out)
            if remaining <= 0:
                raise ResponseTooLargeError
            out.extend(decomp.decompress(raw[i : i + _CHUNK_SIZE], remaining))
            if len(out) > max_bytes or decomp.unconsumed_tail:
                raise ResponseTooLargeError
        out.extend(decomp.flush())
    except zlib.error as exc:
        raise InvalidResponseError from exc
    if len(out) > max_bytes:
        raise ResponseTooLargeError
    if not decomp.eof:
        raise InvalidResponseError
    return bytes(out)


def _read_zip_member(zf: zipfile.ZipFile, info: zipfile.ZipInfo, max_bytes: int) -> bytes:
    if info.file_size > max_bytes:
        raise ResponseTooLargeError
    buf = bytearray()
    with zf.open(info, "r") as stream:
        while chunk := stream.read(_CHUNK_SIZE):
            buf.extend(chunk)
            if len(buf) > max_bytes:
                raise ResponseTooLargeError
    return bytes(buf)


def _parse_int(value: str | None) -> int | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _parse_table_zip(raw: bytes) -> _LocationTable:
    if len(raw) > MAX_TABLE_ZIP_BYTES:
        raise ResponseTooLargeError
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except (zipfile.BadZipFile, OSError) as exc:
        raise InvalidResponseError from exc

    with zf:
        folders: dict[str, dict[str, zipfile.ZipInfo]] = {}
        for info in zf.infolist():
            if info.is_dir():
                continue
            path = PurePosixPath(info.filename)
            if path.is_absolute() or ".." in path.parts:
                continue
            if path.parent.name.endswith("_LTEF") and path.name in ("POINTS.DAT", "POFFSETS.DAT"):
                folders.setdefault(path.parent.as_posix(), {})[path.name] = info

        pair = next(
            (
                files
                for files in folders.values()
                if "POINTS.DAT" in files and "POFFSETS.DAT" in files
            ),
            None,
        )
        if pair is None:
            raise InvalidResponseError

        pts_bytes = _read_zip_member(zf, pair["POINTS.DAT"], MAX_TABLE_MEMBER_BYTES)
        off_bytes = _read_zip_member(zf, pair["POFFSETS.DAT"], MAX_TABLE_MEMBER_BYTES)

    try:
        pts_text = pts_bytes.decode("utf-8-sig")
        off_text = off_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InvalidResponseError from exc

    points: dict[int, Point] = {}
    for row in csv.DictReader(io.StringIO(pts_text), delimiter=";"):
        lcd = _parse_int(row.get("LCD"))
        x_raw = _parse_int(row.get("XCOORD"))
        y_raw = _parse_int(row.get("YCOORD"))
        if lcd is None or x_raw is None or y_raw is None:
            continue
        lon = x_raw / 100_000.0
        lat = y_raw / 100_000.0
        if -180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0:
            points[lcd] = Point(lon=lon, lat=lat)

    if not points:
        raise InvalidResponseError

    neg: dict[int, int] = {}
    pos: dict[int, int] = {}
    for row in csv.DictReader(io.StringIO(off_text), delimiter=";"):
        lcd = _parse_int(row.get("LCD"))
        if lcd is None:
            continue
        neg_lcd = _parse_int(row.get("NEG_OFF_LCD"))
        pos_lcd = _parse_int(row.get("POS_OFF_LCD"))
        if neg_lcd is not None:
            neg[lcd] = neg_lcd
        if pos_lcd is not None:
            pos[lcd] = pos_lcd

    return _LocationTable(points=points, neg=neg, pos=pos)


def _walk_chain(table: _LocationTable, start: int, end: int) -> tuple[Point, ...] | None:
    for links in (table.pos, table.neg):
        curr = start
        chain = [start]
        seen = {start}
        for _ in range(MAX_CHAIN_STEPS):
            nxt = links.get(curr)
            if nxt is None or nxt in seen:
                break
            chain.append(nxt)
            seen.add(nxt)
            if nxt == end:
                pts = tuple(table.points[code] for code in chain if code in table.points)
                return pts if pts else None
            curr = nxt
    return None


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(el: ET.Element, name: str) -> ET.Element | None:
    for sub in el:
        if _local(sub.tag) == name:
            return sub
    return None


def _children(el: ET.Element, name: str) -> list[ET.Element]:
    return [sub for sub in el if _local(sub.tag) == name]


def _text(el: ET.Element | None) -> str:
    return (el.text or "").strip() if el is not None else ""


def _xsi_type(el: ET.Element) -> str:
    for key, val in el.attrib.items():
        if _local(key) == "type":
            return val.rsplit(":", 1)[-1].strip()
    return ""


def _parse_iso(value: str) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    except (ValueError, OverflowError):  # The year 1 can't be moved to another time zone.
        return None


def _parse_point_coords(el: ET.Element | None) -> Point | None:
    if el is None:
        return None
    coords = _child(el, "pointCoordinates")
    if coords is None:
        return None
    try:
        lat = float(_text(_child(coords, "latitude")))
        lon = float(_text(_child(coords, "longitude")))
    except ValueError:
        return None
    if not (math.isfinite(lat) and math.isfinite(lon)):
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return Point(lon=lon, lat=lat)


def _specific_location(el: ET.Element | None) -> int | None:
    if el is None:
        return None
    alert_loc = _child(el, "alertCLocation")
    return (
        _parse_int(_text(_child(alert_loc, "specificLocation"))) if alert_loc is not None else None
    )


def _is_cancelled(record: ET.Element) -> bool:
    mgmt = _child(record, "management")
    if mgmt is None:
        return False
    lcm = _child(mgmt, "lifeCycleManagement")
    return _text(_child(lcm, "cancel")).lower() == "true" if lcm is not None else False


def _is_excluded_vehicle(record: ET.Element) -> bool:
    """Closed only for vehicles that surely aren't motorcycles, such as lorries."""
    specs = _children(record, "forVehiclesWithCharacteristicsOf")

    def is_other(spec: ET.Element) -> bool:
        types = {_text(one) for one in _children(spec, "vehicleType")}
        # Without a type, it names a weight or a size, which a motorcycle doesn't reach.
        return types <= _OTHER_VEHICLES if types else len(spec) > 0

    return bool(specs) and all(is_other(spec) for spec in specs)


def _is_excluded_carriageway(group: ET.Element, *, lanes_count: bool) -> bool:
    """Only slip roads or single lanes, so that the road itself stays open."""

    def is_part(el: ET.Element) -> bool:
        lanes = {_text(lane) for lane in _children(el, "lane")}
        if not lanes_count and lanes and "allLanesCompleteCarriageway" not in lanes:
            return True
        ways = [_text(way).lower() for way in _children(el, "carriageway")]
        return bool(ways) and all("sliproad" in way for way in ways)

    affected = [el for el in group.iter() if _local(el.tag) == "affectedCarriagewayAndLanes"]
    return bool(affected) and all(is_part(el) for el in affected)


def _extract_locations(group: ET.Element) -> tuple[_ParsedLoc, ...]:
    found: list[_ParsedLoc] = []
    for el in group.iter():
        tag = _local(el.tag)
        if tag == "alertCLinear":
            primary: int | None = None
            secondary: int | None = None
            for sub in el:
                sub_tag = _local(sub.tag)
                if sub_tag in _PRIMARY_LOC_TAGS:
                    primary = _specific_location(sub)
                elif sub_tag in _SECONDARY_LOC_TAGS:
                    secondary = _specific_location(sub)
            if primary is not None:
                found.append(_AlertCLoc(primary=primary, secondary=secondary))
        elif tag == "alertCPoint":
            for sub in el:
                if _local(sub.tag) in _PRIMARY_LOC_TAGS:
                    code = _specific_location(sub)
                    if code is not None:
                        found.append(_AlertCLoc(primary=code, secondary=None))
                    break
        elif tag == "tpegLinearLocation":
            p_from = _parse_point_coords(_child(el, "from"))
            p_to = _parse_point_coords(_child(el, "to"))
            if p_from is not None and p_to is not None:
                if p_from == p_to:
                    found.append(_CoordsLoc(points=(p_from,)))
                elif distance_metres(p_from, p_to) > MAX_LINE_METRES:
                    found += [_CoordsLoc(points=(p_from,)), _CoordsLoc(points=(p_to,))]
                else:
                    found.append(_CoordsLoc(points=(p_from, p_to)))
            elif p_from is not None:
                found.append(_CoordsLoc(points=(p_from,)))
            elif p_to is not None:
                found.append(_CoordsLoc(points=(p_to,)))
        elif tag == "tpegPointLocation":
            pt = _parse_point_coords(_child(el, "point"))
            if pt is not None:
                found.append(_CoordsLoc(points=(pt,)))
    return tuple(found)


NO_START = datetime.min.replace(tzinfo=UTC)  # It has started, but nobody says when.


def _parse_validity(
    validity: ET.Element,
) -> tuple[tuple[tuple[datetime, datetime | None], ...], bool] | None:
    status = _text(_child(validity, "validityStatus"))
    if status not in _ACTIVE_VALIDITY:
        return None
    spec = _child(validity, "validityTimeSpecification")
    if spec is None:
        spec = ET.Element("validityTimeSpecification")
    overall_start = _parse_iso(_text(_child(spec, "overallStartTime")))
    if overall_start is None and status == "active":
        overall_start = NO_START
    overall_end = _parse_iso(_text(_child(spec, "overallEndTime")))

    periods: list[tuple[datetime, datetime | None]] = []
    raw_periods = _children(spec, "validPeriod")
    if raw_periods:
        for period in raw_periods:
            start = _parse_iso(_text(_child(period, "startOfPeriod"))) or overall_start
            end_el = _child(period, "endOfPeriod")
            end = _parse_iso(_text(end_el)) if end_el is not None and _text(end_el) else overall_end
            if start is not None and (end is None or end >= start):
                periods.append((start, end))
    elif overall_start is not None and (overall_end is None or overall_end >= overall_start):
        periods.append((overall_start, overall_end))

    if not periods:
        return None

    is_part_time = False
    ext = _child(validity, "validityExtension")
    if ext is not None:
        for enum_ext in _children(ext, "elementEnumerationExtension"):
            if any(_text(value) in _PART_TIME_STATUSES for value in _children(enum_ext, "value")):
                is_part_time = True

    return tuple(periods), is_part_time


def _parse_record(record: ET.Element) -> _ParsedRecord | None:
    kinds = [_xsi_type(record), *(_text(_child(record, tag)) for tag in _KIND_TAGS)]
    is_closed = kinds[0] == "RoadOrCarriagewayOrLaneManagement" and kinds[1] in _CLOSURE_TYPES
    disruption = next((_DISRUPTIONS[one] for one in kinds if one in _DISRUPTIONS), None)
    if not is_closed and not disruption:
        return None
    if _is_excluded_vehicle(record):
        return None
    updated = _parse_iso(_text(_child(record, "situationRecordVersionTime")))
    if updated is None:
        return None
    validity = _child(record, "validity")
    if validity is None:
        return None
    parsed_validity = _parse_validity(validity)
    if parsed_validity is None:
        return None
    group = _child(record, "groupOfLocations")
    if group is None or _is_excluded_carriageway(group, lanes_count=not is_closed):
        return None
    locations = _extract_locations(group)
    if not locations:
        return None
    periods, is_part_time = parsed_validity
    if not is_closed and disruption != "works":
        periods = tuple((start, end or updated + OPEN_END) for start, end in periods)
    return _ParsedRecord(
        locations=locations,
        periods=periods,
        updated=updated,
        is_part_time=is_part_time,
        is_winter=kinds[1] == "closedPermanentlyForTheWinter",
        disruption=None if is_closed else disruption,
    )


def _parse_feed_xml(raw: bytes, *, is_full: bool) -> dict[_RecordKey, _ParsedRecord | None]:
    """None for everything that doesn't matter here, or no longer. Raises if it isn't an answer."""
    lower_raw = raw.lower()
    if b"<!doctype" in lower_raw or b"<!entity" in lower_raw:
        raise InvalidResponseError
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InvalidResponseError from exc

    # Without changes, the answer is this element with nothing but the sender in it.
    if not any(_local(el.tag) == "d2LogicalModel" for el in root.iter()):
        raise InvalidResponseError
    situations = [el for el in root.iter() if _local(el.tag) == "situation"]
    if is_full and not situations:
        raise InvalidResponseError

    parsed: dict[_RecordKey, _ParsedRecord | None] = {}
    for sit in situations:
        sit_id = sit.attrib.get("id", "").strip()
        if not sit_id:
            continue
        for rec in _children(sit, "situationRecord"):
            key = (sit_id, rec.attrib.get("id", "").strip())
            parsed[key] = None if _is_cancelled(rec) else _parse_record(rec)
    return parsed


class FedroClosures:
    """Closed roads from the FEDRO DATEX II traffic feed."""

    def __init__(
        self,
        token: str,
        table_url: str = DEFAULT_TABLE_URL,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        monotonic: Callable[[], float] = time.monotonic,
        fetch_feed: FeedFetchFn | None = None,
        fetch_table: TableFetchFn | None = None,
        http_timeout: float = DEFAULT_HTTP_TIMEOUT_S,
    ) -> None:
        self._token = token.strip()
        self._table_url = table_url
        self._now = now
        self._monotonic = monotonic
        self._fetch_feed: FeedFetchFn = _http_post_feed if fetch_feed is None else fetch_feed
        self._fetch_table: TableFetchFn = _http_get_table if fetch_table is None else fetch_table
        self._http_timeout = http_timeout

        self._lock = threading.Lock()
        self._current: tuple[Closure, ...] = ()
        self._disruptions: tuple[Disruption, ...] = ()
        self._table: _LocationTable | None = None
        self._table_retry_mono = -math.inf
        self._in_table_outage = False

        self._records: dict[_RecordKey, _ParsedRecord] = {}
        self._checked: datetime | None = None
        self._failures = 0
        self._calls: deque[float] = deque()
        self._paused_until = -math.inf
        self._in_feed_outage = False
        self._last_full_mono: float | None = None
        self._last_success_mono: float | None = None
        self._last_success_utc: datetime | None = None

    @property
    def current(self) -> tuple[Closure, ...]:
        """Never waits, and never raises."""
        return self._current

    @property
    def disruptions(self) -> tuple[Disruption, ...]:
        """Never waits, and never raises."""
        return self._disruptions

    @property
    def checked(self) -> datetime | None:
        """Read it before `current`, so that it is never newer than the closures."""
        return self._checked

    def refresh(self) -> None:
        """Run one update round. Never raises to the caller."""
        if not self._token:
            return
        with self._lock:
            now_mono = self._monotonic()
            table_loaded = self._ensure_table_locked(now_mono)
            if table_loaded:
                self._rebuild_current_locked(self._now())

            now_mono = self._monotonic()
            if now_mono < self._paused_until:
                return
            if not self._reserve_call_locked(now_mono):
                return

            is_full = self._needs_full_fetch_locked(now_mono)
            headers = self._build_headers_locked(is_full)
            started_utc = self._now()

            try:
                raw = self._fetch_feed(FEED_URL, headers, SOAP_BODY, self._http_timeout)
                xml_bytes = _unpack_feed(raw, MAX_FEED_UNPACKED_BYTES)
                updates = _parse_feed_xml(xml_bytes, is_full=is_full)
            except urllib.error.HTTPError as exc:
                if exc.code == 304 and not is_full:
                    self._record_feed_success_locked(started_utc, is_full=False)
                    self._rebuild_current_locked(self._now())
                    return
                retry_after = parse_retry_after(exc, self._now) if exc.code == 429 else None
                self._record_feed_failure_locked(f"HTTP {exc.code}", retry_after)
                return
            except Exception as exc:
                self._record_feed_failure_locked(error_kind(exc), None)
                return

            self._apply_updates_locked(updates, is_full=is_full)
            self._record_feed_success_locked(started_utc, is_full=is_full)
            self._rebuild_current_locked(self._now())

    def run(self, stop: threading.Event) -> None:
        """Refresh repeatedly until stop is set."""
        while not stop.is_set():
            self.refresh()
            stop.wait(self._next_wait_seconds())

    def _next_wait_seconds(self) -> float:
        now_mono = self._monotonic()
        if self._paused_until > now_mono:
            return min(MAX_PAUSE_S, self._paused_until - now_mono)
        return CHANGE_INTERVAL_S

    def _ensure_table_locked(self, now_mono: float) -> bool:
        if self._table is not None or now_mono < self._table_retry_mono:
            return False
        try:
            raw = self._fetch_table(self._table_url, self._http_timeout)
            self._table = _parse_table_zip(raw)
        except Exception as exc:
            self._table_retry_mono = now_mono + TABLE_RETRY_S
            if not self._in_table_outage:
                self._in_table_outage = True
                logger.warning("FEDRO location table failed: %s", error_kind(exc))
            return False
        self._in_table_outage = False
        return True

    def _reserve_call_locked(self, now_mono: float) -> bool:
        while self._calls and now_mono - self._calls[0] >= 60.0:
            self._calls.popleft()
        if len(self._calls) >= MAX_CALLS_PER_MINUTE:
            return False
        self._calls.append(now_mono)
        return True

    def _needs_full_fetch_locked(self, now_mono: float) -> bool:
        if self._last_success_mono is None or self._last_full_mono is None:
            return True
        if now_mono - self._last_full_mono >= FULL_REFRESH_INTERVAL_S:
            return True
        return now_mono - self._last_success_mono > MAX_INCREMENTAL_GAP_S

    def _build_headers_locked(self, is_full: bool) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "SOAPAction": SOAP_ACTION,
            "Content-Type": "text/xml; charset=utf-8",
            "Accept-Encoding": "gzip",
            "User-Agent": USER_AGENT,
        }
        if not is_full and self._last_success_utc is not None:
            since = self._last_success_utc - timedelta(seconds=IMS_OVERLAP_S)
            headers["If-Modified-Since"] = email.utils.format_datetime(
                since.astimezone(UTC), usegmt=True
            )
        return headers

    def _apply_updates_locked(
        self, updates: dict[_RecordKey, _ParsedRecord | None], *, is_full: bool
    ) -> None:
        # Record by record, so that a change of one part never drops the other closures.
        merged = updates if is_full else {**self._records, **updates}
        self._records = {key: record for key, record in merged.items() if record}

    def _record_feed_success_locked(self, started_utc: datetime, *, is_full: bool) -> None:
        now_mono = self._monotonic()
        self._last_success_mono = now_mono
        self._last_success_utc = started_utc
        if is_full:
            self._last_full_mono = now_mono
        self._in_feed_outage = False
        self._failures = 0

    def _record_feed_failure_locked(self, kind: str, retry_after: float | None) -> None:
        # Longer each time, because a failed full load counts at the provider too (C11).
        delay = min(MAX_PAUSE_S, FAILURE_PAUSE_S * 2 ** min(self._failures, 10))
        self._failures += 1
        if retry_after is not None:
            delay = min(MAX_PAUSE_S, max(delay, retry_after))
        now_mono = self._monotonic()
        self._paused_until = max(self._paused_until, now_mono + delay)
        if not self._in_feed_outage:
            self._in_feed_outage = True
            # Never log token, URL, coordinates, or exception text (QR11).
            logger.warning("FEDRO feed failed: %s", kind)

    def _rebuild_current_locked(self, now_utc: datetime) -> None:
        kept: dict[_RecordKey, _ParsedRecord] = {}
        closures: list[Closure] = []
        disruptions: list[Disruption] = []
        unknown_codes = 0

        for key, rec in self._records.items():
            periods = tuple((s, e) for s, e in rec.periods if e is None or e >= now_utc)
            if not periods:
                continue
            kept[key] = replace(rec, periods=periods)
            for loc in rec.locations:
                lines, missing = self._resolve_location_locked(loc)
                unknown_codes += missing
                for line, (start, end) in product(lines, periods):
                    where = (line, start, end, rec.updated, rec.is_part_time, rec.is_winter)
                    if rec.disruption:
                        disruptions.append(Disruption(*where, rec.disruption))
                    else:
                        closures.append(Closure(*where))

        self._records = kept
        # Most winter closures are also there as a usual one, at the same place and time.
        winter = {
            (one.line, one.starts, one.ends)
            for one in closures
            if one.is_winter and one.starts != NO_START
        }
        self._current = tuple(
            dict.fromkeys(
                replace(one, is_winter=one.is_winter or (one.line, one.starts, one.ends) in winter)
                for one in closures
            )
        )
        self._disruptions = tuple(dict.fromkeys(disruptions))
        # Without the table, most closures have no place, so nothing was really checked.
        self._checked = self._last_success_utc if self._table else None
        if unknown_codes > 0:
            logger.info("FEDRO: skipped %d unknown location codes", unknown_codes)

    def _resolve_location_locked(self, loc: _ParsedLoc) -> tuple[list[tuple[Point, ...]], int]:
        if isinstance(loc, _CoordsLoc):
            return [loc.points], 0
        table = self._table
        if table is None:
            return [], 0
        if loc.secondary is None or loc.secondary == loc.primary:
            pt = table.points.get(loc.primary)
            return ([(pt,)], 0) if pt is not None else ([], 1)

        p1 = table.points.get(loc.primary)
        p2 = table.points.get(loc.secondary)
        if p1 is not None and p2 is not None:
            chain = _walk_chain(table, loc.primary, loc.secondary)
            if chain is not None:
                return [chain], 0
            return [(p1,), (p2,)], 0

        lines: list[tuple[Point, ...]] = []
        missing = 0
        if p1 is not None:
            lines.append((p1,))
        else:
            missing += 1
        if p2 is not None:
            lines.append((p2,))
        else:
            missing += 1
        return lines, missing
