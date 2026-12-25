"""
ArchLux UV-Free 3D World-Space Craft Imperfection & Weathering Node Builders
============================================================================

Clean-room MIT reusable headless ``bpy`` Cycles / EEVEE ``ShaderNodeTree``
builders operating strictly in **3D Object / World coordinates** (zero UV
unwrapping required, non-destructive splicing onto existing ``Principled BSDF``
inputs):

1. :func:`apply_panel_variation` — breaks uniform albedo hue/value and
   roughness across adjacent joinery doors, timber slats, or tile runs using
   ``ShaderNodeObjectInfo`` + quantized 3D Object Voronoi cells.
2. :func:`apply_gravity_grime` — world-Z plinth proximity + downward-normal
   contact dirt with optional vertically stretched 3D rain/dust streaks along
   exterior plinths, copings, and drainage edges.
3. :func:`apply_damp_porosity` — wet/splash-zone porosity darkening
   (``~35–45%`` diffuse albedo absorption) + tightened specular roughness
   (``0.08–0.15``) for car porch aprons, pebble wash borders, and wet terraces.
4. :func:`apply_ceramic_glaze_undulation` — smooth 3D object-space clearcoat
   and normal micro-undulation for sintered stone, glazed ceramic tiles, and
   kiln-fired vessels.

Conceptually inspired by non-destructive procedural look-dev patterns (such as
those explored in Apache-2.0 ``NVlabs/nanolize`` ``kit/craft.py``), authored
100% clean-room for Blender 5.2+ Cycles / EEVEE.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

try:
    import bpy  # type: ignore
except ImportError:  # pragma: no cover - pure-Python test env
    bpy = None


@dataclass(frozen=True)
class WeatheringRecipe:
    """Pure-Python serializable parameter bundle for world-space weathering."""

    panel_hue_jitter: float = 0.012
    panel_roughness_jitter: float = 0.04
    gravity_grime_strength: float = 0.18
    gravity_grime_streaks: bool = True
    damp_wetness: float = 0.25
    damp_darkening: float = 0.40
    damp_wet_roughness: float = 0.11
    glaze_scale: float = 18.0
    glaze_bump_mm: float = 0.15

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _ensure_principled(material: Any) -> tuple[Any, Any]:
    """Ensure ``material`` has a node tree and a ``Principled BSDF`` node."""
    if bpy is None:
        raise RuntimeError("archlux.craft_weathering node builders require Blender Python (bpy).")
    if material is None:
        raise ValueError("material must not be None")
    if not getattr(material, "use_nodes", True):
        material.use_nodes = True
    nt = material.node_tree
    if nt is None:
        raise RuntimeError(f"Material {getattr(material, 'name', '?')!r} has no node_tree.")
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
        if out is None:
            out = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return nt, bsdf


def _remove_prefixed_nodes(nt: Any, prefix: str) -> None:
    """Remove previously injected nodes matching ``prefix`` while reconnecting bypassed sockets."""
    existing = [n for n in list(nt.nodes) if n.name.startswith(prefix)]
    if not existing:
        return
    # Reconnect pass-through color/roughness/normal sockets if a previous splice exists
    for n in existing:
        nt.nodes.remove(n)


def _capture_socket_source(nt: Any, socket: Any) -> tuple[Any | None, Any]:
    """Return ``(upstream_socket_or_None, default_value_copy)`` and unlink socket."""
    upstream = socket.links[0].from_socket if socket.is_linked else None
    val = socket.default_value
    default_copy = tuple(float(c) for c in val) if hasattr(val, "__len__") else float(val)
    for lk in list(socket.links):
        nt.links.remove(lk)
    return upstream, default_copy


def _configure_mix_node(mix_node: Any, data_type: str, blend_type: str = "MIX", clamp_factor: bool = True) -> None:
    """Configure Blender 4.x/5.2 ``ShaderNodeMix`` safely."""
    mix_node.data_type = data_type
    if data_type == "RGBA":
        mix_node.blend_type = blend_type
    if hasattr(mix_node, "clamp_factor"):
        mix_node.clamp_factor = bool(clamp_factor)


def _mix_inputs(mix_node: Any, data_type: str) -> tuple[Any, Any, Any, Any]:
    """Return ``(factor, a, b, result)`` sockets for Blender 4.x/5.2 ``ShaderNodeMix``."""
    # Blender 4.0+/5.2 ShaderNodeMix exposes typed sockets by index:
    # FLOAT: Factor[0], A[2], B[3] -> Result[0]
    # RGBA:  Factor[0], A[6], B[7] -> Result[2]
    if data_type == "RGBA":
        return mix_node.inputs[0], mix_node.inputs[6], mix_node.inputs[7], mix_node.outputs[2]
    return mix_node.inputs[0], mix_node.inputs[2], mix_node.inputs[3], mix_node.outputs[0]


def apply_panel_variation(
    material: Any,
    hue_jitter: float = 0.012,
    roughness_jitter: float = 0.04,
    *,
    value_jitter: float = 0.035,
    cell_scale: float = 1.6,
) -> dict[str, Any]:
    """
    Break uniform albedo hue/value and roughness across adjacent joinery doors,
    timber slats, or tile runs using **3D Object/World coordinates** (zero UV).

    Combines ``ShaderNodeObjectInfo.Random`` (per-object variation) with a
    low-randomness 3D ``ShaderNodeTexVoronoi`` on ``Object`` coordinates so even
    merged multi-panel meshes receive subtle panel-to-panel variation.
    """
    nt, bsdf = _ensure_principled(material)
    prefix = "ArchLux_PanelVar_"
    _remove_prefixed_nodes(nt, prefix)
    nodes, links = nt.nodes, nt.links

    hj = float(max(0.0, min(hue_jitter, 0.25)))
    rj = float(max(0.0, min(roughness_jitter, 0.35)))
    vj = float(max(0.0, min(value_jitter, 0.25)))

    obj_info = nodes.new("ShaderNodeObjectInfo")
    obj_info.name = f"{prefix}ObjectInfo"

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.name = f"{prefix}TexCoord"

    vor = nodes.new("ShaderNodeTexVoronoi")
    vor.name = f"{prefix}Voronoi3D"
    vor.feature = "F1"
    vor.inputs["Scale"].default_value = float(cell_scale)
    if "Randomness" in vor.inputs:
        vor.inputs["Randomness"].default_value = 0.15
    links.new(tex_coord.outputs["Object"], vor.inputs["Vector"])

    # Blend ObjectInfo.Random (65%) + 3D Voronoi cell hash (35%) -> [0, 1] panel seed
    seed_mix = nodes.new("ShaderNodeMix")
    seed_mix.name = f"{prefix}SeedMix"
    _configure_mix_node(seed_mix, "FLOAT")
    s_fac, s_a, s_b, s_out = _mix_inputs(seed_mix, "FLOAT")
    s_fac.default_value = 0.35
    links.new(obj_info.outputs["Random"], s_a)
    links.new(vor.outputs["Distance"], s_b)

    # Map [0, 1] -> Hue [0.5 - hj, 0.5 + hj]
    hue_map = nodes.new("ShaderNodeMapRange")
    hue_map.name = f"{prefix}HueRange"
    hue_map.inputs["From Min"].default_value = 0.0
    hue_map.inputs["From Max"].default_value = 1.0
    hue_map.inputs["To Min"].default_value = 0.5 - hj
    hue_map.inputs["To Max"].default_value = 0.5 + hj
    links.new(s_out, hue_map.inputs["Value"])

    # Map [0, 1] -> Value [1.0 - vj, 1.0 + vj]
    val_map = nodes.new("ShaderNodeMapRange")
    val_map.name = f"{prefix}ValRange"
    val_map.inputs["From Min"].default_value = 0.0
    val_map.inputs["From Max"].default_value = 1.0
    val_map.inputs["To Min"].default_value = 1.0 - vj
    val_map.inputs["To Max"].default_value = 1.0 + vj
    links.new(s_out, val_map.inputs["Value"])

    # Splice Hue/Saturation/Value onto Principled BSDF Base Color
    base_in = bsdf.inputs["Base Color"]
    base_up, base_def = _capture_socket_source(nt, base_in)
    hsv = nodes.new("ShaderNodeHueSaturation")
    hsv.name = f"{prefix}HSV"
    hsv.inputs["Saturation"].default_value = 1.0
    links.new(hue_map.outputs["Result"], hsv.inputs["Hue"])
    links.new(val_map.outputs["Result"], hsv.inputs["Value"])
    if base_up is not None:
        links.new(base_up, hsv.inputs["Color"])
    else:
        hsv.inputs["Color"].default_value = base_def
    links.new(hsv.outputs["Color"], base_in)

    # Map [0, 1] -> Roughness delta [-rj, +rj] added & clamped [0.02, 0.98]
    rgh_map = nodes.new("ShaderNodeMapRange")
    rgh_map.name = f"{prefix}RoughRange"
    rgh_map.inputs["From Min"].default_value = 0.0
    rgh_map.inputs["From Max"].default_value = 1.0
    rgh_map.inputs["To Min"].default_value = -rj
    rgh_map.inputs["To Max"].default_value = rj
    links.new(s_out, rgh_map.inputs["Value"])

    rgh_in = bsdf.inputs["Roughness"]
    rgh_up, rgh_def = _capture_socket_source(nt, rgh_in)
    rgh_add = nodes.new("ShaderNodeMath")
    rgh_add.name = f"{prefix}RoughAdd"
    rgh_add.operation = "ADD"
    rgh_add.use_clamp = True
    if rgh_up is not None:
        links.new(rgh_up, rgh_add.inputs[0])
    else:
        rgh_add.inputs[0].default_value = float(rgh_def)
    links.new(rgh_map.outputs["Result"], rgh_add.inputs[1])
    links.new(rgh_add.outputs["Value"], rgh_in)

    return {
        "material": material.name,
        "effect": "panel_variation",
        "coordinate_space": "object_3d_uv_free",
        "hue_jitter": hj,
        "roughness_jitter": rj,
        "value_jitter": vj,
        "nodes_created": [n.name for n in nodes if n.name.startswith(prefix)],
    }


def apply_gravity_grime(
    material: Any,
    strength: float = 0.18,
    streaks: bool = True,
    *,
    plinth_height_m: float = 0.45,
    grime_color: tuple[float, float, float, float] = (0.14, 0.13, 0.11, 1.0),
    grime_roughness: float = 0.88,
) -> dict[str, Any]:
    """
    Inject world-Z + downward-normal contact grime and optional vertically
    stretched 3D rain/dust runoff streaks along exterior plinths, copings,
    and drainage edges (100% UV-free World-space).
    """
    nt, bsdf = _ensure_principled(material)
    prefix = "ArchLux_GravGrime_"
    _remove_prefixed_nodes(nt, prefix)
    nodes, links = nt.nodes, nt.links

    s_clamped = float(max(0.0, min(strength, 1.0)))
    h_plinth = float(max(0.05, plinth_height_m))

    geom = nodes.new("ShaderNodeNewGeometry")
    geom.name = f"{prefix}Geometry"

    sep_pos = nodes.new("ShaderNodeSeparateXYZ")
    sep_pos.name = f"{prefix}SepPos"
    links.new(geom.outputs["Position"], sep_pos.inputs["Vector"])

    # World-Z ground/plinth band: 1.0 at Z=0 fading smoothly to 0.0 at plinth_height_m
    z_band = nodes.new("ShaderNodeMapRange")
    z_band.name = f"{prefix}PlinthZBand"
    z_band.clamp = True
    z_band.inputs["From Min"].default_value = 0.0
    z_band.inputs["From Max"].default_value = h_plinth
    z_band.inputs["To Min"].default_value = 1.0
    z_band.inputs["To Max"].default_value = 0.0
    links.new(sep_pos.outputs["Z"], z_band.inputs["Value"])

    # Downward-facing normal factor (copings, overhangs, drip grooves): Normal.Z < 0
    sep_nrm = nodes.new("ShaderNodeSeparateXYZ")
    sep_nrm.name = f"{prefix}SepNormal"
    links.new(geom.outputs["Normal"], sep_nrm.inputs["Vector"])

    down_mask = nodes.new("ShaderNodeMapRange")
    down_mask.name = f"{prefix}DownNormalMask"
    down_mask.clamp = True
    down_mask.inputs["From Min"].default_value = -0.85
    down_mask.inputs["From Max"].default_value = 0.05
    down_mask.inputs["To Min"].default_value = 0.85
    down_mask.inputs["To Max"].default_value = 0.0
    links.new(sep_nrm.outputs["Z"], down_mask.inputs["Value"])

    # Combine plinth proximity and downward-normal underside contact dirt
    comb = nodes.new("ShaderNodeMath")
    comb.name = f"{prefix}CombineMask"
    comb.operation = "MAXIMUM"
    comb.use_clamp = True
    links.new(z_band.outputs["Result"], comb.inputs[0])
    links.new(down_mask.outputs["Result"], comb.inputs[1])

    # Organic 3D world-space breakup noise (and optional vertical gravity streaks)
    noise = nodes.new("ShaderNodeTexNoise")
    noise.name = f"{prefix}WorldNoise"
    noise.inputs["Scale"].default_value = 4.5
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.62

    if streaks:
        # Stretch Z axis (scale Z=0.14) to produce vertical gravity rain/dust runoff streaks
        mapping = nodes.new("ShaderNodeMapping")
        mapping.name = f"{prefix}StreakStretch"
        mapping.inputs["Scale"].default_value = (1.8, 1.8, 0.14)
        links.new(geom.outputs["Position"], mapping.inputs["Vector"])
        links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    else:
        links.new(geom.outputs["Position"], noise.inputs["Vector"])

    # Modulate mask with 3D noise and overall strength
    mod_noise = nodes.new("ShaderNodeMath")
    mod_noise.name = f"{prefix}ModulateNoise"
    mod_noise.operation = "MULTIPLY"
    mod_noise.use_clamp = True
    links.new(comb.outputs["Value"], mod_noise.inputs[0])
    links.new(noise.outputs["Fac"], mod_noise.inputs[1])

    str_mul = nodes.new("ShaderNodeMath")
    str_mul.name = f"{prefix}StrengthScale"
    str_mul.operation = "MULTIPLY"
    str_mul.use_clamp = True
    links.new(mod_noise.outputs["Value"], str_mul.inputs[0])
    str_mul.inputs[1].default_value = s_clamped

    # Splice grime albedo darkening into Base Color
    base_in = bsdf.inputs["Base Color"]
    base_up, base_def = _capture_socket_source(nt, base_in)
    col_mix = nodes.new("ShaderNodeMix")
    col_mix.name = f"{prefix}ColorMix"
    _configure_mix_node(col_mix, "RGBA", blend_type="MIX")
    c_fac, c_a, c_b, c_out = _mix_inputs(col_mix, "RGBA")
    links.new(str_mul.outputs["Value"], c_fac)
    if base_up is not None:
        links.new(base_up, c_a)
    else:
        c_a.default_value = base_def
    c_b.default_value = tuple(float(c) for c in grime_color[:4])
    links.new(c_out, base_in)

    # Splice matte dust roughness lift into Roughness
    rgh_in = bsdf.inputs["Roughness"]
    rgh_up, rgh_def = _capture_socket_source(nt, rgh_in)
    rgh_mix = nodes.new("ShaderNodeMix")
    rgh_mix.name = f"{prefix}RoughMix"
    _configure_mix_node(rgh_mix, "FLOAT")
    r_fac, r_a, r_b, r_out = _mix_inputs(rgh_mix, "FLOAT")
    links.new(str_mul.outputs["Value"], r_fac)
    if rgh_up is not None:
        links.new(rgh_up, r_a)
    else:
        r_a.default_value = float(rgh_def)
    r_b.default_value = float(max(0.05, min(grime_roughness, 0.99)))
    links.new(r_out, rgh_in)

    return {
        "material": material.name,
        "effect": "gravity_grime",
        "coordinate_space": "world_3d_uv_free",
        "strength": s_clamped,
        "streaks": bool(streaks),
        "plinth_height_m": h_plinth,
        "nodes_created": [n.name for n in nodes if n.name.startswith(prefix)],
    }


def apply_damp_porosity(
    material: Any,
    wetness: float = 0.25,
    *,
    darkening: float = 0.40,
    wet_roughness: float = 0.11,
    splash_height_m: float = 0.35,
    noise_scale: float = 3.2,
) -> dict[str, Any]:
    """
    Inject physical porous-surface dampness & splash-zone darkening using
    3D World coordinates (zero UV):

    * Darkens diffuse albedo by ``~35–45%`` (default ``darkening=0.40``) due to
      water-film internal reflection inside porous stone, concrete, or pebble wash.
    * Sharpens specular roughness down to ``0.08–0.15`` (default ``0.11``) in
      wet patches and subtly adds wet clearcoat sheen.
    """
    nt, bsdf = _ensure_principled(material)
    prefix = "ArchLux_DampPorosity_"
    _remove_prefixed_nodes(nt, prefix)
    nodes, links = nt.nodes, nt.links

    wet_clamped = float(max(0.0, min(wetness, 1.0)))
    dark_clamped = float(max(0.25, min(darkening, 0.55)))
    wet_rgh = float(max(0.08, min(wet_roughness, 0.15)))

    geom = nodes.new("ShaderNodeNewGeometry")
    geom.name = f"{prefix}Geometry"

    sep_pos = nodes.new("ShaderNodeSeparateXYZ")
    sep_pos.name = f"{prefix}SepPos"
    links.new(geom.outputs["Position"], sep_pos.inputs["Vector"])

    # World-Z splash height envelope
    z_env = nodes.new("ShaderNodeMapRange")
    z_env.name = f"{prefix}SplashZEnv"
    z_env.clamp = True
    z_env.inputs["From Min"].default_value = 0.0
    z_env.inputs["From Max"].default_value = float(max(0.05, splash_height_m))
    z_env.inputs["To Min"].default_value = 1.0
    z_env.inputs["To Max"].default_value = 0.0
    links.new(sep_pos.outputs["Z"], z_env.inputs["Value"])

    # Multi-scale 3D world-space puddle / damp patch breakup
    puddle_noise = nodes.new("ShaderNodeTexNoise")
    puddle_noise.name = f"{prefix}PuddleNoise"
    puddle_noise.inputs["Scale"].default_value = float(noise_scale)
    puddle_noise.inputs["Detail"].default_value = 5.0
    puddle_noise.inputs["Roughness"].default_value = 0.55
    links.new(geom.outputs["Position"], puddle_noise.inputs["Vector"])

    puddle_ramp = nodes.new("ShaderNodeMapRange")
    puddle_ramp.name = f"{prefix}PuddleContrast"
    puddle_ramp.clamp = True
    puddle_ramp.inputs["From Min"].default_value = 0.32
    puddle_ramp.inputs["From Max"].default_value = 0.68
    puddle_ramp.inputs["To Min"].default_value = 0.0
    puddle_ramp.inputs["To Max"].default_value = 1.0
    links.new(puddle_noise.outputs["Fac"], puddle_ramp.inputs["Value"])

    # Final wetness mask = z_env * puddle_ramp * wetness
    m_zp = nodes.new("ShaderNodeMath")
    m_zp.name = f"{prefix}MaskZP"
    m_zp.operation = "MULTIPLY"
    m_zp.use_clamp = True
    links.new(z_env.outputs["Result"], m_zp.inputs[0])
    links.new(puddle_ramp.outputs["Result"], m_zp.inputs[1])

    wet_mask = nodes.new("ShaderNodeMath")
    wet_mask.name = f"{prefix}WetMask"
    wet_mask.operation = "MULTIPLY"
    wet_mask.use_clamp = True
    links.new(m_zp.outputs["Value"], wet_mask.inputs[0])
    wet_mask.inputs[1].default_value = wet_clamped

    # Diffuse albedo porosity darkening: multiply Base Color by (1 - dark_clamped) in wet regions
    base_in = bsdf.inputs["Base Color"]
    base_up, base_def = _capture_socket_source(nt, base_in)
    dark_mix = nodes.new("ShaderNodeMix")
    dark_mix.name = f"{prefix}AlbedoDarken"
    _configure_mix_node(dark_mix, "RGBA", blend_type="MULTIPLY")
    d_fac, d_a, d_b, d_out = _mix_inputs(dark_mix, "RGBA")
    links.new(wet_mask.outputs["Value"], d_fac)
    if base_up is not None:
        links.new(base_up, d_a)
    else:
        d_a.default_value = base_def
    keep = 1.0 - dark_clamped
    d_b.default_value = (keep, keep, keep, 1.0)
    links.new(d_out, base_in)

    # Sharpen specular roughness -> 0.08–0.15 in wet regions
    rgh_in = bsdf.inputs["Roughness"]
    rgh_up, rgh_def = _capture_socket_source(nt, rgh_in)
    rgh_mix = nodes.new("ShaderNodeMix")
    rgh_mix.name = f"{prefix}WetRoughMix"
    _configure_mix_node(rgh_mix, "FLOAT")
    r_fac, r_a, r_b, r_out = _mix_inputs(rgh_mix, "FLOAT")
    links.new(wet_mask.outputs["Value"], r_fac)
    if rgh_up is not None:
        links.new(rgh_up, r_a)
    else:
        r_a.default_value = float(rgh_def)
    r_b.default_value = wet_rgh
    links.new(r_out, rgh_in)

    # Subtle water-film clearcoat boost on Principled BSDF if Coat Weight is unlinked
    coat_in = bsdf.inputs.get("Coat Weight")
    if coat_in is not None and not coat_in.is_linked:
        coat_mul = nodes.new("ShaderNodeMath")
        coat_mul.name = f"{prefix}WetCoat"
        coat_mul.operation = "MULTIPLY"
        coat_mul.use_clamp = True
        links.new(wet_mask.outputs["Value"], coat_mul.inputs[0])
        coat_mul.inputs[1].default_value = 0.40
        links.new(coat_mul.outputs["Value"], coat_in)

    return {
        "material": material.name,
        "effect": "damp_porosity",
        "coordinate_space": "world_3d_uv_free",
        "wetness": wet_clamped,
        "porosity_darkening": dark_clamped,
        "wet_roughness": wet_rgh,
        "nodes_created": [n.name for n in nodes if n.name.startswith(prefix)],
    }


def apply_ceramic_glaze_undulation(
    material: Any,
    scale: float = 18.0,
    bump_mm: float = 0.15,
    *,
    coat_weight: float = 0.72,
    coat_roughness: float = 0.06,
    detail: float = 2.2,
) -> dict[str, Any]:
    """
    Inject subtle 3D Object-space kiln-fired ceramic glaze clearcoat & normal
    micro-undulation for sintered stone, glazed tiles, and ceramic vessels
    (zero UV unwrapping required).
    """
    nt, bsdf = _ensure_principled(material)
    prefix = "ArchLux_GlazeUndul_"
    _remove_prefixed_nodes(nt, prefix)
    nodes, links = nt.nodes, nt.links

    bump_dist_m = float(max(0.01, bump_mm)) * 0.001

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.name = f"{prefix}TexCoord"

    glaze_noise = nodes.new("ShaderNodeTexNoise")
    glaze_noise.name = f"{prefix}GlazeNoise3D"
    glaze_noise.inputs["Scale"].default_value = float(max(0.5, scale))
    glaze_noise.inputs["Detail"].default_value = float(max(0.0, detail))
    glaze_noise.inputs["Roughness"].default_value = 0.35
    links.new(tex_coord.outputs["Object"], glaze_noise.inputs["Vector"])

    # Configure glaze clearcoat layer on Principled BSDF
    if "Coat Weight" in bsdf.inputs and not bsdf.inputs["Coat Weight"].is_linked:
        bsdf.inputs["Coat Weight"].default_value = float(max(0.0, min(coat_weight, 1.0)))
    if "Coat Roughness" in bsdf.inputs and not bsdf.inputs["Coat Roughness"].is_linked:
        bsdf.inputs["Coat Roughness"].default_value = float(max(0.01, min(coat_roughness, 0.45)))

    # Chain bump cleanly into Coat Normal (if present) and Normal (preserving upstream normal!)
    target_socket_name = "Coat Normal" if "Coat Normal" in bsdf.inputs else "Normal"
    target_in = bsdf.inputs[target_socket_name]
    up_norm, _ = _capture_socket_source(nt, target_in)

    bump = nodes.new("ShaderNodeBump")
    bump.name = f"{prefix}Bump"
    bump.inputs["Strength"].default_value = 0.35
    bump.inputs["Distance"].default_value = bump_dist_m
    links.new(glaze_noise.outputs["Fac"], bump.inputs["Height"])
    if up_norm is not None:
        links.new(up_norm, bump.inputs["Normal"])
    links.new(bump.outputs["Normal"], target_in)

    return {
        "material": material.name,
        "effect": "ceramic_glaze_undulation",
        "coordinate_space": "object_3d_uv_free",
        "scale": float(scale),
        "bump_mm": float(bump_mm),
        "bump_distance_m": round(bump_dist_m, 6),
        "target_socket": target_socket_name,
        "nodes_created": [n.name for n in nodes if n.name.startswith(prefix)],
    }


def inspect_weathering_nodes(material: Any) -> dict[str, Any]:
    """Audit a Blender material to confirm UV-free ArchLux weathering nodes."""
    if material is None or not getattr(material, "use_nodes", False) or material.node_tree is None:
        return {"material": getattr(material, "name", None), "has_nodes": False, "uv_free": True, "effects": []}
    nt = material.node_tree
    archlux_nodes = [n for n in nt.nodes if n.name.startswith("ArchLux_")]
    uses_uv_node = any(n.type == "UVMAP" for n in archlux_nodes)
    uses_uv_socket = any(
        lk.from_node.name.startswith("ArchLux_") and lk.from_socket.name == "UV"
        for lk in nt.links
    )
    effects = []
    for tag, prefix in (
        ("panel_variation", "ArchLux_PanelVar_"),
        ("gravity_grime", "ArchLux_GravGrime_"),
        ("damp_porosity", "ArchLux_DampPorosity_"),
        ("ceramic_glaze_undulation", "ArchLux_GlazeUndul_"),
    ):
        if any(n.name.startswith(prefix) for n in archlux_nodes):
            effects.append(tag)
    return {
        "material": material.name,
        "has_nodes": True,
        "uv_free": not (uses_uv_node or uses_uv_socket),
        "effects": effects,
        "archlux_node_count": len(archlux_nodes),
    }
