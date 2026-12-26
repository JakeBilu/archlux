"""Tests for ArchLux v0.8.2:
  * Perpendicular architectural MEP symbol geometry (`archlux.electrical_layout`)
  * Gate G27_PERPENDICULAR_MEP_SYMBOLS (`archlux.lint_gate` & CLI `archlux lint-mep`)
  * Zero-CDN interactive browser MEP Lab (`docs/mep_lab.html`)
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from archlux import __version__
from archlux.cli import main as cli_main
from archlux.electrical_layout import (
    ElectricalPoint,
    LocalCircuitRun,
    build_demo_electrical_layout,
    export_electrical_layout_svg,
    generate_perpendicular_symbol_geometry,
    segments_properly_intersect,
    snap_layout_perpendicular,
)
from archlux.lint_gate import ArchLuxGateError, G27_PERPENDICULAR_MEP_SYMBOLS, lint_perpendicular_mep_symbols

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_demo_electrical_layout_passes_g27_and_exports_upright_svg(tmp_path: Path) -> None:
    plan = build_demo_electrical_layout()
    rep = lint_perpendicular_mep_symbols(plan, strict=True)
    assert rep.passed
    assert rep.checks_run == [G27_PERPENDICULAR_MEP_SYMBOLS]
    assert rep.summary["point_count"] == 12
    assert rep.summary["counts_by_status"]["existing"] >= 3
    assert rep.summary["counts_by_status"]["new"] >= 6

    # Verify perpendicular symbol geometry & 0-deg upright label
    hmap = plan.host_map()
    sym = generate_perpendicular_symbol_geometry(plan.points[0], hmap[plan.points[0].host_id])
    assert sym["label_rotation_deg"] == 0.0
    assert sym["label_text"] == "2x 13A"
    assert len(sym["arch_polyline_mm"]) == 13
    assert len(sym["gang_ticks_mm"]) == 2

    # Export clean SVG & JSON round-trip
    out_svg = tmp_path / "mep_demo.svg"
    svg = export_electrical_layout_svg(plan, out_svg)
    assert out_svg.is_file() and "<svg" in svg and "2x 13A" in svg and "AC 20A" in svg and "WH 20A" in svg
    assert 'rotate(' not in svg  # Strictly 0-degree upright labels!

    out_json = tmp_path / "mep_demo.json"
    plan.save_json(out_json)
    rep_reload = lint_perpendicular_mep_symbols(out_json, strict=True)
    assert rep_reload.passed


def test_g27_blocks_tilted_normal_rotated_label_layer_mismatch_wet_clash_collision_and_crossing() -> None:
    plan = build_demo_electrical_layout()

    # 1. Tilt symbol off 90 deg outward normal + rotate label sideways
    plan.points[0].normal_angle_deg = 295.0
    plan.points[0].label_rotation_deg = 90.0
    # 2. Existing/New channel layer mismatch
    plan.points[2].layer = "04_MEP_NEW"
    # 3. ST Malaysia wet-zone < 300 mm violation (drag kitchen counter outlet next to sink x=1250)
    plan.points[5].x_mm = 1380.0
    # 4. Symbol-to-symbol collision (< 120 mm)
    plan.points.append(
        ElectricalPoint(
            id="P_Collide",
            host_id="Cab_TV_Console",
            x_mm=1790.0,
            y_mm=4050.0,
            code="13A",
            gangs=1,
            status="new",
            normal_angle_deg=270.0,
            label_rotation_deg=0.0,
            layer="04_MEP_NEW",
        )
    )
    # 5. Mid-span crossing local circuit run
    plan.circuits.append(
        LocalCircuitRun(
            id="R_BadCross",
            circuit_id="C9_BAD",
            status="new",
            category="power_13a",
            waypoints_mm=((1500.0, 2900.0), (3500.0, 2300.0)),
        )
    )

    with pytest.raises(ArchLuxGateError) as exc:
        lint_perpendicular_mep_symbols(plan, strict=True)
    targets = {v.target.split(":", 1)[0] for v in exc.value.report.violations}
    assert "perpendicular_normal" in targets
    assert "upright_label" in targets
    assert "channel_isolation" in targets
    assert "st_wet_zone_clearance" in targets
    assert "symbol_collision" in targets
    assert "circuit_crossing" in targets

    # Auto-snap fixes normal deviation, label rotation & layer parity
    repaired = snap_layout_perpendicular(build_demo_electrical_layout())
    assert lint_perpendicular_mep_symbols(repaired, strict=True).passed


def test_segments_properly_intersect_allows_shared_junction_and_flags_midspan_cross() -> None:
    assert not segments_properly_intersect((0.0, 0.0), (100.0, 0.0), (100.0, 0.0), (100.0, 100.0))
    assert segments_properly_intersect((0.0, 0.0), (100.0, 100.0), (0.0, 100.0), (100.0, 0.0))


def test_cli_lint_mep_pass_svg_and_fail_exit_code(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out_svg = tmp_path / "cli_mep.svg"
    rc = cli_main(["lint-mep", "demo", "--out-svg", str(out_svg)])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["passed"] is True
    assert payload["verdict"] == "PASS"
    assert out_svg.is_file()

    # Failing layout exits 1
    bad = build_demo_electrical_layout()
    bad.points[5].x_mm = 1300.0  # 50 mm from sink -> fails ST Malaysia >=300 mm
    bad_json = tmp_path / "bad_mep.json"
    bad.save_json(bad_json)
    rc_bad = cli_main(["lint-mep", str(bad_json)])
    assert rc_bad == 1
    bad_payload = json.loads(capsys.readouterr().out)
    assert bad_payload["passed"] is False


def test_mep_lab_html_zero_cdn_filters_and_valid_js() -> None:
    mep_html = REPO_ROOT / "docs" / "mep_lab.html"
    txt = mep_html.read_text(encoding="utf-8")
    assert f"v{__version__}" in txt
    stripped = txt.replace('http://www.w3.org/2000/svg', '')
    assert "<script src=" not in txt
    assert "<link " not in txt
    assert "http://" not in stripped and "https://" not in stripped
    for token in (
        'data-filter="existing"',
        'data-filter="new"',
        'data-filter="cat6"',
        'data-filter="heavy20a"',
        'id="btnExportSvg"',
        'id="btnFaults"',
        'id="btnRepair"',
    ):
        assert token in txt

    scripts = re.findall(r"<script>([\s\S]*?)</script>", txt)
    assert len(scripts) == 1
    try:
        res = subprocess.run(["node", "--check", "-"], input=scripts[0], text=True, capture_output=True)
    except FileNotFoundError:
        pytest.skip("node not installed")
    assert res.returncode == 0, res.stderr
