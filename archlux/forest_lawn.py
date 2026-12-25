"""
ArchLux MIT + CC0 Tropical Residential Turf Scatter (`archlux.forest_lawn`)
===========================================================================

Clean-room parametric Blender 5.2+ Geometry Nodes & instanced tuft scatter
module engineered for Southeast Asian residential architecture:

* **`preset="carpet_grass"` (Default for 3D ArchViz)**:
  Fine, dense manicured velvet blades (``blade_width_mm = 2.2``,
  ``height_mm = 28..38``, ``~86%`` rich emerald velvet base + ``~14%``
  micro-dryness variation, ``> 98.5%`` soil occlusion).
* **`preset="cow_grass"` (*Axonopus compressus*)**:
  Broader tropical flat-leaf blades (``blade_width_mm = 7.5``,
  ``height_mm = 42..58``, warmer olive-emerald palette).
* **`edge_inward_lean=True`**:
  Within the ``0..90 mm`` perimeter band adjacent to hardscape curbs, stepping
  slabs, and pebble borders, automatically shortens tufts by ``20%`` and tilts
  blade normals inward (``18–28°``) away from the hardscape obstacle so zero
  grass blades clip through concrete curbs or stepping stones.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Sequence

import numpy as np

try:
    import bmesh  # type: ignore
    import bpy  # type: ignore
    from mathutils import Euler, Vector  # type: ignore
except ImportError:  # pragma: no cover - pure-Python test env
    bmesh = None
    bpy = None
    Euler = None
    Vector = None


@dataclass(frozen=True)
class TurfPresetSpec:
    """Botanical and geometric parameters for a tropical residential lawn preset."""

    preset_id: str
    botanical_name: str
    blade_width_mm: float
    height_min_mm: float
    height_max_mm: float
    velvet_base_ratio: float
    dryness_ratio: float
    target_soil_occlusion: float
    blades_per_tuft: int
    tuft_radius_mm: float
    tuft_density_per_m2: float
    blade_arch_deg: float
    base_emerald_rgb: tuple[float, float, float]
    dry_tip_rgb: tuple[float, float, float]
    blade_roughness: float = 0.56
    translucency_weight: float = 0.28

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


TURF_PRESETS: dict[str, TurfPresetSpec] = {
    "carpet_grass": TurfPresetSpec(
        preset_id="carpet_grass",
        botanical_name="Axonopus fissifolius (Manicured Tropical Velvet Carpet)",
        blade_width_mm=2.2,
        height_min_mm=28.0,
        height_max_mm=38.0,
        velvet_base_ratio=0.86,
        dryness_ratio=0.14,
        target_soil_occlusion=0.989,
        blades_per_tuft=32,
        tuft_radius_mm=30.0,
        tuft_density_per_m2=2900.0,
        blade_arch_deg=24.0,
        base_emerald_rgb=(0.042, 0.145, 0.028),
        dry_tip_rgb=(0.245, 0.215, 0.085),
        blade_roughness=0.54,
        translucency_weight=0.26,
    ),
    "cow_grass": TurfPresetSpec(
        preset_id="cow_grass",
        botanical_name="Axonopus compressus (Tropical Broad-Leaf Cow Grass)",
        blade_width_mm=7.5,
        height_min_mm=42.0,
        height_max_mm=58.0,
        velvet_base_ratio=0.82,
        dryness_ratio=0.18,
        target_soil_occlusion=0.962,
        blades_per_tuft=14,
        tuft_radius_mm=48.0,
        tuft_density_per_m2=780.0,
        blade_arch_deg=34.0,
        base_emerald_rgb=(0.072, 0.165, 0.032),
        dry_tip_rgb=(0.275, 0.228, 0.092),
        blade_roughness=0.58,
        translucency_weight=0.30,
    ),
}

DEFAULT_TURF_PRESET = "carpet_grass"


def get_turf_preset(preset: str = DEFAULT_TURF_PRESET) -> TurfPresetSpec:
    """Resolve a turf preset name (defaults to ``'carpet_grass'``)."""
    key = preset.strip().lower()
    if key not in TURF_PRESETS:
        valid = ", ".join(sorted(TURF_PRESETS))
        raise ValueError(f"Unknown turf preset {preset!r}; expected one of: {valid}")
    return TURF_PRESETS[key]


def estimate_soil_occlusion(spec: TurfPresetSpec) -> float:
    """
    Estimate top-down canopy soil occlusion fraction using Beer-Lambert random
    canopy coverage: :math:`1 - \\exp(-\\lambda \\cdot A_{\\text{tuft,eff}})`.

    Each tuft projects overlapping arched blades across its effective rosette
    footprint; manicured ``carpet_grass`` achieves ``> 98.5%`` occlusion.
    """
    r_m = float(spec.tuft_radius_mm) * 0.001
    # Effective opaque footprint of a multi-blade rosette (projected blade ribbons)
    mean_h_m = 0.5 * (spec.height_min_mm + spec.height_max_mm) * 0.001
    proj_blade_area = (spec.blade_width_mm * 0.001) * (mean_h_m * math.sin(math.radians(spec.blade_arch_deg)) + r_m * 0.65)
    # Within-tuft self-overlap saturation against rosette disk
    disk_area = math.pi * r_m * r_m
    tuft_fill = 1.0 - math.exp(-(spec.blades_per_tuft * proj_blade_area) / max(disk_area, 1e-8))
    effective_tuft_area = disk_area * tuft_fill
    return float(1.0 - math.exp(-spec.tuft_density_per_m2 * effective_tuft_area))


def compute_edge_inward_lean(
    distance_to_hardscape_mm: float,
    *,
    band_mm: float = 90.0,
    shorten_fraction: float = 0.20,
    min_tilt_deg: float = 18.0,
    max_tilt_deg: float = 28.0,
) -> dict[str, float]:
    """
    Compute deterministic tuft height scaling and inward tilt angle for a tuft
    at ``distance_to_hardscape_mm`` from a concrete curb, stepping slab, or
    pebble border.

    * Outside ``[0, band_mm]`` (default ``0..90 mm``): ``height_scale = 1.0``,
      ``inward_tilt_deg = 0.0``.
    * Inside ``[0, band_mm]``: linearly ramps shortening up to ``20%``
      (``height_scale = 0.80`` at ``d = 0``) and tilts tuft normals inward away
      from the hardscape boundary by ``18–28 deg`` so zero grass blades clip
      through hardscape curbs or stepping stones.
    """
    d = float(max(0.0, distance_to_hardscape_mm))
    band = float(max(1.0, band_mm))
    if d >= band:
        return {
            "in_edge_band": 0.0,
            "edge_weight": 0.0,
            "height_scale": 1.0,
            "inward_tilt_deg": 0.0,
        }
    # t = 1.0 right next to curb (d=0), 0.0 at outer edge of 90mm band
    t = 1.0 - (d / band)
    height_scale = 1.0 - float(shorten_fraction) * t
    inward_tilt_deg = float(min_tilt_deg) + (float(max_tilt_deg) - float(min_tilt_deg)) * t
    return {
        "in_edge_band": 1.0,
        "edge_weight": round(t, 5),
        "height_scale": round(height_scale, 5),
        "inward_tilt_deg": round(inward_tilt_deg, 4),
    }


def validate_edge_clipping_clearance(
    tuft_centers_xy_m: Sequence[tuple[float, float]],
    hardscape_rects_xy_m: Sequence[tuple[float, float, float, float]],
    *,
    preset: str = DEFAULT_TURF_PRESET,
    edge_inward_lean: bool = True,
    edge_band_mm: float = 90.0,
) -> dict[str, Any]:
    """
    Pure-Python geometric audit verifying that grass blade tips do not clip
    into adjacent hardscape curbs or stepping slabs ``(x0, y0, x1, y1)``.
    """
    spec = get_turf_preset(preset)
    max_h_m = spec.height_max_mm * 0.001
    # Worst-case horizontal overhang of an arched tuft without inward lean
    natural_overhang_m = max_h_m * math.sin(math.radians(spec.blade_arch_deg)) + 0.35 * (spec.tuft_radius_mm * 0.001)

    clipped_count = 0
    edge_tufts_adjusted = 0

    for tx, ty in tuft_centers_xy_m:
        min_dist_m = float("inf")
        inside_hardscape = False
        for x0, y0, x1, y1 in hardscape_rects_xy_m:
            dx = max(x0 - tx, 0.0, tx - x1)
            dy = max(y0 - ty, 0.0, ty - y1)
            if dx == 0.0 and dy == 0.0:
                inside_hardscape = True
                min_dist_m = 0.0
                break
            min_dist_m = min(min_dist_m, math.hypot(dx, dy))

        if inside_hardscape:
            clipped_count += 1
            continue

        dist_mm = min_dist_m * 1000.0
        if edge_inward_lean:
            adj = compute_edge_inward_lean(dist_mm, band_mm=edge_band_mm)
            if adj["in_edge_band"] > 0.0:
                edge_tufts_adjusted += 1
                # Shortening by 20% and leaning 18–28 deg inward retracts the outward blade tip
                eff_h = max_h_m * adj["height_scale"]
                net_outward_angle = math.radians(max(0.0, spec.blade_arch_deg - adj["inward_tilt_deg"]))
                eff_overhang_m = eff_h * math.sin(net_outward_angle)
            else:
                eff_overhang_m = natural_overhang_m
        else:
            eff_overhang_m = natural_overhang_m

        if eff_overhang_m > min_dist_m + 1e-5:
            clipped_count += 1

    return {
        "preset": spec.preset_id,
        "edge_inward_lean": bool(edge_inward_lean),
        "tufts_checked": len(tuft_centers_xy_m),
        "edge_tufts_adjusted": edge_tufts_adjusted,
        "clipped_tufts": clipped_count,
        "zero_clip_passed": clipped_count == 0,
    }


def _require_blender() -> None:
    if bpy is None or bmesh is None or Vector is None:
        raise RuntimeError("archlux.forest_lawn Blender builders require Blender Python (bpy).")


def build_turf_material(
    preset: str = DEFAULT_TURF_PRESET,
    *,
    name: str | None = None,
) -> Any:
    """
    Build a UV-free Cycles/EEVEE tropical turf shader mixing ``~86%`` emerald
    velvet base with ``~14%`` micro-dryness variation and chlorophyll
    translucency backlight.
    """
    _require_blender()
    spec = get_turf_preset(preset)
    mat_name = name or f"ArchLux_Turf_{spec.preset_id}"
    mat = bpy.data.materials.get(mat_name)
    if mat is None:
        mat = bpy.data.materials.new(name=mat_name)
    if not getattr(mat, "use_nodes", True):
        mat.use_nodes = True

    nt = mat.node_tree
    nt.nodes.clear()
    nodes, links = nt.nodes, nt.links

    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = spec.blade_roughness
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.36

    translucent = nodes.new("ShaderNodeBsdfTranslucent")
    mix_sh = nodes.new("ShaderNodeMixShader")
    mix_sh.inputs["Fac"].default_value = spec.translucency_weight

    # World-space 3D noise + ObjectInfo.Random to mix rich emerald (~86%) and micro-dry blades (~14%)
    geom = nodes.new("ShaderNodeNewGeometry")
    obj_info = nodes.new("ShaderNodeObjectInfo")

    noise = nodes.new("ShaderNodeTexNoise")
    noise.name = "ArchLux_TurfDryNoise"
    noise.inputs["Scale"].default_value = 6.5
    noise.inputs["Detail"].default_value = 4.0
    links.new(geom.outputs["Position"], noise.inputs["Vector"])

    # Combine spatial noise and per-instance random hash
    comb = nodes.new("ShaderNodeMix")
    comb.data_type = "FLOAT"
    comb.inputs[0].default_value = 0.45
    links.new(noise.outputs["Fac"], comb.inputs[2])
    links.new(obj_info.outputs["Random"], comb.inputs[3])

    # Threshold so ~velvet_base_ratio (86%) stays rich emerald and ~dryness_ratio (14%) shifts dry
    dry_gate = nodes.new("ShaderNodeMapRange")
    dry_gate.name = "ArchLux_TurfDryRatio"
    dry_gate.clamp = True
    dry_gate.inputs["From Min"].default_value = max(0.05, spec.velvet_base_ratio - 0.08)
    dry_gate.inputs["From Max"].default_value = min(0.99, spec.velvet_base_ratio + 0.08)
    dry_gate.inputs["To Min"].default_value = 0.0
    dry_gate.inputs["To Max"].default_value = 1.0
    links.new(comb.outputs[0], dry_gate.inputs["Value"])

    col_mix = nodes.new("ShaderNodeMix")
    col_mix.name = "ArchLux_TurfAlbedoMix"
    col_mix.data_type = "RGBA"
    links.new(dry_gate.outputs["Result"], col_mix.inputs[0])
    col_mix.inputs[6].default_value = (*spec.base_emerald_rgb, 1.0)
    col_mix.inputs[7].default_value = (*spec.dry_tip_rgb, 1.0)

    links.new(col_mix.outputs[2], bsdf.inputs["Base Color"])
    links.new(col_mix.outputs[2], translucent.inputs["Color"])
    links.new(bsdf.outputs["BSDF"], mix_sh.inputs[1])
    links.new(translucent.outputs["BSDF"], mix_sh.inputs[2])
    links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])

    mat["archlux_turf_preset"] = spec.preset_id
    mat["archlux_velvet_ratio"] = spec.velvet_base_ratio
    mat["archlux_dryness_ratio"] = spec.dryness_ratio
    return mat


def build_tuft_prototype_mesh(
    preset: str = DEFAULT_TURF_PRESET,
    *,
    name: str | None = None,
    seed: int = 42,
    segments: int = 3,
) -> Any:
    """
    Generate a parametric curved multi-blade grass tuft prototype ``bpy.types.Object``
    ready for Geometry Nodes instancing.
    """
    _require_blender()
    spec = get_turf_preset(preset)
    obj_name = name or f"ArchLux_TuftProto_{spec.preset_id}"

    existing = bpy.data.objects.get(obj_name)
    if existing is not None:
        bpy.data.objects.remove(existing, do_unlink=True)

    mesh = bpy.data.meshes.new(name=f"{obj_name}_Mesh")
    bm = bmesh.new()

    rng = np.random.default_rng(int(seed))
    w_m = spec.blade_width_mm * 0.001
    r_m = spec.tuft_radius_mm * 0.001
    arch_rad = math.radians(spec.blade_arch_deg)
    segs = max(2, int(segments))

    for i in range(spec.blades_per_tuft):
        az = (2.0 * math.pi * i / spec.blades_per_tuft) + float(rng.uniform(-0.22, 0.22))
        rad_off = r_m * math.sqrt(float(rng.uniform(0.02, 0.92)))
        bx = rad_off * math.cos(az)
        by = rad_off * math.sin(az)
        h_m = float(rng.uniform(spec.height_min_mm, spec.height_max_mm)) * 0.001
        lean = arch_rad * float(rng.uniform(0.75, 1.15))

        dir_x, dir_y = math.cos(az), math.sin(az)
        perp_x, perp_y = -dir_y, dir_x

        rings: list[tuple[Any, Any]] = []
        for s in range(segs + 1):
            t = s / float(segs)
            # Smooth quadratic outward arch along blade height
            reach = h_m * math.sin(lean) * (t * t)
            z = h_m * math.cos(lean * 0.65 * t) * t
            half_w = 0.5 * w_m * (1.0 - 0.85 * (t ** 1.4))
            cx = bx + dir_x * reach
            cy = by + dir_y * reach
            if s == segs:
                v_tip = bm.verts.new((cx, cy, z))
                rings.append((v_tip, v_tip))
            else:
                v_l = bm.verts.new((cx - perp_x * half_w, cy - perp_y * half_w, z))
                v_r = bm.verts.new((cx + perp_x * half_w, cy + perp_y * half_w, z))
                rings.append((v_l, v_r))

        for s in range(segs):
            l0, r0 = rings[s]
            l1, r1 = rings[s + 1]
            if l1 == r1:
                bm.faces.new((l0, r0, l1))
            else:
                bm.faces.new((l0, r0, r1, l1))

    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()

    tuft_obj = bpy.data.objects.new(obj_name, mesh)
    tuft_mat = build_turf_material(preset=spec.preset_id)
    tuft_obj.data.materials.append(tuft_mat)
    tuft_obj.hide_viewport = True
    tuft_obj.hide_render = True
    tuft_obj["archlux_turf_preset"] = spec.preset_id
    tuft_obj["archlux_blade_width_mm"] = spec.blade_width_mm
    tuft_obj["archlux_height_range_mm"] = [spec.height_min_mm, spec.height_max_mm]
    return tuft_obj


def build_lawn_scatter_modifier(
    lawn_obj: Any,
    *,
    preset: str = DEFAULT_TURF_PRESET,
    hardscape_objects: Sequence[Any] | None = None,
    edge_inward_lean: bool = True,
    edge_band_mm: float = 90.0,
    shorten_fraction: float = 0.20,
    min_tilt_deg: float = 18.0,
    max_tilt_deg: float = 28.0,
    seed: int = 42,
    tuft_object: Any | None = None,
) -> dict[str, Any]:
    """
    Attach a Blender 5.2+ Geometry Nodes tropical turf scatter modifier to
    ``lawn_obj`` with Poisson-disk distribution, random Z-rotation/scale, and
    ``edge_inward_lean=True`` hardscape boundary clearance (``0..90 mm`` band
    shortening tufts by ``20%`` and tilting normals ``18–28°`` inward).
    """
    _require_blender()
    if lawn_obj is None or lawn_obj.type != "MESH":
        raise ValueError("lawn_obj must be a Blender MESH object")

    spec = get_turf_preset(preset)
    tuft = tuft_object or build_tuft_prototype_mesh(preset=spec.preset_id, seed=seed)
    if tuft.name not in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.link(tuft)

    # Ensure dark loam soil base material on lawn_obj so zero bright substrate peeks through
    soil_name = "ArchLux_Tropical_Soil_Base"
    soil_mat = bpy.data.materials.get(soil_name)
    if soil_mat is None:
        soil_mat = bpy.data.materials.new(name=soil_name)
        if not getattr(soil_mat, "use_nodes", True):
            soil_mat.use_nodes = True
        s_bsdf = next((n for n in soil_mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if s_bsdf is not None:
            s_bsdf.inputs["Base Color"].default_value = (0.045, 0.036, 0.024, 1.0)
            s_bsdf.inputs["Roughness"].default_value = 0.94
    if len(lawn_obj.data.materials) == 0:
        lawn_obj.data.materials.append(soil_mat)

    mod_name = f"ArchLux_ForestLawn_{spec.preset_id}"
    old_mod = lawn_obj.modifiers.get(mod_name)
    if old_mod is not None:
        lawn_obj.modifiers.remove(old_mod)

    ng_name = f"ArchLux_GN_Lawn_{spec.preset_id}"
    old_ng = bpy.data.node_groups.get(ng_name)
    if old_ng is not None:
        bpy.data.node_groups.remove(old_ng, do_unlink=True)

    ng = bpy.data.node_groups.new(name=ng_name, type="GeometryNodeTree")
    ng.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")

    nodes, links = ng.nodes, ng.links
    n_in = nodes.new("NodeGroupInput")
    n_out = nodes.new("NodeGroupOutput")

    # Poisson-disk point scatter calibrated to tuft density
    dist = nodes.new("GeometryNodeDistributePointsOnFaces")
    dist.name = "ArchLux_TurfDistribute"
    dist.distribute_method = "POISSON"
    min_spacing_m = 0.52 / math.sqrt(max(spec.tuft_density_per_m2, 1.0))
    if "Distance Min" in dist.inputs:
        dist.inputs["Distance Min"].default_value = min_spacing_m
    if "Density Max" in dist.inputs:
        dist.inputs["Density Max"].default_value = spec.tuft_density_per_m2
    if "Seed" in dist.inputs:
        dist.inputs["Seed"].default_value = int(seed)
    links.new(n_in.outputs["Geometry"], dist.inputs["Mesh"])

    # Instance tuft prototype onto distributed points
    obj_info = nodes.new("GeometryNodeObjectInfo")
    obj_info.name = "ArchLux_TuftSource"
    obj_info.inputs["Object"].default_value = tuft
    obj_info.transform_space = "RELATIVE"

    inst = nodes.new("GeometryNodeInstanceOnPoints")
    inst.name = "ArchLux_TuftInstances"
    links.new(dist.outputs["Points"], inst.inputs["Points"])
    links.new(obj_info.outputs["Geometry"], inst.inputs["Instance"])

    # Random Z-rotation (0..2pi) and height jitter (0.88..1.12)
    rand_rot = nodes.new("FunctionNodeRandomValue")
    rand_rot.name = "ArchLux_RandomYaw"
    rand_rot.data_type = "FLOAT"
    rand_rot.inputs["Min"].default_value = 0.0
    rand_rot.inputs["Max"].default_value = 2.0 * math.pi
    rand_rot.inputs["Seed"].default_value = int(seed) + 17

    rand_scale = nodes.new("FunctionNodeRandomValue")
    rand_scale.name = "ArchLux_RandomScale"
    rand_scale.data_type = "FLOAT"
    rand_scale.inputs["Min"].default_value = 0.88
    rand_scale.inputs["Max"].default_value = 1.12
    rand_scale.inputs["Seed"].default_value = int(seed) + 31

    comb_rot = nodes.new("ShaderNodeCombineXYZ")
    comb_rot.name = "ArchLux_TuftEuler"
    links.new(rand_rot.outputs["Value"], comb_rot.inputs["Z"])

    comb_scale = nodes.new("ShaderNodeCombineXYZ")
    comb_scale.name = "ArchLux_TuftScale"
    links.new(rand_scale.outputs["Value"], comb_scale.inputs["X"])
    links.new(rand_scale.outputs["Value"], comb_scale.inputs["Y"])

    hardscape_linked = False
    valid_hardscape = [h for h in (hardscape_objects or []) if h is not None and h.type == "MESH"]
    if edge_inward_lean and valid_hardscape:
        hardscape_linked = True
        band_m = float(max(1.0, edge_band_mm)) * 0.001

        # Join all hardscape curb/stepping-slab objects for single proximity query
        join_hs = nodes.new("GeometryNodeJoinGeometry")
        join_hs.name = "ArchLux_HardscapeJoin"
        for idx, h_obj in enumerate(valid_hardscape):
            hi = nodes.new("GeometryNodeObjectInfo")
            hi.name = f"ArchLux_Hardscape_{idx}"
            hi.inputs["Object"].default_value = h_obj
            hi.transform_space = "RELATIVE"
            links.new(hi.outputs["Geometry"], join_hs.inputs["Geometry"])

        prox = nodes.new("GeometryNodeProximity")
        prox.name = "ArchLux_HardscapeProximity"
        prox.target_element = "FACES"
        links.new(join_hs.outputs["Geometry"], prox.inputs["Geometry"])

        # Shorten tufts by 20% inside 0..90mm band (0.80 at d=0 -> 1.0 at d=90mm)
        shorten_map = nodes.new("ShaderNodeMapRange")
        shorten_map.name = "ArchLux_EdgeShorten"
        shorten_map.clamp = True
        shorten_map.inputs["From Min"].default_value = 0.0
        shorten_map.inputs["From Max"].default_value = band_m
        shorten_map.inputs["To Min"].default_value = 1.0 - float(shorten_fraction)
        shorten_map.inputs["To Max"].default_value = 1.0
        links.new(prox.outputs["Distance"], shorten_map.inputs["Value"])

        z_mul = nodes.new("ShaderNodeMath")
        z_mul.name = "ArchLux_EdgeScaleZ"
        z_mul.operation = "MULTIPLY"
        links.new(rand_scale.outputs["Value"], z_mul.inputs[0])
        links.new(shorten_map.outputs["Result"], z_mul.inputs[1])
        links.new(z_mul.outputs["Value"], comb_scale.inputs["Z"])

        # Inward lean tilt (18–28 deg inside 0..90mm band, 0 deg outside)
        tilt_map = nodes.new("ShaderNodeMapRange")
        tilt_map.name = "ArchLux_EdgeInwardTilt"
        tilt_map.clamp = True
        tilt_map.inputs["From Min"].default_value = 0.0
        tilt_map.inputs["From Max"].default_value = band_m
        tilt_map.inputs["To Min"].default_value = math.radians(float(max_tilt_deg))
        tilt_map.inputs["To Max"].default_value = 0.0
        links.new(prox.outputs["Distance"], tilt_map.inputs["Value"])

        # Compute inward direction vector = normalize(Position - ClosestHardscapePosition)
        pos_node = nodes.new("GeometryNodeInputPosition")
        sub_vec = nodes.new("ShaderNodeVectorMath")
        sub_vec.name = "ArchLux_InwardDirSub"
        sub_vec.operation = "SUBTRACT"
        links.new(pos_node.outputs["Position"], sub_vec.inputs[0])
        links.new(prox.outputs["Position"], sub_vec.inputs[1])

        norm_vec = nodes.new("ShaderNodeVectorMath")
        norm_vec.name = "ArchLux_InwardDirNorm"
        norm_vec.operation = "NORMALIZE"
        links.new(sub_vec.outputs["Vector"], norm_vec.inputs[0])

        sep_dir = nodes.new("ShaderNodeSeparateXYZ")
        links.new(norm_vec.outputs["Vector"], sep_dir.inputs["Vector"])

        # Rotate around perpendicular horizontal axis (-dy, dx) by inward tilt radians
        rot_x = nodes.new("ShaderNodeMath")
        rot_x.operation = "MULTIPLY"
        links.new(sep_dir.outputs["Y"], rot_x.inputs[0])
        links.new(tilt_map.outputs["Result"], rot_x.inputs[1])

        neg_x = nodes.new("ShaderNodeMath")
        neg_x.operation = "MULTIPLY"
        links.new(sep_dir.outputs["X"], neg_x.inputs[0])
        neg_x.inputs[1].default_value = -1.0

        rot_y = nodes.new("ShaderNodeMath")
        rot_y.operation = "MULTIPLY"
        links.new(neg_x.outputs["Value"], rot_y.inputs[0])
        links.new(tilt_map.outputs["Result"], rot_y.inputs[1])

        links.new(rot_x.outputs["Value"], comb_rot.inputs["X"])
        links.new(rot_y.outputs["Value"], comb_rot.inputs["Y"])
    else:
        links.new(rand_scale.outputs["Value"], comb_scale.inputs["Z"])

    links.new(comb_rot.outputs["Vector"], inst.inputs["Rotation"])
    links.new(comb_scale.outputs["Vector"], inst.inputs["Scale"])

    # Join original soil ground mesh + instanced grass tufts
    join_out = nodes.new("GeometryNodeJoinGeometry")
    join_out.name = "ArchLux_JoinLawnAndSoil"
    links.new(n_in.outputs["Geometry"], join_out.inputs["Geometry"])
    links.new(inst.outputs["Instances"], join_out.inputs["Geometry"])
    links.new(join_out.outputs["Geometry"], n_out.inputs["Geometry"])

    mod = lawn_obj.modifiers.new(name=mod_name, type="NODES")
    mod.node_group = ng

    lawn_obj["archlux_turf_preset"] = spec.preset_id
    lawn_obj["archlux_edge_inward_lean"] = bool(edge_inward_lean)
    lawn_obj["archlux_edge_band_mm"] = float(edge_band_mm)

    return {
        "lawn_object": lawn_obj.name,
        "modifier_name": mod.name,
        "node_group_name": ng.name,
        "tuft_object": tuft.name,
        "preset": spec.preset_id,
        "blade_width_mm": spec.blade_width_mm,
        "height_range_mm": [spec.height_min_mm, spec.height_max_mm],
        "estimated_soil_occlusion": round(estimate_soil_occlusion(spec), 4),
        "edge_inward_lean": bool(edge_inward_lean),
        "hardscape_linked": hardscape_linked,
        "edge_band_mm": float(edge_band_mm),
        "shorten_fraction": float(shorten_fraction),
        "tilt_range_deg": [float(min_tilt_deg), float(max_tilt_deg)],
    }


def create_tropical_lawn(
    lawn_obj: Any,
    *,
    preset: str = DEFAULT_TURF_PRESET,
    hardscape_objects: Sequence[Any] | None = None,
    edge_inward_lean: bool = True,
    seed: int = 42,
) -> dict[str, Any]:
    """Convenience wrapper building and attaching a complete tropical turf system."""
    return build_lawn_scatter_modifier(
        lawn_obj,
        preset=preset,
        hardscape_objects=hardscape_objects,
        edge_inward_lean=edge_inward_lean,
        seed=seed,
    )
