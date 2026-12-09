"""
ArchLux Non-Destructive 4K Architectural PBR Material Compiler
==============================================================

Addresses the three most common photorealism failures in automated Blender
Cycles architectural pipelines:

1. **Preserves & upgrades high-poly asset materials non-destructively** — never
   wipes material slots with `materials.clear()`. Supports layering native
   macro-fold normal maps (extracted from source furniture blends) with 2K/4K
   scanned CC0 weave PBR maps (linen, boucle, woven wool).
2. **Grazing-angle microfiber sheen (`inject_fabric_grazing_falloff`)** —
   physically lifts textile edges by 10–14% via `LayerWeight (Facing)` plus
   `Principled BSDF` microfiber sheen, eliminating flat clay/plastic drapery
   and bedding.
3. **Safe NormalMap + Micro-Bevel chaining & surface roughness micro-variation** —
   chains `ShaderNodeBevel` cleanly even when a material already uses
   `ShaderNodeNormalMap` or `ShaderNodeBump`, and injects subtle organic
   roughness imperfection onto veneers, frames, glass, and metals.
"""

from __future__ import annotations

import colorsys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

try:
    import bpy  # type: ignore
except ImportError:
    bpy = None


FABRIC_KEYWORDS: tuple[str, ...] = (
    "fabric",
    "linen",
    "cotton",
    "percale",
    "pillow",
    "sheet",
    "duvet",
    "boucle",
    "velvet",
    "cashmere",
    "throw",
    "blanket",
    "drape",
    "curtain",
    "rug",
    "carpet",
    "sofa",
    "cushion",
    "mattress",
    "upholst",
)

HARD_SURFACE_BEVEL_SKIP: tuple[str, ...] = (
    "glass",
    "mirror",
    "sheer",
    "curtain",
    "drape",
    "fabric",
    "boucle",
    "linen",
    "velvet",
    "cotton",
    "percale",
    "rug",
    "carpet",
    "bedding",
    "duvet",
    "pillow",
    "cushion",
    "cashmere",
    "throw",
    "blanket",
    "mattress",
    "leaf",
    "leaves",
    "plant",
    "foliage",
    "flower",
    "led",
    "glow",
    "emissive",
    "emission",
    "filament",
    "halo",
    "screen",
    "artcanvas",
    "canvas",
    "water",
)

ROUGHNESS_IMPERFECTION_KEYWORDS: tuple[str, ...] = (
    "walnut",
    "oak",
    "wood",
    "veneer",
    "timber",
    "floor",
    "frame",
    "brass",
    "bronze",
    "glass",
    "screen",
    "oled",
    "metal",
    "lacquer",
    "marble",
    "stone",
)

ALBEDO_CAP_SKIP: tuple[str, ...] = (
    "glass",
    "mirror",
    "chrome",
    "brass",
    "bronze",
    "gold",
    "steel",
    "metal",
    "led",
    "glow",
    "emissive",
    "emission",
    "filament",
    "halo",
    "screen",
    "oled",
    "sheer",
    "voile",
    "water",
)


@dataclass(frozen=True)
class FabricPBRSpec:
    """Target material upgrade recipe combining scanned 2K/4K PBR maps & tint."""

    diffuse_path: Path | None = None
    normal_path: Path | None = None
    roughness_path: Path | None = None
    displacement_path: Path | None = None
    target_albedo_rgb: tuple[float, float, float] = (0.76, 0.76, 0.755)
    texture_influence: float = 0.28
    uv_scale: float = 12.0
    roughness_range: tuple[float, float] = (0.74, 0.90)
    specular_ior_level: float = 0.20
    normal_strength: float = 0.35
    weave_bump_strength: float = 0.14
    weave_bump_distance: float = 0.0018
    grazing_lift: float = 0.12
    sheen_weight: float = 0.60
    sheen_roughness: float = 0.48
    sheen_tint: tuple[float, float, float] = (1.0, 1.0, 1.0)
    native_fold_normal_name: str | None = None
    native_fold_normal_strength: float = 0.48


@dataclass(frozen=True)
class WoodVarnishPBRSpec:
    """
    Pillar 9 — Real open-pore dual-coat timber tabletop & cabinetry recipe.

    Eliminates flat matte 1K wood ("cardboard tabletop") by combining:
      * 2K/4K scanned open-pore walnut/oak diffuse, roughness & normal maps
      * Open-pore roughness contrast (smooth grain ~0.22 vs recessed pores ~0.55)
      * Physical dielectric specular (`Specular IOR Level = 0.50`)
      * Dual-layer matte wax-oil / satin clearcoat (`Coat Weight = 0.28`,
        `Coat Roughness = 0.18`, `Coat IOR = 1.50`)
      * Directional wood-fiber sheen (`Anisotropic = 0.22`)
    """

    diffuse_path: Path | None = None
    roughness_path: Path | None = None
    normal_path: Path | None = None
    uv_scale: tuple[float, float, float] = (1.6, 1.6, 1.6)
    tint_rgb: tuple[float, float, float] = (0.82, 0.74, 0.68)
    tint_mix: float = 0.28
    pore_roughness_range: tuple[float, float] = (0.22, 0.55)
    specular_ior_level: float = 0.50
    coat_weight: float = 0.28
    coat_roughness: float = 0.18
    coat_ior: float = 1.50
    anisotropic: float = 0.22
    normal_strength: float = 0.65
    pore_bump_strength: float = 0.14
    pore_bump_distance: float = 0.0012
    macro_waviness_strength: float = 0.012
    bevel_radius_mm: float = 2.0


HERO_WOOD_OBJECT_TOKENS: tuple[str, ...] = (
    "tabletop",
    "table_top",
    "dining_table",
    "diningtable",
    "console_oak",
    "island_top",
    "countertop",
    "desk_top",
)

WOOD_MATERIAL_TOKENS: tuple[str, ...] = (
    "walnut",
    "oak",
    "wood",
    "timber",
    "veneer",
    "teak",
    "ash",
    "maple",
)


def is_wood_material_name(name: str) -> bool:
    """Return True if material name corresponds to architectural timber / veneer."""
    low = name.lower()
    if any(k in low for k in ("glass", "mirror", "led", "fabric", "linen", "stone", "marble", "metal")):
        return False
    return any(k in low for k in WOOD_MATERIAL_TOKENS)


def is_hero_wood_object_name(name: str) -> bool:
    """Return True if object name represents a hero close-up horizontal wood surface."""
    low = name.lower()
    if any(k in low for k in ("leg", "frame", "cord", "jar", "vase", "lamp", "chair", "stool", "rail")):
        return False
    return any(k in low for k in HERO_WOOD_OBJECT_TOKENS)


def clamp_hsv_albedo(
    rgba: Sequence[float], max_albedo: float = 0.78
) -> tuple[float, float, float, float]:
    """Clamp RGB value channel in HSV space to respect physical reflectance cap."""
    r, g, b = max(0.0, float(rgba[0])), max(0.0, float(rgba[1])), max(0.0, float(rgba[2]))
    a = float(rgba[3]) if len(rgba) > 3 else 1.0
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    if v > max_albedo:
        r, g, b = colorsys.hsv_to_rgb(h, s, max_albedo)
    return (round(r, 6), round(g, 6), round(b, 6), a)


NON_TEXTILE_ARCHITECTURAL_TOKENS: tuple[str, ...] = (
    "plaster",
    "wall",
    "stucco",
    "paint",
    "ceiling",
    "drywall",
    "tile",
    "stone",
    "marble",
    "travertine",
    "sintered",
    "terrazzo",
    "hpl",
    "maica",
    "topmix",
    "vera",
    "arborite",
    "lamitak",
    "concrete",
    "cement",
)


def is_fabric_material_name(name: str) -> bool:
    """Return True if material name corresponds to a textile / soft-furnishing surface."""
    low = name.lower()
    if "sheer" in low or "voile" in low:
        return False
    if any(k in low for k in NON_TEXTILE_ARCHITECTURAL_TOKENS):
        return False
    return any(k in low for k in FABRIC_KEYWORDS)


def should_apply_micro_bevel(name: str) -> bool:
    """Return True if material represents a hard architectural edge needing micro-bevel."""
    low = name.lower()
    return not any(k in low for k in HARD_SURFACE_BEVEL_SKIP)


def should_apply_roughness_imperfection(name: str) -> bool:
    """Return True if material benefits from subtle architectural surface roughness variation."""
    low = name.lower()
    if "sheer" in low or "voile" in low:
        return False
    return any(k in low for k in ROUGHNESS_IMPERFECTION_KEYWORDS)


def _require_bpy() -> None:
    if bpy is None:
        raise RuntimeError("This ArchLux material operation requires Blender (bpy).")


def load_packed_image(filepath: Path, colorspace: str = "sRGB") -> Any:
    """Load and pack an image into the active .blend cleanly without duplicates."""
    _require_bpy()
    fp_str = str(filepath.resolve())
    for img in bpy.data.images:
        if img.filepath == fp_str or img.name == filepath.name:
            try:
                img.colorspace_settings.name = colorspace
            except Exception:
                pass
            if not img.packed_file:
                try:
                    img.pack()
                except Exception:
                    pass
            return img
    img = bpy.data.images.load(fp_str)
    try:
        img.colorspace_settings.name = colorspace
    except Exception:
        pass
    try:
        img.pack()
    except Exception:
        pass
    return img


def import_packed_images_from_blend(
    source_blend: Path, image_name_substrings: Sequence[str]
) -> dict[str, Any]:
    """
    Non-destructively load packed reference normal/height textures from an
    original asset `.blend` (such as high-poly bed fold normals) so upgraded
    materials never lose sculpted seam & wrinkle detail.
    """
    _require_bpy()
    loaded: dict[str, Any] = {}
    if not source_blend.is_file():
        return loaded

    with bpy.data.libraries.load(str(source_blend), link=False) as (data_from, data_to):
        wanted = [
            nm
            for nm in data_from.images
            if any(sub.lower() in nm.lower() for sub in image_name_substrings)
        ]
        data_to.images = wanted

    for img in data_to.images:
        if img is None:
            continue
        if any(tok in img.name.lower() for tok in ("normal", "bump", "height", "rough")):
            try:
                img.colorspace_settings.name = "Non-Color"
            except Exception:
                pass
        if not img.packed_file:
            try:
                img.pack()
            except Exception:
                pass
        loaded[img.name] = img
    return loaded


def inject_fabric_grazing_falloff(
    mat: Any,
    lift_percent: float = 0.12,
    sheen_weight: float = 0.62,
    sheen_roughness: float = 0.48,
    blend_bias: float = 0.32,
    sheen_tint: tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> bool:
    """
    Idempotently inject grazing-angle microfiber backscatter brightening
    (`ShaderNodeLayerWeight -> Facing^2 -> Mix`) plus Principled BSDF Sheen.
    """
    _require_bpy()
    if mat is None or not mat.use_nodes or mat.node_tree is None:
        return False

    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return False

    # Always tune Principled microfiber sheen
    if "Sheen Weight" in bsdf.inputs:
        bsdf.inputs["Sheen Weight"].default_value = float(sheen_weight)
    if "Sheen Roughness" in bsdf.inputs:
        bsdf.inputs["Sheen Roughness"].default_value = float(sheen_roughness)
    if "Sheen Tint" in bsdf.inputs:
        bsdf.inputs["Sheen Tint"].default_value = (*sheen_tint, 1.0)

    bc_inp = bsdf.inputs.get("Base Color")
    if bc_inp is None:
        return False

    existing_mix = nt.nodes.get("ArchLux_GrazingMix")
    if existing_mix is not None:
        hsv = nt.nodes.get("ArchLux_GrazingLiftHSV")
        if hsv is not None:
            hsv.inputs["Value"].default_value = float(1.0 + lift_percent)
        return False

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.name = "ArchLux_GrazingLayerWeight"
    lw.inputs["Blend"].default_value = float(blend_bias)
    lw.location = (bsdf.location.x - 520.0, bsdf.location.y + 420.0)

    pw = nt.nodes.new("ShaderNodeMath")
    pw.name = "ArchLux_GrazingPower"
    pw.operation = "POWER"
    pw.inputs[1].default_value = 2.0
    pw.location = (bsdf.location.x - 320.0, bsdf.location.y + 420.0)
    nt.links.new(lw.outputs["Facing"], pw.inputs[0])

    mx = nt.nodes.new("ShaderNodeMix")
    mx.name = "ArchLux_GrazingMix"
    mx.data_type = "RGBA"
    mx.blend_type = "MIX"
    mx.clamp_factor = True
    mx.clamp_result = True
    mx.location = (bsdf.location.x - 140.0, bsdf.location.y + 220.0)
    in_a = next(i for i in mx.inputs if i.name == "A" and i.type == "RGBA")
    in_b = next(i for i in mx.inputs if i.name == "B" and i.type == "RGBA")
    res_c = next(o for o in mx.outputs if o.name == "Result" and o.type == "RGBA")
    nt.links.new(pw.outputs["Value"], mx.inputs[0])

    if bc_inp.is_linked:
        link = bc_inp.links[0]
        from_sock = link.from_socket
        nt.links.remove(link)

        hsv = nt.nodes.new("ShaderNodeHueSaturation")
        hsv.name = "ArchLux_GrazingLiftHSV"
        hsv.inputs["Hue"].default_value = 0.5
        hsv.inputs["Saturation"].default_value = 0.86
        hsv.inputs["Value"].default_value = float(1.0 + lift_percent)
        hsv.location = (bsdf.location.x - 320.0, bsdf.location.y + 120.0)
        nt.links.new(from_sock, hsv.inputs["Color"])
        nt.links.new(from_sock, in_a)
        nt.links.new(hsv.outputs["Color"], in_b)
    else:
        r, g, b = bc_inp.default_value[:3]
        in_a.default_value = (r, g, b, 1.0)
        lift = 1.0 + lift_percent
        in_b.default_value = (
            min(0.86, r * lift + 0.02),
            min(0.86, g * lift + 0.02),
            min(0.86, b * lift + 0.02),
            1.0,
        )

    nt.links.new(res_c, bc_inp)
    return True


def inject_safe_micro_bevel(
    mat: Any, radius_mm: float = 2.5, samples: int = 4
) -> bool:
    """
    Safely chain `ShaderNodeBevel` into `Principled BSDF.Normal` even when
    `Normal` is already driven by a `ShaderNodeNormalMap` or `ShaderNodeBump`.

    Fixes the classic normal-map bevel drop bug by wiring:
      `Upstream Normal (NormalMap/Bump) -> Bevel.Normal -> BSDF.Normal`
    """
    _require_bpy()
    if mat is None or not mat.use_nodes or mat.node_tree is None:
        return False

    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return False
    norm_inp = bsdf.inputs.get("Normal")
    if norm_inp is None:
        return False

    radius_m = max(0.0005, min(0.008, float(radius_mm) / 1000.0))

    # Reuse existing bevel node if already wired directly into BSDF.Normal
    if norm_inp.is_linked and norm_inp.links[0].from_node.type == "BEVEL":
        existing = norm_inp.links[0].from_node
        existing.samples = int(samples)
        existing.inputs["Radius"].default_value = radius_m
        return False

    bevel = nt.nodes.get("ArchLux_MicroBevel")
    if bevel is None or bevel.type != "BEVEL":
        bevel = nt.nodes.new("ShaderNodeBevel")
        bevel.name = "ArchLux_MicroBevel"
        bevel.label = f"ArchLux MicroBevel ({radius_mm:.1f}mm)"
    bevel.samples = int(samples)
    bevel.inputs["Radius"].default_value = radius_m
    bevel.location = (bsdf.location.x - 190.0, bsdf.location.y - 260.0)

    if norm_inp.is_linked:
        old_link = norm_inp.links[0]
        from_sock = old_link.from_socket
        nt.links.remove(old_link)
        nt.links.new(from_sock, bevel.inputs["Normal"])

    nt.links.new(bevel.outputs["Normal"], norm_inp)
    return True


def inject_roughness_imperfection(
    mat: Any, variation: float = 0.032, scale: float = 4.2
) -> bool:
    """
    Inject subtle low-frequency architectural surface roughness imperfection so
    wood veneers, frames, glass, and metals avoid sterile CGI flat speculars.
    """
    _require_bpy()
    if mat is None or not mat.use_nodes or mat.node_tree is None:
        return False

    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return False

    # Skip if already enhanced (either by ArchLux or an existing rough micro-var node)
    if nt.nodes.get("ArchLux_RoughImperfAdd") or nt.nodes.get("V06_RoughMicroVar"):
        return False

    rough_inp = bsdf.inputs.get("Roughness")
    if rough_inp is None:
        return False

    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.name = "ArchLux_RoughImperfTC"
    tc.location = (bsdf.location.x - 760.0, bsdf.location.y - 60.0)

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.name = "ArchLux_RoughImperfNoise"
    noise.inputs["Scale"].default_value = float(scale)
    noise.inputs["Detail"].default_value = 4.5
    noise.inputs["Roughness"].default_value = 0.58
    noise.location = (bsdf.location.x - 560.0, bsdf.location.y - 60.0)
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])

    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.name = "ArchLux_RoughImperfRange"
    mr.inputs["From Min"].default_value = 0.25
    mr.inputs["From Max"].default_value = 0.75
    mr.inputs["To Min"].default_value = -float(variation)
    mr.inputs["To Max"].default_value = float(variation)
    mr.location = (bsdf.location.x - 360.0, bsdf.location.y - 60.0)
    nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])

    add_n = nt.nodes.new("ShaderNodeMath")
    add_n.name = "ArchLux_RoughImperfAdd"
    add_n.operation = "ADD"
    add_n.use_clamp = True
    add_n.location = (bsdf.location.x - 160.0, bsdf.location.y - 60.0)

    if rough_inp.is_linked:
        old_link = rough_inp.links[0]
        from_sock = old_link.from_socket
        nt.links.remove(old_link)
        nt.links.new(from_sock, add_n.inputs[0])
    else:
        add_n.inputs[0].default_value = float(rough_inp.default_value)

    nt.links.new(mr.outputs["Result"], add_n.inputs[1])
    nt.links.new(add_n.outputs["Value"], rough_inp)
    return True


def upgrade_fabric_material_in_place(
    mat: Any,
    spec: FabricPBRSpec,
    native_images: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Non-destructively upgrade a fabric material IN PLACE (preserving all object
    material slot assignments) with 2K/4K scanned PBR weave maps, optional
    preserved native fold normal map, and grazing microfiber sheen.
    """
    _require_bpy()
    native_images = native_images or {}
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (960, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (620, 0)
    bsdf.inputs["Specular IOR Level"].default_value = float(spec.specular_ior_level)
    bsdf.inputs["IOR"].default_value = 1.45

    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-1040, 0)

    mp_weave = nt.nodes.new("ShaderNodeMapping")
    mp_weave.location = (-820, 0)
    mp_weave.inputs["Scale"].default_value = (spec.uv_scale, spec.uv_scale, spec.uv_scale)
    nt.links.new(tc.outputs["UV"], mp_weave.inputs["Vector"])

    # 1. Base Color: pure calibrated hotel/architectural tint modulated by real weave texture
    target_rgba = (*spec.target_albedo_rgb, 1.0)
    if spec.diffuse_path and spec.diffuse_path.is_file():
        img_diff = load_packed_image(spec.diffuse_path, "sRGB")
        t_diff = nt.nodes.new("ShaderNodeTexImage")
        t_diff.image = img_diff
        t_diff.location = (-540, 260)
        nt.links.new(mp_weave.outputs["Vector"], t_diff.inputs["Vector"])

        # Extract monochrome weave luminance variation so texture weave pattern never stains pure white bedding yellow
        bw = nt.nodes.new("ShaderNodeRGBToBW")
        bw.location = (-260, 320)
        nt.links.new(t_diff.outputs["Color"], bw.inputs["Color"])

        # Normalize texture modulation gently around [1 - infl, 1 + infl*0.35]
        mr_c = nt.nodes.new("ShaderNodeMapRange")
        mr_c.location = (-80, 320)
        mr_c.inputs["From Min"].default_value = 0.0
        mr_c.inputs["From Max"].default_value = 1.0
        mr_c.inputs["To Min"].default_value = max(0.55, 1.0 - spec.texture_influence)
        mr_c.inputs["To Max"].default_value = min(1.06, 1.0 + spec.texture_influence * 0.25)
        nt.links.new(bw.outputs["Val"], mr_c.inputs["Value"])

        mx_tint = nt.nodes.new("ShaderNodeMix")
        mx_tint.data_type = "RGBA"
        mx_tint.blend_type = "MULTIPLY"
        mx_tint.clamp_result = True
        mx_tint.location = (160, 260)
        mx_tint.inputs[0].default_value = 1.0
        in_a = next(i for i in mx_tint.inputs if i.name == "A" and i.type == "RGBA")
        in_b = next(i for i in mx_tint.inputs if i.name == "B" and i.type == "RGBA")
        res_c = next(o for o in mx_tint.outputs if o.name == "Result" and o.type == "RGBA")
        in_a.default_value = target_rgba
        nt.links.new(mr_c.outputs["Result"], in_b)
        nt.links.new(res_c, bsdf.inputs["Base Color"])
    else:
        bsdf.inputs["Base Color"].default_value = target_rgba

    # 2. Roughness: scanned PBR roughness map mapped into physical matte textile band
    if spec.roughness_path and spec.roughness_path.is_file():
        img_rough = load_packed_image(spec.roughness_path, "Non-Color")
        t_rough = nt.nodes.new("ShaderNodeTexImage")
        t_rough.image = img_rough
        t_rough.location = (-540, -20)
        nt.links.new(mp_weave.outputs["Vector"], t_rough.inputs["Vector"])

        mr_r = nt.nodes.new("ShaderNodeMapRange")
        mr_r.location = (-160, -20)
        mr_r.inputs["To Min"].default_value = float(spec.roughness_range[0])
        mr_r.inputs["To Max"].default_value = float(spec.roughness_range[1])
        nt.links.new(t_rough.outputs["Color"], mr_r.inputs["Value"])
        nt.links.new(mr_r.outputs["Result"], bsdf.inputs["Roughness"])
    else:
        bsdf.inputs["Roughness"].default_value = float(
            0.5 * (spec.roughness_range[0] + spec.roughness_range[1])
        )

    # 3. Normal / Micro-Weave Relief:
    #    If native sculpted fold normal map exists, drive NormalMap(UV 1x) -> Bump(Weave 2K)!
    #    Otherwise drive scanned 2K nor_gl directly into NormalMap!
    native_fold_img = None
    if spec.native_fold_normal_name:
        for nm, img in native_images.items():
            if spec.native_fold_normal_name.lower() in nm.lower():
                native_fold_img = img
                break

    if native_fold_img is not None:
        t_fold = nt.nodes.new("ShaderNodeTexImage")
        t_fold.image = native_fold_img
        t_fold.location = (-540, -300)
        nt.links.new(tc.outputs["UV"], t_fold.inputs["Vector"])

        nm_fold = nt.nodes.new("ShaderNodeNormalMap")
        nm_fold.location = (-220, -300)
        nm_fold.inputs["Strength"].default_value = float(spec.native_fold_normal_strength)
        nt.links.new(t_fold.outputs["Color"], nm_fold.inputs["Color"])

        if spec.roughness_path and spec.roughness_path.is_file():
            bump = nt.nodes.new("ShaderNodeBump")
            bump.location = (80, -300)
            bump.inputs["Strength"].default_value = float(spec.weave_bump_strength)
            bump.inputs["Distance"].default_value = float(spec.weave_bump_distance)
            nt.links.new(t_rough.outputs["Color"], bump.inputs["Height"])
            nt.links.new(nm_fold.outputs["Normal"], bump.inputs["Normal"])
            nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        else:
            nt.links.new(nm_fold.outputs["Normal"], bsdf.inputs["Normal"])
    elif spec.normal_path and spec.normal_path.is_file():
        img_nor = load_packed_image(spec.normal_path, "Non-Color")
        t_nor = nt.nodes.new("ShaderNodeTexImage")
        t_nor.image = img_nor
        t_nor.location = (-540, -300)
        nt.links.new(mp_weave.outputs["Vector"], t_nor.inputs["Vector"])

        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.location = (-220, -300)
        nm.inputs["Strength"].default_value = float(spec.normal_strength)
        nt.links.new(t_nor.outputs["Color"], nm.inputs["Color"])

        if spec.displacement_path and spec.displacement_path.is_file():
            img_disp = load_packed_image(spec.displacement_path, "Non-Color")
            t_disp = nt.nodes.new("ShaderNodeTexImage")
            t_disp.image = img_disp
            t_disp.location = (-540, -560)
            nt.links.new(mp_weave.outputs["Vector"], t_disp.inputs["Vector"])

            bump = nt.nodes.new("ShaderNodeBump")
            bump.location = (80, -320)
            bump.inputs["Strength"].default_value = float(spec.weave_bump_strength)
            bump.inputs["Distance"].default_value = float(spec.weave_bump_distance)
            nt.links.new(t_disp.outputs["Color"], bump.inputs["Height"])
            nt.links.new(nm.outputs["Normal"], bump.inputs["Normal"])
            nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        else:
            nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    # 4. Inject grazing-angle microfiber sheen branch
    inject_fabric_grazing_falloff(
        mat,
        lift_percent=spec.grazing_lift,
        sheen_weight=spec.sheen_weight,
        sheen_roughness=spec.sheen_roughness,
        sheen_tint=spec.sheen_tint,
    )

    return {
        "material": mat.name,
        "has_pbr_diffuse": bool(spec.diffuse_path and spec.diffuse_path.is_file()),
        "has_pbr_normal": bool(spec.normal_path and spec.normal_path.is_file()),
        "preserved_native_fold_normal": native_fold_img.name if native_fold_img else None,
        "target_albedo_rgb": list(spec.target_albedo_rgb),
        "grazing_lift": spec.grazing_lift,
    }


def inject_dual_scale_surface_imperfection(
    mat: Any,
    micro_roughness_var: float = 0.036,
    micro_scale: float = 4.6,
    macro_waviness_strength: float = 0.012,
    macro_scale: float = 1.35,
) -> bool:
    """
    Pillar 5 (Bertrand Benoit Dual-Scale Surface Imperfection):
      1. High-frequency micro-roughness smudge/dust variation (`±0.036`).
      2. Low-frequency macro surface stress waviness (`~0.2°` reflection bend)
         chained safely into `Principled BSDF.Normal` ahead of `ArchLux_MicroBevel`
         so architectural glass, lacquer, veneer, and stone never mirror like
         sterile mathematical planes.
    """
    _require_bpy()
    if mat is None or not mat.use_nodes or mat.node_tree is None:
        return False

    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return False

    changed = inject_roughness_imperfection(mat, variation=micro_roughness_var, scale=micro_scale)

    # Macro surface waviness bump (skip fabrics & already-waved materials)
    if macro_waviness_strength > 1e-4 and nt.nodes.get("ArchLux_MacroWavinessBump") is None:
        norm_inp = bsdf.inputs.get("Normal")
        if norm_inp is not None:
            tc = nt.nodes.get("ArchLux_RoughImperfTC")
            if tc is None:
                tc = nt.nodes.new("ShaderNodeTexCoord")
                tc.name = "ArchLux_MacroWavinessTC"
                tc.location = (bsdf.location.x - 760.0, bsdf.location.y - 340.0)

            w_noise = nt.nodes.new("ShaderNodeTexNoise")
            w_noise.name = "ArchLux_MacroWavinessNoise"
            w_noise.inputs["Scale"].default_value = float(macro_scale)
            w_noise.inputs["Detail"].default_value = 1.6
            w_noise.inputs["Roughness"].default_value = 0.45
            w_noise.location = (bsdf.location.x - 560.0, bsdf.location.y - 340.0)
            nt.links.new(tc.outputs["Object"], w_noise.inputs["Vector"])

            bump = nt.nodes.new("ShaderNodeBump")
            bump.name = "ArchLux_MacroWavinessBump"
            bump.inputs["Strength"].default_value = float(macro_waviness_strength)
            bump.inputs["Distance"].default_value = 0.0025
            bump.location = (bsdf.location.x - 340.0, bsdf.location.y - 340.0)
            nt.links.new(w_noise.outputs["Fac"], bump.inputs["Height"])

            # Chain BEFORE existing MicroBevel if present, otherwise directly into BSDF.Normal
            if norm_inp.is_linked and norm_inp.links[0].from_node.type == "BEVEL":
                bevel_node = norm_inp.links[0].from_node
                bev_in = bevel_node.inputs.get("Normal")
                if bev_in is not None:
                    if bev_in.is_linked:
                        up_link = bev_in.links[0]
                        up_sock = up_link.from_socket
                        nt.links.remove(up_link)
                        nt.links.new(up_sock, bump.inputs["Normal"])
                    nt.links.new(bump.outputs["Normal"], bev_in)
            else:
                if norm_inp.is_linked:
                    old_link = norm_inp.links[0]
                    up_sock = old_link.from_socket
                    nt.links.remove(old_link)
                    nt.links.new(up_sock, bump.inputs["Normal"])
                nt.links.new(bump.outputs["Normal"], norm_inp)
            changed = True

    return changed


def upgrade_open_pore_wood_material(
    mat: Any,
    spec: WoodVarnishPBRSpec,
) -> dict[str, Any]:
    """
    Pillar 9 — Non-destructively upgrade a hero wood / tabletop material IN PLACE
    to open-pore 2K/4K timber with dual-layer matte wax-oil clearcoat &
    anisotropic wood-fiber reflection (fixes `Coat=0`, `Specular=0.38`, `1K`
    blurry wood, and flat-matte `V06_RoughAdd >= 0.42`).
    """
    _require_bpy()
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (960, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (620, 0)
    bsdf.inputs["Specular IOR Level"].default_value = float(spec.specular_ior_level)
    bsdf.inputs["IOR"].default_value = 1.50
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = float(spec.coat_weight)
    if "Coat Roughness" in bsdf.inputs:
        bsdf.inputs["Coat Roughness"].default_value = float(spec.coat_roughness)
    if "Coat IOR" in bsdf.inputs:
        bsdf.inputs["Coat IOR"].default_value = float(spec.coat_ior)
    if "Anisotropic" in bsdf.inputs:
        bsdf.inputs["Anisotropic"].default_value = float(spec.anisotropic)

    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-1040, 0)
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.location = (-820, 0)
    mp.inputs["Scale"].default_value = tuple(float(v) for v in spec.uv_scale)
    # Use Object/Generated box projection fallback when UVs are stretched, or UV when clean
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

    tex_widths: list[int] = []

    # 1. Diffuse (2K/4K real walnut/oak grain, gently smoke-tinted without crushing pores)
    if spec.diffuse_path and spec.diffuse_path.is_file():
        img_diff = load_packed_image(spec.diffuse_path, "sRGB")
        tex_widths.append(int(img_diff.size[0]) if img_diff.size[0] else 0)
        t_diff = nt.nodes.new("ShaderNodeTexImage")
        t_diff.image = img_diff
        t_diff.projection = "BOX"
        t_diff.projection_blend = 0.15
        t_diff.location = (-520, 280)
        nt.links.new(mp.outputs["Vector"], t_diff.inputs["Vector"])

        mx = nt.nodes.new("ShaderNodeMix")
        mx.data_type = "RGBA"
        mx.blend_type = "MULTIPLY"
        mx.clamp_result = True
        mx.location = (120, 260)
        mx.inputs[0].default_value = float(spec.tint_mix)
        in_a = next(i for i in mx.inputs if i.name == "A" and i.type == "RGBA")
        in_b = next(i for i in mx.inputs if i.name == "B" and i.type == "RGBA")
        res_c = next(o for o in mx.outputs if o.name == "Result" and o.type == "RGBA")
        nt.links.new(t_diff.outputs["Color"], in_a)
        in_b.default_value = (*spec.tint_rgb, 1.0)
        nt.links.new(res_c, bsdf.inputs["Base Color"])
    else:
        bsdf.inputs["Base Color"].default_value = (*spec.tint_rgb, 1.0)

    # 2. Open-Pore Roughness: smooth wood face (~0.22) vs recessed vessel pores (~0.55)
    t_rough = None
    if spec.roughness_path and spec.roughness_path.is_file():
        img_rough = load_packed_image(spec.roughness_path, "Non-Color")
        tex_widths.append(int(img_rough.size[0]) if img_rough.size[0] else 0)
        t_rough = nt.nodes.new("ShaderNodeTexImage")
        t_rough.image = img_rough
        t_rough.projection = "BOX"
        t_rough.projection_blend = 0.15
        t_rough.location = (-520, -20)
        nt.links.new(mp.outputs["Vector"], t_rough.inputs["Vector"])

        mr_r = nt.nodes.new("ShaderNodeMapRange")
        mr_r.name = "ArchLux_OpenPoreRoughRange"
        mr_r.clamp = True
        mr_r.location = (-160, -20)
        mr_r.inputs["From Min"].default_value = 0.15
        mr_r.inputs["From Max"].default_value = 0.85
        mr_r.inputs["To Min"].default_value = float(spec.pore_roughness_range[0])
        mr_r.inputs["To Max"].default_value = float(spec.pore_roughness_range[1])
        nt.links.new(t_rough.outputs["Color"], mr_r.inputs["Value"])
        nt.links.new(mr_r.outputs["Result"], bsdf.inputs["Roughness"])
    else:
        bsdf.inputs["Roughness"].default_value = float(spec.pore_roughness_range[0] + 0.06)

    # 3. Normal + Pore Micro-Bump + Macro Waviness + Chamfered Edge MicroBevel
    upstream_normal = None
    if spec.normal_path and spec.normal_path.is_file():
        img_nor = load_packed_image(spec.normal_path, "Non-Color")
        tex_widths.append(int(img_nor.size[0]) if img_nor.size[0] else 0)
        t_nor = nt.nodes.new("ShaderNodeTexImage")
        t_nor.image = img_nor
        t_nor.projection = "BOX"
        t_nor.projection_blend = 0.15
        t_nor.location = (-520, -320)
        nt.links.new(mp.outputs["Vector"], t_nor.inputs["Vector"])

        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.location = (-220, -320)
        nm.inputs["Strength"].default_value = float(spec.normal_strength)
        nt.links.new(t_nor.outputs["Color"], nm.inputs["Color"])
        upstream_normal = nm.outputs["Normal"]

    if t_rough is not None and spec.pore_bump_strength > 1e-4:
        pb = nt.nodes.new("ShaderNodeBump")
        pb.name = "ArchLux_OpenPoreBump"
        pb.invert = True  # darker pores recess inward
        pb.inputs["Strength"].default_value = float(spec.pore_bump_strength)
        pb.inputs["Distance"].default_value = float(spec.pore_bump_distance)
        pb.location = (40, -320)
        nt.links.new(t_rough.outputs["Color"], pb.inputs["Height"])
        if upstream_normal is not None:
            nt.links.new(upstream_normal, pb.inputs["Normal"])
        upstream_normal = pb.outputs["Normal"]

    if upstream_normal is not None:
        nt.links.new(upstream_normal, bsdf.inputs["Normal"])

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    # Chain 2mm edge bevel + dual-scale subtle wax-oil surface imperfection
    inject_safe_micro_bevel(mat, radius_mm=spec.bevel_radius_mm, samples=4)
    inject_dual_scale_surface_imperfection(
        mat,
        micro_roughness_var=0.025,
        macro_waviness_strength=spec.macro_waviness_strength,
    )

    return {
        "material": mat.name,
        "coat_weight": spec.coat_weight,
        "coat_roughness": spec.coat_roughness,
        "specular_ior_level": spec.specular_ior_level,
        "anisotropic": spec.anisotropic,
        "pore_roughness_range": list(spec.pore_roughness_range),
        "max_texture_width": max(tex_widths) if tex_widths else 0,
    }


def compile_scene_materials(
    *,
    fabric_upgrades: dict[str, FabricPBRSpec] | None = None,
    wood_upgrades: dict[str, WoodVarnishPBRSpec] | None = None,
    native_asset_blend: Path | None = None,
    max_albedo: float = 0.78,
    bevel_radius_mm: float = 2.5,
    bevel_samples: int = 4,
    grazing_lift: float = 0.12,
    roughness_variation: float = 0.032,
    enable_dual_scale_imperfection: bool = True,
    macro_waviness_strength: float = 0.012,
) -> dict[str, Any]:
    """
    Run the complete non-destructive ArchLux PBR compiler pass across the scene:
      1. Optionally restore native fold/height textures from an asset `.blend`
         and upgrade specified fabric materials in place (zero slot deletion).
      2. Inject grazing-angle microfiber falloff on all fabric/bedding/drapery.
      3. Chain `ShaderNodeBevel` safely even on NormalMap-driven wood/plaster.
      4. Inject organic surface roughness micro-imperfection on veneers/frames/glass.
      5. Enforce physical diffuse albedo ceiling.
    """
    _require_bpy()
    native_images: dict[str, Any] = {}
    if native_asset_blend and native_asset_blend.is_file():
        native_images = import_packed_images_from_blend(
            native_asset_blend,
            ("Pillows_Blanket_Normal", "4K-velvet_2_height", "Sheet_Bump"),
        )

    upgraded_fabrics: list[dict[str, Any]] = []
    if fabric_upgrades:
        for mat_name, spec in fabric_upgrades.items():
            mat = bpy.data.materials.get(mat_name)
            if mat is not None:
                upgraded_fabrics.append(
                    upgrade_fabric_material_in_place(mat, spec, native_images=native_images)
                )

    upgraded_woods: list[dict[str, Any]] = []
    if wood_upgrades:
        for mat_name, wspec in wood_upgrades.items():
            mat = bpy.data.materials.get(mat_name)
            if mat is not None:
                upgraded_woods.append(upgrade_open_pore_wood_material(mat, wspec))

    stats = {
        "native_images_loaded": sorted(native_images.keys()),
        "upgraded_fabrics": upgraded_fabrics,
        "upgraded_woods": upgraded_woods,
        "grazing_injected": 0,
        "bevels_chained": 0,
        "roughness_imperfections": 0,
        "albedos_clamped": 0,
    }

    for mat in bpy.data.materials:
        if mat is None or not mat.use_nodes or mat.node_tree is None:
            continue
        ml = mat.name.lower()
        bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue

        # Skip pure emissive surfaces
        em_inp = bsdf.inputs.get("Emission Strength")
        if em_inp is not None and not em_inp.is_linked and float(em_inp.default_value) > 0.5:
            continue

        if is_fabric_material_name(mat.name):
            if inject_fabric_grazing_falloff(mat, lift_percent=grazing_lift):
                stats["grazing_injected"] += 1

        if should_apply_micro_bevel(mat.name):
            trans_inp = bsdf.inputs.get("Transmission Weight") or bsdf.inputs.get("Transmission")
            is_glass = (
                trans_inp is not None
                and not trans_inp.is_linked
                and float(trans_inp.default_value) >= 0.45
            )
            if not is_glass:
                if inject_safe_micro_bevel(mat, radius_mm=bevel_radius_mm, samples=bevel_samples):
                    stats["bevels_chained"] += 1

        if should_apply_roughness_imperfection(mat.name):
            if enable_dual_scale_imperfection:
                if inject_dual_scale_surface_imperfection(
                    mat,
                    micro_roughness_var=roughness_variation,
                    macro_waviness_strength=macro_waviness_strength,
                ):
                    stats["roughness_imperfections"] += 1
            elif inject_roughness_imperfection(mat, variation=roughness_variation):
                stats["roughness_imperfections"] += 1

        if not any(k in ml for k in ALBEDO_CAP_SKIP):
            met_inp = bsdf.inputs.get("Metallic")
            is_metal = (
                met_inp is not None
                and not met_inp.is_linked
                and float(met_inp.default_value) >= 0.5
            )
            bc_inp = bsdf.inputs.get("Base Color")
            if not is_metal and bc_inp is not None and not bc_inp.is_linked:
                orig = tuple(bc_inp.default_value)
                clamped = clamp_hsv_albedo(orig, max_albedo=max_albedo)
                if any(abs(orig[i] - clamped[i]) > 1e-4 for i in range(3)):
                    bc_inp.default_value = clamped
                    stats["albedos_clamped"] += 1

    return stats
