"""Release, offline export and independent G49–G51 integration checks."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from archlux import (
    audit_project, compile_quantity_reconciliation, compile_sanitary_plumbing, compile_sheet_nesting,
    demo_project_manifest, demo_quantity_takeoff_spec, demo_sanitary_plumbing_spec, demo_sheet_nesting_spec,
    render_readiness_html,
)
from archlux.cli import main
from archlux.studio_benchmark import format_benchmark_markdown, run_multi_scene_benchmark, run_physical_suite_benchmark

ROOT = Path(__file__).parents[1]
EXAMPLES = ROOT/"docs"/"examples"
GATES = [
    ("sanitary-plumbing", "G49", demo_sanitary_plumbing_spec, compile_sanitary_plumbing),
    ("sheet-nesting", "G50", demo_sheet_nesting_spec, compile_sheet_nesting),
    ("quantity-takeoff", "G51", demo_quantity_takeoff_spec, compile_quantity_reconciliation),
]


@pytest.mark.parametrize("name,gate,demo,compile_example", GATES)
def test_issued_examples_are_exact_cli_and_python_outputs(tmp_path, capsys, name, gate, demo, compile_example):
    spec = EXAMPLES/(name+".json")
    assert json.loads(spec.read_text()) == demo()
    table, drawing, out = (tmp_path/(name+"."+ext) for ext in ("csv", "svg", "json"))
    assert main([name, "--input", str(spec), "--out-csv", str(table), "--out-svg", str(drawing),
                 "--out-json", str(out), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload == json.loads(out.read_text())
    assert payload.pop("checks_run")[0].startswith(gate+"_")
    assert payload == compile_example(demo(), out_csv=table, out_svg=drawing, out_json=out)
    assert json.loads(out.read_text()) == payload
    for f in (table, drawing):
        assert f.read_bytes() == (EXAMPLES/f.name).read_bytes()
    original = drawing.read_bytes()
    with pytest.raises(ValueError, match="distinct"):
        compile_example(demo(), out_svg=drawing, out_csv=drawing)
    assert main([name, "--demo", "--out-svg", str(drawing), "--out-csv", str(drawing)]) == 1
    assert drawing.read_bytes() == original


@pytest.mark.parametrize("name,gate,demo,compile_example", GATES)
def test_invalid_data_writes_only_the_diagnostic_receipt(tmp_path, capsys, name, gate, demo, compile_example):
    source = tmp_path/"measurements.json"
    source.write_text(json.dumps({**demo(), "unrecognized": "<marker>"}))
    table, drawing = tmp_path/"x.csv", tmp_path/"x.svg"
    assert main([name, "--input", str(source), "--out-csv", str(table), "--out-svg", str(drawing), "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "INVALID_SPEC" and report["gate"] == gate
    assert "<marker>" not in json.dumps(report)
    assert not table.exists() and not drawing.exists()


def test_core_new_gates_run_with_site_packages_disabled():
    script = """
import archlux, sys
for compile_example, demo in (
    (archlux.compile_sanitary_plumbing, archlux.demo_sanitary_plumbing_spec),
    (archlux.compile_sheet_nesting, archlux.demo_sheet_nesting_spec),
    (archlux.compile_quantity_reconciliation, archlux.demo_quantity_takeoff_spec),
):
    assert compile_example(demo())["passed"]
for module in ("numpy", "PIL", "scipy", "cv2", "bpy"):
    assert module not in sys.modules
"""
    subprocess.run([sys.executable, "-S", "-W", "error", "-c", script], cwd=ROOT, check=True, timeout=10)


def test_new_cli_gate_statuses_roll_up_with_their_room_and_never_hide_other_issues(tmp_path, capsys):
    s = demo_project_manifest()
    site, kitchen = (s["rooms"][i]["gates"] for i in (0, 2))
    site["G51"]["schedule"]["skirting_m"] = 13.3
    warning = audit_project(s)
    assert warning["passed"] and warning["status"] == "WARN" and len(warning["warnings"]) == 1
    assert warning["metrics"]["score_pct"] == 100*24.5/25
    assert warning["warnings"][0].startswith("R01 / G51")
    site["G49"]["branches"][1]["trap_seal_mm"] = 50
    kitchen["G50"]["parts"][0]["width_mm"] = 1210
    site["G51"]["schedule"]["electrical_pcs"] += 1
    r = audit_project(s)
    assert r["status"] == "HOLD" and len(r["warnings"]) == 1
    assert r["metrics"]["counts"] == {"PASS": 22, "WARN": 0, "HOLD": 3, "NA": 0}
    assert [v["code"] for v in r["violations"]] == ["TRAP_SEAL", "SEAM_REQUIRED", "SCHEDULE_DRIFT"]
    assert [v["target"].split(" / ")[0] for v in r["violations"]] == ["R01", "R03", "R01"]
    html = render_readiness_html(r)
    assert all(v["code"] in html for v in r["violations"]) and "Skirting differs" in html
    source = tmp_path/"panels.json"
    source.write_text(json.dumps(kitchen["G50"]))
    csv_path = tmp_path/"cutlist.csv"
    assert main(["hpl-sheet-nesting", "--input", str(source), "--out-csv", str(csv_path)]) == 1
    assert "SEAM_REQUIRED" in capsys.readouterr().out and not csv_path.exists()
    source.write_text(json.dumps(site["G51"]))
    assert main(["quantity-reconciliation", "--input", str(source), "--out-csv", str(csv_path)]) == 1
    assert "HOLD" in csv_path.read_text() and "WARN" in csv_path.read_text()


def test_studio_benchmark_uses_each_new_gate_and_retains_all_other_suites(tmp_path, capsys):
    clean = run_physical_suite_benchmark()
    assert clean["passed_count"] == 3 and clean["all_passed"]
    assert [c["checks_run"][0][:3] for c in clean["checks"].values()] == ["G49", "G50", "G51"]
    with pytest.raises(ValueError, match="Unknown"):
        run_physical_suite_benchmark({"other": {}})
    invalid = {slug.replace("-", "_"): {} for slug, *_ in GATES}
    assert run_physical_suite_benchmark(invalid)["passed_count"] == 0
    spec = demo_quantity_takeoff_spec()
    spec["schedule"]["cove_m"] *= .9
    failing = run_multi_scene_benchmark(width=160, height=90, include_ablation=False,
                                         physical_specs={"quantity_takeoff": spec})
    assert failing["with_physical_suite"] and not failing["aggregate"]["all_passed"]
    assert failing["aggregate"]["g49_g51_passed"] == "2/3"
    assert "G51_QUANTITY_RECONCILIATION | FAIL" in format_benchmark_markdown(failing)
    md = tmp_path/"summary.md"
    assert main(["benchmark-studio", "--width", "160", "--height", "90", "--no-ablation", "--with-design-suite",
                 "--with-physical-suite", "--out-md", str(md)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["g46_g48_passed"] == result["g49_g51_passed"] == "3/3"
    assert "G50_HPL_SHEET_NESTING | PASS" in md.read_text()
