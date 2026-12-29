"""G56 finished-level geometry, strict apertures and full-scale section readback."""

import csv
import io
import json
import math
import random
import re
from copy import deepcopy
from itertools import accumulate, pairwise
from xml.etree import ElementTree as ET

import pytest

from archlux import (
    audit_staircase, demo_staircase_spec, lint_staircase_ergonomics_qa, render_staircase_csv, render_staircase_svg,
)
from archlux.lint_gate import ArchLuxGateError, G56_STAIRCASE_ERGONOMICS_QA


def errors(s):
    report = audit_staircase(s)
    json.dumps(report, allow_nan=False)
    return {v["code"] for v in report["violations"]}


def straight():
    s = demo_staircase_spec()
    for t in s["treads"]:
        t.update(winder=None, going_mm=285)
    return s


def test_first_last_and_intermediate_levels_include_the_correct_finish_once():
    s = demo_staircase_spec()
    original = deepcopy(s)
    report = audit_staircase(s)
    assert report == audit_staircase(s) and s == original and report["passed"]
    m = report["metrics"]
    assert m["first_riser_mm"] == m["last_riser_mm"] == 165
    assert m["riser_count"] == 16 and m["winder_count"] == 3
    assert m["finished_height_mm"] == 2650+20-30 == 2640
    assert m["run_mm"] == pytest.approx(12*285+545*math.pi/2)
    assert m["stride_min_mm"] == 615
    assert [t["level_mm"] for t in report["steps"]] == list(range(165, 2641, 165))
    assert report["steps"][-1]["going_mm"] is None
    assert lint_staircase_ergonomics_qa(s).checks_run == [G56_STAIRCASE_ERGONOMICS_QA]


@pytest.mark.parametrize("key,delta,first,last", [
    ("lower_finish_mm", 5, 160, 165), ("upper_finish_mm", 5, 165, 170),
    ("lower_finish_mm", -4, 169, 165), ("upper_finish_mm", -4, 165, 161),
])
def test_site_finish_changes_localise_to_adjacent_rise(key, delta, first, last):
    s = straight()
    s[key] += delta
    r = audit_staircase(s)
    assert r["metrics"]["first_riser_mm"] == first and r["metrics"]["last_riser_mm"] == last
    assert r["metrics"]["riser_spread_mm"] == abs(delta)
    assert errors(s) == {"RISER_SPREAD"}
    with pytest.raises(ArchLuxGateError):
        lint_staircase_ergonomics_qa(s)


@pytest.mark.parametrize("tolerance", [3, 3.5, 4, 5])
def test_tolerance_is_an_inclusive_full_range_not_deviation_from_average(tolerance):
    s = straight()
    s["tolerance_mm"] = tolerance
    s["treads"][8]["finish_mm"] += tolerance/2
    assert not errors(s)
    s["treads"][8]["finish_mm"] += .001
    assert errors(s) == {"RISER_SPREAD"}
    r = audit_staircase(s)
    assert [t["id"] for t in r["steps"] if t["status"] == "HOLD"] == ["S09", "S10"]
    s["treads"][8]["finish_mm"] = 15
    s["treads"][8]["going_mm"] += tolerance
    assert not errors(s)
    s["treads"][8]["going_mm"] += .001
    assert errors(s) == {"GOING_SPREAD"}


def test_unchanged_finished_height_does_not_mask_reversed_end_rise_errors():
    s = straight()
    s["lower_finish_mm"] += 9
    s["upper_finish_mm"] += 9
    m = audit_staircase(s)["metrics"]
    assert m["finished_height_mm"] == 2640 and m["riser_spread_mm"] == 18
    assert errors(s) == {"RISER_SPREAD", "BLONDEL"}


def test_surface_datum_translation_changes_no_finished_geometry():
    s = demo_staircase_spec()
    before = audit_staircase(s)
    s["lower_finish_mm"] += 7
    s["upper_finish_mm"] += 7
    for tread in s["treads"]:
        tread["finish_mm"] += 7
    assert audit_staircase(s)["metrics"] == before["metrics"]
    s["rough_height_mm"] += 1
    assert errors(s) == {"FLOOR_CLOSURE"}


def test_seeded_level_oracle_for_every_tread_and_stride():
    rng = random.Random(560)
    for _ in range(80):
        s = demo_staircase_spec()
        s["lower_finish_mm"], s["upper_finish_mm"] = rng.randrange(60), rng.randrange(60)
        for t in s["treads"]:
            t.update(finish_mm=rng.randrange(10, 35), rough_rise_mm=rng.randint(145, 178))
            if t["winder"]:
                t["winder"].update(inner_radius_mm=rng.randrange(190, 275), angle_deg=rng.uniform(25, 36))
            else:
                t["going_mm"] = rng.randint(250, 300)
        raw = [t["rough_rise_mm"] for t in s["treads"]]+[s["landing"]["rough_rise_mm"]]
        s["rough_height_mm"] = sum(raw)
        finish = [s["lower_finish_mm"], *(t["finish_mm"] for t in s["treads"]), s["upper_finish_mm"]]
        levels = [x+z for x, z in zip(accumulate(raw, initial=0), finish, strict=True)]
        rises = [b-a for a, b in pairwise(levels)]
        goings = []
        for t in s["treads"]:
            arc = t["winder"]
            goings.append((arc["inner_radius_mm"]+300)*math.tau*arc["angle_deg"]/360 if arc else t["going_mm"])
        report = audit_staircase(s)
        steps, m = report["steps"], report["metrics"]
        assert [t["riser_mm"] for t in steps] == rises
        assert [t["x_mm"] for t in steps] == pytest.approx(list(accumulate(goings, initial=0)))
        assert [t["stride_mm"] for t in steps] == pytest.approx([2*r+g for r, g in zip(rises, goings+[goings[-1]], strict=True)])
        assert m["finished_height_mm"] == levels[-1]-levels[0]
        assert m["riser_spread_mm"] == max(rises)-min(rises)
        assert m["going_spread_mm"] == pytest.approx(max(goings)-min(goings))


@pytest.mark.parametrize("going,ok", [(269.99, False), (270, True), (310, True), (310.01, False)])
def test_blondel_includes_landing_without_inventing_an_extra_going(going, ok):
    s = straight()
    for t in s["treads"]:
        t["going_mm"] = going
    r = audit_staircase(s)
    assert r["metrics"]["run_mm"] == pytest.approx(going*15)
    assert r["passed"] == ok
    assert len([c for c in r["checks"] if c["code"] == "BLONDEL"]) == 16
    if not ok:
        assert errors(s) == {"BLONDEL"}


@pytest.mark.parametrize("field,value,code", [
    ("nosing_mm", 25.001, "NOSING"), ("contrasting", False, "CONTRAST"),
    ("slip_resistant", False, "ANTI_SLIP"), ("open_gap_mm", 100, "OPEN_RISER"),
])
@pytest.mark.parametrize("index", [0, 8, 15])
def test_single_bad_edge_anywhere_including_the_top_landing(index, field, value, code):
    s = demo_staircase_spec()
    edge = (s["treads"]+[s["landing"]])[index]
    edge.update(nosing_mm=25, open_gap_mm=99.999)
    assert not errors(s)
    edge[field] = value
    assert errors(s) == {code}
    assert audit_staircase(s)["violations"][0]["target"] == f"S{index+1:02d}"


@pytest.mark.parametrize("key,limit,code", [
    ("baluster_gaps_mm", 100, "BALUSTER_GAP"), ("glass_bottom_gaps_mm", 100, "GLASS_BOTTOM"),
    ("glass_post_gaps_mm", 100, "GLASS_POST"), ("triangle_gaps_mm", 150, "TRIANGLE_THROAT"),
])
def test_every_aperture_excludes_the_exact_sphere_diameter(key, limit, code):
    s = demo_staircase_spec()
    s["guard"][key] = [0, limit-.001, 20]
    assert not errors(s)
    s["guard"][key][1] += .001
    assert errors(s) == {code}
    s["guard"][key] = []
    assert errors(s) == {code}


@pytest.mark.parametrize("edge,nose,ok", [
    ("rounded", 25, True), ("bevelled", 22, True), ("hooked", 1, False),
    ("sharp", 0, False), ("flush", 0, True), ("flush", 1, False),
])
def test_short_projection_does_not_hide_a_snagging_edge(edge, nose, ok):
    s = demo_staircase_spec()
    t = s["treads"][3]
    t.update(nosing_profile=edge, nosing_mm=nose)
    assert errors(s) == (set() if ok else {"NOSING_PROFILE"})
    row = list(csv.DictReader(io.StringIO(render_staircase_csv(s))))[3]
    assert row["Nosing_profile"] == edge
    assert row["Contrasting"] == row["Slip_resistant"] == "yes"
    assert row["Step_result"] == ("PASS" if ok else "HOLD")


def test_solid_infill_is_not_permission_to_ignore_reported_gaps():
    s = demo_staircase_spec()
    s["guard"].update(kind="solid", glass_post_gaps_mm=[101], glass_bottom_gaps_mm=[], triangle_gaps_mm=[])
    assert errors(s) == {"GLASS_POST"}


@pytest.mark.parametrize("key,valid,invalid,code", [
    ("diameter_mm", 32, 31.99, "RAIL_DIAMETER"), ("diameter_mm", 50, 50.01, "RAIL_DIAMETER"),
    ("min_wall_gap_mm", 40, 39.99, "RAIL_CLEARANCE"), ("continuous", True, False, "RAIL_CONTINUITY"),
    ("heights_mm", [900, 1000], [900, 899, 1000], "RAIL_HEIGHT"),
    ("heights_mm", [900, 1000], [900, 1001, 1000], "RAIL_HEIGHT"),
    ("top_extension_mm", 300, 299.99, "RAIL_EXTENSION"),
    ("bottom_extension_mm", 300, 299.99, "RAIL_EXTENSION"),
])
def test_hand_support_is_checked_at_every_station_and_both_ends(key, valid, invalid, code):
    s = demo_staircase_spec()
    s["rail"][key] = valid
    assert not errors(s)
    s["rail"][key] = invalid
    assert errors(s) == {code}


def test_winder_arc_not_chord_and_no_credit_for_excess_offset():
    s = demo_staircase_spec()
    t = s["treads"][6]
    arc = t["winder"]
    arc["inner_radius_mm"] = 600/math.pi
    r = audit_staircase(s)
    assert r["steps"][6]["narrow_mm"] == pytest.approx(100)
    assert r["steps"][6]["going_mm"] == pytest.approx(100+50*math.pi)
    assert "WINDER_NARROW_END" not in errors(s)
    arc["inner_radius_mm"] -= .01
    assert "WINDER_NARROW_END" in errors(s)
    s["walkline_mm"] = 501
    assert "WALKLINE_OFFSET" in errors(s)
    s["walkline_mm"] = 299
    assert "WALKLINE_OFFSET" in errors(s)
    s["width_mm"] = 560
    s["walkline_mm"] = 310
    assert "WALKLINE_OFFSET" in errors(s)


@pytest.mark.parametrize("value", [None, True, -1, 2.999, 5.001, math.nan, math.inf, "3"])
def test_invalid_tolerances_do_not_release_a_section(value):
    s = demo_staircase_spec()
    s["tolerance_mm"] = value
    assert "INVALID_SPEC" in errors(s)
    with pytest.raises(ValueError):
        render_staircase_svg(s)


@pytest.mark.parametrize("change", [
    {"going_mm": 280}, {"rough_rise_mm": 0}, {"winder": None}, {"winder": {"inner_radius_mm": 50, "angle_deg": 0}},
    {"slip_resistant": 1}, {"open_gap_mm": -5}, {"finish_mm": "bare"}, {"unexpected": 7},
])
def test_ambiguous_or_missing_measurements_fail_closed(change):
    s = demo_staircase_spec()
    s["treads"][6].update(change)
    assert "INVALID_SPEC" in errors(s)


def test_reconstruct_full_size_svg_and_csv_from_drawn_coordinates():
    spec = demo_staircase_spec()
    root = ET.fromstring(render_staircase_svg(spec))
    dims = root.get("viewBox").split()[2:]
    assert [root.get(k) for k in ("width", "height")] == [d+"mm" for d in dims]
    rows = list(csv.DictReader(io.StringIO(render_staircase_csv(spec))))
    assert len(rows) == 16 and rows[-1]["Profile"] == "landing" and rows[-1]["Going_mm"] == "N/A"
    assert len(root.findall('{*}path[@class="winder"]')) == 3
    paths = root.findall('{*}path[@class="riser"]')
    assert len(paths) == len(rows)
    for path, row in zip(paths, rows, strict=True):
        x, y, u, v = map(float, re.findall(r"-?[\d.]+", path.get("d")))
        assert x == u and y-v == pytest.approx(float(row["Riser_mm"]), abs=.001)
        assert path.get("data-step") == row["Step"]
        tread = root.find(f'{{*}}path[@class="{row["Profile"]}"][@data-step="{row["Step"]}"]')
        a, b, c, d = map(float, re.findall(r"-?[\d.]+", tread.get("d")))
        assert b == d == v
        if row["Profile"] != "landing":
            assert c-a == pytest.approx(float(row["Going_mm"]), abs=.0011)
    spec["guard"]["glass_post_gaps_mm"].append(100)
    assert all(r["Gate"] == "HOLD" for r in csv.DictReader(io.StringIO(render_staircase_csv(spec))))
