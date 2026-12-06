"""Unit tests for archlux.micro_realism and G15_NO_RAZOR_EDGES_AND_FLAT_ROUGHNESS hard gate."""
from __future__ import annotations

from archlux.lint_gate import lint_scene_snapshot
from archlux.micro_realism import (
    MicroRealismConfig,
    compute_deterministic_jitter,
    is_hard_surface_arch_object,
    is_smudge_target_material,
)


def _clean_base_snapshot() -> dict:
    return {
        "fabric_objects": [],
        "world_backgrounds": [],
        "sheer_materials": [],
        "throw_materials": [],
        "hero_wood_materials": [],
        "soft_furniture_assemblies": {},
        "floating_soft_parts": [],
        "hard_surface_bevel_audit": [
            {"object": "Travertine_Slab_0", "verts": 8, "has_bevel_modifier": True, "has_shader_bevel": True},
            {"object": "Hero_Console_TableTop", "verts": 24, "has_bevel_modifier": True, "has_shader_bevel": True},
        ],
        "flat_roughness_materials": [],
        "sheer_refraction_audit": [
            {"material": "Demo01_Sheer_Voile", "uses_glass_bsdf": False, "transmission_weight": 0.0}
        ],
        "sun_lights": [{"name": "L_Sun", "color": [1.0, 0.96, 0.90], "energy": 10.0}],
        "lights": [
            {"name": "L_WinPortal", "type": "AREA", "energy": 10.0, "is_portal": True, "color": [1.0, 1.0, 1.0]},
        ],
        "render_config": {"engine": "CYCLES", "cycles_beauty_denoising": False},
        "compositor": {
            "active": True,
            "node_group": "ArchLux_Multipass",
            "denoise_nodes": 3,
            "diffuse_color_pass_enabled": True,
            "denoising_store_passes": True,
        },
    }


def test_deterministic_jitter_within_human_imperfection_bounds() -> None:
    dx1, dy1, dz1 = compute_deterministic_jitter("DiningChair_01")
    dx2, dy2, dz2 = compute_deterministic_jitter("DiningChair_01")
    dx3, dy3, dz3 = compute_deterministic_jitter("DiningChair_02")

    assert (dx1, dy1, dz1) == (dx2, dy2, dz2)
    assert (dx1, dy1, dz1) != (dx3, dy3, dz3)
    assert abs(dx1) <= 0.003 and abs(dy1) <= 0.003
    assert 0.5 <= abs(dz1) <= 1.2


def test_hard_surface_and_smudge_classifiers() -> None:
    assert is_hard_surface_arch_object("Travertine_Slab_0")
    assert is_hard_surface_arch_object("Hero_Console_TableTop")
    assert is_hard_surface_arch_object("Win_SlideSash_L")
    assert not is_hard_surface_arch_object("Curtain_Sheer_S")
    assert not is_hard_surface_arch_object("Bed_Soft_Modern")
    assert not is_hard_surface_arch_object("Glass_Window")

    assert is_smudge_target_material("Hero_Smoked_Walnut_Console")
    assert is_smudge_target_material("Roman_Travertine_Slab")
    assert is_smudge_target_material("Brushed_Brass_Trim")
    assert not is_smudge_target_material("Demo01_Sheer_Voile")
    assert not is_smudge_target_material("Ceiling_Matte")
    assert not is_smudge_target_material("Cove_Warm_LED_Strip")


def test_g15_passes_when_chamfers_smudge_and_diffusive_sheer_present() -> None:
    rep = lint_scene_snapshot(_clean_base_snapshot(), strict=False)
    assert rep.passed
    assert "G15_NO_RAZOR_EDGES_AND_FLAT_ROUGHNESS" in rep.checks_run
    assert rep.summary["hard_surface_bevels_checked"] == 2


def test_g15_blocks_razor_sharp_90_degree_edges() -> None:
    snap = _clean_base_snapshot()
    snap["hard_surface_bevel_audit"].append(
        {"object": "Cabinet_Door_Sharp", "verts": 8, "has_bevel_modifier": False, "has_shader_bevel": False}
    )
    rep = lint_scene_snapshot(snap, strict=False)
    assert not rep.passed
    assert any(
        v.code == "G15_NO_RAZOR_EDGES_AND_FLAT_ROUGHNESS" and "Cabinet_Door_Sharp" in v.target
        for v in rep.violations
    )


def test_g15_blocks_flat_constant_roughness_on_glossy_wood() -> None:
    snap = _clean_base_snapshot()
    snap["flat_roughness_materials"].append(
        {"material": "Plastic_Walnut_Flat", "roughness_linked": False, "roughness_value": 0.25}
    )
    rep = lint_scene_snapshot(snap, strict=False)
    assert not rep.passed
    assert any(
        v.code == "G15_NO_RAZOR_EDGES_AND_FLAT_ROUGHNESS" and "Plastic_Walnut_Flat" in v.target
        for v in rep.violations
    )


def test_g15_blocks_plastic_glass_refraction_sheer() -> None:
    snap = _clean_base_snapshot()
    snap["sheer_refraction_audit"] = [
        {"material": "Cellophane_Sheer_Voile", "uses_glass_bsdf": True, "transmission_weight": 0.0}
    ]
    rep = lint_scene_snapshot(snap, strict=False)
    assert not rep.passed
    assert any(
        v.code == "G15_NO_RAZOR_EDGES_AND_FLAT_ROUGHNESS" and "Cellophane_Sheer_Voile" in v.target
        for v in rep.violations
    )


def test_micro_realism_config_defaults() -> None:
    cfg = MicroRealismConfig()
    assert 1.2 <= cfg.chamfer_width_mm <= 2.5
    assert 0.10 <= cfg.smudge_mix_strength <= 0.15
    assert cfg.cloth_accent_sheen >= 0.80
