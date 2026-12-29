"""G42 finished opening, articulated leaf and continuous vehicle geometry."""

import json
import math
import random
from copy import deepcopy

import numpy as np
import pytest

from archlux import audit_entrance_gate, demo_entrance_gate_spec, lint_entrance_gate_qa, vehicle_clearance
from archlux.entrance_gate_qa import gate_reach
from archlux.lint_gate import ArchLuxGateError, G42_ENTRANCE_GATE_QA


def codes(r):
    return {v["code"] for v in r["violations"]}


def test_finished_piers_versus_catalogue_and_fitting_allowances():
    s = demo_entrance_gate_spec()
    before = deepcopy(s)
    r = audit_entrance_gate(s)
    assert s == before and r["passed"] and r == audit_entrance_gate(s)
    assert lint_entrance_gate_qa(s).checks_run == [G42_ENTRANCE_GATE_QA]
    m = r["metrics"]
    assert m["clear_opening_mm"] == 4671 and m["fitting_margin_mm"] == 41
    assert m["vehicle_length_mm"] == 4900 and m["bumper_mm"] == 1500
    assert m["min_clearance_mm"] == pytest.approx(32.3866190096)
    s["gate"]["catalogue_mm"] = round(16*304.8)
    r = audit_entrance_gate(s)
    assert codes(r) == {"CLEAR_OPENING"}
    assert r["metrics"]["oversize_mm"] == 206 and r["metrics"]["fitting_margin_mm"] == -236
    s["gate"]["catalogue_mm"] = 4641
    assert audit_entrance_gate(s)["passed"]
    s["gate"]["cut_rc"] = True
    assert codes(audit_entrance_gate(s)) == {"RC_COLUMN"}
    with pytest.raises(ArchLuxGateError):
        lint_entrance_gate_qa(s)


def test_suv_bumper_wing_and_parking_position():
    s = demo_entrance_gate_spec()
    s["vehicle"].update(wheelbase_mm=3000, front_overhang_mm=1050, rear_overhang_mm=1050,
                        width_mm=1980, clearance_mm=155)
    s["parking"]["bay_depth_mm"] = 6430
    r = audit_entrance_gate(s)
    assert r["metrics"]["vehicle_length_mm"] == 5100 and "GATE_SWING" in codes(r)
    s["parking"]["center_x_mm"] = 2335.5
    assert audit_entrance_gate(s)["passed"]
    s["gate"]["kind"] = "double_swing"
    assert "GATE_SWING" in codes(audit_entrance_gate(s))
    s["parking"].update(center_x_mm=600, bay_depth_mm=5100)
    assert {"BAY_WIDTH", "BAY_DEPTH", "GATE_SWING"} <= codes(audit_entrance_gate(s))


def test_bifold_envelope_against_independent_linkage_sampling():
    half = 2300
    theta = np.linspace(0, math.pi/2, 16001)
    tx, ty = half/2*np.cos(theta), half/2*np.sin(theta)
    for x in np.linspace(0, half, 24):
        # At the bumper edge the panel heights are piecewise linear along
        # each segment from the hinge via the elbow to the free end.
        first = np.where(x <= tx, x/tx*ty, 0)
        second = np.where((tx < x) & (x <= 2*tx), (2-x/tx)*ty, 0)
        exact = gate_reach("trackless_bifold", half, x)
        sampled = max(first.max(), second.max(), half/2 if x == 0 else 0)
        assert exact >= sampled-1e-8
        assert exact-sampled < 1.5
    assert gate_reach("double_swing", half, 0) == half
    assert gate_reach("bifold", half, half) == 0


def test_flat_road_and_exact_crest_between_display_frames():
    v = demo_entrance_gate_spec()["vehicle"]
    flat = vehicle_clearance([[0, 80], [5000, 80]], v)
    assert all(row["clear_mm"] == 135 for row in flat["minima"].values())
    # A symmetric crest has its worst case with the axles equidistant.
    crest = vehicle_clearance([[-5000, -500], [0, 0], [5000, -500]], v)
    worst = crest["minima"]["belly"]
    assert worst["x_mm"] == 0 and worst["clear_mm"] == pytest.approx(135-2875*.1/2)
    assert worst["angle_deg"] == pytest.approx(0, abs=1e-9)
    assert worst["rear_mm"][0] == pytest.approx(-2875/2)


def test_sharp_transitions_detect_front_underbody_and_rear_contacts():
    s = demo_entrance_gate_spec()
    s["profile_mm"] = [[0, 0], [5000, 1000]]
    r = audit_entrance_gate(s)
    assert codes(r) == {"APPROACH", "BREAKOVER", "DEPARTURE"}
    assert r["metrics"]["front_gap_mm"] == pytest.approx(135-1025*.2)
    assert r["metrics"]["approach_deg"] == pytest.approx(math.degrees(math.atan(135/1025)))
    assert r["metrics"]["breakover_deg"] == pytest.approx(2*math.degrees(math.atan(270/2875)))
    for v in r["vehicle_sweep"]["minima"].values():
        assert math.dist(v["front_mm"], v["rear_mm"]) == pytest.approx(2875)
        assert v["underside_z_mm"]-v["road_z_mm"] == pytest.approx(v["clear_mm"])


def test_seeded_exact_gaps_bound_independently_solved_wheel_positions():
    rng = random.Random(42)
    v = demo_entrance_gate_spec()["vehicle"]
    for _ in range(28):
        v.update(wheelbase_mm=rng.randint(2825, 3000), clearance_mm=rng.randint(135, 155),
                 front_overhang_mm=rng.randint(920, 1050), rear_overhang_mm=rng.randint(920, 1050))
        points = [[0, 0]]
        for _ in range(5):
            run = rng.randint(100, 1900)
            points.append([points[-1][0]+run, points[-1][1]+rng.uniform(-.4, .4)*run])
        xs, zs = np.array(points).T
        result = vehicle_clearance(points, v)
        w, h = v["wheelbase_mm"], v["clearance_mm"]

        def road(x):
            return np.interp(x, xs, zs)

        x = np.linspace(-w-1400, xs[-1]+1400, 1501)
        z, lo, hi = road(x), np.zeros_like(x), np.zeros_like(x)+w
        for _ in range(40):
            u = (lo+hi)/2
            too_long = u**2+(road(x+u)-z)**2 > w*w
            lo, hi = np.where(too_long, lo, u), np.where(too_long, u, hi)
        p = (road(x+u)-z)/u
        ends = [x+(k-h*p)*u/w for k in (-v["rear_overhang_mm"], 0, w, w+v["front_overhang_mm"])]
        for key, a, b in zip(("rear", "belly", "front"), ends, ends[1:]):
            gaps = [(z+p*(q-x)+h*w/u-road(q)).min() for q in (a, b, *(np.clip(t, a, b) for t in xs))]
            witness = result["minima"][key]
            assert witness["clear_mm"] <= min(gaps)+1e-6
            assert min(gaps)-witness["clear_mm"] < 5
            assert math.dist(witness["front_mm"], witness["rear_mm"]) == pytest.approx(w)
            for pos, level in (witness["front_mm"], witness["rear_mm"]):
                assert level == pytest.approx(road(pos), abs=1e-7)


def test_leaf_mass_gravity_lever_and_support_set():
    s = demo_entrance_gate_spec()
    d = s["door"]
    m = audit_entrance_gate(s)["metrics"]
    mass = 1.524*2.438*32+7
    assert m["leaf_mass_kg"] == pytest.approx(mass)
    assert m["gravity_moment_nm"] == pytest.approx(mass*9.80665*.602)
    d["support"] = "hinges"
    r = audit_entrance_gate(s)
    assert r["metrics"]["gravity_moment_nm"] == pytest.approx(mass*9.80665*.762)
    assert codes(r) == {"DOOR_SWING"}
    assert r["door_contacts"][0]["kind"] == "shoe_cabinet"
    assert r["door_contacts"][0]["angle_deg"] == pytest.approx(54.29257, abs=1e-4)
    d["obstacles"][0]["bounds_mm"] = [780, 1500, 1780, 1850]
    assert audit_entrance_gate(s)["passed"]
    d["hinge_count"] = 4
    assert codes(audit_entrance_gate(s)) == {"HEAVY_HINGES"}
    d.update(hinge_count=5, heavy_ball_bearing=False)
    assert codes(audit_entrance_gate(s)) == {"HEAVY_HINGES"}


@pytest.mark.parametrize("field,value,code", [
    ("rated_kg", 149.99, "SUPPORT_RATING"), ("rated_moment_nm", 500, "SUPPORT_MOMENT"),
    ("floor_header_set", False, "PIVOT_SET"), ("pivot_offset_mm", 0, "PIVOT_SET"),
    ("jamb_anchored", False, "JAMB_ANCHOR"), ("lintel_anchored", False, "LINTEL_ANCHOR"),
    ("areal_mass_kg_m2", 45, "SUPPORT_RATING"),
])
def test_leaf_support_failures(field, value, code):
    s = demo_entrance_gate_spec()
    s["door"][field] = value
    assert code in codes(audit_entrance_gate(s))


@pytest.mark.parametrize("bounds,part", [([850, 540, 870, 545], "leaf"), ([-100, -110, -80, -90], "heel")])
def test_mid_swing_contact_with_clear_closed_and_open_positions(bounds, part):
    s = demo_entrance_gate_spec()
    s["door"]["obstacles"] = [dict(kind="column", bounds_mm=bounds)]
    r = audit_entrance_gate(s)
    assert codes(r) == {"DOOR_SWING"}
    contact, = r["door_contacts"]
    assert contact["part"] == part and 0 < contact["angle_deg"] < 90
    s["door"]["travel_deg"] = contact["angle_deg"]-.1
    assert audit_entrance_gate(s)["passed"]


@pytest.mark.parametrize("points", [[], [[0, 0]], [[0, 0], [0, 1]], [[10, 0], [9, 0]],
                                    [[0, 0], [100, 101]], [[0, math.nan], [20, 0]]])
def test_reject_invalid_station_chain(points):
    s = demo_entrance_gate_spec()
    s["profile_mm"] = points
    r = audit_entrance_gate(s)
    assert r["status"] == "INVALID_SPEC"
    json.dumps(r, allow_nan=False)
