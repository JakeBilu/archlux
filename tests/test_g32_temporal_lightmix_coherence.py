"""Tests for ArchLux v0.9.1:
  * Per-material Cryptomatte linear grading (`CryptomatteGroupGrade`, `apply_cryptomatte_group_grades`)
  * Temporal C2 minimum-jerk LightMix curves (`LightMixKeyframe`, `interpolate_lightmix_timeline`, `render_lightmix_timeline`)
  * Cross-room CIE 1976 (u', v') exposure & white-balance coherence (`solve_sequence_coherence`)
  * Gate G32_TEMPORAL_LIGHTMIX_COHERENCE (`lint_temporal_lightmix_coherence`, CLI `lint-lightmix-sequence`, `benchmark-studio --with-sequence-coherence`)
  * Zero-CDN `docs/lightmix_lab.html` temporal Day -> Evening scrubber + `node --check`
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import numpy as np
import pytest

from archlux import __version__
from archlux.cli import main as cli_main
from archlux.lint_gate import (
    ArchLuxGateError,
    G32_TEMPORAL_LIGHTMIX_COHERENCE,
    lint_temporal_lightmix_coherence,
)
from archlux.studio_benchmark import BENCHMARK_SCENE_SPECS, build_synthetic_studio_scene, run_multi_scene_benchmark
from archlux.studio_stack import (
    CryptomatteGroupGrade,
    LightMixKeyframe,
    StudioStackConfig,
    build_day_to_evening_lightmix_keyframes,
    compose_studio_stack,
    interpolate_lightmix_timeline,
    render_lightmix_timeline,
    solve_sequence_coherence,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_cryptomatte_group_grades_isolate_material_and_preserve_highlights() -> None:
    layers = build_synthetic_studio_scene("S01_Daylit_Master_Suite", width=160, height=90)
    base_rgb, _ = compose_studio_stack(layers, StudioStackConfig(dark_wood_recovery_ev=0.0))
    grade = CryptomatteGroupGrade(
        name="walnut_shadow_lift",
        tokens=("walnut", "wood"),
        exposure_ev=0.45,
        tint_rgb=(1.02, 1.00, 0.98),
        shadow_pivot=0.18,
    )
    graded_rgb, tele = compose_studio_stack(
        layers,
        StudioStackConfig(dark_wood_recovery_ev=0.0, cryptomatte_group_grades=(grade,)),
    )
    assert len(tele["cryptomatte_group_grades"]) == 1
    assert tele["cryptomatte_group_grades"][0]["applied"] is True
    assert tele["cryptomatte_group_grades"][0]["coverage_pct"] > 1.0
    assert np.all(np.isfinite(graded_rgb))
    assert float(np.mean(graded_rgb)) > float(np.mean(base_rgb))


def test_temporal_lightmix_c2_interpolation_and_render_passes_g32() -> None:
    layers = build_synthetic_studio_scene("S01_Daylit_Master_Suite", width=160, height=90)
    kfs = build_day_to_evening_lightmix_keyframes()
    interp = interpolate_lightmix_timeline(kfs, num_frames=9, easing="minimum_jerk")
    assert len(interp) == 9
    assert interp[0].t_norm == 0.0 and interp[-1].t_norm == 1.0
    # Monotonic sky fade from Morning -> Evening
    assert interp[0].gains["LG_Sky"] > interp[-1].gains["LG_Sky"]
    assert interp[0].gains["LG_CoveLED"] < interp[-1].gains["LG_CoveLED"]

    tl = render_lightmix_timeline(layers, num_frames=5)
    assert tl["all_frames_finite"] is True
    assert tl["total_optical_violations"] == 0
    rep = lint_temporal_lightmix_coherence(tl, strict=True)
    assert rep.passed
    assert rep.checks_run == [G32_TEMPORAL_LIGHTMIX_COHERENCE]


def test_cross_room_sequence_coherence_tightens_exposure_and_passes_g32() -> None:
    scenes = {
        sp.scene_id: build_synthetic_studio_scene(sp.scene_id, width=160, height=90)
        for sp in BENCHMARK_SCENE_SPECS
    }
    seq = solve_sequence_coherence(scenes)
    assert seq["room_count"] == 4
    assert seq["exposure_spread_ev_after_batch"] <= 0.35
    assert seq["neutral_uv_drift_after"] <= 0.025
    assert seq["exposure_spread_ev_after_batch"] < seq["exposure_spread_ev_before"]
    for info in seq["rooms"].values():
        assert len(info["wb_rgb_trim"]) == 3
        assert len(info["neutral_uv_after"]) == 2

    rep = lint_temporal_lightmix_coherence(seq, strict=True)
    assert rep.passed


def test_g32_blocks_flicker_wb_jump_bad_crypto_grade_and_cross_shot_drift() -> None:
    bad_payload = {
        "timeline": {
            "frame_count": 3,
            "all_frames_finite": True,
            "max_frame_ev_step": 0.92,
            "max_frame_uv_step": 0.048,
            "total_optical_violations": 2,
            "cryptomatte_group_grades": [
                {"name": "blowout_brass", "exposure_ev": 2.4, "tint_rgb": [1.0, 1.0, 1.0]},
            ],
        },
        "sequence": {
            "room_count": 4,
            "exposure_spread_ev_after_batch": 0.85,
            "neutral_uv_drift_after": 0.041,
        },
    }
    with pytest.raises(ArchLuxGateError) as exc:
        lint_temporal_lightmix_coherence(bad_payload, strict=True)
    targets = {v.target.split(":", 1)[0] for v in exc.value.report.violations}
    assert "cryptomatte_grade_bounds" in targets
    assert "temporal_ev_flicker" in targets
    assert "temporal_wb_jump" in targets
    assert "temporal_optical_gates" in targets
    assert "cross_shot_ev_spread" in targets
    assert "cross_shot_wb_drift" in targets


def test_cli_lint_lightmix_sequence_and_benchmark_with_coherence(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out_json = tmp_path / "g32_report.json"
    assert cli_main(["lint-lightmix-sequence", "demo", "--frames", "5", "--out-json", str(out_json)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["passed"] is True and payload["verdict"] == "PASS"
    assert out_json.is_file()

    # Failing JSON exits 1
    bad_json = tmp_path / "bad_g32.json"
    bad_json.write_text(
        json.dumps(
            {
                "timeline": {
                    "frame_count": 2,
                    "all_frames_finite": True,
                    "max_frame_ev_step": 1.1,
                    "max_frame_uv_step": 0.002,
                    "total_optical_violations": 0,
                }
            }
        ),
        encoding="utf-8",
    )
    assert cli_main(["lint-lightmix-sequence", str(bad_json)]) == 1
    assert json.loads(capsys.readouterr().out)["passed"] is False

    # Benchmark with both optics (G22) and sequence coherence (G32)
    bench = run_multi_scene_benchmark(
        width=160,
        height=90,
        include_ablation=False,
        with_optics=True,
        with_sequence_coherence=True,
    )
    assert bench["aggregate"]["all_passed"] is True
    assert bench["aggregate"]["g32_coherence_passed"] is True
    assert bench["sequence_coherence"]["gate_g32"]["passed"] is True


def test_lightmix_lab_html_has_temporal_scrubber_and_valid_js() -> None:
    lab = REPO_ROOT / "docs" / "lightmix_lab.html"
    txt = lab.read_text(encoding="utf-8")
    assert f"v{__version__}" in txt
    assert 'id="slTimeOfDay"' in txt
    assert "TOD_STOPS" in txt
    assert "<script src=" not in txt
    scripts = re.findall(r"<script>([\s\S]*?)</script>", txt)
    assert len(scripts) == 1
    try:
        res = subprocess.run(["node", "--check", "-"], input=scripts[0], text=True, capture_output=True)
    except FileNotFoundError:
        pytest.skip("node not installed")
    assert res.returncode == 0, res.stderr
