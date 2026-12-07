#!/usr/bin/env python3
"""
ArchLux Cycles Dual-State GI Lightmap Baker & High-Poly VR GLB Exporter
(`archlux.bake_vr_glb`)
=======================================================================

Runs inside Blender 5.2+ on a GPU worker (e.g. NVIDIA L4 via `gcp_gpu_render.py`)
to convert a high-poly Cycles interior `.blend` master into an ultra-lightweight
(< 8 MiB) photorealistic Baked-GI `.glb` with:

  1. Topology-preserving high-poly decimation (~160k-220k tris) retaining real
     sculpted bed creases, Cloth-Physics billowing sheer curtains, cognac leather
     contours, terracotta urns, and realized botanical Ficus leaves.
  2. Clean 6-group semantic partitioning (`Arch_Floor_Joinery`, `Arch_Walls`,
     `Arch_Ceiling`, `Hero_Bed_Textiles`, `Hero_Furniture_Decor`, `Curtain_Sheer`
     + `Arch_Glass`) enabling interactive Orbit cutaway & 5-layer 3D MEP X-Ray.
  3. Dual-State Cycles `COMBINED` GPU Raytraced GI Baking (128 spp Daylight +
     96 spp Night 3000K Cove/Lamp LightMix) tone-mapped uniformly with ArchLux
     ACES 2.0 + Log-Domain Shadow-Detail Lift (zero crushed dark walnut!).
  4. Native WebP texture embedding inside a standard glTF 2.0 `.glb` where:
       - `baseColorTexture` = Cycles Daylight Baked GI (WebP)
       - `emissiveTexture`  = Cycles Night 3000K Baked GI (WebP)
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

# Support direct execution via `blender -b scene.blend --python bake_vr_glb.py`
try:
    import bpy
    import bmesh
    from mathutils import Matrix
except ImportError:
    bpy = None  # type: ignore[assignment]
    bmesh = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# ACES 2.0 + Log-Domain Shadow-Detail Lift (self-contained fallback if archlux
# package is not installed inside Blender's bundled Python)
# ---------------------------------------------------------------------------
def _tonemap_linear_atlas_to_srgb_u8(
    lin_rgb: "np.ndarray",
    exposure_ev: float,
    shadow_lift: float = 0.24,
    black_pedestal: float = 0.004,
) -> "np.ndarray":
    """Tone-map linear HDR Cycles bake atlas to crisp editorial sRGB uint8."""
    rgb = np.maximum(lin_rgb.astype(np.float32), 0.0) * float(2.0 ** exposure_ev)

    # Chroma-preserving log-domain Architectural Shadow-Detail Lift (protects dark walnut/leather)
    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    dark_mask = np.clip((0.18 - luma) / 0.18, 0.0, 1.0) ** 2.0
    gain = 1.0 + shadow_lift * dark_mask * (1.25 / (luma + 0.08))
    rgb = rgb * gain[..., None] + black_pedestal

    # Soft asymptotic shoulder before ACES filmic curve (prevents flat-white window/sheer clipping)
    peak = np.max(rgb, axis=-1, keepdims=True)
    knee = 1.15
    over = np.maximum(peak - knee, 0.0)
    comp_peak = np.where(peak > knee, knee + over / (1.0 + over * 0.55), peak)
    scale = np.where(peak > 1e-6, comp_peak / np.maximum(peak, 1e-6), 1.0)
    rgb = rgb * scale

    # ACES Filmic (Narkowicz fitted)
    a, b, c, d, e = 2.51, 0.03, 2.43, 0.59, 0.14
    mapped = np.clip((rgb * (a * rgb + b)) / (rgb * (c * rgb + d) + e), 0.0, 1.0)

    # Exact sRGB EOTF encode
    srgb = np.where(
        mapped <= 0.0031308,
        mapped * 12.92,
        1.055 * np.power(np.maximum(mapped, 1e-8), 1.0 / 2.4) - 0.055,
    )
    return np.clip(np.round(srgb * 255.0), 0, 255).astype(np.uint8)


def _compute_global_ev(linear_arrays: list["np.ndarray"], target_median: float = 0.20) -> float:
    """Calibrate ONE shared EV across all architectural atlases so seams stay 100% invisible."""
    lumas = []
    for arr in linear_arrays:
        l = 0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]
        valid = l[l > 0.003]
        if valid.size > 0:
            # Subsample evenly for fast exact percentile
            step = max(1, valid.size // 50_000)
            lumas.append(valid[::step])
    if not lumas:
        return 0.0
    cat = np.concatenate(lumas)
    med = float(np.median(cat))
    if med <= 1e-5:
        return 0.0
    ev = math.log2(target_median / med)
    return float(max(-2.5, min(2.5, ev)))


# ---------------------------------------------------------------------------
# Semantic Group Classification & Decimation Budgets
# ---------------------------------------------------------------------------
GROUP_SPECS: dict[str, dict[str, Any]] = {
    "Arch_Floor_Joinery": {"res": 2048, "roughness": 0.42},
    "Arch_Walls": {"res": 2048, "roughness": 0.82},
    "Arch_Ceiling": {"res": 1024, "roughness": 0.88},
    "Hero_Bed_Textiles": {"res": 2048, "roughness": 0.88},
    "Hero_Furniture_Decor": {"res": 2048, "roughness": 0.50},
    "Curtain_Sheer": {"res": 1024, "roughness": 0.90},
}


def classify_object(name: str) -> str | None:
    """Assign each renderable scene mesh into its semantic VR group."""
    low = name.lower()
    if low.startswith("glass_window"):
        return "Arch_Glass"
    if "curtain_sheer" in low:
        return "Curtain_Sheer"
    if low.startswith("ceiling_") or low == "cove_led_strip":
        return "Arch_Ceiling"
    if low.startswith("wall_") or low.startswith("win_"):
        return "Arch_Walls"
    if (
        low == "floor"
        or low.startswith("rug_")
        or low.startswith("bedwall_")
        or low.startswith("hero_dressing_")
        or low == "cove_bulkhead"
        or low.startswith("shadowgap_")
        or low.startswith("terrace_")
    ):
        return "Arch_Floor_Joinery"
    if (
        low.startswith("bed_")
        or low.startswith("bedbench_")
        or low.startswith("bench_cashmere")
        or low.startswith("curtain_linen")
    ):
        return "Hero_Bed_Textiles"
    return "Hero_Furniture_Decor"


def target_tris_for_object(name: str, cur_tris: int) -> int | None:
    """Return target triangle count for heavy high-poly objects (None = keep untouched)."""
    low = name.lower()
    if low == "floor" or low.startswith(("wall_", "win_", "ceiling_", "bedwall_", "cove_", "hero_dressing_", "shadowgap_", "terrace_", "ficus_plant_leaves_realized")):
        return None
    budgets = [
        ("bed_linen", 28_000),
        ("bed_soft", 18_000),
        ("armchair_lounge_leaning", 16_000),
        ("armchair_lounge_seating", 4_000),
        ("rug_", 2_400),
        ("curtain_linen", 10_000),
        ("curtain_sheer_n", 7_500),
        ("curtain_sheer_s", 6_500),
        ("bench_cashmere", 9_000),
        ("bedbench_cube.001", 5_500),
        ("ficus_plant_ficus_small_braided_branches", 9_000),
        ("ficus_plant_italian_terracotta_urn", 3_800),
        ("ficus_plant_urn_riverpebbles", 2_000),
        ("exterior_olivetree", 11_000),
        ("console_books", 5_500),
        ("console_vase_painted", 3_800),
        ("console_vase_plane", 1_600),
        ("floorlamp_lamp shade", 2_400),
        ("floorlamp_filament", 600),
        ("floorlamp_light bulb", 800),
        ("floorlamp_", 1_400),
        ("nightstand_", 3_000),
        ("pendant_", 2_400),
    ]
    for prefix, cap in budgets:
        if prefix in low:
            return cap if cur_tris > cap else None
    if cur_tris > 6_000:
        return 5_000
    return None


def _deselect_all() -> None:
    for o in bpy.context.scene.objects:
        o.select_set(False)


def _normalize_object_uvs(obj: "bpy.types.Object") -> None:
    """Unify primary UV map name to `UV_Orig` across all objects prior to joining."""
    me = obj.data
    if not me or not hasattr(me, "uv_layers"):
        return
    if not me.uv_layers:
        uv = me.uv_layers.new(name="UV_Orig")
        me.uv_layers.active = uv
        uv.active_render = True
        return
    # Prefer the active_render UV layer as canonical `UV_Orig`
    primary = next((u for u in me.uv_layers if u.active_render), me.uv_layers[0])
    old_name = primary.name
    # Remove any extra secondary UV layers that could collide on join
    for u in list(me.uv_layers):
        if u != primary:
            me.uv_layers.remove(u)
    primary.name = "UV_Orig"
    primary.active_render = True
    me.uv_layers.active = primary

    # Remap any ShaderNodeUVMap pointing to old_name
    for mat in me.materials:
        if mat and mat.use_nodes and mat.node_tree:
            for node in mat.node_tree.nodes:
                if node.type == "UVMAP" and node.uv_map == old_name:
                    node.uv_map = "UV_Orig"


def _realize_ficus_leaves_lightweight(max_leaf_tris: int = 10) -> "bpy.types.Object | None":
    """
    Convert the Geometry-Nodes instanced Ficus leaves (`Ficus_Plant_Ficus_small_braided_leaves`,
    ~1,967 instances) into a real, lightweight botanical mesh (~19k tris) WITHOUT mutating
    prototype meshes referenced by active Geometry Nodes (avoids Blender 5.2 depsgraph crash!).
    """
    leaves_owner = bpy.data.objects.get("Ficus_Plant_Ficus_small_braided_leaves")
    if leaves_owner is None:
        return None

    # 1. Capture all 1,967 instance world matrices + prototype bounding shape from read-only depsgraph
    deps = bpy.context.evaluated_depsgraph_get()
    inst_matrices: list[tuple["Matrix", str]] = []
    proto_bounds: dict[str, tuple[float, float, float, float, float, float]] = {}
    leaf_mat_name: str | None = None

    for inst in deps.object_instances:
        if not inst.is_instance or inst.parent is None:
            continue
        if inst.parent.name != leaves_owner.name:
            continue
        inst_obj = inst.object
        if inst_obj.type != "MESH" or inst_obj.data is None:
            continue
        pname = inst_obj.name
        if leaf_mat_name is None and inst_obj.data.materials and inst_obj.data.materials[0]:
            leaf_mat_name = inst_obj.data.materials[0].name
        if pname not in proto_bounds:
            vs = [v.co for v in inst_obj.data.vertices]
            if vs:
                proto_bounds[pname] = (
                    min(v.x for v in vs), max(v.x for v in vs),
                    min(v.y for v in vs), max(v.y for v in vs),
                    min(v.z for v in vs), max(v.z for v in vs),
                )
        inst_matrices.append((inst.matrix_world.copy(), pname))

    leaf_mat = bpy.data.materials.get(leaf_mat_name) if leaf_mat_name else None

    # 2. Safely clear & remove Geometry Nodes owner BEFORE modifying any scene objects
    leaves_owner.modifiers.clear()
    bpy.data.objects.remove(leaves_owner, do_unlink=True)

    if not inst_matrices:
        return None

    # 3. Stamp a sculpted 6-tri curved botanical leaf blade (exact prototype bounds + UV [0,1]) at every instance!
    bm_all = bmesh.new()
    uv_layer_dst = bm_all.loops.layers.uv.new("UV_Orig")

    for mw, pname in inst_matrices:
        x0, x1, y0, y1, z0, z1 = proto_bounds.get(pname, (-0.02, 0.02, 0.0, 0.08, -0.005, 0.005))
        xm = (x0 + x1) * 0.5
        ym1 = y0 + (y1 - y0) * 0.35
        ym2 = y0 + (y1 - y0) * 0.72
        zm = (z0 + z1) * 0.5
        arch = max(abs(z1 - z0) * 0.35, 0.004)
        # 6-vertex tapered arched botanical leaf silhouette (4 quads / 6 tris)
        local_pts = [
            (xm, y0, zm),                      # 0 stem base
            (x0, ym1, zm + arch),              # 1 left lower lobe
            (x1, ym1, zm + arch),              # 2 right lower lobe
            (x0 * 0.72 + xm * 0.28, ym2, zm),  # 3 left upper taper
            (x1 * 0.72 + xm * 0.28, ym2, zm),  # 4 right upper taper
            (xm, y1, zm - arch * 0.6),         # 5 leaf tip
        ]
        uvs = [(0.5, 0.02), (0.08, 0.36), (0.92, 0.36), (0.20, 0.74), (0.80, 0.74), (0.5, 0.98)]
        bvs = [bm_all.verts.new(mw @ Matrix.Translation(p).to_translation()) for p in local_pts]
        for idxs in ((0, 2, 1), (1, 2, 4, 3), (3, 4, 5)):
            try:
                f = bm_all.faces.new([bvs[k] for k in idxs])
                f.smooth = True
                for lp, k in zip(f.loops, idxs):
                    lp[uv_layer_dst].uv = uvs[k]
            except ValueError:
                pass

    new_me = bpy.data.meshes.new("Ficus_Leaves_Realized_Mesh")
    bm_all.to_mesh(new_me)
    bm_all.free()
    new_me.update()
    if leaf_mat is not None:
        new_me.materials.append(leaf_mat)
    new_me.uv_layers["UV_Orig"].active_render = True
    new_me.uv_layers.active = new_me.uv_layers["UV_Orig"]

    new_obj = bpy.data.objects.new("Ficus_Plant_Leaves_Realized", new_me)
    bpy.context.scene.collection.objects.link(new_obj)
    new_me.calc_loop_triangles()
    print(f"[FICUS] Realized {len(inst_matrices)} botanical leaf instances -> {len(new_me.loop_triangles):,} tris", flush=True)
    return new_obj


def prepare_decimated_groups() -> dict[str, "bpy.types.Object"]:
    """Realize Ficus leaves, apply modifiers, decimate heavy heroes, and join into 6 semantic groups."""
    # Ensure Object Mode
    if bpy.context.active_object and bpy.context.active_object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")

    # 1. Realize botanical Ficus leaves cleanly before modifying scene objects
    _realize_ficus_leaves_lightweight(max_leaf_tris=10)

    # 2. Collect all visible renderable meshes (convert modifiers cleanly via bpy.ops.object.convert)
    grouped: dict[str, list["bpy.types.Object"]] = {}

    renderable = [o for o in list(bpy.data.objects) if o.type == "MESH" and not o.hide_render]
    for obj in renderable:
        # Make standalone mesh data copy if shared by multiple objects
        if obj.data.users > 1:
            obj.data = obj.data.copy()

        # Cap excessive SUBSURF before applying so we preserve sculpted contours without 1M poly blowup
        for m in list(obj.modifiers):
            if m.type == "SUBSURF":
                low = obj.name.lower()
                if "armchair" in low or "ficus" in low:
                    obj.modifiers.remove(m)
                else:
                    m.levels = min(m.levels, 1)
                    m.render_levels = min(m.render_levels, 1)

        if obj.modifiers:
            _deselect_all()
            obj.hide_viewport = False
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.convert(target="MESH")

        if len(obj.data.polygons) == 0:
            continue

        _normalize_object_uvs(obj)

        # Decimate heavy high-poly heroes preserving silhouette & creases
        obj.data.calc_loop_triangles()
        cur_tris = len(obj.data.loop_triangles)
        cap = target_tris_for_object(obj.name, cur_tris)
        if cap is not None and cur_tris > cap:
            ratio = max(0.015, min(0.95, cap / float(cur_tris)))
            mod = obj.modifiers.new(name="ArchLux_VR_Decimate", type="DECIMATE")
            mod.decimate_type = "COLLAPSE"
            mod.ratio = ratio
            mod.use_collapse_triangulate = True
            _deselect_all()
            obj.hide_viewport = False
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.modifier_apply(modifier=mod.name)
            obj.data.calc_loop_triangles()
            print(f"[DECIMATE] {obj.name:42s} {cur_tris:7,d} -> {len(obj.data.loop_triangles):6,d} tris", flush=True)

        grp = classify_object(obj.name)
        if grp:
            grouped.setdefault(grp, []).append(obj)

    # 3. Join each semantic group into a single clean world-space mesh object
    result_objs: dict[str, "bpy.types.Object"] = {}
    total_tris = 0
    for grp_name, objs in grouped.items():
        if not objs:
            continue
        _deselect_all()
        for o in objs:
            o.hide_viewport = False
            o.select_set(True)
        bpy.context.view_layer.objects.active = objs[0]
        # Clear any parent Empty transforms while keeping exact world-space coordinates BEFORE joining!
        bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
        if len(objs) > 1:
            bpy.ops.object.join()
        joined = bpy.context.active_object
        joined.name = grp_name
        # Apply transform so world coordinates match ArchitecturalPlan (SI meters Z-up) 1:1
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        joined.data.calc_loop_triangles()
        nt = len(joined.data.loop_triangles)
        total_tris += nt
        print(f"[GROUP] {grp_name:24s} objs={len(objs):2d} tris={nt:7,d} mats={len(joined.data.materials)}", flush=True)
        result_objs[grp_name] = joined

    print(f"[PREP DONE] Total scene triangles across {len(result_objs)} groups: {total_tris:,}", flush=True)
    return result_objs


def create_bake_uvs(group_objs: dict[str, "bpy.types.Object"]) -> None:
    """Create non-overlapping `UV_Bake` channel on every bakeable group while keeping `UV_Orig` for PBR."""
    for grp_name, obj in group_objs.items():
        if grp_name not in GROUP_SPECS:
            continue
        me = obj.data
        # Ensure UV_Orig stays active_render so Cycles samples 4K PBR textures cleanly!
        uv_orig = me.uv_layers.get("UV_Orig") or me.uv_layers[0]
        uv_orig.name = "UV_Orig"
        uv_orig.active_render = True

        uv_bake = me.uv_layers.get("UV_Bake") or me.uv_layers.new(name="UV_Bake")
        me.uv_layers.active = uv_bake

        _deselect_all()
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        # Smart UV Project packs all islands non-overlapping into [0, 1]
        bpy.ops.uv.smart_project(
            angle_limit=math.radians(66.0),
            island_margin=0.0025,
            area_weight=0.0,
            correct_aspect=True,
            scale_to_bounds=True,
        )
        bpy.ops.object.mode_set(mode="OBJECT")
        # Double-check UV_Orig is still active_render and UV_Bake is active (bake target)
        uv_orig.active_render = True
        me.uv_layers.active = uv_bake
        print(f"[UV_BAKE] Smart-packed non-overlapping lightmap UVs on {grp_name}", flush=True)


def _attach_bake_target_node(obj: "bpy.types.Object", target_img: "bpy.types.Image") -> list[tuple[Any, Any]]:
    """Insert an active selected Image Texture node into every material on `obj` for Cycles bake."""
    created: list[tuple[Any, Any]] = []
    for mat in obj.data.materials:
        if mat is None:
            continue
        if not mat.use_nodes:
            mat.use_nodes = True
        nt = mat.node_tree
        for n in nt.nodes:
            n.select = False
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.name = "__ARCHLUX_BAKE_TARGET__"
        tex.image = target_img
        tex.select = True
        nt.nodes.active = tex
        created.append((nt, tex))
    return created


def _remove_bake_target_nodes(created: list[tuple[Any, Any]]) -> None:
    for nt, node in created:
        try:
            nt.nodes.remove(node)
        except Exception:
            pass


def _image_to_linear_rgb(img: "bpy.types.Image") -> "np.ndarray":
    w, h = img.size[0], img.size[1]
    buf = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    return buf.reshape((h, w, 4))[..., :3].copy()


def _configure_night_3000k_lighting() -> None:
    """Switch scene from Daylight Editorial to Nordic Blue-Hour + 3000K Warm Architectural Cove & Lamps."""
    scene = bpy.context.scene
    # 1. Dial sun OFF and cool sky down to soft Nordic twilight blue-hour
    if scene.world and scene.world.use_nodes and scene.world.node_tree:
        for node in scene.world.node_tree.nodes:
            if node.type == "BACKGROUND":
                node.inputs["Strength"].default_value = 0.08
                if not node.inputs["Color"].is_linked:
                    node.inputs["Color"].default_value = (0.14, 0.24, 0.52, 1.0)
            elif node.type == "TEX_SKY":
                if hasattr(node, "sun_intensity"):
                    node.sun_intensity = 0.0
                if hasattr(node, "sun_elevation"):
                    node.sun_elevation = math.radians(-4.0)

    # 2. Boost 3000K localized cove & bedside/reading lamps cleanly
    for obj in bpy.data.objects:
        if obj.type != "LIGHT":
            continue
        low = obj.name.lower()
        if obj.data.type == "SUN" or "sun" in low:
            obj.data.energy = 0.0
        elif "cove" in low:
            obj.data.energy = 115.0
            obj.data.color = (1.0, 0.78, 0.52)
        elif "lamp" in low or "pendant" in low:
            obj.data.energy = max(obj.data.energy * 3.0, 48.0)
            obj.data.color = (1.0, 0.76, 0.48)

    # 3. Ensure Cove_LED_Strip emissive material glows warmly in Night state
    for mat in bpy.data.materials:
        if "cove" in mat.name.lower() or "led" in mat.name.lower():
            if mat.use_nodes and mat.node_tree:
                for n in mat.node_tree.nodes:
                    if n.type == "EMISSION":
                        n.inputs["Strength"].default_value = 18.0
                        n.inputs["Color"].default_value = (1.0, 0.80, 0.54, 1.0)
                    elif n.type == "BSDF_PRINCIPLED" and "Emission Strength" in n.inputs:
                        if n.inputs["Emission Strength"].default_value > 0.1:
                            n.inputs["Emission Strength"].default_value = 18.0


def bake_all_groups_state(
    group_objs: dict[str, "bpy.types.Object"],
    state_tag: str,
    samples: int,
    active_device: str,
) -> dict[str, "np.ndarray"]:
    """Bake Cycles COMBINED HDR float32 lightmaps for all 6 semantic groups."""
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = active_device
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    scene.cycles.max_bounces = 10
    scene.cycles.diffuse_bounces = 5
    scene.cycles.glossy_bounces = 3
    scene.cycles.transmission_bounces = 6
    scene.cycles.transparent_max_bounces = 8

    # Hide Arch_Glass during bake so clean daylight enters terrace opening with zero fireflies
    glass_obj = group_objs.get("Arch_Glass")
    if glass_obj is not None:
        glass_obj.hide_render = True

    scene.render.bake.use_pass_direct = True
    scene.render.bake.use_pass_indirect = True
    scene.render.bake.use_pass_diffuse = True
    scene.render.bake.use_pass_glossy = True
    scene.render.bake.use_pass_transmission = True
    scene.render.bake.use_pass_emit = True
    scene.render.bake.view_from = "ABOVE_SURFACE"
    scene.render.bake.margin = 12
    try:
        scene.render.bake.margin_type = "ADJACENT_FACES"
    except Exception:
        pass
    scene.render.bake.use_clear = True

    raw_hdr: dict[str, "np.ndarray"] = {}
    for grp_name, spec in GROUP_SPECS.items():
        obj = group_objs.get(grp_name)
        if obj is None:
            continue
        res = int(spec["res"])
        img_name = f"Bake_{state_tag}_{grp_name}"
        img = bpy.data.images.new(name=img_name, width=res, height=res, alpha=False, float_buffer=True)
        img.colorspace_settings.name = "Linear Rec.709" if "Linear Rec.709" in [
            i.identifier for i in img.colorspace_settings.bl_rna.properties["name"].enum_items
        ] else "Non-Color"

        created = _attach_bake_target_node(obj, img)
        _deselect_all()
        obj.hide_viewport = False
        obj.hide_render = False
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        # Confirm UV_Orig is active_render and UV_Bake is active bake target
        obj.data.uv_layers["UV_Orig"].active_render = True
        obj.data.uv_layers.active = obj.data.uv_layers["UV_Bake"]

        t0 = time.time()
        print(f"[BAKE {state_tag}] {grp_name:24s} {res}x{res} @ {samples}spp ...", flush=True)
        bpy.ops.object.bake(type="COMBINED")
        dt = time.time() - t0
        arr = _image_to_linear_rgb(img)
        raw_hdr[grp_name] = arr
        print(f"[BAKE {state_tag}] DONE {grp_name} in {dt:.1f}s (median={float(np.median(arr)):.4f}, p99={float(np.percentile(arr, 99)):.3f})", flush=True)

        _remove_bake_target_nodes(created)
        bpy.data.images.remove(img)

    if glass_obj is not None:
        glass_obj.hide_render = False
    return raw_hdr


def _save_srgb_u8_image(arr_u8: "np.ndarray", path: Path) -> "bpy.types.Image":
    """Save sRGB uint8 `(H, W, 3)` numpy array to PNG/WebP and load into Blender image datablock."""
    h, w, _ = arr_u8.shape
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[..., :3] = arr_u8.astype(np.float32) / 255.0
    img = bpy.data.images.new(name=path.stem, width=w, height=h, alpha=False, float_buffer=False)
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    img.pack()
    return img


def rebuild_baked_materials_and_export_glb(
    group_objs: dict[str, "bpy.types.Object"],
    day_hdr: dict[str, "np.ndarray"],
    night_hdr: dict[str, "np.ndarray"],
    out_glb: Path,
    atlas_preview_dir: Path,
) -> dict[str, Any]:
    """Tone-map all 6 Day + 6 Night atlases uniformly, wire glTF PBR slots, and export `.glb`."""
    atlas_preview_dir.mkdir(parents=True, exist_ok=True)

    # Calibrate single unified EV across architectural surfaces so Day and Night have zero inter-atlas seams!
    arch_day_refs = [day_hdr[k] for k in ("Arch_Floor_Joinery", "Arch_Walls", "Hero_Bed_Textiles") if k in day_hdr]
    arch_night_refs = [night_hdr[k] for k in ("Arch_Floor_Joinery", "Arch_Walls", "Hero_Bed_Textiles") if k in night_hdr]
    ev_day = _compute_global_ev(arch_day_refs, target_median=0.22)
    ev_night = _compute_global_ev(arch_night_refs, target_median=0.12)
    print(f"[TONEMAP] Global calibrated EV: day={ev_day:+.3f} EV, night3000K={ev_night:+.3f} EV", flush=True)

    # Clear every object NOT in our 7 clean export groups (removes empties, lights, hidden leaf prototypes)
    keep_names = set(group_objs.keys())
    for obj in list(bpy.data.objects):
        if obj.name not in keep_names:
            bpy.data.objects.remove(obj, do_unlink=True)

    for grp_name, obj in group_objs.items():
        me = obj.data
        me.materials.clear()

        if grp_name == "Arch_Glass":
            mat = bpy.data.materials.new(name="Mat_Arch_Glass")
            mat.use_nodes = True
            bsdf = mat.node_tree.nodes.get("Principled BSDF")
            bsdf.inputs["Base Color"].default_value = (0.86, 0.93, 0.97, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.08
            bsdf.inputs["Alpha"].default_value = 0.14
            me.materials.append(mat)
            continue

        # Remove UV_Orig so UV_Bake becomes TEXCOORD_0 for ultra-compact glTF binary!
        uv_orig = me.uv_layers.get("UV_Orig")
        if uv_orig is not None and len(me.uv_layers) > 1:
            me.uv_layers.remove(uv_orig)
        me.uv_layers[0].name = "UVMap"
        me.uv_layers[0].active_render = True
        me.uv_layers.active = me.uv_layers[0]

        day_u8 = _tonemap_linear_atlas_to_srgb_u8(day_hdr[grp_name], exposure_ev=ev_day, shadow_lift=0.26)
        night_u8 = _tonemap_linear_atlas_to_srgb_u8(night_hdr[grp_name], exposure_ev=ev_night, shadow_lift=0.22)

        img_day = _save_srgb_u8_image(day_u8, atlas_preview_dir / f"{grp_name}_day.png")
        img_night = _save_srgb_u8_image(night_u8, atlas_preview_dir / f"{grp_name}_night3000k.png")

        mat = bpy.data.materials.new(name=f"Mat_{grp_name}")
        mat.use_nodes = True
        nt = mat.node_tree
        bsdf = nt.nodes.get("Principled BSDF")

        tex_day = nt.nodes.new("ShaderNodeTexImage")
        tex_day.image = img_day
        nt.links.new(tex_day.outputs["Color"], bsdf.inputs["Base Color"])

        tex_night = nt.nodes.new("ShaderNodeTexImage")
        tex_night.image = img_night
        nt.links.new(tex_night.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 1.0

        bsdf.inputs["Roughness"].default_value = float(GROUP_SPECS[grp_name]["roughness"])
        bsdf.inputs["Metallic"].default_value = 0.0
        if grp_name == "Curtain_Sheer":
            bsdf.inputs["Alpha"].default_value = 0.84
        me.materials.append(mat)

    out_glb.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out_glb),
        export_format="GLB",
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="WEBP",
        export_image_quality=84,
        export_draco_mesh_compression_enable=False,
        export_cameras=False,
        export_lights=False,
        export_animations=False,
    )
    sz = out_glb.stat().st_size
    print(f"[GLB EXPORTED] {out_glb} ({sz / 1048576:.2f} MiB)", flush=True)
    return {
        "glb_path": str(out_glb),
        "size_bytes": sz,
        "size_mib": round(sz / 1048576.0, 2),
        "ev_day": round(ev_day, 3),
        "ev_night": round(ev_night, 3),
        "groups": list(group_objs.keys()),
    }


def run_bake_pipeline(
    *,
    out_dir: Path,
    stem: str = "demo01_baked_gi",
    day_samples: int = 128,
    night_samples: int = 96,
    dry_run_prep_only: bool = False,
) -> dict[str, Any]:
    t_start = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)

    # Detect active GPU device initialized by gcp_gpu_render.py (or CPU in dry-run)
    scene = bpy.context.scene
    active_device = scene.cycles.device if scene.cycles.device == "GPU" else "CPU"
    print(f"[ARCHLUX BAKE] Starting high-poly GI bake pipeline | device={active_device} | dry_run={dry_run_prep_only}", flush=True)

    group_objs = prepare_decimated_groups()
    create_bake_uvs(group_objs)

    if dry_run_prep_only:
        meta = {
            "dry_run_prep_only": True,
            "groups": {k: len(o.data.loop_triangles) for k, o in group_objs.items()},
            "total_tris": sum(len(o.data.loop_triangles) for o in group_objs.values()),
            "elapsed_sec": round(time.time() - t_start, 1),
        }
        (out_dir / f"{stem}_prep_report.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        print(f"[DRY RUN PREP OK] {json.dumps(meta)}", flush=True)
        return meta

    # State A: Daylight Editorial GI
    day_hdr = bake_all_groups_state(group_objs, "Day", samples=day_samples, active_device=active_device)

    # State B: Night 3000K Architectural Cove & Lamps GI
    _configure_night_3000k_lighting()
    night_hdr = bake_all_groups_state(group_objs, "Night3000K", samples=night_samples, active_device=active_device)

    # Tone-map uniformly & export single WebP-embedded high-poly GLB
    out_glb = out_dir / f"{stem}.glb"
    meta = rebuild_baked_materials_and_export_glb(
        group_objs,
        day_hdr,
        night_hdr,
        out_glb=out_glb,
        atlas_preview_dir=out_dir / "atlases",
    )
    meta["elapsed_sec"] = round(time.time() - t_start, 1)
    meta["day_samples"] = day_samples
    meta["night_samples"] = night_samples
    (out_dir / f"{stem}_report.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"[ALL DONE] {json.dumps(meta)}", flush=True)
    return meta


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="ArchLux Cycles Dual-State GI Lightmap Baker -> GLB")
    parser.add_argument("--out-dir", default=os.environ.get("HSD_OUT_DIR", "/tmp/hsd_job/out"))
    parser.add_argument("--stem", default="demo01_baked_gi")
    parser.add_argument("--day-samples", type=int, default=128)
    parser.add_argument("--night-samples", type=int, default=96)
    parser.add_argument("--dry-run-prep", action="store_true")
    args = parser.parse_args(argv)
    run_bake_pipeline(
        out_dir=Path(args.out_dir),
        stem=args.stem,
        day_samples=args.day_samples,
        night_samples=args.night_samples,
        dry_run_prep_only=args.dry_run_prep,
    )


if __name__ == "__main__" and bpy is not None:
    main()
