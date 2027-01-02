"""Regression tests for twilight_blue_hour LightMix solving, albedo-protected
Reflect pop, per-pass ablation attribution, and the extended 6-room --all-suites
Studio Benchmark."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from archlux.cli import main as cli_main
from archlux.studio_benchmark import (
    BENCHMARK_SCENE_SPECS,
    EXTENDED_BENCHMARK_SCENE_SPECS,
    build_synthetic_studio_scene,
    format_benchmark_markdown,
    run_multi_scene_benchmark,
)
from archlux.studio_stack import (
    StudioStackConfig,
    apply_reflection_pop,
    compose_studio_stack_ablation,
    solve_adaptive_lightmix,
    summarize_ablation_attribution,
)


def test_twilight_blue_hour_lightmix_classification_and_wall_guard() -> None:
    layers = build_synthetic_studio_scene("S06_Evening_BlueHour_Lounge", width=160, height=90)
    gains, diag = solve_adaptive_lightmix(layers)

    assert diag["room_archetype"] == "twilight_blue_hour"
    assert diag["mode"] == "twilight_blue_hour"
    assert diag["sky_blue_to_red_ratio"] >= 1.25
    assert 1.0 <= gains["LG_Sky"] <= 1.35
    assert gains["LG_Sun"] == pytest.approx(1.0)
    assert gains["LG_CoveLED"] < 0.65
    assert gains["LG_Pendant"] > gains["LG_CoveLED"]
    assert diag["wall_neutral_rb_after"] < diag["wall_neutral_rb_before"]
    assert diag["wall_neutral_rb_after"] <= StudioStackConfig().wall_warm_rb_limit + 1e-3

    # Canonical 4-room archetypes remain strictly unaffected
    for spec in BENCHMARK_SCENE_SPECS:
        base_layers = build_synthetic_studio_scene(spec.scene_id, width=96, height=54)
        _, base_diag = solve_adaptive_lightmix(base_layers)
        assert base_diag["room_archetype"] == spec.expected_archetype


def test_albedo_protected_reflection_pop_suppresses_matte_plaster_keeps_wet_slate() -> None:
    h, w = 32, 32
    base = np.full((h, w, 3), 0.18, dtype=np.float32)
    reflect = np.full((h, w, 3), 0.25, dtype=np.float32)

    # Top half: bright matte neutral plaster wall; bottom half: dark wet honed slate
    diff_col = np.zeros((h, w, 3), dtype=np.float32)
    diff_col[:16, :, :] = np.array([0.66, 0.65, 0.63], dtype=np.float32)
    diff_col[16:, :, :] = np.array([0.22, 0.23, 0.24], dtype=np.float32)

    unprotected = apply_reflection_pop(base, reflect, strength=0.20)
    protected = apply_reflection_pop(
        base,
        reflect,
        strength=0.20,
        diff_col=diff_col,
        matte_wall_suppress=0.70,
    )

    wall_gain_unprot = float(np.mean(unprotected[:16] - base[:16]))
    wall_gain_prot = float(np.mean(protected[:16] - base[:16]))
    slate_gain_unprot = float(np.mean(unprotected[16:] - base[16:]))
    slate_gain_prot = float(np.mean(protected[16:] - base[16:]))

    # Matte plaster reflection haze is suppressed by >= 60%, wet dark slate stays bit-exact 100%
    assert wall_gain_prot < wall_gain_unprot * 0.40
    assert slate_gain_prot == pytest.approx(slate_gain_unprot, rel=1e-5)

    # Zero suppression or omitted diff_col matches legacy unprotected output bit-for-bit
    compat = apply_reflection_pop(base, reflect, strength=0.20, diff_col=diff_col, matte_wall_suppress=0.0)
    assert np.allclose(compat, unprotected, atol=1e-7)


def test_ablation_attribution_sums_to_total_delta_and_identifies_dominant_pass() -> None:
    layers = build_synthetic_studio_scene("S05_Tropical_Wet_Ensuite", width=160, height=90)
    ablation = compose_studio_stack_ablation(layers, StudioStackConfig())
    attr = summarize_ablation_attribution(ablation)

    assert attr["baseline_stage"] == "0_raw_beauty"
    assert attr["final_stage"] == "6_atmospheric_depth"
    assert len(attr["passes"]) == 6
    summed_score = round(sum(p["delta_score"] for p in attr["passes"]), 2)
    summed_viol = sum(p["delta_violations"] for p in attr["passes"])
    assert summed_score == pytest.approx(attr["total_delta_score"], abs=0.02)
    assert summed_viol == attr["total_delta_violations"]
    assert attr["dominant_positive_pass"] in {p["stage"] for p in attr["passes"]}

    with pytest.raises(ValueError):
        summarize_ablation_attribution({"0_raw_beauty": ablation["0_raw_beauty"]})


def test_extended_6room_benchmark_passes_all_gates_and_coherence() -> None:
    rep = run_multi_scene_benchmark(
        extended_scenes=True,
        width=256,
        height=144,
        include_ablation=True,
        with_optics=True,
        with_sequence_coherence=True,
    )
    agg = rep["aggregate"]
    assert rep["source_mode"] == "synthetic_6room_extended_cleanroom"
    assert rep["scene_count"] == len(EXTENDED_BENCHMARK_SCENE_SPECS) == 6
    assert agg["all_passed"] is True
    assert agg["g21_multipass_passed"] == "6/6"
    assert agg["g22_optics_passed"] == "6/6"
    assert agg["g32_coherence_passed"] is True
    assert agg["gates_passed_after"] == "6/6"
    assert agg["violations_after"] == 0
    assert agg["mean_score_delta"] > 20.0
    assert rep["ablation_summary"] is not None
    assert len(rep["ablation_summary"]["passes"]) == 6

    for scene in rep["scenes"]:
        assert scene["studio_telemetry"]["lightmix"]["room_archetype"] == scene["expected_archetype"]
        assert scene["after"]["gate_passed"] is True
        assert scene["after"]["albedo_g12_passed"] is True
        assert scene["ablation_attribution"] is not None

    md = format_benchmark_markdown(rep)
    assert "S05_Tropical_Wet_Ensuite" in md
    assert "S06_Evening_BlueHour_Lounge" in md
    assert "twilight_blue_hour" in md
    assert "Per-Pass Linear Post-Stack Ablation Attribution" in md
    assert "Gate G22 (Optical & CMOS Realism)" in md
    assert "Gate G32 (Temporal LightMix & CIE u'v' Coherence)" in md


def test_cli_benchmark_studio_extended_scenes_and_all_suites(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out_json = tmp_path / "full_bench.json"
    out_md = tmp_path / "full_bench.md"
    rc = cli_main(
        [
            "benchmark-studio",
            "--extended-scenes",
            "--all-suites",
            "--no-ablation",
            "--out-json",
            str(out_json),
            "--out-md",
            str(out_md),
        ]
    )
    assert rc == 0
    agg = json.loads(capsys.readouterr().out)
    assert agg["all_passed"] is True
    assert agg["g21_multipass_passed"] == "6/6"
    assert agg["g22_optics_passed"] == "6/6"
    assert agg["g32_coherence_passed"] is True
    assert agg["g35_g38_passed"] == "4/4"
    assert agg["g39_g42_passed"] == "4/4"
    assert agg["g46_g48_passed"] == "3/3"
    assert agg["g49_g51_passed"] == "3/3"
    assert agg["g52_g54_passed"] == "3/3"
    assert agg["g55_g57_passed"] == "3/3"
    assert out_json.is_file() and out_md.is_file()
    md_text = out_md.read_text(encoding="utf-8")
    assert "S06_Evening_BlueHour_Lounge" in md_text
    assert "G57_HANDOVER_PUNCHLIST_QA" in md_text
