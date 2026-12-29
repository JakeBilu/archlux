"""G54 interval unions, lintel seats and independent slab surcharge checks."""

import csv
import io
import json
import math
import random
from copy import deepcopy
from xml.etree import ElementTree as ET

import pytest

from archlux import (
    audit_structural_reno, demo_structural_screening_spec, lint_structural_reno_screening,
    render_structural_screening_csv, render_structural_screening_svg,
)
from archlux.lint_gate import ArchLuxGateError, G54_STRUCTURAL_RENO_SCREENING


def codes(spec):
    r = audit_structural_reno(spec)
    json.dumps(r, allow_nan=False)
    return {v["code"] for v in r["violations"]}


def demo():
    spec = demo_structural_screening_spec()
    return spec, spec["walls"][0], spec["walls"][0]["openings"][0], spec["slabs"][0]


def test_example_manual_arithmetic_and_determinism():
    spec, _, _, _ = demo()
    before = deepcopy(spec)
    r = audit_structural_reno(spec)
    assert before == spec and r == audit_structural_reno(spec)
    assert r["status"] == "PASS" and r["gate"] == "G54"
    assert lint_structural_reno_screening(spec).checks_run == [G54_STRUCTURAL_RENO_SCREENING]
    m = r["metrics"]
    assert m["existing_mm"] == 8000+6000-900+4000
    assert m["internal_existing_mm"] == 13100
    assert m["demolished_mm"] == 1800+900 == m["internal_demolished_mm"]
    assert m["removal_pct"] == pytest.approx(100*2700/17100)
    assert m["internal_removal_pct"] == pytest.approx(100*2700/13100)
    assert not m["pe_pbt_required"]
    assert m["delta_kn"] == pytest.approx((300-40+55+150+75-15)*.00980665)
    assert m["peak_kn_m2"] == pytest.approx(265*.00980665/1.9)
    assert r["slabs"][0]["witness_mm"] == [3400, 2200, 1900, 1000]
    assert r["slabs"][0]["contributors"] == ["S01-Q02"]


def test_union_overlaps_and_existing_voids_never_count_twice():
    s, w, op, _ = demo()
    w["removals_mm"] = [[2500, 3000], [3000, 3600], [2500, 3600]]
    w["voids_mm"] = [[2600, 3100], [3000, 3300]]
    r = audit_structural_reno(s)
    assert r["passed"]
    wall = r["walls"][0]
    assert wall["existing_mm"] == 7300
    assert wall["removed_mm"] == [[2300, 2600], [3300, 4100]]
    assert wall["demolished_mm"] == op["span_mm"]-700
    w["removals_mm"].reverse()
    assert audit_structural_reno(s) == r


def test_small_masonry_change_can_still_trigger_mandatory_referral():
    s, w, _, _ = demo()
    s["walls"][2]["removals_mm"] = [[500, 501]]
    r = audit_structural_reno(s)
    assert codes(s) == {"PARTY_WALL", "PE_PBT_SUBMISSION"}
    assert r["metrics"]["demolished_mm"] == r["metrics"]["internal_demolished_mm"]+1
    assert r["metrics"]["pe_pbt_required"] and r["disposition"] == "HOLD FOR PE VERIFICATION"
    assert "PBT" in render_structural_screening_svg(s)
    with pytest.raises(ArchLuxGateError):
        lint_structural_reno_screening(s)
    s["walls"][2]["removals_mm"] = []
    w["load_bearing"] = True
    assert codes(s) == {"LOAD_PATH", "PE_PBT_SUBMISSION"}


def test_excluding_a_long_party_wall_can_trigger_the_internal_ratio_alone():
    s, w, op, _ = demo()
    s["walls"][1]["removals_mm"] = []
    op.update(start_mm=2000, span_mm=3275, depth_mm=300, top_mm=2500)
    r = audit_structural_reno(s)
    assert r["metrics"]["internal_removal_pct"] == 25
    assert r["metrics"]["removal_pct"] < 20
    assert codes(s) == {"MAJOR_REMOVAL", "PE_PBT_SUBMISSION"}
    assert r["violations"][0]["target"] == "excluding party walls"
    op["span_mm"] -= .01
    assert not codes(s)
    s["major_pct"] = 20
    assert "MAJOR_REMOVAL" in codes(s)
    s["major_pct"] = 75
    op["span_mm"] = 3300
    assert "MAJOR_REMOVAL" in codes(s)
    assert audit_structural_reno(s)["major_pct"] == 25


@pytest.mark.parametrize("face,expected", [(2000, 300), (2000.1, 299.9), (2200, 100), (3000, 0), (4400, 300)])
def test_clearance_to_a_structural_face_looks_on_both_sides_and_inside(face, expected):
    s, w, op, _ = demo()
    w["pier_faces_mm"] = [face]
    r = audit_structural_reno(s)
    assert r["walls"][0]["pier_clearance_mm"] == pytest.approx(expected)
    assert r["metrics"]["pe_pbt_required"] == (expected < 300)
    assert ("PIER_CLEARANCE" in codes(s)) == (expected < 300)
    if expected < 200:
        assert {"BEARING_SUPPORT", "NIB_STABILITY"} <= codes(s)


@pytest.mark.parametrize("material,span,bearing,depth", [
    ("rc", 1800, 200, 150), ("steel", 1800, 150, 90),
    ("steel", 2400, 150, 120), ("steel", 2500, 200, 125), ("rc", 3000, 200, 250),
])
def test_member_bearing_depth_and_soffit_are_independent(material, span, bearing, depth):
    s, _, op, _ = demo()
    s["walls"][1]["removals_mm"] = []
    op.update(material=material, span_mm=span, bearing_left_mm=bearing, bearing_right_mm=bearing,
              depth_mm=depth, top_mm=2100+depth)
    assert not codes(s)
    op["bearing_right_mm"] -= .001
    assert codes(s) == {"LINTEL_BEARING"}
    op["bearing_right_mm"] += .001
    op["bearing_left_mm"] -= .01
    assert codes(s) == {"LINTEL_BEARING"}
    op.update(bearing_left_mm=bearing, depth_mm=depth-.001)
    assert codes(s) == {"LINTEL_DEPTH"}
    op.update(depth_mm=depth, top_mm=2099.999+depth)
    assert codes(s) == {"CLEAR_HEADROOM"}


def test_a_measured_bearing_is_not_accepted_over_a_new_void_or_old_door():
    s, wall, _, _ = demo()
    wall["voids_mm"] = [[4240, 4640]]
    wall["removals_mm"] = [[2025, 2170]]
    r = audit_structural_reno(s)
    assert {"BEARING_SUPPORT", "NIB_STABILITY"} <= codes(s)
    op = r["walls"][0]["lintels"][0]
    assert op["retained_left_mm"] == 130 and op["retained_right_mm"] == 140
    assert op["status"] == "HOLD"


def test_two_lintels_cannot_claim_the_same_continuous_seat():
    s, w, op, _ = demo()
    op["span_mm"] = 1000
    s["walls"][1]["removals_mm"] = []
    other = dict(op, start_mm=3650)
    w["openings"].append(other)
    assert codes(s) == {"SHARED_BEARING"}
    other["start_mm"] = 3700
    assert not codes(s)
    other["start_mm"] = 3000
    assert "INVALID_SPEC" in codes(s)


def test_seeded_boolean_mask_oracle_for_existing_masonry_and_demolition():
    rng = random.Random(54)
    for _ in range(100):
        s, wall, _, _ = demo()
        s["walls"] = [wall]
        wall.update(length_mm=2000, openings=[], pier_faces_mm=[])
        cuts = {key: [] for key in ("voids_mm", "removals_mm")}
        marked = []
        for intervals in cuts.values():
            mask = set()
            for _ in range(8):
                start = rng.randint(0, 1800)
                end = start+rng.randint(1, 199)
                intervals.append([start, end])
                mask.update(range(start, end))
            marked.append(mask)
        wall.update(cuts)
        r = audit_structural_reno(s)
        existing = set(range(2000))-marked[0]
        assert r["metrics"]["existing_mm"] == len(existing)
        assert r["metrics"]["demolished_mm"] == len(existing & marked[1])
        assert r["metrics"]["removal_pct"] == pytest.approx(100*len(existing & marked[1])/len(existing))


@pytest.mark.parametrize("kind", ["stone_island", "bathtub", "timber_platform", "cement_platform",
                                  "skylight_kerb", "aquarium", "jacuzzi"])
def test_wet_and_heavy_item_delta_is_local_to_its_footprint(kind):
    s, _, _, slab = demo()
    s["walls"] = []
    slab["loads"] = [dict(kind=kind, footprint_mm=[100, 200, 1000, 1000], dry_kg=70, users_kg=75,
                          water_l=300, removed_kg=20)]
    r = audit_structural_reno(s)
    assert r["metrics"]["existing_mm"] == 0 and r["metrics"]["removal_pct"] is None
    assert r["metrics"]["peak_kn_m2"] == pytest.approx(425*.00980665)
    assert r["metrics"]["delta_kn"]/27 < 1.5
    assert codes(s) == {"SLAB_SURCHARGE"}
    assert r["disposition"] == "HOLD FOR PE VERIFICATION"
    slab["suspended"] = False
    assert not codes(s)


@pytest.mark.parametrize("use,limit", [("residential", 1.5), ("office", 2.5), ("roof", .75)])
def test_limit_and_lower_declared_allowance_cannot_be_raised(use, limit):
    s, _, _, slab = demo()
    kg = limit/.00980665
    slab.update(use=use, allowance_kn_m2=100, loads=[
        dict(kind="stone_island", footprint_mm=[0, 0, 1000, 1000], dry_kg=kg, users_kg=0, water_l=0, removed_kg=0),
    ])
    assert not codes(s)
    slab["loads"][0]["dry_kg"] += .001
    assert codes(s) == {"SLAB_SURCHARGE"}
    slab["loads"][0]["dry_kg"] = kg/2
    slab["allowance_kn_m2"] = limit*.49
    assert codes(s) == {"SLAB_SURCHARGE"}


def test_partial_footprint_overlap_witness_and_remote_unloading():
    s, _, _, slab = demo()
    island, tub = slab["loads"]
    tub["footprint_mm"][:2] = [2100, 1000]
    slab["loads"].append(dict(island, removed_kg=900, footprint_mm=[0, 3200, 2400, 1000]))
    r = audit_structural_reno(s)
    assert r["metrics"]["delta_kn"] < 0
    assert codes(s) == {"SLAB_SURCHARGE"}
    assert r["slabs"][0]["witness_mm"] == [2100, 1000, 800, 700]
    assert r["slabs"][0]["contributors"] == ["S01-Q01", "S01-Q02"]
    assert r["metrics"]["peak_kn_m2"] == pytest.approx((260/2.4+265/1.9)*.00980665)
    tub["footprint_mm"][0] = 2900
    assert not codes(s)
    tub["footprint_mm"][0] -= .001
    assert "SLAB_SURCHARGE" in codes(s)


def test_slab_overlap_against_independent_cell_samples_and_permutation():
    rng = random.Random(154)
    for _ in range(60):
        s, _, _, slab = demo()
        slab.update(width_mm=10000, length_mm=10000, loads=[])
        cells = [[0.]*10 for _ in range(10)]
        for _ in range(10):
            x, y = rng.randrange(10), rng.randrange(10)
            w, h = rng.randint(1, 10-x), rng.randint(1, 10-y)
            kg = rng.randint(1, 750)
            slab["loads"].append(dict(kind="timber_platform", footprint_mm=[1000*x, 1000*y, 1000*w, 1000*h],
                                      dry_kg=kg, water_l=0, users_kg=0, removed_kg=0))
            for i in range(x, x+w):
                for j in range(y, y+h):
                    cells[i][j] += kg*.00980665/w/h
        peak = max(max(row) for row in cells)
        assert audit_structural_reno(s)["metrics"]["peak_kn_m2"] == pytest.approx(peak)
        rng.shuffle(slab["loads"])
        assert audit_structural_reno(s)["metrics"]["peak_kn_m2"] == pytest.approx(peak)


@pytest.mark.parametrize("key,value", [
    ("length_mm", 0), ("length_mm", math.nan), ("party", 0), ("load_bearing", "false"),
    ("pier_faces_mm", [-1]), ("pier_faces_mm", [9000]), ("voids_mm", [[0, 8000]]),
    ("removals_mm", [[100, 100]]), ("removals_mm", [[1800, 1000]]), ("removals_mm", [[0, 8001]]),
    ("openings", [dict(start_mm=8000, span_mm=200)]), ("unexpected", "marker"),
])
def test_bad_baselines_and_intervals_are_rejected(key, value):
    s, wall, _, _ = demo()
    wall[key] = value
    assert "INVALID_SPEC" in codes(s)
    assert "marker" not in json.dumps(audit_structural_reno(s))
    with pytest.raises(ValueError):
        render_structural_screening_csv(s)


@pytest.mark.parametrize("patch", [
    dict(footprint_mm=[-1, 0, 50, 50]), dict(footprint_mm=[0, 0, 0, 50]),
    dict(footprint_mm=[0, 4499, 50, 2]), dict(water_l=-1), dict(kind="<marker>"),
    dict(removed_kg=True), dict(dry_kg=math.inf), dict(users_kg="20"), dict(dry_kg=0, users_kg=0, water_l=0),
])
def test_bad_masses_and_footprints_fail_closed(patch):
    s, _, _, slab = demo()
    slab["loads"][0].update(patch)
    assert "INVALID_SPEC" in codes(s)
    assert "marker" not in json.dumps(audit_structural_reno(s))


def test_svg_csv_readback_keeps_baselines_bearing_and_force_separate():
    s, _, _, slab = demo()
    root = ET.fromstring(render_structural_screening_svg(s))
    removed = [float(el.get("data-length-mm")) for el in root.findall('{*}rect[@class="removed_mm"]')]
    assert sum(removed) == 2700
    assert float(root.find('{*}path[@class="lintel"]').get("data-span-mm")) == 1800
    assert len(root.findall('{*}rect[@class="load"]')) == 2
    assert len(root.findall('{*}rect[@class="peak"]')) == 1
    records = {row["Item"]: row for row in csv.DictReader(io.StringIO(render_structural_screening_csv(s)))}
    assert set(records) == {"W01", "W01-L01", "W02", "W03", "S01", "S01-Q01", "S01-Q02"}
    assert all(None not in record and None not in record.values() for record in records.values())
    assert records["W02"]["Length_mm"] == "5100" and records["W03"]["Type"] == "party"
    assert records["W01-L01"]["Soffit_mm"] == "2200" and records["W01-L01"]["Bearing_L_mm"] == "200"
    assert float(records["S01"]["Delta_kN"]) == pytest.approx(525*.00980665, abs=.0005)
    slab["loads"][1]["water_l"] = 500
    assert "HOLD FOR PE VERIFICATION" in render_structural_screening_svg(s)
    assert "HOLD,HOLD" in render_structural_screening_csv(s)
