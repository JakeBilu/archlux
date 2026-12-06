"""Unit tests for ArchLux lighting, materials, multipass, VFB, and evolver."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from archlux.evolver import evaluate_srgb_array, evolve_vfb_on_exr
from archlux.lighting import (
    LightingConfig,
    architectural_led_rgb,
    compute_sun_direction,
    kelvin_to_cie_xy,
    kelvin_to_linear_rgb,
)
from archlux.materials import (
    clamp_hsv_albedo,
    is_fabric_material_name,
    should_apply_micro_bevel,
    should_apply_roughness_imperfection,
)
from archlux.multipass import PASS_SOCKET_ALIASES, recombine_multipass_arrays, resolve_pass_socket
from archlux.vfb import (
    VFBConfig,
    apply_lut_3d,
    apply_optical_halation,
    compute_white_balance_gains,
    generate_editorial_cube_lut,
    linear_to_srgb,
    load_cube_lut,
    process_vfb_array,
    save_cube_lut,
    srgb_to_linear,
    tonemap_aces2,
)


def test_kelvin_spectral_ordering() -> None:
    """Cool skylight (6650K) must have zero magenta cast and higher B/R than warm LEDs (2800K)."""
    warm = kelvin_to_linear_rgb(2800.0)
    sun = kelvin_to_linear_rgb(5500.0)
    d65 = kelvin_to_linear_rgb(6504.0)
    sky = kelvin_to_linear_rgb(6800.0)

    assert warm[0] == pytest.approx(1.0, abs=1e-4)
    assert warm[2] < 0.35
    assert sun[0] >= sun[1] >= sun[2]
    # Exact D65 daylight white must be pure neutral (zero magenta green-dip!)
    assert d65 == pytest.approx((1.0, 1.0, 1.0), abs=0.015)
    # Cool skylight must be clean sky-blue white (G >= R, B >= G — zero pink cast!)
    assert sky[2] >= sky[1] >= sky[0]
    assert sky[2] / sky[0] > sun[2] / sun[0] > warm[2] / warm[0]

    x, y = kelvin_to_cie_xy(6504.0)
    assert 0.310 < x < 0.316 and 0.326 < y < 0.332

    # v0.2.0: High-CRI champagne architectural LED must stay creamy warm-white (never coral-red)
    champ = architectural_led_rgb(3050.0, cri_neutrality=0.62)
    assert champ[0] == pytest.approx(1.0, abs=1e-4)
    assert champ[1] >= 0.78 and champ[2] >= 0.58


def test_aces2_asymptotic_soft_shoulder_preserves_sheer_fold_gradient() -> None:
    """v0.2.0 soft shoulder must preserve subtle luminance contrast inside sunlit sheer core."""
    sheer_folds = np.array([[[2.4, 2.45, 2.5], [4.2, 4.3, 4.4], [8.0, 8.2, 8.4]]], dtype=np.float32)
    tm = linear_to_srgb(
        tonemap_aces2(sheer_folds, highlight_compress=0.25, white_boost=1.03, soft_shoulder_ceiling=0.994)
    )
    # Must stay strictly increasing (zero flat 1.000 clipping!) and reach >=0.955 at crest
    assert tm[0, 0].mean() < tm[0, 1].mean() < tm[0, 2].mean() < 0.998
    assert tm[0, 2].mean() >= 0.960


def test_compute_sun_direction_unit_and_downward() -> None:
    d = compute_sun_direction(elevation_deg=28.0, azimuth_deg=34.0)
    norm = math.sqrt(sum(v * v for v in d))
    assert norm == pytest.approx(1.0, abs=1e-6)
    assert d[0] > 0.0  # shines toward +X (East)
    assert d[1] > 0.0  # shines toward +Y (North into room)
    assert d[2] < 0.0  # shines downward (-Z)


def test_material_classifiers_and_albedo_guard() -> None:
    assert is_fabric_material_name("Demo_Bed_AlabasterPillow")
    assert is_fabric_material_name("WarmOatmealBoucle")
    assert not is_fabric_material_name("Sheer_Curtain")
    assert not is_fabric_material_name("Demo_QuarterSawn_WarmWalnut")

    assert should_apply_micro_bevel("Demo_QuarterSawn_WarmWalnut")
    assert not should_apply_micro_bevel("Demo_Bed_AlabasterPillow")
    assert not should_apply_micro_bevel("Clear_Alu_Glass")

    assert should_apply_roughness_imperfection("Demo_QuarterSawn_WarmWalnut")
    assert should_apply_roughness_imperfection("Demo_TV_OLED_Screen")
    assert not should_apply_roughness_imperfection("Sheer_Curtain")

    clamped = clamp_hsv_albedo((0.96, 0.94, 0.92, 1.0), max_albedo=0.78)
    assert max(clamped[:3]) == pytest.approx(0.78, abs=1e-4)
    untouched = clamp_hsv_albedo((0.40, 0.35, 0.30, 1.0), max_albedo=0.78)
    assert untouched[:3] == pytest.approx((0.40, 0.35, 0.30), abs=1e-5)


def test_multipass_recombination_exact_energy_conservation() -> None:
    rng = np.random.default_rng(42)
    shape = (32, 48, 3)
    dd, di, dc = (rng.random(shape, dtype=np.float32) for _ in range(3))
    gd, gi, gc = (rng.random(shape, dtype=np.float32) for _ in range(3))
    td, ti, tc = (rng.random(shape, dtype=np.float32) * 0.2 for _ in range(3))
    em = rng.random(shape, dtype=np.float32) * 0.5
    env = rng.random(shape, dtype=np.float32) * 0.3

    recombined = recombine_multipass_arrays(
        diff_dir=dd, diff_ind=di, diff_col=dc,
        gloss_dir=gd, gloss_ind=gi, gloss_col=gc,
        trans_dir=td, trans_ind=ti, trans_col=tc,
        emit=em, env=env,
    )
    expected = (dd + di) * dc + (gd + gi) * gc + (td + ti) * tc + em + env
    np.testing.assert_allclose(recombined, expected, rtol=1e-5, atol=1e-6)


def test_multipass_socket_resolver_supports_blender4_and_5() -> None:
    b5 = {"Diffuse Indirect": "sock_b5_di", "Diffuse Color": "sock_b5_dc"}
    b4 = {"DiffInd": "sock_b4_di", "DiffCol": "sock_b4_dc"}
    assert resolve_pass_socket(b5, "diff_ind") == "sock_b5_di"
    assert resolve_pass_socket(b4, "diff_ind") == "sock_b4_di"
    assert "diff_col" in PASS_SOCKET_ALIASES


def test_srgb_roundtrip_and_aces2_daytime_white_reach() -> None:
    lin = np.linspace(0.0, 1.0, 256, dtype=np.float32).reshape(16, 16, 1)
    lin3 = np.repeat(lin, 3, axis=-1)
    rec = srgb_to_linear(linear_to_srgb(lin3))
    np.testing.assert_allclose(rec, lin3, atol=1e-4)

    # ACES 2.0 must allow sunlit window sheer (linear ~8.0) to reach crisp >= 0.975 sRGB!
    hdr_patch = np.array([[[8.0, 8.2, 8.5], [0.22, 0.22, 0.22], [0.004, 0.004, 0.004]]], dtype=np.float32)
    tm = linear_to_srgb(tonemap_aces2(hdr_patch, highlight_compress=0.15, white_boost=1.04))
    assert tm[0, 0].mean() >= 0.975  # sunlit sheer breathes naturally white!
    assert 0.35 <= tm[0, 1].mean() <= 0.56  # comfortable interior midtone
    assert tm[0, 2].mean() <= 0.05  # rich grounded shadow toe


def test_optical_halation_adds_energy_only_around_bright_sources() -> None:
    img = np.full((64, 64, 3), 0.20, dtype=np.float32)
    img[26:38, 26:38, :] = 6.0  # bright window opening
    out = apply_optical_halation(img, intensity=0.10, threshold=1.0)
    # Surrounding pixels near the bright source should lift softly
    assert out[24, 32, 0] > 0.21
    # Far dark corner remains virtually untouched
    assert out[0, 0, 0] < 0.25


def test_cube_lut_roundtrip_and_trilinear_interpolation(tmp_path: Path) -> None:
    lut = generate_editorial_cube_lut("arch_editorial_clean", size=9)
    cube_path = tmp_path / "arch_editorial_clean.cube"
    save_cube_lut(lut, cube_path)
    reloaded = load_cube_lut(cube_path)

    assert reloaded.size == 9
    assert reloaded.title == "ArchLux_arch_editorial_clean"
    np.testing.assert_allclose(reloaded.table, lut.table, atol=1e-5)

    sample = np.linspace(0.0, 1.0, 27, dtype=np.float32).reshape(3, 3, 3)
    graded = apply_lut_3d(sample, reloaded, strength=0.35)
    assert graded.shape == sample.shape
    assert np.all((graded >= 0.0) & (graded <= 1.0))


def test_wb_neutral_default() -> None:
    gains = compute_white_balance_gains(None)
    np.testing.assert_allclose(gains, [1.0, 1.0, 1.0], atol=1e-6)
    gains_d65 = compute_white_balance_gains(6500.0)
    np.testing.assert_allclose(gains_d65, [1.0, 1.0, 1.0], atol=1e-5)


def test_evolver_prefers_clean_dual_temp_over_yellow_soup(tmp_path: Path) -> None:
    """Quantitative judge must rank crisp dual-temperature airy room above muddy yellow soup."""
    h, w = 128, 192
    rng = np.random.default_rng(7)
    # Clean airy interior: neutral white upper ceiling + textured wood lower half + bright window + dark bed shadow
    clean = np.full((h, w, 3), 0.52, dtype=np.float32)
    clean[:40, :, :] = [0.76, 0.77, 0.78]  # crisp cool-neutral ceiling
    # Fine wood grain texture on wall
    grain = (rng.normal(0.0, 0.025, size=(48, w, 1))).astype(np.float32)
    clean[40:88, :, :] = np.clip(np.array([0.55, 0.41, 0.30], dtype=np.float32) + grain, 0, 1)
    # Bright sunlit white window sheer with soft gradient
    clean[16:96, 140:182, :] = [0.985, 0.99, 0.995]
    clean[12:100, 134:140, :] = [0.90, 0.91, 0.92]
    # Grounded contact shadow under bed
    clean[102:118, 20:110, :] = [0.03, 0.03, 0.035]
    # Warm 2700K LED accent strip
    clean[40:44, 10:120, :] = [0.98, 0.80, 0.50]

    # Yellow-soup flat baseline (muddy orange wash + capped grey window + waxy blur + lifted shadows)
    yellow_soup = clean.copy()
    yellow_soup[:, :, 0] = np.clip(yellow_soup[:, :, 0] * 1.12, 0, 0.86)
    yellow_soup[:, :, 1] = np.clip(yellow_soup[:, :, 1] * 0.92, 0, 0.78)
    yellow_soup[:, :, 2] = np.clip(yellow_soup[:, :, 2] * 0.65, 0, 0.60)
    yellow_soup[102:118, 20:110, :] = [0.22, 0.18, 0.12]  # washed-out contact shadow!

    sc_clean = evaluate_srgb_array(clean)
    sc_yellow = evaluate_srgb_array(yellow_soup)

    assert sc_clean.color_balance_airiness_score > sc_yellow.color_balance_airiness_score + 15.0
    assert sc_clean.window_halation_realism_score > sc_yellow.window_halation_realism_score + 10.0
    assert sc_clean.contact_shadow_depth_score > sc_yellow.contact_shadow_depth_score + 10.0
    assert sc_clean.total_score > sc_yellow.total_score + 15.0

    # End-to-end evolutionary search on synthetic linear HDR .npy
    hdr = srgb_to_linear(clean) * 0.8
    hdr[16:96, 140:182, :] = [7.0, 7.2, 7.5]
    npy_path = tmp_path / "synthetic_hdr.npy"
    np.save(str(npy_path), hdr)
    evo = evolve_vfb_on_exr(
        npy_path,
        ev_candidates=(-0.2, 0.1, 0.4),
        hc_candidates=(0.15, 0.35),
        halation_candidates=(0.05, 0.09),
        lut_presets=("arch_editorial_clean",),
        top_k_refine=2,
    )
    assert evo["total_candidates_evaluated"] >= 18
    assert evo["champion_fullres_scorecard"]["total_score"] >= evo["worst_candidate_score"]


def test_portal_spec_from_bounds_south_wall_emits_into_room():
    from archlux.lighting import portal_spec_from_bounds

    spec = portal_spec_from_bounds("P", (2.81, 0.07, 0.22), (6.20, 0.08, 2.53), outward="-Y", offset_m=0.05)
    assert spec.size_x == pytest.approx(3.39, abs=1e-3)
    assert spec.size_y == pytest.approx(2.31, abs=1e-3)
    assert spec.location[1] < 0.07  # pushed outside the glass towards the sky
    assert spec.rotation_euler[0] == pytest.approx(math.pi / 2.0)
    with pytest.raises(ValueError):
        portal_spec_from_bounds("P", (0, 0, 0), (1, 1, 1), outward="up")


def test_auto_accent_overrides_filters_windows_suns_and_dark_lights():
    from archlux.lighting import auto_accent_overrides

    lights = [
        ("L_GF_Living_Ceiling", "POINT", 24.0),
        ("L_GF_Living_WindowFill", "AREA", 85.0),
        ("L_Sun", "SUN", 11.0),
        ("L_GF_CarPorch", "AREA", 115.0),
        ("L_Off", "AREA", 0.0),
        ("Other", "AREA", 5.0),
    ]
    out = auto_accent_overrides(lights, kelvin=3050.0)
    assert out == {"L_GF_Living_Ceiling": (24.0, 3050.0)}


# --------------------------------------------------------------------------- v0.3.1: shadow detail lift
def test_shadow_lift_opens_dark_timber_but_keeps_contact_shadows_deep() -> None:
    from archlux.vfb import lift_shadow_detail

    def lum(v: float) -> np.ndarray:
        return np.full((4, 4, 3), v, dtype=np.float32)

    timber = float(lift_shadow_detail(lum(0.010))[0, 0, 0])          # dark walnut body
    crease = float(lift_shadow_detail(lum(0.0010))[0, 0, 0])         # contact crevice
    mid = float(lift_shadow_detail(lum(0.40))[0, 0, 0])              # midtone untouched
    assert timber / 0.010 > 2.2                                      # timber opened >2.2x
    assert crease / 0.0010 < 2.3                                     # crevice gain stays below the timber gain
    assert crease / 0.0010 < timber / 0.010 - 0.5
    assert abs(mid - 0.40) < 0.01
    assert lift_shadow_detail(lum(0.0)).max() == 0.0                 # true black stays black


def test_vfb_default_pipeline_does_not_black_crush_dark_walnut() -> None:
    from archlux.vfb import VFBConfig, process_vfb_array

    h, w = 256, 512
    xs = np.arange(w, dtype=np.float32)[None, :]
    slat = 0.5 + 0.5 * np.sin(2 * np.pi * xs / 12.0)
    lin = np.repeat((0.012 + 0.016 * slat)[:, :, None], 3, axis=2)
    lin = np.repeat(lin, h, axis=0).astype(np.float32)               # dark walnut scene-linear 0.012-0.028
    srgb, stats = process_vfb_array(lin, VFBConfig(exposure_ev=0.0))
    lum = 0.2126 * srgb[:, :, 0] + 0.7152 * srgb[:, :, 1] + 0.0722 * srgb[:, :, 2]
    assert stats["pct_luma_below_002"] < 1.0
    assert float(lum.mean()) > 0.075
    assert float(lum.max() - lum.min()) > 0.05                       # slat relief survives
