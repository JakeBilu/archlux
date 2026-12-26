"""Measured interior finish modifiers for swatch maps and Blender materials.

The CPU path accepts a SwatchPBRResult or its map dictionary. It returns new
float32 maps using the existing sRGB albedo and OpenGL normal conventions.
The Blender path inserts one reusable group per effect in a Principled network.
World coordinates and map spans are metres. Image row zero is the upper edge.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import numpy as np


def _check(value: float, name: str, minimum: float = 0, maximum: float = math.inf) -> float:
    value = float(value)
    if not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be finite and in [{minimum}, {maximum}]")
    return value


def _is_maps(target: Any) -> bool:
    return isinstance(target, Mapping) or hasattr(target, "to_map_dict")


def _maps(target: Any) -> dict[str, np.ndarray]:
    source = target.to_map_dict() if hasattr(target, "to_map_dict") else target
    maps = {k: np.array(v, dtype=np.float32, copy=True) for k, v in source.items()}
    first = next((v for v in maps.values() if v.ndim >= 2), None)
    if first is None or min(first.shape[:2]) == 0:
        raise ValueError("Provide at least one non-empty swatch map")
    shape = first.shape[:2]
    if "normal_xyz" not in maps and "normal_gl" in maps:
        maps["normal_xyz"] = maps["normal_gl"] * 2 - 1
    defaults = {
        "albedo": (0.5, 0.5, 0.5),
        "normal_xyz": (0, 0, 1),
        "normal_gl": (0.5, 0.5, 1),
        "roughness": 0.5,
        "metallic": 0.0,
        "height": 0.5,
        "ao": 1.0,
    }
    for name, default in defaults.items():
        size = shape + ((3,) if isinstance(default, tuple) else ())
        if name not in maps:
            maps[name] = np.full(size, default, dtype=np.float32)
        a = maps[name]
        lower = -1 if name == "normal_xyz" else 0
        if a.shape != size or not np.isfinite(a).all() or a.min() < lower or a.max() > 1:
            raise ValueError(f"{name} must have shape {size} with values in [{lower}, 1]")
    if "normal_gl" not in source:
        maps["normal_gl"] = 0.5 * maps["normal_xyz"] + 0.5
    return maps


def _grid(maps, size_m, origin_m=(0, 0)):
    h, w = maps["roughness"].shape
    sx, sy = (_check(v, "size_m", 1e-6) for v in size_m)
    x0, y0 = (_check(v, "origin_m", -math.inf) for v in origin_m)
    dx, dy = sx / w, sy / h
    x = x0 + (np.arange(w)[None, :] + 0.5) * dx
    y = y0 + (np.arange(h)[::-1, None] + 0.5) * dy
    return x, y, dx, dy


def _normals(maps, nx, ny, mask=None):
    n = maps["normal_xyz"]
    n[..., 0] += nx
    n[..., 1] += ny
    if mask is not None:
        n[mask] = (0, 0, 1)
    length = np.linalg.norm(n, axis=2, keepdims=True)
    n[length[..., 0] < 1e-8] = (0, 0, 1)
    n /= np.where(length < 1e-8, 1, length)
    maps["normal_gl"] = n * 0.5 + 0.5


class _Shader:
    """Build a replaceable pass-through group without discarding upstream links."""

    def __init__(self, material, effect, sockets):
        import bpy

        if material.node_tree is None:
            material.use_nodes = True
        tree = material.node_tree
        bsdf = next((n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            raise ValueError("A Principled BSDF material is required")
        self.material = material
        self.effect = effect
        name = "ArchLux " + effect
        group = tree.nodes.get(name)
        if group is None:
            for upstream in tree.nodes:
                if upstream.get("archlux_finish"):
                    upstream.location.x -= 310
            group = tree.nodes.new("ShaderNodeGroup")
            group["archlux_finish"] = effect
            group.name = group.label = name
            group.width = 240
            group.location = (bsdf.location.x - 300, bsdf.location.y)
            self.tree = bpy.data.node_groups.new(name, "ShaderNodeTree")
            group.node_tree = self.tree
            for key in sockets:
                dest = bsdf.inputs[key]
                socket_type = {"Normal": "NodeSocketVector", "Base Color": "NodeSocketColor"}.get(
                    key, "NodeSocketFloat"
                )
                for mode in ("INPUT", "OUTPUT"):
                    self.tree.interface.new_socket(name=key, in_out=mode, socket_type=socket_type)
                if dest.is_linked:
                    tree.links.new(dest.links[0].from_socket, group.inputs[key])
                elif key == "Normal":
                    geom = tree.nodes.new("ShaderNodeNewGeometry")
                    geom["archlux_finish"] = effect
                    geom.location = (group.location.x - 210, group.location.y - 350)
                    tree.links.new(geom.outputs["Normal"], group.inputs[key])
                else:
                    group.inputs[key].default_value = dest.default_value
                tree.links.new(group.outputs[key], dest)
        else:
            if group.type != "GROUP" or group.node_tree is None or group.get("archlux_finish") != effect:
                raise ValueError(f"Conflicting node named {name}")
            if group.node_tree.users > 1:
                group.node_tree = group.node_tree.copy()
            self.tree = group.node_tree
            self.tree.nodes.clear()
        self.inputs = self.new("NodeGroupInput").outputs
        self.outputs = self.new("NodeGroupOutput").inputs
        self.geometry = self.new("ShaderNodeNewGeometry")
        self.position = self.geometry.outputs["Position"]

    def new(self, kind, label=""):
        node = self.tree.nodes.new(kind)
        if label:
            node.name = node.label = label
        return node

    def feed(self, socket, value):
        if hasattr(value, "node"):
            self.tree.links.new(value, socket)
        else:
            socket.default_value = value

    def math(self, op, a, b=None, *, clamp=False):
        node = self.new("ShaderNodeMath")
        node.operation = op
        node.use_clamp = clamp
        self.feed(node.inputs[0], a)
        if b is not None:
            self.feed(node.inputs[1], b)
        return node.outputs[0]

    def mix(self, factor, a, b, *, color=False):
        node = self.new("ShaderNodeMix")
        node.data_type = "RGBA" if color else "FLOAT"
        idx = 6 if color else 2
        self.feed(node.inputs[0], factor)
        self.feed(node.inputs[idx], a)
        self.feed(node.inputs[idx + 1], b)
        return node.outputs[2 if color else 0]

    def noise(self, scale, label, detail=2):
        node = self.new("ShaderNodeTexNoise", label)
        node.noise_dimensions = "3D"
        self.feed(node.inputs["Vector"], self.position)
        self.feed(node.inputs["Scale"], scale)
        self.feed(node.inputs["Detail"], detail)
        return node.outputs["Fac"]

    def bump(self, height, distance, normal, label):
        node = self.new("ShaderNodeBump", label)
        self.feed(node.inputs["Height"], height)
        self.feed(node.inputs["Normal"], normal)
        self.feed(node.inputs["Distance"], distance)
        return node.outputs["Normal"]

    def plane(self, origin):
        """Project onto XY, XZ or YZ by the dominant geometric normal."""
        position = self.new("ShaderNodeSeparateXYZ")
        normal = self.new("ShaderNodeSeparateXYZ")
        self.feed(position.inputs[0], self.position)
        self.feed(normal.inputs[0], self.geometry.outputs["True Normal"])
        x, y, z = position.outputs
        nx, ny, nz = (self.math("ABSOLUTE", s) for s in normal.outputs)
        x_major = self.math("GREATER_THAN", nx, self.math("MAXIMUM", ny, nz))
        vertical = self.math("GREATER_THAN", self.math("MAXIMUM", nx, ny), nz)
        return (
            self.math("SUBTRACT", self.mix(x_major, x, y), origin[0]),
            self.math("SUBTRACT", self.mix(vertical, y, z), origin[1]),
        )

    def finish(self, **params):
        # Arrange the group by dependency depth, including independent branches.
        placed = {}
        columns = {}

        def depth(node):
            if node not in placed:
                placed[node] = 1 + max((depth(link.from_node) for s in node.inputs for link in s.links), default=-1)
            return placed[node]

        for node in self.tree.nodes:
            col = depth(node)
            row = columns.get(col, 0)
            node.location = (230 * col, -row)
            columns[col] = row + (550 if node.type in {"TEX_NOISE", "NEW_GEOMETRY"} else 300)
        return {
            "material": self.material.name,
            "effect": self.effect,
            "coordinate_space": "world_3d_uv_free",
            "nodes_created": [n.name for n in self.tree.nodes],
            **params,
        }


def grazing_fresnel_weight(view_angle_deg, ior=1.5):
    """Unpolarized dielectric Fresnel, remapped to [0, 1] over 60 to 85 degrees."""
    ior = _check(ior, "ior", 1.0001)
    angles = np.asarray(view_angle_deg, dtype=float)
    if not np.isfinite(angles).all() or np.any((angles < 0) | (angles > 90)):
        raise ValueError("view_angle_deg must be in [0, 90]")
    lo, hi = _fresnel(60, ior), _fresnel(85, ior)
    return np.clip((_fresnel(angles, ior) - lo) / (hi - lo), 0, 1)


def _fresnel(degrees, ior):
    ci = np.cos(np.deg2rad(degrees))
    ct = np.sqrt(1 - (1 - ci**2) / ior**2)
    s = (ci - ior * ct) / (ci + ior * ct)
    p = (ior * ci - ct) / (ior * ci + ct)
    return (s**2 + p**2) / 2


def apply_cleaning_wipe_microtraces(
    material_or_maps: Any,
    coverage: float = 0.14,
    roughness_delta: float = 0.045,
    pattern: str = "circular_cloth",
    *,
    view_angle_deg: Any = 75.0,
    size_m: tuple[float, float] = (0.6, 0.6),
    ior: float = 1.5,
) -> dict[str, Any]:
    """Add cloth arcs or finger smudges to roughness only. Map angles specify a preview."""
    coverage = _check(coverage, "coverage", 0, 0.18)
    delta = _check(roughness_delta, "roughness_delta", 0, 1)
    ior = _check(ior, "ior", 1.0001, 10)
    if pattern not in {"circular_cloth", "finger_smudge"}:
        raise ValueError("Use circular_cloth or finger_smudge")
    span, aspect, frequency = (0.24, 1, 112) if pattern == "circular_cloth" else (0.056, 0.56, 480)
    if _is_maps(material_or_maps):
        maps = _maps(material_or_maps)
        x, y, _, _ = _grid(maps, size_m)
        r = np.hypot((x + 0.007) % span - 0.5 * span, (y % span - 0.5 * span) * aspect)
        phase = r * frequency + 0.18 * np.sin(37 * x + 19 * y)
        score = np.cos(2 * np.pi * phase) + 0.25 * np.sin(74 * x - 23 * y)
        count = round(coverage * score.size)
        mask = np.zeros_like(score)
        if count:
            active = np.argpartition(score.ravel(), -count)[-count:]
            mask.flat[active] = 0.65 + 0.35 * np.clip(score.flat[active] / 1.25, 0, 1)
        weight = grazing_fresnel_weight(view_angle_deg, ior)
        maps["roughness"][:] = np.clip(maps["roughness"] + delta * mask * weight, 0, 1)
        return maps

    g = _Shader(material_or_maps, "cleaning_wipe_microtraces", ["Roughness"])
    m = g.math
    x, y = g.plane((-0.007, 0))

    def centered_square(v, scale):
        a = m("SUBTRACT", m("FLOORED_MODULO", v, span), span / 2)
        return m("POWER", m("ABSOLUTE", m("MULTIPLY", a, scale)), 2)

    radius = m("SQRT", m("ADD", centered_square(x, 1), centered_square(y, aspect)))
    noise = g.noise(18, "Cloth pressure")
    phase = m("ADD", m("MULTIPLY", radius, frequency), m("MULTIPLY", noise, 0.4))
    trace = m("GREATER_THAN", m("COSINE", m("MULTIPLY", phase, math.tau)), math.cos(math.pi * coverage))
    fresnel = g.new("ShaderNodeFresnel", "Grazing reflection")
    g.feed(fresnel.inputs["IOR"], ior)
    lo, hi = float(_fresnel(60, ior)), float(_fresnel(85, ior))
    gate = m("DIVIDE", m("SUBTRACT", fresnel.outputs[0], lo), hi - lo, clamp=True)
    mod = m("MULTIPLY", m("MULTIPLY", trace, gate), m("MULTIPLY", delta, g.mix(noise, 0.65, 1.0)))
    g.feed(g.outputs["Roughness"], m("ADD", g.inputs["Roughness"], mod, clamp=True))
    return g.finish(coverage=coverage, pattern=pattern, roughness_delta=delta)


def apply_skimmed_plaster_and_roller_stipple(
    material_or_maps: Any,
    trowel_wavelength_m: float = 0.62,
    trowel_amp_mm: float = 0.09,
    roller_grain_mm: float = 2.8,
    max_albedo: float = 0.76,
    *,
    size_m: tuple[float, float] = (1.2, 1.2),
) -> dict[str, Any]:
    """Overlay broad skim strokes and 18 micrometre roller stipple on existing normals."""
    wave = _check(trowel_wavelength_m, "trowel_wavelength_m", 1e-5)
    amplitude = _check(trowel_amp_mm, "trowel_amp_mm") / 1000
    grain = _check(roller_grain_mm, "roller_grain_mm", 1e-3) / 1000
    cap = min(0.76, _check(max_albedo, "max_albedo", 0, 1))
    stipple = 0.000018
    if _is_maps(material_or_maps):
        maps = _maps(material_or_maps)
        x, y, dx, dy = _grid(maps, size_m)
        # Analytic derivatives of a band of oblique waves, with a pixel footprint
        # filter to suppress moire on swatches too coarse to resolve the paint.
        h = np.zeros_like(maps["height"])
        nx, ny = np.zeros_like(h), np.zeros_like(h)
        for period, amp, angles in (
            (wave, amplitude, (0.25, 1.45, 2.45)),
            (grain, stipple, (0.1, 0.83, 1.75, 2.37, 3.05)),
        ):
            for i, angle in enumerate(angles):
                k = math.tau * (1 + 0.11 * i) / period
                kx, ky = math.cos(angle) * k, math.sin(angle) * k
                attenuation = math.exp(-0.5 * ((kx * dx / 3) ** 2 + (ky * dy / 3) ** 2))
                scale = amp * attenuation / len(angles)
                phase = x * kx + y * ky + 2.83 * i
                h += scale * np.sin(phase)
                slope = scale * np.cos(phase)
                nx -= slope * kx
                ny -= slope * ky
        _normals(maps, nx, ny)
        maps["height"][:] = np.clip(maps["height"] + h / 0.001, 0, 1)
        np.minimum(maps["albedo"], cap, out=maps["albedo"])
        return maps

    g = _Shader(material_or_maps, "skimmed_plaster_and_roller_stipple", ["Base Color", "Normal"])
    broad = g.noise(1 / wave, "Skim coat", detail=1)
    normal = g.bump(broad, amplitude, g.inputs["Normal"], "Trowel relief")
    grain_noise = g.noise(1 / grain, "Roller stipple")
    g.feed(g.outputs["Normal"], g.bump(grain_noise, stipple, normal, "Paint grain"))
    limit = g.new("ShaderNodeVectorMath", "Diffuse cap")
    limit.operation = "MINIMUM"
    g.feed(limit.inputs[0], g.inputs["Base Color"])
    g.feed(limit.inputs[1], (cap, cap, cap))
    g.feed(g.outputs["Base Color"], limit.outputs[0])
    g.material["max_diffuse_albedo"] = cap
    return g.finish(
        trowel_wavelength_m=wave, trowel_amp_mm=trowel_amp_mm, roller_grain_mm=roller_grain_mm, max_albedo=cap
    )


def _tile_maps(target, size_m, origin_m, pitch, grout, recess, tilt):
    maps = _maps(target)
    x, y, dx, dy = _grid(maps, size_m, origin_m)
    px, py = pitch
    tx, ty = np.floor(x / px), np.floor(y / py)
    u, v = x - tx * px, y - ty * py
    edge_x, edge_y = np.minimum(u, px - u), np.minimum(v, py - v)

    # A subpixel joint still needs a texel on low-resolution previews.
    # A half-open band assigns one sample at the edge instead of two.
    def distance(coord, period, spacing, edge):
        if spacing >= period / 2:
            # A preview below the grid Nyquist rate cannot separate joints.
            return np.full_like(edge, period / 2)
        if spacing >= grout:
            return np.where(coord < spacing, -0.5 * grout, edge - 0.5 * grout)
        return edge - 0.5 * grout

    dist_x, dist_y = distance(u, px, dx, edge_x), distance(v, py, dy, edge_y)
    dist = np.minimum(dist_x, dist_y)
    joint = dist < 0
    bevel = (dist >= 0) & (dist < 0.0005)
    # A deterministic per-cell vector. Its Euclidean magnitude is bounded by
    # tan(max_tilt), even on diagonals. Negative world coordinates are valid.
    angle = math.tau * ((np.sin(12.9898 * tx + 78.233 * ty + 0.91) * 43758.5453) % 1)
    length = tilt * np.sqrt((np.sin(39.41 * tx + 19.213 * ty + 2.45) * 15267.512) % 1)
    sx, sy = length * np.cos(angle), length * np.sin(angle)
    face_x = dist_x <= dist_y
    nx = np.where(bevel & face_x, np.sign(u - px / 2), -sx)
    ny = np.where(bevel & ~face_x, np.sign(v - py / 2), -sy)
    _normals(maps, nx, ny, joint)
    maps["roughness"][joint] = np.maximum(maps["roughness"][joint], 0.86)
    maps["metallic"][joint] = 0
    maps["ao"][joint] *= math.exp(-recess / grout)
    maps["albedo"][joint] *= 0.58
    # Lippage perturbs orientation only. Baking that plane into displacement
    # would put some corners of a 1.2 m module below the grout bed.
    micro = (maps["height"] - 0.5) * min(0.0001, max(0, recess - 0.0005))
    relief = np.where(joint, -recess, micro - np.maximum(0.0005 - dist, 0))
    maps["height"][:] = np.clip(0.5 + relief / max(0.002, recess * 2), 0, 1)
    return maps


def apply_rectified_tile_lay_variance(
    material_or_maps: Any,
    tile_size_mm: tuple[float, float] = (600.0, 1200.0),
    grout_width_mm: float = 2.0,
    grout_recess_mm: float = 0.8,
    max_tilt_deg: float = 0.18,
    *,
    size_m: tuple[float, float] = (2.4, 2.4),
    origin_m: tuple[float, float] = (0.0, 0.0),
) -> dict[str, Any]:
    """Rectified module pitches include the joint. Each edge has a 0.5 mm chamfer."""
    px, py = (_check(v, "tile_size_mm", 1) / 1000 for v in tile_size_mm)
    grout = _check(grout_width_mm, "grout_width_mm", 0.001) / 1000
    recess = _check(grout_recess_mm, "grout_recess_mm") / 1000
    tilt = math.tan(math.radians(_check(max_tilt_deg, "max_tilt_deg", 0, 0.18)))
    if min(px, py) <= grout + 0.001:
        raise ValueError("The joint and chamfers must fit inside the tile module")
    if _is_maps(material_or_maps):
        return _tile_maps(material_or_maps, size_m, origin_m, (px, py), grout, recess, tilt)

    g = _Shader(material_or_maps, "rectified_tile_lay_variance", ["Base Color", "Normal", "Roughness", "Metallic"])
    m = g.math
    xy = g.plane(origin_m)
    cells = g.new("ShaderNodeCombineXYZ", "Tile index")
    offsets, distances = [], []
    for i, (axis, pitch) in enumerate(zip(xy, (px, py))):
        g.feed(cells.inputs[i], m("FLOOR", m("DIVIDE", axis, pitch)))
        offset = m("SUBTRACT", m("FLOORED_MODULO", axis, pitch), pitch * 0.5)
        offsets.append(offset)
        distances.append(m("SUBTRACT", (pitch - grout) * 0.5, m("ABSOLUTE", offset)))
    edge = m("MINIMUM", *distances)
    joint = m("LESS_THAN", edge, 0)
    bevel = m("MINIMUM", m("SUBTRACT", edge, 0.0005), 0)
    hash_node = g.new("ShaderNodeTexWhiteNoise", "Lippage seed")
    g.feed(hash_node.inputs["Vector"], cells.outputs[0])
    theta = m("MULTIPLY", hash_node.outputs["Value"], math.tau)
    dx = m("MULTIPLY", offsets[0], m("COSINE", theta))
    dy = m("MULTIPLY", offsets[1], m("SINE", theta))
    plane = m("MULTIPLY", m("ADD", dx, dy), tilt)
    tilt_normal = g.bump(plane, 1, g.inputs["Normal"], "Tile orientation")
    g.feed(tilt_normal.node.inputs["Strength"], m("SUBTRACT", 1, joint))
    relief = g.mix(joint, bevel, -recess)
    g.feed(g.outputs["Normal"], g.bump(relief, 1, tilt_normal, "Tile chamfer and recess"))
    g.feed(g.outputs["Roughness"], g.mix(joint, g.inputs["Roughness"], m("MAXIMUM", g.inputs["Roughness"], 0.86)))
    g.feed(g.outputs["Metallic"], g.mix(joint, g.inputs["Metallic"], 0))
    # Approximate occlusion across a recessed strip by its depth/width ratio.
    cement = 0.38 * math.exp(-recess / grout)
    g.feed(g.outputs["Base Color"], g.mix(joint, g.inputs["Base Color"], (cement, cement, cement, 1), color=True))
    return g.finish(
        tile_size_mm=tile_size_mm,
        max_tilt_deg=max_tilt_deg,
        grout_recess_mm=grout_recess_mm,
        grout_width_mm=grout_width_mm,
        chamfer_mm=0.5,
    )


def apply_hpl_phenolic_seam_and_edge_wear(
    material_or_maps: Any,
    core_line_mm: float = 0.75,
    edge_wear: float = 0.08,
    *,
    radius_mm: float | None = None,
    post_formed: bool = False,
    panel_size_mm: tuple[float, float] = (600.0, 900.0),
    handle_uv: tuple[float, float] = (0.89, 0.55),
    origin_m: tuple[float, float] = (0.0, 0.0),
) -> dict[str, Any]:
    """Kraft edge line and localized handle polish. Handle coordinates are panel fractions."""
    core = _check(core_line_mm, "core_line_mm", 0.0, 0.8) / 1000
    wear = _check(edge_wear, "edge_wear", 0, 1)
    width, height = (_check(v, "panel_size_mm", 2) / 1000 for v in panel_size_mm)
    hx, hy = (_check(v, "handle_uv", 0, 1) for v in handle_uv)
    seamless = post_formed or (radius_mm is not None and _check(radius_mm, "radius_mm") >= 65)
    core = 0 if seamless else core
    if _is_maps(material_or_maps):
        maps = _maps(material_or_maps)
        x, y, dx, dy = _grid(maps, (width, height), origin_m)
        u, v = x % width, y % height
        # Pixel-area integration keeps sub-millimetre seams visible without
        # broadening them to full dark pixels on a low-resolution swatch.
        ax = np.clip((core - np.minimum(u, width - u)) / dx + 0.5, 0, 1)
        ay = np.clip((core - np.minimum(v, height - v)) / dy + 0.5, 0, 1)
        seam = 1 - (1 - ax) * (1 - ay) if core else np.zeros_like(maps["roughness"])
        polish = np.exp(-0.5 * (((u - hx * width) / 0.038) ** 2 + ((v - hy * height) / 0.082) ** 2))
        kraft = np.array((0.115, 0.068, 0.045), dtype=np.float32)
        maps["albedo"][:] += (kraft - maps["albedo"]) * seam[..., None]
        r = maps["roughness"]
        r[:] = np.clip((r - wear * polish) * (1 - seam) + 0.63 * seam, 0, 1)
        return maps

    g = _Shader(material_or_maps, "hpl_phenolic_seam_and_edge_wear", ["Base Color", "Roughness"])
    m = g.math
    dists, handle = [], []
    for axis, period, frac, sigma in zip(g.plane(origin_m), (width, height), (hx, hy), (0.038, 0.082)):
        u = m("FLOORED_MODULO", axis, period)
        dists.append(m("MINIMUM", u, m("SUBTRACT", period, u)))
        d = m("DIVIDE", m("SUBTRACT", u, frac * period), sigma)
        handle.append(m("MULTIPLY", d, d))
    seam = m("LESS_THAN", m("MINIMUM", *dists), core)
    polish = m("EXPONENT", m("MULTIPLY", -0.5, m("ADD", *handle)))
    rough = m("SUBTRACT", g.inputs["Roughness"], m("MULTIPLY", polish, wear), clamp=True)
    g.feed(g.outputs["Roughness"], g.mix(seam, rough, 0.63))
    g.feed(g.outputs["Base Color"], g.mix(seam, g.inputs["Base Color"], (0.0125, 0.0058, 0.0035, 1), color=True))
    return g.finish(core_line_mm=core * 1000, seamless=bool(seamless), edge_wear=wear)
