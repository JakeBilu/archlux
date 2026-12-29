"""Stackable FDM maquettes from rectilinear plans.

Plan coordinates are converted once to printer millimetres. A coordinate-compressed
solid union keeps exact feature dimensions and shared edges even at T junctions.
Registration features replace patches of this boundary with circular meshes.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path
from typing import Any

import numpy as np

from .plan_schema import ArchitecturalPlan

_BED = (256.0, 256.0, 256.0)
_FACET = np.dtype([("normal", "<f4", 3), ("vertices", "<f4", (3, 3)), ("attr", "<u2")])
_Box = tuple[float, float, float, float, float, float]  # xmin, ymin, zmin, xmax, ymax, zmax
_XY = tuple[float, float]


def _positive(value: float, name: str) -> float:
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and positive")
    return value


def _check_bed(size, bed) -> None:
    if len(bed) != 3 or not all(math.isfinite(d) and d > 0 for d in bed):
        raise ValueError("bed_size_mm requires three finite positive dimensions")
    if any(d > limit for d, limit in zip(size, bed)):
        dims = " × ".join(f"{d:.3f}" for d in size)
        raise ValueError(f"{dims} mm exceeds bed {tuple(bed)} mm. Split the plan or use a larger scale denominator.")


def verify_watertight_stl(
    source: str | Path | bytes | bytearray, bed_size_mm: tuple[float, float, float] = _BED
) -> dict[str, Any]:
    """Parse a binary STL independently. Return measurements or raise ValueError."""
    data = Path(source).read_bytes() if isinstance(source, (str, Path)) else source
    if len(data) < 84:
        raise ValueError("Truncated binary STL header")
    count = struct.unpack_from("<I", data, 80)[0]
    if count == 0 or len(data) != 84 + count * 50:
        raise ValueError("Invalid binary STL length or triangle count")
    records = np.frombuffer(data, _FACET, count, 84)
    triangles = records["vertices"].astype(np.float64)
    if not np.isfinite(triangles).all() or not np.isfinite(records["normal"]).all():
        raise ValueError("Non-finite STL vertices or normals")
    a, b, c = triangles.transpose(1, 0, 2)
    cross = np.cross(b - a, c - a)
    if np.any(np.linalg.norm(cross, axis=1) <= 2e-9):
        raise ValueError("Degenerate STL triangle")

    # Compare the actual float32 coordinates, with no welding tolerance. Each
    # oriented edge also gives one link in the cyclic fan around its start.
    fans = {}
    for triangle in triangles.tolist():
        p, q, r = map(tuple, triangle)
        for u, v, w in ((p, q, r), (q, r, p), (r, p, q)):
            fan = fans.setdefault(u, {})
            if v in fan:
                raise ValueError("Non-manifold STL edge or inconsistent winding")
            fan[v] = w
    for u, fan in fans.items():
        if any(u not in fans[v] for v in fan):
            raise ValueError("Unpaired STL boundary edge")
    for fan in fans.values():
        start = current = next(iter(fan))
        for i in range(len(fan)):
            current = fan[current]
            if current == start and i + 1 < len(fan):
                raise ValueError("Non-manifold STL vertex")
    # A detached furnishing can pass all edge tests while floating above the
    # plate. Require the entire printable boundary to belong to one component.
    pending = [next(iter(fans))]
    while pending:
        point = pending.pop()
        pending.extend(fans.pop(point, ()))
    if fans:
        raise ValueError("Disconnected STL shells. Attach all features to the storey.")
    volume = float(np.einsum("ij,ij->", a, cross) / 6)
    if volume <= 0:
        raise ValueError("STL must enclose positive signed volume")
    if np.any(np.einsum("ij,ij->i", records["normal"], cross) < 0):
        raise ValueError("STL facet normals disagree with winding")
    low, high = triangles.min(axis=(0, 1)), triangles.max(axis=(0, 1))
    if not 0 <= low[2] <= 1e-5:
        raise ValueError("STL must rest on Z = 0")
    size = (high - low).tolist()
    _check_bed(size, bed_size_mm)
    return {
        "passed": True, "triangle_count": count, "volume_mm3": volume,
        "bounds_mm": [low.tolist(), high.tolist()], "size_mm": size,
    }


@dataclass(frozen=True)
class _Settings:
    scale: int = 75
    nozzle_mm: float = 0.4
    layer_height_mm: float = 0.20
    min_wall_perimeters: int = 2
    bed_size_mm: tuple[float, float, float] = _BED
    max_bridge_print_mm: float = 32.0
    auto_thicken: bool = False
    auto_support: bool = False
    xy_clearance_mm: float = 0.22
    z_clearance_mm: float = 0.30

    def __post_init__(self):
        if self.scale not in (50, 75, 100):
            raise ValueError("Choose scale 50, 75 or 100")
        if type(self.min_wall_perimeters) is not int or self.min_wall_perimeters < 1:
            raise ValueError("min_wall_perimeters must be a positive integer")
        for name in ("nozzle_mm", "layer_height_mm", "max_bridge_print_mm"):
            _positive(getattr(self, name), name)
        if self.layer_height_mm > self.nozzle_mm:
            raise ValueError("layer_height_mm exceeds nozzle_mm")
        for gap in (self.xy_clearance_mm, self.z_clearance_mm):
            if not math.isfinite(gap) or gap < 0:
                raise ValueError("Pin clearances must be finite and non-negative")
        _check_bed((0, 0, 0), self.bed_size_mm)

    @property
    def min_wall_print_mm(self):
        # Allow a 0.05 mm margin across the requested perimeter lines.
        return round(self.nozzle_mm * self.min_wall_perimeters + 0.05, 9)


@dataclass(frozen=True)
class _Fit:
    xy: _XY
    radius: float
    height: float
    tip_radius: float

    @property
    def half_patch(self):
        return self.radius + 0.1

    def patch(self):
        x, y = self.xy
        r = self.half_patch
        return x - r, y - r, x + r, y + r

    def report(self, center):
        return {
            "xy_mm": [float(x - c) for x, c in zip(self.xy, center)],
            "radius_mm": self.radius, "tip_radius_mm": self.tip_radius, "height_mm": self.height,
        }


@dataclass
class _Part:
    name: str
    slab: _Box
    boxes: list[_Box] = field(default_factory=list)
    pins: list[_Fit] = field(default_factory=list)
    sockets: list[_Fit] = field(default_factory=list)
    junctions: list[_XY] = field(default_factory=list)
    adjustments: list[str] = field(default_factory=list)

    @property
    def bounds(self):
        boxes = np.array([self.slab, *self.boxes])
        return boxes[:, :3].min(axis=0), boxes[:, 3:].max(axis=0)


def _round_feature(axes, fit: _Fit, base: float, socket: bool):
    """Stitch a 32-sided frustum to every grid edge of a square cutout."""
    x, y = fit.xy
    x0, y0, x1, y1 = np.round(fit.patch(), 8)
    xs, ys = axes[:2]
    xs = xs[(xs >= x0) & (xs <= x1)]
    ys = ys[(ys >= y0) & (ys <= y1)]
    sides = (
        [(u, y0, base) for u in xs], [(x1, v, base) for v in ys],
        [(u, y1, base) for u in xs[::-1]], [(x0, v, base) for v in ys[::-1]],
    )
    top = base + fit.height
    angles = np.arange(-12, 20) * (math.pi / 16)
    directions = list(zip(np.cos(angles), np.sin(angles)))
    foot = [(x + fit.radius * u, y + fit.radius * v, base) for u, v in directions]
    head = [(x + fit.tip_radius * u, y + fit.tip_radius * v, top) for u, v in directions]
    triangles = []
    for side, edge in enumerate(sides):
        # Fan the straight edge to the middle of its arc and join each half
        # arc to its adjacent corner. This also handles arbitrary grid splits.
        mid = side * 8 + 4
        for a, b in zip(edge, edge[1:]):
            triangles.append((a, b, foot[mid]))
        for i in range(mid - 4, mid + 4):
            j = (i + 1) % 32
            corner = edge[0] if i < mid else edge[-1]
            triangles.extend([
                (corner, foot[j], foot[i]),
                (foot[i], foot[j], head[j]), (foot[i], head[j], head[i]),
                (head[i], head[j], (x, y, top)),
            ])
    result = np.asarray(triangles)
    return result[:, ::-1] if socket else result


def _surface(part: _Part) -> np.ndarray:
    """Extract only faces at solid/air transitions on the shared XYZ grid."""
    boxes = np.array([part.slab, *part.boxes])
    axes = [set(col) | set(end) for col, end in zip(boxes.T[:3], boxes.T[3:])]
    for fit in part.pins + part.sockets:
        for i, value in enumerate(fit.patch()):
            axes[i % 2].add(value)
    # Snap calculation noise before constructing topology (e.g. 0.1 + 0.2).
    axes = [np.unique(np.round(list(coords), 8)) for coords in axes]
    shape = tuple(len(coords) - 1 for coords in axes)
    if math.prod(shape) > 20_000_000:
        raise ValueError("Plan grid too large. Split the plan into smaller sections.")
    solid = np.zeros(shape, dtype=np.int8)

    def intervals(bounds):
        n = len(bounds) // 2
        return tuple(slice(*axis.searchsorted(np.round([lo, hi], 8)))
                     for axis, lo, hi in zip(axes, bounds[:n], bounds[n:]))

    for box in boxes:
        solid[intervals(box)] = 1
    meshes = []
    for axis in range(3):
        # Positive differences leave the solid, negative ones enter it.
        faces = -np.diff(solid, axis=axis, prepend=np.int8(0), append=np.int8(0))
        if axis == 2:
            for fits, plane in ((part.pins, -1), (part.sockets, 0)):
                for fit in fits:
                    patch = faces[intervals(fit.patch()) + (plane,)]
                    if not patch.size or not np.all(patch == (1 if plane else -1)):
                        raise ValueError("Registration patch is not on a continuous face")
                    patch[:] = 0
                    meshes.append(_round_feature(axes, fit, axes[2][plane], plane == 0))
        indices = np.argwhere(faces)
        reverse = faces[tuple(indices.T)] < 0
        # Cyclic axis order makes the two triangles point along +axis.
        u, v = np.eye(3, dtype=int)[[(axis + 1) % 3, (axis + 2) % 3]]
        corners = indices[:, None, :] + np.array([u * 0, u, u + v, v])
        quads = np.stack([coords[corners[:, :, i]] for i, coords in enumerate(axes)], axis=2)
        quads[reverse] = quads[reverse, ::-1]
        meshes.append(quads[:, [0, 1, 2, 0, 2, 3]].reshape(-1, 3, 3))
    return np.concatenate(meshes)


def _binary(part: _Part, center: np.ndarray) -> bytes:
    mesh = _surface(part)
    mesh[:, :, :2] -= center
    records = np.zeros(len(mesh), dtype=_FACET)
    records["vertices"] = np.round(mesh, 8)
    a, b, c = records["vertices"].astype(np.float64).transpose(1, 0, 2)
    normals = np.cross(b - a, c - a)
    lengths = np.linalg.norm(normals, axis=1)
    if np.any(lengths <= 2e-9):
        raise ValueError("Degenerate triangle after float32 conversion")
    records["normal"] = normals / lengths[:, None]
    return struct.pack("<80sI", b"ArchLux maquette | mm", len(records)) + records.tobytes()


def _canonical(plan: ArchitecturalPlan) -> dict:
    """Convert the repository's metre-based plan to one millimetre storey."""
    def segment(obj):
        return {"start": [1000 * obj.x0, 1000 * obj.y0], "end": [1000 * obj.x1, 1000 * obj.y1]}

    def block(obj):
        x0, y0, x1, y1 = obj.bbox_2d()
        return dict(
            x=1000 * x0, y=1000 * y0, width=1000 * (x1 - x0), depth=1000 * (y1 - y0),
            height=1000 * obj.height_m, z=1000 * obj.z_base_m,
        )

    return {
        "height": 1000 * plan.ceiling_h,
        "walls": [dict(segment(w), id=w.id, thickness=1000 * w.thickness_m,
                       height=1000 * w.height_m) for w in plan.walls],
        "rooms": [segment(r) for r in plan.rooms],
        "doors": [dict(segment(d), head=1000 * d.height_m) for d in plan.doors],
        "windows": [dict(segment(w), sill=1000 * w.sill_z_m, head=1000 * w.head_z_m)
                    for w in plan.windows],
        "furniture": [block(f) for f in plan.furniture],
    }


def _millimetres(obj):
    """Accept explicit *_mm keys as well as the compact JSON spelling."""
    if isinstance(obj, dict):
        return {key.removesuffix("_mm"): _millimetres(value) for key, value in obj.items()}
    if isinstance(obj, list):
        return [_millimetres(item) for item in obj]
    return obj


def _ends(item: dict):
    if "start" in item:
        a, b = item["start"], item["end"]
    else:
        a, b = (item["x0"], item["y0"]), (item["x1"], item["y1"])
    if len(a) != 2 or len(b) != 2 or not all(map(math.isfinite, (*a, *b))):
        raise ValueError("Expected two finite XY points")
    return a, b


def _rectangle(item: dict, scale: int):
    if "width" in item:
        x, y = item.get("x", 0), item.get("y", 0)
        return (x / scale, y / scale, (x + _positive(item["width"], "width")) / scale,
                (y + _positive(item["depth"], "depth")) / scale)
    (x, y), (u, v) = _ends(item)
    return min(x, u) / scale, min(y, v) / scale, max(x, u) / scale, max(y, v) / scale


@dataclass
class _Wall:
    id: str
    axis: int
    line: float
    start: float
    end: float
    thickness: float
    height: float
    openings: list[tuple[float, float, float, float]] = field(default_factory=list)

    @property
    def span(self):
        return sorted((self.start, self.end))

    def box(self, a, b, z0, z1):
        lo, hi = self.line - self.thickness / 2, self.line + self.thickness / 2
        if self.axis == 0:
            return a, lo, z0, b, hi, z1
        return lo, a, z0, hi, b, z1


def _walls(level: dict, cfg: _Settings, adjustments: list[str]) -> list[_Wall]:
    s = cfg.scale
    walls = {}
    for index, spec in enumerate(level.get("walls", [])):
        a, b = _ends(spec)
        if (a[0] == b[0]) == (a[1] == b[1]):
            raise ValueError("Walls must be nonzero and axis-aligned")
        axis = 0 if a[1] == b[1] else 1
        key = str(spec.get("id", index))
        if key in walls:
            raise ValueError(f"Duplicate wall id {key}")
        thickness = _positive(spec.get("thickness", 150), "wall thickness") / s
        if thickness < cfg.min_wall_print_mm:
            if not cfg.auto_thicken:
                raise ValueError(f"Wall {key} too thin at {thickness:.3f} mm, minimum {cfg.min_wall_print_mm} mm")
            thickness = cfg.min_wall_print_mm
            adjustments.append(f"Wall {key} thickened symmetrically to {thickness} mm")
        height = _positive(spec.get("height", level.get("height", 3000)), "wall height") / s
        if height < cfg.layer_height_mm:
            raise ValueError(f"Wall {key} shorter than one layer")
        walls[key] = _Wall(key, axis, a[1 - axis] / s, a[axis] / s, b[axis] / s, thickness, height)

    def opening(item, kind, key=None):
        if key is None and "wall_id" in item:
            key = str(item["wall_id"])
        if "start" in item or "x0" in item:
            p, q = _ends(item)
            matches = [
                w for w in walls.values() if (key is None or w.id == key)
                and p[1 - w.axis] / s == q[1 - w.axis] / s == w.line
                and all(w.span[0] <= pt[w.axis] / s <= w.span[1] for pt in (p, q))
            ]
            if len(matches) != 1:
                raise ValueError("Opening needs a unique host wall")
            wall = matches[0]
            left, right = sorted((p[wall.axis] / s, q[wall.axis] / s))
        else:
            if key not in walls:
                raise ValueError("Opening requires a valid wall_id")
            wall = walls[key]
            sign = 1 if wall.end > wall.start else -1
            offset = item["offset"]
            width = _positive(item["width"], "opening width")
            left, right = sorted(wall.start + sign * t / s for t in (offset, offset + width))
        window = kind == "windows" or item.get("type") == "window"
        sill = item.get("sill", 900 if window else 0) / s
        head = item.get("head", 2100) / s
        lo, hi = wall.span
        if not (lo - 1e-8 <= left < right <= hi + 1e-8 and 0 <= sill < head <= wall.height):
            raise ValueError(f"Opening outside wall {wall.id}")
        if any(0 < h < cfg.layer_height_mm - 1e-8 for h in (sill, head - sill, wall.height - head)):
            raise ValueError(f"Opening, sill or lintel thinner than one layer in wall {wall.id}")
        wall.openings.append((max(lo, left), min(hi, right), sill, head))

    for kind in ("openings", "doors", "windows"):
        for i, spec in enumerate(level.get("walls", [])):
            for item in spec.get(kind, []):
                opening(item, kind, str(spec.get("id", i)))
        for item in level.get(kind, []):
            opening(item, kind)
    return list(walls.values())


def _build_wall(part: _Part, wall: _Wall, cfg: _Settings):
    base = part.slab[5]
    top = base + wall.height
    cursor, end = wall.span
    openings = [list(opening) for opening in sorted(wall.openings)]
    for prev, nxt in zip(openings, openings[1:]):
        gap = nxt[0] - prev[1]
        if gap <= 0:
            raise ValueError(f"Overlapping or touching openings in wall {wall.id}")
        if gap + 1e-8 < cfg.min_wall_print_mm:
            if not cfg.auto_thicken:
                raise ValueError(f"Thin mullion in wall {wall.id}. Increase opening separation.")
            delta = (cfg.min_wall_print_mm - gap) / 2
            prev[1] -= delta
            nxt[0] += delta
            part.adjustments.append(f"Wall {wall.id} mullion thickened symmetrically to {cfg.min_wall_print_mm} mm")
    for left, right, sill, head in openings:
        if left >= right:
            raise ValueError(f"Thickening closes an opening in wall {wall.id}")
        if left > cursor:
            part.boxes.append(wall.box(cursor, left, base, top))
        if sill:
            part.boxes.append(wall.box(left, right, base, base + sill))
        if head < wall.height:
            part.boxes.append(wall.box(left, right, base + head, top))
            span = right - left
            limit = cfg.max_bridge_print_mm
            if span > limit + 1e-8:
                if not cfg.auto_support:
                    raise ValueError(f"Wall {wall.id} bridge {span:.3f} mm exceeds {limit} mm")
                count = math.ceil(span / limit) - 1
                pitch = span / (count + 1)
                if pitch <= cfg.nozzle_mm:
                    raise ValueError("Bridge limit too small for breakaway ribs")
                for k in range(1, count + 1):
                    x = left + k * pitch
                    r = cfg.nozzle_mm / 2
                    part.boxes.append(wall.box(x - r, x + r, base + sill, base + head))
                part.adjustments.append(f"Wall {wall.id} received {count} breakaway ribs at {cfg.nozzle_mm} mm")
        cursor = right
    if cursor < end:
        part.boxes.append(wall.box(cursor, end, base, top))


def _furnish(part: _Part, level: dict, cfg: _Settings):
    s, base = cfg.scale, part.slab[5]
    for key in ("furniture", "joinery"):
        for item in level.get(key, []):
            x, y, u, v = _rectangle(item, s)
            bottom = base + item.get("z", 0) / s
            if bottom < base:
                raise ValueError("Negative furniture elevation")
            height = _positive(item["height"], "block height") / s
            part.boxes.append((x, y, bottom, u, v, bottom + height))
    for item in level.get("stairs", []):
        direction = item.get("direction", "+x")
        count = item["steps"]
        if type(count) is not int or count <= 0 or direction not in ("+x", "-x", "+y", "-y"):
            raise ValueError("Stairs require positive integer steps and direction +x, -x, +y or -y")
        x, y = item["x"] / s, item["y"] / s
        width = _positive(item["width"], "stair width") / s
        tread = _positive(item["run"], "stair run") / s / count
        step = _positive(item["rise"], "stair rise") / s / count
        if step < cfg.layer_height_mm or tread < cfg.nozzle_mm:
            raise ValueError("Stair riser or tread is below printer resolution")
        for i in range(count):
            z = base + (i + 1 if direction[0] == "+" else count - i) * step
            if direction[1] == "x":
                part.boxes.append((x + i * tread, y, base, x + (i + 1) * tread, y + width, z))
            else:
                part.boxes.append((x, y + i * tread, base, x + width, y + (i + 1) * tread, z))


def _storey(level: dict, name: str, cfg: _Settings) -> _Part:
    adjustments = []
    walls = _walls(level, cfg, adjustments)
    slab = level.get("slab", {})
    thick = _positive(slab.get("thickness", level.get("slab_thickness", 200)), "slab thickness") / cfg.scale
    if thick < cfg.layer_height_mm:
        raise ValueError("Slab thinner than one layer")
    if any(key in slab for key in ("width", "x0", "start")):
        x, y, u, v = _rectangle(slab, cfg.scale)
    else:
        rects = [_rectangle(r, cfg.scale) for r in level.get("rooms", [])]
        for w in walls:
            a, b, _, c, d, _ = w.box(*w.span, 0, 1)
            rects.append((a, b, c, d))
        if not rects:
            raise ValueError("Supply a rectangular slab, rooms or walls")
        x, y = np.min(rects, axis=0)[:2].tolist()
        u, v = np.max(rects, axis=0)[2:].tolist()
    part = _Part(name, (x, y, 0, u, v, thick), adjustments=adjustments)
    _check_bed((u - x, v - y, thick), cfg.bed_size_mm)
    for w in walls:
        _build_wall(part, w, cfg)
    for a, b in combinations(walls, 2):
        if a.axis == b.axis:
            continue
        h, vert = (a, b) if a.axis == 0 else (b, a)
        if h.span[0] <= vert.line <= h.span[1] and vert.span[0] <= h.line <= vert.span[1]:
            part.junctions.append((vert.line, h.line))
    _furnish(part, level, cfg)
    for box in [part.slab, *part.boxes]:
        if not all(map(math.isfinite, box)) or any(a >= b for a, b in zip(box[:3], box[3:])):
            raise ValueError("Every solid needs finite coordinates and positive dimensions")
    return part


def _register(lower: _Part, upper: _Part, cfg: _Settings):
    """Choose a wide triangle of junctions and reinforce with integral posts."""
    radius = max(0.75, cfg.min_wall_print_mm / 1.5)
    socket_radius = radius + cfg.xy_clearance_mm
    available = upper.slab[5] - cfg.z_clearance_mm - 2 * cfg.layer_height_mm
    height = min(1.6, available)
    if height < 2 * cfg.layer_height_mm:
        raise ValueError(f"{upper.name} slab too thin for a blind socket and two cover layers")

    # Keep socket mouths one perimeter inside the upper edge. A junction
    # on the perimeter moves inwards onto a small full-height corner post.
    margin = socket_radius + max(cfg.nozzle_mm, 0.15)
    lo = [max(lower.slab[i] + radius + 0.1, upper.slab[i] + margin) for i in range(2)]
    hi = [min(lower.slab[i + 3] - radius - 0.1, upper.slab[i + 3] - margin) for i in range(2)]
    spacing = 2 * margin
    if min(b - a for a, b in zip(lo, hi)) <= spacing:
        raise ValueError("Too little slab overlap for three registration pins")
    points = sorted({tuple(min(max(p[i], lo[i]), hi[i]) for i in range(2))
                     for p in lower.junctions})

    def triangle(candidates):
        a, b = max(combinations(candidates, 2), key=lambda pair: math.dist(*pair))

        def altitude(p):
            area2 = (p[0] - a[0]) * (b[1] - a[1]) - (p[1] - a[1]) * (b[0] - a[0])
            return abs(area2) / math.dist(a, b)

        c = max(candidates, key=altitude)
        if altitude(c) > spacing:
            return a, b, c

    selected = triangle(points) if len(points) >= 3 else None
    if not selected:
        # Sparse or collinear walls need extra columns at the common corners.
        selected = (tuple(lo), (hi[0], lo[1]), (lo[0], hi[1]))
        lower.adjustments.append("Used common slab corners for registration")
    top = float(lower.bounds[1][2])
    for point in selected:
        pin = _Fit(point, radius, height, 0.75 * radius)
        lower.pins.append(pin)
        if top > lower.slab[5]:
            x, y, u, v = pin.patch()
            lower.boxes.append((x, y, lower.slab[5], u, v, top))
        upper.sockets.append(_Fit(point, socket_radius, height + cfg.z_clearance_mm, socket_radius))


def _compile(plan, cfg: _Settings):
    levels = plan.get("levels", [plan]) if isinstance(plan, dict) else [plan]
    if not isinstance(levels, list) or not levels:
        raise ValueError("Expected at least one storey in levels")
    parts = []
    for i, level in enumerate(levels):
        if isinstance(level, dict) and {"project_id", "title", "ceiling_h"} <= level.keys():
            level = ArchitecturalPlan.from_dict(level)
        if isinstance(level, ArchitecturalPlan):
            level = _canonical(level)
        if not isinstance(level, dict):
            raise ValueError("Expected a plan object for each storey")
        label = f"{i}f" if i else "gf"
        name = f"level_{i:02d}_{label}.stl"
        try:
            parts.append(_storey(_millimetres(level), name, cfg))
        except ValueError as exc:
            raise ValueError(f"{name} — {exc}") from exc
    roof = plan.get("roof_cap", False) if isinstance(plan, dict) else False
    if roof is not False:
        if roof is not True and not isinstance(roof, dict):
            raise ValueError("roof_cap must be true, false or a slab object")
        x, y, _, u, v, t = parts[-1].slab
        slab = dict(x=x * cfg.scale, y=y * cfg.scale, width=(u - x) * cfg.scale,
                    depth=(v - y) * cfg.scale, thickness=t * cfg.scale)
        if isinstance(roof, dict):
            slab.update(_millimetres(roof))
        parts.append(_storey({"slab": slab}, "roof_cap.stl", cfg))
    for lower, upper in zip(parts, parts[1:]):
        _register(lower, upper, cfg)

    report = {"passed": True, "scale": cfg.scale, "min_wall_print_mm": cfg.min_wall_print_mm,
              "parts": [], "errors": []}
    binaries = []
    for part in parts:
        low, high = part.bounds
        center = (low[:2] + high[:2]) / 2
        size = high - low
        if part.pins:
            size[2] += part.pins[0].height
        try:
            _check_bed(size, cfg.bed_size_mm)
            data = _binary(part, center)
            metrics = verify_watertight_stl(data, cfg.bed_size_mm)
        except ValueError as exc:
            raise ValueError(f"{part.name} — {exc}") from exc
        report["parts"].append({
            "file": part.name, **metrics, "center_mm": center.tolist(),
            "pins": [pin.report(center) for pin in part.pins],
            "sockets": [socket.report(center) for socket in part.sockets],
            "adjustments": part.adjustments,
        })
        binaries.append(data)
    return report, binaries


def check_maquette_printability(plan: ArchitecturalPlan | dict, **options) -> dict[str, Any]:
    """Dry-run the full compilation and readback gate without writing files."""
    try:
        return _compile(plan, _Settings(**options))[0]
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        return {"passed": False, "errors": [str(exc)], "parts": []}


def compile_maquette_stl(
    plan: ArchitecturalPlan | dict, out_dir: str | Path, **options
) -> dict[str, Any]:
    """Validate every part in memory before writing one binary STL per storey.

    Options are scale, nozzle_mm, layer_height_mm, min_wall_perimeters,
    bed_size_mm, max_bridge_print_mm, auto_thicken, auto_support,
    xy_clearance_mm and z_clearance_mm. Raise ValueError on invalid geometry.
    """
    try:
        report, binaries = _compile(plan, _Settings(**options))
    except (TypeError, KeyError, AttributeError, OverflowError) as exc:
        raise ValueError(f"Invalid maquette input or settings — {exc}") from exc
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    for part, data in zip(report["parts"], binaries):
        path = directory / part["file"]
        path.write_bytes(data)
        part["path"] = str(path)
    return report
