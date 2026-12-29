"""G49 independent branch, trap, hydraulic and riser readback checks."""

import csv
import io
import json
import math
import random
from copy import deepcopy
from xml.etree import ElementTree as ET

import pytest

from archlux import (
    audit_sanitary_plumbing, compile_sanitary_plumbing, demo_sanitary_plumbing_spec,
    hazen_williams_head_m, lint_sanitary_plumbing_qa, render_sanitary_csv, render_sanitary_svg,
)
from archlux.lint_gate import ArchLuxGateError, G49_SANITARY_PLUMBING_QA


def codes(spec):
    report = audit_sanitary_plumbing(spec)
    json.dumps(report, allow_nan=False)
    return {c["code"] for c in report["violations"]}


def one_branch(**values):
    spec = demo_sanitary_plumbing_spec()
    branch = spec["branches"][0]
    branch.update(values)
    spec["branches"] = [branch]
    return spec


def test_profile_sum_local_scales_csv_and_riser_readback(tmp_path):
    s = demo_sanitary_plumbing_spec()
    before = deepcopy(s)
    svg, csv_file, receipt = [tmp_path / "issued" / ("example."+ext) for ext in ("svg", "csv", "json")]
    r = compile_sanitary_plumbing(s, svg, out_csv=csv_file, out_json=receipt)
    assert s == before and r == audit_sanitary_plumbing(s) == json.loads(receipt.read_text())
    assert r["passed"] and r["gate"] == "G49"
    assert svg.read_text() == render_sanitary_svg(s) and csv_file.read_text() == render_sanitary_csv(s)
    assert r["branches"][0]["profile_mm"] == [[0, 0], [2400, 40], [4200, 70]]
    root = ET.parse(svg).getroot()
    table = list(csv.DictReader(io.StringIO(csv_file.read_text())))
    assert len(table) == len(root.findall("{*}g")) == 5
    for g, source, row in zip(root.findall("{*}g"), s["branches"], table, strict=True):
        fall = sum(t["fall_mm"] for t in source["segments"])
        run = sum(t["run_mm"] for t in source["segments"])
        coords = [list(map(float, xy.split(","))) for xy in g.find("{*}polyline").get("points").split()]
        assert len(coords) == 1+len(source["segments"])
        assert coords[-1][1]-coords[0][1] == 31
        assert [float(el.get("data-station-mm")) for el in g.findall("{*}rect")] == source["cleanouts_mm"]
        vent = g.find('{*}path[@class="vent"]')
        assert (float(vent.get("data-station-mm")) if vent is not None else None) == source["vent_at_mm"]
        assert float(g.get("data-fall-mm")) == float(row["Fall_mm"]) == fall
        assert run == float(row["Run_mm"])
        assert row["Branch"].startswith(g.get("id")) and row["Result"] == "PASS"
        assert float(row["Recess_spare_mm"]) == source["recess_mm"]-source["outside_mm"]-source["cover_mm"]-fall
    spec = tmp_path / "measured.json"
    spec.write_text(json.dumps(s))
    checked = lint_sanitary_plumbing_qa(spec)
    assert checked.summary == r and checked.checks_run == [G49_SANITARY_PLUMBING_QA]


@pytest.mark.parametrize("name,bore,low,high,arm", [
    ("wc", 100, .0125, .025, 6000), ("floor_trap", 50, .02, .05, 3000),
    ("basin", 50, .02, .05, 1700), ("shower", 50, .02, .05, 3000),
    ("sink", 50, .02, .05, 3000), ("washing", 40, .025, .05, 1500),
    ("condensate", 40, .025, .05, 1500),
])
def test_nominal_bores_grade_windows_and_unvented_boundaries(name, bore, low, high, arm):
    s = one_branch(fixture=name, diameter_mm=bore, outside_mm=bore+10, recess_mm=800, trap_seal_mm=75,
                   vent="none", vent_at_mm=None, segments=[{"run_mm": arm, "fall_mm": low*arm}], indirect=True)
    branch = s["branches"][0]
    leg = branch["segments"][0]
    assert not codes(s)
    leg["fall_mm"] -= .001
    assert "MIN_SLOPE" in codes(s)
    leg["fall_mm"] = high*arm
    assert not codes(s)
    leg["fall_mm"] += .001
    assert codes(s) == {"MAX_SLOPE"}
    leg.update(run_mm=arm+1, fall_mm=low*(arm+1))
    assert codes(s) == {"VENT_DISTANCE"}
    for vent in ("aav", "open"):
        branch.update(vent=vent, vent_at_mm=arm)
        assert not codes(s)
        branch["vent_at_mm"] += .01
        assert codes(s) == {"VENT_DISTANCE"}
    branch.update(diameter_mm=bore-1, vent_at_mm=arm)
    assert "PIPE_DIAMETER" in codes(s)
    if name == "condensate":
        branch.update(indirect=False, diameter_mm=40)
        assert codes(s) == {"INDIRECT_WASTE"}


@pytest.mark.parametrize("fixture,idle,threshold", [
    ("wc", False, 50), ("wc", True, 75), ("floor_trap", False, 75), ("floor_trap", True, 75),
    ("shower", False, 50), ("basin", True, 75), ("washing", False, 50),
])
def test_seal_depth_thresholds_and_evaporation(fixture, idle, threshold):
    s = one_branch(fixture=fixture, idle=idle, trap_seal_mm=threshold)
    assert "TRAP_SEAL" not in codes(s)
    s["branches"][0]["trap_seal_mm"] -= .001
    assert "TRAP_SEAL" in codes(s)


def test_local_reversal_and_steep_grade_cannot_cancel_across_run():
    s = one_branch(segments=[dict(run_mm=2000, fall_mm=80), dict(run_mm=2000, fall_mm=-10)], recess_mm=200)
    assert codes(s) == {"RECESS_BUDGET", "MIN_SLOPE", "MAX_SLOPE", "SELF_CLEANSING"}
    r = audit_sanitary_plumbing(s)
    b = r["branches"][0]
    assert b["fall_mm"] == 70 and b["deepest_fall_mm"] == 80 and b["recess_spare_mm"] == -10
    assert "CLASH" in render_sanitary_svg(s)
    with pytest.raises(ArchLuxGateError):
        lint_sanitary_plumbing_qa(s)


@pytest.mark.parametrize("recess,chase,approval,failures", [
    (200, 0, False, set()), (199, 0, True, {"RECESS_BUDGET"}), (201, 1, False, {"SLAB_CHASE"}),
    (180, 20, False, {"SLAB_CHASE", "RECESS_BUDGET"}), (180, 20, True, set()),
])
def test_unapproved_slab_chase_never_extends_budget(recess, chase, approval, failures):
    assert codes(one_branch(recess_mm=recess, chase_mm=chase, structural_approval=approval)) == failures


@pytest.mark.parametrize("eyes,bad", [
    ([0, 12000], set()), ([0, 12000.001], {"CLEANOUT_SPACING"}), ([0, 10000], {"CLEANOUT_SPACING"}),
    ([12000], {"RODDING_ACCESS"}), ([], {"RODDING_ACCESS", "CLEANOUT_SPACING"}),
    ([0, 12000, 12000], {"INVALID_SPEC"}), ([0, 24001], {"INVALID_SPEC"}),
])
def test_rodding_covers_both_ends_and_each_interval(eyes, bad):
    assert codes(one_branch(cleanouts_mm=eyes, recess_mm=600, segments=[dict(run_mm=24000, fall_mm=400)])) == bad


def test_interceptor_duty_uses_simultaneous_inflow_and_larger_removal_envelope():
    s = demo_sanitary_plumbing_spec()
    g = s["grease"]
    g.update(fixture_flows_l_s=[.4, .2, .15], retention_s=90, working_volume_l=67.5,
             rated_flow_l_s=.75, lid_lift_mm=300)
    r = audit_sanitary_plumbing(s)
    assert r["passed"] and r["metrics"]["basket_spare_mm"] == 0
    assert r["metrics"]["retention_volume_l"] == pytest.approx(67.5)
    g.update(lid_lift_mm=301, working_volume_l=67.499, rated_flow_l_s=.7499)
    assert codes(s) == {"BASKET_CLEARANCE", "GREASE_VOLUME", "GREASE_FLOW"}
    g.update(lid_lift_mm=10, basket_lift_mm=301)
    assert "BASKET_CLEARANCE" in codes(s)


def test_pump_duty_and_gravity_paths_have_distinct_pressures_and_flows():
    s = demo_sanitary_plumbing_spec()
    w = s["water"]
    m = audit_sanitary_plumbing(s)["metrics"]
    assert m["required_reserve_l"] == 6*180
    assert m["equivalent_length_m"] == 44
    assert m["friction_m"] == pytest.approx(3.405306813)
    assert m["tdh_m"] == pytest.approx(6+3.405306813+180000/9806.65)
    assert m["residual_bar"] == pytest.approx((32-6-3.405306813)*.0980665)
    assert m["bypass_bar"] == pytest.approx(.33113956)
    w.update(usable_tank_l=1080, pump_head_m=m["tdh_m"])
    assert not codes(s)
    w.update(pump_head_m=m["tdh_m"]-.001, usable_tank_l=1079.9, bypass=False)
    assert codes(s) == {"PUMP_TDH", "TANK_RESERVE", "GRAVITY_BYPASS"}
    assert audit_sanitary_plumbing(s)["metrics"]["bypass_bar"] is None
    rows = list(csv.DictReader(io.StringIO(render_sanitary_csv(s))))
    assert all(row["Result"] == "PASS" and row["Gate"] == "CLASH" for row in rows)
    w.update(bypass=True, bypass_drop_m=-1, rainshower_bar=1)
    assert {"GRAVITY_BYPASS", "RAINSHOWER_TARGET"} <= codes(s)
    w.update(pump_head_m=45, usable_tank_l=2160, reserve_hours=48, bypass_drop_m=4, rainshower_bar=2)
    assert not codes(s)


def test_hazen_williams_scaling_properties():
    rng = random.Random(49)
    for _ in range(100):
        q, d, length = rng.uniform(.1, 2), rng.uniform(15, 60), rng.uniform(5, 60)
        h = hazen_williams_head_m(q, d, length)
        assert hazen_williams_head_m(q, d, length, length) == pytest.approx(2*h)
        assert hazen_williams_head_m(q*2, d, length) == pytest.approx(2**1.852*h)
        assert hazen_williams_head_m(q, 2*d, length) == pytest.approx(h/2**4.87)
        assert hazen_williams_head_m(q, d, length, hw_c=70) == pytest.approx(2**1.852*h)


@pytest.mark.parametrize("key,bad", [
    ("diameter_mm", True), ("outside_mm", 90), ("trap_seal_mm", math.nan), ("fixture", "storm"),
    ("structural_approval", 1), ("segments", []), ("segments", [dict(run_mm=0, fall_mm=0)]),
    ("idle", "no"), ("vent_at_mm", 4201), ("vent", "uncertain"), ("private", "<injected>"),
])
def test_bad_branch_data_blocks_issue(tmp_path, key, bad):
    s = one_branch(**{key: bad})
    r = compile_sanitary_plumbing(s, tmp_path/"absent.svg", out_json=tmp_path/"error.json")
    assert r["status"] == "INVALID_SPEC" and not (tmp_path/"absent.svg").exists()
    assert "<injected>" not in json.dumps(r, allow_nan=False)
    with pytest.raises(ValueError):
        render_sanitary_csv(s)


@pytest.mark.parametrize("key,value", [
    ("pipe_id_mm", 0), ("hw_c", 0), ("flow_l_s", -1), ("occupants", 1.5), ("bypass", 1),
    ("pump_head_m", math.inf), ("reserve_hours", 0), ("fittings_m", math.nan),
])
def test_bad_supply_cannot_pass(key, value):
    s = demo_sanitary_plumbing_spec()
    s["water"][key] = value
    assert "INVALID_SPEC" in codes(s)
