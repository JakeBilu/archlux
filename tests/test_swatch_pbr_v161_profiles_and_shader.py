"""Tests for 8-profile Single-Swatch PBR synthesis (lime_plaster_microcement &
terrazzo_pebble_aggregate), hardened G18 checks, and WebGL2 Anisotropic GGX +
IEC 61966-2-1 sRGB + Multi-Scattering energy compensation in docs/swatch_lab.html.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from archlux.cli import main as cli_main
from archlux.lint_gate import ArchLuxGateError, lint_swatch_pbr_maps
from archlux.swatch_pbr import (
    MaterialProfile,
    _height_to_normal_gl,
    _luma,
    generate_demo_swatch,
    list_material_profiles,
    resolve_profile,
    synthesize_swatch_pbr,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_lime_plaster_microcement_profile_passes_g18_and_blocks_glossy_or_gravel_bumps() -> None:
    assert resolve_profile("plaster") == MaterialProfile.LIME_PLASTER_MICROCEMENT
    assert resolve_profile("microcement") == MaterialProfile.LIME_PLASTER_MICROCEMENT
    assert resolve_profile("limewash") == MaterialProfile.LIME_PLASTER_MICROCEMENT

    swatch = generate_demo_swatch(MaterialProfile.LIME_PLASTER_MICROCEMENT, size=256, seed=71)
    res = synthesize_swatch_pbr(swatch, profile=MaterialProfile.LIME_PLASTER_MICROCEMENT, make_seamless=True)

    assert float(np.percentile(res.roughness, 10)) >= 0.70
    assert res.metrics["normal_flatness_pct"] >= 85.0
    assert lint_swatch_pbr_maps(res, strict=True).passed is True

    # G18 must reject glossy plastic plaster
    glossy = res.to_map_dict()
    glossy["roughness"] = np.full_like(res.roughness, 0.35)
    with pytest.raises(ArchLuxGateError) as exc_g:
        lint_swatch_pbr_maps(glossy, profile=MaterialProfile.LIME_PLASTER_MICROCEMENT, strict=True)
    assert any("LimePlaster:MineralMatte" in v.target for v in exc_g.value.report.violations)

    # G18 must reject noisy gravel-like bumps on smooth microcement
    rng = np.random.default_rng(7)
    noisy_h = rng.uniform(0.0, 1.0, res.height.shape).astype(np.float32)
    noisy_nxyz, noisy_ngl = _height_to_normal_gl(noisy_h, strength=8.0, periodic=True)
    gravel = res.to_map_dict()
    gravel["normal_xyz"] = noisy_nxyz
    gravel["normal_gl"] = noisy_ngl
    with pytest.raises(ArchLuxGateError) as exc_n:
        lint_swatch_pbr_maps(gravel, profile=MaterialProfile.LIME_PLASTER_MICROCEMENT, strict=True)
    assert any("LimePlaster:MineralMatte" in v.target for v in exc_n.value.report.violations)


def test_terrazzo_pebble_aggregate_suppresses_chip_pits_separates_roughness_and_blocks_bad_maps() -> None:
    assert resolve_profile("terrazzo") == MaterialProfile.TERRAZZO_PEBBLE_AGGREGATE
    assert resolve_profile("aggregate") == MaterialProfile.TERRAZZO_PEBBLE_AGGREGATE

    swatch = generate_demo_swatch(MaterialProfile.TERRAZZO_PEBBLE_AGGREGATE, size=256, seed=83)
    res = synthesize_swatch_pbr(swatch, profile=MaterialProfile.TERRAZZO_PEBBLE_AGGREGATE, make_seamless=True)

    # Co-planar honed chips + distinct chip vs cement binder roughness spread
    assert res.metrics["normal_flatness_pct"] >= 88.0
    r_spread = float(np.percentile(res.roughness, 90) - np.percentile(res.roughness, 10))
    assert r_spread >= 0.20
    assert lint_swatch_pbr_maps(res, strict=True).passed is True

    # G18 must reject flat uniform roughness terrazzo (lost chip/matrix contrast)
    flat_r = res.to_map_dict()
    flat_r["roughness"] = np.full_like(res.roughness, 0.50)
    with pytest.raises(ArchLuxGateError) as exc_r:
        lint_swatch_pbr_maps(flat_r, profile=MaterialProfile.TERRAZZO_PEBBLE_AGGREGATE, strict=True)
    assert any("Terrazzo:ChipFlatnessAndDualRoughness" in v.target for v in exc_r.value.report.violations)

    # G18 must reject naive Luma -> Sobel carved chip craters
    naive_nxyz, naive_ngl = _height_to_normal_gl(_luma(res.albedo), strength=9.0, periodic=True)
    carved = res.to_map_dict()
    carved["normal_xyz"] = naive_nxyz
    carved["normal_gl"] = naive_ngl
    with pytest.raises(ArchLuxGateError) as exc_c:
        lint_swatch_pbr_maps(carved, profile=MaterialProfile.TERRAZZO_PEBBLE_AGGREGATE, strict=True)
    assert any("Terrazzo:ChipFlatnessAndDualRoughness" in v.target for v in exc_c.value.report.violations)


def test_cli_swatch_to_pbr_supports_plaster_and_terrazzo_profiles(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert len(list_material_profiles()) == 8
    for prof in (MaterialProfile.LIME_PLASTER_MICROCEMENT, MaterialProfile.TERRAZZO_PEBBLE_AGGREGATE):
        sw = generate_demo_swatch(prof, size=192, seed=91)
        src = tmp_path / f"{prof.value}.png"
        Image.fromarray(np.clip(np.rint(sw * 255.0), 0, 255).astype(np.uint8), mode="RGB").save(src)
        out_dir = tmp_path / f"out_{prof.value}"
        rc = cli_main(
            [
                "swatch-to-pbr",
                str(src),
                "--profile",
                prof.value,
                "--make-seamless",
                "--out-dir",
                str(out_dir),
            ]
        )
        assert rc == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["profile"] == prof.value
        assert payload["gate_g18"]["passed"] is True
        assert (out_dir / "albedo.png").is_file() and (out_dir / "normal_gl.png").is_file()


def test_swatch_lab_webgl2_anisotropic_ggx_multiscatter_and_8_profiles_valid_js() -> None:
    lab = REPO_ROOT / "docs" / "swatch_lab.html"
    txt = lab.read_text(encoding="utf-8")
    assert "<script src=" not in txt
    for token in (
        "D_GGX_Aniso",
        "uniform float uAniso",
        "0.04045",
        "energyComp",
        "lime_plaster_microcement",
        "terrazzo_pebble_aggregate",
        'data-prof="lime_plaster_microcement"',
        'data-prof="terrazzo_pebble_aggregate"',
    ):
        assert token in txt, f"Missing WebGL2 shader / profile token: {token}"

    scripts = re.findall(r"<script>([\s\S]*?)</script>", txt)
    assert len(scripts) == 1
    try:
        res = subprocess.run(["node", "--check", "-"], input=scripts[0], text=True, capture_output=True)
    except FileNotFoundError:
        pytest.skip("node not installed")
    assert res.returncode == 0, res.stderr
