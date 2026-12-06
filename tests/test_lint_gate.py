"""Unit tests for ArchLux deterministic physical hard-gate (`lint_gate.py`)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from archlux.cli import main as cli_main
from archlux.lint_gate import (
    ArchLuxGateError,
    lint_image_file,
    lint_scene_snapshot,
    lint_srgb_array,
)


def _compliant_scene_snapshot() -> dict:
    return {
        "fabric_objects": [
            {
                "name": "Master_BedS_Linen",
                "verts": 513000,
                "material_slots": [
                    {"material": "Hotel_White_Pillow", "image_texture_count": 3},
                    {"material": "Hotel_White_Sheet", "image_texture_count": 3},
                ],
            }
        ],
        "world_backgrounds": [
            {"name": "ArchLux_Sky_DiffuseBG", "color": [0.96, 0.98, 1.0], "strength": 14.0}
        ],
        "sheer_materials": [
            {
                "name": "Sheer_Curtain",
                "color_nodes": [
                    {"node": "Translucent", "type": "BSDF_TRANSLUCENT", "color": [0.98, 0.99, 1.0]},
                    {"node": "Transparent", "type": "BSDF_TRANSPARENT", "color": [0.96, 0.98, 1.0]},
                ],
            }
        ],
        "sun_lights": [
            {"name": "L_Daylight_Sun", "type": "SUN", "energy": 11.0, "color": [1.0, 0.90, 0.76], "hide_render": False}
        ],
        "lights": [
            {"name": "L_1F_Master_SouthWin", "type": "AREA", "energy": 10.0, "is_portal": True, "hide_render": False},
            {"name": "L_1F_Master_CoveCeiling", "type": "POINT", "energy": 0.0, "is_portal": False, "hide_render": True},
            {"name": "L_Bed_HB_LED_E", "type": "AREA", "energy": 16.0, "color": [1.0, 0.85, 0.66], "is_portal": False, "hide_render": False},
        ],
        "throw_materials": [
            {
                "name": "Demo_Bed_MochaTaupeCashmere",
                "roughness_min": 0.91,
                "specular_ior_level": 0.05,
                "normal_strength": 0.90,
                "bump_strength": 0.32,
            }
        ],
        "render_config": {"engine": "CYCLES", "cycles_beauty_denoising": False},
        "compositor": {
            "active": True,
            "node_group": "ArchLux_Multipass_Denoiser",
            "denoise_nodes": 3,
            "diffuse_color_pass_enabled": True,
            "denoising_store_passes": True,
        },
    }


def test_compliant_scene_passes_all_gates() -> None:
    rep = lint_scene_snapshot(_compliant_scene_snapshot(), strict=True)
    assert rep.passed is True
    assert rep.violations == []


def test_g1_blocks_stripped_highpoly_fabric_pbr() -> None:
    snap = _compliant_scene_snapshot()
    snap["fabric_objects"][0]["material_slots"][0]["image_texture_count"] = 0
    with pytest.raises(ArchLuxGateError) as exc_info:
        lint_scene_snapshot(snap, strict=True)
    assert any(v.code == "G1_FABRIC_PBR_PRESERVED" for v in exc_info.value.report.violations)


def test_g2_blocks_yellow_soup_sky_sheer_and_orange_sun() -> None:
    snap = _compliant_scene_snapshot()
    snap["world_backgrounds"][0]["color"] = [1.0, 0.92, 0.78]
    snap["sheer_materials"][0]["color_nodes"][0]["color"] = [0.96, 0.90, 0.80]
    snap["sun_lights"][0]["color"] = [1.0, 0.82, 0.58]
    with pytest.raises(ArchLuxGateError) as exc_info:
        lint_scene_snapshot(snap, strict=True)
    g2_hits = [v for v in exc_info.value.report.violations if v.code == "G2_NO_YELLOW_SOUP_DAYLIGHT"]
    assert len(g2_hits) == 3


def test_g3_blocks_missing_portal_and_fake_fill_lights() -> None:
    snap = _compliant_scene_snapshot()
    snap["lights"] = [
        {"name": "L_1F_Master_SouthWin", "type": "AREA", "energy": 54.0, "is_portal": False, "hide_render": False},
        {"name": "L_1F_Master_CoveCeiling", "type": "POINT", "energy": 12.0, "is_portal": False, "hide_render": False},
    ]
    with pytest.raises(ArchLuxGateError) as exc_info:
        lint_scene_snapshot(snap, strict=True)
    g3_hits = [v for v in exc_info.value.report.violations if v.code == "G3_SKYLIGHT_PORTAL_AND_NO_FAKE_FILL"]
    assert len(g3_hits) == 3  # missing portal + fake window lamp + fake ceiling fill


def test_g4_blocks_beauty_pass_oidn_and_missing_multipass() -> None:
    snap = _compliant_scene_snapshot()
    snap["render_config"]["cycles_beauty_denoising"] = True
    snap["compositor"]["active"] = False
    snap["compositor"]["denoise_nodes"] = 0
    with pytest.raises(ArchLuxGateError) as exc_info:
        lint_scene_snapshot(snap, strict=True)
    g4_hits = [v for v in exc_info.value.report.violations if v.code == "G4_MULTIPASS_DENOISE_ONLY"]
    assert len(g4_hits) >= 2


def test_post_render_gates_g5_to_g8_block_degraded_and_pass_editorial(tmp_path: Path) -> None:
    h, w = 160, 240
    rng = np.random.default_rng(12)
    # Build compliant crisp architectural frame
    good = np.full((h, w, 3), 0.54, dtype=np.float32)
    good[:45, :, :] = [0.78, 0.79, 0.80]
    # Crisp wood/fabric texture across midtones
    grain = rng.normal(0.0, 0.045, size=(60, w, 1)).astype(np.float32)
    good[45:105, :, :] = np.clip(np.array([0.52, 0.40, 0.30], dtype=np.float32) + grain, 0.0, 1.0)
    # Luminous daytime window sheer reaching 0.99
    good[15:110, 175:230, :] = [0.99, 0.993, 0.996]
    # Deep grounded under-bed contact shadow
    shade = 0.024 + 0.030 * np.linspace(0.0, 1.0, 105, dtype=np.float32)[None, :, None]  # realistic penumbra gradient
    shade = shade + rng.normal(0.0, 0.006, size=(23, 105, 1)).astype(np.float32)
    good[125:148, 25:130, :] = np.clip(shade, 0.0, 1.0) * np.array([1.0, 1.04, 1.18], dtype=np.float32)

    rep_good = lint_srgb_array(good, label="good.png", strict=True)
    assert rep_good.passed is True

    # Build yellow-soup, grey-window, waxy-blurred, flat-shadow frame (violates G5, G6, G7, G8!)
    bad = np.full((h, w, 3), [0.58, 0.46, 0.30], dtype=np.float32)
    bad[15:110, 175:230, :] = [0.82, 0.72, 0.56]  # dim yellow-grey window
    bad[125:148, 25:130, :] = [0.28, 0.22, 0.14]  # floating washed-out shadow
    # Apply gentle wax-smear blur simulating aggressive beauty-pass OIDN
    for _ in range(4):
        p = np.pad(bad, ((1, 1), (1, 1), (0, 0)), mode="edge")
        bad = (
            p[:-2, :-2] + p[:-2, 1:-1] + p[:-2, 2:]
            + p[1:-1, :-2] + p[1:-1, 1:-1] + p[1:-1, 2:]
            + p[2:, :-2] + p[2:, 1:-1] + p[2:, 2:]
        ) / 9.0

    with pytest.raises(ArchLuxGateError) as exc_info:
        lint_srgb_array(bad, label="bad.png", strict=True)
    codes = {v.code for v in exc_info.value.report.violations}
    assert {
        "G5_DAYTIME_HIGHLIGHT_NOT_GREY_CAPPED",
        "G6_NO_GLOBAL_YELLOW_WASH",
        "G7_GROUNDED_CONTACT_SHADOWS",
        "G8_TEXTURE_NOT_WAX_SMEARED",
    }.issubset(codes)

    # Verify CLI exit codes: 0 on compliant image, 1 on degraded image
    p_good = tmp_path / "good.png"
    p_bad = tmp_path / "bad.png"
    Image.fromarray((good * 255).astype(np.uint8)).save(p_good)
    Image.fromarray((bad * 255).astype(np.uint8)).save(p_bad)
    assert cli_main(["lint-image", str(p_good)]) == 0
    assert cli_main(["lint-image", str(p_bad)]) == 1
    assert lint_image_file(p_good, strict=False).passed is True


def test_g9_g10_g11_block_coral_led_flat_sheer_and_satin_throw() -> None:
    """v0.2.0 hard gates G9, G10, G11 must deterministically catch all three v0.1 regressions."""
    # Pre-render G9a (saturated coral LED) & G11 (glossy smooth leather-like throw)
    snap = _compliant_scene_snapshot()
    snap["lights"][2]["color"] = [1.0, 0.45, 0.14]  # over-saturated coral-orange LED
    snap["throw_materials"][0]["specular_ior_level"] = 0.25
    snap["throw_materials"][0]["roughness_min"] = 0.78
    snap["throw_materials"][0]["normal_strength"] = 0.20
    snap["throw_materials"][0]["bump_strength"] = 0.05
    with pytest.raises(ArchLuxGateError) as exc_scene:
        lint_scene_snapshot(snap, strict=True)
    scodes = {v.code for v in exc_scene.value.report.violations}
    assert "G9_WARM_LED_CHAMPAGNE_CHROMA" in scodes
    assert "G11_THROW_TEXTILE_MATTE_MICRO_RELIEF" in scodes

    # Post-render G9b (coral-salmon wall wash) & G10 (dead-flat 1.000 white sheer core)
    h, w = 160, 240
    rng = np.random.default_rng(99)
    frame = np.full((h, w, 3), 0.52, dtype=np.float32)
    frame[:40, :, :] = [0.78, 0.79, 0.80]
    grain = rng.normal(0.0, 0.04, size=(60, w, 1)).astype(np.float32)
    frame[40:100, :, :] = np.clip(np.array([0.52, 0.44, 0.38], dtype=np.float32) + grain, 0.0, 1.0)
    frame[125:150, 20:115, :] = [0.025, 0.026, 0.030]
    # Inject hyper-saturated coral/salmon LED band (violates G9b)
    frame[42:62, 10:150, :] = [0.92, 0.50, 0.34]
    # Inject dead-flat 1.000 white window block covering >8% of frame (violates G10)
    frame[15:115, 165:225, :] = [1.0, 1.0, 1.0]

    with pytest.raises(ArchLuxGateError) as exc_img:
        lint_srgb_array(frame, label="v01_regression.png", strict=True)
    icodes = {v.code for v in exc_img.value.report.violations}
    assert "G9_WARM_LED_CHAMPAGNE_CHROMA" in icodes
    assert "G10_SHEER_CORE_FOLD_MODULATION" in icodes


# --------------------------------------------------------------------------- v0.3.1: G12 shadow black-crush
def _textured_dark_wood(h: int = 360, w: int = 640, base: float = 0.10, amp: float = 0.045) -> np.ndarray:
    """Synthetic dark-walnut slat bar: vertical grain + slat relief (base sRGB ~0.10)."""
    x = np.arange(w, dtype=np.float32)[None, :]
    slat = 0.5 + 0.5 * np.sin(2.0 * np.pi * x / 16.0)
    grain = 0.5 + 0.5 * np.sin(2.0 * np.pi * x / 3.7 + 0.01 * np.arange(h, dtype=np.float32)[:, None])
    lum = base + amp * (0.6 * slat + 0.4 * grain)
    return np.repeat(lum[:, :, None], 3, axis=2).astype(np.float32)


def _frame_with_dark_block(dark_block: np.ndarray) -> np.ndarray:
    h, w = 720, 1280
    img = np.full((h, w, 3), 0.52, dtype=np.float32)
    rng = np.random.default_rng(3)
    img += rng.normal(0.0, 0.02, size=img.shape).astype(np.float32)
    # bright window + contact shadow rows so G5/G7 stay out of the way of the G12 assertion
    img[40:200, 900:1200] = 0.985
    img[600:720, :, :] *= 0.45
    bh, bw = dark_block.shape[:2]
    img[200 : 200 + bh, 100 : 100 + bw] = dark_block
    return np.clip(img, 0.0, 1.0)


def test_g12_blocks_black_crushed_dark_cabinetry() -> None:
    crushed = np.zeros((360, 640, 3), dtype=np.float32)  # dark timber collapsed to RGB(0,0,0) ink
    rep = lint_srgb_array(_frame_with_dark_block(crushed), strict=False)
    codes = {v.code for v in rep.violations}
    assert "G12_NO_SHADOW_BLACK_CRUSH" in codes
    assert not rep.passed


def test_g12_passes_when_dark_walnut_keeps_grain() -> None:
    rep = lint_srgb_array(_frame_with_dark_block(_textured_dark_wood()), strict=False)
    assert "G12_NO_SHADOW_BLACK_CRUSH" not in {v.code for v in rep.violations}
    m = rep.summary["metrics"]
    assert m["pct_luma_below_002"] <= 1.2 and m["dead_black_tile_pct"] <= 1.0


def test_g12_flat_but_not_black_ink_block_still_flagged() -> None:
    """A dark block flattened to a uniform sRGB 0.03 (grain gone) is also 'dead' (zero local gradient)."""
    flat = np.full((360, 640, 3), 0.03, dtype=np.float32)
    rep = lint_srgb_array(_frame_with_dark_block(flat), strict=False)
    assert "G12_NO_SHADOW_BLACK_CRUSH" in {v.code for v in rep.violations}


def test_g12_albedo_aware_variant() -> None:
    from archlux.lint_gate import lint_black_crush_vs_albedo

    h, w = 120, 200
    srgb = np.full((h, w, 3), 0.01, dtype=np.float32)  # everything delivered near-black
    albedo_wood = np.full((h, w, 3), 0.08, dtype=np.float32)  # but the materials are NOT black
    with pytest.raises(ArchLuxGateError):
        lint_black_crush_vs_albedo(srgb, albedo_wood, strict=True)
    albedo_black = np.full((h, w, 3), 0.004, dtype=np.float32)  # genuinely black material is allowed
    assert lint_black_crush_vs_albedo(srgb, albedo_black, strict=False).passed
