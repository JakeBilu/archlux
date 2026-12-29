"""G36 sheet splitting, moving hardware and service details."""

import json
import math
import random
from copy import deepcopy

import pytest

from archlux import audit_wardrobe_joinery, demo_wardrobe_spec, lint_wardrobe_joinery_qa
from archlux.lint_gate import ArchLuxGateError, G36_WARDROBE_JOINERY_QA


def codes(report):
    return {v["code"] for v in report["violations"]}


def test_default_opening_and_continuous_hem_clearance():
    s = demo_wardrobe_spec()
    before = deepcopy(s)
    r = audit_wardrobe_joinery(s)
    assert r["passed"] and s == before
    assert lint_wardrobe_joinery_qa(s).checks_run == [G36_WARDROBE_JOINERY_QA]
    assert r["sheets"][0]["pieces_mm"] == [[897, 2400], [897, 2400]]
    assert r["metrics"]["corner_arc_mm"] == pytest.approx(math.pi*75/2)
    assert r["metrics"]["clear_aisle_mm"] == 1060
    assert r["metrics"]["required_carcass_depth_mm"] == 565
    sweep = r["sweep"]
    assert not sweep["collisions"] and sweep["max_reach_mm"] == 900
    assert len(sweep["arc"]) == 61
    assert [item["kind"] for item in r["obstacles"]].count("drawer") == 3
    for pt in sweep["arc"]:
        assert math.hypot(pt["y_mm"] - 300, pt["z_mm"] - 1600) == pytest.approx(550)
        assert pt["hem_mm"] == pytest.approx(pt["z_mm"] - 1100)
    # The lowest hem is below the drawers but already clear in plan.
    assert sweep["min_hem_mm"] < 650
    assert sweep["drawer_gap_mm"] == pytest.approx(1600 + math.sqrt(550**2 - (520+50-300)**2) - 1100 - 650)


@pytest.mark.parametrize("w,h,fit", [(1220, 2440, True), (2440, 1220, True), (1221, 1600, False),
                                     (2441, 600, False), (1100, 2550, False)])
def test_flat_sheet_rotation(w, h, fit):
    s = demo_wardrobe_spec()
    s["panels"] = [dict(width_mm=w, height_mm=h)]
    r = audit_wardrobe_joinery(s)
    assert r["passed"] == fit
    assert ("HPL_SHEET" in codes(r)) != fit


def test_two_axis_joint_and_shadow_groove():
    s = demo_wardrobe_spec()
    p = s["panels"][0]
    p.update(width_mm=2446, height_mm=4886, seams_x_mm=[1223], seams_y_mm=[2443])
    r = audit_wardrobe_joinery(s)
    assert r["passed"] and r["sheets"][0]["pieces_mm"] == [[1220, 2440]] * 4
    p["gap_mm"] = 5
    assert codes(audit_wardrobe_joinery(s)) == {"HPL_SHEET", "HPL_JOINT"}
    p.update(width_mm=2440, height_mm=4880, seams_x_mm=[1220], seams_y_mm=[2440], joint="seam", gap_mm=0)
    assert audit_wardrobe_joinery(s)["passed"]
    p["seams_x_mm"] = [1000]
    assert codes(audit_wardrobe_joinery(s)) == {"HPL_SHEET"}
    p.update(joint="none", seams_x_mm=[1220])
    assert codes(audit_wardrobe_joinery(s)) == {"HPL_JOINT"}


def test_seeded_panel_splits_conserve_face_and_gaps():
    rng = random.Random(36)
    for _ in range(80):
        s = demo_wardrobe_spec()
        p = s["panels"][0]
        widths = [rng.randint(300, 1225) for _ in range(rng.randint(2, 8))]
        p.update(width_mm=sum(widths) + 6*(len(widths)-1),
                 seams_x_mm=[sum(widths[:i])+6*(i-1)+3 for i in range(1, len(widths))])
        r = audit_wardrobe_joinery(s)
        assert r["sheets"][0]["widths_mm"] == widths
        assert r["passed"] == (max(widths) <= 1220)


def test_contact_between_plot_samples_is_found_in_three_dimensions():
    s = demo_wardrobe_spec()
    s["drawers"] = None
    s["lift"]["garment_depth_mm"] = 10
    theta = math.radians(26.66)
    y, z = 300 + 550*math.sin(theta), 1600 + 550*math.cos(theta)
    # A tiny box grazes the upper leading corner of the rod between samples.
    bounds = [490, y+11.99, z+11.99, 510, y+15, z+15]
    s["obstacles"] = [dict(kind="shelf", bounds_mm=bounds)]
    r = audit_wardrobe_joinery(s)
    assert codes(r) == {"LIFT_SHELF"}
    assert all(pt["y_mm"] + 12 < bounds[1] or pt["z_mm"] + 12 < bounds[2] for pt in r["sweep"]["arc"])
    hit, = r["sweep"]["collisions"]
    assert hit["part"] == "rod" and hit["angle_deg"] == pytest.approx(26.66, abs=.002)
    # The identical section is safe outside the lift's X range.
    bounds[0], bounds[3] = 4, 35
    r = audit_wardrobe_joinery(s)
    assert r["passed"] and r["metrics"]["drawer_gap_mm"] is None


def test_rotating_arm_midpoint_hit_independent_of_rod_or_garment():
    s = demo_wardrobe_spec()
    s["obstacles"] = [dict(kind="shelf", bounds_mm=[42, 493, 1790, 48, 500, 1800])]
    r = audit_wardrobe_joinery(s)
    assert codes(r) == {"LIFT_SHELF"}
    assert {hit["part"] for hit in r["sweep"]["collisions"]} == {"left arm"}
    s["lift"]["travel_deg"] = 30
    assert audit_wardrobe_joinery(s)["passed"]


def test_handle_only_and_drawer_collisions_and_header_contact():
    s = demo_wardrobe_spec()
    s["drawers"].update(top_mm=965, handle_projection_mm=70)
    r = audit_wardrobe_joinery(s)
    assert codes(r) == {"LIFT_HANDLE"} and r["metrics"]["drawer_gap_mm"] > 0
    s["drawers"]["handle_projection_mm"] = 0
    assert audit_wardrobe_joinery(s)["passed"]
    s["drawers"]["top_mm"] = 1000
    r = audit_wardrobe_joinery(s)
    assert codes(r) == {"LIFT_DRAWER"} and r["metrics"]["drawer_gap_mm"] < 0
    assert r["sweep"]["collisions"][0]["angle_deg"] == pytest.approx(math.degrees(math.acos(500/550)))
    s["drawers"] = None
    s["doors"]["header_height_mm"] = 400
    assert codes(audit_wardrobe_joinery(s)) == {"LIFT_HEADER"}


def test_sampled_obstacle_overlap_is_always_reported_by_exact_sweep():
    rng = random.Random(360)
    for _ in range(80):
        s = demo_wardrobe_spec()
        s["drawers"] = None
        lift = s["lift"]
        end = lift["travel_deg"] = rng.uniform(5, 165)
        arm = lift["arm_mm"] = rng.uniform(520, 580)
        t = math.radians(rng.uniform(0, end))
        y, z = 300 + arm*math.sin(t) + rng.uniform(-50, 50), 1600 + arm*math.cos(t) - rng.uniform(0, 950)
        s["obstacles"] = [{"kind": "shelf", "bounds_mm": [450, y, z, 500, y+1, z+1]}]
        r = audit_wardrobe_joinery(s)
        assert "LIFT_SHELF" in codes(r)
        first = next(hit for hit in r["sweep"]["collisions"] if hit["part"] == "garment")
        assert first["angle_deg"] <= math.degrees(t) + 1e-7


@pytest.mark.parametrize("group,key,value,expected", [
    (None, "corner_radius_mm", 64.9, "HPL_CORNER_RADIUS"), (None, "toe_radius_mm", 54.9, "HPL_TOE_RADIUS"),
    ("cabinet", "service_mm", 0, "REAR_CAVITY"), ("cabinet", "carcass_depth_mm", 600, "CARCASS_DEPTH"),
    ("cabinet", "end_panel_depth_mm", 565, "END_PANEL"), ("cabinet", "notch_depth_mm", 11, "SKIRTING_DEPTH"),
    ("cabinet", "notch_height_mm", 89, "SKIRTING_HEIGHT"), ("doors", "beam_supported", False, "HEADER_SUPPORT"),
    ("doors", "bottom_track_mm", 1, "BOTTOM_TRACK"), ("doors", "clear_opening_mm", 915, "LIFT_BAY"),
    ("drawers", "handle_projection_mm", 81, "HANDLE_DOOR"), ("lift", "width_mm", 1151, "LIFT_WIDTH"),
    ("lift", "width_mm", 559, "LIFT_WIDTH"), ("lift", "arm_mm", 519, "LIFT_ARM"),
    ("lift", "arm_mm", 581, "LIFT_ARM"), ("lift", "garment_mm", 1049, "GARMENT_LENGTH"),
    ("lift", "garment_mm", 1151, "GARMENT_LENGTH"), ("lift", "pivot_z_mm", 1900, "LIFT_HEAD"),
    ("lift", "pivot_y_mm", 60, "LIFT_PIVOT"), ("lift", "pivot_y_mm", 551, "LIFT_PIVOT"),
    ("lift", "center_x_mm", 520, "LIFT_BAY"), ("lift", "travel_deg", 165, "HEM_FLOOR"),
    ("doors", "kind", "swing", "DRESSING_AISLE"),
])
def test_gate_detects_detail(group, key, value, expected):
    s = demo_wardrobe_spec()
    (s[group] if group else s)[key] = value
    assert expected in codes(audit_wardrobe_joinery(s))
    with pytest.raises(ArchLuxGateError):
        lint_wardrobe_joinery_qa(s)


def test_aisle_limit_switches_between_door_and_lift():
    s = demo_wardrobe_spec()
    s.update(corner_radius_mm=65, toe_radius_mm=55, aisle_mm=1200)
    s["cabinet"].update(retained_skirting=False, notch_height_mm=0)
    r = audit_wardrobe_joinery(s)
    assert r["passed"] and r["warnings"] and r["metrics"]["clear_aisle_mm"] == 900
    s["doors"].update(kind="swing", bottom_track_mm=5, beam_supported=False)
    s.update(aisle_mm=1510, min_aisle_mm=1000)
    assert audit_wardrobe_joinery(s)["passed"]
    s["aisle_mm"] -= .1
    assert codes(audit_wardrobe_joinery(s)) == {"DRESSING_AISLE"}


@pytest.mark.parametrize("key,value", [("panels", []), ("lift", None), ("doors", 1),
                                      ("min_aisle_mm", 899), ("obstacles", [{"kind": "shelf", "bounds_mm": [1]}])])
def test_invalid_model_is_not_a_pass(key, value):
    s = demo_wardrobe_spec()
    s[key] = value
    r = audit_wardrobe_joinery(s)
    assert r["status"] == "INVALID_SPEC"
    json.dumps(r, allow_nan=False)
