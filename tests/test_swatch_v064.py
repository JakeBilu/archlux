"""Tests for ArchLux v0.6.4 Single-Swatch PBR upgrades:
  * Phone-flash / showroom spotlight specular glare suppression
  * Fluted / ribbed timber slats profile (`fluted_wood_slats`) + G18 guard
  * Glossy glazed ceramic / zellige tile profile (`glazed_ceramic_tile`) + G18 guard
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from archlux.cli import main as cli_main
from archlux.lint_gate import ArchLuxGateError, lint_swatch_pbr_maps
from archlux.swatch_pbr import (
    MaterialProfile,
    generate_demo_swatch,
    resolve_profile,
    suppress_specular_flash_glare,
    synthesize_swatch_pbr,
)


def test_specular_flash_glare_suppression_recovers_walnut_and_leaves_clean_scan_untouched() -> None:
    clean = generate_demo_swatch(
        MaterialProfile.MATTE_WOOD_LAMINATE, size=256, seed=7, add_camera_vignette=False
    )
    # 1. Clean glare-free swatch passes through untouched
    out_clean, info_clean = suppress_specular_flash_glare(clean)
    assert info_clean["glare_area_pct"] == 0.0
    assert np.allclose(out_clean, clean, atol=1e-6)

    # 2. Inject realistic localized white showroom spotlight / phone-flash glare blob
    yy, xx = np.mgrid[0:256, 0:256].astype(np.float32) / 256.0
    glare_lobe = np.exp(-(((xx - 0.52) / 0.11) ** 2 + ((yy - 0.48) / 0.11) ** 2))
    flashed = np.clip(clean + 0.62 * glare_lobe[..., None], 0.0, 1.0).astype(np.float32)

    fixed, info_fix = suppress_specular_flash_glare(flashed)
    assert info_fix["glare_area_pct"] > 1.5
    assert info_fix["glare_peak_reduction"] > 0.12

    # Glare center error vs ground truth drops dramatically
    center = (slice(105, 145), slice(115, 155))
    err_before = float(np.mean((flashed[center] - clean[center]) ** 2))
    err_after = float(np.mean((fixed[center] - clean[center]) ** 2))
    assert err_after < err_before * 0.45

    # Full synthesis with remove_glare=True passes G18 and reports glare telemetry
    res = synthesize_swatch_pbr(flashed, profile=MaterialProfile.MATTE_WOOD_LAMINATE, remove_glare=True)
    assert res.metrics["glare_suppression"]["glare_area_pct"] > 1.5
    rep = lint_swatch_pbr_maps(res, strict=True)
    assert rep.passed


def test_fluted_wood_slats_preserves_rib_relief_and_g18_blocks_flat_fluted() -> None:
    assert resolve_profile("fluted") == MaterialProfile.FLUTED_WOOD_SLATS
    assert resolve_profile("ribbed-wood") == MaterialProfile.FLUTED_WOOD_SLATS

    swatch = generate_demo_swatch(MaterialProfile.FLUTED_WOOD_SLATS, size=256, seed=19)
    res = synthesize_swatch_pbr(swatch, profile=MaterialProfile.FLUTED_WOOD_SLATS, make_seamless=True)
    assert float(np.std(res.height)) >= 0.10
    assert float(np.min(res.ao)) <= 0.70
    rep = lint_swatch_pbr_maps(res, strict=True)
    assert rep.passed

    # G18 must reject a flat-blurred fluted panel with lost rib relief & flat AO
    bad = res.to_map_dict()
    bad["height"] = np.full_like(res.height, 0.50)
    bad["ao"] = np.ones_like(res.ao)
    with pytest.raises(ArchLuxGateError) as exc:
        lint_swatch_pbr_maps(bad, profile=MaterialProfile.FLUTED_WOOD_SLATS, strict=True)
    assert any("FlutedWood:RibRelief" in v.target for v in exc.value.report.violations)


def test_glazed_ceramic_tile_separates_glossy_face_from_matte_grout_and_g18_blocks_chalk() -> None:
    assert resolve_profile("zellige") == MaterialProfile.GLAZED_CERAMIC_TILE
    assert resolve_profile("glossy-tile") == MaterialProfile.GLAZED_CERAMIC_TILE

    swatch = generate_demo_swatch(MaterialProfile.GLAZED_CERAMIC_TILE, size=256, seed=29)
    res = synthesize_swatch_pbr(swatch, profile=MaterialProfile.GLAZED_CERAMIC_TILE, make_seamless=True)
    # Glossy glazed tile faces stay low roughness while recessed mortar grout jumps high
    assert float(np.percentile(res.roughness, 10)) <= 0.18
    assert float(np.percentile(res.roughness, 98)) >= 0.45
    assert float(np.min(res.ao)) < 0.85
    rep = lint_swatch_pbr_maps(res, strict=True)
    assert rep.passed

    # G18 must reject chalky matte-washed ceramic tiles
    bad = res.to_map_dict()
    bad["roughness"] = np.full_like(res.roughness, 0.65)
    with pytest.raises(ArchLuxGateError) as exc:
        lint_swatch_pbr_maps(bad, profile=MaterialProfile.GLAZED_CERAMIC_TILE, strict=True)
    assert any("GlazedCeramic:GlossyFace" in v.target for v in exc.value.report.violations)


def test_cli_swatch_to_pbr_new_profiles_and_glare_flag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    swatch = generate_demo_swatch(MaterialProfile.FLUTED_WOOD_SLATS, size=192, seed=55)
    src = tmp_path / "fluted_oak.png"
    Image.fromarray(np.clip(np.rint(swatch * 255.0), 0, 255).astype(np.uint8), mode="RGB").save(src)

    out_dir = tmp_path / "fluted_pbr"
    rc = cli_main(
        [
            "swatch-to-pbr",
            str(src),
            "--profile",
            "fluted_wood_slats",
            "--make-seamless",
            "--out-dir",
            str(out_dir),
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["profile"] == "fluted_wood_slats"
    assert payload["gate_g18"]["passed"] is True
    assert "glare_suppression" in payload
    assert (out_dir / "apply_blender_material.py").is_file()
