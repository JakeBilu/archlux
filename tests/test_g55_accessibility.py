"""Boundary, geometric witness and evidence tests for G55."""

import csv
import io
import json
import math
import random
from copy import deepcopy
from xml.etree import ElementTree as ET

import pytest

from archlux import (
    audit_accessibility, demo_accessibility_spec, lint_accessibility_ms1184_qa,
    render_accessibility_csv, render_accessibility_svg,
)
from archlux.lint_gate import ArchLuxGateError, G55_ACCESSIBILITY_MS1184_QA


def bath():
    s = demo_accessibility_spec()
    return s, s["rooms"][0]


def failures(s):
    r = audit_accessibility(s)
    json.dumps(r, allow_nan=False)
    return {v["code"] for v in r["violations"]}


def test_accessible_example_preserves_measurements_and_independent_spaces():
    s = demo_accessibility_spec()
    original = deepcopy(s)
    report = audit_accessibility(s)
    assert report == audit_accessibility(s) and s == original and report["status"] == "PASS"
    assert [r["kind"] for r in report["rooms"]] == ["bathroom", "bedroom", "corridor"]
    assert report["metrics"] == dict(room_count=3, minimum_turn_mm=1850, minimum_door_mm=900, ramp_ratio=13, wet_ptv=42)
    assert report["rooms"][0]["turn_diameter_mm"] == pytest.approx(2*math.hypot(1400-630, 1880-1320))
    assert lint_accessibility_ms1184_qa(s).checks_run == [G55_ACCESSIBILITY_MS1184_QA]


@pytest.mark.parametrize("width,state", [(849.999, "HOLD"), (850, "WARN"), (899, "WARN"), (900, "PASS")])
def test_clear_opening_minimum_and_preference(width, state):
    s, r = bath()
    r["door"]["clear_mm"] = width
    q = audit_accessibility(s)
    assert q["status"] == q["rooms"][0]["status"] == state
    assert bool(q["warnings"]) == (state == "WARN")
    assert q["passed"] == (width >= 850)


@pytest.mark.parametrize("opening,release,errors", [
    ("sliding", True, set()), ("out", False, {"EMERGENCY_RELEASE"}),
    ("in", True, {"RESCUE_OPENING"}), ("in", False, {"RESCUE_OPENING", "EMERGENCY_RELEASE"}),
])
def test_rescue_swing_and_release_are_independent(opening, release, errors):
    s, r = bath()
    r.update(turn_mm=[1700, 1700], fixtures_mm=[])
    r["door"].update(opening=opening, emergency_release=release)
    assert failures(s) == errors
    if errors:
        with pytest.raises(ArchLuxGateError):
            lint_accessibility_ms1184_qa(s)


@pytest.mark.parametrize("lip,existing,bevel,ok", [
    (0, False, False, True), (.01, True, False, False), (12, False, True, True),
    (12.001, False, True, False), (20, True, True, True), (20, True, False, False), (20.1, True, True, False),
])
def test_flush_and_bevelled_thresholds(lip, existing, bevel, ok):
    s, r = bath()
    r["door"].update(threshold_mm=lip, existing=existing, bevelled=bevel)
    assert ("THRESHOLD" not in failures(s)) == ok


def test_an_empty_box_of_exact_diameter_and_tangent_obstacle():
    s = demo_accessibility_spec()
    r = s["rooms"][2]
    r.update(width_mm=1500, depth_mm=1500, turn_mm=[750, 750])
    assert not failures(s)
    r["turn_mm"][0] -= .001
    assert failures(s) == {"TURN_CIRCLE"}
    r.update(width_mm=3000, depth_mm=3000, turn_mm=[1500, 1500], fixtures_mm=[[1950, 2100, 350, 450]])
    assert not failures(s)
    r["fixtures_mm"][0][1] -= .01
    assert failures(s) == {"TURN_CIRCLE"}


def test_folded_projection_and_entry_zone_cannot_be_ignored():
    s, r = bath()
    r.update(turn_mm=[2120, 1400], fixtures_mm=[])
    r["shower"]["folded_mm"] = 130
    assert not failures(s)
    r["shower"]["folded_mm"] = 131
    assert failures(s) == {"TURN_CIRCLE"}
    r.update(turn_mm=[1680, 1540], fixtures_mm=[[550, 0, 400, 150]])
    assert failures(s) == {"ENTRY_ZONE"}
    r["fixtures_mm"] = [[2590, 1450, 40, 30]]
    assert failures(s) == {"SEAT_FIT"}


def test_inward_sweep_is_quarter_disc_with_left_hinge():
    s = demo_accessibility_spec()
    r = s["rooms"][1]
    r["fixtures_mm"] = []
    r["door"].update(offset_mm=1200, opening="in", clear_mm=900)
    r["turn_mm"] = [2190, 1320]
    assert not failures(s)
    r["turn_mm"][0] -= 1
    assert failures(s) == {"TURN_CIRCLE"}
    r["turn_mm"] = [750, 1500]
    assert not failures(s)
    r["turn_mm"][1] -= 1
    assert failures(s) == {"TURN_CIRCLE"}


def test_seeded_obstacle_oracle_checks_edges_corners_and_containment():
    rng = random.Random(551)
    s = demo_accessibility_spec()
    r = s["rooms"][1]
    s["rooms"] = [r]
    s["ramp"] = None
    for _ in range(120):
        x, y = rng.randrange(4000), rng.randrange(3500)
        r["turn_mm"] = [x, y]
        r["fixtures_mm"] = [[rng.randrange(3600), rng.randrange(3100), 380, 380] for _ in range(5)]
        gaps = []
        for a, b, w, d in r["fixtures_mm"]:
            u, v = min(max(x, a), a+w), min(max(y, b), b+d)
            gaps.append(math.dist((x, y), (u, v)))
        diameter = 2*min(x, 4000-x, y, 3500-y, *gaps)
        report = audit_accessibility(s)
        assert report["metrics"]["minimum_turn_mm"] == pytest.approx(diameter)
        assert ("TURN_CIRCLE" in failures(s)) == (diameter < 1500)


@pytest.mark.parametrize("key,limit,bad,code", [
    ("height_mm", 450, 449.99, "SEAT_HEIGHT"), ("height_mm", 480, 481, "SEAT_HEIGHT"),
    ("depth_mm", 400, 399, "SEAT_DEPTH"), ("folded_mm", 150, 151, "FOLDED_PROJECTION"),
    ("backed", True, False, "SEAT_BACKING"), ("handheld", True, False, "HANDHELD"),
    ("holder_mm", 800, 799, "HOLDER_REACH"), ("holder_mm", 1100, 1101, "HOLDER_REACH"),
    ("mixer_mm", 800, 799, "MIXER_REACH"), ("mixer_mm", 1100, 1101, "MIXER_REACH"),
])
def test_seated_controls_and_wall_backing(key, limit, bad, code):
    s, r = bath()
    r["shower"][key] = limit
    assert not failures(s)
    r["shower"][key] = bad
    assert failures(s) == {code}


@pytest.mark.parametrize("key,value,code", [
    ("diameter_mm", 34.9, "GRAB_DIAMETER"), ("diameter_mm", 45.1, "GRAB_DIAMETER"),
    ("wall_gap_mm", 49.9, "KNUCKLE_CLEARANCE"), ("wall_gap_mm", 75.1, "KNUCKLE_CLEARANCE"),
    ("horizontal_length_mm", 599, "GRAB_LENGTH"), ("horizontal_height_mm", 851, "GRAB_HEIGHT"),
    ("vertical_top_mm", 1199, "VERTICAL_GRIP"), ("vertical_bottom_mm", 781, "VERTICAL_GRIP"),
    ("form", "horizontal", "GRAB_FORM"), ("form", "vertical", "GRAB_FORM"), ("form", "none", "GRAB_FORM"),
    ("backed", False, "GRAB_BACKING"),
])
def test_continuous_support_requires_both_axes(key, value, code):
    s, r = bath()
    bars = r["shower"]["bars"]
    bars.update(form="pair", diameter_mm=45, wall_gap_mm=50, horizontal_length_mm=600, vertical_top_mm=1200)
    assert not failures(s)
    bars[key] = value
    assert failures(s) == {code}


def test_shower_product_class_does_not_establish_wet_or_barefoot_performance():
    s, r = bath()
    r["floor"].update(wet_ptv=36, rating="R11")
    assert not failures(s)
    r["floor"].update(wet_ptv=35.99, rating="R13", barefoot_verified=False)
    assert failures(s) == {"WET_PTV", "BAREFOOT"}
    r["floor"].update(wet_ptv=52, rating="R10", barefoot_verified=True)
    assert failures(s) == {"WET_CLASS"}
    r["shower"] = None
    assert failures(s) == {"SHOWER_SEAT"}
    r["kind"] = "toilet"
    assert not failures(s)
    r["floor"]["rating"] = "R9"
    assert failures(s) == {"WET_CLASS"}


@pytest.mark.parametrize("key,bad,code", [
    ("width_mm", 1199.9, "RAMP_WIDTH"), ("rise_mm", 150.01, "RAMP_GRADE"), ("run_mm", 1799.99, "RAMP_GRADE"),
    ("top_landing_mm", 1199, "LANDING_LENGTH"), ("bottom_landing_mm", 1199, "LANDING_LENGTH"),
    ("left_kerb_mm", 99, "EDGE_KERB"), ("right_kerb_mm", 99, "EDGE_KERB"),
    ("top_level", False, "LEVEL_LANDING"), ("bottom_level", False, "LEVEL_LANDING"),
])
def test_ramp_both_ends_and_edges(key, bad, code):
    s, _ = bath()
    s["ramp"].update(run_mm=1800, width_mm=1200, top_landing_mm=1200, bottom_landing_mm=1200)
    assert not failures(s)
    s["ramp"][key] = bad
    assert failures(s) == {code}


@pytest.mark.parametrize("change", [
    {"width_mm": False}, {"depth_mm": math.nan}, {"turn_mm": [7]}, {"turn_mm": [3100, 1200]},
    {"fixtures_mm": [[2000, 1200, 1200, 1200]]}, {"fixtures_mm": [[1, 2, 3]]},
    {"fixtures_mm": [[0, 0, -5, 100]]}, {"unknown": True}, {"kind": "unknown"},
])
def test_invalid_room_refuses_review_artifacts(change):
    s, r = bath()
    r.update(change)
    assert "INVALID_SPEC" in failures(s)
    with pytest.raises(ValueError):
        render_accessibility_svg(s)


def test_drawing_and_table_identify_clipped_turning_locations():
    s, r = bath()
    r["turn_mm"] = [5, 5]
    root = ET.fromstring(render_accessibility_svg(s))
    circles = root.findall('{*}circle[@class="turn"]')
    rows = list(csv.DictReader(io.StringIO(render_accessibility_csv(s))))
    assert len(circles) == len(rows)-1 == 3
    assert all(c.get("data-diameter-mm") == "1500" for c in circles)
    assert float(circles[0].get("cx")) >= float(circles[0].get("r"))
    assert rows[0]["Turn_diameter_mm"] == "10" and rows[0]["Turn_margin_mm"] == "-745"
    assert rows[0]["Space_result"] == rows[-1]["Gate"] == "HOLD"


def test_register_separates_approach_measurements_and_room_readings():
    s, _ = bath()
    s["ramp"]["bottom_level"] = False
    rows = list(csv.DictReader(io.StringIO(render_accessibility_csv(s))))
    assert all(None not in row and None not in row.values() for row in rows)
    assert rows[0]["Holder_mm"] == "980" and rows[0]["Seat_height_mm"] == "465"
    assert rows[0]["Opening"] == "out" and rows[0]["Run_mm"] == ""
    ramp = rows[-1]
    assert ramp["Use"] == "ramp" and ramp["Bottom_level"] == "no"
    assert float(ramp["Run_mm"])/float(ramp["Rise_mm"]) == 13
    assert ramp["Space_result"] == rows[0]["Gate"] == "HOLD" and rows[0]["Space_result"] == "PASS"
    s["ramp"] = None
    assert len(list(csv.DictReader(io.StringIO(render_accessibility_csv(s))))) == 3
