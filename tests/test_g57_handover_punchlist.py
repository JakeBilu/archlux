"""G57 closeout evidence, adverse status and independent pin-layout properties."""

import csv
import io
import json
import math
import random
from copy import deepcopy
from itertools import combinations
from xml.etree import ElementTree as ET

import pytest

from archlux import (
    audit_handover_punchlist, demo_handover_punchlist_spec, lint_handover_punchlist_qa,
    render_handover_punchlist_csv, render_handover_punchlist_svg,
)
from archlux.lint_gate import ArchLuxGateError, G57_HANDOVER_PUNCHLIST_QA


def case(index=0):
    s = demo_handover_punchlist_spec()
    return s, s["pins"][index]


def codes(s):
    report = audit_handover_punchlist(s)
    json.dumps(report, allow_nan=False)
    return {v["code"] for v in report["violations"]}


def test_pin_order_and_room_coordinates_are_reproducible():
    s, _ = case()
    original = deepcopy(s)
    report = audit_handover_punchlist(s)
    assert s == original and report["status"] == "PASS"
    assert report["metrics"] == dict(pin_count=5, verified_count=5, closure_pct=100, critical_pending=0,
                                      major_pending=0, cosmetic_pending=0, failed_retests=0, blocking_count=0)
    assert lint_handover_punchlist_qa(s).checks_run == [G57_HANDOVER_PUNCHLIST_QA]
    s["pins"].reverse()
    assert report == audit_handover_punchlist(s)
    assert render_handover_punchlist_csv(s) == render_handover_punchlist_csv(original)
    assert render_handover_punchlist_svg(s) == render_handover_punchlist_svg(original)


@pytest.mark.parametrize("severity", ["critical", "major", "cosmetic"])
@pytest.mark.parametrize("state", ["open", "rectified", "verified_closed"])
def test_independent_verification_is_distinct_from_rectification(severity, state):
    spec, pin = case(4)
    pin.update(severity=severity, status=state)
    r = audit_handover_punchlist(spec)
    pending = state != "verified_closed"
    expected = "PASS" if not pending else "WARN" if severity == "cosmetic" else "HOLD"
    assert r["status"] == r["pins"][-1]["result"] == expected
    assert r["metrics"]["verified_count"] == (4 if pending else 5)
    assert r["metrics"][severity+"_pending"] == int(pending)
    assert r["metrics"]["blocking_count"] == int(expected == "HOLD")
    assert r["passed"] == (expected != "HOLD")
    assert bool(r["warnings"]) == (expected == "WARN")
    if expected == "HOLD":
        assert codes(spec) == {"VERIFIED_CLOSURE"}
        with pytest.raises(ArchLuxGateError):
            lint_handover_punchlist_qa(spec)


@pytest.mark.parametrize("hours,depth", [(24, 2), (36, 2.5), (48, 3)])
def test_ponding_duration_and_after_drainage_readings(hours, depth):
    spec, pin = case()
    spec["limits"].update(ponding_hours=hours, pond_depth_mm=depth)
    pin["test"].update(duration_hours=hours, residual_pond_depth_mm=depth)
    assert not codes(spec)
    pin["test"]["duration_hours"] -= .01
    assert codes(spec) == {"POND_DURATION"}
    pin["test"]["residual_pond_depth_mm"] += .01
    assert codes(spec) == {"POND_DEPTH", "POND_DURATION"}


@pytest.mark.parametrize("delta", [-.01, .0001, .01, 1, 5])
def test_soffit_requires_an_actual_zero_even_when_status_claims_closure(delta):
    spec, pin = case()
    pin["test"]["soffit_moisture_delta_pct"] = delta
    r = audit_handover_punchlist(spec)
    assert codes(spec) == {"SOFFIT_CHANGE"}
    assert r["metrics"]["failed_retests"] == r["metrics"]["critical_pending"] == 1
    assert r["pins"][0]["status"] == "verified_closed"
    assert r["pins"][0]["retest"] == "fail"
    assert r["pins"][0]["result"] == "HOLD" and r["metrics"]["closure_pct"] == 80


@pytest.mark.parametrize("zone,maximum", [("standard", 5), ("traffic_corner", 0), ("shower_floor", 0)])
def test_per_tile_limit_cannot_be_averaged_across_rooms(zone, maximum):
    spec, pin = case(1)
    pin["test"].update(zone=zone, hollow_area_pct_per_tile=maximum)
    assert not codes(spec)
    weak = deepcopy(pin)
    weak["id"] = 83
    weak["test"]["hollow_area_pct_per_tile"] += .001
    spec["pins"].append(weak)
    assert codes(spec) == {"TILE_HOLLOW"}
    assert audit_handover_punchlist(spec)["violations"][0]["target"] == "P83"


@pytest.mark.parametrize("field", ["step_mm", "skew_mm"])
@pytest.mark.parametrize("sign", [-1, 1])
def test_signed_door_reveal_deviation(field, sign):
    spec, pin = case(2)
    pin["test"][field] = sign*1.5
    assert not codes(spec)
    pin["test"][field] += sign*.01
    assert codes(spec) == {"REVEAL_STEP" if field == "step_mm" else "REVEAL_SKEW"}


@pytest.mark.parametrize("key,code", [("trip_1x_ms", "RCD_1X"), ("trip_5x_ms", "RCD_5X")])
@pytest.mark.parametrize("limit", [30, 35, 40])
def test_both_trip_records_are_required_and_zero_is_not_a_pass(key, code, limit):
    spec, pin = case(3)
    spec["limits"]["trip_ms"] = limit
    pin["test"].update(trip_1x_ms=limit, trip_5x_ms=limit)
    assert not codes(spec)
    for value in (0, None, limit+.001):
        pin["test"][key] = value
        assert codes(spec) == {code}
        assert "HOLD" in render_handover_punchlist_csv(spec)


@pytest.mark.parametrize("index", range(4))
def test_missing_retest_or_downgrading_a_trade_cannot_clear_a_failed_test(index):
    spec, pin = case(index)
    pin.update(severity="cosmetic", test=None)
    assert codes(spec) == {"TEST_MISSING"}
    r = audit_handover_punchlist(spec)
    assert r["metrics"]["failed_retests"] == 1
    assert "Awaiting retest" in render_handover_punchlist_svg(spec)
    pin.update(trade="painting", test={"step_mm": 7})
    assert "INVALID_SPEC" in codes(spec)


def test_multiple_findings_on_one_pin_are_counted_as_one_hold():
    spec, pin = case()
    pin.update(status="rectified")
    pin["test"].update(duration_hours=4, residual_pond_depth_mm=10, soffit_moisture_delta_pct=2)
    r = audit_handover_punchlist(spec)
    assert r["violation_count"] == 4 and r["metrics"]["blocking_count"] == 1
    assert r["metrics"]["critical_pending"] == 1 and r["metrics"]["verified_count"] == 4


@pytest.mark.parametrize("key,value", [
    ("id", 0), ("id", True), ("id", 2), ("id", 4.5), ("id", 10000), ("id", "A1"),
    ("room", "R02"), ("room", "unknown"), ("trade", "other"), ("status", "closed"),
    ("severity", "urgent"), ("x_mm", -1), ("y_mm", 2601), ("x_mm", math.inf), ("y_mm", math.nan),
    ("notes", "<unsafe>"), ("test", {"unexpected": 0}),
])
def test_unsurveyed_or_out_of_scope_pin_fields_never_reach_drawings(key, value):
    spec, pin = case()
    pin[key] = value
    assert "INVALID_SPEC" in codes(spec)
    assert "<unsafe>" not in json.dumps(audit_handover_punchlist(spec))
    with pytest.raises(ValueError):
        render_handover_punchlist_csv(spec)


@pytest.mark.parametrize("key,value", [
    ("ponding_hours", 23.9), ("ponding_hours", 48.1), ("pond_depth_mm", 3.01),
    ("pond_depth_mm", 1), ("trip_ms", 40.1), ("trip_ms", False),
])
def test_invalid_project_limits_fail_closed(key, value):
    s, _ = case()
    s["limits"][key] = value
    assert codes(s) == {"INVALID_SPEC"}


def test_empty_or_ambiguous_plan_refuses_to_issue():
    s, _ = case()
    for patch in ({"rooms": []}, {"pins": []}, {"pins": s["pins"]*30}):
        assert codes({**s, **patch}) == {"INVALID_SPEC"}
    s["rooms"][1]["bounds_mm"][1] -= 1
    assert codes(s) == {"INVALID_SPEC"}
    s["rooms"][1]["bounds_mm"][1] += 1
    s["rooms"][0]["bounds_mm"] = [50, 10, 399, 600]
    assert codes(s) == {"INVALID_SPEC"}


def markers(root, name):
    return {int(el.get("data-id")): tuple(float(el.get(k)) for k in ("cx", "cy", "r"))
            for el in root.findall(f'{{*}}circle[@class="{name}"]')}


@pytest.mark.parametrize("layout", ["cluster", "distributed", "corner", "shared_wall"])
def test_independent_point_and_text_box_collision_oracle_in_dense_registers(layout):
    spec, pin = case(4)
    spec["pins"] = []
    rng = random.Random(571)
    for i in range(128):
        x, y = {"cluster": (4710, 1150), "corner": (7200, 4500), "shared_wall": (2800, 2600),
                "distributed": (rng.randrange(2800, 7201), rng.randrange(4501))}[layout]
        spec["pins"].append(dict(pin, id=9999-i, x_mm=x, y_mm=y))
    r = audit_handover_punchlist(spec)
    assert r["passed"] and r["metrics"]["pin_count"] == 128
    root = ET.fromstring(render_handover_punchlist_svg(spec))
    w, h = root.get("viewBox").split()[2:]
    assert root.get("width") == w+"mm" and root.get("height") == h+"mm"
    assert root.find("{*}rect").get("fill") == "#FFFFFF"
    anchors, pins = markers(root, "anchor"), markers(root, "pin")
    labels = root.findall('{*}text[@class="pin-label"]')
    assert len(anchors) == len(pins) == len(labels) == 128
    assert set(anchors) == set(pins) == {int(label.text) for label in labels}
    room_rect = root.find('{*}rect[@data-room="R01"]')
    ox, oy = float(room_rect.get("x")), float(room_rect.get("y"))
    for pin in spec["pins"]:
        i = pin["id"]
        u, v, radius = pins[i]
        assert anchors[i][:2] == (ox+pin["x_mm"], oy+pin["y_mm"])
        assert radius <= u <= float(w)-radius and radius <= v <= float(h)-radius
        assert v+radius < float(h)-200
    for (x, y, r1), (u, v, r2) in combinations(pins.values(), 2):
        assert math.dist((x, y), (u, v)) > r1+r2
        assert abs(x-u) > 148 or abs(y-v) > 72
    for label in labels:
        u, v, _ = pins[int(label.text)]
        assert label.get("text-anchor") == "middle"
        assert float(label.get("x")) == u and abs(float(label.get("y"))-v) < 24


def test_each_csv_retest_preserves_its_physical_units_and_pin_location():
    s, _ = case()
    s["pins"][0]["status"] = "open"
    rows = list(csv.DictReader(io.StringIO(render_handover_punchlist_csv(s))))
    assert len(rows) == 5 and all(r["Gate"] == "HOLD" for r in rows)
    for pin, row in zip(s["pins"], rows, strict=True):
        assert int(row["ID"]) == pin["id"]
        assert (float(row["X_mm"]), float(row["Y_mm"])) == (pin["x_mm"], pin["y_mm"])
        for k, v in (pin["test"] or {}).items():
            assert row[k] == v if k == "zone" else float(row[k]) == v
    assert rows[0]["Result"] == "HOLD" and rows[0]["Retest"] == "pass"
    assert rows[1]["duration_hours"] == "" and rows[4]["Retest"] == "visual"
