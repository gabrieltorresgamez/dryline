"""Tests for the FEDRO traffic closures adapter (FR21, QR9, QR11, QR18, C11).

All XML payloads and TMC location tables here are 100% made up.
No real FEDRO data or real TMC table rows are stored in this repository.
"""

from __future__ import annotations

import email.message
import gzip
import http.server
import io
import logging
import threading
import urllib.error
import zipfile
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import pytest

import dryline.adapters.fedro as fedro_mod
from dryline.adapters.fedro import DEFAULT_TABLE_URL, FEED_URL, SOAP_ACTION, FedroClosures
from dryline.core.closures import Closures, closed_passes
from dryline.core.content import Pass
from dryline.core.routing import Point

SAMPLE_XML = Path(__file__).parent / "data" / "fedro_sample.xml"

# Made-up chain: 101 <-> 102 <-> 103 <-> 104, isolated point 201, disconnected point 301.
P101 = Point(lon=8.10000, lat=46.50000)
P102 = Point(lon=8.11000, lat=46.50500)
P103 = Point(lon=8.12000, lat=46.51000)
P104 = Point(lon=8.13000, lat=46.51500)
P201 = Point(lon=8.30000, lat=46.60000)
P301 = Point(lon=8.40000, lat=46.70000)


class FakeClock:
    def __init__(self, start: datetime | None = None) -> None:
        self._now = start or datetime(2026, 12, 26, 8, 0, tzinfo=UTC)
        self._mono = 10_000.0

    def now(self) -> datetime:
        return self._now

    def monotonic(self) -> float:
        return self._mono

    def advance(self, seconds: float) -> None:
        self._now += timedelta(seconds=seconds)
        self._mono += seconds


def _make_table_zip(
    points: list[tuple[int, int, int]] | None = None,
    offsets: list[tuple[int, int | None, int | None]] | None = None,
    folder: str = "FICTIONAL_LTEF",
) -> bytes:
    """Build an in-memory TMC location table ZIP with UTF-8 BOM and ';' delimiter."""
    if points is None:
        points = [
            (101, 810000, 4650000),
            (102, 811000, 4650500),
            (103, 812000, 4651000),
            (104, 813000, 4651500),
            (201, 830000, 4660000),
            (301, 840000, 4670000),
        ]
    if offsets is None:
        offsets = [
            (101, None, 102),
            (102, 101, 103),
            (103, 102, 104),
            (104, 103, None),
            (201, None, None),
            (301, None, None),
        ]

    pts_lines = ["LCD;XCOORD;YCOORD;NAME"]
    for lcd, x, y in points:
        pts_lines.append(f"{lcd};+{x:08d};+{y:07d};Place{lcd}")

    off_lines = ["LCD;NEG_OFF_LCD;POS_OFF_LCD"]
    for lcd, neg, pos in offsets:
        neg_s = "" if neg is None else str(neg)
        pos_s = "" if pos is None else str(pos)
        off_lines.append(f"{lcd};{neg_s};{pos_s}")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{folder}/POINTS.DAT", ("\n".join(pts_lines) + "\n").encode("utf-8-sig"))
        zf.writestr(f"{folder}/POFFSETS.DAT", ("\n".join(off_lines) + "\n").encode("utf-8-sig"))
        zf.writestr(f"{folder}/README.TXT", b"ignored file")
    return buf.getvalue()


def _soap_envelope(situations_xml: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">'
        "<soap:Body>"
        '<d2LogicalModel xmlns="http://datex2.eu/schema/2/2_0"'
        ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" modelBaseVersion="2">'
        '<payloadPublication xsi:type="SituationPublication">'
        f"{situations_xml}"
        "</payloadPublication>"
        "</d2LogicalModel>"
        "</soap:Body>"
        "</soap:Envelope>"
    ).encode()


def _record(
    *,
    rec_id: str = "R1",
    rec_type: str = "RoadOrCarriagewayOrLaneManagement",
    mgmt_type: str = "roadClosed",
    version_time: str = "2026-12-26T07:50:00Z",
    validity_status: str = "active",
    overall_start: str | None = "2026-12-26T06:00:00Z",
    overall_end: str | None = "2026-12-26T18:00:00Z",
    periods: list[tuple[str | None, str | None]] | None = None,
    ext_status: str | None = None,
    cancel: bool = False,
    location_xml: str = "",
    supp_xml: str = "",
    vehicles_xml: str = "",
    comment: str = "",
) -> str:
    end_tag = f"<overallEndTime>{overall_end}</overallEndTime>" if overall_end else ""
    periods_xml = ""
    if periods:
        for p_start, p_end in periods:
            s_tag = f"<startOfPeriod>{p_start}</startOfPeriod>" if p_start else ""
            e_tag = f"<endOfPeriod>{p_end}</endOfPeriod>" if p_end else ""
            periods_xml += f"<validPeriod>{s_tag}{e_tag}</validPeriod>"
    ext_xml = ""
    if ext_status:
        ext_xml = (
            "<validityExtension><elementEnumerationExtension>"
            f"<element>validityStatus</element><value>{ext_status}</value>"
            "</elementEnumerationExtension></validityExtension>"
        )
    cancel_xml = (
        "<management><lifeCycleManagement><cancel>true</cancel></lifeCycleManagement></management>"
        if cancel
        else ""
    )
    comment_xml = (
        "<generalPublicComment><comment><values>"
        f"<value>{comment}</value>"
        "</values></comment></generalPublicComment>"
        if comment
        else ""
    )
    return (
        f'<situationRecord xsi:type="{rec_type}" id="{rec_id}" version="1">'
        f"<situationRecordVersionTime>{version_time}</situationRecordVersionTime>"
        f"{cancel_xml}"
        "<validity>"
        f"<validityStatus>{validity_status}</validityStatus>"
        "<validityTimeSpecification>"
        f"<overallStartTime>{overall_start}</overallStartTime>{end_tag}{periods_xml}"
        "</validityTimeSpecification>"
        f"{ext_xml}"
        "</validity>"
        f'<groupOfLocations xsi:type="Linear">{supp_xml}{location_xml}</groupOfLocations>'
        f"{comment_xml}"
        f"{vehicles_xml}"
        f"<roadOrCarriagewayOrLaneManagementType>{mgmt_type}</roadOrCarriagewayOrLaneManagementType>"
        "</situationRecord>"
    )


def _sit(sit_id: str, *records: str) -> str:
    return f'<situation id="{sit_id}">{"".join(records)}</situation>'


def _alertc_linear(primary: int, secondary: int) -> str:
    return (
        '<alertCLinear xsi:type="AlertCMethod4Linear">'
        "<alertCMethod4PrimaryPointLocation><alertCLocation>"
        f"<specificLocation>{primary}</specificLocation>"
        "</alertCLocation></alertCMethod4PrimaryPointLocation>"
        "<alertCMethod4SecondaryPointLocation><alertCLocation>"
        f"<specificLocation>{secondary}</specificLocation>"
        "</alertCLocation></alertCMethod4SecondaryPointLocation>"
        "</alertCLinear>"
    )


def _alertc_point(primary: int) -> str:
    return (
        '<alertCPoint xsi:type="AlertCMethod4Point">'
        "<alertCMethod4PrimaryPointLocation><alertCLocation>"
        f"<specificLocation>{primary}</specificLocation>"
        "</alertCLocation></alertCMethod4PrimaryPointLocation>"
        "</alertCPoint>"
    )


def _http_error(code: int, retry_after: str | None = None, url: str = "https://example") -> Any:
    headers = email.message.Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError(url, code, f"HTTP {code}", headers, None)


def _make_adapter(
    *,
    clock: FakeClock | None = None,
    table_bytes: bytes | None = None,
    feed_fn: Any = None,
    table_fn: Any = None,
    token: str = "test-secret-token",
) -> FedroClosures:
    clk = clock or FakeClock()
    raw_table = _make_table_zip() if table_bytes is None else table_bytes
    return FedroClosures(
        token=token,
        now=clk.now,
        monotonic=clk.monotonic,
        fetch_table=table_fn or (lambda _u, _t: raw_table),
        fetch_feed=feed_fn or (lambda _u, _h, _b, _t: SAMPLE_XML.read_bytes()),
    )


def test_fr21_sample_fixture_chain_dedup_periods_open_end_and_night() -> None:
    adapter: Closures = _make_adapter()
    assert adapter.current == ()
    assert isinstance(adapter, FedroClosures)
    adapter.refresh()

    closures = adapter.current
    # 1 deduplicated winter closure (101..104) + 2 night periods from TPEG linear.
    assert len(closures) == 3

    winter = closures[0]
    assert winter.line == (P101, P102, P103, P104)
    assert winter.starts == datetime(2026, 10, 31, 23, 0, tzinfo=UTC)
    assert winter.ends is None
    assert winter.updated == datetime(2026, 12, 26, 7, 30, tzinfo=UTC)
    assert winter.is_part_time is False

    night1, night2 = closures[1], closures[2]
    expected_line = (Point(lon=8.21, lat=46.51), Point(lon=8.22, lat=46.52))
    assert night1.line == expected_line
    assert night1.starts == datetime(2026, 12, 26, 20, 0, tzinfo=UTC)
    assert night1.ends == datetime(2026, 12, 27, 5, 0, tzinfo=UTC)
    assert night1.is_part_time is True

    # Second period omits endOfPeriod -> falls back to overallEndTime.
    assert night2.line == expected_line
    assert night2.starts == datetime(2026, 12, 27, 20, 0, tzinfo=UTC)
    assert night2.ends == datetime(2026, 12, 29, 5, 0, tzinfo=UTC)
    assert night2.is_part_time is True


def test_fr21_chain_works_in_both_directions_and_same_code_is_one_point() -> None:
    xml = _soap_envelope(
        _sit(
            "S-FWD",
            _record(
                location_xml=_alertc_linear(101, 104), mgmt_type="closedPermanentlyForTheWinter"
            ),
        )
        + _sit(
            "S-REV",
            _record(
                location_xml=_alertc_linear(104, 101), mgmt_type="closedPermanentlyForTheWinter"
            ),
        )
        + _sit("S-SAME", _record(location_xml=_alertc_linear(102, 102)))
        + _sit("S-PT", _record(location_xml=_alertc_point(201)))
    )
    adapter = _make_adapter(feed_fn=lambda _u, _h, _b, _t: xml)
    adapter.refresh()

    assert [c.is_winter for c in adapter.current] == [True, True, False, False]  # FR21
    lines = [c.line for c in adapter.current]
    assert (P101, P102, P103, P104) in lines
    assert (P104, P103, P102, P101) in lines
    assert (P102,) in lines
    assert (P201,) in lines


def test_fr21_only_a_closure_at_the_same_place_and_time_is_the_same_winter_closure() -> None:
    winter = "closedPermanentlyForTheWinter"
    first, second = "2026-11-01T00:00:00Z", "2026-12-20T00:00:00Z"
    for starts, expected in (
        ((first, first), [True]),
        ((first, second), [True, False]),  # For example a landslide on the same road
        ((None, None), [True, False]),  # Nobody knows whether they are the same.
    ):
        xml = _soap_envelope(
            _sit(
                "A",
                _record(
                    location_xml=_alertc_linear(101, 104),
                    mgmt_type=winter,
                    overall_start=starts[0],
                    overall_end=None,
                ),
            )
            + _sit(
                "B",
                _record(
                    location_xml=_alertc_linear(101, 104), overall_start=starts[1], overall_end=None
                ),
            )
        )
        adapter = _make_adapter(feed_fn=lambda _u, _h, _b, _t, xml=xml: xml)
        adapter.refresh()
        found = sorted((one.is_winter for one in adapter.current), reverse=True)
        assert found == expected, starts


def test_fr21_disconnected_codes_become_two_single_point_closures_not_a_line() -> None:
    xml = _soap_envelope(_sit("S-DISC", _record(location_xml=_alertc_linear(101, 301))))
    adapter = _make_adapter(feed_fn=lambda _u, _h, _b, _t: xml)
    adapter.refresh()

    assert [c.line for c in adapter.current] == [(P101,), (P301,)]


def test_fr21_loop_and_long_chain_in_offsets_do_not_hang() -> None:
    # 1 <-> 2 loop, plus chain of 210 points (1000..1209).
    points = [(1, 800000, 4600000), (2, 801000, 4600000), (3, 802000, 4600000)]
    offsets: list[tuple[int, int | None, int | None]] = [(1, 2, 2), (2, 1, 1), (3, None, None)]
    for i in range(1000, 1210):
        points.append((i, 810000 + i, 4650000))
        offsets.append((i, i - 1 if i > 1000 else None, i + 1 if i < 1209 else None))

    xml = _soap_envelope(
        f'<situation id="S-LOOP">{_record(location_xml=_alertc_linear(1, 3))}</situation>'
        f'<situation id="S-LONG">{_record(location_xml=_alertc_linear(1000, 1209))}</situation>'
    )
    adapter = _make_adapter(
        table_bytes=_make_table_zip(points=points, offsets=offsets),
        feed_fn=lambda _u, _h, _b, _t: xml,
    )
    adapter.refresh()

    # Neither has a valid chain within 200 steps -> each becomes two 1-point closures.
    assert len(adapter.current) == 4
    assert all(len(c.line) == 1 for c in adapter.current)


def test_fr21_tpeg_point_and_linear_coordinates() -> None:
    tpeg_point = (
        "<tpegPointLocation><point><pointCoordinates>"
        "<latitude>46.88000</latitude><longitude>8.77000</longitude>"
        "</pointCoordinates></point></tpegPointLocation>"
    )
    tpeg_linear = (
        "<tpegLinearLocation>"
        "<from><pointCoordinates>"
        "<latitude>46.90</latitude><longitude>8.80</longitude>"
        "</pointCoordinates></from>"
        "<to><pointCoordinates>"
        "<latitude>46.91</latitude><longitude>8.81</longitude>"
        "</pointCoordinates></to>"
        "</tpegLinearLocation>"
    )
    xml = _soap_envelope(
        f'<situation id="S-TP">{_record(location_xml=tpeg_point)}</situation>'
        f'<situation id="S-TL">{_record(location_xml=tpeg_linear)}</situation>'
    )
    adapter = _make_adapter(feed_fn=lambda _u, _h, _b, _t: xml)
    adapter.refresh()

    lines = [c.line for c in adapter.current]
    assert (Point(lon=8.77, lat=46.88),) in lines
    assert (Point(lon=8.80, lat=46.90), Point(lon=8.81, lat=46.91)) in lines


@pytest.mark.parametrize(
    ("start", "end", "closed"),
    [
        # 189 km apart, so one of them is wrong. "middle" is on the straight line.
        ((6.90, 46.60), (9.36, 46.80), {"start", "end"}),
        # 53 km apart, longer than any pass road.
        ((7.78, 46.70), (8.48, 46.70), {"middle"}),
        # 9 km apart: one stretch of road, with a pass on it.
        ((8.07, 46.70), (8.19, 46.70), {"middle"}),
    ],
)
def test_fr21_two_points_far_apart_do_not_close_the_passes_between_them(
    start: tuple[float, float], end: tuple[float, float], closed: set[str]
) -> None:
    ends = "".join(
        f"<{tag}><pointCoordinates><latitude>{lat}</latitude><longitude>{lon}</longitude>"
        f"</pointCoordinates></{tag}>"
        for tag, (lon, lat) in (("from", start), ("to", end))
    )
    place = f"<tpegLinearLocation>{ends}</tpegLinearLocation>"
    xml = _soap_envelope(_sit("S", _record(location_xml=place)))
    adapter = _make_adapter(feed_fn=lambda _u, _h, _b, _t: xml)
    adapter.refresh()

    passes = {
        name: Pass(id=name, name=name, point=Point(lon=lon, lat=lat))
        for name, lon, lat in (
            ("start", 6.903, 46.60),
            ("middle", 8.13, 46.70),
            ("end", 9.357, 46.80),
        )
    }
    assert set(closed_passes(adapter.current, passes)) == closed


def test_fr21_excludes_hard_shoulder_slip_road_lorries_and_non_closure_types() -> None:
    hard_shoulder = (
        "<supplementaryPositionalDescription><affectedCarriagewayAndLanes>"
        "<carriageway>mainCarriageway</carriageway><lane>hardShoulder</lane>"
        "</affectedCarriagewayAndLanes></supplementaryPositionalDescription>"
    )
    slip_road = (
        "<supplementaryPositionalDescription><affectedCarriagewayAndLanes>"
        "<carriageway>exitSlipRoad</carriageway>"
        "</affectedCarriagewayAndLanes></supplementaryPositionalDescription>"
    )
    lorries_only = (
        "<forVehiclesWithCharacteristicsOf><vehicleType>lorry</vehicleType>"
        "</forVehiclesWithCharacteristicsOf>"
    )
    motorcycles = (
        "<forVehiclesWithCharacteristicsOf><vehicleType>motorcycle</vehicleType>"
        "</forVehiclesWithCharacteristicsOf>"
    )
    xml = _soap_envelope(
        _sit("S-LANE", _record(location_xml=_alertc_point(101), supp_xml=hard_shoulder))
        + _sit("S-SLIP", _record(location_xml=_alertc_point(102), supp_xml=slip_road))
        + _sit("S-LORRY", _record(location_xml=_alertc_point(103), vehicles_xml=lorries_only))
        + _sit("S-MOTO", _record(location_xml=_alertc_point(104), vehicles_xml=motorcycles))
        + _sit("S-NARROW", _record(location_xml=_alertc_point(201), mgmt_type="narrowLanes"))
        + _sit("S-OTHER", _record(location_xml=_alertc_point(301), rec_type="MaintenanceWorks"))
        + _sit("S-SUSP", _record(location_xml=_alertc_point(201), validity_status="suspended"))
    )
    adapter = _make_adapter(feed_fn=lambda _u, _h, _b, _t: xml)
    adapter.refresh()

    # Only the motorcycle-named closure remains.
    assert [c.line for c in adapter.current] == [(P104,)]


def test_fr23_roadworks_jams_and_hazards_are_no_closures() -> None:
    lane = (
        "<supplementaryPositionalDescription><affectedCarriagewayAndLanes>"
        "<lane>lane1</lane></affectedCarriagewayAndLanes></supplementaryPositionalDescription>"
    )
    jam = _record(location_xml=_alertc_point(201), rec_type="AbnormalTraffic", overall_end=None)
    kinds = "<abnormalTrafficType>{}</abnormalTrafficType></situationRecord>"
    xml = _soap_envelope(
        _sit(
            "S-WORKS",
            _record(
                location_xml=_alertc_point(101),
                rec_type="MaintenanceWorks",
                overall_end=None,
                supp_xml=lane,
            ),
        )
        + _sit("S-NARROW", _record(location_xml=_alertc_point(102), mgmt_type="narrowLanes"))
        + _sit("S-JAM", jam.replace("</situationRecord>", kinds.format("stationaryTraffic")))
        + _sit("S-OTHER", jam.replace("</situationRecord>", kinds.format("other")))
        + _sit("S-TREE", _record(location_xml=_alertc_point(301), rec_type="GeneralObstruction"))
        + _sit("S-GONE", _record(rec_type="MaintenanceWorks", cancel=True))
        + _sit("S-WIDE", _record(location_xml=_alertc_point(103), mgmt_type="other"))
        + _sit("S-CLOSED", _record(location_xml=_alertc_point(104)))
    )
    adapter = _make_adapter(feed_fn=lambda _u, _h, _b, _t: xml)
    adapter.refresh()

    assert [one.line for one in adapter.current] == [(P104,)]
    assert [(one.kind, one.line) for one in adapter.disruptions] == [
        ("works", (P101,)),
        ("works", (P102,)),
        ("jam", (P201,)),
        ("hazard", (P301,)),
    ]
    ends = [one.ends for one in adapter.disruptions]
    assert ends[0] is None  # Until further notice, but nobody waits in a jam for days.
    assert ends[2] == datetime(2026, 12, 27, 7, 50, tzinfo=UTC)


def test_fr21_periods_open_end_daytime_and_future_closures() -> None:
    clock = FakeClock(datetime(2026, 12, 26, 8, 0, tzinfo=UTC))
    xml = _soap_envelope(
        '<situation id="S-PER">'
        + _record(
            location_xml=_alertc_point(101),
            overall_start="2026-12-27T08:00:00Z",
            overall_end=None,
            periods=[(None, "2026-12-27T17:00:00Z"), ("2026-12-28T08:00:00Z", None)],
            ext_status="duringTheDayTime",
        )
        + "</situation>"
        + '<situation id="S-ENDED">'
        + _record(
            location_xml=_alertc_point(201),
            overall_start="2026-12-25T08:00:00Z",
            overall_end="2026-12-26T07:00:00Z",
        )
        + "</situation>"
    )
    adapter = _make_adapter(clock=clock, feed_fn=lambda _u, _h, _b, _t: xml)
    adapter.refresh()

    # Ended closure is pruned; both future periods are kept with is_part_time=True.
    assert len(adapter.current) == 2
    p1, p2 = adapter.current
    assert p1.starts == datetime(2026, 12, 27, 8, 0, tzinfo=UTC)
    assert p1.ends == datetime(2026, 12, 27, 17, 0, tzinfo=UTC)
    assert p1.is_part_time is True
    assert p2.starts == datetime(2026, 12, 28, 8, 0, tzinfo=UTC)
    assert p2.ends is None
    assert p2.is_part_time is True


def test_fr21_withdrawal_and_reopen_update_remove_closures_and_ignore_freigegeben_text() -> None:
    clock = FakeClock()
    responses = [
        # Full fetch: two closures, one with "Freigegeben" text (must NOT mean reopened).
        _soap_envelope(
            _sit("S1", _record(location_xml=_alertc_point(101), comment="Freigegeben: gesperrt"))
            + _sit("S2", _record(location_xml=_alertc_point(201)))
        ),
        # Incremental: S1 is withdrawn via cancel=true; S2 updated to non-closure (reopened).
        _soap_envelope(
            _sit("S1", _record(location_xml=_alertc_point(101), cancel=True))
            + _sit("S2", _record(location_xml=_alertc_point(201), mgmt_type="laneClosures"))
        ),
    ]
    idx = 0

    def fetch_feed(_u: str, _h: dict[str, str], _b: bytes, _t: float) -> bytes:
        nonlocal idx
        raw = responses[idx]
        idx += 1
        return raw

    adapter = _make_adapter(clock=clock, feed_fn=fetch_feed)
    adapter.refresh()
    assert {c.line for c in adapter.current} == {(P101,), (P201,)}

    clock.advance(300)
    adapter.refresh()
    assert adapter.current == ()


def test_fr21_qr18_a_change_of_one_part_keeps_the_other_closures() -> None:
    clock = FakeClock()
    one = _record(rec_id="A", location_xml=_alertc_point(101))
    two = _record(rec_id="B", location_xml=_alertc_point(201))
    three = _record(rec_id="C", location_xml=_alertc_point(301))
    withdrawn = _record(rec_id="B", location_xml=_alertc_point(201), cancel=True)
    answers = iter([_sit("S", one, two), _sit("S", withdrawn), _sit("S", three)])
    adapter = _make_adapter(
        clock=clock, feed_fn=lambda _u, _h, _b, _t: _soap_envelope(next(answers))
    )
    seen = []
    for _ in range(3):
        adapter.refresh()
        seen.append({closure.line for closure in adapter.current})
        clock.advance(300)
    assert seen == [{(P101,), (P201,)}, {(P101,)}, {(P101,), (P301,)}]


@pytest.mark.parametrize(
    ("vehicles", "lane", "is_closed"),
    [
        ("<vehicleType>anyVehicle</vehicleType>", "", True),
        ("<vehicleType>twoWheeledVehicle</vehicleType>", "", True),
        ("<vehicleType>lorry</vehicleType><vehicleType>motorcycle</vehicleType>", "", True),
        ("<vehicleType>lorry</vehicleType><vehicleType>bus</vehicleType>", "", False),
        ("<grossWeightCharacteristic/>", "", False),
        ("", "<lane>allLanesCompleteCarriageway</lane>", True),
        ("", "<lane>rightLane</lane>", False),
    ],
)
def test_qr18_only_closures_that_surely_spare_motorcycles_are_left_out(
    vehicles: str, lane: str, is_closed: bool
) -> None:
    tag = "forVehiclesWithCharacteristicsOf"
    record = _record(
        location_xml=_alertc_point(101),
        vehicles_xml=f"<{tag}>{vehicles}</{tag}>" if vehicles else "",
        supp_xml=f"<affectedCarriagewayAndLanes>{lane}</affectedCarriagewayAndLanes>",
    )
    adapter = _make_adapter(feed_fn=lambda _u, _h, _b, _t: _soap_envelope(_sit("S", record)))
    adapter.refresh()
    assert bool(adapter.current) is is_closed


def test_qr18_a_closed_road_with_its_slip_road_is_a_closure() -> None:
    both = "".join(
        f"<affectedCarriagewayAndLanes><carriageway>{way}</carriageway></affectedCarriagewayAndLanes>"
        for way in ("mainCarriageway", "exitSlipRoad")
    )
    xml = _soap_envelope(_sit("S", _record(location_xml=_alertc_point(101), supp_xml=both)))
    adapter = _make_adapter(feed_fn=lambda _u, _h, _b, _t: xml)
    adapter.refresh()
    assert [closure.line for closure in adapter.current] == [(P101,)]


def test_qr18_an_active_closure_without_a_readable_start_has_started() -> None:
    no_start = _record(rec_id="A", location_xml=_alertc_point(101), overall_start="")
    no_times = _record(rec_id="B", location_xml=_alertc_point(201))
    first, last = "<validityTimeSpecification>", "</validityTimeSpecification>"
    no_times = no_times[: no_times.index(first)] + no_times[no_times.index(last) + len(last) :]
    bad_end = _record(
        rec_id="C", location_xml=_alertc_point(301), overall_end="0001-01-01T00:00:00+01:00"
    )
    xml = _soap_envelope(_sit("S", no_start, no_times, bad_end))
    adapter = _make_adapter(feed_fn=lambda _u, _h, _b, _t: xml)
    adapter.refresh()
    assert {closure.line for closure in adapter.current} == {(P101,), (P201,), (P301,)}
    assert all(closure.starts <= FakeClock().now() for closure in adapter.current)


def test_qr18_only_a_real_answer_counts_as_a_check() -> None:
    clock = FakeClock()
    first = clock.now()
    quiet = (
        '<Envelope><Body><d2LogicalModel xmlns="http://datex2.eu/schema/2/2_0">'
        "<exchange/></d2LogicalModel></Body></Envelope>"
    )
    answers = iter(
        [
            _soap_envelope(_sit("S", _record(location_xml=_alertc_point(101)))),
            b"<Envelope><Body><Fault/></Body></Envelope>",
            quiet.encode(),
        ]
    )
    adapter = _make_adapter(clock=clock, feed_fn=lambda _u, _h, _b, _t: next(answers))
    checked = []
    for _ in range(3):
        adapter.refresh()
        checked.append(adapter.checked)
        clock.advance(300)
    assert checked == [first, first, first + timedelta(seconds=600)]
    assert [closure.line for closure in adapter.current] == [(P101,)]


def test_c11_failed_loads_are_tried_less_and_less() -> None:
    clock = FakeClock()
    calls = 0

    def fail(*_: object) -> bytes:
        nonlocal calls
        calls += 1
        raise OSError

    adapter = _make_adapter(clock=clock, feed_fn=fail)
    for _ in range(24 * 60):
        adapter.refresh()
        clock.advance(60)
    assert calls < 32  # Otherwise 1,440.


def test_qr11_the_token_does_not_follow_a_redirect(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.end_headers()

        def do_GET(self) -> None:
            seen.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            return

    with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with pytest.raises(urllib.error.HTTPError):
            fedro_mod._http_post_feed(f"http://127.0.0.1:{server.server_port}/", {}, b"", 5)
        server.shutdown()
    assert seen == []


def test_c11_full_vs_incremental_timing_overlap_50min_fallback_24h_full_and_rate_limit() -> None:
    clock = FakeClock(datetime(2026, 12, 26, 8, 0, tzinfo=UTC))
    seen_headers: list[dict[str, str]] = []
    should_fail = False

    full_xml = _soap_envelope(
        _sit("S1", _record(location_xml=_alertc_point(101), overall_end=None))
    )
    empty_changes_xml = _soap_envelope("")

    def fetch_feed(_u: str, headers: dict[str, str], _b: bytes, _t: float) -> bytes:
        seen_headers.append(dict(headers))
        if should_fail:
            raise OSError("down")
        return empty_changes_xml if "If-Modified-Since" in headers else full_xml

    adapter = _make_adapter(clock=clock, feed_fn=fetch_feed)

    # 1. Start: full fetch (no If-Modified-Since).
    adapter.refresh()
    assert len(seen_headers) == 1
    assert "If-Modified-Since" not in seen_headers[0]
    assert [c.line for c in adapter.current] == [(P101,)]

    # 2. The next round: incremental fetch, from a little before the last success.
    assert adapter._next_wait_seconds() == 180
    clock.advance(180)
    adapter.refresh()
    assert len(seen_headers) == 2
    assert seen_headers[1]["If-Modified-Since"] == "Sat, 26 Dec 2026 07:58:10 GMT"
    # Empty incremental update keeps existing closures.
    assert [c.line for c in adapter.current] == [(P101,)]

    # 3. 24 hours after first full fetch (with steady incremental polling): full fetch again.
    clock.advance(300)
    adapter.refresh()
    assert "If-Modified-Since" in seen_headers[-1]
    # Advance to 24h after start in steps < 50 min (simulate steady incremental polling).
    for _ in range(30):
        clock.advance(2880)
        adapter.refresh()
    # At least one full fetch happened once 24h elapsed.
    assert any("If-Modified-Since" not in h for h in seen_headers[1:])

    # 4. Outage > 50 minutes -> next call must be a full fetch (no If-Modified-Since).
    should_fail = True
    clock.advance(300)
    adapter.refresh()  # fails at +5m
    clock.advance(3100)  # now >50m since last success
    should_fail = False
    before = len(seen_headers)
    adapter.refresh()
    assert len(seen_headers) == before + 1
    assert "If-Modified-Since" not in seen_headers[-1]

    # 5. Rate limit: at most 5 calls per 60 seconds.
    clock.advance(120)
    before = len(seen_headers)
    for _ in range(8):
        adapter.refresh()
    assert len(seen_headers) - before == 5


def test_c11_fr21_changes_are_asked_for_at_most_5_minutes_back_and_none_is_skipped() -> None:
    clock = FakeClock(datetime(2026, 12, 26, 8, 0, tzinfo=UTC))
    asked: list[tuple[datetime, datetime | None]] = []  # When, and since when
    failing = range(100, 103)

    def fetch_feed(_u: str, headers: dict[str, str], _b: bytes, _t: float) -> bytes:
        since = headers.get("If-Modified-Since")
        asked.append((clock.now(), parsedate_to_datetime(since) if since else None))
        if len(asked) in failing:
            raise OSError("down")
        if since:
            return _soap_envelope("")
        return _soap_envelope(
            _sit("S1", _record(location_xml=_alertc_point(101), overall_end=None))
        )

    adapter = _make_adapter(clock=clock, feed_fn=fetch_feed)
    while clock.now() < datetime(2026, 12, 27, 9, 0, tzinfo=UTC):  # A bit more than a day
        adapter.refresh()
        clock.advance(adapter._next_wait_seconds())

    last_success = asked[0][0]
    for number, (at, since) in enumerate(asked[1:], start=2):
        if since:
            # Also after failed requests, and if our clock is more than a minute ahead of FEDRO's
            assert last_success - since > timedelta(minutes=1)
            if number - 1 not in failing:
                assert at - since <= timedelta(minutes=5)
        if number not in failing:
            last_success = at
    full = [at for at, since in asked if since is None]
    assert len(full) == 2 and full[1] - full[0] >= timedelta(days=1)


def test_qr9_qr18_failures_and_broken_answers_keep_existing_closures() -> None:
    clock = FakeClock()
    good_xml = _soap_envelope(
        _sit("S1", _record(location_xml=_alertc_point(101), overall_end=None))
    )
    mode: list[bytes | Exception] = [good_xml]

    def fetch_feed(_u: str, _h: dict[str, str], _b: bytes, _t: float) -> bytes:
        item = mode[0]
        if isinstance(item, Exception):
            raise item
        return item

    adapter = _make_adapter(clock=clock, feed_fn=fetch_feed)
    adapter.refresh()
    initial = adapter.current
    assert len(initial) == 1

    # Broken XML, DOCTYPE, ENTITY, network error, empty full answer -> all keep initial closures.
    bad_inputs: list[Any] = [
        b"<not valid xml",
        b"<!DOCTYPE foo [<!ENTITY xxe 'bad'>]><root/>",
        b"<!ENTITY x 'y'><root/>",
        OSError("connection reset"),
        TimeoutError("timed out"),
    ]
    for bad in bad_inputs:
        mode[0] = bad
        clock.advance(3700)  # Longer than any pause.
        adapter.refresh()
        assert adapter.current == initial

    # Empty full answer (after >50 min gap so it requests a full fetch) counts as broken.
    clock.advance(3600)
    mode[0] = _soap_envelope("")
    adapter.refresh()
    assert adapter.current == initial


def test_qr9_oversized_feed_and_zip_bomb_table_are_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = FakeClock()
    monkeypatch.setattr(fedro_mod, "MAX_FEED_UNPACKED_BYTES", 512)
    big_xml = _soap_envelope(
        f'<situation id="S1">{_record(location_xml=_alertc_point(101))}</situation>'
    )
    assert len(big_xml) > 512

    # Both plain oversized and gzipped oversized (gzip bomb) are rejected.
    adapter_plain = _make_adapter(clock=clock, feed_fn=lambda _u, _h, _b, _t: big_xml)
    adapter_plain.refresh()
    assert adapter_plain.current == ()

    adapter_gz = _make_adapter(clock=clock, feed_fn=lambda _u, _h, _b, _t: gzip.compress(big_xml))
    adapter_gz.refresh()
    assert adapter_gz.current == ()

    # Zip bomb table (uncompressed member exceeds limit) is rejected without crashing.
    monkeypatch.setattr(fedro_mod, "MAX_TABLE_MEMBER_BYTES", 64)
    monkeypatch.setattr(fedro_mod, "MAX_FEED_UNPACKED_BYTES", 1024 * 1024)
    tpeg_xml = _soap_envelope(
        '<situation id="S-TP">'
        + _record(
            location_xml=(
                "<tpegPointLocation><point><pointCoordinates>"
                "<latitude>46.5</latitude><longitude>8.1</longitude>"
                "</pointCoordinates></point></tpegPointLocation>"
            )
        )
        + "</situation>"
    )
    adapter_bomb = _make_adapter(clock=clock, feed_fn=lambda _u, _h, _b, _t: tpeg_xml)
    adapter_bomb.refresh()
    # Table rejected, but coordinate closure still works (QR9).
    assert len(adapter_bomb.current) == 1


def test_c11_qr9_429_respects_retry_after_seconds_and_http_date() -> None:
    clock = FakeClock(datetime(2026, 12, 26, 8, 0, tzinfo=UTC))
    calls = 0
    next_err: Exception | None = _http_error(429, retry_after="180")
    good_xml = _soap_envelope(
        _sit("S1", _record(location_xml=_alertc_point(101), overall_end=None))
    )

    def fetch_feed(_u: str, _h: dict[str, str], _b: bytes, _t: float) -> bytes:
        nonlocal calls
        calls += 1
        if next_err is not None:
            raise next_err
        return good_xml

    adapter = _make_adapter(clock=clock, feed_fn=fetch_feed)

    adapter.refresh()
    assert calls == 1
    clock.advance(179)
    adapter.refresh()
    assert calls == 1  # Still paused.

    clock.advance(2)
    next_err = _http_error(429, retry_after="Sat, 26 Dec 2026 08:10:00 GMT")
    adapter.refresh()
    assert calls == 2

    # 08:03:01 -> 08:10:00 is 419 seconds.
    clock.advance(418)
    adapter.refresh()
    assert calls == 2

    clock.advance(2)
    next_err = None
    adapter.refresh()
    assert calls == 3
    assert len(adapter.current) == 1


def test_qr9_missing_table_then_recovery_resolves_alertc_closures() -> None:
    clock = FakeClock()
    table_fails = True
    table_calls = 0

    def fetch_table(_u: str, _t: float) -> bytes:
        nonlocal table_calls
        table_calls += 1
        if table_fails:
            raise OSError("table server down")
        return _make_table_zip()

    full_xml = _soap_envelope(
        _sit("S-CODE", _record(location_xml=_alertc_linear(101, 103), overall_end=None))
        + _sit(
            "S-COORD",
            _record(
                location_xml=(
                    "<tpegPointLocation><point><pointCoordinates>"
                    "<latitude>46.5</latitude><longitude>8.1</longitude>"
                    "</pointCoordinates></point></tpegPointLocation>"
                ),
                overall_end=None,
            ),
        )
    )
    empty_changes = _soap_envelope("")

    def fetch_feed(_u: str, headers: dict[str, str], _b: bytes, _t: float) -> bytes:
        return empty_changes if "If-Modified-Since" in headers else full_xml

    adapter = _make_adapter(clock=clock, table_fn=fetch_table, feed_fn=fetch_feed)

    # Round 1: table fails -> coordinate closure appears, Alert-C closure does not yet.
    adapter.refresh()
    assert table_calls == 1
    assert [c.line for c in adapter.current] == [(Point(lon=8.1, lat=46.5),)]

    # 1 minute later: table is still in retry pause.
    clock.advance(60)
    adapter.refresh()
    assert table_calls == 1

    # After table retry pause: table recovers -> Alert-C closure resolves without a full re-fetch.
    table_fails = False
    clock.advance(300)
    adapter.refresh()
    assert table_calls == 2
    assert {c.line for c in adapter.current} == {
        (P101, P102, P103),
        (Point(lon=8.1, lat=46.5),),
    }
    # Once loaded, table is never fetched again.
    clock.advance(300)
    adapter.refresh()
    assert table_calls == 2


def test_qr11_token_and_locations_never_in_logs_and_logged_once_per_outage(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = FakeClock()
    secret_token = "SUPER-SECRET-FEDRO-TOKEN-999"

    def fail_feed(_u: str, _h: dict[str, str], _b: bytes, _t: float) -> bytes:
        raise _http_error(
            503,
            url=f"https://api.opentransportdata.swiss/pull?token={secret_token}&lat=46.50000",
        )

    adapter = _make_adapter(clock=clock, token=secret_token, feed_fn=fail_feed)

    with caplog.at_level(logging.INFO, logger="dryline.adapters.fedro"):
        adapter.refresh()
        clock.advance(61)
        adapter.refresh()  # Still same outage -> must NOT log again.

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "HTTP 503" in caplog.text
    assert secret_token not in caplog.text
    assert "46.50000" not in caplog.text
    assert "opentransportdata.swiss" not in caplog.text


def test_qr11_unknown_codes_skipped_and_only_count_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    xml = _soap_envelope(
        f'<situation id="S-UNK">{_record(location_xml=_alertc_linear(99991, 99992))}</situation>'
    )
    adapter = _make_adapter(feed_fn=lambda _u, _h, _b, _t: xml)

    with caplog.at_level(logging.INFO, logger="dryline.adapters.fedro"):
        adapter.refresh()

    assert adapter.current == ()
    assert "2" in caplog.text
    assert "99991" not in caplog.text
    assert "99992" not in caplog.text


def test_qr9_run_loops_and_stops_when_event_set() -> None:
    clock = FakeClock()
    stop = threading.Event()
    calls = 0

    def fetch_feed(_u: str, _h: dict[str, str], _b: bytes, _t: float) -> bytes:
        nonlocal calls
        calls += 1
        stop.set()
        return SAMPLE_XML.read_bytes()

    adapter = _make_adapter(clock=clock, feed_fn=fetch_feed)
    adapter.run(stop)
    assert calls == 1
    assert len(adapter.current) == 3


def test_fr21_qr11_http_transport_headers_gzip_and_table_user_agent() -> None:
    seen_table_ua: list[str | None] = []
    seen_feed_headers: list[dict[str, str]] = []
    seen_feed_body: list[bytes] = []
    table_zip = _make_table_zip()
    feed_gz = gzip.compress(SAMPLE_XML.read_bytes())

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen_table_ua.append(self.headers.get("User-Agent"))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(table_zip)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            seen_feed_body.append(self.rfile.read(length))
            seen_feed_headers.append({k.lower(): v for k, v in self.headers.items()})
            self.send_response(200)
            self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            self.wfile.write(feed_gz)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        orig_url = fedro_mod.FEED_URL
        fedro_mod.FEED_URL = f"{base}/pull"
        try:
            adapter = FedroClosures(
                token="my-token", table_url=f"{base}/table.zip", now=FakeClock().now
            )
            adapter.refresh()
        finally:
            fedro_mod.FEED_URL = orig_url

        assert seen_table_ua == ["Dryline"]
        assert len(seen_feed_headers) == 1
        hdrs = seen_feed_headers[0]
        assert hdrs["authorization"] == "Bearer my-token"
        assert hdrs["soapaction"] == SOAP_ACTION
        assert hdrs["content-type"] == "text/xml; charset=utf-8"
        assert hdrs["accept-encoding"] == "gzip"
        assert hdrs["user-agent"] == "Dryline"
        assert b"<nationalIdentifier>FEDRO</nationalIdentifier>" in seen_feed_body[0]
        assert len(adapter.current) == 3
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def test_fr21_default_urls_are_configured() -> None:
    assert "tmc_location_codes_v7-6.zip" in DEFAULT_TABLE_URL
    assert FEED_URL == "https://api.opentransportdata.swiss/TDP/Soap_Datex2/TrafficSituations/Pull"
