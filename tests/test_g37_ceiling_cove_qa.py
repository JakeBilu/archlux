"""G37 finite lip intersections, upper wash and MEP stacks."""

import json
import math
import random
from copy import deepcopy

import pytest

from archlux import audit_ceiling_cove, demo_ceiling_cove_spec, lint_ceiling_cove_qa
from archlux.lint_gate import ArchLuxGateError, G37_CEILING_COVE_QA


def codes(report):
    return {v["code"] for v in report["violations"]}


def test_default_sections_rays_and_service_allowances():
    s = demo_ceiling_cove_spec()
    before = deepcopy(s)
    r = audit_ceiling_cove(s)
    assert s == before and r["passed"] and r["gate"] == "G37"
    assert lint_ceiling_cove_qa(s).checks_run == [G37_CEILING_COVE_QA]
    assert set(r["sections"]) == {"cove", "arch"}
    m = r["metrics"]
    assert (m["visible_rays"], m["ray_count"]) == (0, 144)
    assert m["wash_clearance_mm"] == pytest.approx(190 * (90-12.5)/(170+90) - 45)
    assert m["required_plenum_mm"] == 280+35+50
    assert m["plenum_spare_mm"] == 35 and m["track_spare_mm"] == 47.5
    assert m["hatch_clear_mm"] == [480, 480] and m["required_pelmet_mm"] == 220
    radius = r["arch"]["radius_mm"]
    assert radius == pytest.approx((2400**2 + 900**2) / (2 * 900))
    tx, tz = r["sections"]["arch"]["wash_target_mm"]
    assert math.hypot(tx-2400, tz-(1760+900-radius)) == pytest.approx(radius)
    for section in r["sections"].values():
        assert {a["side"] for a in section["rays"]} == {"left", "right"}
        assert {a["eye_mm"] for a in section["rays"]} == {1150, 1650}
        assert {320, 2150, 4480} <= {a["observer_mm"] for a in section["rays"]}


def test_ray_stops_at_shelf_lip_front_top_or_bare_tape():
    s = demo_ceiling_cove_spec()
    s["observer_mm"] = 320
    for lip, shield, expected in [(45, "lip", [170, 1600]), (27, "lip", [161, 1597]),
                                   (25, "visible", [80, 1570])]:
        s["cove"]["lip_above_led_mm"] = lip
        r = audit_ceiling_cove(s)
        assert r["metrics"]["ray_count"] == 136  # endpoint de-duplicated
        left_seated, _, left, _ = r["sections"]["arch"]["rays"][:4]
        other = r["sections"]["arch"]["rays"][-1]
        assert left["shield"] == shield and left["hit_mm"] == pytest.approx(expected)
        assert other["hit_mm"] == pytest.approx([4800-expected[0], expected[1]])
        assert left_seated["shield"] == "shelf" and left_seated["hit_mm"][1] == 1545
        assert left["visible"] == (shield == "visible")


def test_prescriptive_lip_can_still_leave_bare_led_and_taller_can_block_wash():
    s = demo_ceiling_cove_spec()
    s["arch"]["spring_mm"] = 1650
    r = audit_ceiling_cove(s)
    assert codes(r) == {"BARE_LED"}
    assert r["sections"]["cove"]["visible_count"] == 0
    assert r["sections"]["arch"]["visible_count"] > 0
    s["cove"]["lip_above_led_mm"] = 70
    r = audit_ceiling_cove(s)
    assert r["metrics"]["visible_rays"] == 0 and codes(r) == {"WASH_CLEARANCE"}
    s["arch"] = None
    s["cove"]["lip_above_led_mm"] = 40
    r = audit_ceiling_cove(s)
    assert r["passed"] and set(r["sections"]) == {"cove"}
    s["cove"]["lip_above_led_mm"] = -25
    assert codes(audit_ceiling_cove(s)) == {"L_LIP", "BARE_LED"}


def test_seeded_ray_witnesses_are_collinear_and_bound_entire_span():
    rng = random.Random(37)
    for _ in range(50):
        s = demo_ceiling_cove_spec()
        s["observer_mm"] = rng.uniform(320, 4480)
        s["arch"]["spring_mm"] = rng.uniform(1450, 1850)
        s["cove"].update(lip_above_led_mm=rng.uniform(-25, 80), setback_mm=rng.uniform(25, 155),
                         drop_mm=rng.uniform(100, 260))
        r = audit_ceiling_cove(s)
        for section in r["sections"].values():
            worst = {}
            for a in section["rays"]:
                x, z = a["emitter_mm"]
                hx, hz = a["hit_mm"]
                u = (hx - x)/(a["observer_mm"] - x)
                assert 0 <= u <= 1
                assert hz == pytest.approx(z + u * (a["eye_mm"] - z))
                assert a["visible"] == (a["margin_mm"] < -1e-9)
                key = a["side"], a["eye_mm"]
                if key not in worst or worst[key]["margin_mm"] > a["margin_mm"]:
                    worst[key] = a
            assert all(a["observer_mm"] in (320, 4480) for a in worst.values())


@pytest.mark.parametrize("group,field,value,code", [
    ("cove", "downstand_mm", 1, "TOP_FLUSH"), ("cove", "lip_above_led_mm", 39.9, "L_LIP"),
    ("cove", "setback_mm", 20, "WASH_CLEARANCE"), ("arch", "spring_mm", 1850, "ARCH_CROWN"),
    ("cassette", "body_mm", 239, "CASSETTE_BODY"), ("cassette", "body_mm", 299, "CASSETTE_BODY"),
    ("cassette", "fall_mm", 44.9, "CONDENSATE_FALL"), ("cassette", "fall_mm", -1, "CONDENSATE_FALL"),
    ("cassette", "hanger_mm", 71, "PLENUM"), ("cassette", "obstruction_mm", 31, "ACCESS_HATCH"),
    ("cassette", "hatch_width_mm", 449, "ACCESS_HATCH"), ("cassette", "hatch_depth_mm", 449, "ACCESS_HATCH"),
    ("track", "voltage_v", 48, "TRACK_SYSTEM"), ("track", "flanged", False, "TRACK_SYSTEM"),
    ("track", "board_mm", 11.9, "BOARD"), ("track", "board_mm", 15.1, "BOARD"),
    ("track", "route", "beam", "TRACK_CLASH"), ("track", "route", "furring", "TRACK_CLASH"),
    ("track", "bay_width_mm", 25, "BATTEN_WIDTH"), ("track", "bay_depth_mm", 17, "TRACK_CLASH"),
    ("pelmet", "clear_width_mm", 219, "PELMET"),
])
def test_known_conflict(group, field, value, code):
    s = demo_ceiling_cove_spec()
    s[group][field] = value
    assert code in codes(audit_ceiling_cove(s))
    with pytest.raises(ArchLuxGateError):
        lint_ceiling_cove_qa(s)


def test_required_drain_run_reserves_fall_even_if_pipe_is_flat():
    s = demo_ceiling_cove_spec()
    s["cassette"].update(run_mm=9000, fall_mm=0, body_mm=298, obstruction_mm=30)
    r = audit_ceiling_cove(s)
    assert codes(r) == {"CONDENSATE_FALL", "PLENUM"}
    assert r["metrics"]["required_plenum_mm"] == 298+35+90
    s["slab_mm"] = 2700 + 298 + 35 + 90
    s["cassette"]["fall_mm"] = 90
    assert audit_ceiling_cove(s)["passed"]
    s["cassette"]["fall_mm"] += .1
    assert codes(audit_ceiling_cove(s)) == {"PLENUM"}


@pytest.mark.parametrize("route", ["furring", "beam", "between_battens"])
def test_board_stack_and_batten_routing_are_alternatives(route):
    s = demo_ceiling_cove_spec()
    t = s["track"]
    t.update(route=route, board_mm=15, layers=2, recess_mm=30, bay_width_mm=0)
    assert audit_ceiling_cove(s)["passed"]
    t["layers"] = 1
    assert not audit_ceiling_cove(s)["passed"]
    t.update(bay_width_mm=26, bay_depth_mm=15)
    assert audit_ceiling_cove(s)["passed"] == (route == "between_battens")
    t.update(board_mm=12, layers=2)
    assert audit_ceiling_cove(s)["passed"] == (route == "between_battens")


@pytest.mark.parametrize("kind,limit", [("single", 150), ("double", 200), ("motorized_double", 220)])
def test_pelmet_threshold(kind, limit):
    s = demo_ceiling_cove_spec()
    s["pelmet"].update(kind=kind, clear_width_mm=limit)
    assert audit_ceiling_cove(s)["passed"]
    s["pelmet"]["clear_width_mm"] -= .1
    assert codes(audit_ceiling_cove(s)) == {"PELMET"}


@pytest.mark.parametrize("group,field,value", [
    ("arch", "rise_mm", 2401), ("arch", "rise_mm", 1e-320), (None, "observer_mm", 319),
    ("cove", "setback_mm", 12.5), ("cove", "setback_mm", 180),
    ("cove", "lip_above_led_mm", -26), ("track", "layers", True), ("track", "layers", 3),
    ("track", "route", "unsupported"), ("cassette", "body_mm", math.inf),
])
def test_invalid_geometry_or_ambiguous_measurements(group, field, value):
    s = demo_ceiling_cove_spec()
    (s[group] if group else s)[field] = value
    r = audit_ceiling_cove(s)
    assert r["status"] == "INVALID_SPEC"
    json.dumps(r, allow_nan=False)
