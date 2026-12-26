"""Construction sections swept along measured paths, with optional Blender output.

Coordinates and elevations are SI metres, with positive section offsets to the
left of the directed path. Profiles, clearances and CAD coordinates are mm.
A repeated first point closes a perimeter. Mesh construction uses no operators,
context selections or boolean modifiers. The same sections feed both CAD writers.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any

Point = tuple[float, float]
Vertex = tuple[float, float, float]
Face = tuple[int, ...]
# Keep mating skins separate even after conversion to Blender float32 coordinates.
_CLEAR = 0.15


def _finite(*values):
    if not all(math.isfinite(v) for v in values):
        raise ValueError("All coordinates and dimensions must be finite")


def _positive(*values):
    _finite(*values)
    if min(values) <= 0:
        raise ValueError("Construction dimensions must be positive")


def _rect(left, bottom, right, top):
    _positive(right - left, top - bottom)
    return [(left, bottom), (right, bottom), (right, top), (left, top)]


def _area2(points):
    return sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(points, points[1:] + points[:1]))


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _bounds(vertices):
    axes = list(zip(*vertices))
    return tuple(map(min, axes)), tuple(map(max, axes))


@dataclass
class JunctionPart:
    """A closed swept solid with its fabrication section and SI mesh."""

    role: str
    finish: str
    profile_mm: list[Point]
    vertices: list[Vertex]
    faces: list[Face]
    closed_path: bool = False

    @property
    def bounds(self):
        return _bounds(self.vertices)

    def volume_m3(self):
        """Check directed edge pairing and face areas, then integrate signed volume."""
        edges = Counter()
        volume6 = 0.0
        origin = self.vertices[0]
        for face in self.faces:
            for i, j in zip(face, face[1:] + face[:1]):
                if i == j or math.dist(self.vertices[i], self.vertices[j]) < 1e-8:
                    raise ValueError(f"Zero-length edge in {self.role}")
                edges[i, j] += 1
            a = _sub(self.vertices[face[0]], origin)
            area = [0.0] * 3
            for i, j in pairwise(face[1:]):
                normal = _cross(
                    _sub(self.vertices[i], self.vertices[face[0]]), _sub(self.vertices[j], self.vertices[face[0]])
                )
                for k in range(3):
                    area[k] += normal[k]
            if math.hypot(*area) < 1e-14:
                raise ValueError(f"Zero-area face in {self.role}")
            volume6 += _dot(a, area)
        if volume6 <= 0 or any(count != 1 or edges[j, i] != 1 for (i, j), count in edges.items()):
            raise ValueError(f"Non-manifold or inverted {self.role}")
        return volume6 / 6

    def to_dict(self):
        return {
            "finish": self.finish,
            "profile_mm": self.profile_mm,
            "volume_m3": self.volume_m3(),
            **_part_bounds(self.role, self.vertices, len(self.profile_mm), self.closed_path),
        }


def _part_bounds(role, vertices, size, closed):
    lo, hi = _bounds(vertices)
    result = {"role": role, "min_xyz": lo, "max_xyz": hi}
    if role in {"jolly_tile", "flush_tile", "top_grout_seal", "reveal_back"}:
        # A single AABB of a bent skirting includes the whole room interior.
        # Each pair of consecutive miter sections bounds one occupied run.
        rings = [vertices[i : i + size] for i in range(0, len(vertices), size)]
        if closed and role != "jolly_tile":
            rings.append(rings[0])
        step = 2 if role == "jolly_tile" else 1
        boxes = []
        for i in range(0, len(rings) - 1, step):
            low, high = _bounds(rings[i] + rings[i + 1])
            boxes.append({"min_xyz": low, "max_xyz": high})
        result["run_bounds"] = boxes
    return result


@dataclass
class Junction:
    """A measured detail. Objects are empty outside Blender or with create_blender=False."""

    kind: str
    measurements: dict[str, Any]
    parts: list[JunctionPart] = field(default_factory=list)
    objects: list[Any] = field(default_factory=list, repr=False)

    def to_dict(self):
        """Recompute critical dimensions from the pure Python mesh before gating."""
        record = {"kind": self.kind, **self.measurements, "parts": [p.to_dict() for p in self.parts]}
        _measure_sections(record, {p.role: p.vertices for p in self.parts}, self.parts[0].closed_path, precision=9)
        return record

    def finish(self, create_blender, scene):
        for p in self.parts:
            p.volume_m3()
        if create_blender is False:
            return self
        try:
            import bpy
        except ImportError:
            if create_blender or scene is not None:
                raise RuntimeError("Blender Python (bpy) is required to link scene objects") from None
            return self
        scene = scene or bpy.context.scene
        collection = bpy.data.collections.new("ArchLux " + self.kind)
        scene.collection.children.link(collection)
        collection["archlux_kind"] = self.kind
        collection["archlux_measurements"] = json.dumps(self.measurements, allow_nan=False)
        for part in self.parts:
            anchor = part.vertices[0]
            mesh = bpy.data.meshes.new(part.role)
            mesh.from_pydata([_sub(v, anchor) for v in part.vertices], [], part.faces)
            mesh.update()
            mesh.materials.append(_finish_material(bpy, part.finish))
            obj = bpy.data.objects.new("ArchLux " + part.role, mesh)
            obj.location = anchor
            obj["archlux_role"] = part.role
            obj["archlux_ring_size"] = len(part.profile_mm)
            obj["archlux_vertex_count"] = len(part.vertices)
            obj["archlux_closed"] = part.closed_path
            collection.objects.link(obj)
            self.objects.append(obj)
        bpy.context.view_layer.update()
        return self


def _finish_material(bpy, finish):
    name = "ArchLux Detail " + finish
    mat = bpy.data.materials.get(name)
    if mat is not None:
        return mat
    colors = {
        "black": (0.012, 0.014, 0.016),
        "gypsum": (0.75, 0.74, 0.71),
        "metal": (0.42, 0.44, 0.48),
        "plywood": (0.52, 0.33, 0.17),
        "laminate": (0.39, 0.24, 0.14),
        "tile": (0.51, 0.49, 0.45),
        "cement": (0.28, 0.27, 0.25),
        "seal": (0.35, 0.33, 0.31),
        "led": (0.75, 0.64, 0.47),
    }
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None:
        mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    mat.diffuse_color = (*colors[finish], 1.0)
    bsdf.inputs["Base Color"].default_value = mat.diffuse_color
    bsdf.inputs["Roughness"].default_value = {"metal": 0.27, "tile": 0.35, "laminate": 0.46}.get(finish, 0.86)
    if finish == "metal":
        bsdf.inputs["Metallic"].default_value = 1
    if finish == "led":
        temperature = mat.node_tree.nodes.new("ShaderNodeBlackbody")
        temperature.inputs["Temperature"].default_value = 3000
        mat.node_tree.links.new(temperature.outputs[0], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 8.0
        mat["kelvin"] = 3000
        mat["role"] = "cove"
    return mat


def _intersect(a, b):
    """Separating axis test for two convex plan quadrilaterals."""
    for poly in (a, b):
        for p, q in zip(poly, poly[1:] + poly[:1]):
            normal = (q[1] - p[1], p[0] - q[0])
            ap, bp = [[_dot(v, normal) for v in pts] for pts in (a, b)]
            if max(ap) < min(bp) - 1e-12 or max(bp) < min(ap) - 1e-12:
                return False
    return True


class _Path:
    """Parallel offsets meet on the angle bisector at each miter."""

    def __init__(self, points, z):
        self.points = [(float(p[0]), float(p[1])) for p in points]
        self.z = float(z)
        _finite(self.z, *(x for p in self.points for x in p))
        if len(self.points) < 2:
            raise ValueError("A path requires two or more vertices")
        self.closed = self.points[0] == self.points[-1]
        self.segments = len(self.points) - 1
        self._validated_band = None
        self.tangents = []
        normals = []
        for a, b in pairwise(self.points):
            length = math.dist(a, b)
            if length < 1e-6:
                raise ValueError("Remove repeated or zero-length path segments")
            tx, ty = ((v - u) / length for u, v in zip(a, b))
            self.tangents.append((tx, ty))
            normals.append((-ty, tx))
        self.frames = []
        for i in range(len(self.points)):
            a = normals[i - 1] if self.closed or i else normals[0]
            b = normals[i % self.segments] if self.closed or i < self.segments else normals[-1]
            divisor = 1 + _dot(a, b)
            if divisor < 1e-6:
                raise ValueError("A reversing path has no finite miter")
            self.frames.append(tuple((u + v) / divisor for u, v in zip(a, b)))

    def point(self, i, d, h=0):
        x, y = self.points[i]
        nx, ny = self.frames[i]
        return x + nx * d / 1000, y + ny * d / 1000, self.z + h / 1000

    def validate(self, low, high):
        """Reject return legs that invert a section or overlap a non-adjacent run."""
        if self._validated_band is not None:
            a, b = self._validated_band
            if a <= low and high <= b:
                return
        strips = []
        for i, tangent in enumerate(self.tangents):
            strip = [self.point(i, low), self.point(i + 1, low), self.point(i + 1, high), self.point(i, high)]
            for a, b in ((strip[0], strip[1]), (strip[3], strip[2])):
                if _dot(_sub(b, a), tangent) <= 2 * _CLEAR / 1000:
                    raise ValueError("Insufficient length for mitered section")
            lo, hi = _bounds(strip)
            for j, (other_min, other_max, other) in enumerate(strips):
                if j == i - 1 or (self.closed and i == self.segments - 1 and j == 0):
                    continue
                if lo[0] > other_max[0] or lo[1] > other_max[1] or hi[0] < other_min[0] or hi[1] < other_min[1]:
                    continue
                if _intersect(strip, other):
                    raise ValueError("Junction path crosses itself or has insufficient clearance")
            strips.append((lo, hi, strip))
        self._validated_band = low, high

    def sweep(self, role, finish, profile, *, cut_miters=False):
        profile = list(profile)
        if _area2(profile) < 0:
            profile.reverse()
        if abs(_area2(profile)) < 1e-8:
            raise ValueError("Section must have positive area")
        self.validate(min(p[0] for p in profile), max(p[0] for p in profile))
        size = len(profile)
        vertices, faces = [], []

        def ring(i, shift=(0, 0)):
            base = len(vertices)
            for d, h in profile:
                x, y, z = self.point(i, d, h)
                vertices.append((x + shift[0], y + shift[1], z))
            return tuple(range(base, base + size))

        def connect(a, b):
            for j in range(size):
                k = (j + 1) % size
                faces.append((a[j], a[k], b[k], b[j]))

        if cut_miters:
            # Independent closed tile ends. Each end steps back from the common
            # bisector, leaving a minute grout joint without coincident caps.
            for i, tangent in enumerate(self.tangents):
                gap = tuple(v * _CLEAR / 1000 for v in tangent)
                a = ring(i, gap if self.closed or i else (0, 0))
                b = ring(i + 1, tuple(-v for v in gap) if self.closed or i + 1 < self.segments else (0, 0))
                faces.extend([a[::-1], b])
                connect(a, b)
        else:
            first = last = ring(0)
            for i in range(1, self.segments + 1):
                current = first if self.closed and i == self.segments else ring(i)
                connect(last, current)
                last = current
            if not self.closed:
                faces.extend([first[::-1], last])
        return JunctionPart(role, finish, profile, vertices, faces, self.closed)


def _assembly(kind, path, profiles, measurements, create_blender, scene):
    junction = Junction(kind, measurements)
    offsets = [p[0] for _, _, profile in profiles for p in profile]
    path.validate(min(offsets), max(offsets))
    for role, finish, profile in profiles:
        junction.parts.append(path.sweep(role, finish, profile, cut_miters=role == "jolly_tile"))
    return junction.finish(create_blender, scene)


def build_gypsum_shadow_gap(
    wall_polyline, ceiling_z, gap_width_mm=12.0, gap_depth_mm=15.0, *, create_blender=None, scene=None
) -> Junction:
    """Black folded channel and recessed return beside a 12.5 mm gypsum board."""
    _positive(gap_width_mm, gap_depth_mm)
    t = 1.2
    a = _CLEAR
    b = a + t
    c = b + gap_width_mm
    d = c + t
    h = gap_depth_mm
    channel = [(a, 0), (b, 0), (b, h), (c, h), (c, 0), (d + 5, 0), (d + 5, t), (d, t), (d, h + t), (a, h + t)]
    profiles = [
        ("shadow_channel", "black", channel),
        ("ceiling_board", "gypsum", _rect(d + 5 + _CLEAR, 0, d + 115, 12.5)),
    ]
    return _assembly(
        "gypsum_shadow_gap",
        _Path(wall_polyline, ceiling_z),
        profiles,
        {"gap_width_mm": gap_width_mm, "gap_depth_mm": gap_depth_mm, "ceiling_z": ceiling_z},
        create_blender,
        scene,
    )


def build_anti_darkband_cove(
    path_polyline,
    low_z,
    high_z,
    shelf_proj_mm=120.0,
    lip_upstand_mm=22.0,
    led_setback_mm=75.0,
    *,
    create_blender=None,
    scene=None,
) -> Junction:
    """Model an upstand and verify the line of sight to the far edge of the upper wash."""
    p, lip, setback = shelf_proj_mm, lip_upstand_mm, led_setback_mm
    rise = (high_z - low_z) * 1000
    _positive(p, lip, setback, rise)
    x = p - setback
    t = 12.5
    led_top = t + 10
    wash_end = p + 200
    if x <= 10 + _CLEAR or setback <= 10 + t + _CLEAR or rise <= t + max(lip, 10) + _CLEAR:
        raise ValueError("LED channel, lip and shelf require separate clearances")
    clearance = led_top + (rise - led_top) * (p - t - x) / (wash_end - x) - (t + lip)
    if clearance <= 0:
        raise ValueError("Upstand blocks the LED sightline to the upper ceiling")
    profiles = [
        ("cove_shelf", "gypsum", _rect(_CLEAR, 0, p, t)),
        ("upstand", "gypsum", _rect(p - t, t + _CLEAR, p, t + lip)),
        ("led_channel", "metal", _rect(x - 10, t + _CLEAR, x + 10, t + 8)),
        ("led_strip", "led", _rect(x - 8, t + 8 + _CLEAR, x + 8, led_top)),
        ("upper_ceiling", "gypsum", _rect(_CLEAR, rise, wash_end, rise + t)),
    ]
    return _assembly(
        "anti_darkband_cove",
        _Path(path_polyline, low_z),
        profiles,
        {
            "low_z": low_z,
            "high_z": high_z,
            "shelf_proj_mm": p,
            "lip_upstand_mm": lip,
            "led_setback_mm": setback,
            "led_kelvin": 3000,
            "lip_downstand_mm": 0,
            "wash_clearance_mm": clearance,
        },
        create_blender,
        scene,
    )


def build_curtain_pelmet_pocket(
    window_span, ceiling_z, width_mm=200.0, depth_mm=160.0, *, create_blender=None, scene=None
) -> Junction:
    """Double S-fold pocket with two slotted aluminium tracks below a plywood backer."""
    w, h, t = width_mm, depth_mm, 12.5
    _positive(w, h)
    if w < 70 or h < 36:
        raise ValueError("Pocket cannot accommodate backing and two tracks")
    if isinstance(window_span, (int, float)):
        _positive(window_span)
        window_span = [(0, 0), (window_span, 0)]
    profiles = [
        ("pelmet_backing", "plywood", _rect(_CLEAR, h, w - _CLEAR, h + 18)),
        ("pelmet_return", "gypsum", _rect(w, 0, w + t, h + 18)),
        ("pelmet_ceiling", "gypsum", _rect(w + t + _CLEAR, 0, w + 65, t)),
    ]
    for i, x in enumerate((w * 0.28, w * 0.72), 1):
        track = [
            (x + u, h - _CLEAR + v)
            for u, v in (
                (-12, 0),
                (12, 0),
                (12, -15),
                (3, -15),
                (3, -13),
                (10, -13),
                (10, -2),
                (-10, -2),
                (-10, -13),
                (-3, -13),
                (-3, -15),
                (-12, -15),
            )
        ]
        profiles.append((f"curtain_track_{i}", "metal", track))
    return _assembly(
        "curtain_pelmet_pocket",
        _Path(window_span, ceiling_z),
        profiles,
        {"width_mm": w, "depth_mm": h, "ceiling_z": ceiling_z, "backing_mm": 18},
        create_blender,
        scene,
    )


def _span(origin, left, right):
    x, y, z = origin
    _positive(right - left)
    return _Path([(x + left / 1000, y), (x + right / 1000, y)], z)


def build_cabinet_with_service_void_and_scribes(
    origin=(0.0, 0.0, 0.0),
    width_mm=1200.0,
    depth_mm=600.0,
    height_mm=2400.0,
    *,
    rear_void_mm=35.0,
    scribe_mm=18.0,
    top_gap_mm=10.0,
    door_reveal_mm=1.8,
    door_count=2,
    toe_height_mm=60.0,
    toe_recess_mm=45.0,
    skirting_height_mm=90.0,
    skirting_thickness_mm=11.0,
    outlets_behind=True,
    create_blender=None,
    scene=None,
) -> Junction:
    """Build in +X along the wall and +Y toward the room. Height includes the top shadow."""
    w, d, h = width_mm, depth_mm, height_mm
    t, e = 18.0, _CLEAR
    _positive(w, d, h, rear_void_mm, scribe_mm, top_gap_mm, door_reveal_mm, toe_height_mm, toe_recess_mm)
    _finite(skirting_height_mm, skirting_thickness_mm)
    if min(skirting_height_mm, skirting_thickness_mm) < 0 or not isinstance(door_count, int) or door_count < 1:
        raise ValueError("Check door count and skirting dimensions")
    notch_d, notch_h = skirting_thickness_mm + 1, skirting_height_mm + 2
    top = h - top_gap_mm
    inner = d - t - e
    back = rear_void_mm + 9
    if (
        rear_void_mm < notch_d
        or inner <= back + 2 * t
        or d - toe_recess_mm - t <= back
        or top <= max(notch_h, toe_height_mm + 2 * t)
        or top_gap_mm <= 2 * e
    ):
        raise ValueError("Service void, notch, packer and carcass must fit inside the cabinet")
    left, right = scribe_mm + e, w - t - e
    door_w = (w - t - scribe_mm - (door_count + 1) * door_reveal_mm) / door_count
    if door_w <= t or right - left <= 2 * (t + e):
        raise ValueError("Not enough width for doors and side panels")
    data = {
        "origin": origin,
        "width_mm": w,
        "depth_mm": d,
        "height_mm": h,
        "rear_void_mm": rear_void_mm,
        "top_gap_mm": top_gap_mm,
        "scribe_mm": scribe_mm,
        "door_reveal_mm": door_reveal_mm,
        "toe_height_mm": toe_height_mm,
        "toe_recess_mm": toe_recess_mm,
        "door_count": door_count,
        "notch_depth_mm": notch_d,
        "notch_height_mm": notch_h,
        "skirting_height_mm": skirting_height_mm,
        "skirting_thickness_mm": skirting_thickness_mm,
        "outlets_behind": outlets_behind,
    }
    j = Junction("cabinet", data)

    def add(role, finish, x0, x1, profile):
        j.parts.append(_span(origin, x0, x1).sweep(role, finish, profile))

    # Concave, full-depth gable. The rear step clears existing skirting without
    # severing the top from the foot of the panel.
    add(
        "end_gable",
        "laminate",
        w - t,
        w,
        [(notch_d, 0), (d, 0), (d, top), (e, top), (e, notch_h), (notch_d, notch_h)],
    )
    add("scribe", "laminate", 0, scribe_mm, _rect(inner, 0, d, top))
    add("cabinet_back", "plywood", left, right, _rect(rear_void_mm, toe_height_mm, back, top))
    add("side_panel", "plywood", left, left + t, _rect(back + e, toe_height_mm, inner, top))
    add("bottom_panel", "plywood", left + t + e, right, _rect(back + e, toe_height_mm, inner, toe_height_mm + t))
    add("top_panel", "plywood", left + t + e, right, _rect(back + e, top - t, inner, top))
    add("toe_kick", "laminate", left, right, _rect(d - toe_recess_mm - t, 0, d - toe_recess_mm, toe_height_mm - e))
    add("shadow_packer", "black", left, right, _rect(inner - 30, top + e, inner - 12, h - e))
    for i in range(door_count):
        x = scribe_mm + door_reveal_mm + i * (door_w + door_reveal_mm)
        add(f"door_{i + 1}", "laminate", x, x + door_w, _rect(d - t, toe_height_mm, d, top))
    return j.finish(create_blender, scene)


def build_wet_area_drop_curb(
    opening_line,
    dry_z=0.0,
    drop_mm=35.0,
    chamfer_mm=8.0,
    fall_slope=0.0125,
    *,
    run_mm=1000.0,
    create_blender=None,
    scene=None,
) -> Junction:
    """Dry finish, chamfered threshold, sloping wet screed and a recessed drain."""
    drop, c, run = drop_mm, chamfer_mm, run_mm
    _positive(drop, c, fall_slope, run)
    if not 25 <= drop <= 50 or c >= min(drop, 80):
        raise ValueError("Require a 25–50 mm drop and a smaller chamfer")
    z = -drop - run * fall_slope
    end = run + _CLEAR
    profiles = [
        ("dry_finish", "tile", _rect(-180, -20, -80 - _CLEAR, 0)),
        ("drop_curb", "tile", [(-80, -drop - 40), (0, -drop - 40), (0, -c), (-c, 0), (-80, 0)]),
        ("wet_screed", "cement", [(_CLEAR, z - 40), (end, z - 40), (end, z), (_CLEAR, -drop)]),
        (
            "drain_channel",
            "metal",
            [
                (end + x + _CLEAR, z + y)
                for x, y in ((0, -30), (36, -30), (36, 0), (33, 0), (33, -27), (3, -27), (3, 0), (0, 0))
            ],
        ),
    ]
    return _assembly(
        "wet_area_drop_curb",
        _Path(opening_line, dry_z),
        profiles,
        {
            "dry_z": dry_z,
            "wet_z": dry_z - drop / 1000,
            "drop_mm": drop,
            "chamfer_mm": c,
            "fall_slope": fall_slope,
            "run_mm": run,
            "drain_z": dry_z + z / 1000,
        },
        create_blender,
        scene,
    )


def build_wall_skirting_junction(
    wall_polyline,
    mode="tile_jolly_miter",
    height_mm=90.0,
    thickness_mm=11.0,
    reveal_mm=10.0,
    *,
    floor_z=0.0,
    create_blender=None,
    scene=None,
) -> Junction:
    """Project a mitered tile into the room or inset a flush strip behind the plaster line."""
    h, t, r = height_mm, thickness_mm, reveal_mm
    _positive(h, t, r)
    if mode == "tile_jolly_miter":
        if min(t, h) <= 1.5:
            raise ValueError("Tile must accommodate a 1 mm bevel")
        profiles = [
            ("jolly_tile", "tile", [(_CLEAR, 0), (t, 0), (t, h - 1), (t - 1, h), (_CLEAR, h)]),
            ("top_grout_seal", "seal", [(_CLEAR, h + _CLEAR), (t - 1, h + _CLEAR), (_CLEAR, h + 1.5)]),
        ]
    elif mode == "flush_plaster_reveal":
        profiles = [
            ("flush_tile", "tile", _rect(-t, 0, 0, h)),
            ("reveal_back", "black", _rect(-r - 1, h + _CLEAR, -r, h + r - _CLEAR)),
            ("flush_plaster", "gypsum", _rect(-t, h + r, 0, h + r + 60)),
        ]
    else:
        raise ValueError("Use tile_jolly_miter or flush_plaster_reveal")
    return _assembly(
        "wall_skirting",
        _Path(wall_polyline, floor_z),
        profiles,
        {"mode": mode, "height_mm": h, "thickness_mm": t, "reveal_mm": r if mode == "flush_plaster_reveal" else 0},
        create_blender,
        scene,
    )


def build_concrete_stove_plinth_and_drip_edge(
    origin=(0.0, 0.0, 0.0),
    width_mm=1200.0,
    depth_mm=600.0,
    height_mm=900.0,
    *,
    plinth_height_mm=85.0,
    overhang_mm=30.0,
    create_blender=None,
    scene=None,
) -> Junction:
    """Cast base and tiled worktop with an open, longitudinal 4 x 4 mm underside kerf."""
    w, d, h, p = width_mm, depth_mm, height_mm, plinth_height_mm
    _positive(w, d, h, p, overhang_mm)
    if w <= 150 or d <= 60 or h < p + 80 or p <= 11 or overhang_mm <= 8:
        raise ValueError("Plinth, supports and drip edge need more clearance")
    e = _CLEAR
    j = Junction(
        "stove_plinth",
        {"plinth_height_mm": p, "overhang_mm": overhang_mm, "groove_width_mm": 4, "groove_depth_mm": 4},
    )
    span = _span(origin, 0, w)
    j.parts.append(span.sweep("cast_plinth", "cement", _rect(0, 0, d - 10 - e, p - 10 - e)))
    j.parts.append(span.sweep("plinth_face", "tile", _rect(d - 10, 0, d, p - 10 - e)))
    j.parts.append(span.sweep("plinth_cap", "tile", _rect(0, p - 10, d, p)))
    soffit = h - 60
    for role, x in (("left_pier", 0), ("right_pier", w - 75)):
        j.parts.append(_span(origin, x, x + 75).sweep(role, "cement", _rect(0, p + e, d, soffit - e)))
    nose = d + overhang_mm
    g = d + overhang_mm / 2 - 2
    slab = [
        (0, soffit),
        (g, soffit),
        (g, soffit + 4),
        (g + 4, soffit + 4),
        (g + 4, soffit),
        (nose, soffit),
        (nose, h - 10 - e),
        (0, h - 10 - e),
    ]
    j.parts.append(span.sweep("counter_drip_edge", "cement", slab))
    j.parts.append(span.sweep("counter_tile", "tile", _rect(0, h - 10, nose, h)))
    return j.finish(create_blender, scene)


def standard_junctions() -> list[Junction]:
    """Six sheet details (both skirting options) and a companion stove plinth."""
    path = [(0, 0), (1, 0)]
    return [
        build_gypsum_shadow_gap(path, 2.7, create_blender=False),
        build_anti_darkband_cove(path, 2.55, 2.73, create_blender=False),
        build_curtain_pelmet_pocket(path, 2.7, create_blender=False),
        build_cabinet_with_service_void_and_scribes(create_blender=False),
        build_wet_area_drop_curb(path, create_blender=False),
        build_wall_skirting_junction([(0, 0), (1, 0), (1, -1)], create_blender=False),
        build_wall_skirting_junction(path, "flush_plaster_reveal", create_blender=False),
        build_concrete_stove_plinth_and_drip_edge(create_blender=False),
    ]


def _sample_sections(vertices, size, closed, index=0):
    """Sample both ends in each local segment frame, including the closing run."""
    stops = list(range(0, len(vertices), size))
    if closed:
        stops.append(0)
    for start, end in pairwise(stops):
        tangent = _sub(vertices[end + index], vertices[start + index])
        length = math.hypot(*tangent[:2])
        if length < 1e-8:
            raise ValueError("Zero-length measured run")
        normal = (-tangent[1] / length, tangent[0] / length, 0)
        yield start // size, normal
        yield end // size, normal


def _measure_sections(record, vertices, closed, *, precision=3):
    """Re-measure edited assemblies. Keep the two clearances of a notched gable separate."""
    parts = {p["role"]: p for p in record["parts"]}

    def low(role, axis):
        return parts[role]["min_xyz"][axis]

    def high(role, axis):
        return parts[role]["max_xyz"][axis]

    def mm(value):
        # Blender float32 meshes need micrometre rounding at room scale.
        return round(value * 1000, precision)

    kind = record["kind"]
    if kind == "cabinet":
        wall = low("end_gable", 1) - _CLEAR / 1000
        base = low("end_gable", 2)
        gable = vertices["end_gable"]
        rear = min(v[1] for v in gable if abs(v[2] - base) < 1e-6)
        sill = min(v[2] for v in gable if abs(v[1] - low("end_gable", 1)) < 1e-6)
        doors = sorted((k for k in parts if k.startswith("door_")), key=lambda k: low(k, 0))
        if len(doors) != record["door_count"]:
            raise ValueError("Missing cabinet door")
        top = max(high(k, 2) for k in parts if k != "shadow_packer")
        record.update(
            rear_void_mm=mm(low("cabinet_back", 1) - wall),
            top_gap_mm=record["height_mm"] - mm(top - base),
            notch_depth_mm=mm(rear - wall),
            notch_height_mm=mm(sill - base),
        )
        if len(doors) > 1:
            record["door_reveal_mm"] = min(mm(low(b, 0) - high(a, 0)) for a, b in pairwise(doors))
    elif kind == "anti_darkband_cove":
        shelf, lip = vertices["cove_shelf"], vertices["upstand"]
        led, upper = vertices["led_strip"], vertices["upper_ceiling"]
        clearance, setbacks, drops, heights = [], [], [], []
        for i, normal in _sample_sections(shelf, 4, closed, 1):
            n = 4 * i
            center = tuple((a + b) / 2 for a, b in zip(led[n + 2], led[n + 3]))
            near = _dot(_sub(lip[n + 3], center), normal)
            far = _dot(_sub(upper[n + 1], center), normal)
            if far <= 0 or near <= 0:
                raise ValueError("Reversed LED sightline")
            sight_z = center[2] + (upper[n + 1][2] - center[2]) * near / far
            clearance.append(mm(sight_z - lip[n + 3][2]))
            setbacks.append(mm(_dot(_sub(lip[n + 1], center), normal)))
            drops.append(mm(shelf[n][2] - min(lip[n][2], lip[n + 1][2])))
            heights.append(mm(lip[n + 3][2] - shelf[n + 2][2]))
        record.update(
            lip_downstand_mm=max(0, max(drops)),
            lip_upstand_mm=min(heights),
            led_setback_mm=min(setbacks),
            wash_clearance_mm=min(clearance),
        )
    elif kind == "gypsum_shadow_gap":
        v, board = vertices["shadow_channel"], vertices["ceiling_board"]
        widths, depths, clearances = [], [], []
        for i, normal in _sample_sections(v, 10, closed, 1):
            n = i * 10
            widths.append(mm(_dot(_sub(v[n + 4], v[n + 1]), normal)))
            depths.append(mm(min(v[n + 2][2] - v[n + 1][2], v[n + 3][2] - v[n + 4][2])))
            clearances.append(mm(_dot(_sub(board[i * 4], v[n + 5]), normal)))
        record.update(gap_width_mm=min(widths), gap_depth_mm=min(depths), board_clearance_mm=min(clearances))
    elif kind == "wet_area_drop_curb":
        v, dry = vertices["wet_screed"], vertices["dry_finish"]
        readings = []
        for i, normal in _sample_sections(v, 4, closed, 3):
            n = 4 * i
            z = dry[n + 2][2]
            run = mm(_dot(_sub(v[n + 2], v[n + 3]), normal))
            drop, fall = mm(z - v[n + 3][2]), mm(v[n + 3][2] - v[n + 2][2])
            readings.append(
                {
                    "dry_z": z,
                    "wet_z": z - drop / 1000,
                    "drain_z": z - (drop + fall) / 1000,
                    "drop_mm": drop,
                    "run_mm": run,
                    "fall_slope": fall / run if run > 0 else 0,
                }
            )
        record.update(min(readings, key=lambda r: r["drop_mm"]))
        record["fall_slope"] = min(r["fall_slope"] for r in readings)
        record["sections"] = readings
    elif kind == "stove_plinth":
        v = vertices["counter_drip_edge"]
        record.update(
            plinth_height_mm=mm(high("plinth_cap", 2) - low("cast_plinth", 2)),
            groove_width_mm=mm(math.dist(v[2], v[3])),
            groove_depth_mm=mm(v[2][2] - v[1][2]),
        )


def capture_junction_receipt(scene) -> dict[str, Any]:
    """Measure evaluated Blender meshes, including external tagged skirtings and outlets."""
    import bpy

    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    records, objects, grouped = [], [], set()

    def world_vertices(obj):
        evaluated = obj.evaluated_get(depsgraph)
        matrix = evaluated.matrix_world
        return [tuple(matrix @ v.co) for v in evaluated.data.vertices]

    for collection in scene.collection.children_recursive:
        if not collection.get("archlux_kind"):
            continue
        record = {
            "kind": collection["archlux_kind"],
            "name": collection.name,
            **json.loads(collection["archlux_measurements"]),
            "parts": [],
        }
        vertices = {}
        closed = False
        for obj in collection.objects:
            role = obj.get("archlux_role")
            if obj.type != "MESH" or not role:
                continue
            grouped.add(obj.name)
            vertices[role] = world_vertices(obj)
            closed = bool(obj.get("archlux_closed", False))
            if len(vertices[role]) != obj.get("archlux_vertex_count") or not vertices[role]:
                record["geometry_error"] = f"Section topology changed on {role}"
                continue
            record["parts"].append(_part_bounds(role, vertices[role], obj["archlux_ring_size"], closed))
        try:
            if "geometry_error" not in record:
                _measure_sections(record, vertices, closed)
        except (KeyError, IndexError, ValueError) as exc:
            record["geometry_error"] = f"Missing or changed junction geometry: {exc}"
        records.append(record)

    for obj in scene.objects:
        if obj.name in grouped or obj.type != "MESH":
            continue
        category = obj.get("archlux_type", obj.get("category", ""))
        if not category:
            category = next(
                (
                    k
                    for k in (
                        "cabinet",
                        "skirting",
                        "cove_shelf",
                        "cove_lip",
                        "ceiling",
                        "outlet",
                        "wet_floor",
                        "dry_floor",
                    )
                    if k in obj.name.lower()
                ),
                "",
            )
        if not category:
            continue
        vertices = world_vertices(obj)
        if not vertices:
            continue
        lo, hi = _bounds(vertices)
        row = {"name": obj.name, "category": category, "min_xyz": lo, "max_xyz": hi}
        for key in (
            "rear_void_mm",
            "top_gap_mm",
            "outlets_behind",
            "lip_downstand_mm",
            "fall_slope",
            "drop_mm",
            "dry_z",
            "run_mm",
            "door_reveal_mm",
        ):
            if key in obj:
                row[key] = obj[key]
        if category == "wet_floor":
            # Cross-check declared grades against every upward-facing triangle
            # of an independently modelled screed, including flat patches.
            mesh = obj.evaluated_get(depsgraph).data
            mesh.calc_loop_triangles()
            grades = []
            for triangle in mesh.loop_triangles:
                a, b, c = (vertices[i] for i in triangle.vertices)
                nx, ny, nz = _cross(_sub(b, a), _sub(c, a))
                if nz > 1e-12:
                    grades.append(math.hypot(nx, ny) / nz)
            row["measured_slope"] = round(min(grades, default=0), 7)
        objects.append(row)
    return {"junctions": records, "objects": objects}


def export_junction_details_dxf(out_path: str | Path, *, details: list[Junction] | None = None) -> Path:
    """Export the standard six details in AutoCAD R2000 model space, 1 unit = 1 mm."""
    from archlux._junction_sheet import draw_sheet, dxf

    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dxf(draw_sheet(details if details is not None else standard_junctions())), encoding="ascii")
    return path


def export_junction_details_svg(out_path: str | Path, *, details: list[Junction] | None = None) -> Path:
    """Export an SVG with the same dimension witnesses and physical mm coordinates."""
    from archlux._junction_sheet import draw_sheet, svg

    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(svg(draw_sheet(details if details is not None else standard_junctions())), encoding="utf-8")
    return path
