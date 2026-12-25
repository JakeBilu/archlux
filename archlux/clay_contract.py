"""
ArchLux Pre-Render Clay Silhouette & Physical Contact Contract Checker
======================================================================

Before committing cloud GPU Cycles raytracing, audits a Blender scene (or
pure-Python scene metrics dict, plus an optional clay render buffer) against
four deterministic geometric physical contracts:

1. **Floating Furniture & Planters (`CLAY_FLOATING_OBJECT`)**:
   Flags any furniture or planter sitting ``> 3.0 mm`` above the floor slab
   (or supporting surface) unless explicitly tagged as wall-mounted.
2. **Joinery AABB Interpenetration (`CLAY_JOINERY_INTERPENETRATION`)**:
   Flags solid joinery meshes (cabinets, wardrobes, islands, countertops,
   shelving, vanities) whose world-space AABBs overlap by more than a
   configurable tolerance on all three axes.
3. **Perimeter Ceiling/Wall Daylight Leak Gaps (`CLAY_PERIMETER_DAYLIGHT_LEAK`)**:
   Flags unsealed vertical gaps between perimeter walls and ceiling/floor
   slabs (and horizontal corner seam gaps when perimeter metadata is present)
   that leak stray exterior daylight into dark interior coves.
4. **Ungrounded Exterior Downpipes (`CLAY_UNGROUNDED_DOWNPIPE`)**:
   Flags exterior rainwater downpipes whose bottom terminates above the
   ground/apron/drain slab by ``> 5.0 mm``.

Also provides :func:`apply_clay_override`, which swaps a Blender scene into a
neutral matte ``0.55`` albedo clay material override and guarantees automatic
restoration via either ``handle.restore()`` or ``with apply_clay_override(scene):``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Sequence

import numpy as np

try:
    import bpy  # type: ignore
    from mathutils import Vector  # type: ignore
except ImportError:  # pragma: no cover - pure-Python test env
    bpy = None
    Vector = None


_FLOOR_TOKENS = ("floor", "slab_floor", "ground", "apron", "paving", "terrace_slab", "deck")
_CEILING_TOKENS = ("ceiling", "slab_ceil", "soffit", "roof_slab")
_WALL_TOKENS = ("wall", "partition", "facade", "perimeter")
_JOINERY_TOKENS = (
    "cabinet",
    "cab_",
    "wardrobe",
    "closet",
    "island",
    "counter",
    "vanity",
    "joinery",
    "bookshelf",
    "cupboard",
    "console",
    "kitchen_base",
    "kitchen_tall",
)
_FURNITURE_PLANTER_TOKENS = (
    "sofa",
    "chair",
    "armchair",
    "table",
    "desk",
    "bed",
    "bench",
    "stool",
    "ottoman",
    "planter",
    "pot",
    "urn",
    "credenza",
    "sideboard",
    "nightstand",
    "dresser",
)
_DOWNPIPE_TOKENS = ("downpipe", "rainwater_pipe", "rwp", "gutter_pipe", "drain_pipe_ext")
_WALL_MOUNT_TOKENS = ("wall_mount", "wallmount", "wall_hung", "wallhung", "sconce", "floating_shelf", "hanging")


@dataclass(frozen=True)
class ClayContractThresholds:
    """Deterministic tolerances for pre-render clay silhouette & contact audits."""

    max_float_gap_mm: float = 3.0
    min_interpenetration_mm: float = 2.0
    max_perimeter_leak_gap_mm: float = 4.0
    max_downpipe_ground_gap_mm: float = 5.0
    clay_albedo: float = 0.55
    clay_roughness: float = 0.88
    clay_min_tonal_range: float = 0.08
    clay_max_clipped_white_pct: float = 1.5


@dataclass(frozen=True)
class ClayViolation:
    """Single physical contract violation detected during pre-render clay audit."""

    code: str
    severity: str
    target: str
    message: str
    observed: Any = None
    threshold: Any = None


@dataclass
class ClayAuditReport:
    """Structured report returned by :func:`audit_clay_contracts`."""

    passed: bool
    violations: list[ClayViolation] = field(default_factory=list)
    checks_run: list[str] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "violation_count": len(self.violations),
            "checks_run": self.checks_run,
            "violations": [asdict(v) for v in self.violations],
            "summary": self.summary,
        }


def _classify_object_category(name: str, explicit_category: str | None = None) -> str:
    if explicit_category:
        return explicit_category.strip().lower()
    low = name.lower()
    if any(t in low for t in _DOWNPIPE_TOKENS):
        return "downpipe"
    if any(t in low for t in _FLOOR_TOKENS):
        return "floor"
    if any(t in low for t in _CEILING_TOKENS):
        return "ceiling"
    if any(t in low for t in _JOINERY_TOKENS):
        return "joinery"
    if any(t in low for t in _FURNITURE_PLANTER_TOKENS):
        return "furniture"
    if any(t in low for t in _WALL_TOKENS):
        return "wall"
    return "other"


def _is_wall_mounted(entry: dict[str, Any]) -> bool:
    if bool(entry.get("wall_mounted", False)):
        return True
    tags = [str(t).lower() for t in entry.get("tags", [])]
    if any(t in {"wall_mounted", "wall_mount", "wall_hung", "suspended", "ceiling_mounted"} for t in tags):
        return True
    low = str(entry.get("name", "")).lower()
    return any(tok in low for tok in _WALL_MOUNT_TOKENS)


def _xy_overlap_ratio(
    a_min: Sequence[float],
    a_max: Sequence[float],
    b_min: Sequence[float],
    b_max: Sequence[float],
) -> float:
    ox = min(float(a_max[0]), float(b_max[0])) - max(float(a_min[0]), float(b_min[0]))
    oy = min(float(a_max[1]), float(b_max[1])) - max(float(a_min[1]), float(b_min[1]))
    if ox <= 0.0 or oy <= 0.0:
        return 0.0
    area_a = max((float(a_max[0]) - float(a_min[0])) * (float(a_max[1]) - float(a_min[1])), 1e-8)
    return float((ox * oy) / area_a)


def _aabb_overlap_mm(
    a_min: Sequence[float],
    a_max: Sequence[float],
    b_min: Sequence[float],
    b_max: Sequence[float],
) -> tuple[float, float, float]:
    ox = (min(float(a_max[0]), float(b_max[0])) - max(float(a_min[0]), float(b_min[0]))) * 1000.0
    oy = (min(float(a_max[1]), float(b_max[1])) - max(float(a_min[1]), float(b_min[1]))) * 1000.0
    oz = (min(float(a_max[2]), float(b_max[2])) - max(float(a_min[2]), float(b_min[2]))) * 1000.0
    return (ox, oy, oz)


def extract_clay_scene_metrics(bpy_scene: Any) -> dict[str, Any]:
    """
    Extract serializable world-space AABB & category metrics from a live
    Blender scene for :func:`audit_clay_contracts`.
    """
    if bpy is None or Vector is None:
        raise RuntimeError("extract_clay_scene_metrics() requires Blender Python (bpy).")

    objects_data: list[dict[str, Any]] = []
    for obj in bpy_scene.objects:
        if obj.type != "MESH" or getattr(obj, "hide_render", False) or obj.data is None:
            continue
        if not obj.bound_box:
            continue
        corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
        mn = [min(v.x for v in corners), min(v.y for v in corners), min(v.z for v in corners)]
        mx = [max(v.x for v in corners), max(v.y for v in corners), max(v.z for v in corners)]
        explicit_cat = obj.get("archlux_category") if hasattr(obj, "get") else None
        wall_m = bool(obj.get("wall_mounted", False) or obj.get("archlux_wall_mount", False)) if hasattr(obj, "get") else False
        is_perim = bool(obj.get("is_perimeter", False)) if hasattr(obj, "get") else False
        parent_name = obj.parent.name if getattr(obj, "parent", None) is not None else None
        objects_data.append(
            {
                "name": obj.name,
                "category": _classify_object_category(obj.name, explicit_cat),
                "min_xyz": [round(float(c), 5) for c in mn],
                "max_xyz": [round(float(c), 5) for c in mx],
                "wall_mounted": wall_m,
                "is_perimeter": is_perim or ("perimeter" in obj.name.lower() or "ext_wall" in obj.name.lower() or "wall" in obj.name.lower()),
                "parent": parent_name,
                "tags": list(obj.get("archlux_tags", [])) if hasattr(obj, "get") and obj.get("archlux_tags") else [],
            }
        )

    return {"scene_name": getattr(bpy_scene, "name", "Scene"), "objects": objects_data}


def audit_clay_contracts(
    scene_or_metrics: Any,
    *,
    clay_buffer: np.ndarray | None = None,
    thresholds: ClayContractThresholds | None = None,
    strict: bool = False,
) -> ClayAuditReport:
    """
    Audit a live Blender ``scene`` or pure-Python ``metrics`` dict (and optional
    clay render buffer) against physical contact and silhouette contracts.
    """
    th = thresholds or ClayContractThresholds()
    if hasattr(scene_or_metrics, "objects") and not isinstance(scene_or_metrics, dict):
        metrics = extract_clay_scene_metrics(scene_or_metrics)
    elif isinstance(scene_or_metrics, dict):
        metrics = scene_or_metrics
    else:
        raise TypeError("scene_or_metrics must be a Blender scene or a metrics dict")

    objs: list[dict[str, Any]] = []
    for raw in metrics.get("objects", []):
        item = dict(raw)
        item["category"] = _classify_object_category(
            str(item.get("name", "")), item.get("category")
        )
        objs.append(item)

    floors = [o for o in objs if o["category"] == "floor"]
    ceilings = [o for o in objs if o["category"] == "ceiling"]
    walls = [o for o in objs if o["category"] == "wall"]
    joinery = [o for o in objs if o["category"] == "joinery"]
    furn_planters = [o for o in objs if o["category"] in ("furniture", "planter")]
    downpipes = [o for o in objs if o["category"] == "downpipe"]

    violations: list[ClayViolation] = []
    checks = [
        "CLAY_FLOATING_OBJECT",
        "CLAY_JOINERY_INTERPENETRATION",
        "CLAY_PERIMETER_DAYLIGHT_LEAK",
        "CLAY_UNGROUNDED_DOWNPIPE",
    ]

    # 1. Floating furniture / planters (>3 mm above floor slab without wall-mount tag)
    support_candidates = floors + joinery + furn_planters
    default_floor_z = max((float(f["max_xyz"][2]) for f in floors), default=0.0)

    for obj in furn_planters:
        if _is_wall_mounted(obj):
            continue
        z0 = float(obj["min_xyz"][2])
        best_support_z = None
        best_support_name = "Floor(z=0.0)"

        for sup in support_candidates:
            if sup["name"] == obj["name"]:
                continue
            ov = _xy_overlap_ratio(obj["min_xyz"], obj["max_xyz"], sup["min_xyz"], sup["max_xyz"])
            if ov < 0.05:
                continue
            sz0 = float(sup["min_xyz"][2])
            sz1 = float(sup["max_xyz"][2])
            # Resting on or embedded in support top
            if sz0 <= z0 + 0.005 and sz1 >= z0 - (th.max_float_gap_mm * 0.001):
                if sz1 <= z0 + 0.025 or sup["category"] == "floor":
                    best_support_z = min(sz1, z0)
                    best_support_name = sup["name"]
                    break
            if sz1 <= z0:
                if best_support_z is None or sz1 > best_support_z:
                    best_support_z = sz1
                    best_support_name = sup["name"]

        if best_support_z is None:
            best_support_z = default_floor_z
            if floors:
                best_support_name = floors[0]["name"]

        gap_mm = max(0.0, (z0 - best_support_z) * 1000.0)
        if gap_mm > th.max_float_gap_mm:
            violations.append(
                ClayViolation(
                    code="CLAY_FLOATING_OBJECT",
                    severity="ERROR",
                    target=obj["name"],
                    message=(
                        f"Furniture/planter floats {gap_mm:.1f} mm above '{best_support_name}' "
                        "without a wall-mount tag."
                    ),
                    observed={"gap_mm": round(gap_mm, 2), "min_z_m": round(z0, 4), "support": best_support_name},
                    threshold=f"<= {th.max_float_gap_mm} mm (or wall_mounted=True)",
                )
            )

    # 2. Interpenetrating solid joinery AABBs
    for i in range(len(joinery)):
        for j in range(i + 1, len(joinery)):
            a, b = joinery[i], joinery[j]
            if a.get("parent") == b["name"] or b.get("parent") == a["name"]:
                continue
            ox, oy, oz = _aabb_overlap_mm(a["min_xyz"], a["max_xyz"], b["min_xyz"], b["max_xyz"])
            min_ov = min(ox, oy, oz)
            if min_ov > th.min_interpenetration_mm:
                violations.append(
                    ClayViolation(
                        code="CLAY_JOINERY_INTERPENETRATION",
                        severity="ERROR",
                        target=f"{a['name']}<->{b['name']}",
                        message=(
                            f"Solid joinery AABBs interpenetrate by "
                            f"({ox:.1f}, {oy:.1f}, {oz:.1f}) mm."
                        ),
                        observed={
                            "overlap_xyz_mm": [round(ox, 2), round(oy, 2), round(oz, 2)],
                            "min_axis_overlap_mm": round(min_ov, 2),
                        },
                        threshold=f"<= {th.min_interpenetration_mm} mm",
                    )
                )

    # 3. Unsealed ceiling/wall daylight leak gaps around room perimeters
    for wall in walls:
        if not wall.get("is_perimeter", True):
            continue
        w_min, w_max = wall["min_xyz"], wall["max_xyz"]
        # Check against overlapping ceiling slabs
        for ceil in ceilings:
            if _xy_overlap_ratio(w_min, w_max, ceil["min_xyz"], ceil["max_xyz"]) <= 0.0:
                # Also check proximity within 0.25m of ceiling footprint edge
                cx0, cy0 = float(ceil["min_xyz"][0]) - 0.25, float(ceil["min_xyz"][1]) - 0.25
                cx1, cy1 = float(ceil["max_xyz"][0]) + 0.25, float(ceil["max_xyz"][1]) + 0.25
                if _xy_overlap_ratio(w_min, w_max, [cx0, cy0, 0.0], [cx1, cy1, 0.0]) <= 0.0:
                    continue
            ceil_z0 = float(ceil["min_xyz"][2])
            wall_z1 = float(w_max[2])
            gap_mm = (ceil_z0 - wall_z1) * 1000.0
            if gap_mm > th.max_perimeter_leak_gap_mm:
                violations.append(
                    ClayViolation(
                        code="CLAY_PERIMETER_DAYLIGHT_LEAK",
                        severity="ERROR",
                        target=f"{wall['name']}:{ceil['name']}",
                        message=(
                            f"Unsealed {gap_mm:.1f} mm ceiling/wall perimeter daylight leak gap "
                            f"between top of '{wall['name']}' and soffit of '{ceil['name']}'."
                        ),
                        observed={"gap_mm": round(gap_mm, 2), "wall_max_z": round(wall_z1, 4), "ceiling_min_z": round(ceil_z0, 4)},
                        threshold=f"<= {th.max_perimeter_leak_gap_mm} mm",
                    )
                )

        # Check perimeter wall base against overlapping floor slabs
        for flr in floors:
            fx0, fy0 = float(flr["min_xyz"][0]) - 0.25, float(flr["min_xyz"][1]) - 0.25
            fx1, fy1 = float(flr["max_xyz"][0]) + 0.25, float(flr["max_xyz"][1]) + 0.25
            if _xy_overlap_ratio(w_min, w_max, [fx0, fy0, 0.0], [fx1, fy1, 0.0]) <= 0.0:
                continue
            flr_z1 = float(flr["max_xyz"][2])
            wall_z0 = float(w_min[2])
            gap_mm = (wall_z0 - flr_z1) * 1000.0
            if gap_mm > th.max_perimeter_leak_gap_mm:
                violations.append(
                    ClayViolation(
                        code="CLAY_PERIMETER_DAYLIGHT_LEAK",
                        severity="ERROR",
                        target=f"{wall['name']}:{flr['name']}",
                        message=(
                            f"Unsealed {gap_mm:.1f} mm floor/wall perimeter daylight leak gap "
                            f"under '{wall['name']}' above '{flr['name']}'."
                        ),
                        observed={"gap_mm": round(gap_mm, 2), "wall_min_z": round(wall_z0, 4), "floor_max_z": round(flr_z1, 4)},
                        threshold=f"<= {th.max_perimeter_leak_gap_mm} mm",
                    )
                )

    # 4. Ungrounded exterior downpipes
    for pipe in downpipes:
        pz0 = float(pipe["min_xyz"][2])
        # Nearest ground/floor slab beneath pipe (or default z=0.0)
        ground_z = 0.0
        ground_name = "Ground(z=0.0)"
        for flr in floors:
            fz1 = float(flr["max_xyz"][2])
            if fz1 <= pz0 + 0.02:
                ground_z = max(ground_z, fz1)
                ground_name = flr["name"]
        gap_mm = max(0.0, (pz0 - ground_z) * 1000.0)
        if gap_mm > th.max_downpipe_ground_gap_mm:
            violations.append(
                ClayViolation(
                    code="CLAY_UNGROUNDED_DOWNPIPE",
                    severity="ERROR",
                    target=pipe["name"],
                    message=(
                        f"Exterior downpipe terminates {gap_mm:.1f} mm above '{ground_name}' "
                        "(must seat into drain apron or shoe)."
                    ),
                    observed={"gap_mm": round(gap_mm, 2), "pipe_min_z": round(pz0, 4), "ground_z": round(ground_z, 4)},
                    threshold=f"<= {th.max_downpipe_ground_gap_mm} mm",
                )
            )

    # 5. Optional clay render buffer silhouette check
    clay_buf_summary: dict[str, Any] | None = None
    if clay_buffer is not None:
        checks.append("CLAY_BUFFER_SILHOUETTE")
        arr = np.asarray(clay_buffer, dtype=np.float32)
        if arr.dtype == np.uint8 or float(np.nanmax(arr)) > 1.5:
            arr = arr / 255.0
        if not bool(np.isfinite(arr).all()):
            violations.append(
                ClayViolation(
                    code="CLAY_BUFFER_SILHOUETTE",
                    severity="ERROR",
                    target="clay_buffer",
                    message="Clay preview buffer contains NaN or Inf pixels.",
                )
            )
        else:
            luma = (
                0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]
                if arr.ndim == 3 and arr.shape[2] >= 3
                else arr
            )
            p05 = float(np.percentile(luma, 5))
            p95 = float(np.percentile(luma, 95))
            trange = p95 - p05
            clipped_pct = float(np.mean(luma >= 0.995) * 100.0)
            clay_buf_summary = {
                "luma_p05": round(p05, 4),
                "luma_p95": round(p95, 4),
                "tonal_range": round(trange, 4),
                "clipped_white_pct": round(clipped_pct, 3),
            }
            if trange < th.clay_min_tonal_range:
                violations.append(
                    ClayViolation(
                        code="CLAY_BUFFER_SILHOUETTE",
                        severity="ERROR",
                        target="clay_buffer",
                        message="Clay silhouette render lacks tonal separation (flat grey wash or black frame).",
                        observed=clay_buf_summary,
                        threshold=f"p95 - p05 >= {th.clay_min_tonal_range}",
                    )
                )
            if clipped_pct > th.clay_max_clipped_white_pct:
                violations.append(
                    ClayViolation(
                        code="CLAY_BUFFER_SILHOUETTE",
                        severity="ERROR",
                        target="clay_buffer",
                        message="Clay preview exhibits clipped white patches (probable unsealed daylight leak or over-exposed lamp).",
                        observed=clay_buf_summary,
                        threshold=f"clipped_white_pct <= {th.clay_max_clipped_white_pct}%",
                    )
                )

    report = ClayAuditReport(
        passed=len(violations) == 0,
        violations=violations,
        checks_run=checks,
        summary={
            "objects_total": len(objs),
            "furniture_planters_checked": len(furn_planters),
            "joinery_checked": len(joinery),
            "walls_checked": len(walls),
            "downpipes_checked": len(downpipes),
            "clay_buffer": clay_buf_summary,
        },
    )
    if strict and not report.passed:
        codes = ", ".join(v.code for v in violations)
        raise RuntimeError(f"ArchLux Clay Contract Audit FAILED ({len(violations)} violation(s)): {codes}")
    return report


class ClayOverrideHandle:
    """
    Context-managed handle returned by :func:`apply_clay_override` guaranteeing
    clean restoration of ``view_layer.material_override`` and any overridden
    material slots.
    """

    def __init__(
        self,
        bpy_scene: Any,
        clay_material: Any,
        prev_view_layer_overrides: list[tuple[Any, Any]],
        prev_slot_materials: list[tuple[Any, int, Any]],
        albedo: float,
        roughness: float,
    ) -> None:
        self.scene = bpy_scene
        self.clay_material = clay_material
        self._prev_view_layer_overrides = prev_view_layer_overrides
        self._prev_slot_materials = prev_slot_materials
        self.albedo = float(albedo)
        self.roughness = float(roughness)
        self.restored = False

    def restore(self, *, remove_clay_material: bool = True) -> dict[str, Any]:
        """Restore original view-layer and per-object materials idempotently."""
        if self.restored:
            return {"restored": True, "already_restored": True}
        for vl, prev_mat in self._prev_view_layer_overrides:
            vl.material_override = prev_mat
        for obj, slot_idx, prev_mat in self._prev_slot_materials:
            if slot_idx < len(obj.material_slots):
                obj.material_slots[slot_idx].material = prev_mat
        mat_name = getattr(self.clay_material, "name", None)
        if remove_clay_material and bpy is not None and self.clay_material is not None:
            if self.clay_material.name in bpy.data.materials:
                bpy.data.materials.remove(self.clay_material, do_unlink=True)
        self.restored = True
        return {
            "restored": True,
            "already_restored": False,
            "view_layers_restored": len(self._prev_view_layer_overrides),
            "slots_restored": len(self._prev_slot_materials),
            "removed_material": mat_name if remove_clay_material else None,
        }

    def __enter__(self) -> "ClayOverrideHandle":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> bool:
        self.restore()
        return False


def apply_clay_override(
    bpy_scene: Any,
    *,
    albedo: float = 0.55,
    roughness: float = 0.88,
    material_name: str = "ArchLux_ClayOverride_055",
    override_slots: bool = False,
) -> ClayOverrideHandle:
    """
    Prepare a neutral matte ``0.55`` albedo clay override on ``bpy_scene`` with
    automatic restore via :class:`ClayOverrideHandle` (context manager or
    explicit ``.restore()`` call).

    Uses ``view_layer.material_override`` by default (non-destructive across
    every object in the view layer), with optional ``override_slots=True`` for
    per-slot preview workflows that keep original slots backed up in memory.
    """
    if bpy is None:
        raise RuntimeError("apply_clay_override() requires Blender Python (bpy).")

    alb = float(max(0.05, min(albedo, 0.90)))
    rgh = float(max(0.50, min(roughness, 0.99)))

    clay_mat = bpy.data.materials.get(material_name)
    if clay_mat is None:
        clay_mat = bpy.data.materials.new(name=material_name)
    if not getattr(clay_mat, "use_nodes", True):
        clay_mat.use_nodes = True
    nt = clay_mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (alb, alb, alb, 1.0)
    bsdf.inputs["Roughness"].default_value = rgh
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.15
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    prev_vl: list[tuple[Any, Any]] = []
    for vl in bpy_scene.view_layers:
        prev_vl.append((vl, vl.material_override))
        vl.material_override = clay_mat

    prev_slots: list[tuple[Any, int, Any]] = []
    if override_slots:
        for obj in bpy_scene.objects:
            if obj.type != "MESH" or obj.hide_render:
                continue
            for idx, slot in enumerate(obj.material_slots):
                prev_slots.append((obj, idx, slot.material))
                slot.material = clay_mat

    return ClayOverrideHandle(
        bpy_scene=bpy_scene,
        clay_material=clay_mat,
        prev_view_layer_overrides=prev_vl,
        prev_slot_materials=prev_slots,
        albedo=alb,
        roughness=rgh,
    )
