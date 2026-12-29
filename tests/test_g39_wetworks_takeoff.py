"""Validate G39 against the emitted geometry and controlled trade vocabulary."""

import json
import random
from copy import deepcopy
from itertools import combinations
from xml.etree import ElementTree as ET

import pytest

from archlux import (
    audit_wetworks_svg, audit_wetworks_takeoff, compile_wetworks_takeoff, demo_wetworks_spec,
    lint_wetworks_takeoff, render_wetworks_html, render_wetworks_svg,
)
from archlux.cli import main
from archlux.lint_gate import ArchLuxGateError, G39_WETWORKS_TAKEOFF

NS = "{http://www.w3.org/2000/svg}"


def _independent_geometry(svg):
    root = ET.fromstring(svg)
    labels, leaders = [], []
    for node in root.iter(NS+"text"):
        width, size, x, y = [float(node.get(k)) for k in ("textLength", "font-size", "x", "y")]
        x -= {"start": 0, "middle": .5, "end": 1}[node.get("text-anchor")]*width
        labels.append((x, y-.65*size, x+width, y+.65*size, id(node)))
        if node.get("data-label").startswith("H"):
            assert x+width <= 360 or x >= 1224
    for node in root.iter(NS+"line"):
        name = node.get("data-line")
        if name.startswith("H"):
            x, y, a, b = [float(node.get(k)) for k in ("x1", "y1", "x2", "y2")]
            assert x == a or y == b
            leaders.append((min(x, a), min(y, b), max(x, a), max(y, b), name))
    for x, y, a, b, _ in labels+leaders:
        assert 0 <= x <= a <= 1584 and 0 <= y <= b <= 1120
    for a, b in combinations(labels+leaders, 2):
        if a[4] != b[4]:
            assert a[0] > b[2] or a[1] > b[3] or a[2] < b[0] or a[3] < b[1]
    return root


def test_paired_elevations_areas_and_sill_share_a_sheet(tmp_path):
    spec = demo_wetworks_spec()
    before = deepcopy(spec)
    out = tmp_path / "drawing/plan.svg"
    html = tmp_path / "drawing/view.html"
    report = compile_wetworks_takeoff(spec, out, out_html=html)
    svg = out.read_text().strip()
    assert svg == render_wetworks_svg(spec) and spec == before
    assert svg in html.read_text() and html.read_text().strip() == render_wetworks_html(spec)
    assert report == audit_wetworks_takeoff(spec) == audit_wetworks_svg(svg)
    assert report["passed"] and report["gate"] == "G39"
    assert report["metrics"]["horizontal_m2"] == pytest.approx(9.6*6.9+2.4*.65)
    assert report["metrics"]["vertical_m2"] == pytest.approx(5.2*2.95+3.6*2.85+2.1*1.2)
    assert report["areas"][0]["sqft"] == pytest.approx(5200*3600/(304.8**2))
    assert "5200 × 3600 mm" in svg and "Sill 900 mm" in svg
    assert "Tiling work IN / Tile supply OUT" in svg and "#FFFFFF" in svg
    root = _independent_geometry(svg)
    assert [g.get("data-elevation") for g in root.findall(NS+"g")] == ["W01", "W02", "W03"]
    assert root.get("height") == "297mm" and root.get("width") == "420mm"
    assert all(lint_wetworks_takeoff(s).checks_run == [G39_WETWORKS_TAKEOFF] for s in (out, spec, svg))
    assert report["metrics"]["leader_count"] == 5
    assert report["metrics"]["collision_count"] == report["metrics"]["leader_crossings"] == 0


@pytest.mark.parametrize("i", [0, 1, 2])
@pytest.mark.parametrize("value", [None, 0])
def test_missing_or_zero_height_blocks_issue(i, value, tmp_path):
    spec = demo_wetworks_spec()
    if value is None:
        del spec["walls"][i]["height_mm"]
    else:
        spec["walls"][i]["height_mm"] = value
    report = audit_wetworks_takeoff(spec)
    assert [v["code"] for v in report["violations"]] == ["WALL_HEIGHT"]
    assert report["metrics"]["elevation_count"] == 0
    out = tmp_path / "plan.svg"
    out.write_text("existing")
    with pytest.raises(ValueError):
        compile_wetworks_takeoff(spec, out)
    assert out.read_text() == "existing"
    with pytest.raises(ArchLuxGateError):
        lint_wetworks_takeoff(spec)


def test_sill_datum_is_required_and_measured_zero_is_valid():
    s = demo_wetworks_spec()
    del s["walls"][-1]["sill_mm"]
    assert audit_wetworks_takeoff(s)["violations"][0]["code"] == "SILL_DATUM"
    s["walls"][-1]["sill_mm"] = 0
    assert "Sill 0 mm" in render_wetworks_svg(s)


@pytest.mark.parametrize("kind", ["cast_counter", "brick_counter"])
@pytest.mark.parametrize("missing", ["tiling_workmanship", "tile_supply"])
def test_explicit_counter_supply_boundary(kind, missing):
    s = demo_wetworks_spec()
    row = s["areas"][-1]
    row.update(kind=kind, tiling_workmanship=False, tile_supply=True)
    assert "Tiling work OUT / Tile supply IN" in render_wetworks_svg(s)
    row.pop(missing)
    assert audit_wetworks_takeoff(s)["violations"][0]["code"] == "COUNTER_SCOPE"


@pytest.mark.parametrize("where", ["spec", "wall", "area", "trade", "scope"])
def test_unapproved_text_is_never_echoed(where):
    s = demo_wetworks_spec()
    token = "UNAPPROVED_FREE_TEXT"
    if where == "trade":
        s["walls"][0]["kind"] = token
    elif where == "scope":
        s["areas"][-1]["tile_supply"] = token
    else:
        {"spec": s, "area": s["areas"][0], "wall": s["walls"][0]}[where]["label"] = token
    r = audit_wetworks_takeoff(s)
    assert not r["passed"] and token not in json.dumps(r)
    with pytest.raises(ValueError) as e:
        render_wetworks_svg(s)
    assert token not in str(e.value)


def test_svg_readback_finds_moved_text_crossings_and_missing_elevation():
    svg = render_wetworks_svg(demo_wetworks_spec())
    for change, code in [("missing", "PAIRED_ELEVATION"), ("content", "APPROVED_CONTENT"),
                         ("collision", "LABEL_COLLISION"), ("interior", "EXTERIOR_LABELS"),
                         ("crossing", "LEADER_CROSSING")]:
        tree = ET.fromstring(svg)
        a, b = list(tree.iter(NS+"text"))[3:5]
        if change == "missing":
            tree.remove(tree.find(NS+"g"))
        elif change == "content":
            a.text = "UNAPPROVED_FREE_TEXT"
        elif change == "collision":
            b.set("y", a.get("y"))
        elif change == "interior":
            a.set("x", "650")
        else:
            leader = next(n for n in tree.iter(NS+"line") if n.get("data-line") == "H01")
            x, y = int(leader.get("x1")), int(leader.get("y1"))
            ET.SubElement(tree, NS+"line", {"x1": str(x), "x2": str(x), "y1": str(y-4),
                                           "y2": str(y+4), "data-line": "H02"})
        r = audit_wetworks_svg(ET.tostring(tree, encoding="unicode"))
        assert code in {v["code"] for v in r["violations"]}
        assert "UNAPPROVED_FREE_TEXT" not in json.dumps(r)


def test_seeded_nested_and_duplicate_rectangles_route_without_crossing():
    rng = random.Random(39)
    for count in range(1, 13):
        for _ in range(5):
            spec = demo_wetworks_spec()
            rows = spec["areas"] = []
            for i in range(count):
                w, d = rng.randint(650, 5000), rng.randint(650, 3700)
                rows.append(dict(kind="screed", width_mm=w, length_mm=d, x_mm=rng.randint(0, 9600-w),
                                 y_mm=rng.randint(0, 6900-d)))
            if count > 1:
                rows[-1] = {**rows[0], "kind": "floor"}
            svg = render_wetworks_svg(spec)
            _independent_geometry(svg)
            assert audit_wetworks_svg(svg)["passed"]


def test_cli_issue_and_recheck(tmp_path, capsys):
    out, html, spec = (tmp_path/name for name in ("sheet.svg", "print.html", "spec.json"))
    assert main(["wetworks", "--demo", "--out-svg", str(out), "--out-html", str(html)]) == 0
    assert "G39 PASS" in capsys.readouterr().out
    assert main(["wetworks", "--check", str(out), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["metrics"]["elevation_count"] == 3
    out.write_text(out.read_text().replace("MASONRY", "DRAFT"))
    assert main(["wetworks", "--check", str(out)]) == 1
    assert "APPROVED_CONTENT" in capsys.readouterr().out
    s = demo_wetworks_spec()
    s["walls"][2].pop("sill_mm")
    spec.write_text(json.dumps(s))
    assert main(["wetworks", "--input", str(spec), "--out", str(out)]) == 1
    assert "DRAFT" in out.read_text()
    assert main(["wetworks", "--check", str(out), "--out-html", str(html)]) == 1
    assert main(["wetworks", "--demo", "--out-html", str(html)]) == 0
