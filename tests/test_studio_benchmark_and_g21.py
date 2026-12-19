"""Tests for ArchLux v0.6.2 Per-Room LightMix Solver, G21 Multipass Integrity Gate,
32-bit Multi-Layer EXR Round-Trip, and Multi-Scene Studio Benchmark Engine."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from archlux.cli import main as cli_main
from archlux.lint_gate import ArchLuxGateError, lint_studio_exr, lint_studio_layers
from archlux.studio_benchmark import (
    BENCHMARK_SCENE_SPECS,
    build_synthetic_studio_scene,
    format_benchmark_markdown,
    run_multi_scene_benchmark,
)
from archlux.studio_stack import (
    StudioLayers,
    StudioStackConfig,
    apply_lightmix,
    compose_studio_stack,
    compose_studio_stack_ablation,
    extract_cryptomatte_mask,
    load_multilayer_exr,
    soft_compress_sun_hotspot,
    solve_adaptive_lightmix,
    write_multilayer_exr,
)


def test_sun_hotspot_soft_compression_preserves_midtones_and_clamps_peaks() -> None:
    h, w = 32, 32
    sun = np.full((h, w, 3), 0.40, dtype=np.float32)
    sun[10:16, 10:16, :] = 6.50  # blown wall sun patch

    clamped, info = soft_compress_sun_hotspot(sun, cap=1.65, knee=0.65)
    assert info["clamped"] == 1.0
    assert info["max_before"] == pytest.approx(6.50, abs=1e-2)
    assert info["max_after"] < 2.30
    # Interior midtones below cap stay 100% bit-exact linear
    assert float(clamped[0, 0, 0]) == pytest.approx(0.40, abs=1e-6)
    # Apply via LightMix on beauty
    beauty = sun.copy()
    mixed = apply_lightmix(beauty, {"LG_Sun": sun}, {"LG_Sun": 1.0}, sun_hotspot_cap=1.65, sun_hotspot_knee=0.65)
    assert float(mixed[12, 12, 0]) < 2.30
    assert float(mixed[0, 0, 0]) == pytest.approx(0.40, abs=1e-6)


def test_lightmix_windowless_zone_balances_4000k_downlight_vs_3000k_cove() -> None:
    layers = build_synthetic_studio_scene("S03_Windowless_WalkIn_Closet", width=128, height=72)
    gains, diag = solve_adaptive_lightmix(layers)
    assert diag["room_archetype"] == "windowless_boutique_zone"
    assert gains["LG_Downlight"] > 1.2
    assert gains["LG_CoveLED"] < 0.65
    assert diag["wall_neutral_rb_after"] < diag["wall_neutral_rb_before"]


def test_lightmix_deep_dining_detects_semi_daylit_and_sun_hotspot() -> None:
    layers = build_synthetic_studio_scene("S02_Deep_Dining_DryKitchen", width=160, height=90)
    gains, diag = solve_adaptive_lightmix(layers)
    assert diag["room_archetype"] == "semi_daylit_deep_room"
    assert diag["sun_hotspot_detected"] is True
    assert gains["LG_Sky"] > 1.5
    assert gains["LG_CoveLED"] < 0.5
    assert diag["wall_neutral_rb_after"] < diag["wall_neutral_rb_before"]


def test_lightmix_preserves_custom_extra_lightgroup_channels() -> None:
    h, w = 16, 16
    sky = np.full((h, w, 3), 0.25, dtype=np.float32)
    vanity = np.full((h, w, 3), 0.08, dtype=np.float32)
    layers = StudioLayers(
        beauty=sky + vanity,
        lightgroups={"LG_Sky": sky, "LG_VanityTask": vanity},
    )
    gains, _ = solve_adaptive_lightmix(layers)
    assert "LG_VanityTask" in gains
    assert gains["LG_VanityTask"] == pytest.approx(1.0)


def test_multilayer_exr_write_and_load_roundtrip_preserves_cryptomatte_f32(tmp_path: Path) -> None:
    src = build_synthetic_studio_scene("S01_Daylit_Master_Suite", width=96, height=54)
    exr_path = tmp_path / "suite_layers.exr"
    write_multilayer_exr(src, exr_path)
    assert exr_path.is_file() and exr_path.stat().st_size > 1000

    loaded = load_multilayer_exr(exr_path)
    assert loaded.beauty.shape == src.beauty.shape
    assert set(loaded.lightgroups.keys()) == set(src.lightgroups.keys())
    assert np.allclose(loaded.beauty, src.beauty, atol=1e-5)
    assert loaded.ao is not None and np.allclose(loaded.ao, src.ao, atol=1e-5)
    assert loaded.diff_col is not None and np.allclose(loaded.diff_col, src.diff_col, atol=1e-5)
    assert loaded.crypto_manifest == src.crypto_manifest

    mask_src = extract_cryptomatte_mask(src.crypto_layers, src.crypto_manifest, ["Smoked_Walnut_Cabinetry"])
    mask_dst = extract_cryptomatte_mask(loaded.crypto_layers, loaded.crypto_manifest, ["Smoked_Walnut_Cabinetry"])
    assert mask_src is not None and mask_dst is not None
    assert float(mask_dst.mean()) > 0.05
    assert np.allclose(mask_dst, mask_src, atol=1e-6)


def test_g21_passes_valid_studio_exr_and_catches_16bit_cryptomatte_corruption(tmp_path: Path) -> None:
    layers = build_synthetic_studio_scene("S01_Daylit_Master_Suite", width=96, height=54)
    exr_path = tmp_path / "valid.exr"
    write_multilayer_exr(layers, exr_path)
    rep = lint_studio_exr(exr_path, strict=True)
    assert rep.passed
    assert rep.checks_run == ["G21_MULTIPASS_LIGHTMIX_INTEGRITY"]
    assert rep.summary["cryptomatte_matched_pct"] > 90.0

    # Simulate classic Blender 16-bit half-float EXR export bug truncating Cryptomatte IDs
    with np.errstate(over="ignore", invalid="ignore"):
        corrupted_crypto = layers.crypto_layers[0].astype(np.float16).astype(np.float32)
    bad_layers = StudioLayers(
        beauty=layers.beauty,
        lightgroups=layers.lightgroups,
        ao=layers.ao,
        diff_col=layers.diff_col,
        reflect=layers.reflect,
        trans=layers.trans,
        depth=layers.depth,
        crypto_layers=[corrupted_crypto],
        crypto_manifest=layers.crypto_manifest,
    )
    with pytest.raises(ArchLuxGateError) as exc:
        lint_studio_layers(bad_layers, strict=True)
    assert any("16-bit half-float" in v.message for v in exc.value.report.violations)


def test_g21_catches_energy_mismatch_degenerate_ao_whitewash_and_nan() -> None:
    layers = build_synthetic_studio_scene("S04_Travertine_Living_Loft", width=64, height=36)

    # 1. Missing/ungrouped energy mismatch (Beauty 3x bigger than sum of LightGroups)
    bad_energy = StudioLayers(
        beauty=layers.beauty * 3.0,
        lightgroups=layers.lightgroups,
        ao=np.ones_like(layers.ao),  # 2. Constant white AO (unplugged)
        diff_col=np.full_like(layers.diff_col, 0.94),  # 3. Whitewashed albedo (>0.85)
    )
    rep = lint_studio_layers(bad_energy, strict=False)
    assert not rep.passed
    targets = {v.target for v in rep.violations}
    assert any("LightGroupEnergy" in t for t in targets)
    assert any(":AO" in t for t in targets)
    assert any(":DiffCol" in t for t in targets)

    # 4. NaN pixel in Beauty
    nan_beauty = layers.beauty.copy()
    nan_beauty[0, 0, 0] = np.nan
    rep_nan = lint_studio_layers(StudioLayers(beauty=nan_beauty, lightgroups=layers.lightgroups), strict=False)
    assert not rep_nan.passed
    assert any(":Beauty" in v.target for v in rep_nan.violations)


def test_compose_studio_stack_ablation_reports_all_7_stages() -> None:
    layers = build_synthetic_studio_scene("S02_Deep_Dining_DryKitchen", width=160, height=90)
    ablation = compose_studio_stack_ablation(layers, StudioStackConfig())
    expected_keys = [
        "0_raw_beauty",
        "1_lightmix",
        "2_ao",
        "3_cryptomatte_wood",
        "4_reflect",
        "5_translucency",
        "6_atmospheric_depth",
    ]
    assert list(ablation.keys()) == expected_keys
    assert ablation["1_lightmix"]["srgb_score"] > ablation["0_raw_beauty"]["srgb_score"]
    assert ablation["6_atmospheric_depth"]["gate_violations"] == 0


def test_multi_scene_benchmark_4rooms_all_pass_and_improve(tmp_path: Path) -> None:
    rep = run_multi_scene_benchmark(width=256, height=144, include_ablation=False, out_dir=tmp_path)
    agg = rep["aggregate"]
    assert rep["scene_count"] == len(BENCHMARK_SCENE_SPECS) == 4
    assert agg["all_passed"] is True
    assert agg["g21_multipass_passed"] == "4/4"
    assert agg["gates_passed_after"] == "4/4"
    assert agg["violations_after"] == 0
    assert agg["violations_before"] >= 4
    assert agg["mean_score_delta"] > 15.0

    for scene in rep["scenes"]:
        assert scene["studio_telemetry"]["lightmix"]["room_archetype"] == scene["expected_archetype"]
        assert scene["after"]["gate_passed"] is True
        assert scene["after"]["albedo_g12_passed"] is True
        assert scene["score_delta"] > 10.0
        assert Path(scene["compare_png"]).is_file()

    md = format_benchmark_markdown(rep)
    assert "ArchLux Multi-Scene Studio Benchmark Report" in md
    assert "S02_Deep_Dining_DryKitchen" in md


def test_multi_scene_benchmark_real_exr_dir_and_cli_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    exr_dir = tmp_path / "exrs"
    s01 = build_synthetic_studio_scene("S01_Daylit_Master_Suite", width=256, height=144)
    s02 = build_synthetic_studio_scene("S02_Deep_Dining_DryKitchen", width=256, height=144)
    p1 = write_multilayer_exr(s01, exr_dir / "s01_master.exr")
    write_multilayer_exr(s02, exr_dir / "s02_dining.exr")

    # CLI: archlux lint-studio-exr
    rc_gate = cli_main(["lint-studio-exr", str(p1)])
    assert rc_gate == 0
    gate_payload = json.loads(capsys.readouterr().out)
    assert gate_payload["passed"] is True

    # CLI: archlux benchmark-studio --exr-dir
    out_json = tmp_path / "bench.json"
    out_md = tmp_path / "bench.md"
    rc_bench = cli_main(
        [
            "benchmark-studio",
            "--exr-dir",
            str(exr_dir),
            "--no-ablation",
            "--out-json",
            str(out_json),
            "--out-md",
            str(out_md),
        ]
    )
    assert rc_bench == 0
    agg = json.loads(capsys.readouterr().out)
    assert agg["all_passed"] is True
    assert agg["gates_passed_after"] == "2/2"
    assert out_json.is_file() and out_md.is_file()
