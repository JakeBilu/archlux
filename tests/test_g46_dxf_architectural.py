"""Metric group-pair readback and G46 geometry, independent of a CAD installation."""

import io
import json
import math
import random
import subprocess
import sys
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path

import pytest

from archlux import (
    audit_architectural_dxf, compile_architectural_dxf, demo_dxf_spec, lint_architectural_dxf,
    parse_architectural_dxf, plan_to_dxf_spec, render_architectural_dxf,
)
from archlux.cli import main
from archlux.dxf_architectural import LAYERS, _arc_box, _line_box
from archlux.lint_gate import ArchLuxGateError, G46_DXF_ARCHITECTURAL
from archlux.plan_schema import build_demo_milan_suite_plan, build_demo_roman_loft_plan


def codes(source):
    return {v["code"] for v in audit_architectural_dxf(source)["violations"]}


def edit(text, role, code, value):
    """Alter the actual cad record without regenerating its related geometry."""
    fields = text.splitlines()
    stop = next(i for i in range(0, len(fields), 2) if fields[i:i+2] == ["1000", role])
    start = max(i for i in range(0, stop, 2) if fields[i] == "0")
    k = next(j for j in range(start, stop, 2) if int(fields[j]) == code)
    fields[k+1] = str(value)
    return "\n".join(fields)+"\n"


def test_native_dxf_structure_bilingual_text_and_production_readback(tmp_path):
    s = demo_dxf_spec()
    before = deepcopy(s)
    path = tmp_path / "nested/plan.dxf"
    report = compile_architectural_dxf(s, path)
    data = path.read_bytes()
    assert data.startswith(b"0\r\nSECTION") and data.endswith(b"0\r\nEOF\r\n")
    assert "客厅" in data.decode("utf-8") and b"\\U+" not in data and b"\\f" not in data
    assert b"$INSUNITS\r\n70\r\n4" in data and b"AC1027" in data
    assert report == audit_architectural_dxf(data) == audit_architectural_dxf(s)
    assert report["gate"] == "G46" and report["passed"] and s == before
    assert report["metrics"]["max_drift_mm"] == 0 and report["metrics"]["collision_count"] == 0
    assert report["metrics"]["entity_count"] == 79 and report["metrics"]["layer_count"] == 10
    assert [c["scope"] for c in report["chains"]] == ["exterior", "exterior", "interior"]
    assert report["chains"][0]["overall_mm"] == 9000
    drawing = parse_architectural_dxf(data)
    assert drawing["units"] == "mm" and set(drawing["layers"]) == set(LAYERS)
    assert drawing["layers"]["A-JOIN-UPPR"] == "DASHED"
    assert all(e["closed"] for e in drawing["entities"] if e["type"] == "LWPOLYLINE")
    assert all(e["type"] in {"LINE", "MTEXT", "ARC", "LWPOLYLINE"} for e in drawing["entities"])
    assert set(e["layer"] for e in drawing["entities"]) == set(LAYERS)
    assert lint_architectural_dxf(path).checks_run == [G46_DXF_ARCHITECTURAL]
    assert lint_architectural_dxf(path.read_text()).summary == report
    assert render_architectural_dxf(s) == path.read_text()
    if find_spec("ezdxf"):
        import ezdxf
        for doc in (ezdxf.readfile(path), ezdxf.read(io.StringIO(path.read_text()))):
            audit = doc.audit()
            assert not audit.errors and not audit.fixes
            assert doc.units == 4 and doc.dxfversion == "AC1027" and len(doc.modelspace()) == 79
            assert doc.layers.get("A-JOIN-UPPR").dxf.linetype == "DASHED"
            assert {e.text for e in doc.modelspace().query("MTEXT")} >= {"KITCHEN / 厨房", "9000"}
            assert len(doc.modelspace().query("ARC")) == 1


def test_standard_library_only_writer_and_reader():
    code = """
import sys
from archlux import demo_dxf_spec, render_architectural_dxf, audit_architectural_dxf
doc=render_architectural_dxf(demo_dxf_spec())
assert audit_architectural_dxf(doc)["passed"]
assert not {"numpy", "PIL", "ezdxf"} & set(sys.modules)
"""
    subprocess.run([sys.executable, "-S", "-W", "error", "-c", code], check=True, timeout=15,
                   cwd=Path(__file__).parents[1])


@pytest.mark.parametrize("error,valid", [(0, True), (.05, True), (-.05, True), (.050001, False),
                                         (-.050001, False), (1, False), (-.4, False), (304.8, False)])
@pytest.mark.parametrize("index", [0, 1, 2])
def test_every_chain_has_a_symmetric_five_hundredth_tolerance(index, error, valid):
    s = demo_dxf_spec()
    s["chains"][index]["overall_mm"] += error
    result = audit_architectural_dxf(s)
    assert result["passed"] is valid and result["metrics"]["max_drift_mm"] == pytest.approx(abs(error))
    if not valid:
        assert codes(s) == {"DIMENSION_CLOSURE", "DIMENSION_STATIONS"}


def test_text_and_measured_chain_are_checked_independently():
    raw = render_architectural_dxf(demo_dxf_spec())
    changed = edit(raw, "label.0.1", 1, "914.4")
    assert codes(changed) == {"DIMENSION_CLOSURE", "DIMENSION_LABEL"}
    changed = edit(changed, "label.0.2", 1, "3935.6")
    assert codes(changed) == {"DIMENSION_LABEL"}
    changed = edit(raw, "segment.0.2", 11, 5451)
    assert {"DIMENSION_CLOSURE", "DIMENSION_STATIONS", "DIMENSION_LABEL"} <= codes(changed)
    shifted = edit(edit(raw, "segment.0.2", 10, 1501), "segment.0.2", 11, 5451)
    assert codes(shifted) == {"DIMENSION_STATIONS"}
    assert codes(edit(raw, "tick.0.1", 10, 500)) == {"DIMENSION_STATIONS"}


@pytest.mark.parametrize("position,role", [([400, 150], "wall."), ([600, -360], "tick."),
                                           ([1236, 786], "swing."), ([150, 3900], "wall."),
                                           ([2850, 2750], "table."), ([450, 2050], "power.")])
def test_text_envelope_against_edges_arcs_and_ticks(position, role):
    s = demo_dxf_spec()
    s["rooms"][0].update(at_mm=position, height_mm=40)
    r = audit_architectural_dxf(s)
    assert "TEXT_OVER_LINE" in codes(s)
    assert any(h["label"] == "room.0" and h["other"].startswith(role) for h in r["collisions"])


def test_aabb_false_positive_is_rejected_by_actual_arc_and_segment_clipping():
    s = demo_dxf_spec()
    s["rooms"][0].update(at_mm=[900, 450], height_mm=35)
    assert not codes(s)
    arc = dict(points=[(0, 0)], start=315, end=45, radius=100)
    assert _arc_box(arc, (100, -1, 105, 1))
    assert not _arc_box(arc, (40, -10, 60, 20))
    assert not _arc_box(arc, (-105, -10, -80, 10))
    assert _line_box((0, 0), (10, 10), (3, 2, 4, 3))
    assert not _line_box((0, 0), (10, 10), (4, 2, 5, 3))


def test_overlapping_bilingual_labels_are_reported_once_per_pair():
    s = demo_dxf_spec()
    s["rooms"][1]["at_mm"] = [2850, 4500]
    r = audit_architectural_dxf(s)
    assert codes(s) == {"LABEL_OVERLAP"} and r["metrics"]["collision_count"] == 1
    assert r["collisions"] == [dict(label="room.1", other="room.0", code="LABEL_OVERLAP")]


@pytest.mark.parametrize("angle,ok", [(90, True), (-90, True), (0, False), (75, False), (100, False)])
def test_door_swing_and_open_leaf(angle, ok):
    s = demo_dxf_spec()
    s["doors"][0]["sweep_deg"] = angle
    assert ("DOOR_SWING" not in codes(s)) == ok
    if angle == 90:
        raw = render_architectural_dxf(s)
        assert "DOOR_SWING" in codes(edit(raw, "leaf.0", 21, 900))
        assert "DOOR_SWING" in codes(edit(raw, "swing.0", 40, 910))


def test_front_normal_uses_actual_focus_and_open_arrow():
    s = demo_dxf_spec()
    for i, angle in ((0, 270), (1, 0)):
        s["seats"][i]["front_deg"] = angle
        assert codes(s) == {"SEAT_FACING"}
        assert audit_architectural_dxf(s)["metrics"]["min_facing_cosine"] == -1
        s = demo_dxf_spec()
    raw = render_architectural_dxf(s)
    assert "SEAT_FACING" in codes(edit(raw, "front.0", 21, 1490))
    s["fixtures"][0]["kind"] = "tv"
    s["seats"][1]["front_deg"] = 120
    assert "SEAT_FACING" not in codes(s)
    s["seats"][1]["front_deg"] = 119
    assert "SEAT_FACING" in codes(s)


def test_overhead_aff_and_dashed_linetype_even_after_edit():
    s = demo_dxf_spec()
    s["joinery"][1].update(bottom_mm=1400, linetype="BYLAYER")
    assert not codes(s)
    raw = render_architectural_dxf(s)
    assert codes(edit(raw, "upper.1", 6, "CONTINUOUS")) == {"OVERHEAD_DASH"}
    changed = raw.replace("A-JOIN-UPPR\n70\n0\n62\n5\n6\nDASHED", "A-JOIN-UPPR\n70\n0\n62\n5\n6\nCONTINUOUS")
    assert codes(changed) == {"OVERHEAD_DASH", "OVERHEAD_LAYER"}
    s["joinery"][0]["height_mm"] = 865
    s["joinery"][1]["bottom_mm"] = 1399
    assert codes(s) == {"OVERHEAD_HEIGHT", "BASE_COUNTER"}


def test_canonical_conversion_cuts_openings_preserves_scale_and_omits_free_text():
    plan = build_demo_milan_suite_plan()
    plan.title = plan.rooms[0].name = plan.rooms[0].label_zh = "Untrusted <marker>"
    s = plan_to_dxf_spec(plan)
    assert len(s["walls"]) > len(plan.walls)
    raw = render_architectural_dxf(plan)
    assert "marker" not in raw and render_architectural_dxf(s) == raw
    r = audit_architectural_dxf(raw)
    assert [c["overall_mm"] for c in r["chains"]] == [7600, 5800]
    assert r["metrics"]["collision_count"] == 0 and r["metrics"]["swing_count"] == 3
    loft = build_demo_roman_loft_plan()
    assert {"BASE_COUNTER", "SEAT_FACING"} <= codes(loft)
    extracted = plan_to_dxf_spec(loft)
    extracted["joinery"][0]["height_mm"] = 850
    extracted["seats"][1]["front_deg"] = 150
    assert not codes(extracted)


def test_seeded_dimension_errors_and_reversed_drawings():
    rng = random.Random(46)
    for _ in range(50):
        s = demo_dxf_spec()
        idx = rng.randrange(3)
        delta = rng.randint(-100, 100)/1000
        s["chains"][idx]["segments_mm"][0] += delta
        r = audit_architectural_dxf(s)
        assert r["metrics"]["max_drift_mm"] == pytest.approx(abs(delta))
        assert r["passed"] == (abs(delta) <= .05)
        if r["passed"]:
            assert r == audit_architectural_dxf(render_architectural_dxf(s))


@pytest.mark.parametrize("old,new", [
    ("AC1027", "AC1009"), ("$INSUNITS\n70\n4", "$INSUNITS\n70\n6"),
    ("$MEASUREMENT\n70\n1", "$MEASUREMENT\n70\n0"), ("0\nEOF", "0\nENDSEC"),
    ("LIVING / 客厅", "\\fUnknown|b1"), ("LIVING / 客厅", "Unmapped <marker>"),
    ("msyh.ttc", ""), ("AcDbPolyline", "AcDbText"), ("1000\nswing.0", "1000\nleaf.0"),
    ("49\n-60", "49\n60"), ("0\nMTEXT", "0\nINSERT"), ("5\n101\n", "5\n100\n"),
])
def test_invalid_record_or_unapproved_annotation_cannot_pass(old, new):
    raw = render_architectural_dxf(demo_dxf_spec())
    changed = raw.replace(old, new, 1)
    assert changed != raw
    r = audit_architectural_dxf(changed)
    assert r["status"] == "INVALID_SPEC" and "marker" not in json.dumps(r, allow_nan=False)


@pytest.mark.parametrize("source", [None, True, {}, b"\xff", "0\nEOF\n", "0\nSECTION\n2", "\0"])
def test_malformed_data_fails_closed(source):
    assert codes(source) == {"INVALID_SPEC"}


def test_tampered_wall_and_invalid_input_never_overwrite_an_issued_plan(tmp_path, capsys):
    path, data = tmp_path / "plan.dxf", tmp_path / "input.json"
    assert main(["dxf-cad", "--demo", "--out-dxf", str(path)]) == 0
    capsys.readouterr()
    original = path.read_bytes()
    s = demo_dxf_spec()
    s["joinery"][1]["linetype"] = "CONTINUOUS"
    data.write_text(json.dumps(s))
    with pytest.raises(ArchLuxGateError):
        lint_architectural_dxf(data)
    with pytest.raises(ValueError, match="blocked"):
        compile_architectural_dxf(s, path)
    assert main(["dxf-cad", "--input", str(data), "--out", str(path), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["violations"][0]["code"] == "OVERHEAD_DASH"
    assert path.read_bytes() == original
    assert main(["dxf-architectural", "--check", str(path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["checks_run"] == [G46_DXF_ARCHITECTURAL]
    assert main(["dxf-cad", "--check", str(path), "--out-dxf", str(path)]) == 1
    assert "distinct" in capsys.readouterr().err and path.read_bytes() == original
    path.write_text(edit(path.read_text(), "wall.0", 70, 0))
    assert main(["dxf-cad", "--check", str(path)]) == 1
    assert "CLOSED_OUTLINES" in capsys.readouterr().out


def test_invalid_numbers_and_unknown_focus_are_rejected():
    for value in (float("nan"), math.inf, -1, True, "5"):
        spec = demo_dxf_spec()
        spec["chains"][1]["segments_mm"][0] = value
        assert "INVALID_SPEC" in codes(spec)
    s = demo_dxf_spec()
    s["seats"][0]["focus"] = 2
    assert "INVALID_SPEC" in codes(s)


def test_opening_view_translates_with_the_entire_plan_and_includes_labels():
    from archlux.dxf_architectural import _text_bounds

    def extent(s):
        text = render_architectural_dxf(s)
        assert "@height" not in text and "@cx" not in text
        headers = text.splitlines()
        view = headers.index("*ACTIVE")
        bounds = [float(headers[headers.index(key)+offset]) for key in ("$EXTMIN", "$EXTMAX") for offset in (2, 4)]
        x, y, u, v = bounds
        assert float(headers[view+12]) == pytest.approx((x+u)/2)
        assert float(headers[view+14]) == pytest.approx((y+v)/2)
        assert float(headers[view+22]) >= max(v-y, (u-x)/1.5)
        for e in parse_architectural_dxf(text)["entities"]:
            if e["type"] == "MTEXT":
                a, b, c, d = _text_bounds(e)
                assert x <= a and y <= b and u >= c and v >= d
        return bounds

    s = demo_dxf_spec()
    initial = extent(s)
    dx, dy = -75200, 18400
    for field in ("walls", "columns", "glazing"):
        for rect in s[field]:
            rect[:] = [n+t for n, t in zip(rect, [dx, dy, dx, dy])]
    for field in ("joinery", "seats", "fixtures"):
        for item in s[field]:
            item["bounds_mm"] = [n+t for n, t in zip(item["bounds_mm"], [dx, dy, dx, dy])]
    for pt in [*s["electrical_mm"], *[r["at_mm"] for r in s["rooms"]],
               s["doors"][0]["hinge_mm"], s["doors"][0]["latch_mm"]]:
        pt[0] += dx
        pt[1] += dy
    for c in s["chains"]:
        c["start_mm"] += dx if c["axis"] == "x" else dy
        c["baseline_mm"] += dy if c["axis"] == "x" else dx
    assert extent(s) == pytest.approx([n+t for n, t in zip(initial, [dx, dy, dx, dy])])
