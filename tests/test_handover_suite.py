"""G55–G57 public issue, independent cockpit, site benchmark and offline checks."""

import json
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from archlux import (
    audit_project, audit_staircase, compile_accessibility, compile_handover_punchlist, compile_staircase,
    demo_accessibility_spec, demo_handover_punchlist_spec, demo_project_manifest, demo_staircase_spec,
    lint_accessibility_ms1184_qa, lint_handover_punchlist_qa, lint_staircase_ergonomics_qa, render_readiness_html,
)
from archlux.cli import main
from archlux.lint_gate import ArchLuxGateError
from archlux.studio_benchmark import format_benchmark_markdown, run_handover_suite_benchmark, run_multi_scene_benchmark

ROOT = Path(__file__).parents[1]
PUBLIC = ROOT/"docs"/"examples"
SITES = [
    ("G55", "accessibility", demo_accessibility_spec, compile_accessibility, lint_accessibility_ms1184_qa),
    ("G56", "staircase", demo_staircase_spec, compile_staircase, lint_staircase_ergonomics_qa),
    ("G57", "handover-punchlist", demo_handover_punchlist_spec, compile_handover_punchlist, lint_handover_punchlist_qa),
]


def fail(gate, s):
    if gate == "G55":
        s["rooms"][0]["door"]["clear_mm"] = 820
    elif gate == "G56":
        s["lower_finish_mm"] = 45
    else:
        s["pins"][0]["status"] = "rectified"


@pytest.mark.parametrize("gate,name,demo,compile_example,lint", SITES)
def test_full_review_files_are_reproducible_and_alias_safe(tmp_path, capsys, gate, name, demo, compile_example, lint):
    source = PUBLIC/(name+".json")
    s = json.loads(source.read_bytes())
    assert s == demo()
    svg, csv, receipt = [tmp_path/"review"/(name+ext) for ext in (".svg", ".csv", ".json")]
    report = compile_example(s, svg, out_csv=csv, out_json=receipt)
    assert report["gate"] == gate and report["passed"]
    assert json.loads(receipt.read_bytes()) == report == lint(source).summary
    assert report["notice"] in svg.read_text()
    assert ET.parse(svg).getroot().get("role") == "img"
    assert main([name, "--input", str(source), "--out-json", str(receipt), "--json",
                 "--out-svg", str(svg), "--out-csv", str(csv)]) == 0
    cli = json.loads(capsys.readouterr().out)
    assert cli == json.loads(receipt.read_bytes())
    assert cli.pop("checks_run") == lint(s).checks_run
    assert cli == report
    for path in (svg, csv):
        assert path.read_bytes() == (PUBLIC/path.name).read_bytes()
    with pytest.raises(ValueError, match="distinct"):
        compile_example(s, svg, out_csv=svg)
    assert main([name, "--demo", "--out-csv", str(svg), "--out-svg", str(svg)]) == 1
    assert svg.read_bytes() == (PUBLIC/svg.name).read_bytes()
    copy = tmp_path/"copy.json"
    copy.write_bytes(source.read_bytes())
    assert main([name, "--input", str(copy), "--out-json", str(copy)]) == 1
    assert source.read_bytes() == copy.read_bytes()


@pytest.mark.parametrize("gate,name,demo,compile_example,lint", SITES)
def test_bad_but_measurable_cases_remain_visible_on_export(tmp_path, capsys, gate, name, demo, compile_example, lint):
    s = demo()
    fail(gate, s)
    with pytest.raises(ArchLuxGateError):
        lint(s)
    report = lint(s, strict=False)
    assert not report.passed and report.violations and report.summary == compile_example(s)
    source = tmp_path/"case.json"
    source.write_text(json.dumps(s))
    svg, table = tmp_path/"case.svg", tmp_path/"case.csv"
    assert main([name, "--input", str(source), "--out-svg", str(svg), "--out-csv", str(table)]) == 1
    status = capsys.readouterr().out
    assert f"{gate} HOLD" in status and "Site screening" in status
    assert "HOLD" in ET.parse(svg).getroot().find("{*}title").text
    assert all(line.endswith(",HOLD") for line in table.read_text().splitlines()[1:])


@pytest.mark.parametrize("gate,name,demo,compile_example,lint", SITES)
def test_unknown_metadata_is_never_copied_to_a_receipt(tmp_path, capsys, gate, name, demo, compile_example, lint):
    s = demo()
    record = s[{"G55": "rooms", "G56": "treads", "G57": "pins"}[gate]][0]
    record["unexpected"] = "<marker>"
    source = tmp_path/"invalid.json"
    source.write_text(json.dumps(s))
    svg, table, dest = tmp_path/"bad.svg", tmp_path/"bad.csv", tmp_path/"bad.json"
    report = compile_example(s, svg, out_csv=table, out_json=dest)
    assert report == lint(s, strict=False).summary and report["status"] == "INVALID_SPEC"
    assert not svg.exists() and not table.exists()
    assert main([name, "--input", str(source), "--out-svg", str(svg), "--out-csv", str(table), "--json"]) == 1
    assert "<marker>" not in capsys.readouterr().out+dest.read_text()
    assert not svg.exists() and not table.exists()


def test_standalone_implementation_is_stdlib_only():
    program = """
import sys
from archlux import (
    demo_accessibility_spec, compile_accessibility, render_accessibility_svg, render_accessibility_csv,
    demo_staircase_spec, compile_staircase, render_staircase_svg, render_staircase_csv,
    demo_handover_punchlist_spec, compile_handover_punchlist, render_handover_punchlist_svg,
    render_handover_punchlist_csv,
)
from xml.etree import ElementTree as ET
for make, compile_example, svg, table in (
    (demo_accessibility_spec, compile_accessibility, render_accessibility_svg, render_accessibility_csv),
    (demo_staircase_spec, compile_staircase, render_staircase_svg, render_staircase_csv),
    (demo_handover_punchlist_spec, compile_handover_punchlist, render_handover_punchlist_svg, render_handover_punchlist_csv),
):
    assert compile_example(make())['passed']
    assert ET.fromstring(svg(make())).tag.endswith('svg')
    assert 'PASS' in table(make())
assert not {'numpy', 'PIL', 'cv2', 'scipy', 'bpy'} & sys.modules.keys()
"""
    subprocess.run([sys.executable, "-S", "-W", "error", "-c", program], cwd=ROOT, check=True, timeout=15)


@pytest.mark.parametrize("preset", ["semi-d", "commercial", "homestay"])
def test_staircase_reconciles_the_macro_flight_and_all_three_gate_failures(preset):
    s = demo_project_manifest(preset)
    before = audit_project(s)
    assert before["metrics"]["gates_run"] == 25
    assert all(row["status"] == "PASS" for row in before["matrix"][-3:])
    site, entrance = (room["gates"] for room in s["rooms"][:2])
    flight = entrance["G40"]["stair"]["flights"][0]
    detailed = audit_staircase(entrance["G56"])
    assert [step["riser_mm"] for step in detailed["steps"]] == flight["risers_mm"]
    assert [step["going_mm"] for step in detailed["steps"][:-1]] == flight["goings_mm"]
    assert set(entrance["G56"]["rail"]["heights_mm"]) == {entrance["G40"]["stair"]["handrail_mm"]}
    for key, *_ in SITES:
        fail(key, (entrance if key == "G56" else site)[key])
    r = audit_project(s)
    assert r["status"] == "HOLD" and r["matrix"][:-3] == before["matrix"][:-3]
    assert [row["status"] for row in r["matrix"][-3:]] == ["HOLD"]*3
    assert r["metrics"]["counts"]["HOLD"] == before["metrics"]["counts"]["HOLD"]+3
    targets = {v["code"]: v["target"] for v in r["violations"]}
    for key, label in (("DOOR_CLEAR", "R01 / G55"), ("RISER_SPREAD", "R02 / G56"), ("VERIFIED_CLOSURE", "R01 / G57")):
        assert targets[key].startswith(label)
    html = render_readiness_html(r)
    assert all(title in html for title in ("Accessibility", "Stair fabrication", "Handover closeout"))


def test_open_cosmetic_and_preferred_door_roll_up_as_independent_warnings():
    s = demo_project_manifest()
    site = s["rooms"][0]["gates"]
    site["G55"]["rooms"][0]["door"]["clear_mm"] = 860
    site["G57"]["pins"][-1]["status"] = "open"
    r = audit_project(s)
    assert r["status"] == "WARN" and r["passed"] and len(r["warnings"]) == 2
    assert r["metrics"]["score_pct"] == 96
    assert r["metrics"]["counts"] == {"WARN": 2, "PASS": 23, "HOLD": 0, "NA": 0}


def test_new_benchmark_runs_each_gate_and_reports_negative_controls(tmp_path, capsys):
    assert run_handover_suite_benchmark()["passed_count"] == 3
    with pytest.raises(ValueError):
        run_handover_suite_benchmark({"unexpected": False})
    fixtures = {}
    for gate, name, demo, *_ in SITES:
        s = demo()
        fail(gate, s)
        key = name.replace("-", "_")
        result = run_handover_suite_benchmark({key: s})
        assert result["passed_count"] == 2 and not result["checks"][key]["passed"]
        fixtures[key] = s
    report = run_multi_scene_benchmark(width=160, height=90, include_ablation=False, handover_specs=fixtures)
    assert report["aggregate"]["g55_g57_passed"] == "0/3"
    assert not report["aggregate"]["all_passed"] and "G57_HANDOVER_PUNCHLIST_QA | FAIL" in format_benchmark_markdown(report)
    out = tmp_path/"report.json"
    assert main(["benchmark-studio", "--width", "160", "--height", "90", "--with-handover-suite",
                 "--no-ablation", "--out-json", str(out)]) == 0
    assert json.loads(out.read_bytes())["aggregate"]["g55_g57_passed"] == "3/3"
    capsys.readouterr()
