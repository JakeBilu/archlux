"""Unit, physics-gate (G18), CLI, and zero-CDN Swatch Lab tests for ArchLux Swatch-to-PBR."""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from archlux import cli
from archlux.lint_gate import (
    ArchLuxGateError,
    lint_swatch_pbr_dir,
    lint_swatch_pbr_maps,
)
from archlux.swatch_pbr import (
    MaterialProfile,
    _height_to_normal_gl,
    _luma,
    build_blender_material_recipe,
    gaussian_blur,
    generate_demo_swatch,
    list_material_profiles,
    render_blender_material_script,
    swatch_file_to_pbr,
    synthesize_swatch_pbr,
)


@pytest.mark.parametrize("profile", list(MaterialProfile))
@pytest.mark.parametrize("seamless", [False, True])
def test_all_four_profiles_pass_g18_and_energy_conservation(
    profile: MaterialProfile,
    seamless: bool,
) -> None:
    swatch = generate_demo_swatch(profile, size=256, seed=42, add_camera_vignette=True)
    res = synthesize_swatch_pbr(swatch, profile=profile, make_seamless=seamless)

    assert res.albedo.shape == (256, 256, 3)
    assert res.normal_xyz.shape == (256, 256, 3)
    assert res.normal_gl.shape == (256, 256, 3)
    assert res.roughness.shape == (256, 256)
    assert res.metallic.shape == (256, 256)
    assert res.ao.shape == (256, 256)
    assert res.height.shape == (256, 256)

    # Energy conservation & exact unit normals
    assert res.metrics["albedo_mean"] <= 0.76
    assert res.metrics["albedo_p99"] <= 0.82
    assert res.metrics["normal_unit_error_max"] < 1e-3

    rep = lint_swatch_pbr_maps(res, strict=True)
    assert rep.passed is True
    assert rep.violations == []
    assert "G18_SWATCH_PBR_ENERGY_AND_FLATNESS" in rep.checks_run


def test_overexposed_white_swatch_clamped_to_physical_albedo_ceiling() -> None:
    # Simulate blown-out bright studio photo (sRGB ~0.97)
    rng = np.random.default_rng(7)
    blown = np.clip(0.95 + 0.04 * rng.standard_normal((192, 192, 3)), 0.0, 1.0).astype(np.float32)
    res = synthesize_swatch_pbr(blown, profile=MaterialProfile.HONED_STONE_PORCELAIN, make_seamless=True)

    assert res.metrics["albedo_p99"] <= 0.82
    assert res.metrics["albedo_mean"] <= 0.76
    rep = lint_swatch_pbr_maps(res, strict=True)
    assert rep.passed is True


def test_matte_wood_preserves_macro_cathedral_contrast_without_knot_crater() -> None:
    # Clean walnut vs heavily vignetted phone-photo walnut
    clean_wood = generate_demo_swatch(
        MaterialProfile.MATTE_WOOD_LAMINATE, size=256, seed=11, add_camera_vignette=False
    )
    vignetted_wood = generate_demo_swatch(
        MaterialProfile.MATTE_WOOD_LAMINATE, size=256, seed=11, add_camera_vignette=True
    )
    res = synthesize_swatch_pbr(vignetted_wood, profile=MaterialProfile.MATTE_WOOD_LAMINATE, make_seamless=False)

    # Macro cathedral wood grain contrast must NOT be washed out by homomorphic lighting flattening
    clean_macro_std = float(np.std(gaussian_blur(_luma(clean_wood), 3.0)))
    out_macro_std = float(np.std(gaussian_blur(_luma(res.albedo), 3.0)))
    assert out_macro_std >= 0.75 * clean_macro_std

    # Open pores must raise roughness relative to smooth earlywood ridges (nonzero variation)
    assert res.metrics["roughness_max"] - res.metrics["roughness_min"] >= 0.15
    assert 0.30 <= res.metrics["roughness_min"] <= 0.50
    assert 0.55 <= res.metrics["roughness_max"] <= 0.80

    # Dark knot center around (0.62*256, 0.44*256) must NOT become a giant deep crater
    knot_patch = res.height[98:128, 144:174]
    surround_patch = res.height[20:60, 20:60]
    assert abs(float(np.mean(knot_patch)) - float(np.mean(surround_patch))) < 0.08


def test_honed_stone_suppresses_dark_vein_pits_and_g18_blocks_naive_sobel() -> None:
    stone = generate_demo_swatch(
        MaterialProfile.HONED_STONE_PORCELAIN, size=256, seed=99, add_camera_vignette=True
    )
    res = synthesize_swatch_pbr(stone, profile=MaterialProfile.HONED_STONE_PORCELAIN, make_seamless=True)

    # Physics-banded honed stone: planar >= 92%, zero dark-vein canyons, roughness in [0.18, 0.42]
    assert res.metrics["normal_flatness_pct"] >= 92.0
    assert res.metrics["vein_height_drop"] <= 0.06
    assert res.metrics["vein_edge_nz_mean"] >= 0.985
    assert res.metrics["roughness_min"] >= 0.18
    assert res.metrics["roughness_max"] <= 0.42
    assert lint_swatch_pbr_maps(res, strict=True).passed is True

    # Contrast against naive Luma = Height -> Sobel normal map (must be BLOCKED by G18!)
    naive_height = _luma(res.albedo)
    naive_nxyz, naive_ngl = _height_to_normal_gl(naive_height, strength=6.0, periodic=True)
    bad_maps = {
        "albedo": res.albedo,
        "normal_xyz": naive_nxyz,
        "normal_gl": naive_ngl,
        "roughness": res.roughness,
        "metallic": res.metallic,
        "ao": res.ao,
        "height": naive_height,
    }
    with pytest.raises(ArchLuxGateError) as exc:
        lint_swatch_pbr_maps(bad_maps, profile=MaterialProfile.HONED_STONE_PORCELAIN, strict=True)
    targets = {v.target for v in exc.value.report.violations}
    assert "HonedStone:VeinSuppression" in targets or "HonedStone:Flatness" in targets


def test_woven_fabric_g11_matte_and_brushed_metal_anisotropy() -> None:
    fabric = generate_demo_swatch(MaterialProfile.WOVEN_FABRIC_BOUCLE, size=256, seed=21)
    res_fab = synthesize_swatch_pbr(fabric, profile=MaterialProfile.WOVEN_FABRIC_BOUCLE, make_seamless=True)
    assert res_fab.metrics["roughness_min"] >= 0.85
    assert res_fab.metrics["roughness_max"] <= 0.98
    assert res_fab.metrics["ao_min"] <= 0.72  # real deep inter-yarn cavity AO

    # Glossy fabric violation must be blocked by G18
    bad_fab = res_fab.to_map_dict()
    bad_fab["roughness"] = np.full_like(res_fab.roughness, 0.35)
    with pytest.raises(ArchLuxGateError) as exc_fab:
        lint_swatch_pbr_maps(bad_fab, profile=MaterialProfile.WOVEN_FABRIC_BOUCLE, strict=True)
    assert any(v.target == "WovenFabric:RoughnessG11" for v in exc_fab.value.report.violations)

    # Brushed metal must show high metallic conductance and directional anisotropy
    metal = generate_demo_swatch(MaterialProfile.BRUSHED_METAL_ANODIZED, size=256, seed=31)
    res_met = synthesize_swatch_pbr(metal, profile=MaterialProfile.BRUSHED_METAL_ANODIZED, make_seamless=True)
    assert res_met.metrics["metallic_mean"] >= 0.88
    # Horizontal brushed striae -> vertical gradient energy (ny) dominates horizontal (nx)
    rms_nx = float(np.sqrt(np.mean(res_met.normal_xyz[..., 0] ** 2)))
    rms_ny = float(np.sqrt(np.mean(res_met.normal_xyz[..., 1] ** 2)))
    assert rms_ny > 1.8 * rms_nx

    # Non-conductive metal map must be blocked by G18
    bad_met = res_met.to_map_dict()
    bad_met["metallic"] = np.full_like(res_met.metallic, 0.25)
    with pytest.raises(ArchLuxGateError) as exc_met:
        lint_swatch_pbr_maps(bad_met, profile=MaterialProfile.BRUSHED_METAL_ANODIZED, strict=True)
    assert any(v.target == "BrushedMetal:Metallic" for v in exc_met.value.report.violations)


def test_g18_blocks_uncalibrated_albedo_unnormalized_normal_and_broken_seam() -> None:
    wood = generate_demo_swatch(MaterialProfile.MATTE_WOOD_LAMINATE, size=192, seed=5)
    res = synthesize_swatch_pbr(wood, profile=MaterialProfile.MATTE_WOOD_LAMINATE, make_seamless=True)

    # 1. Albedo violation (mean > 0.76, p99 > 0.82)
    bad_alb = res.to_map_dict()
    bad_alb["albedo"] = np.full_like(res.albedo, 0.92)
    with pytest.raises(ArchLuxGateError) as exc1:
        lint_swatch_pbr_maps(bad_alb, profile=MaterialProfile.MATTE_WOOD_LAMINATE, strict=True)
    assert any(v.target.startswith("Albedo:") for v in exc1.value.report.violations)

    # 2. Normal non-unit vector violation (error >> 1e-3)
    bad_nrm = res.to_map_dict()
    bad_nrm["normal_xyz"] = res.normal_xyz * 0.82
    with pytest.raises(ArchLuxGateError) as exc2:
        lint_swatch_pbr_maps(bad_nrm, profile=MaterialProfile.MATTE_WOOD_LAMINATE, strict=True)
    assert any(v.target.startswith("NormalGL:") for v in exc2.value.report.violations)

    # 3. Seamless boundary jump violation on an un-tiled asymmetric gradient
    bad_seam = res.to_map_dict()
    grad_x = np.linspace(0.15, 0.72, 192, dtype=np.float32)[None, :, None]
    bad_seam["albedo"] = np.broadcast_to(grad_x, (192, 192, 3)).copy()
    with pytest.raises(ArchLuxGateError) as exc3:
        lint_swatch_pbr_maps(
            bad_seam,
            profile=MaterialProfile.MATTE_WOOD_LAMINATE,
            require_seamless=True,
            strict=True,
        )
    assert any(v.target == "SeamlessBoundary:albedo" for v in exc3.value.report.violations)


def test_cli_swatch_to_pbr_end_to_end_and_blender_recipe(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    swatch = generate_demo_swatch(MaterialProfile.HONED_STONE_PORCELAIN, size=256, seed=77)
    jpg_path = tmp_path / "calacatta_sample.jpg"
    Image.fromarray(np.clip(np.rint(swatch * 255.0), 0, 255).astype(np.uint8), mode="RGB").save(
        jpg_path, format="JPEG", quality=92
    )
    out_dir = tmp_path / "pbr_out"

    rc = cli.main(
        [
            "swatch-to-pbr",
            str(jpg_path),
            "--profile",
            "honed_stone_porcelain",
            "--make-seamless",
            "--out-dir",
            str(out_dir),
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["profile"] == "honed_stone_porcelain"
    assert payload["seamless"] is True
    assert payload["gate_g18"]["passed"] is True

    expected_files = [
        "albedo.png",
        "normal_gl.png",
        "roughness.png",
        "metallic.png",
        "ao.png",
        "height.png",
        "blender_material.json",
        "apply_blender_material.py",
    ]
    for fname in expected_files:
        p = out_dir / fname
        assert p.is_file() and p.stat().st_size > 100

    # Reload PNG pack from disk and pass G18 strict audit
    disk_rep = lint_swatch_pbr_dir(
        out_dir,
        profile="honed_stone_porcelain",
        require_seamless=True,
        strict=True,
    )
    assert disk_rep.passed is True

    # Validate Blender JSON recipe & compile generated Python bpy snippet
    recipe = json.loads((out_dir / "blender_material.json").read_text(encoding="utf-8"))
    assert recipe["textures"]["albedo"]["colorspace"] == "sRGB"
    assert recipe["textures"]["normal_gl"]["colorspace"] == "Non-Color"
    py_src = (out_dir / "apply_blender_material.py").read_text(encoding="utf-8")
    compile(py_src, str(out_dir / "apply_blender_material.py"), "exec")
    assert "ShaderNodeBsdfPrincipled" in py_src
    assert "ShaderNodeNormalMap" in py_src
    assert len(list_material_profiles()) == 4


def test_swatch_lab_html_is_zero_cdn_webgl2_and_clean_room() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    html_path = repo_root / "docs" / "swatch_lab.html"
    assert html_path.is_file()
    raw = html_path.read_text(encoding="utf-8")

    # Zero external CDN script or stylesheet dependencies
    assert not re.search(r"<script[^>]+src=['\"]https?://", raw, re.I)
    assert not re.search(r"<link[^>]+href=['\"]https?://", raw, re.I)

    # Required WebGL2 + architectural darkroom capabilities
    for token in (
        "#version 300 es",
        "matte_wood_laminate",
        "honed_stone_porcelain",
        "woven_fabric_boucle",
        "brushed_metal_anodized",
        "Plank",
        "Beveled Tile",
        "Draped Cloth",
        "3000K",
        "4000K",
        "6500K",
        "Final PBR",
        "Albedo",
        "Normal",
        "Roughness",
        "AO",
        "G18",
    ):
        assert token in raw, f"Missing expected Swatch Lab token: {token}"

    # Clean-room guarantee: zero external CDN domains or local filesystem paths
    assert not re.search(r"https?://(?:cdn|unpkg|jsdelivr|cdnjs|fonts\.googleapis)", raw, re.I)
    assert not re.search(r"/home/[a-z0-9_-]+/", raw, re.I)
    for forbidden in ("CONFIDENTIAL", "INTERNAL_ONLY", "CLIENT_SECRET"):
        assert forbidden.lower() not in raw.lower()
