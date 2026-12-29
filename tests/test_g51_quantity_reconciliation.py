"""G51 independent survey arithmetic, adverse geometry and schedule thresholds."""

import csv
import io
import json
import math
import random
from copy import deepcopy
from xml.etree import ElementTree as ET

import pytest

from archlux import (
    audit_quantity_reconciliation, compile_quantity_reconciliation, demo_quantity_takeoff_spec,
    lint_quantity_reconciliation, render_quantity_csv, render_quantity_svg,
)
from archlux.lint_gate import ArchLuxGateError, G51_QUANTITY_RECONCILIATION


def codes(spec):
    r = audit_quantity_reconciliation(spec)
    json.dumps(r, allow_nan=False)
    return {row["code"] for row in r["violations"]}


def empty_room():
    s = demo_quantity_takeoff_spec()
    room = s["rooms"][0]
    room.update(openings=[], built_ins=[], wet=None, l_box_mm=[], cove_mm=[], pelmet_mm=[], electrical_points_mm=[])
    s["schedule"].update(wall_finish_m2=38.88, waterproofing_m2=0, skirting_m=14.4, l_box_m=0,
                         cove_m=0, pelmet_m=0, electrical_pcs=0)
    return s


def test_manual_takeoff_independent_of_schedule(tmp_path):
    s = demo_quantity_takeoff_spec()
    before = deepcopy(s)
    receipt, table, svg = [tmp_path/"out"/("survey."+ext) for ext in ("json", "csv", "svg")]
    r = compile_quantity_reconciliation(s, table, out_svg=svg, out_json=receipt)
    assert r == audit_quantity_reconciliation(s) == json.loads(receipt.read_text())
    assert s == before and r["status"] == "PASS"
    assert r == lint_quantity_reconciliation(s).summary
    assert lint_quantity_reconciliation(s).checks_run == [G51_QUANTITY_RECONCILIATION]
    assert r["metrics"]["max_drift_pct"] == 0
    room = r["rooms"][0]
    assert room["gross_wall_m2"] == pytest.approx(2*(4.2+3)*2.7)
    assert room["openings_m2"] == pytest.approx(.9*2.1+1.2)
    assert room["reveals_m2"] == pytest.approx(.1*(2*2.1+.9)+.08*(2*1.2+2))
    assert room["wall_finish_m2"] == pytest.approx(38.88-3.09+.862)
    assert room["waterproofing_m2"] == pytest.approx(4.2*3+2.4*1.8+12*.3+1.2*.15*2)
    assert room["skirting_m"] == pytest.approx(14.4-.9-1.6+2*.5)
    assert room["plaster_ceiling_m2"] == pytest.approx(4.2*3)
    assert (room["l_box_m"], room["cove_m"], room["pelmet_m"], room["electrical_pcs"]) == (6.4, 6, 1.5, 6)
    assert table.read_text() == render_quantity_csv(s) and svg.read_text() == render_quantity_svg(s)
    records = csv.DictReader(io.StringIO(table.read_text()))
    assert records.fieldnames == ["Trade", "Unit", "Measured", "Declared", "Difference", "Drift_pct", "Result", "Gate"]
    drawing = ET.parse(svg).getroot()
    text = "".join(drawing.itertext())
    for row, expected in zip(records, r["reconciliation"], strict=True):
        assert row["Trade"] in text and row["Measured"] in text
        assert row["Unit"] == expected["unit"] and row["Result"] == "PASS"
        assert float(row["Measured"]) == float(row["Declared"]) == expected["measured"]
    s["schedule"] = dict.fromkeys(s["schedule"], 0)
    changed = audit_quantity_reconciliation(s)
    assert changed["rooms"] == r["rooms"] and changed["metrics"]["hold_count"] == 8


@pytest.mark.parametrize("index,area,reveals,gaps", [(0, 1.2, .352, 0), (1, 1.89, .51, .9)])
def test_unverified_opening_neither_deducted_nor_returned(index, area, reveals, gaps):
    s = demo_quantity_takeoff_spec()
    s["rooms"][0]["openings"][index]["verified"] = False
    assert "VERIFIED_OPENING" in codes(s)
    room = audit_quantity_reconciliation(s)["rooms"][0]
    assert room["openings_m2"] == pytest.approx(area)
    assert room["reveals_m2"] == pytest.approx(reveals)
    assert room["door_clear_m"] == pytest.approx(gaps)
    assert all(row["Gate"] == "HOLD" for row in csv.DictReader(io.StringIO(render_quantity_csv(s))))
    with pytest.raises(ArchLuxGateError):
        lint_quantity_reconciliation(s)


@pytest.mark.parametrize("key,observed,code", [("shower_height_mm", 1799.99, "SHOWER_HEIGHT"),
                                               ("upturn_mm", 299.99, "DRY_UPTURN")])
def test_shower_and_dry_area_exclusive_and_minimums_can_hold_even_when_schedule_matches(key, observed, code):
    s = demo_quantity_takeoff_spec()
    s["rooms"][0]["wet"][key] = observed
    s["schedule"]["waterproofing_m2"] = audit_quantity_reconciliation(s)["metrics"]["waterproofing_m2"]
    assert codes(s) == {code}


def test_irregular_room_wet_perimeter_no_double_counted_shower_and_kerb():
    s = empty_room()
    room = s["rooms"][0]
    room["polygon_mm"] = [[0, 0], [4000, 0], [4000, 1000], [2000, 1000], [2000, 3000], [0, 3000]]
    room["wet"] = dict(shower_spans=[dict(edge=2, offset_mm=200, width_mm=1200)],
                       shower_height_mm=1800, upturn_mm=300, kerbs=[dict(run_mm=800, height_mm=100, faces=1)])
    s["schedule"].update(wall_finish_m2=14*2.7, skirting_m=14, plaster_ceiling_m2=8,
                         waterproofing_m2=8+1.2*1.8+12.8*.3+.8*.1)
    assert not codes(s)
    room["wet"]["shower_spans"].append(dict(edge=2, offset_mm=1399, width_mm=601))
    assert codes(s) == {"INVALID_SPEC"}


def test_cabinet_depth_at_side_wall_and_adjacent_shorter_cabinet_only_leave_visible_lengths():
    s = empty_room()
    r = s["rooms"][0]
    r["built_ins"] = [
        dict(footprint_mm=[[0, 0], [1000, 0], [1000, 600], [0, 600]], flush_mm=1600, exposed_returns_mm=200),
        dict(footprint_mm=[[1000, 0], [2000, 0], [2000, 400], [1000, 400]], flush_mm=1000, exposed_returns_mm=400),
    ]
    s["schedule"]["skirting_m"] = 14.4-2.6+.6
    assert not codes(s)
    measured = audit_quantity_reconciliation(s)["rooms"][0]
    assert measured["flush_m"] == 2.6 and measured["exposed_returns_m"] == .6
    r["built_ins"][0].update(flush_mm=1000, exposed_returns_mm=1200)
    assert codes(s) == {"CABINET_SPAN", "SKIRTING_RETURNS"}
    assert audit_quantity_reconciliation(s)["rooms"][0] == measured


def test_cabinet_overlap_entry_conflict_and_floating_footprint_are_rejected():
    s = demo_quantity_takeoff_spec()
    r = s["rooms"][0]
    c = r["built_ins"][0]
    r["built_ins"].append(deepcopy(c))
    assert codes(s) == {"INVALID_SPEC"}
    r["built_ins"].pop()
    c["footprint_mm"] = [[0, 0], [1100, 0], [1100, 500], [0, 500]]
    assert "INVALID_SPEC" in codes(s)
    c["footprint_mm"] = [[500, 100], [850, 100], [850, 500], [500, 500]]
    assert "INVALID_SPEC" in codes(s)


@pytest.mark.parametrize("field", ["l_box_mm", "cove_mm", "pelmet_mm"])
def test_crossing_a_concave_notch_fails_even_with_all_vertices_inside(field):
    s = empty_room()
    r = s["rooms"][0]
    r["polygon_mm"] = [[0, 0], [4000, 0], [4000, 3000], [3000, 3000],
                       [3000, 1000], [1500, 1000], [1500, 3000], [0, 3000]]
    r[field] = [[[500, 2000], [3500, 2000]]]
    assert codes(s) == {"INVALID_SPEC"}
    r[field] = [[[500, 1000], [3500, 1000]]]
    assert "INVALID_SPEC" not in codes(s)
    assert audit_quantity_reconciliation(s)["metrics"][field[:-1]] == 3


@pytest.mark.parametrize("sign", [-1, 1])
@pytest.mark.parametrize("drift,status", [(0, "PASS"), (2, "PASS"), (2.00001, "WARN"), (5, "WARN"), (5.00001, "HOLD")])
def test_drift_denominator_sign_and_strict_boundary(sign, drift, status):
    s = demo_quantity_takeoff_spec()
    s["schedule"]["cove_m"] *= 1+drift*sign/100
    r = audit_quantity_reconciliation(s)
    row = next(x for x in r["reconciliation"] if x["key"] == "cove_m")
    assert r["status"] == row["status"] == status
    assert r["passed"] == (status != "HOLD")
    assert len(r["warnings"]) == int(status == "WARN")
    assert row["drift_pct"] == pytest.approx(drift)
    assert row["difference"] == pytest.approx(6*sign*drift/100)
    assert status in render_quantity_csv(s)


@pytest.mark.parametrize("key", ["l_box_m", "cove_m", "pelmet_m", "waterproofing_m2", "electrical_pcs"])
def test_unmeasured_scope_never_emits_infinity_or_silently_passes(key):
    s = empty_room()
    assert not codes(s)
    s["schedule"][key] = 1
    r = audit_quantity_reconciliation(s)
    assert r["metrics"]["max_drift_pct"] is None and codes(s) == {"SCHEDULE_DRIFT"}
    assert "N/A,HOLD" in render_quantity_csv(s)
    json.dumps(r, allow_nan=False)


def test_tolerance_override_and_multiroom_rollup():
    s = demo_quantity_takeoff_spec()
    s["rooms"].append(deepcopy(s["rooms"][0]))
    s["schedule"] = {key: qty*2 for key, qty in s["schedule"].items()}
    assert not codes(s)
    s["schedule"]["electrical_pcs"] = 11
    assert codes(s) == {"SCHEDULE_DRIFT"}
    s.update(warning_pct=4, hold_pct=10)
    assert audit_quantity_reconciliation(s)["status"] == "WARN"
    s.update(warning_pct=9)
    assert audit_quantity_reconciliation(s)["status"] == "PASS"
    s.update(warning_pct=10)
    assert codes(s) == {"INVALID_SPEC"}


@pytest.mark.parametrize("polygon", [
    [], [[1, 1], [0, 0], [1, 1]], [[0, 0], [2, 2], [0, 2], [2, 0]],
    [[0, 0], [100, 0], [100, 100], [200, 50], [0, 50]],
    [[0, 0], [100, math.nan], [0, 100]], [[True, 0], [0, 100], [10, 10]],
])
def test_invalid_polygon_is_never_estimated_from_bounding_box(polygon):
    s = empty_room()
    s["rooms"][0]["polygon_mm"] = polygon
    assert codes(s) == {"INVALID_SPEC"}


@pytest.mark.parametrize("change", [
    dict(width_mm=4000), dict(height_mm=3000), dict(sill_mm=1), dict(edge=4), dict(edge=-1),
    dict(offset_mm=-1), dict(reveal_mm=-1), dict(kind="tenant"), dict(verified=1),
])
def test_invalid_or_overlapping_openings(change):
    s = demo_quantity_takeoff_spec()
    openings = s["rooms"][0]["openings"]
    openings[0].update(change)
    assert "INVALID_SPEC" in codes(s)
    openings[0] = deepcopy(openings[1])
    assert codes(s) == {"INVALID_SPEC"}


@pytest.mark.parametrize("entry", [dict(electrical_pcs=6.1), dict(plaster_ceiling_m2=False), dict(cove_m="6"),
                                  dict(pelmet_m=-1), dict(other="<marker>"), dict(l_box_m=math.inf)])
def test_schedule_rejects_unknown_units_and_invalid_counts(entry):
    s = demo_quantity_takeoff_spec()
    s["schedule"].update(entry)
    assert "INVALID_SPEC" in codes(s)
    assert "<marker>" not in json.dumps(audit_quantity_reconciliation(s))
    with pytest.raises(ValueError):
        render_quantity_csv(s)


def test_out_of_bounds_electrical_point_blocks_issue():
    s = demo_quantity_takeoff_spec()
    s["rooms"][0]["electrical_points_mm"][0] = [4201, 800]
    assert codes(s) == {"INVALID_SPEC"}


def test_rotated_triangles_match_independent_areas_perimeters_and_45_degree_paths():
    rng = random.Random(51)
    for _ in range(80):
        w, h = rng.randint(1200, 6000), rng.randint(1200, 6000)
        x, y, theta = rng.randint(-90000, 90000), rng.randint(-90000, 90000), rng.random()*math.pi

        def rotate(a, b, x=x, y=y, theta=theta):
            return [x+a*math.cos(theta)-b*math.sin(theta), y+a*math.sin(theta)+b*math.cos(theta)]
        s = empty_room()
        r = s["rooms"][0]
        r["polygon_mm"] = [rotate(0, 0), rotate(w, 0), rotate(0, h)]
        if rng.choice((True, False)):
            r["polygon_mm"].reverse()
        r["cove_mm"] = [[rotate(100, 100), rotate(500, 500)]]
        perimeter = (w+h+math.hypot(w, h))/1000
        s["schedule"].update(skirting_m=perimeter, plaster_ceiling_m2=w*h/2e6, wall_finish_m2=perimeter*2.7,
                             cove_m=math.sqrt(.32))
        result = audit_quantity_reconciliation(s)
        assert result["passed"] and result["metrics"]["max_drift_pct"] < 1e-8
