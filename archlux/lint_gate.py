"""
ArchLux Deterministic Physical Lint Gate (`Code-Gate > Prose`)
==============================================================

Hard, zero-negotiation engineering gate blocking non-physical Blender Cycles
scenes (pre-render) and degraded sRGB deliverables (post-render) with exit
code `1` before wasting cloud GPU compute or shipping flawed imagery.

Pre-Render Scene Redlines (G1–G4, G9a, G11):
  * ``G1_FABRIC_PBR_PRESERVED`` — High-poly furniture/bedding fabric objects
    must never have empty material slots or stripped PBR image textures.
  * ``G2_NO_YELLOW_SOUP_DAYLIGHT`` — World sky dome, sheer curtain voile, and
    daytime solar disc must not be tinted muddy amber/yellow.
  * ``G3_SKYLIGHT_PORTAL_AND_NO_FAKE_FILL`` — Window openings must use true
    Cycles Skylight Portals (`is_portal=True`) with zero high-power fake window
    or floating ceiling fill lamps washing out contact shadows.
  * ``G4_MULTIPASS_DENOISE_ONLY`` — Destructive beauty-pass OIDN must be off;
    Compositor must denoise lighting/irradiance separately while keeping raw
    `Diffuse/Glossy/Transmission Color` albedo passes untouched.
  * ``G9_WARM_LED_CHAMPAGNE_CHROMA`` (Pre-Render) — Interior warm architectural
    cove/headboard/pendant lights must use high-CRI creamy champagne chroma
    (`b/r >= 0.42`, `g/r >= 0.70`), banning saturated coral/salmon orange lights.
  * ``G11_THROW_TEXTILE_MATTE_MICRO_RELIEF`` (Pre-Render) — Bed throws,
    blankets, and wool/cashmere knits must be ultra-matte (`roughness >= 0.85`,
    `specular <= 0.15`) with strong normal/bump weave relief (`>= 0.45` normal
    or `>= 0.20` bump), preventing synthetic leather/satin sheen.

Post-Render Delivery Redlines (G5–G8, G9b, G10):
  * ``G5_DAYTIME_HIGHLIGHT_NOT_GREY_CAPPED`` — Rejects artificially crushed
    daytime highlights (`p995 <= 0.94` or `p99 < 0.88`).
  * ``G6_NO_GLOBAL_YELLOW_WASH`` — Rejects amber/yellow cast across bright
    daylight surfaces (`highlight_rb_bias > 0.14`).
  * ``G7_GROUNDED_CONTACT_SHADOWS`` — Rejects washed-out floating shadows
    (`luma_p02 > 0.15` or `lower_contact_contrast < 0.25`).
  * ``G8_TEXTURE_NOT_WAX_SMEARED`` — Rejects overly smoothed beauty-denoised
    plastic/wax renders (`hf_laplacian_rms < 0.030`).
  * ``G9_WARM_LED_CHAMPAGNE_CHROMA`` (Post-Render) — Rejects hyper-saturated
    coral/salmon LED wall wash (`coral_wash_pct > 0.65%` or
    `warm_wall_p95_sat > 0.52`).
  * ``G12_NO_SHADOW_BLACK_CRUSH`` (Post-Render) — Rejects dead-black ink blocks
    where dark walnut/bronze/leather cabinetry, slat bars and chairs collapse
    (`pct_luma_below_002 > 1.2%` of the frame, or `dead_black_tile_pct > 1.0%`
    of 8px tiles that are both < sRGB 0.05 and flat to within 3 levels). With a
    `Diffuse Color` pass, `lint_black_crush_vs_albedo` additionally rejects frames in which
    > 2.0% of non-black-albedo pixels fall below sRGB 0.02.
  * ``G10_SHEER_CORE_FOLD_MODULATION`` (Post-Render) — On frames with large
    daytime luminous windows (`pct_luminous_94 >= 4.0%`), rejects dead-flat
    `1.000` white blobs (`dead_flat_white_pct > 3.5%` or
    `dead_flat_white_share > 45%` or `lum_zone_horiz_grad < 0.0024`), ensuring
    sheer cores retain delicate 3–6% vertical pleat folds.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import asdict, dataclass, field
from itertools import pairwise
from math import isfinite
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from archlux.materials import (
    is_fabric_material_name,
    is_hero_wood_object_name,
    is_wood_material_name,
)

try:
    from PIL import Image  # type: ignore
except ImportError:
    Image = None

try:
    import bpy  # type: ignore
except ImportError:
    bpy = None


class ArchLuxGateError(RuntimeError):
    """Raised when a scene or rendered output fails a mandatory physical gate."""

    def __init__(self, report: "GateReport") -> None:
        self.report = report
        codes = ", ".join(v.code for v in report.violations)
        super().__init__(
            f"ArchLux Lint Gate BLOCKED ({len(report.violations)} violation(s)): {codes}"
        )


@dataclass(frozen=True)
class GateViolation:
    """Single deterministic hard-gate violation."""

    code: str
    severity: str  # "ERROR"
    target: str
    message: str
    observed: Any = None
    threshold: Any = None


@dataclass
class GateReport:
    """Structured pass/fail report produced by ArchLux lint gates."""

    gate_type: str
    passed: bool
    violations: list[GateViolation] = field(default_factory=list)
    checks_run: list[str] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate_type": self.gate_type,
            "passed": self.passed,
            "violation_count": len(self.violations),
            "checks_run": self.checks_run,
            "violations": [asdict(v) for v in self.violations],
            "summary": self.summary,
        }


@dataclass(frozen=True)
class SceneLintThresholds:
    """Thresholds for deterministic pre-render Blender scene validation."""

    min_highpoly_fabric_verts: int = 5000
    max_sky_yellow_rb_bias: float = 0.08
    max_sheer_yellow_rb_bias: float = 0.08
    min_sun_blue_to_red_ratio: float = 0.65
    max_fake_fill_energy: float = 4.0
    max_window_nonportal_energy: float = 5.0
    window_light_tokens: tuple[str, ...] = ("southwin", "windowday", "winportal", "winfill")
    fake_fill_tokens: tuple[str, ...] = ("coveceling", "coveceiling", "curvecove", "softbounce")
    warm_accent_tokens: tuple[str, ...] = ("hb_led", "ceilcove", "pendant", "halo", "cove")
    min_warm_led_blue_ratio: float = 0.42
    min_warm_led_green_ratio: float = 0.70
    throw_material_tokens: tuple[str, ...] = ("cashmere", "throw", "blanket", "waffle", "knit")
    min_throw_roughness: float = 0.85
    max_throw_specular: float = 0.15
    min_throw_normal_strength: float = 0.45
    min_throw_bump_strength: float = 0.20
    # G13: Hero closeup wood tabletop dual-coat lacquer/wax-oil & >=2K texture resolution
    min_hero_wood_coat_weight: float = 0.15
    min_hero_wood_specular: float = 0.45
    min_hero_wood_anisotropic: float = 0.10
    min_hero_wood_tex_width: int = 2048
    max_hero_wood_roughness_min: float = 0.36
    # G14: No procedural/low-poly soft furniture & zero floating sub-parts
    min_bed_assembly_verts: int = 80000
    min_sofa_assembly_verts: int = 50000
    min_curtain_assembly_verts: int = 15000
    min_armchair_verts: int = 8000
    max_floating_gap_m: float = 0.015
    # G15: No 90-degree mathematical razor edges, flat constant roughness, or glass-refraction sheer
    g15_min_bevel_width_m: float = 0.0005
    g15_max_sheer_glass_transmission: float = 0.05
    require_multipass_compositor: bool = True


@dataclass(frozen=True)
class ImageLintThresholds:
    """Thresholds for deterministic post-render sRGB delivery validation."""

    min_highlight_p995: float = 0.945
    min_highlight_p99: float = 0.880
    max_highlight_rb_bias: float = 0.140
    max_shadow_floor_p02: float = 0.155
    min_lower_contact_contrast: float = 0.250
    min_hf_laplacian_rms: float = 0.030
    # G9: Anti-coral/salmon LED wall wash
    max_coral_wash_pct: float = 0.65
    max_warm_wall_p95_sat: float = 0.52
    # G10: Sheer curtain highlight core vertical fold preservation
    min_window_zone_pct_for_g10: float = 4.0
    max_dead_flat_white_pct: float = 3.5
    max_dead_flat_white_share: float = 45.0
    min_lum_zone_horiz_grad: float = 0.0024
    # G12: shadow black-crush
    max_pct_luma_below_002: float = 1.2
    max_dead_black_tile_pct: float = 1.0
    max_albedo_crush_pct: float = 2.0
    min_albedo_luma_linear: float = 0.02


def lint_scene_snapshot(
    snapshot: dict[str, Any],
    *,
    thresholds: SceneLintThresholds | None = None,
    strict: bool = True,
) -> GateReport:
    """
    Evaluate a pure-Python extracted scene snapshot against pre-render redlines
    G1–G4 (100% unit-testable without `bpy`).
    """
    th = thresholds or SceneLintThresholds()
    violations: list[GateViolation] = []
    checks = [
        "G1_FABRIC_PBR_PRESERVED",
        "G2_NO_YELLOW_SOUP_DAYLIGHT",
        "G3_SKYLIGHT_PORTAL_AND_NO_FAKE_FILL",
        "G4_MULTIPASS_DENOISE_ONLY",
        "G9_WARM_LED_CHAMPAGNE_CHROMA",
        "G11_THROW_TEXTILE_MATTE_MICRO_RELIEF",
        "G13_HERO_WOOD_DUAL_COAT_AND_RES",
        "G14_NO_PROCEDURAL_SOFT_FURNITURE",
    ]

    # G1: High-poly furniture fabric PBR texture preservation
    for obj in snapshot.get("fabric_objects", []):
        name = str(obj.get("name", "unknown"))
        verts = int(obj.get("verts", 0))
        slots = obj.get("material_slots", [])
        if verts >= th.min_highpoly_fabric_verts and len(slots) == 0:
            violations.append(
                GateViolation(
                    code="G1_FABRIC_PBR_PRESERVED",
                    severity="ERROR",
                    target=name,
                    message="High-poly furniture mesh has 0 material slots (materials.clear() wipe detected).",
                    observed=0,
                    threshold=">=1 material slot with PBR textures",
                )
            )
            continue
        for slot in slots:
            mname = str(slot.get("material", ""))
            if not is_fabric_material_name(mname):
                continue
            img_count = int(slot.get("image_texture_count", 0))
            if img_count < 1:
                violations.append(
                    GateViolation(
                        code="G1_FABRIC_PBR_PRESERVED",
                        severity="ERROR",
                        target=f"{name}:{mname}",
                        message="Fabric material on high-poly asset lacks scanned PBR image textures (clay/procedural-only override blocked).",
                        observed=img_count,
                        threshold=">=1 ShaderNodeTexImage",
                    )
                )

    # G2: Zero yellow-soup world sky, sheer curtains, and sun light
    for bg in snapshot.get("world_backgrounds", []):
        col = bg.get("color", [1.0, 1.0, 1.0])
        strength = float(bg.get("strength", 0.0))
        if strength <= 0.01:
            continue
        rb = float(col[0]) - float(col[2])
        if rb > th.max_sky_yellow_rb_bias:
            violations.append(
                GateViolation(
                    code="G2_NO_YELLOW_SOUP_DAYLIGHT",
                    severity="ERROR",
                    target=f"World:{bg.get('name', 'Background')}",
                    message="Exterior World sky background is tinted amber/yellow (causes global interior yellow soup).",
                    observed={"rgb": [round(float(c), 3) for c in col[:3]], "r_minus_b": round(rb, 4)},
                    threshold=f"r - b <= {th.max_sky_yellow_rb_bias}",
                )
            )

    for sh in snapshot.get("sheer_materials", []):
        for node_info in sh.get("color_nodes", []):
            col = node_info.get("color", [1.0, 1.0, 1.0])
            rb = float(col[0]) - float(col[2])
            if rb > th.max_sheer_yellow_rb_bias:
                violations.append(
                    GateViolation(
                        code="G2_NO_YELLOW_SOUP_DAYLIGHT",
                        severity="ERROR",
                        target=f"Material:{sh.get('name')}:{node_info.get('node')}",
                        message="Sheer curtain shader is tinted yellow/beige instead of clean daylight white voile.",
                        observed={"rgb": [round(float(c), 3) for c in col[:3]], "r_minus_b": round(rb, 4)},
                        threshold=f"r - b <= {th.max_sheer_yellow_rb_bias}",
                    )
                )

    for sun in snapshot.get("sun_lights", []):
        if sun.get("hide_render", False) or float(sun.get("energy", 0.0)) <= 0.05:
            continue
        col = sun.get("color", [1.0, 1.0, 1.0])
        br_ratio = float(col[2]) / max(float(col[0]), 1e-4)
        if br_ratio < th.min_sun_blue_to_red_ratio:
            violations.append(
                GateViolation(
                    code="G2_NO_YELLOW_SOUP_DAYLIGHT",
                    severity="ERROR",
                    target=f"Sun:{sun.get('name')}",
                    message="Directional SUN light is excessively warm/orange (<5000K) for clean daytime interior lighting.",
                    observed={"rgb": [round(float(c), 3) for c in col[:3]], "b_over_r": round(br_ratio, 4)},
                    threshold=f"b / r >= {th.min_sun_blue_to_red_ratio}",
                )
            )

    # G3: True Cycles Skylight Portals & zero fake interior fill panels
    lights = snapshot.get("lights", [])
    portal_count = sum(
        1 for l in lights if l.get("type") == "AREA" and bool(l.get("is_portal")) and not l.get("hide_render", False)
    )
    if portal_count < 1:
        violations.append(
            GateViolation(
                code="G3_SKYLIGHT_PORTAL_AND_NO_FAKE_FILL",
                severity="ERROR",
                target="Scene:Lights",
                message="No active Cycles Skylight Portal (`is_portal=True`) found in scene.",
                observed=portal_count,
                threshold=">=1 active Skylight Portal",
            )
        )

    for l in lights:
        if l.get("hide_render", False):
            continue
        lname = str(l.get("name", ""))
        low = lname.lower()
        energy = float(l.get("energy", 0.0))
        is_portal = bool(l.get("is_portal", False))
        if any(tok in low for tok in th.window_light_tokens) and not is_portal and energy > th.max_window_nonportal_energy:
            violations.append(
                GateViolation(
                    code="G3_SKYLIGHT_PORTAL_AND_NO_FAKE_FILL",
                    severity="ERROR",
                    target=f"Light:{lname}",
                    message="Window light is an unphysical emitting area fill panel instead of a true Skylight Portal (`is_portal=True`).",
                    observed={"energy": energy, "is_portal": False},
                    threshold="is_portal=True",
                )
            )
        if any(tok in low for tok in th.fake_fill_tokens) and energy > th.max_fake_fill_energy:
            violations.append(
                GateViolation(
                    code="G3_SKYLIGHT_PORTAL_AND_NO_FAKE_FILL",
                    severity="ERROR",
                    target=f"Light:{lname}",
                    message="Unphysical floating interior fill lamp active (washes out under-furniture contact shadows).",
                    observed={"energy": energy},
                    threshold=f"energy <= {th.max_fake_fill_energy} or hide_render=True",
                )
            )

    # G4: Multipass irradiance-separated denoiser (forbid beauty-pass OIDN smear)
    if th.require_multipass_compositor:
        render_cfg = snapshot.get("render_config", {})
        if bool(render_cfg.get("cycles_beauty_denoising", False)):
            violations.append(
                GateViolation(
                    code="G4_MULTIPASS_DENOISE_ONLY",
                    severity="ERROR",
                    target="Scene:Cycles",
                    message="Destructive beauty-pass Cycles denoising (`scene.cycles.use_denoising=True`) is enabled; smears 1px wood/fabric pores.",
                    observed=True,
                    threshold="use_denoising=False + Compositor multipass denoise",
                )
            )
        comp = snapshot.get("compositor", {})
        if not comp.get("active", False) or int(comp.get("denoise_nodes", 0)) < 1:
            violations.append(
                GateViolation(
                    code="G4_MULTIPASS_DENOISE_ONLY",
                    severity="ERROR",
                    target="Scene:Compositor",
                    message="Irradiance-separated multipass Compositor Denoise graph is missing or inactive.",
                    observed=comp,
                    threshold="active compositor with >=1 Denoise node & raw DiffCol/GlossCol passes",
                )
            )
        if not bool(comp.get("diffuse_color_pass_enabled", False)) or not bool(comp.get("denoising_store_passes", False)):
            violations.append(
                GateViolation(
                    code="G4_MULTIPASS_DENOISE_ONLY",
                    severity="ERROR",
                    target="ViewLayer:Passes",
                    message="Required raw albedo (`use_pass_diffuse_color`) or denoising auxiliary passes (`denoising_store_passes`) are disabled.",
                    observed=comp,
                    threshold="diffuse_color_pass_enabled=True & denoising_store_passes=True",
                )
            )

    # G9 (Pre-render): Warm architectural cove/headboard/pendant LEDs must use
    # high-CRI creamy champagne warm-white (banning hyper-saturated coral-orange LEDs)
    for l in lights:
        if l.get("hide_render", False) or bool(l.get("is_portal", False)):
            continue
        lname = str(l.get("name", ""))
        low = lname.lower()
        energy = float(l.get("energy", 0.0))
        if energy <= 0.1:
            continue
        if any(tok in low for tok in th.warm_accent_tokens) and not any(
            ft in low for ft in th.fake_fill_tokens
        ):
            col = l.get("color", [1.0, 1.0, 1.0])
            r_c = max(float(col[0]), 1e-4)
            g_ratio = float(col[1]) / r_c
            b_ratio = float(col[2]) / r_c
            if b_ratio < th.min_warm_led_blue_ratio or g_ratio < th.min_warm_led_green_ratio:
                violations.append(
                    GateViolation(
                        code="G9_WARM_LED_CHAMPAGNE_CHROMA",
                        severity="ERROR",
                        target=f"Light:{lname}",
                        message="Warm architectural LED light is over-saturated orange/red (causes coral/salmon wall wash under ACES 2.0).",
                        observed={"rgb": [round(float(c), 3) for c in col[:3]], "g_over_r": round(g_ratio, 3), "b_over_r": round(b_ratio, 3)},
                        threshold={"min_g_over_r": th.min_warm_led_green_ratio, "min_b_over_r": th.min_warm_led_blue_ratio},
                    )
                )

    # G11 (Pre-render): Throw blankets / knits must be ultra-matte with crisp weave relief (zero leather/satin sheen)
    for tmat in snapshot.get("throw_materials", []):
        mname = str(tmat.get("name", "unknown"))
        if any(nt in mname.lower() for nt in ("plaster", "wall", "stucco", "paint", "ceiling", "drywall", "tile", "stone", "marble", "hpl", "concrete")):
            continue
        rough_min = float(tmat.get("roughness_min", 0.0))
        spec_val = float(tmat.get("specular_ior_level", 0.5))
        norm_str = float(tmat.get("normal_strength", 0.0))
        bump_str = float(tmat.get("bump_strength", 0.0))
        if (
            rough_min < th.min_throw_roughness
            or spec_val > th.max_throw_specular
            or (norm_str < th.min_throw_normal_strength and bump_str < th.min_throw_bump_strength)
        ):
            violations.append(
                GateViolation(
                    code="G11_THROW_TEXTILE_MATTE_MICRO_RELIEF",
                    severity="ERROR",
                    target=f"Material:{mname}",
                    message="Throw/blanket textile lacks ultra-matte wool roughness or tactile weave normal/bump relief (reads like satin/leather).",
                    observed={
                        "roughness_min": round(rough_min, 3),
                        "specular_ior_level": round(spec_val, 3),
                        "normal_strength": round(norm_str, 3),
                        "bump_strength": round(bump_str, 3),
                    },
                    threshold={
                        "min_roughness": th.min_throw_roughness,
                        "max_specular": th.max_throw_specular,
                        "min_normal_or_bump": [th.min_throw_normal_strength, th.min_throw_bump_strength],
                    },
                )
            )

    # G13 (Pre-render): Hero closeup wood tabletops / consoles must have dual-coat clearcoat/wax-oil,
    # physical dielectric specular, anisotropic fiber sheen, open-pore roughness contrast & >=2K textures
    for wmat in snapshot.get("hero_wood_materials", []):
        mname = str(wmat.get("name", "unknown"))
        oname = str(wmat.get("object", "unknown"))
        coat_w = float(wmat.get("coat_weight", 0.0))
        spec_v = float(wmat.get("specular_ior_level", 0.0))
        aniso_v = float(wmat.get("anisotropic", 0.0))
        tex_w = int(wmat.get("max_texture_width", 0))
        rough_min = float(wmat.get("roughness_min", 0.5))
        if (
            coat_w < th.min_hero_wood_coat_weight
            or spec_v < th.min_hero_wood_specular
            or aniso_v < th.min_hero_wood_anisotropic
            or tex_w < th.min_hero_wood_tex_width
            or rough_min > th.max_hero_wood_roughness_min
        ):
            violations.append(
                GateViolation(
                    code="G13_HERO_WOOD_DUAL_COAT_AND_RES",
                    severity="ERROR",
                    target=f"{oname}:{mname}",
                    message="Hero close-up wood tabletop lacks dual-coat wax-oil/clearcoat, physical specular/anisotropy, open-pore roughness contrast, or >=2K PBR texture resolution.",
                    observed={
                        "coat_weight": round(coat_w, 3),
                        "specular_ior_level": round(spec_v, 3),
                        "anisotropic": round(aniso_v, 3),
                        "max_texture_width": tex_w,
                        "roughness_min": round(rough_min, 3),
                    },
                    threshold={
                        "min_coat_weight": th.min_hero_wood_coat_weight,
                        "min_specular": th.min_hero_wood_specular,
                        "min_anisotropic": th.min_hero_wood_anisotropic,
                        "min_tex_width": th.min_hero_wood_tex_width,
                        "max_roughness_min": th.max_hero_wood_roughness_min,
                    },
                )
            )

    # G14 (Pre-render): Ban procedural/low-poly block soft furniture AND floating sub-parts (>15mm air gap)
    soft_assemblies = snapshot.get("soft_furniture_assemblies", {})
    category_mins = (
        ("bed", th.min_bed_assembly_verts),
        ("sofa", th.min_sofa_assembly_verts),
        ("curtain", th.min_curtain_assembly_verts),
        ("armchair", th.min_armchair_verts),
    )
    for cat, min_verts in category_mins:
        info = soft_assemblies.get(cat)
        if not info or int(info.get("object_count", 0)) == 0:
            continue
        total_v = int(info.get("total_verts", 0))
        if total_v < min_verts:
            violations.append(
                GateViolation(
                    code="G14_NO_PROCEDURAL_SOFT_FURNITURE",
                    severity="ERROR",
                    target=f"SoftFurniture:{cat}",
                    message=f"Low-poly / procedural '{cat}' assembly detected ({total_v} verts < {min_verts}). Replace with real sculpted high-poly 3D model asset.",
                    observed={"category": cat, "total_verts": total_v, "objects": info.get("objects", [])[:6]},
                    threshold=f">= {min_verts} vertices",
                )
            )

    for flt in snapshot.get("floating_soft_parts", []):
        gap_m = float(flt.get("gap_m", 0.0))
        if gap_m > th.max_floating_gap_m:
            violations.append(
                GateViolation(
                    code="G14_NO_PROCEDURAL_SOFT_FURNITURE",
                    severity="ERROR",
                    target=f"FloatingPart:{flt.get('object', 'unknown')}",
                    message=f"Floating furniture/soft-furnishing sub-part detected ({gap_m*1000:.1f}mm air gap above support '{flt.get('support')}').",
                    observed=flt,
                    threshold=f"gap_m <= {th.max_floating_gap_m}m (15mm)",
                )
            )

    # ------------------------------------------------------------------
    # G15: No 90-degree mathematical razor edges, flat scalar roughness, or glass-refraction sheer
    # ------------------------------------------------------------------
    checks.append("G15_NO_RAZOR_EDGES_AND_FLAT_ROUGHNESS")
    hard_bevel_audit = snapshot.get("hard_surface_bevel_audit", [])
    for item in hard_bevel_audit:
        has_mod = bool(item.get("has_bevel_modifier", False))
        has_sh = bool(item.get("has_shader_bevel", False))
        if not (has_mod or has_sh):
            violations.append(
                GateViolation(
                    code="G15_NO_RAZOR_EDGES_AND_FLAT_ROUGHNESS",
                    severity="ERROR",
                    target=f"HardSurface:{item.get('object', 'unknown')}",
                    message=(
                        "Architectural hard-surface mesh has razor-sharp 90° edges (neither a "
                        "BEVEL modifier >= 0.5mm nor a ShaderNodeBevel on its material)."
                    ),
                    observed=item,
                    threshold=f"bevel_modifier >= {th.g15_min_bevel_width_m*1000:.1f}mm OR ShaderNodeBevel",
                )
            )

    for frm in snapshot.get("flat_roughness_materials", []):
        if not bool(frm.get("roughness_linked", True)):
            violations.append(
                GateViolation(
                    code="G15_NO_RAZOR_EDGES_AND_FLAT_ROUGHNESS",
                    severity="ERROR",
                    target=f"Material:{frm.get('material', 'unknown')}",
                    message=(
                        "Semi-gloss/glossy architectural material uses an unlinked constant scalar "
                        "Roughness (flat CG sheen). Inject roughness map or micro-smudge variation."
                    ),
                    observed=frm,
                    threshold="Principled BSDF Roughness must be linked to PBR map or smudge overlay",
                )
            )

    for sref in snapshot.get("sheer_refraction_audit", []):
        uses_glass = bool(sref.get("uses_glass_bsdf", False))
        trans_w = float(sref.get("transmission_weight", 0.0))
        if uses_glass or trans_w > th.g15_max_sheer_glass_transmission:
            violations.append(
                GateViolation(
                    code="G15_NO_RAZOR_EDGES_AND_FLAT_ROUGHNESS",
                    severity="ERROR",
                    target=f"SheerMaterial:{sref.get('material', 'unknown')}",
                    message=(
                        "Sheer curtain uses refractive Glass BSDF / Transmission instead of diffusive "
                        "Translucent + weave-pore Transparent transmission (produces plastic cellophane look)."
                    ),
                    observed=sref,
                    threshold=f"uses_glass_bsdf=False AND transmission_weight <= {th.g15_max_sheer_glass_transmission}",
                )
            )

    report = GateReport(
        gate_type="scene",
        passed=len(violations) == 0,
        violations=violations,
        checks_run=checks,
        summary={
            "portal_count": portal_count,
            "fabric_objects_checked": len(snapshot.get("fabric_objects", [])),
            "hero_wood_materials_checked": len(snapshot.get("hero_wood_materials", [])),
            "soft_furniture_categories": sorted(soft_assemblies.keys()),
            "floating_parts_checked": len(snapshot.get("floating_soft_parts", [])),
            "hard_surface_bevels_checked": len(hard_bevel_audit),
            "lights_checked": len(lights),
        },
    )
    if strict and not report.passed:
        raise ArchLuxGateError(report)
    return report


def extract_blender_scene_snapshot(
    scene: Any,
    *,
    scope_name_tokens: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Extract a clean serializable audit snapshot from an open Blender scene."""
    if bpy is None:
        raise RuntimeError("extract_blender_scene_snapshot() requires Blender (bpy).")

    def _in_scope(name: str) -> bool:
        if not scope_name_tokens:
            return True
        low = name.lower()
        return any(tok.lower() in low for tok in scope_name_tokens)

    # 1. High-poly furniture/fabric meshes
    fabric_objects = []
    for obj in bpy.data.objects:
        if obj.type != "MESH" or obj.data is None:
            continue
        if not _in_scope(obj.name):
            continue
        low = obj.name.lower()
        is_furn_fabric = any(
            k in low for k in ("bed", "linen", "pillow", "sofa", "cushion", "crib", "drape")
        )
        if not is_furn_fabric:
            continue
        slots = []
        for mat in obj.data.materials:
            if mat is None:
                continue
            img_cnt = 0
            if mat.use_nodes and mat.node_tree is not None:
                img_cnt = sum(
                    1
                    for n in mat.node_tree.nodes
                    if n.type == "TEX_IMAGE" and getattr(n, "image", None) is not None
                )
            slots.append({"material": mat.name, "image_texture_count": img_cnt})
        fabric_objects.append(
            {
                "name": obj.name,
                "verts": len(obj.data.vertices),
                "material_slots": slots,
            }
        )

    # 2. World backgrounds
    world_bgs = []
    if scene.world and scene.world.use_nodes and scene.world.node_tree:
        for n in scene.world.node_tree.nodes:
            if n.type == "BACKGROUND":
                col_inp = n.inputs.get("Color")
                str_inp = n.inputs.get("Strength")
                # Only audit direct-color backgrounds (not sky-texture driven unlinked defaults)
                if col_inp is not None and not col_inp.is_linked:
                    world_bgs.append(
                        {
                            "name": n.name,
                            "color": [float(c) for c in col_inp.default_value[:3]],
                            "strength": float(str_inp.default_value) if str_inp else 1.0,
                        }
                    )

    # 3. Sheer curtain materials
    sheer_mats = []
    for mat in bpy.data.materials:
        if mat is None or not mat.use_nodes or mat.node_tree is None:
            continue
        if not any(tok in mat.name.lower() for tok in ("sheer", "voile")):
            continue
        cnodes = []
        for n in mat.node_tree.nodes:
            if n.type in ("BSDF_TRANSLUCENT", "BSDF_TRANSPARENT", "BSDF_PRINCIPLED"):
                inp = n.inputs.get("Base Color") or n.inputs.get("Color")
                if inp is not None and not inp.is_linked:
                    cnodes.append(
                        {"node": n.name, "type": n.type, "color": [float(c) for c in inp.default_value[:3]]}
                    )
        sheer_mats.append({"name": mat.name, "color_nodes": cnodes})

    # 4. Lights & Suns
    lights = []
    suns = []
    for obj in bpy.data.objects:
        if obj.type != "LIGHT" or obj.data is None:
            continue
        d = obj.data
        is_portal = bool(getattr(getattr(d, "cycles", None), "is_portal", getattr(d, "is_portal", False)))
        entry = {
            "name": obj.name,
            "type": d.type,
            "energy": float(d.energy),
            "color": [float(c) for c in d.color[:3]],
            "is_portal": is_portal,
            "hide_render": bool(obj.hide_render),
        }
        if d.type == "SUN":
            suns.append(entry)
        elif _in_scope(obj.name) or is_portal:
            lights.append(entry)

    # 5. Throw/blanket matte & micro-relief inspection (for G11)
    throw_materials = []
    throw_tokens = ("cashmere", "throw", "blanket", "waffle", "knit")
    non_textile_tokens = ("plaster", "wall", "stucco", "paint", "ceiling", "drywall", "tile", "stone", "marble", "hpl", "maica", "topmix", "vera", "arborite", "concrete")
    for mat in bpy.data.materials:
        if mat is None or not mat.use_nodes or mat.node_tree is None:
            continue
        mlow = mat.name.lower()
        if any(nt in mlow for nt in non_textile_tokens):
            continue
        if not any(tok in mlow for tok in throw_tokens):
            continue
        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue
        spec_inp = bsdf.inputs.get("Specular IOR Level")
        spec_val = float(spec_inp.default_value) if (spec_inp and not spec_inp.is_linked) else 0.5
        rough_inp = bsdf.inputs.get("Roughness")
        if rough_inp is not None and not rough_inp.is_linked:
            rough_min = float(rough_inp.default_value)
        else:
            # Inspect MapRange To Min feeding Roughness
            mrs = [n for n in nt.nodes if n.type == "MAP_RANGE"]
            rough_min = max(
                (float(n.inputs["To Min"].default_value) for n in mrs if "To Min" in n.inputs),
                default=0.5,
            )
        norm_str = max(
            (float(n.inputs["Strength"].default_value) for n in nt.nodes if n.type == "NORMAL_MAP"),
            default=0.0,
        )
        bump_str = max(
            (float(n.inputs["Strength"].default_value) for n in nt.nodes if n.type == "BUMP"),
            default=0.0,
        )
        throw_materials.append(
            {
                "name": mat.name,
                "roughness_min": rough_min,
                "specular_ior_level": spec_val,
                "normal_strength": norm_str,
                "bump_strength": bump_str,
            }
        )

    # 5b. Hero close-up wood tabletops / consoles inspection (for G13)
    hero_wood_materials = []
    seen_hero_wood: set[tuple[str, str]] = set()
    for obj in bpy.data.objects:
        if obj.type != "MESH" or obj.hide_render:
            continue
        if not is_hero_wood_object_name(obj.name):
            continue
        for slot in obj.material_slots:
            mat = slot.material
            if mat is None or not mat.use_nodes or mat.node_tree is None:
                continue
            if not is_wood_material_name(mat.name):
                continue
            key = (obj.name, mat.name)
            if key in seen_hero_wood:
                continue
            seen_hero_wood.add(key)
            nt = mat.node_tree
            bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                continue
            coat_inp = bsdf.inputs.get("Coat Weight") or bsdf.inputs.get("Clearcoat")
            coat_w = float(coat_inp.default_value) if (coat_inp and not coat_inp.is_linked) else 0.0
            spec_inp = bsdf.inputs.get("Specular IOR Level")
            spec_v = float(spec_inp.default_value) if (spec_inp and not spec_inp.is_linked) else 0.5
            aniso_inp = bsdf.inputs.get("Anisotropic")
            aniso_v = float(aniso_inp.default_value) if (aniso_inp and not aniso_inp.is_linked) else 0.0
            tex_w = max(
                (int(n.image.size[0]) for n in nt.nodes if n.type == "TEX_IMAGE" and n.image is not None and n.image.size[0] > 0),
                default=0,
            )
            rough_inp = bsdf.inputs.get("Roughness")
            if rough_inp is not None and not rough_inp.is_linked:
                r_min = float(rough_inp.default_value)
            else:
                # Inspect MapRange feeding open-pore roughness or detect destructive ADD offset (e.g. V06_RoughAdd >= 0.42)
                pore_mr = nt.nodes.get("ArchLux_OpenPoreRoughRange")
                if pore_mr is not None and "To Min" in pore_mr.inputs:
                    r_min = float(pore_mr.inputs["To Min"].default_value)
                else:
                    add_offsets = [
                        float(n.inputs[1].default_value)
                        for n in nt.nodes
                        if n.type == "MATH" and n.operation == "ADD" and "rough" in n.name.lower() and not n.inputs[1].is_linked
                    ]
                    if add_offsets:
                        r_min = max(add_offsets)
                    else:
                        mrs = [n for n in nt.nodes if n.type == "MAP_RANGE" and "imperf" not in n.name.lower()]
                        r_min = min(
                            (float(n.inputs["To Min"].default_value) for n in mrs if "To Min" in n.inputs),
                            default=0.35,
                        )
            hero_wood_materials.append(
                {
                    "object": obj.name,
                    "name": mat.name,
                    "coat_weight": coat_w,
                    "specular_ior_level": spec_v,
                    "anisotropic": aniso_v,
                    "max_texture_width": tex_w,
                    "roughness_min": r_min,
                }
            )

    # 5c. Soft-furniture high-poly assembly check + floating sub-part collision check (for G14)
    from mathutils import Vector as _Vec

    soft_cat_tokens: dict[str, tuple[str, ...]] = {
        "bed": ("bed_", "bedframe", "mattress", "duvet", "headboard", "pillow", "bedding", "bed_soft"),
        "sofa": ("sofa", "couch", "sectional", "settee", "loveseat"),
        "curtain": ("curtain", "sheer", "voile", "drape"),
        "armchair": ("armchair", "arm_chair", "lounge_chair", "loungechair", "accent_chair"),
    }
    soft_exclude = ("wall", "rail", "rod", "track", "pocket", "light", "led", "pendant", "nightstand", "bench", "rug", "carpet", "table")
    depsgraph = bpy.context.evaluated_depsgraph_get()

    soft_assemblies: dict[str, dict[str, Any]] = {}
    mesh_bboxes: list[tuple[str, float, float, float, float, float, float]] = []

    for obj in bpy.data.objects:
        if obj.type != "MESH" or obj.hide_render or obj.data is None:
            continue
        if not obj.bound_box:
            continue
        corners = [obj.matrix_world @ _Vec(c) for c in obj.bound_box]
        x0, x1 = min(v.x for v in corners), max(v.x for v in corners)
        y0, y1 = min(v.y for v in corners), max(v.y for v in corners)
        z0, z1 = min(v.z for v in corners), max(v.z for v in corners)
        mesh_bboxes.append((obj.name, x0, x1, y0, y1, z0, z1))

        low = obj.name.lower()
        if any(ex in low for ex in soft_exclude):
            continue
        eval_obj = obj.evaluated_get(depsgraph)
        try:
            eval_mesh = eval_obj.to_mesh()
            vcount = len(eval_mesh.vertices) if eval_mesh else len(obj.data.vertices)
            eval_obj.to_mesh_clear()
        except Exception:
            vcount = len(obj.data.vertices)

        for cat, toks in soft_cat_tokens.items():
            if any(t in low for t in toks):
                entry = soft_assemblies.setdefault(cat, {"object_count": 0, "total_verts": 0, "objects": []})
                entry["object_count"] += 1
                entry["total_verts"] += int(vcount)
                entry["objects"].append(obj.name)
                break

    # Floating soft-part check: pillows, cushions, throws, blankets, mattresses, benches, chairs, sofas, vases
    float_check_tokens = ("pillow", "cushion", "throw", "blanket", "duvet", "mattress", "sofa", "armchair", "arm_chair", "bench", "vase", "coffee_table", "side_table", "potted_plant")
    floating_soft_parts: list[dict[str, Any]] = []
    for oname, x0, x1, y0, y1, z0, z1 in mesh_bboxes:
        low = oname.lower()
        if not any(tok in low for tok in float_check_tokens):
            continue
        if any(sk in low for sk in ("wall", "ceiling", "rail", "rod", "pendant", "cord", "light", "led", "sconce", "nightstand", "frame", "art")):
            continue
        # Only flag if raised noticeably off ground (> 2cm)
        if z0 <= 0.02:
            continue
        # Find highest supporting mesh whose XY projection overlaps with at least 15% of object's footprint
        best_support_z = 0.0
        best_support_name = "Floor(z=0)"
        ox = max(x1 - x0, 1e-4)
        oy = max(y1 - y0, 1e-4)
        for sname, sx0, sx1, sy0, sy1, sz0, sz1 in mesh_bboxes:
            if sname == oname:
                continue
            ov_x = min(x1, sx1) - max(x0, sx0)
            ov_y = min(y1, sy1) - max(y0, sy0)
            if ov_x <= 0.0 or ov_y <= 0.0:
                continue
            if (ov_x * ov_y) / (ox * oy) < 0.08:
                continue
            # Support can either sit below z0 OR intersect/cradle the object (sz0 < z0 + 0.05 and sz1 >= z0 - 0.05)
            if sz0 < z0 + 0.04 and sz1 >= z0 - 0.015:
                # Object rests inside or directly on top of this support -> zero air gap
                best_support_z = z0
                best_support_name = sname
                break
            if sz1 < z0 and sz1 > best_support_z:
                best_support_z = sz1
                best_support_name = sname
        gap = max(0.0, z0 - best_support_z)
        if gap > 0.015:
            floating_soft_parts.append(
                {
                    "object": oname,
                    "child_min_z": round(z0, 4),
                    "support": best_support_name,
                    "support_max_z": round(best_support_z, 4),
                    "gap_m": round(gap, 4),
                }
            )

    # 5c. G15 hard-surface micro-chamfer, flat roughness, and diffusive sheer audit
    from archlux.micro_realism import is_hard_surface_arch_object, is_smudge_target_material

    hard_surface_bevel_audit: list[dict[str, Any]] = []
    for obj in scene.objects:
        if obj.type != "MESH" or obj.hide_render or obj.data is None:
            continue
        if not _in_scope(obj.name):
            continue
        if not is_hard_surface_arch_object(obj.name):
            continue
        nv = len(obj.data.vertices)
        if nv < 8 or nv > 12000:
            continue
        has_bevel_mod = any(
            m.type == "BEVEL" and float(getattr(m, "width", 0.0)) >= 0.0005
            for m in obj.modifiers
        )
        has_shader_bevel = False
        for slot in obj.material_slots:
            m = slot.material
            if m and m.use_nodes and m.node_tree:
                if any(n.type == "BEVEL" for n in m.node_tree.nodes):
                    has_shader_bevel = True
                    break
        hard_surface_bevel_audit.append(
            {
                "object": obj.name,
                "verts": nv,
                "has_bevel_modifier": has_bevel_mod,
                "has_shader_bevel": has_shader_bevel,
            }
        )

    flat_roughness_materials: list[dict[str, Any]] = []
    seen_scene_mats: set[str] = set()
    for obj in scene.objects:
        if obj.type != "MESH" or obj.hide_render:
            continue
        for slot in obj.material_slots:
            m = slot.material
            if m is None or m.name in seen_scene_mats or not m.use_nodes or not m.node_tree:
                continue
            seen_scene_mats.add(m.name)
            if not is_smudge_target_material(m.name):
                continue
            bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                continue
            r_in = bsdf.inputs.get("Roughness")
            if r_in is None:
                continue
            if not r_in.is_linked and float(r_in.default_value) < 0.65:
                flat_roughness_materials.append(
                    {
                        "material": m.name,
                        "roughness_linked": False,
                        "roughness_value": round(float(r_in.default_value), 3),
                    }
                )

    sheer_refraction_audit: list[dict[str, Any]] = []
    for m in bpy.data.materials:
        if m is None or not m.use_nodes or not m.node_tree:
            continue
        if not any(tok in m.name.lower() for tok in ("sheer", "voile")):
            continue
        uses_glass = any(n.type == "BSDF_GLASS" for n in m.node_tree.nodes)
        trans_w = 0.0
        bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is not None:
            tw = bsdf.inputs.get("Transmission Weight") or bsdf.inputs.get("Transmission")
            if tw is not None and not tw.is_linked:
                trans_w = float(tw.default_value)
        sheer_refraction_audit.append(
            {
                "material": m.name,
                "uses_glass_bsdf": uses_glass,
                "transmission_weight": round(trans_w, 3),
            }
        )

    # 6. Cycles & Compositor state
    vl = bpy.context.view_layer
    comp_tree = getattr(scene, "compositing_node_group", None)
    if comp_tree is None and getattr(scene, "use_nodes", False):
        comp_tree = getattr(scene, "node_tree", None)

    denoise_nodes = (
        sum(1 for n in comp_tree.nodes if n.type == "DENOISE")
        if comp_tree is not None
        else 0
    )

    return {
        "fabric_objects": fabric_objects,
        "world_backgrounds": world_bgs,
        "sheer_materials": sheer_mats,
        "throw_materials": throw_materials,
        "hero_wood_materials": hero_wood_materials,
        "soft_furniture_assemblies": soft_assemblies,
        "floating_soft_parts": floating_soft_parts,
        "hard_surface_bevel_audit": hard_surface_bevel_audit,
        "flat_roughness_materials": flat_roughness_materials,
        "sheer_refraction_audit": sheer_refraction_audit,
        "sun_lights": suns,
        "lights": lights,
        "render_config": {
            "engine": scene.render.engine,
            "cycles_beauty_denoising": bool(scene.cycles.use_denoising),
        },
        "compositor": {
            "active": comp_tree is not None,
            "node_group": comp_tree.name if comp_tree is not None else None,
            "denoise_nodes": denoise_nodes,
            "diffuse_color_pass_enabled": bool(getattr(vl, "use_pass_diffuse_color", False)),
            "denoising_store_passes": bool(
                getattr(getattr(vl, "cycles", None), "denoising_store_passes", False)
            ),
        },
    }


def lint_blender_scene(
    scene: Any,
    *,
    thresholds: SceneLintThresholds | None = None,
    scope_name_tokens: Sequence[str] | None = None,
    strict: bool = True,
) -> GateReport:
    """Run deterministic hard-gate checks G1–G4 directly inside Blender."""
    snap = extract_blender_scene_snapshot(scene, scope_name_tokens=scope_name_tokens)
    return lint_scene_snapshot(snap, thresholds=thresholds, strict=strict)


def lint_srgb_array(
    srgb: np.ndarray,
    *,
    label: str = "render",
    thresholds: ImageLintThresholds | None = None,
    strict: bool = True,
) -> GateReport:
    """
    Run deterministic post-render delivery hard-gate checks G5–G8 on an sRGB
    float32 array in [0, 1]. Raises `ArchLuxGateError` if any rule fails and
    `strict=True`.
    """
    from archlux.evolver import evaluate_srgb_array

    th = thresholds or ImageLintThresholds()
    sc = evaluate_srgb_array(srgb)
    m = sc.metrics
    violations: list[GateViolation] = []
    checks = [
        "G5_DAYTIME_HIGHLIGHT_NOT_GREY_CAPPED",
        "G6_NO_GLOBAL_YELLOW_WASH",
        "G7_GROUNDED_CONTACT_SHADOWS",
        "G8_TEXTURE_NOT_WAX_SMEARED",
        "G9_WARM_LED_CHAMPAGNE_CHROMA",
        "G10_SHEER_CORE_FOLD_MODULATION",
        "G12_NO_SHADOW_BLACK_CRUSH",
    ]

    # G5: Daytime highlights must not be grey-capped <= 0.94
    if m["luma_p995"] < th.min_highlight_p995 or m["luma_p99"] < th.min_highlight_p99:
        violations.append(
            GateViolation(
                code="G5_DAYTIME_HIGHLIGHT_NOT_GREY_CAPPED",
                severity="ERROR",
                target=label,
                message="Daytime highlights/window sheer are artificially crushed to dim grey instead of breathing naturally to 0.97–1.00 white.",
                observed={"luma_p99": m["luma_p99"], "luma_p995": m["luma_p995"]},
                threshold={"min_p99": th.min_highlight_p99, "min_p995": th.min_highlight_p995},
            )
        )

    # G6: Zero global amber/yellow soup cast on bright daylight surfaces
    if m["highlight_rb_bias"] > th.max_highlight_rb_bias:
        violations.append(
            GateViolation(
                code="G6_NO_GLOBAL_YELLOW_WASH",
                severity="ERROR",
                target=label,
                message="Severe global yellow/amber wash detected across bright architectural surfaces (missing cool 6400K skylight separation).",
                observed={"highlight_rb_bias": m["highlight_rb_bias"]},
                threshold=f"<= {th.max_highlight_rb_bias}",
            )
        )

    # G7: Contact shadow depth & grounding
    if m["luma_p02"] > th.max_shadow_floor_p02 or m["lower_contact_contrast"] < th.min_lower_contact_contrast:
        violations.append(
            GateViolation(
                code="G7_GROUNDED_CONTACT_SHADOWS",
                severity="ERROR",
                target=label,
                message="Washed-out contact shadows detected (furniture appears to float due to excessive interior fill lighting).",
                observed={"luma_p02": m["luma_p02"], "lower_contact_contrast": m["lower_contact_contrast"]},
                threshold={
                    "max_p02": th.max_shadow_floor_p02,
                    "min_lower_contrast": th.min_lower_contact_contrast,
                },
            )
        )

    # G8: Texture micro-detail pore preservation (anti-wax smear check)
    if m["hf_laplacian_rms"] < th.min_hf_laplacian_rms:
        violations.append(
            GateViolation(
                code="G8_TEXTURE_NOT_WAX_SMEARED",
                severity="ERROR",
                target=label,
                message="Excessive high-frequency detail loss detected (beauty-pass denoiser wax smear).",
                observed={"hf_laplacian_rms": m["hf_laplacian_rms"]},
                threshold=f">= {th.min_hf_laplacian_rms}",
            )
        )

    # G9 (Post-render): Warm architectural LED wall wash must read creamy champagne, NOT coral/salmon orange!
    if m["coral_wash_pct"] > th.max_coral_wash_pct or m["warm_wall_p95_sat"] > th.max_warm_wall_p95_sat:
        violations.append(
            GateViolation(
                code="G9_WARM_LED_CHAMPAGNE_CHROMA",
                severity="ERROR",
                target=label,
                message="Hyper-saturated coral/salmon orange LED wall wash detected (calibrate cove/accent LEDs to creamy champagne CRI warm-white).",
                observed={
                    "coral_wash_pct": m["coral_wash_pct"],
                    "warm_wall_p95_sat": m["warm_wall_p95_sat"],
                },
                threshold={
                    "max_coral_wash_pct": th.max_coral_wash_pct,
                    "max_warm_wall_p95_sat": th.max_warm_wall_p95_sat,
                },
            )
        )

    # G10 (Post-render): Daytime window sheer highlight core must retain subtle vertical pleat folds (never a dead-flat 1.000 white block!)
    if m["pct_luminous_94"] >= th.min_window_zone_pct_for_g10:
        if (
            m["dead_flat_white_pct"] > th.max_dead_flat_white_pct
            or m["dead_flat_white_share"] > th.max_dead_flat_white_share
            or m["lum_zone_horiz_grad"] < th.min_lum_zone_horiz_grad
        ):
            violations.append(
                GateViolation(
                    code="G10_SHEER_CORE_FOLD_MODULATION",
                    severity="ERROR",
                    target=label,
                    message="Daytime window sheer core is dead-flat clipped 1.000 white, wiping out subtle 3-6% vertical sheer pleat folds.",
                    observed={
                        "pct_luminous_94": m["pct_luminous_94"],
                        "dead_flat_white_pct": m["dead_flat_white_pct"],
                        "dead_flat_white_share": m["dead_flat_white_share"],
                        "lum_zone_horiz_grad": m["lum_zone_horiz_grad"],
                    },
                    threshold={
                        "max_dead_flat_white_pct": th.max_dead_flat_white_pct,
                        "max_dead_flat_white_share": th.max_dead_flat_white_share,
                        "min_lum_zone_horiz_grad": th.min_lum_zone_horiz_grad,
                    },
                )
            )

    # G12 (Post-render): dark timber / bronze / leather must not collapse into dead-black ink blocks
    if (
        m.get("pct_luma_below_002", 0.0) > th.max_pct_luma_below_002
        or m.get("dead_black_tile_pct", 0.0) > th.max_dead_black_tile_pct
    ):
        violations.append(
            GateViolation(
                code="G12_NO_SHADOW_BLACK_CRUSH",
                severity="ERROR",
                target=label,
                message="Shadow black-crush: dark cabinetry/slats/furniture collapsed to dead-black ink (grain and slat relief lost). Use archlux.vfb shadow_lift, remove stacked toe/contrast.",
                observed={
                    "pct_luma_below_002": m.get("pct_luma_below_002"),
                    "dead_black_tile_pct": m.get("dead_black_tile_pct"),
                },
                threshold={
                    "max_pct_luma_below_002": th.max_pct_luma_below_002,
                    "max_dead_black_tile_pct": th.max_dead_black_tile_pct,
                },
            )
        )

    report = GateReport(
        gate_type="image",
        passed=len(violations) == 0,
        violations=violations,
        checks_run=checks,
        summary={
            "total_score": sc.total_score,
            "metrics": m,
        },
    )
    if strict and not report.passed:
        raise ArchLuxGateError(report)
    return report


def lint_black_crush_vs_albedo(
    srgb: np.ndarray,
    diffuse_color_linear: np.ndarray,
    *,
    label: str = "render",
    thresholds: ImageLintThresholds | None = None,
    strict: bool = True,
) -> GateReport:
    """
    G12 (albedo-aware variant). ``diffuse_color_linear`` is the raw, un-denoised ``Diffuse Color`` pass
    (same HxW as ``srgb``). Pixels whose material is NOT near-black (albedo luma >= ``min_albedo_luma_linear``)
    but whose delivered sRGB luma is < 0.02 were crushed by the display transform, not by the scene.
    """
    th = thresholds or ImageLintThresholds()
    img = np.clip(srgb, 0.0, 1.0).astype(np.float32)
    alb = np.asarray(diffuse_color_linear, dtype=np.float32)
    if alb.shape[:2] != img.shape[:2]:
        raise ValueError(f"albedo {alb.shape[:2]} and image {img.shape[:2]} sizes differ")
    out_l = 0.2126 * img[:, :, 0] + 0.7152 * img[:, :, 1] + 0.0722 * img[:, :, 2]
    alb_l = 0.2126 * alb[:, :, 0] + 0.7152 * alb[:, :, 1] + 0.0722 * alb[:, :, 2]
    mat = alb_l >= th.min_albedo_luma_linear
    pct = float(np.mean(out_l[mat] < 0.02) * 100.0) if np.any(mat) else 0.0
    violations: list[GateViolation] = []
    if pct > th.max_albedo_crush_pct:
        violations.append(
            GateViolation(
                code="G12_NO_SHADOW_BLACK_CRUSH",
                severity="ERROR",
                target=label,
                message="Non-black materials (albedo luma >= 0.02) were crushed below sRGB 0.02 by the display transform.",
                observed={"albedo_crush_pct": round(pct, 3), "material_pixels_pct": round(float(np.mean(mat) * 100.0), 2)},
                threshold={"max_albedo_crush_pct": th.max_albedo_crush_pct},
            )
        )
    report = GateReport(
        gate_type="image_albedo",
        passed=not violations,
        violations=violations,
        checks_run=["G12_NO_SHADOW_BLACK_CRUSH"],
        summary={"albedo_crush_pct": round(pct, 3)},
    )
    if strict and not report.passed:
        raise ArchLuxGateError(report)
    return report


def lint_image_file(
    image_path: str | Path,
    *,
    thresholds: ImageLintThresholds | None = None,
    strict: bool = True,
) -> GateReport:
    """Load an sRGB PNG/WebP/JPG deliverable and enforce post-render hard gates G5–G8."""
    p = Path(image_path)
    if not p.is_file():
        raise FileNotFoundError(f"Image not found: {p}")
    arr = np.asarray(Image.open(p).convert("RGB"), dtype=np.float32) / 255.0
    return lint_srgb_array(arr, label=p.name, thresholds=thresholds, strict=strict)


def lint_blend_file_via_subprocess(
    blend_path: str | Path,
    *,
    blender_bin: str = "blender",
    require_multipass: bool = True,
) -> tuple[int, dict[str, Any]]:
    """
    Invoke headless Blender to run `lint_blender_scene` on any `.blend` file.
    Returns `(exit_code, parsed_report_dict)` where `exit_code == 1` on any violation.
    """
    repo_root = str(Path(__file__).resolve().parent.parent)
    py_expr = (
        f"import json, sys; sys.path.insert(0, {repo_root!r}); "
        "import bpy; from archlux.lint_gate import lint_blender_scene, SceneLintThresholds; "
        f"rep = lint_blender_scene(bpy.context.scene, thresholds=SceneLintThresholds(require_multipass_compositor={require_multipass!r}), strict=False); "
        "print('__ARCHLUX_GATE_JSON__' + json.dumps(rep.to_dict())); "
        "sys.exit(0 if rep.passed else 1)"
    )
    proc = subprocess.run(
        [blender_bin, "-b", str(Path(blend_path).resolve()), "--python-expr", py_expr],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    marker = "__ARCHLUX_GATE_JSON__"
    for line in proc.stdout.splitlines():
        if marker in line:
            payload = json.loads(line.split(marker, 1)[1].strip())
            return (0 if payload.get("passed") else 1), payload
    return 1, {"passed": False, "error": (proc.stderr or proc.stdout)[-800:]}


# ---------------------------------------------------------------------------
# G16 & G17 (v0.5.0) — Architectural Plan, MEP Construction Rules & Reconciliation
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PlanLintThresholds:
    """Deterministic engineering thresholds for G16 (MEP) & G17 (CAD/Clearance) gates."""

    # G16 — MEP construction rules
    min_wet_outlet_z_m: float = 1.20
    min_wet_horizontal_clearance_m: float = 0.60
    min_drainage_slope_pct: float = 1.0
    min_power_data_separation_m: float = 0.10
    # G17 — Calibration, dimension chains, walkways & door swing collisions
    max_calibration_error_pct: float = 1.5
    max_chain_closure_error_m: float = 0.015
    min_walkway_clearance_m: float = 0.85


def lint_mep_layout(
    plan: Any,
    mep_layout: Any,
    *,
    thresholds: PlanLintThresholds | None = None,
    strict: bool = True,
) -> GateReport:
    """
    G16 Hard Gate: enforce MEP construction rules on an ``ArchitecturalPlan`` + ``MEPLayout``:
      * No light switches behind hinged door swing arcs
      * No wet-zone outlets below 1,200mm, without IP44 splash cover, or < 600mm from shower/tub
      * No drainage lines with gravity slope < 1.0%
      * No unshielded parallel power + data/ELV runs closer than 100mm
    """
    from archlux.mep_router import audit_mep_construction_rules

    th = thresholds or PlanLintThresholds()
    raw = audit_mep_construction_rules(
        plan,
        mep_layout,
        min_wet_outlet_z_m=th.min_wet_outlet_z_m,
        min_wet_horizontal_clearance_m=th.min_wet_horizontal_clearance_m,
        min_drainage_slope_pct=th.min_drainage_slope_pct,
        min_power_data_separation_m=th.min_power_data_separation_m,
    )
    violations = [
        GateViolation(
            code="G16_MEP_CONSTRUCTION_RULES",
            severity="ERROR",
            target=item["target"],
            message=f"[{item['rule']}] {item['message']}",
            observed=item.get("observed"),
            threshold=item.get("threshold"),
        )
        for item in raw
    ]
    report = GateReport(
        gate_type="mep",
        passed=len(violations) == 0,
        violations=violations,
        checks_run=["G16_MEP_CONSTRUCTION_RULES"],
        summary={
            "points_checked": len(mep_layout.points),
            "runs_checked": len(mep_layout.runs),
            "length_by_system_m": mep_layout.length_by_system(),
        },
    )
    if strict and not report.passed:
        raise ArchLuxGateError(report)
    return report


def lint_plan_geometry(
    plan: Any,
    *,
    thresholds: PlanLintThresholds | None = None,
    strict: bool = True,
) -> GateReport:
    """
    G17 Hard Gate: enforce drawing scale calibration, dimension-chain closure,
    minimum 850mm walkway clearance, and zero hinged-door swing collisions.
    """
    from archlux.cad_bq import audit_plan_calibration_and_clearance

    th = thresholds or PlanLintThresholds()
    raw = audit_plan_calibration_and_clearance(
        plan,
        max_calibration_error_pct=th.max_calibration_error_pct,
        max_chain_closure_error_m=th.max_chain_closure_error_m,
        min_walkway_clearance_m=th.min_walkway_clearance_m,
    )
    violations = [
        GateViolation(
            code="G17_PLAN_CALIBRATION_AND_CLEARANCE",
            severity="ERROR",
            target=item["target"],
            message=f"[{item['rule']}] {item['message']}",
            observed=item.get("observed"),
            threshold=item.get("threshold"),
        )
        for item in raw
    ]
    report = GateReport(
        gate_type="plan_geometry",
        passed=len(violations) == 0,
        violations=violations,
        checks_run=["G17_PLAN_CALIBRATION_AND_CLEARANCE"],
        summary={
            "rooms_checked": len(plan.rooms),
            "doors_checked": len(plan.doors),
            "furniture_checked": len(plan.furniture),
            "calibrations_checked": len(plan.calibrations),
            "dimension_chains_checked": len(plan.dimension_chains),
        },
    )
    if strict and not report.passed:
        raise ArchLuxGateError(report)
    return report


def lint_architectural_plan(
    plan: Any,
    *,
    mep_layout: Any | None = None,
    thresholds: PlanLintThresholds | None = None,
    strict: bool = True,
) -> GateReport:
    """Run combined v0.5.0 G16 (MEP) + G17 (Calibration/Clearance/Doors) hard gates."""
    from archlux.mep_router import route_mep_for_plan

    mep = mep_layout or route_mep_for_plan(plan)
    r16 = lint_mep_layout(plan, mep, thresholds=thresholds, strict=False)
    r17 = lint_plan_geometry(plan, thresholds=thresholds, strict=False)
    violations = list(r16.violations) + list(r17.violations)
    report = GateReport(
        gate_type="architectural_plan",
        passed=len(violations) == 0,
        violations=violations,
        checks_run=r16.checks_run + r17.checks_run,
        summary={
            "g16_mep": r16.summary,
            "g17_geometry": r17.summary,
        },
    )
    if strict and not report.passed:
        raise ArchLuxGateError(report)
    return report


# ---------------------------------------------------------------------------
# G18 (v0.6 pre-research) — Swatch-to-PBR Physical Energy, Normal & Flatness Gate
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SwatchPBRLintThresholds:
    """Deterministic engineering thresholds for G18 (Swatch-to-PBR physical validity)."""

    max_albedo_p99: float = 0.82
    max_albedo_mean: float = 0.76
    max_normal_unit_error: float = 1e-3
    max_normal_unit_error_u8_mean: float = 0.005
    max_normal_unit_error_u8_max: float = 0.015
    min_normal_nz_mean: float = 0.50
    min_honed_stone_flatness_pct: float = 92.0
    max_honed_stone_vein_height_drop: float = 0.10
    min_honed_stone_vein_edge_nz: float = 0.980
    min_fabric_roughness_p05: float = 0.84
    min_metal_metallic_mean: float = 0.85
    min_fluted_height_std: float = 0.08
    max_fluted_ao_min: float = 0.85
    max_glazed_face_roughness_p10: float = 0.24
    min_plaster_roughness_p10: float = 0.65
    min_plaster_flatness_pct: float = 80.0
    min_terrazzo_flatness_pct: float = 82.0
    min_terrazzo_roughness_spread: float = 0.12
    max_terrazzo_chip_height_drop: float = 0.12
    min_terrazzo_chip_edge_nz: float = 0.975
    max_seamless_albedo_edge_jump: float = 0.08
    max_seamless_normal_edge_jump: float = 0.08
    max_seamless_height_edge_jump: float = 0.08
    max_seamless_edge_to_interior_ratio: float = 3.5
    seamless_edge_ratio_floor: float = 0.035


def lint_swatch_pbr_maps(
    result_or_maps: Any,
    *,
    profile: str | None = None,
    require_seamless: bool | None = None,
    thresholds: SwatchPBRLintThresholds | None = None,
    strict: bool = True,
) -> GateReport:
    """
    G18 Hard Gate (``G18_SWATCH_PBR_ENERGY_AND_FLATNESS``):
      * Physical albedo energy conservation: ``p99 <= 0.82`` and ``mean <= 0.76``
      * Tangent-space OpenGL normal map unit-vector accuracy (``< 1e-3`` on float
        normal maps; bounded quantization tolerance on 8-bit PNG reload) & ``nz > 0``
      * ``honed_stone_porcelain`` explicit vein-depth suppression (macro flatness
        ``>= 92%`` and zero fake craters/cliffs along dark mineral veins)
      * ``woven_fabric_boucle`` ultra-matte roughness alignment (``G11``)
      * ``brushed_metal_anodized`` high metallic conductance
      * Seamless tile boundary continuity across top/bottom & left/right edges
        when ``require_seamless=True``
    """
    from archlux.swatch_pbr import MaterialProfile, SwatchPBRResult, compute_swatch_pbr_metrics, resolve_profile

    th = thresholds or SwatchPBRLintThresholds()
    is_u8_normal = False

    if isinstance(result_or_maps, SwatchPBRResult):
        prof = resolve_profile(profile) if profile is not None else result_or_maps.profile
        seamless_req = bool(result_or_maps.seamless) if require_seamless is None else bool(require_seamless)
        alb = np.asarray(result_or_maps.albedo, dtype=np.float32)
        nxyz = np.asarray(result_or_maps.normal_xyz, dtype=np.float32)
        rgh = np.asarray(result_or_maps.roughness, dtype=np.float32)
        met = np.asarray(result_or_maps.metallic, dtype=np.float32)
        ao_a = np.asarray(result_or_maps.ao, dtype=np.float32)
        hgt = np.asarray(result_or_maps.height, dtype=np.float32)
    elif isinstance(result_or_maps, dict):
        prof = resolve_profile(profile or "matte_wood_laminate")
        seamless_req = bool(require_seamless) if require_seamless is not None else False
        alb_raw = np.asarray(result_or_maps["albedo"])
        alb = (alb_raw.astype(np.float32) / 255.0) if alb_raw.dtype == np.uint8 else alb_raw.astype(np.float32)

        if "normal_xyz" in result_or_maps and result_or_maps["normal_xyz"] is not None:
            nxyz = np.asarray(result_or_maps["normal_xyz"], dtype=np.float32)
        else:
            ngl_raw = np.asarray(result_or_maps["normal_gl"])
            if ngl_raw.dtype == np.uint8:
                is_u8_normal = True
                ngl = ngl_raw.astype(np.float32) / 255.0
            else:
                ngl = ngl_raw.astype(np.float32)
            nxyz = ngl * 2.0 - 1.0

        def _norm01(key: str, default_val: float) -> np.ndarray:
            if key not in result_or_maps or result_or_maps[key] is None:
                return np.full(alb.shape[:2], default_val, dtype=np.float32)
            raw = np.asarray(result_or_maps[key])
            if raw.ndim == 3:
                raw = raw[..., 0]
            return (raw.astype(np.float32) / 255.0) if raw.dtype == np.uint8 else raw.astype(np.float32)

        rgh = _norm01("roughness", 0.5)
        met = _norm01("metallic", 0.0)
        ao_a = _norm01("ao", 1.0)
        hgt = _norm01("height", 0.5)
    else:
        raise TypeError("result_or_maps must be a SwatchPBRResult or dict of map arrays")

    metrics = compute_swatch_pbr_metrics(alb, nxyz, rgh, met, ao_a, hgt)
    violations: list[GateViolation] = []
    code = "G18_SWATCH_PBR_ENERGY_AND_FLATNESS"

    # 1. Physical Albedo Energy Conservation (p99 <= 0.82 and mean <= 0.76)
    if metrics["albedo_p99"] > th.max_albedo_p99 or metrics["albedo_mean"] > th.max_albedo_mean:
        violations.append(
            GateViolation(
                code=code,
                severity="ERROR",
                target=f"Albedo:{prof.value}",
                message="Swatch albedo violates physical energy-conservation ceiling (p99 <= 0.82, mean <= 0.76).",
                observed={"albedo_p99": metrics["albedo_p99"], "albedo_mean": metrics["albedo_mean"]},
                threshold={"max_albedo_p99": th.max_albedo_p99, "max_albedo_mean": th.max_albedo_mean},
            )
        )

    # 2. Normal Map Unit-Vector Normalization & Positive Hemisphere
    nz_min = float(np.min(nxyz[..., 2]))
    if is_u8_normal:
        unit_bad = (
            metrics["normal_unit_error_mean"] > th.max_normal_unit_error_u8_mean
            or metrics["normal_unit_error_max"] > th.max_normal_unit_error_u8_max
        )
        unit_thresh: Any = {
            "u8_mean": th.max_normal_unit_error_u8_mean,
            "u8_max": th.max_normal_unit_error_u8_max,
        }
    else:
        unit_bad = metrics["normal_unit_error_max"] >= th.max_normal_unit_error
        unit_thresh = f"< {th.max_normal_unit_error}"

    if unit_bad or metrics["normal_nz_mean"] < th.min_normal_nz_mean or nz_min <= 0.0:
        violations.append(
            GateViolation(
                code=code,
                severity="ERROR",
                target=f"NormalGL:{prof.value}",
                message="Tangent-space normal map failed unit-vector normalization or positive-Z hemisphere check.",
                observed={
                    "unit_error_max": metrics["normal_unit_error_max"],
                    "unit_error_mean": metrics["normal_unit_error_mean"],
                    "nz_mean": metrics["normal_nz_mean"],
                    "nz_min": round(nz_min, 5),
                },
                threshold={"unit_error": unit_thresh, "min_nz_mean": th.min_normal_nz_mean, "nz_min": "> 0.0"},
            )
        )

    # 3. Profile-Specific Physics Rules
    if prof == MaterialProfile.HONED_STONE_PORCELAIN:
        if metrics["normal_flatness_pct"] < th.min_honed_stone_flatness_pct:
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target="HonedStone:Flatness",
                    message="Honed stone/porcelain macro normal flatness fell below 92% (excessive fake surface bumps).",
                    observed={"normal_flatness_pct": metrics["normal_flatness_pct"]},
                    threshold=f">= {th.min_honed_stone_flatness_pct}%",
                )
            )
        if metrics["vein_area_pct"] >= 1.0 and (
            metrics["vein_height_drop"] > th.max_honed_stone_vein_height_drop
            or metrics["vein_edge_nz_mean"] < th.min_honed_stone_vein_edge_nz
        ):
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target="HonedStone:VeinSuppression",
                    message="Dark veins on honed stone/porcelain were carved into fake depth pits or steep normal cliffs.",
                    observed={
                        "vein_area_pct": metrics["vein_area_pct"],
                        "vein_height_drop": metrics["vein_height_drop"],
                        "vein_edge_nz_mean": metrics["vein_edge_nz_mean"],
                    },
                    threshold={
                        "max_vein_height_drop": th.max_honed_stone_vein_height_drop,
                        "min_vein_edge_nz": th.min_honed_stone_vein_edge_nz,
                    },
                )
            )

    if prof == MaterialProfile.WOVEN_FABRIC_BOUCLE:
        if metrics["roughness_p05"] < th.min_fabric_roughness_p05:
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target="WovenFabric:RoughnessG11",
                    message="Woven fabric roughness dropped below G11 ultra-matte threshold (risk of synthetic satin sheen).",
                    observed={"roughness_p05": metrics["roughness_p05"], "roughness_min": metrics["roughness_min"]},
                    threshold=f"p05 >= {th.min_fabric_roughness_p05}",
                )
            )

    if prof == MaterialProfile.BRUSHED_METAL_ANODIZED:
        if metrics["metallic_mean"] < th.min_metal_metallic_mean:
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target="BrushedMetal:Metallic",
                    message="Brushed/anodized metal metallic map fell below physical conductor floor.",
                    observed={"metallic_mean": metrics["metallic_mean"]},
                    threshold=f">= {th.min_metal_metallic_mean}",
                )
            )

    if prof == MaterialProfile.FLUTED_WOOD_SLATS:
        h_std = float(np.std(hgt))
        ao_min = float(np.min(ao_a))
        if h_std < th.min_fluted_height_std or ao_min > th.max_fluted_ao_min:
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target="FlutedWood:RibRelief",
                    message="Fluted wood panel lost cross-axis rib height relief or inter-flute valley AO.",
                    observed={"height_std": round(h_std, 4), "ao_min": round(ao_min, 4)},
                    threshold={
                        "min_height_std": th.min_fluted_height_std,
                        "max_ao_min": th.max_fluted_ao_min,
                    },
                )
            )

    if prof == MaterialProfile.GLAZED_CERAMIC_TILE:
        r_p10 = float(np.percentile(rgh, 10))
        if r_p10 > th.max_glazed_face_roughness_p10:
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target="GlazedCeramic:GlossyFace",
                    message="Glazed ceramic tile face roughness exceeded glossy glaze ceiling (chalky matte washout).",
                    observed={"roughness_p10": round(r_p10, 4)},
                    threshold=f"p10 <= {th.max_glazed_face_roughness_p10}",
                )
            )

    if prof == MaterialProfile.LIME_PLASTER_MICROCEMENT:
        r_p10 = float(np.percentile(rgh, 10))
        if r_p10 < th.min_plaster_roughness_p10 or metrics["normal_flatness_pct"] < th.min_plaster_flatness_pct:
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target="LimePlaster:MineralMatte",
                    message="Lime plaster/microcement became overly glossy or noisy/gravel-bumped.",
                    observed={
                        "roughness_p10": round(r_p10, 4),
                        "normal_flatness_pct": metrics["normal_flatness_pct"],
                    },
                    threshold={
                        "min_roughness_p10": th.min_plaster_roughness_p10,
                        "min_flatness_pct": th.min_plaster_flatness_pct,
                    },
                )
            )

    if prof == MaterialProfile.TERRAZZO_PEBBLE_AGGREGATE:
        r_spread = float(np.percentile(rgh, 90) - np.percentile(rgh, 10))
        chip_crater = metrics["vein_area_pct"] >= 1.0 and (
            metrics["vein_height_drop"] > th.max_terrazzo_chip_height_drop
            or metrics["vein_edge_nz_mean"] < th.min_terrazzo_chip_edge_nz
        )
        if (
            metrics["normal_flatness_pct"] < th.min_terrazzo_flatness_pct
            or r_spread < th.min_terrazzo_roughness_spread
            or chip_crater
        ):
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target="Terrazzo:ChipFlatnessAndDualRoughness",
                    message="Honed terrazzo either carved dark aggregate chips into pits or lost chip-vs-matrix roughness contrast.",
                    observed={
                        "normal_flatness_pct": metrics["normal_flatness_pct"],
                        "roughness_p90_minus_p10": round(r_spread, 4),
                        "vein_height_drop": metrics["vein_height_drop"],
                        "vein_edge_nz_mean": metrics["vein_edge_nz_mean"],
                    },
                    threshold={
                        "min_flatness_pct": th.min_terrazzo_flatness_pct,
                        "min_roughness_spread": th.min_terrazzo_roughness_spread,
                        "max_chip_height_drop": th.max_terrazzo_chip_height_drop,
                        "min_chip_edge_nz": th.min_terrazzo_chip_edge_nz,
                    },
                )
            )

    # 4. Seamless Tile Boundary Continuity (when make_seamless=True)
    if seamless_req:
        se = metrics["seamless_edge"]
        for map_key, abs_lim in (
            ("albedo", th.max_seamless_albedo_edge_jump),
            ("normal_gl", th.max_seamless_normal_edge_jump),
            ("height", th.max_seamless_height_edge_jump),
        ):
            edge_val = float(se[map_key]["max_edge"])
            int_step = float(se[map_key]["interior_step"])
            rel_lim = max(th.seamless_edge_ratio_floor, th.max_seamless_edge_to_interior_ratio * int_step)
            eff_abs_lim = min(0.14, max(abs_lim, 1.85 * int_step))
            if edge_val > eff_abs_lim or edge_val > rel_lim:
                violations.append(
                    GateViolation(
                        code=code,
                        severity="ERROR",
                        target=f"SeamlessBoundary:{map_key}",
                        message=f"Tile boundary discontinuity on '{map_key}' exceeds seamless quilting threshold.",
                        observed=se[map_key],
                        threshold={"abs_max": round(eff_abs_lim, 5), "rel_max": round(rel_lim, 5)},
                    )
                )

    report = GateReport(
        gate_type="swatch_pbr",
        passed=len(violations) == 0,
        violations=violations,
        checks_run=[code],
        summary={
            "profile": prof.value,
            "require_seamless": seamless_req,
            "metrics": metrics,
        },
    )
    if strict and not report.passed:
        raise ArchLuxGateError(report)
    return report


def lint_swatch_pbr_dir(
    out_dir: str | Path,
    *,
    profile: str,
    require_seamless: bool = False,
    thresholds: SwatchPBRLintThresholds | None = None,
    strict: bool = True,
) -> GateReport:
    """Load an exported 6-map Swatch-to-PBR directory and enforce G18 hard gate."""
    base = Path(out_dir)
    required = {
        "albedo": ("albedo.png", "RGB"),
        "normal_gl": ("normal_gl.png", "RGB"),
        "roughness": ("roughness.png", "L"),
        "metallic": ("metallic.png", "L"),
        "ao": ("ao.png", "L"),
        "height": ("height.png", "L"),
    }
    maps: dict[str, np.ndarray] = {}
    for key, (fname, mode) in required.items():
        p = base / fname
        if not p.is_file():
            raise FileNotFoundError(f"Missing required PBR map '{fname}' in {base}")
        maps[key] = np.asarray(Image.open(p).convert(mode))
    return lint_swatch_pbr_maps(
        maps,
        profile=profile,
        require_seamless=require_seamless,
        thresholds=thresholds,
        strict=strict,
    )


# G19 & G20 — CPU-only export checks
def _export_report(gate_type, code, violations, summary, strict):
    report = GateReport(gate_type, not violations, violations, [code], summary)
    if strict and not report.passed:
        raise ArchLuxGateError(report)
    return report


def lint_lightmap_atlas(path: str | Path, *, strict: bool = True) -> GateReport:
    """G19: check baked UV2 samples and atlas ownership on glTF 2.0 / GLB exports."""
    from archlux._lightmap import Scene, bindings

    code = "G19_LIGHTMAP_ATLAS"
    violations = []
    summary = {"lightmapped_primitives": 0, "uv_pairs": 0, "zero_pairs": 0}

    def fail(target, message):
        violations.append(GateViolation(code, "ERROR", target, message))

    target = Path(path).name
    try:
        scene = Scene(Path(path))
        doc = scene.doc
        instances = {}
        nodes = doc.get("nodes", [])
        parents = {}
        for parent, node in enumerate(nodes):
            for child in node.get("children", []):
                parents[child] = parent
        for node_index, node in enumerate(nodes):
            name = node.get("name", "")
            if "shadowback" in name.lower():
                fail(name, "Remove residual ShadowBack node")
            if "mesh" in node:
                labels = instances.setdefault(node["mesh"], [])
                labels.append(name)
                seen = {node_index}
                while node_index in parents:
                    node_index = parents[node_index]
                    if node_index in seen:
                        raise ValueError("cyclic node hierarchy")
                    seen.add(node_index)
                    labels.append(nodes[node_index].get("name", ""))

        owners = {}
        for i, mesh in enumerate(doc["meshes"]):
            name = mesh.get("name", f"mesh[{i}]")
            if "shadowback" in name.lower():
                fail(name, "Remove residual ShadowBack mesh")
            for j, prim in enumerate(mesh["primitives"]):
                target = f"{name}/primitive[{j}]"
                if "material" not in prim:
                    continue
                index = prim["material"]
                if type(index) is not int or index < 0:
                    raise ValueError("invalid material index")
                names = [name, *instances.get(i, []), prim.get("name", "")]
                mapped, scopes, resources = bindings(doc, doc["materials"][index], names)
                if not mapped:
                    continue
                summary["lightmapped_primitives"] += 1
                if len(scopes) == 1:
                    # Never infer ownership from position in a material or texture list.
                    scope = next(iter(scopes))
                    for key in sorted(resources | {("material", index)}):
                        scopes.add(owners.setdefault(key, scope))
                if len(scopes) > 1:
                    fail(target, "Cross-atlas lightmap binding: " + ", ".join(sorted(scopes)))
                attrs = prim["attributes"]
                if "TEXCOORD_1" not in attrs:
                    fail(target, "Missing TEXCOORD_1 on lightmapped primitive")
                    continue
                uv = scene.uv2(attrs)
                zeros = int(np.count_nonzero((uv == 0).all(axis=1)))
                summary["uv_pairs"] += len(uv)
                summary["zero_pairs"] += zeros
                if zeros:
                    fail(target, f"TEXCOORD_1 contains {zeros} collapsed (0, 0) pair(s)")
                if not np.isfinite(uv).all() or np.any((uv < 0.0005) | (uv > 0.9995)):
                    fail(target, "TEXCOORD_1 must be finite and within [0.0005, 0.9995]")
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError) as exc:
        fail(target, f"Invalid lightmap input: {exc}")
    return _export_report("lightmap_atlas", code, violations, summary, strict)


def lint_shapekey_guard(
    manifest: dict[str, Any] | str | Path, *, strict: bool = True
) -> GateReport:
    """G20: compare intended shape weights, exported dimensions and modifier flags.

    An active key needs evidence of evaluated geometry or a matching exported
    morph weight. Never mutate the source object to make an export pass.
    """
    code = "G20_SHAPEKEY_EXPORT"
    violations = []
    summary = {"objects": 0, "active_shape_keys": 0, "modifiers": 0}

    def fail(target, message):
        violations.append(GateViolation(code, "ERROR", target, message))

    def number(value):
        if type(value) not in (int, float) or not np.isfinite(float(value)):
            raise ValueError("expected a finite number")
        return float(value)

    def flag(value):
        if type(value) is not bool:
            raise ValueError("expected a boolean flag")
        return value

    target = "manifest"
    try:
        if isinstance(manifest, (str, Path)):
            manifest = json.loads(Path(manifest).read_bytes())
        objects = manifest["objects"]
        if not isinstance(objects, list) or not objects:
            raise ValueError("expected a non-empty objects list")
        for obj in objects:
            if not isinstance(obj["name"], str) or not obj["name"].strip():
                raise ValueError("missing object name")
            target = obj["name"]
            if not isinstance(obj["shape_keys"], list) or not isinstance(obj["modifiers"], list):
                raise ValueError("expected shape_keys and modifiers lists")
            summary["objects"] += 1
            evaluated = flag(obj.get("evaluated_mesh", False))
            for key in obj["shape_keys"]:
                if not isinstance(key["name"], str) or not key["name"].strip():
                    raise ValueError("missing shape key name")
                if key["name"] == "Basis":
                    continue
                label = f"{target}/{key['name']}"
                value = number(key["value"])
                expected = number(key.get("expected_value", value))
                if abs(expected) > 1e-6:
                    summary["active_shape_keys"] += 1
                if flag(key.get("mute", False)) and abs(expected) > 1e-6:
                    fail(label, "Active shape key is muted")
                if abs(value - expected) > 1e-6:
                    fail(label, "Current shape weight differs from intended weight")
                if "export_value" in key:
                    if abs(number(key["export_value"]) - expected) > 1e-6:
                        fail(label, "Exported shape weight differs from intended weight")
                elif not evaluated and abs(expected) > 1e-6:
                    fail(label, "Basis snap-back risk: export evaluated geometry or verify the morph weight")
            for modifier in obj["modifiers"]:
                summary["modifiers"] += 1
                if flag(modifier["show_viewport"]) != flag(modifier["show_render"]):
                    fail(f"{target}/{modifier['name']}", "Modifier viewport/render visibility mismatch")
            if "expected_dimensions" in obj or "exported_dimensions" in obj:
                expected_dims = obj["expected_dimensions"]
                actual_dims = obj["exported_dimensions"]
                if any(not isinstance(d, (list, tuple)) or len(d) != 3 for d in (expected_dims, actual_dims)):
                    raise ValueError("expected XYZ dimensions in meters")
                if any(abs(number(a) - number(b)) > 1e-6 for a, b in zip(expected_dims, actual_dims)):
                    fail(target, "Exported dimensions differ from intended dimensions (possible Basis snap-back)")
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        fail(target, f"Invalid export manifest: {exc}")
    return _export_report("shapekey_guard", code, violations, summary, strict)


@dataclass
class StudioExrLintThresholds:
    """Deterministic thresholds for Gate G21 (Multi-Layer Studio EXR Integrity)."""

    max_lightgroup_energy_residual: float = 0.35
    min_lightgroup_mean_luma: float = 1e-4
    min_ao_std: float = 0.005
    max_diffcol_mean_luma: float = 0.85
    min_crypto_matched_coverage: float = 1e-4


def lint_studio_layers(
    layers: Any,
    *,
    label: str = "<studio_layers>",
    thresholds: StudioExrLintThresholds | None = None,
    strict: bool = True,
) -> GateReport:
    """
    G21_MULTIPASS_LIGHTMIX_INTEGRITY — Deterministic CPU audit of a Multi-Layer
    Studio EXR / `StudioLayers` bundle before LightMix and VFB optimization:
      1. Finite radiance across Beauty, LightGroups, Reflect, and Trans passes.
      2. LightGroup energy decomposition integrity (blocks empty LightGroups or
         >35% missing/ungrouped light energy relative to Beauty).
      3. Non-degenerate AO pass (blocks unplugged constant 0.0 or 1.0 AO).
      4. DiffCol physical albedo ceiling (blocks >0.85 mean whitewash).
      5. Cryptomatte IEEE-754 float32 manifest-to-ID match (catches 16-bit
         half-float EXR exports that silently corrupt Cryptomatte hashes).
    """
    from archlux.studio_stack import extract_cryptomatte_mask

    th = thresholds or StudioExrLintThresholds()
    code = "G21_MULTIPASS_LIGHTMIX_INTEGRITY"
    violations: list[GateViolation] = []

    def _luma3(arr: np.ndarray) -> np.ndarray:
        return (0.2126 * arr[:, :, 0] + 0.7152 * arr[:, :, 1] + 0.0722 * arr[:, :, 2]).astype(np.float32)

    beauty = np.asarray(layers.beauty, dtype=np.float32)
    beauty_finite = bool(np.isfinite(beauty).all())
    if not beauty_finite:
        violations.append(
            GateViolation(
                code=code,
                severity="ERROR",
                target=f"{label}:Beauty",
                message="Beauty pass contains NaN or Inf pixels.",
                observed={"finite": False},
                threshold="100% finite float32",
            )
        )
    beauty_luma = _luma3(np.nan_to_num(beauty, nan=0.0, posinf=0.0, neginf=0.0))
    beauty_mean = float(np.mean(beauty_luma))

    # 1. LightGroups check
    lg_dict: dict[str, np.ndarray] = dict(getattr(layers, "lightgroups", {}) or {})
    lg_means: dict[str, float] = {}
    lg_residual: float | None = None
    if not lg_dict:
        violations.append(
            GateViolation(
                code=code,
                severity="ERROR",
                target=f"{label}:LightGroups",
                message="No LG_* LightGroup passes found in StudioLayers bundle.",
                observed={"lightgroup_count": 0},
                threshold=">= 1 LG_* pass",
            )
        )
    else:
        lg_sum = np.zeros_like(beauty, dtype=np.float32)
        for lg_name, lg_arr in lg_dict.items():
            a = np.asarray(lg_arr, dtype=np.float32)
            if not bool(np.isfinite(a).all()):
                violations.append(
                    GateViolation(
                        code=code,
                        severity="ERROR",
                        target=f"{label}:{lg_name}",
                        message=f"LightGroup '{lg_name}' contains NaN or Inf values.",
                        observed={"finite": False},
                        threshold="100% finite float32",
                    )
                )
                a = np.nan_to_num(a, nan=0.0, posinf=0.0, neginf=0.0)
            lg_means[lg_name] = round(float(np.mean(_luma3(a))), 5)
            lg_sum += np.maximum(a, 0.0)

        sum_mean = float(np.mean(_luma3(lg_sum)))
        if sum_mean < th.min_lightgroup_mean_luma:
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target=f"{label}:LightGroups",
                    message="All LG_* LightGroup passes are effectively black/empty.",
                    observed={"sum_mean_luma": round(sum_mean, 6)},
                    threshold=f">= {th.min_lightgroup_mean_luma}",
                )
            )
        elif beauty_mean > th.min_lightgroup_mean_luma:
            lg_residual = abs(beauty_mean - sum_mean) / max(beauty_mean, 1e-5)
            if lg_residual > th.max_lightgroup_energy_residual:
                violations.append(
                    GateViolation(
                        code=code,
                        severity="ERROR",
                        target=f"{label}:LightGroupEnergy",
                        message=(
                            "LightGroup sum diverges from Beauty radiance (unassigned lights or "
                            "missing LightGroup channels)."
                        ),
                        observed={
                            "beauty_mean_luma": round(beauty_mean, 5),
                            "lg_sum_mean_luma": round(sum_mean, 5),
                            "relative_residual": round(lg_residual, 4),
                        },
                        threshold=f"<= {th.max_lightgroup_energy_residual}",
                    )
                )

    # 2. AO pass validity
    ao = getattr(layers, "ao", None)
    ao_summary: dict[str, float] | None = None
    if ao is not None:
        ao_arr = np.asarray(ao, dtype=np.float32)
        if not bool(np.isfinite(ao_arr).all()):
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target=f"{label}:AO",
                    message="AO pass contains NaN or Inf values.",
                    observed={"finite": False},
                    threshold="100% finite in [0, 1]",
                )
            )
        else:
            ao_mean = float(np.mean(ao_arr))
            ao_std = float(np.std(ao_arr))
            ao_summary = {"mean": round(ao_mean, 4), "std": round(ao_std, 4)}
            if ao_std < th.min_ao_std and (ao_mean <= 0.01 or ao_mean >= 0.995):
                violations.append(
                    GateViolation(
                        code=code,
                        severity="ERROR",
                        target=f"{label}:AO",
                        message="AO pass is degenerate (constant black or constant white; likely unplugged).",
                        observed=ao_summary,
                        threshold=f"std >= {th.min_ao_std} or interior range (0.01, 0.995)",
                    )
                )

    # 3. DiffCol albedo sanity
    diff_col = getattr(layers, "diff_col", None)
    diffcol_mean: float | None = None
    if diff_col is not None:
        dc_arr = np.asarray(diff_col, dtype=np.float32)
        if not bool(np.isfinite(dc_arr).all()):
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target=f"{label}:DiffCol",
                    message="DiffCol pass contains NaN or Inf values.",
                    observed={"finite": False},
                    threshold="100% finite",
                )
            )
        else:
            diffcol_mean = float(np.mean(_luma3(dc_arr)))
            if diffcol_mean > th.max_diffcol_mean_luma:
                violations.append(
                    GateViolation(
                        code=code,
                        severity="ERROR",
                        target=f"{label}:DiffCol",
                        message="DiffCol mean albedo exceeds physical ceiling (whitewashed scene).",
                        observed={"diffcol_mean_luma": round(diffcol_mean, 4)},
                        threshold=f"<= {th.max_diffcol_mean_luma}",
                    )
                )

    # 4. Reflect & Trans finiteness
    for opt_name in ("reflect", "trans"):
        opt_arr = getattr(layers, opt_name, None)
        if opt_arr is not None and not bool(np.isfinite(np.asarray(opt_arr, dtype=np.float32)).all()):
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target=f"{label}:{opt_name}",
                    message=f"{opt_name} pass contains NaN or Inf values.",
                    observed={"finite": False},
                    threshold="100% finite",
                )
            )

    # 5. Cryptomatte IEEE-754 float32 manifest match (catches 16-bit half-float truncation)
    crypto_layers = list(getattr(layers, "crypto_layers", []) or [])
    crypto_manifest = dict(getattr(layers, "crypto_manifest", {}) or {})
    crypto_matched_pct: float | None = None
    if crypto_layers and crypto_manifest:
        all_mask = extract_cryptomatte_mask(crypto_layers, crypto_manifest, list(crypto_manifest.keys()))
        matched_cov = float(np.mean(all_mask)) if all_mask is not None else 0.0
        crypto_matched_pct = round(matched_cov * 100.0, 2)
        # Check if layer actually holds non-zero coverage pixels
        has_nonzero_cov = any(
            float(np.max(np.abs(np.asarray(cl, dtype=np.float32)[:, :, 1]))) > 1e-4
            for cl in crypto_layers
            if np.asarray(cl).ndim == 3 and np.asarray(cl).shape[2] >= 2
        )
        if has_nonzero_cov and matched_cov < th.min_crypto_matched_coverage:
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target=f"{label}:Cryptomatte",
                    message=(
                        "Cryptomatte manifest hashes decoded 0% coverage despite active coverage channel "
                        "(likely 16-bit half-float EXR truncation; export 32-bit float32 OpenEXR)."
                    ),
                    observed={
                        "manifest_entries": len(crypto_manifest),
                        "matched_coverage_pct": crypto_matched_pct,
                    },
                    threshold=f">= {th.min_crypto_matched_coverage * 100.0:.2f}%",
                )
            )
    elif crypto_layers and not crypto_manifest:
        violations.append(
            GateViolation(
                code=code,
                severity="ERROR",
                target=f"{label}:Cryptomatte",
                message="CryptoMaterial layers present without Cryptomatte header manifest metadata.",
                observed={"crypto_layers": len(crypto_layers), "manifest_entries": 0},
                threshold="non-empty cryptomatte/*/manifest header",
            )
        )

    summary = {
        "label": label,
        "beauty_mean_luma": round(beauty_mean, 5),
        "lightgroups": lg_means,
        "lightgroup_energy_residual": round(lg_residual, 4) if lg_residual is not None else None,
        "ao": ao_summary,
        "diffcol_mean_luma": round(diffcol_mean, 4) if diffcol_mean is not None else None,
        "cryptomatte_matched_pct": crypto_matched_pct,
    }
    return _export_report("studio_exr", code, violations, summary, strict)


def lint_studio_exr(
    exr_path: str | Path,
    *,
    thresholds: StudioExrLintThresholds | None = None,
    strict: bool = True,
) -> GateReport:
    """Load a Blender 5.2+ Multi-Layer Studio EXR and run Gate G21 on CPU."""
    from archlux.studio_stack import load_multilayer_exr

    layers = load_multilayer_exr(exr_path)
    return lint_studio_layers(
        layers,
        label=Path(exr_path).name,
        thresholds=thresholds,
        strict=strict,
    )


# ---------------------------------------------------------------------------
# G22 (v0.7.0) — Pre-Exposure Optical Finish & CMOS Sensor Realism Gate
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class OpticalRealismLintThresholds:
    """Deterministic thresholds for Gate G22 (Optical & CMOS Sensor Realism)."""

    max_blown_white_pct: float = 0.80
    max_posterized_shadow_tile_pct: float = 4.0
    min_shadow_micro_variance_std: float = 0.0012
    shadow_luma_min: float = 0.012
    shadow_luma_max: float = 0.28
    min_shadow_coverage_pct: float = 2.0
    posterized_tile_max_std: float = 0.0014
    posterized_tile_max_unique_u8: int = 2
    required_receipt_stages: tuple[str, ...] = (
        "dual_bloom_veil",
        "lens_mtf_ca_vignette",
        "cmos_shot_readout_noise",
        "highlight_desat_tonemap",
        "post_sharpen_tpdf_dither",
    )


def lint_optical_sensor_realism(
    image_or_result: Any,
    *,
    optics_receipt: dict[str, Any] | str | Path | None = None,
    label: str = "render",
    thresholds: OpticalRealismLintThresholds | None = None,
    strict: bool = True,
) -> GateReport:
    """
    G22 Hard Gate (``G22_OPTICAL_SENSOR_REALISM``):
      1. Verifies pre-exposure optical finish receipt completeness when
         supplied (or extracted from :class:`archlux.optics.OpticalFinishResult`).
      2. Rejects blown unrolled pure-white RGB ``[255, 255, 255]`` patches
         exceeding ``max_blown_white_pct``.
      3. Rejects sterile posterized zero-variance plastic shadow patches
         (8x8 shadow tiles with flat variance / ``<= 2`` quantized levels) and
         verifies subtle CMOS readout / TPDF shadow micro-grain variance.
    """
    th = thresholds or OpticalRealismLintThresholds()
    code = "G22_OPTICAL_SENSOR_REALISM"
    violations: list[GateViolation] = []

    receipt: dict[str, Any] | None = None
    if isinstance(optics_receipt, (str, Path)):
        raw_rcpt = json.loads(Path(optics_receipt).read_text(encoding="utf-8"))
        receipt = raw_rcpt.get("receipt", raw_rcpt) if isinstance(raw_rcpt, dict) else None
    elif isinstance(optics_receipt, dict):
        receipt = optics_receipt.get("receipt", optics_receipt)

    if isinstance(image_or_result, (str, Path)):
        p = Path(image_or_result)
        if not p.is_file():
            raise FileNotFoundError(f"Image not found: {p}")
        label = p.name if label == "render" else label
        u8 = np.asarray(Image.open(p).convert("RGB"), dtype=np.uint8)
        srgb = u8.astype(np.float32) / 255.0
    elif hasattr(image_or_result, "srgb_u8") and hasattr(image_or_result, "receipt"):
        u8 = np.asarray(image_or_result.srgb_u8, dtype=np.uint8)
        srgb = u8.astype(np.float32) / 255.0
        if receipt is None:
            receipt = dict(image_or_result.receipt)
    else:
        arr = np.asarray(image_or_result)
        if arr.ndim != 3 or arr.shape[2] < 3:
            raise ValueError(f"Expected HxWx3 RGB image array, got shape {arr.shape}")
        arr = arr[..., :3]
        if arr.dtype == np.uint8:
            u8 = arr
            srgb = arr.astype(np.float32) / 255.0
        else:
            srgb = np.clip(arr.astype(np.float32), 0.0, 1.0)
            u8 = np.rint(srgb * 255.0).astype(np.uint8)

    # 1. Optional pre-exposure optical finish receipt verification
    receipt_checked = receipt is not None
    missing_stages: list[str] = []
    if receipt is not None:
        if not bool(receipt.get("pre_exposure_linear", False)):
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target=f"{label}:OpticsReceipt",
                    message="Optical finish receipt indicates post-tonemap SDR hack rather than pre-exposure scene-linear optics.",
                    observed={"pre_exposure_linear": receipt.get("pre_exposure_linear")},
                    threshold="pre_exposure_linear=True",
                )
            )
        stages = set(receipt.get("stages_applied", []) or [])
        missing_stages = [st for st in th.required_receipt_stages if st not in stages]
        if missing_stages:
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target=f"{label}:OpticsReceipt",
                    message=f"Pre-exposure optical pipeline receipt missing mandatory stages: {', '.join(missing_stages)}.",
                    observed={"stages_applied": sorted(stages), "missing": missing_stages},
                    threshold=list(th.required_receipt_stages),
                )
            )

    # 2. Blown unrolled RGB [255, 255, 255] check
    blown_mask = (u8[..., 0] >= 255) & (u8[..., 1] >= 255) & (u8[..., 2] >= 255)
    blown_white_pct = float(np.mean(blown_mask) * 100.0)
    if blown_white_pct > th.max_blown_white_pct:
        violations.append(
            GateViolation(
                code=code,
                severity="ERROR",
                target=f"{label}:BlownWhite",
                message=(
                    f"Blown unrolled [255, 255, 255] white pixels ({blown_white_pct:.2f}%) exceed "
                    "asymptotic highlight shoulder ceiling."
                ),
                observed={"blown_white_pct": round(blown_white_pct, 4)},
                threshold=f"<= {th.max_blown_white_pct}%",
            )
        )

    # 3. Posterized zero-variance plastic shadow patch check (8x8 tiles + high-pass micro-grain)
    luma = (0.2126 * srgb[..., 0] + 0.7152 * srgb[..., 1] + 0.0722 * srgb[..., 2]).astype(np.float32)
    luma_u8 = np.rint(luma * 255.0).astype(np.uint8)
    shadow_mask = (luma >= th.shadow_luma_min) & (luma <= th.shadow_luma_max)
    shadow_coverage_pct = float(np.mean(shadow_mask) * 100.0)

    h, w = luma.shape
    th_n = h // 8
    tw_n = w // 8
    shadow_tiles = 0
    posterized_tiles = 0
    if th_n > 0 and tw_n > 0:
        lf = luma[: th_n * 8, : tw_n * 8].reshape(th_n, 8, tw_n, 8).transpose(0, 2, 1, 3).reshape(-1, 64)
        lu = luma_u8[: th_n * 8, : tw_n * 8].reshape(th_n, 8, tw_n, 8).transpose(0, 2, 1, 3).reshape(-1, 64)
        t_mean = np.mean(lf, axis=1)
        t_std = np.std(lf, axis=1)
        in_shadow = (t_mean >= th.shadow_luma_min) & (t_mean <= th.shadow_luma_max)
        shadow_idx = np.flatnonzero(in_shadow)
        shadow_tiles = int(len(shadow_idx))
        for idx in shadow_idx:
            uniq = int(len(np.unique(lu[idx])))
            if float(t_std[idx]) < th.posterized_tile_max_std or uniq <= th.posterized_tile_max_unique_u8:
                posterized_tiles += 1

    posterized_shadow_tile_pct = (
        (100.0 * posterized_tiles / shadow_tiles) if shadow_tiles > 0 else 0.0
    )

    # High-pass 3x3 local residual std inside shadow pixels
    pad = np.pad(luma, 1, mode="reflect")
    local_mean = (
        pad[:-2, :-2] + pad[:-2, 1:-1] + pad[:-2, 2:]
        + pad[1:-1, :-2] + pad[1:-1, 1:-1] + pad[1:-1, 2:]
        + pad[2:, :-2] + pad[2:, 1:-1] + pad[2:, 2:]
    ) / 9.0
    hp_resid = luma - local_mean
    shadow_micro_std = float(np.std(hp_resid[shadow_mask])) if np.any(shadow_mask) else 0.0

    if shadow_coverage_pct >= th.min_shadow_coverage_pct:
        if (
            posterized_shadow_tile_pct > th.max_posterized_shadow_tile_pct
            or shadow_micro_std < th.min_shadow_micro_variance_std
        ):
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target=f"{label}:ShadowRealism",
                    message=(
                        "Posterized zero-variance plastic shadow patches detected (missing full-frame "
                        "CMOS readout noise / TPDF dither in dark gradients)."
                    ),
                    observed={
                        "shadow_coverage_pct": round(shadow_coverage_pct, 2),
                        "posterized_shadow_tile_pct": round(posterized_shadow_tile_pct, 2),
                        "shadow_micro_variance_std": round(shadow_micro_std, 6),
                    },
                    threshold={
                        "max_posterized_shadow_tile_pct": th.max_posterized_shadow_tile_pct,
                        "min_shadow_micro_variance_std": th.min_shadow_micro_variance_std,
                    },
                )
            )

    summary = {
        "label": label,
        "receipt_checked": receipt_checked,
        "missing_receipt_stages": missing_stages,
        "blown_white_pct": round(blown_white_pct, 4),
        "shadow_coverage_pct": round(shadow_coverage_pct, 2),
        "shadow_tiles_checked": shadow_tiles,
        "posterized_shadow_tile_pct": round(posterized_shadow_tile_pct, 2),
        "shadow_micro_variance_std": round(shadow_micro_std, 6),
    }
    return _export_report("optical_sensor_realism", code, violations, summary, strict)


# Interior transport and construction gates (v0.8.0).
G23_PATH_GUIDING_GI_TRANSPORT = "G23_PATH_GUIDING_GI_TRANSPORT"
G24_MALAYSIAN_UBBL_TROPICAL_COMPLIANCE = "G24_MALAYSIAN_UBBL_TROPICAL_COMPLIANCE"
G25_ARCHITECTURAL_JUNCTION_DETAILING = "G25_ARCHITECTURAL_JUNCTION_DETAILING"
G26_WET_AREA_DROP_AND_PLINTH = "G26_WET_AREA_DROP_AND_PLINTH"


def _read_spec(value: Any) -> Any:
    if isinstance(value, (str, Path)):
        return json.loads(Path(value).read_text(encoding="utf-8"))
    return value


def _metric(value: Any) -> float:
    if isinstance(value, bool) or not np.isfinite(float(value)):
        raise ValueError("Expected a finite numeric measurement")
    return float(value)


def _count(value: Any) -> int:
    value = _metric(value)
    if value < 0 or not value.is_integer():
        raise ValueError("Expected a non-negative integer count")
    return int(value)


def _check_transport(receipt: dict[str, Any], violations: list[GateViolation]) -> dict[str, Any]:
    def fail(key, message, value, limit):
        violations.append(GateViolation(G23_PATH_GUIDING_GI_TRANSPORT, "ERROR", key, message, value, limit))

    cycles = receipt.get("cycles", receipt)
    if cycles.get("sample_clamp_direct") is None or _metric(cycles["sample_clamp_direct"]) != 0:
        fail(
            "sample_clamp_direct", "Preserve direct sun and photometric lights.", cycles.get("sample_clamp_direct"), 0
        )
    if cycles.get("diffuse_bounces") is None or _metric(cycles["diffuse_bounces"]) < 12:
        fail("diffuse_bounces", "Allow at least 12 diffuse bounces.", cycles.get("diffuse_bounces"), 12)
    for key in ("use_guiding", "use_light_tree"):
        if key in cycles and cycles[key] is not True:
            fail(key, f"Enable {key} when supported.", cycles[key], True)

    albedos = []
    iors = []

    def collect(value, results):
        if isinstance(value, dict):
            value = list(value.values())
        if isinstance(value, (list, tuple, np.ndarray)):
            for entry in value:
                collect(entry, results)
        else:
            results.append(_metric(value))

    for key in ("room_albedos", "diffuse_albedo", "max_diffuse_albedo", "diffuse_albedos"):
        collect(receipt.get(key, []), albedos)
    for key in ("dielectric_ior", "min_dielectric_ior", "dielectric_iors"):
        collect(receipt.get(key, []), iors)
    for mat in receipt.get("materials", []):
        if _metric(mat.get("metallic", 0)) >= 0.999 or mat.get("is_dielectric") is False:
            continue
        collect(mat.get("diffuse_albedo", mat.get("albedo", [])), albedos)
        collect(mat.get("ior", []), iors)
    if albedos and (max(albedos) > 0.78 or min(albedos) < 0):
        fail("diffuse_albedo", "Keep linear diffuse reflectance in [0, 0.78].", [min(albedos), max(albedos)], 0.78)
    if iors and min(iors) < 1.33:
        fail("dielectric_ior", "Architectural dielectrics require IOR >= 1.33.", min(iors), 1.33)

    cove, general = [], []
    collect(receipt.get("cove_kelvin", []), cove)
    collect(receipt.get("downlight_kelvin", []), general)
    portals = 0
    named_portals = set()
    wfr = _metric(receipt.get("aperture_wfr", 0))
    if wfr < 0:
        fail("aperture_wfr", "Window area cannot be negative.", wfr, 0)
    windows = _count(receipt.get("window_count", 0))
    daylit = bool(receipt.get("daylit") or wfr > 0 or windows > 0)
    for light in [*receipt.get("lights", []), *receipt.get("portals", [])]:
        role = str(light.get("role", light.get("name", ""))).lower()
        if light.get("is_window") or "window" in role:
            daylit = True
        if light.get("hide_render"):
            continue
        if light.get("type", "AREA") == "AREA" and light.get("is_portal") is True:
            key = light.get("window_id") or light.get("name")
            if not key or key not in named_portals:
                portals += 1
                named_portals.add(key)
        elif light.get("is_window") or "window" in role:
            fail(light.get("name", "window"), "Convert the window area light to a portal.", False, True)
        if light.get("kelvin") is not None:
            if "cove" in role:
                cove.append(_metric(light["kelvin"]))
            elif "downlight" in role or "general" in role:
                general.append(_metric(light["kelvin"]))
    if not ("lights" in receipt or "portals" in receipt):
        portals = _count(receipt.get("portal_count", 0))
    if daylit and portals < max(1, windows):
        fail(
            "window_portals",
            "Provide an active Cycles area portal at each daylight opening.",
            portals,
            max(1, windows),
        )
    if any(v <= 0 for v in cove + general):
        fail("kelvin", "Color temperatures must be positive.", min(cove + general), "> 0 K")
    if cove and general and max(cove) > min(general):
        fail("cove_kelvin", "Cove lights must be at least as warm as general downlights.", max(cove), min(general))
    return {
        "daylit": daylit,
        "portal_count": portals,
        "max_diffuse_albedo": max(albedos, default=None),
        "min_dielectric_ior": min(iors, default=None),
        "unmeasured": receipt.get("unmeasured", []),
        "unsupported_settings": receipt.get("unsupported_settings", []),
        "device": receipt.get("device"),
    }


def lint_path_guiding_gi_transport(scene_or_receipt: Any, *, strict: bool = True) -> GateReport:
    """G23. Accept a live scene, receipt mapping or JSON file."""
    from archlux.gi_transport import capture_gi_receipt

    violations: list[GateViolation] = []
    try:
        spec = _read_spec(scene_or_receipt)
        if hasattr(spec, "objects"):
            spec = capture_gi_receipt(spec)
        if not isinstance(spec, dict):
            raise TypeError("Expected a GI receipt object")
        summary = _check_transport(spec, violations)
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        violations.append(GateViolation(G23_PATH_GUIDING_GI_TRANSPORT, "ERROR", "receipt", str(exc)))
        summary = {}
    summary["verdict"] = "FAIL" if violations else "PASS"
    return _export_report("gi_transport", G23_PATH_GUIDING_GI_TRANSPORT, violations, summary, strict)


def lint_malaysian_ubbl_tropical_compliance(spec: Any, *, strict: bool = True) -> GateReport:
    """G24. Advisory targets remain visible without turning warnings into failures."""
    from archlux.malaysia_standards import audit_malaysia_standards

    summary = audit_malaysia_standards(spec)
    code = G24_MALAYSIAN_UBBL_TROPICAL_COMPLIANCE
    violations = [
        GateViolation(
            code,
            "ERROR",
            f"{c['target']}.{c['rule']}",
            f"{c['clause']} requires {c['operator']} {c['threshold']} {c['unit']}".strip(),
            c["observed"],
            c["threshold"],
        )
        for c in summary["checks"]
        if c["verdict"] == "FAIL"
    ]
    return _export_report("malaysia", code, violations, summary, strict)


def _junction_input(value):
    from archlux.architectural_junctions import Junction, capture_junction_receipt

    spec = _read_spec(value)
    if isinstance(spec, Junction):
        spec = spec.to_dict()
    if isinstance(spec, (tuple, list)):
        spec = {"junctions": list(spec)}
    if hasattr(spec, "objects"):
        spec = capture_junction_receipt(spec)
    if not isinstance(spec, dict):
        raise TypeError("Expected a scene, junction or measured specification")
    records = []
    if "kind" in spec or "type" in spec:
        records.append(spec)
    for key, default in (
        ("junctions", None),
        ("cabinets", "cabinet"),
        ("coves", "cove"),
        ("shadow_gaps", "shadow_gap"),
        ("wet_areas", "wet_area"),
        ("wet_zones", "wet_area"),
        ("plinths", "stove_plinth"),
    ):
        for row in spec.get(key, []):
            row = row.to_dict() if isinstance(row, Junction) else row
            records.append({**row, "kind": default or row.get("kind", row.get("type"))})
    return spec, records


def _overlap(box_a, box_b, axes=(0, 1, 2)):
    return all(
        min(box_a["max_xyz"][i], box_b["max_xyz"][i]) - max(box_a["min_xyz"][i], box_b["min_xyz"][i]) > 1e-6
        for i in axes
    )


def _cabinet_boxes(cabinet):
    """Decompose a stepped gable into two boxes so its void is never counted as solid."""
    for part in cabinet.get("parts", [cabinet]):
        if "min_xyz" not in part:
            continue
        if part.get("role") != "end_gable":
            yield part
            continue
        lo, hi = list(part["min_xyz"]), list(part["max_xyz"])
        notch_z = lo[2] + _metric(cabinet.get("notch_height_mm", 0)) / 1000
        rear_y = lo[1] + (_metric(cabinet.get("notch_depth_mm", 0)) - 0.15) / 1000
        yield {"min_xyz": [lo[0], lo[1], notch_z], "max_xyz": hi}
        yield {"min_xyz": [lo[0], rear_y, lo[2]], "max_xyz": [hi[0], hi[1], notch_z]}


def _check_detailing(spec, records, fail):
    objects = spec.get("objects", [])
    skirts = [o for o in objects if o.get("category") == "skirting"]
    ceilings = [o for o in objects if o.get("category") == "ceiling"]
    shelves = [o for o in objects if o.get("category") == "cove_shelf"]
    outlets = [o for o in objects if o.get("category") == "outlet"]
    for row in records:
        if row.get("kind") == "wall_skirting":
            for part in row.get("parts", []):
                if part.get("role") != "flush_plaster":
                    skirts.extend(part.get("run_bounds", [part]))
    records.extend({"kind": o.get("category"), **o} for o in objects)
    checked = 0
    for i, row in enumerate(records):
        kind = row.get("kind")
        if kind not in {
            "cabinet",
            "joinery",
            "cove",
            "cove_lip",
            "anti_darkband_cove",
            "shadow_gap",
            "gypsum_shadow_gap",
            "wall_skirting",
            "curtain_pelmet_pocket",
        }:
            continue
        name = row.get("name", row.get("id", f"{kind}[{i}]"))
        checked += 1
        if "geometry_error" in row:
            fail(name, row["geometry_error"], None, "intact geometry")
        if kind in {"cabinet", "joinery"}:
            gaps = [_metric(row[k]) for k in ("top_gap_mm", "ceiling_gap_mm", "top_reveal_mm") if k in row]
            boxes = list(_cabinet_boxes(row))
            gaps.extend(
                1000 * (ceiling["min_xyz"][2] - box["max_xyz"][2])
                for box in boxes
                for ceiling in ceilings
                if _overlap(box, ceiling, (0, 1))
            )
            if not gaps or min(gaps) <= 0:
                fail(f"{name}.top_gap_mm", "Provide a cabinet-to-ceiling reveal.", min(gaps, default=None), "> 0 mm")
            if _metric(row.get("door_reveal_mm", 1.8)) <= 0:
                fail(f"{name}.door_reveal_mm", "Adjacent doors require a reveal.", row["door_reveal_mm"], "> 0 mm")
            behind = any(row.get(k) for k in ("outlets_behind", "outlet_behind", "has_outlet_behind", "needs_power"))
            behind = behind or any(
                _overlap(box, outlet, (0, 2))
                and box["min_xyz"][1] - 0.10 <= outlet["max_xyz"][1] <= box["max_xyz"][1]
                for box in boxes
                for outlet in outlets
            )
            void = _metric(row.get("rear_void_mm", row.get("service_void_mm", 0)))
            if behind and void < 25:
                fail(f"{name}.rear_void_mm", "Provide a wiring void behind the fixed cabinet.", void, ">= 25 mm")
            clips = any(_overlap(box, skirt) for box in boxes for skirt in skirts)
            for notch, skirt in (
                ("notch_depth_mm", "skirting_thickness_mm"),
                ("notch_height_mm", "skirting_height_mm"),
            ):
                if skirt in row and _metric(row.get(notch, 0)) < _metric(row[skirt]):
                    clips = True
            if clips or row.get("skirting_interpenetration") or _metric(row.get("skirting_overlap_mm", 0)) > 0:
                fail(f"{name}.skirting", "Cabinet intersects the existing skirting.", True, False)
        elif kind in {"shadow_gap", "gypsum_shadow_gap"}:
            for key in ("gap_width_mm", "gap_depth_mm", "board_clearance_mm"):
                if _metric(row.get(key, 1 if key == "board_clearance_mm" else 0)) <= 0:
                    fail(f"{name}.{key}", "The ceiling reveal must be open.", row.get(key), "> 0 mm")
        elif kind in {"anti_darkband_cove", "cove", "cove_lip"}:
            down = _metric(row.get("lip_downstand_mm", row.get("downward_lip_mm", 0)))
            if kind == "cove_lip" and "min_xyz" in row:
                for shelf in shelves:
                    if _overlap(shelf, row, (0, 1)):
                        down = max(down, 1000 * (shelf["min_xyz"][2] - row["min_xyz"][2]))
            if down > 0 or _metric(row.get("lip_upstand_mm", 0)) < 0 or row.get("downward_lip"):
                fail(f"{name}.lip_downstand_mm", "Remove the downward hanging lip.", down, 0)
            if _metric(row.get("wash_clearance_mm", 1)) <= 0:
                fail(
                    f"{name}.wash_clearance_mm",
                    "The lip occludes the upper wash.",
                    row["wash_clearance_mm"],
                    "> 0 mm",
                )
        elif kind == "wall_skirting" and row.get("mode") == "flush_plaster_reveal":
            if _metric(row.get("reveal_mm", 0)) <= 0:
                fail(f"{name}.reveal_mm", "Flush skirting requires a plaster reveal.", row.get("reveal_mm"), "> 0 mm")
        elif kind == "curtain_pelmet_pocket" and _metric(row.get("width_mm", 0)) <= 0:
            fail(f"{name}.width_mm", "A pelmet must have clear width.", row.get("width_mm"), "> 0 mm")
    return checked


def _check_wet(spec, records, fail):
    wet_types = {"wet_area", "wet_area_drop_curb", "wet_floor", "bath", "bathroom", "balcony", "wet_kitchen", "wash"}
    rooms = spec.get("rooms", [])
    for room in rooms:
        kind = room.get("room_type", room.get("type"))
        if kind in wet_types or room.get("is_wet_zone"):
            records.append({**room, "kind": "wet_area", "wet_z": room.get("floor_z", room.get("wet_z"))})
    dry = [
        r["floor_z"]
        for r in rooms
        if r.get("room_type", r.get("type")) in {"hall", "bedroom", "corridor", "living"} and "floor_z" in r
    ]
    for obj in spec.get("objects", []):
        if obj.get("category") == "dry_floor":
            dry.append(obj["max_xyz"][2])
        elif obj.get("category") == "wet_floor":
            records.append({**obj, "kind": "wet_floor", "wet_z": obj["max_xyz"][2]})
    dry_ref = spec.get("dry_z", min(dry, default=None))
    checked = 0
    for i, row in enumerate(records):
        kind = row.get("kind")
        if kind not in wet_types | {"stove_plinth"}:
            continue
        checked += 1
        name = row.get("name", row.get("id", f"{kind}[{i}]"))
        if "geometry_error" in row:
            fail(name, row["geometry_error"], None, "intact geometry")
        if kind == "stove_plinth":
            for dimension, minimum in (("plinth_height_mm", 85), ("groove_depth_mm", 4), ("groove_width_mm", 4)):
                if _metric(row.get(dimension, 0)) < minimum:
                    fail(f"{name}.{dimension}", "Check the tiled plinth and drip kerf.", row.get(dimension), minimum)
            continue
        dry_z, wet_z = row.get("dry_z", dry_ref), row.get("wet_z")
        drops = [_metric(row[k]) for k in ("drop_mm", "slab_drop_mm") if k in row]
        if dry_z is not None and wet_z is not None:
            drops.append(round((_metric(dry_z) - _metric(wet_z)) * 1000, 9))
        slopes = [_metric(row[k]) for k in ("fall_slope", "slope", "drainage_slope", "measured_slope") if k in row]
        run = _metric(row.get("run_mm", 0))
        if "run_mm" in row and run <= 0:
            fail(f"{name}.run_mm", "Drainage run must be positive.", run, "> 0 mm")
        if "fall_mm" in row:
            if run > 0:
                slopes.append(_metric(row["fall_mm"]) / run)
            else:
                fail(f"{name}.run_mm", "A measured fall requires a run.", None, "> 0 mm")
        if wet_z is not None and "drain_z" in row and run > 0:
            slopes.append(round((_metric(wet_z) - _metric(row["drain_z"])) * 1000, 9) / run)
        if not drops or min(drops) < 20:
            fail(
                f"{name}.drop_mm", "Dry-to-wet drop is missing or insufficient.", min(drops, default=None), ">= 20 mm"
            )
        if not slopes or min(slopes) < 0.01:
            fail(f"{name}.fall_slope", "Fall must drain toward the trap.", min(slopes, default=None), ">= 0.01")
    return checked


def _lint_junctions(value, code, check, strict):
    violations = []

    def fail(target, message, observed, threshold):
        violations.append(GateViolation(code, "ERROR", target, message, observed, threshold))

    checked = 0
    try:
        spec, records = _junction_input(value)
        # Numeric NaN values must never make a comparison silently succeed.
        json.dumps([spec.get("objects", []), spec.get("rooms", []), records], allow_nan=False)
        checked = check(spec, records, fail)
        if not checked:
            fail("junctions", "No applicable measurements supplied.", 0, ">= 1")
    except (ValueError, TypeError, IndexError, KeyError, AttributeError, OverflowError) as exc:
        fail("junctions", str(exc), None, "valid measured geometry")
    return _export_report(
        "junctions", code, violations, {"checked": checked, "verdict": "FAIL" if violations else "PASS"}, strict
    )


def lint_architectural_junction_detailing(scene_or_spec: Any, *, strict: bool = True) -> GateReport:
    """G25. Check ceiling reveals, service voids, skirting intersections and cove lips."""
    return _lint_junctions(scene_or_spec, G25_ARCHITECTURAL_JUNCTION_DETAILING, _check_detailing, strict)


def lint_wet_area_drop_and_plinth(scene_or_spec: Any, *, strict: bool = True) -> GateReport:
    """G26. Validate physical drops and gravity drainage along with any stove base."""
    return _lint_junctions(scene_or_spec, G26_WET_AREA_DROP_AND_PLINTH, _check_wet, strict)


G27_PERPENDICULAR_MEP_SYMBOLS = "G27_PERPENDICULAR_MEP_SYMBOLS"


def lint_perpendicular_mep_symbols(
    layout_or_path: Any,
    *,
    max_normal_angle_dev_deg: float = 2.0,
    max_host_snap_offset_mm: float = 25.0,
    max_label_rotation_deg: float = 0.5,
    min_symbol_spacing_mm: float = 120.0,
    min_wet_clearance_mm: float = 300.0,
    strict: bool = True,
) -> GateReport:
    """
    G27. Audit 2D architectural electrical/ELV layouts for:
      1. 90 deg outward-normal wall/cabinet snap (``─∩(N)┼─`` perpendicularity)
      2. Strictly 0 deg upright quantity & code labels (``13A/T/W/AC/WH/SP/SW/BL``)
      3. Existing vs. New multi-color channel/layer isolation
      4. Non-overlapping symbol spacing (>= 120 mm) & non-crossing local circuits
      5. ST Malaysia / MS IEC 60364 wet-zone clearance (>= 300 mm, >= 600 mm shower/bath)
    """
    from archlux.electrical_layout import ElectricalLayoutPlan, audit_electrical_layout, build_demo_electrical_layout

    code = G27_PERPENDICULAR_MEP_SYMBOLS
    violations: list[GateViolation] = []
    summary: dict[str, Any] = {"verdict": "FAIL"}
    try:
        if isinstance(layout_or_path, ElectricalLayoutPlan):
            plan = layout_or_path
        elif isinstance(layout_or_path, dict):
            plan = ElectricalLayoutPlan.from_dict(layout_or_path)
        elif isinstance(layout_or_path, (str, Path)):
            s = str(layout_or_path).strip()
            if s.lower() in {"demo", "demo01"}:
                plan = build_demo_electrical_layout()
            else:
                plan = ElectricalLayoutPlan.load_json(s)
        else:
            raise TypeError(f"Unsupported MEP layout input: {type(layout_or_path).__name__}")

        audit = audit_electrical_layout(
            plan,
            max_normal_angle_dev_deg=max_normal_angle_dev_deg,
            max_host_snap_offset_mm=max_host_snap_offset_mm,
            max_label_rotation_deg=max_label_rotation_deg,
            min_symbol_spacing_mm=min_symbol_spacing_mm,
            min_wet_clearance_mm=min_wet_clearance_mm,
        )
        for item in audit["violations"]:
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target=f"{item['rule']}:{item['target']}",
                    message=item["message"],
                    observed=item["observed"],
                    threshold=item["threshold"],
                )
            )
        summary = {
            "project_id": audit["project_id"],
            "point_count": audit["point_count"],
            "host_count": audit["host_count"],
            "wet_fixture_count": audit["wet_fixture_count"],
            "circuit_count": audit["circuit_count"],
            "counts_by_status": audit["counts_by_status"],
            "verdict": "PASS" if not violations else "FAIL",
        }
    except (OSError, ValueError, KeyError, TypeError) as exc:
        violations.append(
            GateViolation(
                code=code,
                severity="ERROR",
                target="electrical_layout",
                message=f"Invalid electrical layout input: {exc}",
                observed=None,
                threshold="valid ElectricalLayoutPlan JSON",
            )
        )
    return _export_report("perpendicular_mep", code, violations, summary, strict)


G28_WAINSCOTING_PIER_CLEARANCE = "G28_WAINSCOTING_PIER_CLEARANCE"
G29_SWITCH_LOOP_AND_48V_TRACK_LOAD = "G29_SWITCH_LOOP_AND_48V_TRACK_LOAD"


def lint_wainscoting_pier_clearance(
    elevation_or_path: Any,
    *,
    min_golden_ratio: float = 1.25,
    max_golden_ratio: float = 1.95,
    max_sliver_aspect_ratio: float = 6.5,
    max_axis_misalignment_mm: float = 2.0,
    strict: bool = True,
) -> GateReport:
    """
    G28. Audit parametric European wainscoting elevations for:
      1. Golden-ratio upper:lower chair-rail proportion (target phi = 1.618)
      2. Automatic narrow-pier sliver frame culling (zero cramped faux frames)
      3. Internal corner & external corner stile setbacks
      4. Door/window architrave clearances & pier containment
      5. Baseboard skirting breathing gap & chair-rail relief hierarchy
      6. Zero frame overlaps & vertical upper/lower axis alignment
    """
    from archlux.wainscoting_trim import (
        WainscotingElevationPlan,
        audit_wainscoting_elevation,
        build_demo_wainscoting_elevation,
    )

    code = G28_WAINSCOTING_PIER_CLEARANCE
    violations: list[GateViolation] = []
    summary: dict[str, Any] = {"verdict": "FAIL"}
    try:
        if isinstance(elevation_or_path, WainscotingElevationPlan):
            plan = elevation_or_path
        elif isinstance(elevation_or_path, dict):
            plan = WainscotingElevationPlan.from_dict(elevation_or_path)
        elif isinstance(elevation_or_path, (str, Path)):
            s = str(elevation_or_path).strip()
            if s.lower() in {"demo", "demo01"}:
                plan = build_demo_wainscoting_elevation()
            else:
                plan = WainscotingElevationPlan.load_json(s)
        else:
            raise TypeError(f"Unsupported wainscoting elevation input: {type(elevation_or_path).__name__}")

        audit = audit_wainscoting_elevation(
            plan,
            min_golden_ratio=min_golden_ratio,
            max_golden_ratio=max_golden_ratio,
            max_sliver_aspect_ratio=max_sliver_aspect_ratio,
            max_axis_misalignment_mm=max_axis_misalignment_mm,
        )
        for item in audit["violations"]:
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target=f"{item['rule']}:{item['target']}",
                    message=item["message"],
                    observed=item["observed"],
                    threshold=item["threshold"],
                )
            )
        summary = {
            "project_id": audit["project_id"],
            "tier_height_ratio": audit["tier_height_ratio"],
            "pier_count": audit["pier_count"],
            "active_pier_count": audit["active_pier_count"],
            "culled_pier_count": audit["culled_pier_count"],
            "frame_count": audit["frame_count"],
            "min_corner_clearance_mm": audit["min_corner_clearance_mm"],
            "min_skirting_gap_mm": audit["min_skirting_gap_mm"],
            "verdict": "PASS" if not violations else "FAIL",
        }
    except (OSError, ValueError, KeyError, TypeError) as exc:
        violations.append(
            GateViolation(
                code=code,
                severity="ERROR",
                target="wainscoting_trim",
                message=f"Invalid wainscoting elevation input: {exc}",
                observed=None,
                threshold="valid WainscotingElevationPlan JSON",
            )
        )
    return _export_report("wainscoting_trim", code, violations, summary, strict)


def lint_switch_loop_and_48v_track_load(
    plan_or_path: Any,
    *,
    max_gangs_per_plate: int = 4,
    min_two_way_switch_separation_mm: float = 1000.0,
    max_diagram_crossings: int = 0,
    min_driver_headroom_pct: float = 20.0,
    max_voltage_drop_pct: float = 3.0,
    max_busbar_current_a: float = 10.0,
    min_driver_access_clear_mm: float = 150.0,
    strict: bool = True,
) -> GateReport:
    """
    G29. Audit residential two-way/intermediate switching loop diagrams and
    48V DC magnetic track driver current headroom & voltage drop:
      1. One-way (1), two-way (2), and intermediate (3+) switch parity + zero orphans
      2. Minimalist <= 4-gang plate ceiling & >= 1,000 mm multi-way separation
      3. Non-crossing minimalist switching loop diagram paths
      4. 48V magnetic track driver >= 20% thermal/current headroom
      5. Worst-case round-trip feeder + busbar voltage drop <= 3.0% (<= 1.44 V)
      6. Busbar current <= 10 A & >= 150 mm driver maintenance hatch clearance
    """
    from archlux.lighting_loops import (
        LightingLoopPlan,
        audit_lighting_loops_and_48v_tracks,
        build_demo_lighting_loop_plan,
    )

    code = G29_SWITCH_LOOP_AND_48V_TRACK_LOAD
    violations: list[GateViolation] = []
    summary: dict[str, Any] = {"verdict": "FAIL"}
    try:
        if isinstance(plan_or_path, LightingLoopPlan):
            plan = plan_or_path
        elif isinstance(plan_or_path, dict):
            plan = LightingLoopPlan.from_dict(plan_or_path)
        elif isinstance(plan_or_path, (str, Path)):
            s = str(plan_or_path).strip()
            if s.lower() in {"demo", "demo01"}:
                plan = build_demo_lighting_loop_plan()
            else:
                plan = LightingLoopPlan.load_json(s)
        else:
            raise TypeError(f"Unsupported lighting loop input: {type(plan_or_path).__name__}")

        audit = audit_lighting_loops_and_48v_tracks(
            plan,
            max_gangs_per_plate=max_gangs_per_plate,
            min_two_way_switch_separation_mm=min_two_way_switch_separation_mm,
            max_diagram_crossings=max_diagram_crossings,
            min_driver_headroom_pct=min_driver_headroom_pct,
            max_voltage_drop_pct=max_voltage_drop_pct,
            max_busbar_current_a=max_busbar_current_a,
            min_driver_access_clear_mm=min_driver_access_clear_mm,
        )
        for item in audit["violations"]:
            violations.append(
                GateViolation(
                    code=code,
                    severity="ERROR",
                    target=f"{item['rule']}:{item['target']}",
                    message=item["message"],
                    observed=item["observed"],
                    threshold=item["threshold"],
                )
            )
        summary = {
            "project_id": audit["project_id"],
            "switch_count": audit["switch_count"],
            "fixture_count": audit["fixture_count"],
            "loop_count": audit["loop_count"],
            "track_count": audit["track_count"],
            "diagram_crossings": audit["diagram_crossings"],
            "min_driver_headroom_pct": audit["min_driver_headroom_pct"],
            "max_voltage_drop_pct": audit["max_voltage_drop_pct"],
            "tracks": audit["tracks"],
            "verdict": "PASS" if not violations else "FAIL",
        }
    except (OSError, ValueError, KeyError, TypeError) as exc:
        violations.append(
            GateViolation(
                code=code,
                severity="ERROR",
                target="lighting_loops",
                message=f"Invalid lighting loop input: {exc}",
                observed=None,
                threshold="valid LightingLoopPlan JSON",
            )
        )
    return _export_report("lighting_loops_48v", code, violations, summary, strict)


G30_WALKTHROUGH_PARALLAX_AND_2PT_VERTICALS = "G30_WALKTHROUGH_PARALLAX_AND_2PT_VERTICALS"
G31_HARMONIC_MICRO_MOTION_AND_AUDIO_LUFS = "G31_HARMONIC_MICRO_MOTION_AND_AUDIO_LUFS"


def _rig_number(value: Any) -> float:
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError("Rig measurements must be finite JSON numbers")
    return float(value)


def _same_sample(actual: Any, expected: Any) -> bool:
    """Allow floating point differences between the browser and Python bakers."""
    if isinstance(expected, dict):
        return (
            isinstance(actual, dict)
            and actual.keys() == expected.keys()
            and all(_same_sample(actual[k], v) for k, v in expected.items())
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(_same_sample(a, b) for a, b in zip(actual, expected))
        )
    return abs(_rig_number(actual) - expected) <= 1e-6


def _walkthrough_report(source: Any, code: str, audit: Any, strict: bool) -> GateReport:
    violations: list[GateViolation] = []
    summary: dict[str, Any] = {}

    def check(condition, target, message, observed, threshold):
        if not condition:
            violations.append(GateViolation(code, "ERROR", target, message, observed, threshold))

    try:
        rig = _read_spec(source)
        if not isinstance(rig, dict):
            raise TypeError("Expected a walkthrough JSON object")
        summary = audit(rig, check)
    except (OSError, ValueError, TypeError, KeyError, IndexError, ArithmeticError) as exc:
        check(False, "walkthrough", f"Invalid walkthrough input: {exc}", None, "complete, finite rig")
    summary["verdict"] = "FAIL" if violations else "PASS"
    return _export_report("walkthrough", code, violations, summary, strict)


def _audit_walkthrough_cameras(rig, check):
    from archlux.walkthrough_director import (
        FPS,
        OCCLUDERS,
        PRESET,
        REVEAL_SETTINGS,
        SENSOR_MM,
        WIDTH_PX,
        build_edl,
        build_video_command,
        sample_shot,
        trajectory_metrics,
    )

    fps = _rig_number(rig["fps"])
    check(fps == FPS, "fps", "Use 24 fps.", fps, FPS)
    shutter = _rig_number(rig["shutter"])
    check(
        rig["use_motion_blur"] is True and 0.45 <= shutter <= 0.55,
        "shutter",
        "Enable a half-frame exposure.",
        shutter,
        [0.45, 0.55],
    )
    check(
        rig["sensor_fit"] == "HORIZONTAL"
        and rig["sensor_width_mm"] == SENSOR_MM
        and rig["resolution"] == [WIDTH_PX, 2160],
        "projection",
        "Use the calibrated horizontal sensor fit and output size.",
        None,
        "36 mm, 3840 × 2160",
    )
    shots = rig["shots"]
    if not isinstance(shots, list) or not shots:
        raise ValueError("At least one camera shot is required")
    if rig.get("preset") == PRESET:
        check(len(shots) == 16, "shot_count", "Restore all villa shots.", len(shots), 16)
    # Distances and speeds are recovered from floating-point projections.
    eps = 1e-9
    metrics = []
    ids = set()
    previous = None
    for shot in shots:
        sid, kind = shot["id"], shot["kind"]
        if not isinstance(sid, str) or not sid or sid in ids:
            raise ValueError("Shot IDs must be unique nonempty strings")
        ids.add(sid)
        if not isinstance(shot["name"], str) or not shot["name"].strip():
            raise ValueError(f"{sid} needs a shot name")
        count = shot["frame_count"]
        lens, aperture = _rig_number(shot["focal_mm"]), _rig_number(shot["f_stop"])
        wide = kind == "wide"
        check(
            kind in ("wide", "detail") and kind != previous,
            f"cadence:{sid}",
            "Alternate spatial glides and tactile details.",
            kind,
            "wide / detail",
        )
        previous = kind
        check(
            30 <= lens <= 38 if wide else 50 <= lens <= 85,
            f"focal_mm:{sid}",
            "Match the lens to the shot type.",
            lens,
            [30, 38] if wide else [50, 85],
        )
        check(
            108 <= count <= 144 if wide else 84 <= count <= 120,
            f"duration:{sid}",
            "Match the edit length to the shot type.",
            count,
            [108, 144] if wide else [84, 120],
        )
        check(1.8 <= aperture <= 2.8, f"f_stop:{sid}", "Use a shallow rack focus.", aperture, [1.8, 2.8])
        pitch, roll = _rig_number(shot["pitch_deg"]), _rig_number(shot["roll_deg"])
        reveal = shot["allow_vertical_reveal"]
        approved = reveal is True and shot["setting"] in REVEAL_SETTINGS
        limit = 16 if approved else 1
        check(
            reveal is False or approved,
            f"vertical_reveal:{sid}",
            "Reserve vertical reveals for a stair atrium or double-height void.",
            shot["setting"],
            REVEAL_SETTINGS,
        )
        check(abs(pitch) <= limit, f"pitch_deg:{sid}", "Use lens shift for framing.", pitch, limit)
        check(abs(roll) <= 0.25, f"roll_deg:{sid}", "Level the horizon.", roll, 0.25)
        fg = shot["foreground"]
        check(
            fg["kind"] in OCCLUDERS
            and _rig_number(fg["side"]) in (-1, 1)
            and 0.45 <= _rig_number(fg["depth_m"]) <= 1.35,
            f"foreground:{sid}",
            "Place an off-axis foreground element.",
            fg["kind"],
            OCCLUDERS,
        )
        frames = shot["frames"]
        if not isinstance(frames, list) or len(frames) != count or type(count) is not int or not 2 <= count <= 144:
            raise ValueError(f"{sid} needs exactly one sample per source frame")
        locations = [frame["location"] for frame in frames]
        camera = trajectory_metrics(locations)
        aim = trajectory_metrics([frame["target_m"] for frame in frames])
        check(
            0.12 - eps <= camera["mean_speed_m_s"] <= 0.28 + eps,
            f"mean_speed:{sid}",
            "Keep a serene mean travel speed.",
            camera["mean_speed_m_s"],
            [0.12, 0.28],
        )
        check(
            camera["peak_speed_m_s"] <= 0.45 + eps,
            f"speed_spike:{sid}",
            "Re-time the camera spike.",
            camera["peak_speed_m_s"],
            0.45,
        )
        for label, path in (("camera", camera), ("target", aim)):
            check(
                path["turn_deg"] <= 5 and path["turn_change_deg"] <= 2,
                f"{label}_curvature:{sid}",
                "Smooth abrupt changes in path tangent.",
                path,
                "5° turn, 2° change per frame",
            )
        heights = [v[2] for v in locations]
        check(
            approved or (min(heights) >= 1.15 and max(heights) <= 1.42),
            f"eye_level:{sid}",
            "Keep standard shots at eye level.",
            [min(heights), max(heights)],
            [1.15, 1.42],
        )
        depths = [_rig_number(f["depth_m"]["near"]) for f in frames]
        check(
            0.45 - eps <= min(depths) and max(depths) <= 1.35 + eps,
            f"near_plane:{sid}",
            "Keep the foreground in the parallax band.",
            [min(depths), max(depths)],
            [0.45, 1.35],
        )
        peak = max(abs(_rig_number(f["parallax_px_s"])) for f in frames)
        check(peak > 0, f"parallax:{sid}", "Include lateral parallax.", peak, "> 0 px/s")
        # Verify the actual keyframes, including orientation, focus, speed and
        # depth. A hand-edited rig must not pass on stale summary telemetry.
        expected = sample_shot(shot)
        mismatch = next((i for i, pair in enumerate(zip(frames, expected), 1) if not _same_sample(*pair)), None)
        check(
            mismatch is None,
            f"camera_bake:{sid}",
            "Rebake keyframes from the shot controls.",
            mismatch,
            "matching frame samples",
        )
        metrics.append({"id": sid, **camera, "peak_parallax_px_s": peak})
    edl = build_edl(shots)
    check(
        rig["edl"] == edl and rig["video_command"] == build_video_command(edl),
        "edl",
        "Rebuild the overlap offsets and video command.",
        None,
        "frame-accurate EDL",
    )
    return {
        "shot_count": len(shots),
        "total_frames": edl["total_frames"],
        "peak_speed_m_s": max(m["peak_speed_m_s"] for m in metrics),
        "shots": metrics,
    }


def lint_walkthrough_parallax_and_2pt_verticals(rig_or_path: Any, *, strict: bool = True) -> GateReport:
    """G30. Audit the camera bake and the edit, accepting a JSON object or path."""
    return _walkthrough_report(
        rig_or_path, G30_WALKTHROUGH_PARALLAX_AND_2PT_VERTICALS, _audit_walkthrough_cameras, strict
    )


def _audit_harmonic_motion(rig, check):
    from archlux.walkthrough_director import (
        FPS,
        breeze_frequencies_hz,
        build_audio_command,
        drapery_displacement_mm,
        fan_metrics,
        foliage_displacement_mm,
    )

    def band(obj, key, low, high):
        value = _rig_number(obj[key])
        check(low <= value <= high, key, f"Keep {key} in the production range.", value, [low, high])
        return value

    motion = rig["motion"]
    fan = motion["fan"]
    fps, shutter = _rig_number(rig["fps"]), _rig_number(rig["shutter"])
    check(
        fps == FPS and 0.45 <= shutter <= 0.55 and rig["use_motion_blur"] is True,
        "fan_exposure",
        "Sample the rotor at 24 fps with a half-frame exposure.",
        [fps, shutter],
        [FPS, 0.5],
    )
    rpm = band(fan, "rpm", 35, 55)
    rotor = fan_metrics(rpm, fan["blades"], shutter, fps)
    check(
        not rotor["alias"],
        "fan_alias",
        "Blade symmetry causes wagon-wheel aliasing.",
        rotor["step_deg"],
        rotor["blade_period_deg"] / 2,
    )
    keys = fan["rotor_keys_deg"]
    constant = len(keys) >= 2 and fan["interpolation"] == fan["extrapolation"] == "LINEAR"
    for (a, angle), (b, end) in pairwise(keys):
        elapsed = (_rig_number(b) - _rig_number(a)) / fps
        delta = _rig_number(end) - _rig_number(angle)
        constant &= elapsed > 0 and abs(delta - rotor["degrees_per_second"] * elapsed) < 1e-6
    check(
        constant,
        "rotor_velocity",
        "Use unwrapped, linear rotor-only keys and extrapolation.",
        None,
        rotor["degrees_per_second"],
    )
    for key in ("downrod_wobble_mm", "canopy_wobble_mm"):
        band(fan, key, 0, 0)

    drapery = motion["drapery"]
    freqs = drapery["frequencies_hz"]
    expected = breeze_frequencies_hz(_rig_number(freqs[0]))
    check(
        len(freqs) == 3
        and all(abs(_rig_number(f) / e - 1) < 1e-8 for f, e in zip(freqs, expected))
        and expected[-1] < fps / 2,
        "frequencies_hz",
        "Use three sub-Nyquist incommensurate harmonics.",
        freqs,
        expected,
    )
    band(drapery, "top_drift_mm", 0, 0)
    band(drapery, "blackout_sway_mm", 0, 0.5)
    band(drapery, "hem_sway_mm", 12, 28)
    hem, blackout = drapery_displacement_mm(drapery, 0, 1)
    foliage = motion["foliage"]
    band(foliage, "trunk_drift_mm", 0, 0)
    kx, ky = map(_rig_number, foliage["wave_vector_rad_m"])
    check(
        kx != 0 or ky != 0, "spatial_phase", "Separate foliage phases in space.", [kx, ky], "nonzero wave vector"
    )
    for layer, low, high in (("canopy", 8, 22), ("frond", 4, 12), ("fern", 3, 8)):
        band(foliage, layer + "_mm", low, high)
        root = foliage_displacement_mm(foliage, layer, 0, 0, (1, 2))
        check(root == 0, f"root_pin:{layer}", "Pin the ground anchor.", root, 0)

    audio = rig["audio"]
    band(audio, "instrumental_lufs", -17, -15)
    band(audio, "ambient_lufs", -28, -24)
    band(audio, "true_peak_dbtp", -9, -1.5)
    for key in ("voiceover", "subtitles"):
        check(audio[key] is False, key, "Keep the film dialogue-free.", audio[key], False)
    command = build_audio_command(audio, rig["edl"]["total_frames"])
    check(
        rig["audio_command"] == command,
        "audio_command",
        "Rebuild the two-stem mastering graph.",
        None,
        "matching stem targets and true peak",
    )
    return {"fan": rotor, "hem_peak_mm": hem, "blackout_peak_mm": blackout, "audio": audio}


def lint_harmonic_micro_motion_and_audio_lufs(rig_or_path: Any, *, strict: bool = True) -> GateReport:
    """G31. Verify rotor sampling, two fabric channels, plant anchors and sound."""
    return _walkthrough_report(
        rig_or_path, G31_HARMONIC_MICRO_MOTION_AND_AUDIO_LUFS, _audit_harmonic_motion, strict
    )


G32_TEMPORAL_LIGHTMIX_COHERENCE = "G32_TEMPORAL_LIGHTMIX_COHERENCE"


def lint_temporal_lightmix_coherence(
    spec_or_report: Any,
    *,
    num_frames: int = 5,
    max_frame_ev_step: float = 0.35,
    max_frame_uv_step: float = 0.025,
    max_shot_ev_spread: float = 0.35,
    max_shot_uv_drift: float = 0.025,
    require_zero_optical_violations: bool = True,
    strict: bool = True,
) -> GateReport:
    """
    G32. Audit temporal LightMix progressions, multi-group Cryptomatte linear
    grades, and cross-room / cross-shot exposure & CIE 1976 ``(u', v')``
    white-balance coherence:
      1. Zero NaN/Inf frames & smooth frame-to-frame exposure steps (``<= 0.35 EV``)
      2. Smooth CIE 1976 ``(u', v')`` neutral chromaticity transitions (``<= 0.025``)
      3. Matched cross-room exposure spread (``<= 0.35 EV``) & neutral drift (``<= 0.025``)
      4. Safe Cryptomatte per-group linear grade bounds (``[-1.0, +1.5] EV``, positive finite tint)
      5. Zero per-frame ``G5–G12`` optical gate regressions across the sequence.
    """
    import math
    from archlux.studio_benchmark import BENCHMARK_SCENE_SPECS, build_synthetic_studio_scene
    from archlux.studio_stack import (
        CryptomatteGroupGrade,
        LightMixKeyframe,
        StudioLayers,
        StudioStackConfig,
        render_lightmix_timeline,
        solve_sequence_coherence,
    )

    code = G32_TEMPORAL_LIGHTMIX_COHERENCE
    violations: list[GateViolation] = []
    summary: dict[str, Any] = {"verdict": "FAIL"}

    def _add(target: str, message: str, observed: Any, threshold: Any) -> None:
        violations.append(
            GateViolation(
                code=code,
                severity="ERROR",
                target=target,
                message=message,
                observed=observed,
                threshold=threshold,
            )
        )

    try:
        timeline_rep: dict[str, Any] | None = None
        sequence_rep: dict[str, Any] | None = None
        grades_raw: list[dict[str, Any]] = []

        if isinstance(spec_or_report, (str, Path)):
            s = str(spec_or_report).strip()
            if s.lower() in {"demo", "demo01"}:
                scenes = {
                    sp.scene_id: build_synthetic_studio_scene(sp.scene_id, width=160, height=90)
                    for sp in BENCHMARK_SCENE_SPECS
                }
                demo_grades = (
                    CryptomatteGroupGrade(name="walnut_shadow_lift", tokens=("walnut", "wood"), exposure_ev=0.20, shadow_pivot=0.16),
                )
                demo_cfg = StudioStackConfig(cryptomatte_group_grades=demo_grades)
                timeline_rep = render_lightmix_timeline(
                    scenes["S01_Daylit_Master_Suite"],
                    num_frames=num_frames,
                    base_config=demo_cfg,
                )
                sequence_rep = solve_sequence_coherence(scenes, config=demo_cfg)
                grades_raw = [g.to_dict() for g in demo_grades]
            else:
                payload = json.loads(Path(s).read_text(encoding="utf-8"))
                spec_or_report = payload

        if isinstance(spec_or_report, dict):
            if "timeline" in spec_or_report or "sequence" in spec_or_report:
                timeline_rep = spec_or_report.get("timeline")
                sequence_rep = spec_or_report.get("sequence")
                grades_raw = list(spec_or_report.get("cryptomatte_group_grades", []))
            elif "frames" in spec_or_report and "max_frame_ev_step" in spec_or_report:
                timeline_rep = spec_or_report
                grades_raw = list(spec_or_report.get("cryptomatte_group_grades", []))
            elif "exposure_spread_ev_after_batch" in spec_or_report:
                sequence_rep = spec_or_report
            elif "keyframes" in spec_or_report:
                kfs = [LightMixKeyframe.from_dict(k) for k in spec_or_report["keyframes"]]
                grades_obj = tuple(
                    CryptomatteGroupGrade.from_dict(g) for g in spec_or_report.get("cryptomatte_group_grades", [])
                )
                grades_raw = [g.to_dict() for g in grades_obj]
                scene_id = str(spec_or_report.get("scene_id", "S01_Daylit_Master_Suite"))
                layers = build_synthetic_studio_scene(scene_id, width=160, height=90)
                timeline_rep = render_lightmix_timeline(
                    layers,
                    kfs,
                    num_frames=int(spec_or_report.get("num_frames", num_frames)),
                    base_config=StudioStackConfig(cryptomatte_group_grades=grades_obj),
                )
            elif spec_or_report and all(isinstance(v, StudioLayers) for v in spec_or_report.values()):
                sequence_rep = solve_sequence_coherence(spec_or_report)
            else:
                raise ValueError("Unrecognized G32 LightMix sequence payload")

        if timeline_rep is None and sequence_rep is None:
            raise ValueError("G32 requires a timeline report, sequence coherence report, or 'demo' preset")

        # Validate per-group Cryptomatte linear grades
        all_grades = list(grades_raw)
        if timeline_rep and not all_grades:
            all_grades = list(timeline_rep.get("cryptomatte_group_grades", []))
        for g in all_grades:
            gname = str(g.get("name", "grade"))
            ev = float(g.get("exposure_ev", 0.0))
            tint = g.get("tint_rgb", (1.0, 1.0, 1.0))
            if not math.isfinite(ev) or ev < -1.0 or ev > 1.5:
                _add(
                    f"cryptomatte_grade_bounds:{gname}",
                    f"Cryptomatte grade '{gname}' exposure {ev:+.2f} EV exceeds safe linear range [-1.0, +1.5] EV.",
                    ev,
                    [-1.0, 1.5],
                )
            if len(tint) != 3 or any((not math.isfinite(float(c)) or float(c) <= 0.1 or float(c) > 2.0) for c in tint):
                _add(
                    f"cryptomatte_grade_bounds:{gname}",
                    f"Cryptomatte grade '{gname}' tint_rgb {tint} must be finite positive multipliers in (0.1, 2.0].",
                    tint,
                    "(0.1, 2.0]^3",
                )

        # Audit temporal LightMix ramp
        if timeline_rep is not None:
            if not bool(timeline_rep.get("all_frames_finite", True)):
                _add("temporal_finite", "Non-finite NaN/Inf pixel detected in temporal LightMix sequence.", False, True)
            ev_step = float(timeline_rep.get("max_frame_ev_step", 0.0))
            uv_step = float(timeline_rep.get("max_frame_uv_step", 0.0))
            opt_v = int(timeline_rep.get("total_optical_violations", 0))
            if ev_step > max_frame_ev_step + 1e-6:
                _add(
                    "temporal_ev_flicker",
                    f"Temporal LightMix exposure step {ev_step:.3f} EV/frame exceeds {max_frame_ev_step:.2f} EV flicker ceiling.",
                    ev_step,
                    f"<= {max_frame_ev_step} EV",
                )
            if uv_step > max_frame_uv_step + 1e-6:
                _add(
                    "temporal_wb_jump",
                    f"Temporal CIE u'v' white-balance step {uv_step:.4f}/frame exceeds {max_frame_uv_step:.4f} smooth limit.",
                    uv_step,
                    f"<= {max_frame_uv_step}",
                )
            if require_zero_optical_violations and opt_v > 0:
                _add(
                    "temporal_optical_gates",
                    f"Temporal LightMix sequence introduced {opt_v} per-frame G5–G12 optical violation(s).",
                    opt_v,
                    0,
                )

        # Audit cross-room / cross-shot sequence coherence
        if sequence_rep is not None:
            ev_spread = float(sequence_rep.get("exposure_spread_ev_after_batch", 0.0))
            if ev_spread > max_shot_ev_spread + 1e-6:
                _add(
                    "cross_shot_ev_spread",
                    f"Cross-room sequence exposure spread {ev_spread:.3f} EV exceeds {max_shot_ev_spread:.2f} EV coherence limit.",
                    ev_spread,
                    f"<= {max_shot_ev_spread} EV",
                )
            if "neutral_uv_drift_after" in sequence_rep and sequence_rep["neutral_uv_drift_after"] is not None:
                uv_drift = float(sequence_rep["neutral_uv_drift_after"])
                if uv_drift > max_shot_uv_drift + 1e-6:
                    _add(
                        "cross_shot_wb_drift",
                        f"Cross-room neutral CIE u'v' white-balance drift {uv_drift:.4f} exceeds {max_shot_uv_drift:.4f} limit.",
                        uv_drift,
                        f"<= {max_shot_uv_drift}",
                    )

        summary = {
            "timeline_frame_count": timeline_rep.get("frame_count") if timeline_rep else 0,
            "max_frame_ev_step": timeline_rep.get("max_frame_ev_step") if timeline_rep else None,
            "max_frame_uv_step": timeline_rep.get("max_frame_uv_step") if timeline_rep else None,
            "total_optical_violations": timeline_rep.get("total_optical_violations") if timeline_rep else 0,
            "sequence_room_count": sequence_rep.get("room_count") if sequence_rep else 0,
            "exposure_spread_ev_after_batch": sequence_rep.get("exposure_spread_ev_after_batch") if sequence_rep else None,
            "neutral_uv_drift_after": sequence_rep.get("neutral_uv_drift_after") if sequence_rep else None,
            "verdict": "PASS" if not violations else "FAIL",
        }
    except (OSError, ValueError, KeyError, TypeError) as exc:
        _add("temporal_lightmix", f"Invalid LightMix sequence input: {exc}", None, "valid LightMix sequence JSON or dict")

    return _export_report("temporal_lightmix_coherence", code, violations, summary, strict)


G33_MSLA_MAQUETTE_PRINTABILITY = "G33_MSLA_MAQUETTE_PRINTABILITY"
G34_KITCHEN_JOINERY_QA = "G34_KITCHEN_JOINERY_QA"


def lint_maquette_printability(plan_or_path: Any, *, strict: bool = True, **options) -> GateReport:
    """G33. Compile and independently read back every binary, without writing."""
    from .maquette_stl import check_maquette_printability

    code = G33_MSLA_MAQUETTE_PRINTABILITY
    try:
        summary = check_maquette_printability(_read_spec(plan_or_path), **options)
    except (OSError, ValueError) as exc:
        summary = {"passed": False, "errors": [str(exc)], "parts": []}
    violations = [GateViolation(code, "ERROR", "maquette", error) for error in summary["errors"]]
    return _export_report("maquette_printability", code, violations, summary, strict)


def lint_kitchen_joinery_qa(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G34. Keep each shop drawing check individually addressable in the report."""
    from .kitchen_joinery_qa import audit_kitchen_joinery

    code = G34_KITCHEN_JOINERY_QA
    try:
        summary = audit_kitchen_joinery(_read_spec(spec_or_path))
        violations = [
            GateViolation(code, "ERROR", f"{item['code']}:{item['target']}", item["message"],
                          item["observed"], item["threshold"])
            for item in summary["violations"]
        ]
    except (OSError, ValueError) as exc:
        summary = {"passed": False, "status": "INVALID_SPEC"}
        violations = [GateViolation(code, "ERROR", "kitchen", str(exc))]
    return _export_report("kitchen_joinery_qa", code, violations, summary, strict)


G35_WET_AREA_QA = "G35_WET_AREA_QA"
G36_WARDROBE_JOINERY_QA = "G36_WARDROBE_JOINERY_QA"
G37_CEILING_COVE_QA = "G37_CEILING_COVE_QA"
G38_FOURVIEW_SHOP_SHEET = "G38_FOURVIEW_SHOP_SHEET"
G39_WETWORKS_TAKEOFF = "G39_WETWORKS_TAKEOFF"
G40_FACADE_STAIR_UBBL_QA = "G40_FACADE_STAIR_UBBL_QA"
G41_CCTV_POE_LAYOUT = "G41_CCTV_POE_LAYOUT"
G42_ENTRANCE_GATE_QA = "G42_ENTRANCE_GATE_QA"


def _craft_report(source, evaluate, code, kind, strict, *, read=_read_spec):
    try:
        summary = evaluate(read(source))
        violations = [
            GateViolation(code, "ERROR", f"{c['code']}:{c['target']}", c["message"],
                          c["observed"], c["threshold"]) for c in summary["violations"]
        ]
    except (OSError, ValueError, TypeError) as exc:
        summary = {"passed": False, "status": "INVALID_SPEC", "metrics": {}}
        violations = [GateViolation(code, "ERROR", kind, str(exc))]
    return _export_report(kind, code, violations, summary, strict)


def lint_wet_area_qa(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G35. Audit all wet-room screed faces, upturns, anchorage and tile cuts."""
    from .wet_area_qa import audit_wet_area

    return _craft_report(spec_or_path, audit_wet_area, G35_WET_AREA_QA, "wet_area_qa", strict)


def lint_wardrobe_joinery_qa(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G36. Audit sheet subdivision, lift travel and the available route."""
    from .wardrobe_joinery_qa import audit_wardrobe_joinery

    return _craft_report(spec_or_path, audit_wardrobe_joinery, G36_WARDROBE_JOINERY_QA,
                         "wardrobe_joinery_qa", strict)


def lint_ceiling_cove_qa(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G37. Trace light paths and audit plenum, service and track clearances."""
    from .ceiling_cove_qa import audit_ceiling_cove

    return _craft_report(spec_or_path, audit_ceiling_cove, G37_CEILING_COVE_QA, "ceiling_cove_qa", strict)


def _read_sheet(value):
    if isinstance(value, str) and value.lstrip().startswith("<"):
        return value
    if isinstance(value, (str, Path)):
        path = Path(value)
        payload = path.read_text(encoding="utf-8")
        if path.suffix.lower() == ".svg" or payload.lstrip().startswith("<"):
            return payload
        return json.loads(payload)
    return value


def lint_shop_sheet(spec_or_svg: Any, *, strict: bool = True) -> GateReport:
    """G38. Validate a dimensional specification, or read the actual SVG back."""
    from .subcon_fourview_svg import audit_shop_sheet, render_shop_sheet_svg

    def evaluate(source):
        if isinstance(source, dict):
            source = render_shop_sheet_svg(source)
        return audit_shop_sheet(source)

    return _craft_report(spec_or_svg, evaluate, G38_FOURVIEW_SHOP_SHEET, "shop_sheet", strict, read=_read_sheet)


def lint_wetworks_takeoff(spec_or_svg: Any, *, strict: bool = True) -> GateReport:
    """G39. Validate measured operations or read back the issued wet-works sheet."""
    from .wetworks_takeoff_svg import audit_wetworks_svg, audit_wetworks_takeoff

    def evaluate(source):
        if isinstance(source, str):
            return audit_wetworks_svg(source)
        return audit_wetworks_takeoff(source)

    return _craft_report(spec_or_svg, evaluate, G39_WETWORKS_TAKEOFF, "wetworks_takeoff", strict, read=_read_sheet)


def lint_facade_stair_ubbl_qa(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G40. Check developed stair headroom, barriers and exposed sliding members."""
    from .facade_stair_ubbl_qa import audit_facade_stair

    return _craft_report(spec_or_path, audit_facade_stair, G40_FACADE_STAIR_UBBL_QA, "facade_stair", strict)


def lint_cctv_poe_layout(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G41. Check paired cameras, doorway views, private zones, fan discs and recorder capacity."""
    from .cctv_poe_layout import audit_cctv_poe

    return _craft_report(spec_or_path, audit_cctv_poe, G41_CCTV_POE_LAYOUT, "cctv_poe", strict)


def lint_entrance_gate_qa(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G42. Check entrance fit, vehicle clearance and security-leaf supports and swing."""
    from .entrance_gate_qa import audit_entrance_gate

    return _craft_report(spec_or_path, audit_entrance_gate, G42_ENTRANCE_GATE_QA, "entrance_gate", strict)


G43_TROPICAL_HVAC_QA = "G43_TROPICAL_HVAC_QA"
G44_ACOUSTICS_RT60_QA = "G44_ACOUSTICS_RT60_QA"
G45_PROJECT_READINESS = "G45_PROJECT_READINESS"


def lint_tropical_hvac_qa(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G43. Check cooling capacity, direct air throw, charge and drainage."""
    from .tropical_hvac_qa import audit_tropical_hvac

    return _craft_report(spec_or_path, audit_tropical_hvac, G43_TROPICAL_HVAC_QA, "tropical_hvac", strict)


def lint_acoustics_rt60_qa(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G44. Check the selected six-band decay, opposing faces and speech privacy."""
    from .acoustics_rt60_qa import audit_acoustics

    return _craft_report(spec_or_path, audit_acoustics, G44_ACOUSTICS_RT60_QA, "acoustics", strict)


def lint_project_readiness(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G45. Evaluate each room and reconcile the shared equipment geometry."""
    from .project_cockpit import audit_project

    return _craft_report(spec_or_path, audit_project, G45_PROJECT_READINESS, "project", strict)


G46_DXF_ARCHITECTURAL = "G46_DXF_ARCHITECTURAL"
G47_ELECTRICAL_DB_SCHEDULE = "G47_ELECTRICAL_DB_SCHEDULE"
G48_EQUATORIAL_DAYLIGHT = "G48_EQUATORIAL_DAYLIGHT"


def lint_architectural_dxf(spec_or_drawing: Any, *, strict: bool = True) -> GateReport:
    """G46. Reconcile dimension strings, lettering and geometry on the emitted drawing."""
    from .dxf_architectural import audit_architectural_dxf
    from .plan_schema import ArchitecturalPlan

    def read(source):
        if isinstance(source, (bytes, ArchitecturalPlan)):
            return source
        if isinstance(source, str) and "\n" in source:
            return source
        if isinstance(source, (str, Path)) and Path(source).suffix.lower() == ".dxf":
            return Path(source)
        return _read_spec(source)

    return _craft_report(spec_or_drawing, audit_architectural_dxf, G46_DXF_ARCHITECTURAL,
                         "dxf_cad", strict, read=read)


def lint_electrical_db(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G47. Check an assigned board, protective ratings and every cable run."""
    from .electrical_db_schedule import audit_electrical_db

    return _craft_report(spec_or_path, audit_electrical_db, G47_ELECTRICAL_DB_SCHEDULE, "db_panel", strict)


def lint_equatorial_daylight(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G48. Check workplane illuminance and direct glare on sensitive targets."""
    from .equatorial_daylight import audit_equatorial_daylight

    return _craft_report(spec_or_path, audit_equatorial_daylight, G48_EQUATORIAL_DAYLIGHT, "daylight_glare", strict)


G49_SANITARY_PLUMBING_QA = "G49_SANITARY_PLUMBING_QA"
G50_HPL_SHEET_NESTING = "G50_HPL_SHEET_NESTING"
G51_QUANTITY_RECONCILIATION = "G51_QUANTITY_RECONCILIATION"


def lint_sanitary_plumbing_qa(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G49. Check branch falls, trap protection, interceptor and water duty."""
    from .sanitary_plumbing_qa import audit_sanitary_plumbing

    return _craft_report(spec_or_path, audit_sanitary_plumbing, G49_SANITARY_PLUMBING_QA,
                         "sanitary_plumbing", strict)


def lint_hpl_sheet_nesting(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G50. Check sheet fit, grain direction, curves and material balance."""
    from .hpl_sheet_nesting import audit_hpl_sheet_nesting

    return _craft_report(spec_or_path, audit_hpl_sheet_nesting, G50_HPL_SHEET_NESTING, "sheet_nesting", strict)


def lint_quantity_reconciliation(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G51. Compare measured quantities with the declared trade schedule."""
    from .quantity_reconciliation import audit_quantity_reconciliation

    return _craft_report(spec_or_path, audit_quantity_reconciliation, G51_QUANTITY_RECONCILIATION,
                         "quantity_takeoff", strict)


G52_ROOF_STORMWATER_PV_QA = "G52_ROOF_STORMWATER_PV_QA"
G53_FIRE_EGRESS_UBBL_QA = "G53_FIRE_EGRESS_UBBL_QA"
G54_STRUCTURAL_RENO_SCREENING = "G54_STRUCTURAL_RENO_SCREENING"


def lint_roof_stormwater_pv_qa(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G52. Check catchments, blocked drains, coverings and solar modules."""
    from .roof_stormwater_pv_qa import audit_roof_stormwater_pv

    return _craft_report(spec_or_path, audit_roof_stormwater_pv, G52_ROOF_STORMWATER_PV_QA,
                         "roof_stormwater_pv", strict)


def lint_fire_egress_ubbl_qa(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G53. Screen life safety and measured escape networks."""
    from .fire_egress_ubbl_qa import audit_fire_egress

    return _craft_report(spec_or_path, audit_fire_egress, G53_FIRE_EGRESS_UBBL_QA, "fire_egress", strict)


def lint_structural_reno_screening(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G54. Refer wall, lintel and floor loading issues for engineering review."""
    from .structural_reno_screening import audit_structural_reno

    return _craft_report(spec_or_path, audit_structural_reno, G54_STRUCTURAL_RENO_SCREENING,
                         "structural_screening", strict)


G55_ACCESSIBILITY_MS1184_QA = "G55_ACCESSIBILITY_MS1184_QA"
G56_STAIRCASE_ERGONOMICS_QA = "G56_STAIRCASE_ERGONOMICS_QA"
G57_HANDOVER_PUNCHLIST_QA = "G57_HANDOVER_PUNCHLIST_QA"


def lint_accessibility_ms1184_qa(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G55. Review room accessibility, seated support and ramp access."""
    from .accessibility_ms1184_qa import audit_accessibility

    return _craft_report(spec_or_path, audit_accessibility, G55_ACCESSIBILITY_MS1184_QA, "accessibility", strict)


def lint_staircase_ergonomics_qa(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G56. Verify individual finished steps, the guard and the handrail."""
    from .staircase_ergonomics_qa import audit_staircase

    return _craft_report(spec_or_path, audit_staircase, G56_STAIRCASE_ERGONOMICS_QA, "staircase", strict)


def lint_handover_punchlist_qa(spec_or_path: Any, *, strict: bool = True) -> GateReport:
    """G57. Reconcile physical retests with the declared snag status."""
    from .handover_punchlist_qa import audit_handover_punchlist

    return _craft_report(spec_or_path, audit_handover_punchlist, G57_HANDOVER_PUNCHLIST_QA, "handover_punchlist", strict)
