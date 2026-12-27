"""Tests for ArchLux v0.8.1:
  * Mobile/tablet 360-degree virtual joystick + dual-touch pointer-ID isolation in vr_exporter
  * Zero-CDN Swatch Lab 6-profile parity (fluted_wood_slats, glazed_ceramic_tile) + flash glare suppression
  * Multi-scene studio benchmark integration with pre-exposure camera optics & Gate G22
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from archlux.cli import main as cli_main
from archlux.plan_schema import build_demo_milan_suite_plan
from archlux.studio_benchmark import run_multi_scene_benchmark
from archlux.vr_exporter import export_vr_html

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_vr_exporter_includes_mobile_360_joystick_and_dual_touch_guards(tmp_path: Path) -> None:
    plan = build_demo_milan_suite_plan()
    out_html = tmp_path / "mobile_vr.html"
    export_vr_html(plan, out_html, glb_url="media/demo01_baked_gi.glb", embed_glb=False)
    html = out_html.read_text(encoding="utf-8")

    # Mobile/tablet coarse-pointer 360 joystick & non-blocking look hint
    assert 'id="joystick"' in html
    assert 'id="joyKnob"' in html
    assert 'id="touchLookHint"' in html
    assert "@media(pointer:coarse),(any-pointer:coarse)" in html
    assert "touch-action:none" in html
    assert "-webkit-touch-callout:none" in html
    # Isolated multi-touch pointer IDs & cancel handlers so walk + look never fight
    assert "lookPointerId" in html
    assert "joyPointerId" in html
    assert "pointercancel" in html
    assert "selStyleEl.blur()" in html
    # Zero external CDN
    assert "<script src=" not in html


def test_swatch_lab_html_has_6_profiles_glare_toggle_and_valid_js() -> None:
    swatch_html = REPO_ROOT / "docs" / "swatch_lab.html"
    txt = swatch_html.read_text(encoding="utf-8")
    for prof in (
        "matte_wood_laminate",
        "honed_stone_porcelain",
        "woven_fabric_boucle",
        "brushed_metal_anodized",
        "fluted_wood_slats",
        "glazed_ceramic_tile",
    ):
        assert prof in txt
    assert 'id="glareBtn"' in txt
    assert "suppressSpecularGlare" in txt
    assert "<script src=" not in txt

    # Verify JavaScript syntax parses cleanly if node is available
    scripts = re.findall(r"<script>([\s\S]*?)</script>", txt)
    assert len(scripts) == 1
    try:
        res = subprocess.run(["node", "--check", "-"], input=scripts[0], text=True, capture_output=True)
    except FileNotFoundError:
        pytest.skip("node not installed")
    assert res.returncode == 0, res.stderr


def test_all_six_browser_labs_parse_cleanly_in_node() -> None:
    for fname in ("viewer_demo.html", "swatch_lab.html", "lightmix_lab.html", "mep_lab.html", "wainscoting_lab.html", "walkthrough_lab.html"):
        txt = (REPO_ROOT / "docs" / fname).read_text(encoding="utf-8")
        assert "<script src=" not in txt, f"External script found in {fname}"
        scripts = re.findall(r"<script>([\s\S]*?)</script>", txt)
        assert scripts, f"No inline script in {fname}"
        try:
            for js in scripts:
                res = subprocess.run(["node", "--check", "-"], input=js, text=True, capture_output=True)
                assert res.returncode == 0, f"{fname} JS error: {res.stderr}"
        except FileNotFoundError:
            pytest.skip("node not installed")


def test_studio_benchmark_with_optics_passes_g21_g22_and_g5_g12(capsys: pytest.CaptureFixture[str]) -> None:
    rep = run_multi_scene_benchmark(width=256, height=144, include_ablation=False, with_optics=True)
    agg = rep["aggregate"]
    assert rep["with_optics"] is True
    assert agg["all_passed"] is True
    assert agg["g21_multipass_passed"] == "4/4"
    assert agg["g22_optics_passed"] == "4/4"
    assert agg["gates_passed_after"] == "4/4"
    for s in rep["scenes"]:
        assert s["gate_g22_optics"] is not None
        assert s["gate_g22_optics"]["passed"] is True

    # CLI check
    rc = cli_main(["benchmark-studio", "--with-optics", "--no-ablation"])
    assert rc == 0
    cli_agg = json.loads(capsys.readouterr().out)
    assert cli_agg["g22_optics_passed"] == "4/4"
    assert cli_agg["all_passed"] is True
