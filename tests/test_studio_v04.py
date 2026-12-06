"""Unit tests for ArchLux v0.4.0 Studio Masterclass (9 Pillars + G13 Hard-Gate)."""

from __future__ import annotations

import struct
import numpy as np
import pytest

from archlux.lighting import classify_lightgroup
from archlux.lint_gate import ArchLuxGateError, lint_scene_snapshot
from archlux.materials import is_hero_wood_object_name, is_wood_material_name
from archlux.studio_stack import (
    StudioLayers,
    StudioStackConfig,
    apply_ao_contact_multiply,
    apply_atmospheric_depth,
    apply_cryptomatte_dark_wood_recovery,
    apply_lightmix,
    apply_reflection_pop,
    apply_translucency_glow,
    compose_studio_stack,
    extract_cryptomatte_mask,
    parse_cryptomatte_manifest,
    solve_adaptive_lightmix,
)
from archlux.vfb import apply_lens_optics


def _u32_hex_to_f32(hex_str: str) -> float:
    return struct.unpack("<f", struct.pack("<I", int(hex_str, 16) & 0xFFFFFFFF))[0]


def test_p1_classify_lightgroup_and_adaptive_lightmix_tames_warm_deep_room() -> None:
    assert classify_lightgroup("L_Sun_Daylight", "SUN") == "LG_Sun"
    assert classify_lightgroup("L_Living_WinPortal", "AREA", is_portal=True) == "LG_Sky"
    assert classify_lightgroup("L_DryKit_BackGlow", "AREA") == "LG_CoveLED"
    assert classify_lightgroup("L_Dining_Pendant", "POINT") == "LG_Pendant"

    h, w = 64, 64
    lg_sky = np.full((h, w, 3), [0.04, 0.045, 0.05], dtype=np.float32)  # weak deep-room daylight
    lg_sun = np.full((h, w, 3), [0.01, 0.01, 0.01], dtype=np.float32)
    lg_cove = np.full((h, w, 3), [0.22, 0.16, 0.08], dtype=np.float32)  # overpowering warm cove
    lg_pend = np.full((h, w, 3), [0.16, 0.12, 0.07], dtype=np.float32)
    beauty = lg_sky + lg_sun + lg_cove + lg_pend

    layers = StudioLayers(
        beauty=beauty,
        lightgroups={"LG_Sky": lg_sky, "LG_Sun": lg_sun, "LG_CoveLED": lg_cove, "LG_Pendant": lg_pend},
    )
    gains, diag = solve_adaptive_lightmix(layers)
    assert gains["LG_Sky"] > 1.5, "Deep room skylight must be boosted"
    assert gains["LG_CoveLED"] < 0.7, "Overpowering warm cove LED must be trimmed below daylight"
    mixed = apply_lightmix(beauty, layers.lightgroups, gains)
    # Cool-to-warm ratio (B/R) improves after LightMix balancing
    assert float(mixed[:, :, 2].mean() / mixed[:, :, 0].mean()) > float(beauty[:, :, 2].mean() / beauty[:, :, 0].mean())


def test_p2_ao_contact_multiply_carves_crevices_and_protects_highlights() -> None:
    lin = np.full((32, 32, 3), 0.30, dtype=np.float32)
    lin[:16, :, :] = 2.0  # bright window / LED cove
    ao = np.full((32, 32), 0.0, dtype=np.float32)  # full crevice occlusion
    out = apply_ao_contact_multiply(lin, ao, strength=0.10)
    # Midtone crevice darkened by ~10%
    assert abs(float(out[24, 16, 0]) - 0.27) < 0.005
    # Bright window/LED highlight is 100% protected from dirty AO
    assert abs(float(out[8, 16, 0]) - 2.0) < 0.005


def test_p3_cryptomatte_mask_and_selective_dark_wood_recovery() -> None:
    manifest_json = '{"Smoked_Walnut":"3913209d","Ceiling_Matte":"78d05529"}'
    manifest = parse_cryptomatte_manifest([{"cryptomatte/be359d6/manifest": manifest_json}])
    assert manifest["Smoked_Walnut"] == "3913209d"

    h, w = 32, 32
    c0 = np.zeros((h, w, 4), dtype=np.float32)
    # Left half: Smoked_Walnut with coverage 1.0; right half: Ceiling_Matte with coverage 1.0
    c0[:, :16, 0] = _u32_hex_to_f32("3913209d")
    c0[:, :16, 1] = 1.0
    c0[:, 16:, 0] = _u32_hex_to_f32("78d05529")
    c0[:, 16:, 1] = 1.0

    mask = extract_cryptomatte_mask([c0], manifest, ["Smoked_Walnut"])
    assert mask is not None
    assert float(mask[:, :16].mean()) == pytest.approx(1.0)
    assert float(mask[:, 16:].mean()) == pytest.approx(0.0)

    lin = np.full((h, w, 3), 0.02, dtype=np.float32)
    recovered = apply_cryptomatte_dark_wood_recovery(lin, mask, recovery_ev=0.60)
    # Left half (dark walnut) lifts cleanly (~1.45x); right half (ceiling shadow) is untouched!
    assert float(recovered[:, :16].mean()) > 0.027
    assert float(recovered[:, 16:].mean()) == pytest.approx(0.02, abs=1e-5)


def test_p4_p6_p8_reflect_translucency_and_atmospheric_depth() -> None:
    h, w = 32, 32
    base = np.full((h, w, 3), 0.20, dtype=np.float32)
    refl = np.full((h, w, 3), 0.15, dtype=np.float32)
    trans = np.full((h, w, 3), 0.25, dtype=np.float32)
    depth = np.linspace(1.0, 14.0, w, dtype=np.float32)[None, :].repeat(h, axis=0)

    r_out = apply_reflection_pop(base, refl, strength=0.16)
    assert float(r_out.mean()) > float(base.mean()) + 0.015

    t_out = apply_translucency_glow(base, trans, strength=0.18)
    assert float(t_out.mean()) > float(base.mean()) + 0.030

    d_out = apply_atmospheric_depth(base, depth=depth, strength=0.025, start_m=5.5, end_m=15.0)
    # Foreground (<5.5m) is untouched; far background (~14m) gains subtle cool veil
    assert float(d_out[:, 0, 2].mean()) == pytest.approx(0.20, abs=1e-5)
    assert float(d_out[:, -1, 2].mean()) > float(d_out[:, -1, 0].mean())


def test_p7_tilt_shift_lens_optics_keeps_center_sharp_and_adds_corner_ca() -> None:
    h, w = 128, 256
    img = np.full((h, w, 3), 0.50, dtype=np.float32)
    # Sharp vertical white bar at center AND near right edge
    img[:, 126:130, :] = 0.95
    img[:, 240:244, :] = 0.95
    out = apply_lens_optics(img, chromatic_aberration_px=1.5, vignette_strength=0.055)
    # Center has ~0 lateral color separation (R ≈ B)
    center_ca = float(np.max(np.abs(out[64, 125:131, 0] - out[64, 125:131, 2])))
    # Corner edge has subtle R/B lateral shift (> center)
    corner_ca = float(np.max(np.abs(out[4, 238:246, 0] - out[4, 238:246, 2])))
    assert corner_ca > center_ca + 0.01
    # Corner vignette is gentle (~5.5%, never crushes shadows)
    assert float(out[0, 0, 1]) < float(out[64, 64, 1])


def test_compose_studio_stack_end_to_end() -> None:
    h, w = 32, 32
    layers = StudioLayers(
        beauty=np.full((h, w, 3), 0.18, dtype=np.float32),
        lightgroups={
            "LG_Sky": np.full((h, w, 3), 0.10, dtype=np.float32),
            "LG_CoveLED": np.full((h, w, 3), 0.08, dtype=np.float32),
        },
        ao=np.full((h, w), 0.85, dtype=np.float32),
        diff_col=np.full((h, w, 3), 0.09, dtype=np.float32),
        reflect=np.full((h, w, 3), 0.05, dtype=np.float32),
        trans=np.full((h, w, 3), 0.04, dtype=np.float32),
        depth=np.full((h, w), 9.0, dtype=np.float32),
    )
    comp, tele = compose_studio_stack(layers, StudioStackConfig())
    assert comp.shape == (h, w, 3)
    assert tele["ao_applied"] and tele["reflect_pop_applied"] and tele["translucency_applied"] and tele["atmospheric_depth_applied"]


def test_g13_blocks_matte_1k_wood_tabletop_and_passes_dual_coat_2k() -> None:
    assert is_hero_wood_object_name("V5_Dining_TableTop")
    assert not is_hero_wood_object_name("V5_Dining_TableLeg")
    assert is_wood_material_name("Smoked_Walnut")

    base_snap = {
        "fabric_objects": [],
        "world_backgrounds": [{"name": "World", "color": [0.95, 0.98, 1.0], "strength": 10.0}],
        "sheer_materials": [],
        "throw_materials": [],
        "sun_lights": [{"name": "L_Sun", "energy": 10.0, "color": [1.0, 0.96, 0.90], "hide_render": False}],
        "lights": [{"name": "L_WinPortal", "type": "AREA", "energy": 10.0, "is_portal": True, "hide_render": False}],
        "render_config": {"engine": "CYCLES", "cycles_beauty_denoising": False},
        "compositor": {"active": True, "denoise_nodes": 3, "diffuse_color_pass_enabled": True, "denoising_store_passes": True},
    }

    # Failing 1K matte tabletop (exact V02 Smoked_Walnut failure signature!)
    bad = dict(base_snap)
    bad["hero_wood_materials"] = [
        {
            "object": "V5_Dining_TableTop",
            "name": "Smoked_Walnut",
            "coat_weight": 0.0,
            "specular_ior_level": 0.38,
            "anisotropic": 0.0,
            "max_texture_width": 1024,
            "roughness_min": 0.48,
        }
    ]
    with pytest.raises(ArchLuxGateError) as exc:
        lint_scene_snapshot(bad, strict=True)
    assert any(v.code == "G13_HERO_WOOD_DUAL_COAT_AND_RES" for v in exc.value.report.violations)

    # Passing 2K dual-coat open-pore walnut tabletop
    good = dict(base_snap)
    good["hero_wood_materials"] = [
        {
            "object": "V5_Dining_TableTop",
            "name": "Smoked_Walnut",
            "coat_weight": 0.28,
            "specular_ior_level": 0.50,
            "anisotropic": 0.22,
            "max_texture_width": 2048,
            "roughness_min": 0.22,
        }
    ]
    rep = lint_scene_snapshot(good, strict=True)
    assert rep.passed
    assert "G13_HERO_WOOD_DUAL_COAT_AND_RES" in rep.checks_run


def test_g14_blocks_lowpoly_procedural_furniture_and_floating_parts() -> None:
    base_snap = {
        "fabric_objects": [],
        "world_backgrounds": [{"name": "World", "color": [0.95, 0.98, 1.0], "strength": 10.0}],
        "sheer_materials": [],
        "throw_materials": [],
        "sun_lights": [{"name": "L_Sun", "energy": 10.0, "color": [1.0, 0.96, 0.90], "hide_render": False}],
        "lights": [{"name": "L_WinPortal", "type": "AREA", "energy": 10.0, "is_portal": True, "hide_render": False}],
        "render_config": {"engine": "CYCLES", "cycles_beauty_denoising": False},
        "compositor": {"active": True, "denoise_nodes": 3, "diffuse_color_pass_enabled": True, "denoising_store_passes": True},
    }

    # Failing procedural Minecraft cube bed + extruded sausage sofa + floating pillow!
    bad = dict(base_snap)
    bad["soft_furniture_assemblies"] = {
        "bed": {"object_count": 5, "total_verts": 3200, "objects": ["Bed_Mattress", "Pillow_A0"]},
        "sofa": {"object_count": 1, "total_verts": 4800, "objects": ["Curved_Sofa"]},
        "curtain": {"object_count": 2, "total_verts": 2400, "objects": ["Sheer_Voile_A"]},
    }
    bad["floating_soft_parts"] = [
        {"object": "Pillow_A0", "child_min_z": 0.72, "support": "Bed_Mattress", "support_max_z": 0.65, "gap_m": 0.07}
    ]
    with pytest.raises(ArchLuxGateError) as exc:
        lint_scene_snapshot(bad, strict=True)
    g14_hits = [v for v in exc.value.report.violations if v.code == "G14_NO_PROCEDURAL_SOFT_FURNITURE"]
    assert len(g14_hits) == 4  # bed + sofa + curtain + floating pillow

    # Passing high-poly downloaded assets with zero air gap
    good = dict(base_snap)
    good["soft_furniture_assemblies"] = {
        "bed": {"object_count": 6, "total_verts": 513000, "objects": ["Bed_Soft_Modern"]},
        "sofa": {"object_count": 4, "total_verts": 178855, "objects": ["Sofa_Beige_Velvet"]},
        "curtain": {"object_count": 2, "total_verts": 97908, "objects": ["Curtain_Draped"]},
        "armchair": {"object_count": 2, "total_verts": 122247, "objects": ["Armchair_Lounge"]},
    }
    good["floating_soft_parts"] = []
    rep = lint_scene_snapshot(good, strict=True)
    assert rep.passed
    assert "G14_NO_PROCEDURAL_SOFT_FURNITURE" in rep.checks_run
