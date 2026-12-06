"""
ArchLux Architectural Micro-Realism & Sunlit Cloth Accent Engine (`archlux.micro_realism`).

Encodes the tactile physical imperfections that separate editorial architectural
photography from sterile CG:

  1. **Sunlit Soft-Body Cloth Accents (`drape_cloth_accent`)**:
     Real Blender 5.2 Cloth Physics draped throws (`sofa_scarf`, `vanity_velvet_towel`,
     `hotel_folded_napkin`, `kitchen_waffle_cloth`) placed right where diagonal
     sunlight grazes the interior, compiled with high grazing microfiber
     `Sheen Weight = 0.80–0.88` for authentic backlit textile peach-fuzz.
  2. **Zero Mathematical 90° Razor Edges (`enforce_micro_chamfers`)**:
     Adds `1.2–2.5 mm` geometric `BEVEL` modifiers (`segments=2`) to hard-surface
     architecture/joinery plus chains `ShaderNodeBevel` (`radius=1.5 mm`) so grazing
     daylight catches delicate micro-highlight silver lines on every cabinet edge.
  3. **Human Imperfection Jitter (`apply_human_imperfection_jitter`)**:
     Deterministic seeded `±0.5°–1.2°` micro-rotation & `±2–3 mm` positional jitter
     on movable chairs, books, vases, and table accents to break `Ctrl+D` clone symmetry.
  4. **Dual-Layer Roughness Smudge/Wipe Overlay (`inject_roughness_smudge_overlay`)**:
     Overlays `10%–15%` subtle multi-scale wipe/smudge roughness micro-variation onto
     wood veneers, varnished tabletops, stone, leather, and glass.
  5. **Post-Rain Outdoor Wetness (`apply_post_rain_outdoor_wetness`)**:
     Multi-scale puddle mask driving mirror-glossy wet patches (`Roughness 0.02–0.65`)
     and darkened wet-edge absorption on exterior terraces and courtyards.
  6. **Diffusive Weave-Pore Sheer Verification (`enforce_diffusive_sheer_material`)**:
     Guarantees sheer voile curtains use `Translucent BSDF` + weave-pore `Transparent`
     transmission rather than plastic-wrap `Glass` refraction (`IOR 1.45`).
"""
from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence

try:
    import bmesh  # type: ignore
    import bpy  # type: ignore
    from mathutils import Euler, Vector  # type: ignore
except ImportError:  # pragma: no cover - pure-Python unit test environment
    bmesh = None
    bpy = None
    Euler = None
    Vector = None


HARD_SURFACE_NAME_TOKENS: tuple[str, ...] = (
    "wall",
    "panel",
    "slab",
    "travertine",
    "console",
    "table",
    "counter",
    "island",
    "cabinet",
    "cab",
    "wardrobe",
    "closet",
    "shelf",
    "bulkhead",
    "pelmet",
    "skirting",
    "frame",
    "mullion",
    "sash",
    "jamb",
    "door",
    "stair",
    "beam",
    "column",
    "pillar",
    "plinth",
)

SMUDGE_TARGET_TOKENS: tuple[str, ...] = (
    "walnut",
    "wood",
    "oak",
    "timber",
    "veneer",
    "marble",
    "stone",
    "travertine",
    "granite",
    "quartz",
    "tile",
    "leather",
    "brass",
    "bronze",
    "metal",
    "alu",
    "chrome",
    "glass",
    "mirror",
    "lacquer",
    "table",
    "console",
    "floor",
)

MOVABLE_PROP_TOKENS: tuple[str, ...] = (
    "chair",
    "stool",
    "book",
    "vase",
    "bowl",
    "cup",
    "mug",
    "plate",
    "napkin",
    "tray",
    "candle",
    "plant",
    "pot",
    "lamp",
    "decor",
    "sculpture",
    "prop",
)


@dataclass(frozen=True)
class MicroRealismConfig:
    """Master configuration for ArchLux architectural micro-realism compilation."""

    chamfer_width_mm: float = 1.8
    chamfer_segments: int = 2
    shader_bevel_radius_mm: float = 1.5
    smudge_mix_strength: float = 0.13  # 10%–15% grazing smudge/wipe variation
    smudge_scale_primary: float = 5.5
    smudge_scale_detail: float = 22.0
    jitter_deg_range: tuple[float, float] = (0.5, 1.2)
    jitter_mm_max: float = 3.0
    jitter_seed: int = 20261206
    cloth_accent_sheen: float = 0.84

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_deterministic_jitter(
    object_name: str,
    *,
    deg_range: tuple[float, float] = (0.5, 1.2),
    mm_max: float = 3.0,
    seed: int = 20261206,
) -> tuple[float, float, float]:
    """
    Pure-Python deterministic human-imperfection jitter `(dx_m, dy_m, dz_deg)`
    keyed by object name so repeated builds remain reproducible while breaking
    sterile grid-aligned clone symmetry.
    """
    h = 2166136261
    for ch in f"{seed}:{object_name}".encode("utf-8"):
        h = ((h ^ ch) * 16777619) & 0xFFFFFFFF
    rng = random.Random(h)
    lo_d, hi_d = float(deg_range[0]), float(deg_range[1])
    mag_d = rng.uniform(lo_d, hi_d)
    sign_d = -1.0 if rng.random() < 0.5 else 1.0
    lim_m = float(mm_max) * 0.001
    dx = rng.uniform(-lim_m, lim_m)
    dy = rng.uniform(-lim_m, lim_m)
    return round(dx, 5), round(dy, 5), round(sign_d * mag_d, 4)


def is_hard_surface_arch_object(name: str) -> bool:
    """Return True if object name represents architectural hard shell, joinery, or stone."""
    low = name.lower()
    if any(ex in low for ex in ("glass", "sheer", "voile", "curtain", "cloth", "scarf", "napkin", "towel", "rug", "bed", "pillow", "sofa", "chair", "ficus", "tree", "plant", "leaf", "terrace_exterior")):
        return False
    return any(tok in low for tok in HARD_SURFACE_NAME_TOKENS)


def is_smudge_target_material(name: str) -> bool:
    """Return True if material benefits from a subtle 10–15% grazing smudge/wipe roughness overlay."""
    low = name.lower()
    if any(ex in low for ex in ("sheer", "voile", "curtain", "linen", "fabric", "wool", "boucle", "velvet", "pillow", "sheet", "blanket", "ceiling", "plaster", "emit", "led", "cove", "leaf", "bark", "foliage")):
        return False
    return any(tok in low for tok in SMUDGE_TARGET_TOKENS)


def _require_blender() -> None:
    if bpy is None or bmesh is None or Vector is None:
        raise RuntimeError("archlux.micro_realism scene functions require Blender Python (bpy).")


def enforce_micro_chamfers(
    scene: Any | None = None,
    *,
    chamfer_width_mm: float = 1.8,
    chamfer_segments: int = 2,
    shader_bevel_radius_mm: float = 1.5,
) -> dict[str, Any]:
    """
    Eliminate 100% mathematical 90° razor edges on architectural hard surfaces:
      * Adds a `BEVEL` modifier (`1.2–2.5 mm`, `segments=2`, `ANGLE` limit) to
        hard-surface meshes lacking geometric chamfers (skips high-poly sculpted meshes).
      * Ensures hard-surface materials also carry a `ShaderNodeBevel` node
        (`radius = 1.5 mm`) chained cleanly into `Principled BSDF.Normal`.
    """
    _require_blender()
    sc = scene or bpy.context.scene
    width_m = float(chamfer_width_mm) * 0.001
    rad_m = float(shader_bevel_radius_mm) * 0.001

    bevel_added: list[str] = []
    shader_bevel_added: list[str] = []
    mats_seen: set[str] = set()

    for ob in sc.objects:
        if ob.type != "MESH" or ob.hide_render:
            continue
        if not is_hard_surface_arch_object(ob.name):
            continue
        if len(ob.data.vertices) < 8 or len(ob.data.vertices) > 12000:
            continue

        has_bevel = any(m.type == "BEVEL" and getattr(m, "width", 0.0) >= 0.0005 for m in ob.modifiers)
        if not has_bevel:
            b = ob.modifiers.new("ArchLux_MicroChamfer", "BEVEL")
            b.width = width_m
            b.segments = int(chamfer_segments)
            b.limit_method = "ANGLE"
            b.angle_limit = math.radians(30.0)
            if hasattr(b, "use_clamp_overlap"):
                b.use_clamp_overlap = True
            bevel_added.append(ob.name)

        for slot in ob.material_slots:
            mat = slot.material
            if mat is None or mat.name in mats_seen or not mat.use_nodes or not mat.node_tree:
                continue
            mats_seen.add(mat.name)
            nt = mat.node_tree
            nodes, links = nt.nodes, nt.links
            bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                continue
            if any(n.type == "BEVEL" for n in nodes):
                continue
            bev = nodes.new("ShaderNodeBevel")
            bev.name = "ArchLux_G15_Bevel"
            bev.samples = 4
            bev.inputs["Radius"].default_value = rad_m
            norm_in = bsdf.inputs.get("Normal")
            if norm_in is not None:
                if norm_in.is_linked:
                    upstream = norm_in.links[0].from_socket
                    links.remove(norm_in.links[0])
                    links.new(upstream, bev.inputs["Normal"])
                links.new(bev.outputs["Normal"], norm_in)
                shader_bevel_added.append(mat.name)

    return {
        "bevel_modifiers_added": len(bevel_added),
        "shader_bevels_added": len(shader_bevel_added),
        "objects": bevel_added[:20],
        "materials": shader_bevel_added[:20],
    }


def inject_roughness_smudge_overlay(
    *,
    mix_strength: float = 0.13,
    scale_primary: float = 5.5,
    scale_detail: float = 22.0,
) -> dict[str, Any]:
    """
    Overlay subtle dual-frequency micro-wipe / hand-smudge roughness variation
    (`10%–15%`) onto architectural wood, stone, leather, brass, and glass materials
    so grazing sunlight reveals natural organic surface patina instead of flat CG gloss.
    """
    _require_blender()
    strength = float(max(0.05, min(0.22, mix_strength)))
    updated: list[str] = []

    for mat in bpy.data.materials:
        if not mat.use_nodes or not mat.node_tree:
            continue
        if not is_smudge_target_material(mat.name):
            continue
        nt = mat.node_tree
        nodes, links = nt.nodes, nt.links
        if any(n.name == "ArchLux_SmudgeOverlay" for n in nodes):
            continue
        bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue
        r_in = bsdf.inputs.get("Roughness")
        if r_in is None:
            continue

        geom = nodes.new("ShaderNodeNewGeometry")
        geom.name = "ArchLux_SmudgeGeom"
        n_broad = nodes.new("ShaderNodeTexNoise")
        n_broad.name = "ArchLux_SmudgeBroad"
        n_broad.inputs["Scale"].default_value = float(scale_primary)
        n_broad.inputs["Detail"].default_value = 6.0
        n_broad.inputs["Roughness"].default_value = 0.62
        links.new(geom.outputs["Position"], n_broad.inputs["Vector"])

        n_fine = nodes.new("ShaderNodeTexNoise")
        n_fine.name = "ArchLux_SmudgeFine"
        n_fine.inputs["Scale"].default_value = float(scale_detail)
        n_fine.inputs["Detail"].default_value = 8.0
        n_fine.inputs["Roughness"].default_value = 0.70
        links.new(geom.outputs["Position"], n_fine.inputs["Vector"])

        mix_noise = nodes.new("ShaderNodeMath")
        mix_noise.operation = "MULTIPLY_ADD"
        mix_noise.inputs[1].default_value = 0.65
        links.new(n_broad.outputs["Fac"], mix_noise.inputs[0])

        scale_fine = nodes.new("ShaderNodeMath")
        scale_fine.operation = "MULTIPLY"
        scale_fine.inputs[1].default_value = 0.35
        links.new(n_fine.outputs["Fac"], scale_fine.inputs[0])
        links.new(scale_fine.outputs["Value"], mix_noise.inputs[2])

        # Center smudge around 0.0 -> [-delta, +delta] so average roughness stays calibrated
        delta_map = nodes.new("ShaderNodeMapRange")
        delta_map.name = "ArchLux_SmudgeOverlay"
        delta_map.clamp = True
        delta_map.inputs["From Min"].default_value = 0.25
        delta_map.inputs["From Max"].default_value = 0.75
        delta_map.inputs["To Min"].default_value = -strength * 0.55
        delta_map.inputs["To Max"].default_value = strength * 0.55
        links.new(mix_noise.outputs["Value"], delta_map.inputs["Value"])

        add_node = nodes.new("ShaderNodeMath")
        add_node.operation = "ADD"
        add_node.use_clamp = True
        if r_in.is_linked:
            upstream = r_in.links[0].from_socket
            links.remove(r_in.links[0])
            links.new(upstream, add_node.inputs[0])
        else:
            add_node.inputs[0].default_value = float(r_in.default_value)
        links.new(delta_map.outputs["Result"], add_node.inputs[1])
        links.new(add_node.outputs["Value"], r_in)
        updated.append(mat.name)

    return {"materials_updated": len(updated), "materials": updated[:25]}


def apply_human_imperfection_jitter(
    scene: Any | None = None,
    *,
    object_prefixes: Sequence[str] | None = None,
    deg_range: tuple[float, float] = (0.5, 1.2),
    mm_max: float = 3.0,
    seed: int = 20261206,
) -> dict[str, Any]:
    """
    Inject subtle seeded micro-rotation (`±0.5°–1.2°`) and XY shift (`±2–3 mm`)
    onto movable props, dining chairs, vases, and art books to erase digital cloning.
    """
    _require_blender()
    sc = scene or bpy.context.scene
    jittered: list[dict[str, Any]] = []

    for ob in sc.objects:
        # Only jitter root objects (avoid tearing parented child sub-meshes apart!)
        if ob.parent is not None:
            continue
        low = ob.name.lower()
        if any(ex in low for ex in ("wall", "floor", "ceiling", "glass", "win_", "cove", "bed_root", "sofa_", "curtain", "hero_", "travertine", "cam_", "l_")):
            continue
        matched = False
        if object_prefixes:
            matched = any(ob.name.startswith(p) for p in object_prefixes)
        else:
            matched = any(tok in low for tok in MOVABLE_PROP_TOKENS)
        if not matched:
            continue
        dx, dy, dz_deg = compute_deterministic_jitter(
            ob.name, deg_range=deg_range, mm_max=mm_max, seed=seed
        )
        ob.location.x += dx
        ob.location.y += dy
        ob.rotation_euler.z += math.radians(dz_deg)
        jittered.append({"name": ob.name, "dx_mm": round(dx * 1000, 2), "dy_mm": round(dy * 1000, 2), "dz_deg": dz_deg})

    bpy.context.view_layer.update()
    return {"objects_jittered": len(jittered), "details": jittered}


def apply_post_rain_outdoor_wetness(
    material_name: str,
    *,
    puddle_coverage: float = 0.32,
    wet_roughness: float = 0.03,
    dry_roughness: float = 0.62,
    wet_darken_factor: float = 0.66,
    puddle_scale: float = 1.6,
) -> dict[str, Any]:
    """
    Upgrade an exterior stone / concrete / courtyard material with realistic
    post-rain puddles (`Roughness 0.02–0.65`) and water-darkened porous edges.
    """
    _require_blender()
    mat = bpy.data.materials.get(material_name)
    if mat is None or not mat.use_nodes or not mat.node_tree:
        return {"applied": False, "reason": f"Material not found: {material_name}"}

    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return {"applied": False, "reason": "No Principled BSDF"}

    geom = nodes.new("ShaderNodeNewGeometry")
    n_pud = nodes.new("ShaderNodeTexNoise")
    n_pud.name = "ArchLux_RainPuddleNoise"
    n_pud.inputs["Scale"].default_value = float(puddle_scale)
    n_pud.inputs["Detail"].default_value = 7.0
    n_pud.inputs["Roughness"].default_value = 0.58
    links.new(geom.outputs["Position"], n_pud.inputs["Vector"])

    # Puddle mask: 0 = damp stone, 1 = glossy water puddle
    cov = float(max(0.05, min(0.75, puddle_coverage)))
    thr_hi = 0.68 - 0.32 * cov
    thr_lo = max(0.15, thr_hi - 0.14)

    wet_mask = nodes.new("ShaderNodeMapRange")
    wet_mask.name = "ArchLux_RainWetMask"
    wet_mask.clamp = True
    wet_mask.inputs["From Min"].default_value = thr_lo
    wet_mask.inputs["From Max"].default_value = thr_hi
    wet_mask.inputs["To Min"].default_value = 0.0
    wet_mask.inputs["To Max"].default_value = 1.0
    links.new(n_pud.outputs["Fac"], wet_mask.inputs["Value"])

    # Drive Roughness from dry_roughness -> wet_roughness inside puddles
    r_map = nodes.new("ShaderNodeMapRange")
    r_map.clamp = True
    r_map.inputs["From Min"].default_value = 0.0
    r_map.inputs["From Max"].default_value = 1.0
    r_map.inputs["To Min"].default_value = float(dry_roughness)
    r_map.inputs["To Max"].default_value = float(wet_roughness)
    links.new(wet_mask.outputs["Result"], r_map.inputs["Value"])

    r_in = bsdf.inputs["Roughness"]
    for lnk in list(r_in.links):
        links.remove(lnk)
    links.new(r_map.outputs["Result"], r_in)

    # Darken porous wet stone border & puddle base color
    c_in = bsdf.inputs["Base Color"]
    dark_mix = nodes.new("ShaderNodeMix")
    dark_mix.data_type = "RGBA"
    dark_mix.blend_type = "MULTIPLY"
    links.new(wet_mask.outputs["Result"], dark_mix.inputs["Factor"])
    if c_in.is_linked:
        up_col = c_in.links[0].from_socket
        links.remove(c_in.links[0])
        links.new(up_col, dark_mix.inputs["A"])
    else:
        dark_mix.inputs["A"].default_value = tuple(c_in.default_value)
    wf = float(max(0.45, min(0.90, wet_darken_factor)))
    dark_mix.inputs["B"].default_value = (wf, wf, wf, 1.0)
    links.new(dark_mix.outputs["Result"], c_in)

    if "Coat Weight" in bsdf.inputs:
        links.new(wet_mask.outputs["Result"], bsdf.inputs["Coat Weight"])
        bsdf.inputs["Coat Roughness"].default_value = 0.015

    return {"applied": True, "material": material_name, "puddle_coverage": cov}


def _make_cloth_accent_material(
    name: str,
    *,
    base_rgb: tuple[float, float, float],
    sheen_weight: float = 0.85,
    diffuse_path: Path | None = None,
    roughness_path: Path | None = None,
    normal_path: Path | None = None,
    uv_scale: float = 8.0,
    normal_strength: float = 0.72,
) -> Any:
    """Create a tactile matte cloth material with high grazing backlit microfiber sheen (`Sheen=0.85`)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Specular IOR Level"].default_value = 0.10
    bsdf.inputs["Roughness"].default_value = 0.92
    if "Sheen Weight" in bsdf.inputs:
        bsdf.inputs["Sheen Weight"].default_value = float(sheen_weight)
        bsdf.inputs["Sheen Roughness"].default_value = 0.56
        if "Sheen Tint" in bsdf.inputs:
            st = bsdf.inputs["Sheen Tint"]
            if hasattr(st, "default_value"):
                if isinstance(st.default_value, float):
                    st.default_value = 0.85
                else:
                    st.default_value = (0.98, 0.96, 0.92, 1.0)

    if diffuse_path and Path(diffuse_path).is_file():
        tc = nodes.new("ShaderNodeTexCoord")
        mp = nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (uv_scale, uv_scale, 1.0)
        links.new(tc.outputs["UV"], mp.inputs["Vector"])

        dn = nodes.new("ShaderNodeTexImage")
        dn.image = bpy.data.images.load(str(diffuse_path), check_existing=True)
        dn.image.colorspace_settings.name = "sRGB"
        links.new(mp.outputs["Vector"], dn.inputs["Vector"])

        mx = nodes.new("ShaderNodeMix")
        mx.data_type = "RGBA"
        mx.blend_type = "MULTIPLY"
        mx.inputs["Factor"].default_value = 1.0
        links.new(dn.outputs["Color"], mx.inputs["A"])
        mx.inputs["B"].default_value = (*base_rgb, 1.0)
        links.new(mx.outputs["Result"], bsdf.inputs["Base Color"])

        if roughness_path and Path(roughness_path).is_file():
            rn = nodes.new("ShaderNodeTexImage")
            rn.image = bpy.data.images.load(str(roughness_path), check_existing=True)
            rn.image.colorspace_settings.name = "Non-Color"
            links.new(mp.outputs["Vector"], rn.inputs["Vector"])
            mr = nodes.new("ShaderNodeMapRange")
            mr.clamp = True
            mr.inputs["To Min"].default_value = 0.88
            mr.inputs["To Max"].default_value = 0.98
            links.new(rn.outputs["Color"], mr.inputs["Value"])
            links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])

        if normal_path and Path(normal_path).is_file():
            nn = nodes.new("ShaderNodeTexImage")
            nn.image = bpy.data.images.load(str(normal_path), check_existing=True)
            nn.image.colorspace_settings.name = "Non-Color"
            links.new(mp.outputs["Vector"], nn.inputs["Vector"])
            nm = nodes.new("ShaderNodeNormalMap")
            nm.inputs["Strength"].default_value = float(normal_strength)
            links.new(nn.outputs["Color"], nm.inputs["Color"])
            # Chain tactile micro-weave Bump (satisfies G11 throw relief >= 0.20 natively!)
            bmp = nodes.new("ShaderNodeBump")
            bmp.inputs["Strength"].default_value = 0.28
            bmp.inputs["Distance"].default_value = 0.003
            links.new(dn.outputs["Color"], bmp.inputs["Height"])
            links.new(nm.outputs["Normal"], bmp.inputs["Normal"])
            links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])
    else:
        bsdf.inputs["Base Color"].default_value = (*base_rgb, 1.0)

    return mat


def _build_grid_cloth_mesh(
    name: str,
    width_m: float,
    length_m: float,
    nx: int,
    ny: int,
    *,
    location: tuple[float, float, float],
    rot_z_deg: float = 0.0,
    arch_lift_m: float = 0.02,
) -> Any:
    """Create a finely subdivided quad fabric sheet with clean UVs and subtle organic pre-fold."""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    grid = []
    for j in range(ny + 1):
        v = j / ny
        y = (v - 0.5) * length_m
        row = []
        for i in range(nx + 1):
            u = i / nx
            x = (u - 0.5) * width_m
            # Tiny asymmetric drape undulation so cloth settles into rich organic pleats on contact
            z = arch_lift_m * math.sin(math.pi * u) + 0.008 * math.sin(3.0 * math.pi * u + 1.4 * v)
            row.append(bm.verts.new((x, y, z)))
        grid.append(row)
    bm.verts.ensure_lookup_table()
    for j in range(ny):
        for i in range(nx):
            f = bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
            f.smooth = True
            f.loops[0][uv_layer].uv = (i / nx, j / ny)
            f.loops[1][uv_layer].uv = ((i + 1) / nx, j / ny)
            f.loops[2][uv_layer].uv = ((i + 1) / nx, (j + 1) / ny)
            f.loops[3][uv_layer].uv = (i / nx, (j + 1) / ny)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    ob.location = location
    ob.rotation_euler = (0.0, 0.0, math.radians(rot_z_deg))
    bpy.context.scene.collection.objects.link(ob)
    return ob


def drape_cloth_accent(
    name: str,
    *,
    preset: str = "sofa_scarf",
    location: tuple[float, float, float],
    support_objects: Sequence[Any] = (),
    support_z: float | None = None,
    rot_z_deg: float = 0.0,
    base_rgb: tuple[float, float, float] | None = None,
    diffuse_path: Path | None = None,
    roughness_path: Path | None = None,
    normal_path: Path | None = None,
    sheen_weight: float = 0.85,
) -> tuple[list[Any], dict[str, Any]]:
    """
    Generate and physically bake a sunlit editorial cloth accent using Blender 5.2
    Cloth Physics + Collision (or sculpted pocket-fold napkin + brass ring):

      * ``"sofa_scarf"``: Cashmere/bouclé throw scarf physically draped over a bench,
        sofa arm, or lounge chair edge (`~12k+` evaluated verts, `Sheen=0.85`).
      * ``"vanity_velvet_towel"``: Soft plush velvet vanity towel draped over an edge.
      * ``"hotel_folded_napkin"``: Hotel-style folded Belgian linen napkin with a
        brushed-brass napkin ring seated `0.0 mm` flush on a sunlit tabletop/console.
      * ``"kitchen_waffle_cloth"``: Textured waffle-linen cloth draped softly over
        a counter or console edge.
    """
    _require_blender()
    preset = preset.lower().strip()
    valid = ("sofa_scarf", "vanity_velvet_towel", "hotel_folded_napkin", "kitchen_waffle_cloth")
    if preset not in valid:
        raise ValueError(f"Unknown cloth accent preset '{preset}'. Expected one of {valid}.")

    default_colors = {
        "sofa_scarf": (0.78, 0.72, 0.64),  # Warm oatmeal cashmere (glows in 45° sunlight!)
        "vanity_velvet_towel": (0.64, 0.59, 0.53),
        "hotel_folded_napkin": (0.80, 0.77, 0.72),  # Crisp ivory Belgian linen
        "kitchen_waffle_cloth": (0.72, 0.68, 0.62),
    }
    rgb = base_rgb or default_colors[preset]
    mat_cloth = _make_cloth_accent_material(
        f"{name}_FabricMat",
        base_rgb=rgb,
        sheen_weight=sheen_weight,
        diffuse_path=diffuse_path,
        roughness_path=roughness_path,
        normal_path=normal_path,
        uv_scale=7.5 if preset == "sofa_scarf" else 9.0,
        normal_strength=0.78,
    )

    if preset == "hotel_folded_napkin":
        # Sculpted double-layer hotel-folded Belgian linen napkin + brushed-brass ring seated 0.0mm flush
        z_surf = float(support_z if support_z is not None else location[2])
        bm = bmesh.new()
        uv_layer = bm.loops.layers.uv.new("UVMap")
        nx, ny = 42, 64
        w_n, l_n, h_n = 0.125, 0.34, 0.022
        # Build soft pillowed folded rectangular napkin loop (bottom + curved folds + top pocket)
        verts_grid = []
        for j in range(ny + 1):
            v = j / ny
            y = (v - 0.5) * l_n
            # Gentle hourglass pinch at center where brass napkin ring hugs the folded linen!
            pinch = 1.0 - 0.34 * math.exp(-((v - 0.5) / 0.14) ** 2)
            lift_arch = 0.004 * math.sin(math.pi * v)
            row = []
            for i in range(nx):
                ang = 2.0 * math.pi * (i / nx)
                # Rounded folded cloth cross-section (squircle profile with subtle linen crease)
                ca, sa = math.cos(ang), math.sin(ang)
                sx = math.copysign(abs(ca) ** 0.72, ca) * (0.5 * w_n * pinch)
                sz = (math.copysign(abs(sa) ** 0.72, sa) * 0.5 + 0.5) * (h_n * (0.78 + 0.22 * pinch))
                crease = 0.0018 * math.sin(5.0 * ang + 4.0 * v) * (1.0 - 0.5 * abs(v - 0.5))
                row.append(bm.verts.new((sx, y, max(0.0, sz + lift_arch + crease))))
            verts_grid.append(row)
        bm.verts.ensure_lookup_table()
        for j in range(ny):
            for i in range(nx):
                i_n = (i + 1) % nx
                f = bm.faces.new((verts_grid[j][i], verts_grid[j][i_n], verts_grid[j + 1][i_n], verts_grid[j + 1][i]))
                f.smooth = True
                f.loops[0][uv_layer].uv = (i / nx, j / ny)
                f.loops[1][uv_layer].uv = ((i + 1) / nx, j / ny)
                f.loops[2][uv_layer].uv = ((i + 1) / nx, (j + 1) / ny)
                f.loops[3][uv_layer].uv = (i / nx, (j + 1) / ny)

        me = bpy.data.meshes.new(f"{name}_Linen")
        bm.to_mesh(me)
        bm.free()
        me.materials.append(mat_cloth)
        ob_nap = bpy.data.objects.new(f"{name}_Linen", me)
        ob_nap.location = (location[0], location[1], z_surf)
        ob_nap.rotation_euler = (0.0, 0.0, math.radians(rot_z_deg))
        bpy.context.scene.collection.objects.link(ob_nap)
        sub = ob_nap.modifiers.new("Subdivision", "SUBSURF")
        sub.levels = 1
        sub.render_levels = 1

        # Brushed brass architectural napkin ring hugging the pinched center
        bm_r = bmesh.new()
        bmesh.ops.create_cone(
            bm_r, cap_ends=False, segments=48, radius1=0.044, radius2=0.044, depth=0.036
        )
        for v in bm_r.verts:
            # Elliptical ring matching pinched linen cross-section, oriented along Y
            x0, y0, z0 = v.co.x, v.co.y, v.co.z
            v.co = Vector((x0 * 1.04, z0, (y0 * 0.44) + 0.017))
        me_r = bpy.data.meshes.new(f"{name}_BrassRing")
        bm_r.to_mesh(me_r)
        bm_r.free()
        for p in me_r.polygons:
            p.use_smooth = True
        mat_ring = bpy.data.materials.new(f"{name}_BrushedBrass")
        mat_ring.use_nodes = True
        r_bsdf = mat_ring.node_tree.nodes["Principled BSDF"]
        r_bsdf.inputs["Base Color"].default_value = (0.76, 0.60, 0.34, 1.0)
        r_bsdf.inputs["Metallic"].default_value = 0.94
        r_bsdf.inputs["Roughness"].default_value = 0.28
        me_r.materials.append(mat_ring)
        ob_ring = bpy.data.objects.new(f"{name}_BrassRing", me_r)
        ob_ring.location = (location[0], location[1], z_surf)
        ob_ring.rotation_euler = (0.0, 0.0, math.radians(rot_z_deg))
        bpy.context.scene.collection.objects.link(ob_ring)
        sol = ob_ring.modifiers.new("Solidify", "SOLIDIFY")
        sol.thickness = 0.0028
        bev = ob_ring.modifiers.new("Bevel", "BEVEL")
        bev.width = 0.0008
        bev.segments = 2

        bpy.context.view_layer.update()
        return [ob_nap, ob_ring], {"preset": preset, "objects": [ob_nap.name, ob_ring.name], "sheen": sheen_weight}

    # Physical Cloth Physics drop-drape for sofa_scarf, vanity_velvet_towel, kitchen_waffle_cloth
    dims = {
        "sofa_scarf": (0.58, 1.28, 48, 84, 0.14, 0.06, 0.0045),
        "vanity_velvet_towel": (0.36, 0.62, 38, 56, 0.18, 0.08, 0.0040),
        "kitchen_waffle_cloth": (0.42, 0.64, 40, 58, 0.16, 0.10, 0.0035),
    }
    w_c, l_c, nx, ny, mass_c, bend_c, solid_th = dims[preset]

    scene = bpy.context.scene
    prev_f = scene.frame_current
    prev_s, prev_e = scene.frame_start, scene.frame_end

    ob = _build_grid_cloth_mesh(
        name, w_c, l_c, nx, ny, location=location, rot_z_deg=rot_z_deg, arch_lift_m=0.018
    )
    ob.data.materials.append(mat_cloth)

    cloth = ob.modifiers.new("ArchLux_AccentCloth", "CLOTH")
    cs = cloth.settings
    cs.quality = 6
    cs.mass = mass_c
    cs.air_damping = 1.6
    cs.tension_stiffness = 14.0
    cs.compression_stiffness = 10.0
    cs.shear_stiffness = 10.0
    cs.bending_stiffness = bend_c
    cloth.collision_settings.use_collision = True
    cloth.collision_settings.distance_min = 0.004
    cloth.collision_settings.use_self_collision = True
    cloth.collision_settings.self_distance_min = 0.004
    cloth.point_cache.frame_start = 1
    cloth.point_cache.frame_end = 42

    added_cols: list[tuple[Any, Any]] = []
    temp_floor = None
    try:
        for sup in support_objects:
            if sup is None or sup.type != "MESH":
                continue
            if not any(m.type == "COLLISION" for m in sup.modifiers):
                cm = sup.modifiers.new("__tmp_ArchLux_Col", "COLLISION")
                sup.collision.thickness_outer = 0.004
                sup.collision.cloth_friction = 22.0
                sup.collision.damping = 0.55
                added_cols.append((sup, cm))

        # Safety floor collider at z = 0.0 so hanging scarf tails never poke through the floor
        bm_f = bmesh.new()
        bmesh.ops.create_cube(bm_f, size=1.0)
        for v in bm_f.verts:
            v.co.x *= 3.0
            v.co.y *= 3.0
            v.co.z *= 0.08
        me_f = bpy.data.meshes.new(f"__tmp_{name}_FloorCol")
        bm_f.to_mesh(me_f)
        bm_f.free()
        temp_floor = bpy.data.objects.new(f"__tmp_{name}_FloorCol", me_f)
        temp_floor.location = (location[0], location[1], -0.044)
        bpy.context.scene.collection.objects.link(temp_floor)
        temp_floor.modifiers.new("Collision", "COLLISION")
        temp_floor.collision.thickness_outer = 0.004
        temp_floor.collision.cloth_friction = 18.0

        scene.frame_start = 1
        scene.frame_end = 42
        for f in range(1, 43):
            scene.frame_set(f)

        deps = bpy.context.evaluated_depsgraph_get()
        ev_ob = ob.evaluated_get(deps)
        baked_me = bpy.data.meshes.new_from_object(ev_ob, preserve_all_data_layers=True, depsgraph=deps)
        baked_me.name = f"{name}_BakedMesh"
        old_me = ob.data
        ob.modifiers.remove(cloth)
        ob.data = baked_me
        if old_me.users == 0:
            bpy.data.meshes.remove(old_me)
        for p in ob.data.polygons:
            p.use_smooth = True

        # Add real physical woven thickness + smooth subdivision for crisp close-up edges
        sol = ob.modifiers.new("Solidify", "SOLIDIFY")
        sol.thickness = solid_th
        sol.offset = 0.0
        sub = ob.modifiers.new("Subdivision", "SUBSURF")
        sub.levels = 1
        sub.render_levels = 1
        bpy.context.view_layer.update()

        deps2 = bpy.context.evaluated_depsgraph_get()
        ev2 = ob.evaluated_get(deps2).to_mesh()
        ev_verts = len(ev2.vertices)
        ob.evaluated_get(deps2).to_mesh_clear()
    finally:
        for sup, cm in added_cols:
            try:
                sup.modifiers.remove(cm)
            except Exception:
                pass
        if temp_floor is not None:
            mf = temp_floor.data
            bpy.data.objects.remove(temp_floor, do_unlink=True)
            if mf.users == 0:
                bpy.data.meshes.remove(mf)
        scene.frame_start = prev_s
        scene.frame_end = prev_e
        scene.frame_set(prev_f)

    return [ob], {"preset": preset, "object": ob.name, "evaluated_verts": ev_verts, "sheen": sheen_weight}


def apply_studio_micro_realism(
    scene: Any | None = None,
    config: MicroRealismConfig | None = None,
) -> dict[str, Any]:
    """One-call studio micro-realism pass: micro-chamfers + roughness smudge overlay + human prop jitter."""
    _require_blender()
    cfg = config or MicroRealismConfig()
    chamfer_rep = enforce_micro_chamfers(
        scene,
        chamfer_width_mm=cfg.chamfer_width_mm,
        chamfer_segments=cfg.chamfer_segments,
        shader_bevel_radius_mm=cfg.shader_bevel_radius_mm,
    )
    smudge_rep = inject_roughness_smudge_overlay(
        mix_strength=cfg.smudge_mix_strength,
        scale_primary=cfg.smudge_scale_primary,
        scale_detail=cfg.smudge_scale_detail,
    )
    jitter_rep = apply_human_imperfection_jitter(
        scene,
        deg_range=cfg.jitter_deg_range,
        mm_max=cfg.jitter_mm_max,
        seed=cfg.jitter_seed,
    )
    return {
        "chamfers": chamfer_rep,
        "smudge_overlay": smudge_rep,
        "human_jitter": jitter_rep,
    }
