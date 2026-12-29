"""G52–G54 receipt, cockpit, release and command-line contracts."""

import json
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from archlux import (
    audit_project, compile_fire_egress, compile_roof_stormwater_pv, compile_structural_screening,
    demo_fire_egress_spec, demo_project_manifest, demo_roof_stormwater_pv_spec,
    demo_structural_screening_spec, render_readiness_html,
)
from archlux.cli import main
from archlux.studio_benchmark import (
    format_benchmark_markdown, run_multi_scene_benchmark, run_safety_suite_benchmark,
)

ROOT = Path(__file__).parents[1]
EXAMPLES = ROOT/"docs"/"examples"
GATES = [
    ("G52", "roof-stormwater-pv", demo_roof_stormwater_pv_spec, compile_roof_stormwater_pv),
    ("G53", "fire-egress", demo_fire_egress_spec, compile_fire_egress),
    ("G54", "structural-screening", demo_structural_screening_spec, compile_structural_screening),
]


def fail(gate, spec):
    if gate == "G52":
        spec["catchments"][0]["overflow"]["external"] = False
    elif gate == "G53":
        spec["exits"][1]["available"] = False
    else:
        spec["walls"][0]["openings"][0]["depth_mm"] = 120


@pytest.mark.parametrize("gate,slug,demo,compile_example", GATES)
def test_command_and_public_review_files_are_reproducible(tmp_path, capsys, gate, slug, demo, compile_example):
    source = EXAMPLES/(slug+".json")
    s = demo()
    assert json.loads(source.read_text()) == s
    register, image, out = [tmp_path/"checked"/(slug+"."+ext) for ext in ("csv", "svg", "json")]
    expected = compile_example(s, out_json=out, out_svg=image, out_csv=register)
    assert expected["passed"] and expected == json.loads(out.read_text())
    assert expected["gate"] == gate
    assert register.read_bytes() == (EXAMPLES/register.name).read_bytes()
    assert image.read_bytes() == (EXAMPLES/image.name).read_bytes()
    root = ET.parse(image).getroot()
    assert root.get("role") == "img" and root.find("{*}desc").text == expected["notice"]
    for term in ("Professional Engineer", "PSP", "Bomba", "screening"):
        assert term in expected["notice"]
        assert term in (ROOT/"docs"/(slug.replace("-", "_")+"_lab.html")).read_text()
    assert main([slug, "--input", str(source), "--out-json", str(out), "--out-svg", str(image),
                 "--out-csv", str(register), "--json"]) == 0
    received = json.loads(capsys.readouterr().out)
    assert received == json.loads(out.read_text()) and received.pop("checks_run")[0].startswith(gate)
    assert expected == received
    assert register.read_bytes() == (EXAMPLES/register.name).read_bytes()
    assert image.read_bytes() == (EXAMPLES/image.name).read_bytes()
    before = image.read_bytes()
    with pytest.raises(ValueError, match="distinct"):
        compile_example(s, out_svg=image, out_csv=image)
    assert main([slug, "--demo", "--out-svg", str(image), "--out-csv", str(image)]) == 1
    assert image.read_bytes() == before


@pytest.mark.parametrize("gate,slug,demo,compile_example", GATES)
def test_negative_control_returns_nonzero_and_exports_a_clear_hold(tmp_path, capsys, gate, slug, demo, compile_example):
    s = demo()
    fail(gate, s)
    source = tmp_path/"source.json"
    source.write_text(json.dumps(s))
    csv_path, svg_path, result = [tmp_path/("review."+ext) for ext in ("csv", "svg", "json")]
    assert main([slug, "--input", str(source), "--out-csv", str(csv_path), "--out-svg", str(svg_path),
                 "--out-json", str(result)]) == 1
    output = capsys.readouterr().out
    assert f"{gate} HOLD" in output and "Bomba" in output
    assert "HOLD" in csv_path.read_text() and "HOLD" in ET.parse(svg_path).getroot().find("{*}title").text
    saved = json.loads(result.read_text())
    assert saved.pop("checks_run")[0].startswith(gate) and saved == compile_example(s)


@pytest.mark.parametrize("gate,slug,demo,compile_example", GATES)
def test_invalid_data_never_issues_a_drawing_or_reflects_unknown_fields(tmp_path, gate, slug, demo, compile_example):
    s = {**demo(), "unexpected": "<marker>"}
    register, drawing, out = [tmp_path/("review."+ext) for ext in ("csv", "svg", "json")]
    report = compile_example(s, out_svg=drawing, out_csv=register, out_json=out)
    assert report["gate"] == gate and report["status"] == "INVALID_SPEC"
    assert not register.exists() and not drawing.exists()
    assert "<marker>" not in out.read_text()
    assert json.loads(out.read_text()) == report


def test_core_screens_and_renderers_need_only_stdlib():
    script = """
import archlux, sys
from xml.etree import ElementTree as ET
for slug, demo, draw, table in (
    ("roof", archlux.demo_roof_stormwater_pv_spec, archlux.render_roof_stormwater_pv_svg, archlux.render_roof_stormwater_pv_csv),
    ("escape", archlux.demo_fire_egress_spec, archlux.render_fire_egress_svg, archlux.render_fire_egress_csv),
    ("structure", archlux.demo_structural_screening_spec, archlux.render_structural_screening_svg, archlux.render_structural_screening_csv),
):
    assert ET.fromstring(draw(demo())).tag.endswith("svg")
    assert "PASS" in table(demo())
assert not {"numpy", "PIL", "cv2", "scipy", "bpy"} & sys.modules.keys()
"""
    subprocess.run([sys.executable, "-S", "-W", "error", "-c", script], cwd=ROOT, timeout=10, check=True)


@pytest.mark.parametrize("use,people", [("landed", 6), ("homestay", 6), ("office", 20)])
def test_cli_fire_occupancy_presets(use, people, capsys):
    assert main(["fire-egress", "--preset", use, "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["metrics"]["occupants"] == people


@pytest.mark.parametrize("preset,load", [("semi-d", 6), ("homestay", 12), ("commercial", 20)])
def test_three_full_projects_execute_all_new_checks_and_preserve_earlier_issues(preset, load):
    s = demo_project_manifest(preset)
    baseline = audit_project(s)
    site = s["rooms"][0]["gates"]
    assert baseline["metrics"]["gates_run"] == 25
    assert [row["gate"] for row in baseline["matrix"]] == [f"G{i}" for i in range(33, 58)]
    assert all(row["status"] == "PASS" for row in baseline["matrix"][19:22])
    assert baseline["matrix"][20]["results"][0]["evidence"].startswith(f"{load} people")
    assert len([r for r in site["G53"]["rooms"] if r["purpose"] == "bedroom"]) == (
        5 if preset == "homestay" else 0 if preset == "commercial" else 2)
    for gate, *_ in GATES:
        fail(gate, site[gate])
    r = audit_project(s)
    assert r["status"] == "HOLD"
    assert r["metrics"]["counts"]["HOLD"] == baseline["metrics"]["counts"]["HOLD"]+3
    assert r["matrix"][:19] == baseline["matrix"][:19]
    assert r["matrix"][22:] == baseline["matrix"][22:]
    assert all(row["status"] == "HOLD" for row in r["matrix"][19:22])
    codes = {v["code"] for v in r["violations"]}
    assert {"BLOCKED_OUTLET", "EXIT_AVAILABLE", "LINTEL_DEPTH"} <= codes
    assert all("R01" in v["target"] for v in r["violations"] if v["code"] in {"BLOCKED_OUTLET", "EXIT_AVAILABLE", "LINTEL_DEPTH"})
    html = render_readiness_html(r)
    assert "Bomba" in html and all(name in html for name in ("Roof drainage", "Fire escape", "Structural changes"))


def test_safety_benchmark_counts_by_discipline_and_fails_independently(tmp_path, capsys):
    clean = run_safety_suite_benchmark()
    assert clean["all_passed"] and clean["passed_count"] == 3
    assert [r["checks_run"][0][:3] for r in clean["checks"].values()] == ["G52", "G53", "G54"]
    for gate, slug, demo, _ in GATES:
        spec = demo()
        fail(gate, spec)
        single = run_safety_suite_benchmark({slug.replace("-", "_"): spec})
        assert single["passed_count"] == 2 and not single["all_passed"]
    with pytest.raises(ValueError):
        run_safety_suite_benchmark({"unknown": {}})
    invalid = {slug.replace("-", "_"): {} for _, slug, *_ in GATES}
    report = run_multi_scene_benchmark(width=160, height=90, include_ablation=False, safety_specs=invalid)
    assert report["with_safety_suite"] and report["aggregate"]["g52_g54_passed"] == "0/3"
    assert not report["aggregate"]["all_passed"] and "G53_FIRE_EGRESS_UBBL_QA | FAIL" in format_benchmark_markdown(report)
    md = tmp_path/"benchmark.md"
    assert main(["benchmark-studio", "--width", "160", "--height", "90", "--no-ablation",
                 "--with-safety-suite", "--with-physical-suite", "--out-md", str(md)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["g49_g51_passed"] == summary["g52_g54_passed"] == "3/3"
    assert "G54_STRUCTURAL_RENO_SCREENING | PASS" in md.read_text()
