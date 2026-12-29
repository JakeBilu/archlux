"""Check actual exported and placed solids, independent of the packing algorithm."""

import csv
import io
import json
import math
import random
import re
import shutil
import subprocess
from collections import Counter
from copy import deepcopy
from itertools import combinations
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from archlux import (
    audit_hpl_sheet_nesting, compile_sheet_nesting, demo_sheet_nesting_spec, developed_arc_mm,
    lint_hpl_sheet_nesting, render_cutlist_csv, render_sheet_nesting_svg,
)
from archlux.lint_gate import ArchLuxGateError, G50_HPL_SHEET_NESTING


def one(**values):
    s = demo_sheet_nesting_spec()
    front = s["parts"][0]
    front.update(width_mm=600, length_mm=1200, quantity=1)
    front.update(values)
    s["parts"] = [front]
    return s


def codes(s):
    r = audit_hpl_sheet_nesting(s)
    json.dumps(r, allow_nan=False)
    return {v["code"] for v in r["violations"]}


def bounds(rect):
    return tuple(round(rect[k]*1000) for k in ("x_mm", "y_mm", "width_mm", "length_mm"))


def check_partition(report):
    """Verify disjoint cover and blade clearance with exact integer arithmetic."""
    assert report["passed"]
    stock, m = report["sheet"], report["metrics"]
    w, h, t, blade = [round(stock[x]*1000) for x in ("width_mm", "length_mm", "trim_mm", "kerf_mm")]
    cutlist = {row["id"]: row for row in report["cutlist"]}
    tokens, seen = set(), Counter()
    gross = parts = saw = offcuts = reusable = 0
    for j, sheet in enumerate(report["sheets"], 1):
        assert sheet["sheet"] == j
        gross += w*h
        sizes = []
        material = 0
        for piece in sheet["placements"]:
            tag = piece["id"].split("-")[0]
            assert piece["id"] not in tokens
            tokens.add(piece["id"])
            seen[tag] += 1
            part = cutlist[tag]
            for k in ("material", "finish", "thickness_mm"):
                assert sheet[k] == part[k]
            dims = [part["width_mm"], part["length_mm"]]
            if piece["rotated"]:
                assert not part["grain_locked"]
                dims.reverse()
            assert dims == [piece["width_mm"], piece["length_mm"]]
            sizes.append(bounds(piece))
            material += sizes[-1][2]*sizes[-1][3]
        for (x, y, a, b), (u, v, c, d) in combinations(sizes, 2):
            assert min(x+a, u+c)+blade <= max(x, u) or min(y+b, v+d)+blade <= max(y, v)
        parts += material
        assert sheet["utilization_pct"] == pytest.approx(100*material/(w*h))
        for path in sheet["kerfs"]:
            sizes.append(bounds(path))
            a, b = sizes[-1][2:]
            assert min(a, b) <= blade
            saw += a*b
        for r in report["offcuts"]:
            if r["sheet"] == j:
                sizes.append(bounds(r))
                a, b = sizes[-1][2:]
                valid = (a >= 150000 and b >= 300000) or (b >= 150000 and a >= 300000)
                assert valid == r["reusable"]
                offcuts += a*b
                reusable += valid*a*b
        for x, y, a, b in sizes:
            assert t <= x < x+a <= w-t and t <= y < y+b <= h-t
        for (x, y, a, b), (u, v, c, d) in combinations(sizes, 2):
            assert x+a <= u or u+c <= x or y+b <= v or v+d <= y
        assert sum(a*b for _, _, a, b in sizes) == (w-2*t)*(h-2*t)
    assert seen == Counter({tag: p["quantity"] for tag, p in cutlist.items()})
    assert len(tokens) == m["piece_count"] == m["placed_count"]
    assert m["sheet_count"] == len(report["sheets"]) and m["unplaced_count"] == 0
    assert m["stock_m2"] == gross/1e12 and m["parts_m2"] == parts/1e12
    assert m["offcut_m2"] == offcuts/1e12 and m["kerf_m2"] == saw/1e12
    assert m["reusable_m2"] == reusable/1e12 and m["trim_m2"] == (gross-parts-saw-offcuts)/1e12
    assert m["utilization_pct"] == pytest.approx(100*parts/gross)
    assert m["waste_pct"]+m["utilization_pct"] == pytest.approx(100)


def test_demo_is_repeatable_with_adjacent_doors_and_rotated_back(tmp_path):
    s = demo_sheet_nesting_spec()
    before = deepcopy(s)
    out = [tmp_path / "fabrication" / ("cutlist."+ext) for ext in ("json", "svg", "csv")]
    report = compile_sheet_nesting(s, out[1], out_csv=out[2], out_json=out[0])
    assert s == before and report == json.loads(out[0].read_text()) == audit_hpl_sheet_nesting(s)
    assert out[1].read_text() == render_sheet_nesting_svg(s) and out[2].read_text() == render_cutlist_csv(s)
    assert lint_hpl_sheet_nesting(s).checks_run == [G50_HPL_SHEET_NESTING]
    m = report["metrics"]
    assert (m["sheet_count"], m["piece_count"], m["reusable_count"]) == (5, 12, 10)
    check_partition(report)
    left, right = report["sheets"][0]["placements"]
    assert left["id"] == "P01-001" and right["id"] == "P01-002"
    assert left["y_mm"] == right["y_mm"] and right["x_mm"] == left["x_mm"]+left["width_mm"]+3.2
    back = next(p for layout in report["sheets"] for p in layout["placements"] if p["id"].startswith("P07"))
    assert back["rotated"] and back["width_mm"] == 780


def test_svg_coordinates_cut_paths_and_opencutlist_fields_read_back():
    s = demo_sheet_nesting_spec()
    report = audit_hpl_sheet_nesting(s)
    drawing = ET.fromstring(render_sheet_nesting_svg(s))
    x0, y0, w, h = map(float, drawing.get("viewBox").split())
    assert x0 == y0 == 0
    assert drawing.get("width") == f"{w:g}mm" and drawing.get("height") == f"{h:g}mm"
    assert "grain" in "".join(drawing.itertext()).lower()
    for group, sheet in zip(drawing.findall("{*}g"), report["sheets"], strict=True):
        assert group.get("id") == f'S{sheet["sheet"]:02d}'
        assert group.find("{*}path") is not None
        assert group.find("{*}rect").get("width") == "1220" and group.find("{*}rect").get("height") == "2440"
        rem = [r for r in report["offcuts"] if r["reusable"] and r["sheet"] == sheet["sheet"]]
        for cls, rects in (("part", sheet["placements"]), ("kerf", sheet["kerfs"]), ("offcut", rem)):
            for box, record in zip(group.findall(f'{{*}}rect[@class="{cls}"]'), rects, strict=True):
                coords = tuple(round(float(box.get(k))*1000) for k in ("x", "y", "width", "height"))
                assert bounds(record) == coords
                if cls == "part":
                    assert box.get("id") == record["id"] and record["id"] in "".join(group.itertext())
    rows = csv.DictReader(io.StringIO(render_cutlist_csv(s)))
    assert rows.fieldnames == ["Designation", "Length", "Width", "Thickness", "Quantity", "Material", "Tags"]
    for row, part in zip(rows, report["cutlist"], strict=True):
        for key in ("Length", "Width", "Thickness"):
            assert float(row[key]) == part[key.lower()+"_mm"]
        assert int(row["Quantity"]) == part["quantity"]
        assert row["Designation"] == part["id"]+"-"+part["kind"]
        assert row["Tags"] == ("grain-locked" if part["grain_locked"] else "rotatable")


@pytest.mark.parametrize("kind", ["front", "end_panel", "fascia", "panel", "plinth"])
def test_visible_grain_cannot_be_bypassed_by_editing_flag(kind):
    s = one(kind=kind, width_mm=1500, length_mm=600, grain_locked=False)
    assert codes(s) == {"GRAIN_LOCK", "SEAM_REQUIRED"}
    r = audit_hpl_sheet_nesting(s)
    assert not r["sheets"] and r["metrics"]["unplaced_count"] == 1


@pytest.mark.parametrize("kind", ["back", "shelf", "carcass"])
def test_rotation_is_permitted_only_when_requested(kind):
    s = one(kind=kind, width_mm=1400, length_mm=1100, grain_locked=False)
    assert audit_hpl_sheet_nesting(s)["sheets"][0]["placements"][0]["rotated"]
    s["parts"][0]["grain_locked"] = True
    assert codes(s) == {"SEAM_REQUIRED"}


@pytest.mark.parametrize("width,length,trim,stock,expected", [
    (1220, 2440, 0, 1220, True), (1220, 2440, .001, 1220, False),
    (1200, 2420, 10, 1220, True), (1200.001, 2420, 10, 1220, False),
    (1200, 2420.001, 10, 1220, False), (1220.001, 1400, 0, 1500, False),
    (880, 1000, 10, 900, True), (880.001, 1000, 10, 900, False),
])
def test_trim_minor_axis_and_edge_fit(width, length, trim, stock, expected):
    s = one(width_mm=width, length_mm=length)
    s["sheet"] = {"width_mm": stock, "trim_mm": trim}
    assert audit_hpl_sheet_nesting(s)["passed"] == expected


@pytest.mark.parametrize("kerf,sheets", [(0, 1), (3.199, 1), (3.2, 1), (3.201, 2), (4, 2)])
def test_fractional_kerf_is_charged_only_between_blanks(kerf, sheets):
    s = one(width_mm=598.4, length_mm=2420, quantity=2)
    s["sheet"] = {"kerf_mm": kerf}
    r = audit_hpl_sheet_nesting(s)
    assert r["metrics"]["sheet_count"] == sheets
    check_partition(r)


@pytest.mark.parametrize("kind,minimum", [("plinth", 55), ("panel", 65), ("front", 65)])
def test_development_and_radius_boundary_apply_before_packing(kind, minimum):
    s = demo_sheet_nesting_spec()
    curve = s["parts"][3]
    curve["kind"] = kind
    curve["bend"].update(radius_mm=minimum, angle_deg=135, tangent_tails_mm=[20, 120])
    r = audit_hpl_sheet_nesting(s)
    expected = (minimum+18)*math.pi*3/4+140
    assert r["passed"]
    assert r["cutlist"][3]["developed_mm"] == pytest.approx(expected)
    assert expected <= r["cutlist"][3]["width_mm"] < expected+.001
    curve["bend"]["radius_mm"] -= .001
    assert codes(s) == {"COLD_BEND_RADIUS"}
    curve["bend"]["tangent_tails_mm"] = [500, 900]
    assert codes(s) == {"COLD_BEND_RADIUS", "SEAM_REQUIRED"}
    assert developed_arc_mm(65, 18, 180, [30, 0]) == pytest.approx(83*math.pi+30)


def test_material_finish_and_thickness_never_share_a_sheet():
    s = one(width_mm=100, length_mm=100)
    for variant in ({"finish": "teak"}, {"thickness_mm": 1}, {"material": "plywood"}):
        s["parts"].append({**s["parts"][0], **variant})
    r = audit_hpl_sheet_nesting(s)
    check_partition(r)
    assert r["metrics"]["sheet_count"] == 4


@pytest.mark.parametrize("x,y,reusable", [(150, 300, True), (300, 150, True), (149.999, 300, False), (150, 299.999, False)])
def test_offcut_threshold_in_both_grain_directions(x, y, reusable):
    s = one(width_mm=300, length_mm=y)
    s["sheet"].update(width_mm=300+3.2+x, length_mm=y, trim_mm=0)
    r = audit_hpl_sheet_nesting(s)
    assert r["metrics"]["reusable_count"] == int(reusable)
    assert r["offcuts"][0]["width_mm"] == x
    check_partition(r)


def test_seeded_sheet_partitions_with_mixed_grain_partial_blade_and_stock():
    rng = random.Random(50)
    for _ in range(100):
        s = one()
        kerf = rng.choice([0, .001, 2.33, 3.2, 4.7])
        t = rng.randint(0, 24)
        s["sheet"].update(kerf_mm=kerf, trim_mm=t)
        base = s["parts"].pop()
        for _ in range(rng.randint(1, 9)):
            s["parts"].append(dict(base, width_mm=rng.randint(20, 1220-2*t), length_mm=rng.randint(120, 2440-2*t),
                                   kind="shelf", quantity=rng.randint(1, 4), grain_locked=rng.choice([True, False])))
        report = audit_hpl_sheet_nesting(s)
        check_partition(report)
        assert report == audit_hpl_sheet_nesting(s)


@pytest.mark.parametrize("values", [
    dict(quantity=0), dict(quantity=True), dict(quantity=257), dict(quantity=1.5), dict(width_mm=.0001),
    dict(thickness_mm=0), dict(length_mm=math.nan), dict(kind="<script>"), dict(finish="=1+2"),
    dict(material="unknown"), dict(grain_locked="false"), dict(bend={}), dict(extra=10),
])
def test_malformed_parts_are_rejected_without_reflecting_names(values):
    s = one(**values)
    assert "INVALID_SPEC" in codes(s)
    text = json.dumps(audit_hpl_sheet_nesting(s), allow_nan=False)
    assert "<script>" not in text and "=1+2" not in text


@pytest.mark.parametrize("values", [dict(kerf_mm=-1), dict(trim_mm=610), dict(length_mm=0), dict(trim_mm=True)])
def test_invalid_stock(values):
    s = one()
    s["sheet"].update(values)
    assert codes(s) == {"INVALID_SPEC"}


def test_failed_nest_never_issues_partial_machine_files(tmp_path):
    s = one(width_mm=1201)
    svg, table, out = tmp_path/"x.svg", tmp_path/"x.csv", tmp_path/"x.json"
    table.write_text("retained")
    r = compile_sheet_nesting(s, svg, out_csv=table, out_json=out)
    assert not r["passed"] and json.loads(out.read_text())["metrics"]["unplaced_count"] == 1
    assert not svg.exists() and table.read_text() == "retained"
    for method in (render_cutlist_csv, render_sheet_nesting_svg):
        with pytest.raises(ValueError):
            method(s)
    with pytest.raises(ArchLuxGateError):
        lint_hpl_sheet_nesting(s)
    with pytest.raises(ValueError, match="distinct"):
        compile_sheet_nesting(s, out_csv=table, out_json=table)
    assert table.read_text() == "retained"


def test_half_micrometre_label_centres_and_valid_browser_layouts_are_byte_identical():
    if not shutil.which("node"):
        pytest.skip("Node.js is needed for the offline exporter comparison")
    doc = (Path(__file__).parents[1]/"docs/sheet_nesting_lab.html").read_text(encoding="utf-8")
    model = re.search(r'<script id="model">(.*?)</script>', doc, re.S)[1]
    samples = [one(width_mm=582.125, length_mm=1121)]
    rng = random.Random(4151)
    for _ in range(60):
        s = demo_sheet_nesting_spec()
        s["sheet"].update(trim_mm=rng.randint(0, 250)/10, kerf_mm=rng.randint(0, 70)/10)
        for i in (0, 1, 2, 4, 5):
            s["parts"][i].update(width_mm=rng.randint(65, 10000)/10, length_mm=rng.randint(120, 23000)/10,
                                 quantity=rng.randint(1, 4))
        s["parts"][3]["bend"].update(radius_mm=rng.randint(650, 1660)/10, angle_deg=rng.randint(75, 145))
        samples.append(s)
    assert "translate(301.0625 570.5)" in render_sheet_nesting_svg(samples[0])
    script = model+"\nconst samples="+json.dumps(samples)+";\n"+"""
for(const spec of samples){
 const r=evaluate(spec);
 console.log(JSON.stringify([layoutSVG(r,"http://www.w3.org/2000/svg"), csvRows(schedule(r))]));
}
"""
    answer = subprocess.run(["node", "-"], input=script, text=True, capture_output=True, check=True, timeout=15)
    for line, spec in zip(answer.stdout.splitlines(), samples, strict=True):
        svg, cutlist = json.loads(line)
        assert svg == render_sheet_nesting_svg(spec)
        assert cutlist == render_cutlist_csv(spec)
