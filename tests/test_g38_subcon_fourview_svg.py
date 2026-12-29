"""Construct, independently measure and deliberately damage G38 sheets."""

import json
import random
from copy import deepcopy
from itertools import combinations
from xml.etree import ElementTree as ET

import pytest

from archlux import (
    audit_shop_sheet, compile_shop_sheet, demo_shop_sheet_spec, lint_shop_sheet,
    render_shop_sheet_html, render_shop_sheet_svg,
)
from archlux.cli import main
from archlux.lint_gate import ArchLuxGateError, G38_FOURVIEW_SHOP_SHEET

NS = "{http://www.w3.org/2000/svg}"


def geometry(svg):
    root = ET.fromstring(svg)
    labels, lines = [], []
    for node in root.iter(NS+"text"):
        x, y, size, span = (float(node.get(k)) for k in ("x", "y", "font-size", "textLength"))
        start = x - span*{"middle": .5, "start": 0, "end": 1}[node.get("text-anchor")]
        assert size >= 16 and "transform" not in node.attrib
        labels.append((node.get("id"), start, y-size*.65, start+span, y+size*.65))
    for node in root.iter(NS+"line"):
        x, y, u, v = (float(node.get(k)) for k in ("x1", "y1", "x2", "y2"))
        assert x == u or y == v
        lines.append((node.get("data-leader"), min(x, u), min(y, v), max(x, u), max(y, v)))
    for _, x, y, u, v in labels + lines:
        assert 0 <= x <= u <= 1587.4 and 0 <= y <= v <= 1122.52
    for a, b in combinations(labels + lines, 2):
        if a[0] != b[0]:
            assert a[3] < b[1] or b[3] < a[1] or a[4] < b[2] or b[4] < a[2], (a, b)
    return root, len(labels), len(set(line[0] for line in lines))


@pytest.mark.parametrize("kind", ["cabinet", "reception", "stage", "joinery"])
def test_complete_sheet_is_repeatable_and_embedded_verbatim(kind, tmp_path):
    spec = demo_shop_sheet_spec(kind)
    before = deepcopy(spec)
    svg = render_shop_sheet_svg(spec)
    assert spec == before and render_shop_sheet_svg(spec) == svg
    assert svg in render_shop_sheet_html(spec)
    assert 'fill="#FFFFFF"' in svg and 'stroke-width="0.5pt"' in svg and 'stroke-dasharray="7 4"' in svg
    root, n, m = geometry(svg)
    assert root.get("width") == "420mm" and root.get("height") == "297mm"
    assert [g.get("data-view") for g in root.findall(NS+"g")] == ["top", "iso", "front", "side"]
    for name in ("TOP PLAN", "AXONOMETRIC ISO", "FRONT ELEVATION", "SIDE SECTION"):
        assert name in svg
    front = root.find(f"{NS}g[@id='front']")
    chain = [t.text for t in front.findall(NS+"text")][-len(spec["bays_mm"]):]
    assert list(map(float, chain)) == spec["bays_mm"]
    folder = tmp_path / kind
    out, viewer = folder / "print.svg", folder / "preview.html"
    report = compile_shop_sheet(spec, out, out_html=viewer)
    assert report["passed"] and report["views"] == ["top", "iso", "front", "side"]
    assert report["metrics"] == dict(label_count=n, leader_count=m, collision_count=0, outside_count=0, view_count=4)
    assert out.read_text().rstrip() == svg and viewer.read_text().count(svg) == 1
    assert "@page{size:A3 landscape;margin:0}" in viewer.read_text()
    for value in (spec, svg, out, str(out)):
        assert lint_shop_sheet(value).checks_run == [G38_FOURVIEW_SHOP_SHEET]


def test_seeded_dimensions_and_asymmetric_bays_keep_elbows_disjoint():
    rng = random.Random(38)
    for _ in range(140):
        s = demo_shop_sheet_spec()
        bays = [rng.randint(50, 1700) / 2 + 35 for _ in range(rng.randint(1, 15))]
        s.update(bays_mm=bays, width_mm=sum(bays), depth_mm=rng.randint(350, 1800),
                 height_mm=rng.randint(300, 2800), service_mm=rng.choice([0, 35, 80]))
        svg = render_shop_sheet_svg(s)
        geometry(svg)
        assert audit_shop_sheet(svg)["passed"]


def test_dense_schedule_preserves_order_and_rejects_overfull_chain(tmp_path):
    s = demo_shop_sheet_spec()
    s.update(bays_mm=[120, 180]*12, width_mm=3600)
    svg = render_shop_sheet_svg(s)
    assert "120 / 180" in svg
    root, _, _ = geometry(svg)
    front = root.find(f"{NS}g[@id='front']")
    rows = [t.text for t in front.findall(NS+"text")][4:]
    assert list(map(int, " / ".join(rows).split(" / "))) == s["bays_mm"]
    s.update(bays_mm=[100]*80, width_mm=8000)
    path = tmp_path / "overflow.svg"
    with pytest.raises(ValueError, match="schedule"):
        compile_shop_sheet(s, path)
    assert not path.exists()


def test_text_and_leader_collisions_and_bounds_are_measured_from_svg():
    svg = render_shop_sheet_svg(demo_shop_sheet_spec())
    for mode in ("labels", "label-on-leader", "crossed-leaders", "outside"):
        root = ET.fromstring(svg)
        a, b, *_ = list(root.iter(NS+"text"))
        line = next(root.iter(NS+"line"))
        if mode == "labels":
            a.set("y", b.get("y"))
        elif mode == "label-on-leader":
            a.set("x", line.get("x1"))
            a.set("y", line.get("y1"))
        elif mode == "crossed-leaders":
            x, y = float(line.get("x1")), float(line.get("y1")) - 3
            ET.SubElement(root, NS+"line", {"x1": str(x-15), "x2": str(x+15), "y1": str(y),
                                           "y2": str(y), "data-leader": "999", "stroke": "black"})
        else:
            b.set("x", "-50")
        changed = ET.tostring(root, encoding="unicode")
        r = audit_shop_sheet(changed)
        assert not r["passed"] and r["status"] == "CLASH"
        if mode == "outside":
            assert r["outside"] == ["label-2"]
        else:
            assert r["collisions"] and r["metrics"]["collision_count"] > 0
        with pytest.raises(ArchLuxGateError):
            lint_shop_sheet(changed)


@pytest.mark.parametrize("before,after", [
    ("TOP PLAN", "MISSING"), ('data-view="side"', 'data-view="top"'),
    ('id="front"', 'id="missing"'), ('id="label-2"', 'id="label-1"'),
    ('x="36" y="48"', 'x="NaN" y="48"'), ('height="297mm"', 'height="400mm"'),
    ('font-size="31"', 'font-size="2"'), ('<g id="top"', '<g transform="translate(120,120)" id="top"'),
    ('<text id="label-1"', '<text dx="400" id="label-1"'),
    ('<svg ', '<!DOCTYPE svg><svg '), ('</svg>', '<script>1</script></svg>'),
    ('</svg>', '<svg></svg>'), ('stroke-width="0.5pt"', 'stroke-width="2pt"'),
])
def test_malformed_or_unmeasurable_sheet_is_blocked(before, after):
    svg = render_shop_sheet_svg(demo_shop_sheet_spec())
    assert before in svg
    r = audit_shop_sheet(svg.replace(before, after, 1))
    assert not r["passed"]
    json.dumps(r, allow_nan=False)


@pytest.mark.parametrize("edit", [
    {"width_mm": 2401}, {"bays_mm": []}, {"bays_mm": [20, 2380]}, {"kind": "unsupported"},
    {"toe_height_mm": 0}, {"top_mm": 900}, {"panel_mm": True}, {"service_mm": 600}, {"height_mm": None},
])
def test_invalid_spec_fails_before_overwriting_previous_sheet(edit, tmp_path):
    s = {**demo_shop_sheet_spec(), **edit}
    path = tmp_path / "drawing.svg"
    path.write_text("previous")
    with pytest.raises(ValueError):
        compile_shop_sheet(s, path)
    assert path.read_text() == "previous"
    assert not lint_shop_sheet(s, strict=False).passed


def test_cli_file_demo_preset_and_readback(tmp_path, capsys):
    spec, svg, html, report = [tmp_path / f for f in ["input.json", "out.svg", "out.html", "audit.json"]]
    spec.write_text(json.dumps(demo_shop_sheet_spec("stage")))
    assert main(["shop-sheet", "--input", str(spec), "--out", str(svg),
                 "--out-html", str(html), "--json", "--out-json", str(report)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result == json.loads(report.read_text()) and result["checks_run"] == [G38_FOURVIEW_SHOP_SHEET]
    assert "STAGE" in html.read_text()
    assert main(["shop-sheet", "--check", str(svg)]) == 0
    assert "G38 PASS" in capsys.readouterr().out
    # The reader also recognises a sheet saved without an extension.
    copy = tmp_path / "assembly"
    copy.write_bytes(svg.read_bytes())
    assert main(["shop-sheet", "--check", str(copy)]) == 0
    assert "G38 PASS" in capsys.readouterr().out
    assert lint_shop_sheet(copy).passed
    assert main(["shop-sheet", "--check", str(spec), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "INVALID_SPEC"
    svg.write_text(svg.read_text().replace('id="front"', 'id="missing"'))
    assert main(["shop-sheet", "--check", str(svg)]) == 1
    assert "FOUR_VIEWS" in capsys.readouterr().out
    for source, name in [(["--demo"], "CABINET"), (["--preset", "reception"], "RECEPTION")]:
        assert main(["shop-sheet", *source, "--out-svg", str(svg)]) == 0
        assert name in svg.read_text()
    assert main(["shop-sheet", "--input", str(spec), "--out", str(spec)]) == 1
    assert main(["shop-sheet", "--demo", "--out", str(svg), "--out-html", str(svg)]) == 1
    assert main(["shop-sheet", "--demo"]) == 1
    with pytest.raises(ValueError):
        compile_shop_sheet(demo_shop_sheet_spec(), svg, out_html=svg)
