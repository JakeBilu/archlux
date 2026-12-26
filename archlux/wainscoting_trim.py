"""
ArchLux Parametric European Wainscoting, Golden-Ratio Chair-Rail & Pier Culling
==============================================================================

Clean-room MIT module for classical / modern-European wall panelling elevation
partitioning and deterministic construction auditing
(Gate ``G28_WAINSCOTING_PIER_CLEARANCE``):

1. **Golden-Ratio Chair-Rail & Upper/Lower Frame Partitioning**:
   Divides the clear wall elevation between baseboard/skirting and ceiling
   cornice around the classical golden ratio (``phi = 1.618``) so the upper
   field and lower dado maintain balanced architectural hierarchy.
2. **Automatic Narrow-Pier Sliver Frame Culling**:
   Detects narrow structural piers, door returns, and window jambs whose clear
   width (after corner/casing margins and applied moulding batten width) cannot
   support an authentic architectural panel, automatically omitting pinched
   faux sliver frames while preserving continuous chair-rail and skirting runs.
3. **Internal / External Corner & Baseboard Skirting Junction Audits**:
   Verifies clean inside-corner (internal miter) and outside-corner (external
   arris) stile setbacks, door/window architrave clearances, lower-frame to
   skirting breathing gaps, chair-rail projection hierarchy over skirting
   thickness, and vertical column alignment between upper and lower tiers.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Sequence
from xml.sax.saxutils import escape

GOLDEN_RATIO: float = (1.0 + math.sqrt(5.0)) / 2.0  # 1.61803398875

VALID_EDGE_KINDS: frozenset[str] = frozenset(
    {
        "internal_corner",
        "external_corner",
        "door_casing",
        "window_casing",
        "cabinet_edge",
        "open_end",
    }
)

VALID_TIERS: frozenset[str] = frozenset({"upper", "lower"})


@dataclass
class MouldingFrame:
    """Single rectangular applied wall-moulding panel frame in elevation (mm)."""

    id: str
    pier_id: str
    tier: str  # "upper" | "lower"
    x_mm: float
    y_mm: float
    width_mm: float
    height_mm: float
    profile_width_mm: float = 38.0

    @property
    def x_end_mm(self) -> float:
        return self.x_mm + self.width_mm

    @property
    def y_top_mm(self) -> float:
        return self.y_mm + self.height_mm

    @property
    def inner_width_mm(self) -> float:
        return self.width_mm - 2.0 * self.profile_width_mm

    @property
    def inner_height_mm(self) -> float:
        return self.height_mm - 2.0 * self.profile_width_mm

    @property
    def aspect_ratio(self) -> float:
        return self.height_mm / max(self.width_mm, 1e-6)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> MouldingFrame:
        return cls(
            id=str(raw["id"]),
            pier_id=str(raw["pier_id"]),
            tier=str(raw["tier"]),
            x_mm=float(raw["x_mm"]),
            y_mm=float(raw["y_mm"]),
            width_mm=float(raw["width_mm"]),
            height_mm=float(raw["height_mm"]),
            profile_width_mm=float(raw.get("profile_width_mm", 38.0)),
        )


@dataclass
class WallOpening:
    """Door or window opening interrupting a wainscoted wall elevation (mm)."""

    id: str
    kind: str  # "door" | "window"
    label: str
    x_start_mm: float
    width_mm: float
    sill_mm: float = 0.0
    head_mm: float = 2150.0
    casing_width_mm: float = 70.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> WallOpening:
        return cls(
            id=str(raw["id"]),
            kind=str(raw.get("kind", "door")),
            label=str(raw.get("label", raw["id"])),
            x_start_mm=float(raw["x_start_mm"]),
            width_mm=float(raw["width_mm"]),
            sill_mm=float(raw.get("sill_mm", 0.0)),
            head_mm=float(raw.get("head_mm", 2150.0)),
            casing_width_mm=float(raw.get("casing_width_mm", 70.0)),
        )


@dataclass
class WallPier:
    """Vertical wall segment between corners, casings, or cabinetry (mm)."""

    id: str
    label: str
    x_start_mm: float
    width_mm: float
    left_edge_kind: str = "internal_corner"
    right_edge_kind: str = "internal_corner"
    panel_columns: int = 0  # 0 = automatic golden-ratio solver
    upper_frames: list[MouldingFrame] = field(default_factory=list)
    lower_frames: list[MouldingFrame] = field(default_factory=list)
    has_skirting: bool = True
    cull_reason: str | None = None

    @property
    def x_end_mm(self) -> float:
        return self.x_start_mm + self.width_mm

    def all_frames(self) -> list[MouldingFrame]:
        return list(self.upper_frames) + list(self.lower_frames)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "x_start_mm": self.x_start_mm,
            "width_mm": self.width_mm,
            "left_edge_kind": self.left_edge_kind,
            "right_edge_kind": self.right_edge_kind,
            "panel_columns": self.panel_columns,
            "upper_frames": [f.to_dict() for f in self.upper_frames],
            "lower_frames": [f.to_dict() for f in self.lower_frames],
            "has_skirting": self.has_skirting,
            "cull_reason": self.cull_reason,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> WallPier:
        return cls(
            id=str(raw["id"]),
            label=str(raw.get("label", raw["id"])),
            x_start_mm=float(raw["x_start_mm"]),
            width_mm=float(raw["width_mm"]),
            left_edge_kind=str(raw.get("left_edge_kind", "internal_corner")),
            right_edge_kind=str(raw.get("right_edge_kind", "internal_corner")),
            panel_columns=int(raw.get("panel_columns", 0)),
            upper_frames=[MouldingFrame.from_dict(f) for f in raw.get("upper_frames", [])],
            lower_frames=[MouldingFrame.from_dict(f) for f in raw.get("lower_frames", [])],
            has_skirting=bool(raw.get("has_skirting", True)),
            cull_reason=raw.get("cull_reason"),
        )


@dataclass
class WainscotingElevationPlan:
    """Complete parametric European wainscoting elevation specification (mm)."""

    project_id: str
    title: str
    wall_height_mm: float = 3000.0
    skirting_height_mm: float = 120.0
    skirting_thickness_mm: float = 18.0
    cornice_height_mm: float = 90.0
    chair_rail_top_mm: float = 1200.0
    chair_rail_profile_mm: float = 55.0
    chair_rail_projection_mm: float = 28.0
    moulding_profile_mm: float = 38.0
    stile_margin_mm: float = 100.0
    rail_margin_mm: float = 100.0
    mullion_gap_mm: float = 100.0
    min_pier_width_mm: float = 420.0
    min_inner_cavity_mm: float = 160.0
    min_internal_corner_clearance_mm: float = 80.0
    min_external_corner_clearance_mm: float = 90.0
    min_casing_clearance_mm: float = 75.0
    min_skirting_gap_mm: float = 80.0
    piers: list[WallPier] = field(default_factory=list)
    openings: list[WallOpening] = field(default_factory=list)

    @property
    def chair_rail_bottom_mm(self) -> float:
        return self.chair_rail_top_mm - self.chair_rail_profile_mm

    @property
    def lower_zone_height_mm(self) -> float:
        return self.chair_rail_bottom_mm - self.skirting_height_mm

    @property
    def upper_zone_height_mm(self) -> float:
        return (self.wall_height_mm - self.cornice_height_mm) - self.chair_rail_top_mm

    @property
    def tier_height_ratio(self) -> float:
        return self.upper_zone_height_mm / max(self.lower_zone_height_mm, 1e-6)

    def total_wall_length_mm(self) -> float:
        max_x = 0.0
        for p in self.piers:
            max_x = max(max_x, p.x_end_mm)
        for o in self.openings:
            max_x = max(max_x, o.x_start_mm + o.width_mm)
        return max_x

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "title": self.title,
            "wall_height_mm": self.wall_height_mm,
            "skirting_height_mm": self.skirting_height_mm,
            "skirting_thickness_mm": self.skirting_thickness_mm,
            "cornice_height_mm": self.cornice_height_mm,
            "chair_rail_top_mm": self.chair_rail_top_mm,
            "chair_rail_profile_mm": self.chair_rail_profile_mm,
            "chair_rail_projection_mm": self.chair_rail_projection_mm,
            "moulding_profile_mm": self.moulding_profile_mm,
            "stile_margin_mm": self.stile_margin_mm,
            "rail_margin_mm": self.rail_margin_mm,
            "mullion_gap_mm": self.mullion_gap_mm,
            "min_pier_width_mm": self.min_pier_width_mm,
            "min_inner_cavity_mm": self.min_inner_cavity_mm,
            "min_internal_corner_clearance_mm": self.min_internal_corner_clearance_mm,
            "min_external_corner_clearance_mm": self.min_external_corner_clearance_mm,
            "min_casing_clearance_mm": self.min_casing_clearance_mm,
            "min_skirting_gap_mm": self.min_skirting_gap_mm,
            "piers": [p.to_dict() for p in self.piers],
            "openings": [o.to_dict() for o in self.openings],
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> WainscotingElevationPlan:
        return cls(
            project_id=str(raw.get("project_id", "archlux-wainscoting")),
            title=str(raw.get("title", "European Wainscoting Elevation")),
            wall_height_mm=float(raw.get("wall_height_mm", 3000.0)),
            skirting_height_mm=float(raw.get("skirting_height_mm", 120.0)),
            skirting_thickness_mm=float(raw.get("skirting_thickness_mm", 18.0)),
            cornice_height_mm=float(raw.get("cornice_height_mm", 90.0)),
            chair_rail_top_mm=float(raw.get("chair_rail_top_mm", 1200.0)),
            chair_rail_profile_mm=float(raw.get("chair_rail_profile_mm", 55.0)),
            chair_rail_projection_mm=float(raw.get("chair_rail_projection_mm", 28.0)),
            moulding_profile_mm=float(raw.get("moulding_profile_mm", 38.0)),
            stile_margin_mm=float(raw.get("stile_margin_mm", 100.0)),
            rail_margin_mm=float(raw.get("rail_margin_mm", 100.0)),
            mullion_gap_mm=float(raw.get("mullion_gap_mm", 100.0)),
            min_pier_width_mm=float(raw.get("min_pier_width_mm", 420.0)),
            min_inner_cavity_mm=float(raw.get("min_inner_cavity_mm", 160.0)),
            min_internal_corner_clearance_mm=float(raw.get("min_internal_corner_clearance_mm", 80.0)),
            min_external_corner_clearance_mm=float(raw.get("min_external_corner_clearance_mm", 90.0)),
            min_casing_clearance_mm=float(raw.get("min_casing_clearance_mm", 75.0)),
            min_skirting_gap_mm=float(raw.get("min_skirting_gap_mm", 80.0)),
            piers=[WallPier.from_dict(p) for p in raw.get("piers", [])],
            openings=[WallOpening.from_dict(o) for o in raw.get("openings", [])],
        )

    def save_json(self, path: str | Path) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        return out

    @classmethod
    def load_json(cls, path: str | Path) -> WainscotingElevationPlan:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def compute_golden_chair_rail_top_mm(
    wall_height_mm: float,
    skirting_height_mm: float = 120.0,
    cornice_height_mm: float = 90.0,
    chair_rail_profile_mm: float = 55.0,
) -> float:
    """Compute chair-rail top elevation (mm) so ``upper_zone / lower_zone == phi (1.618)``."""
    net_wall = max(
        float(wall_height_mm) - float(cornice_height_mm) - float(skirting_height_mm) - float(chair_rail_profile_mm),
        400.0,
    )
    lower_zone = net_wall / (1.0 + GOLDEN_RATIO)
    return round(float(skirting_height_mm) + lower_zone + float(chair_rail_profile_mm), 1)


def required_edge_clearance_mm(edge_kind: str, plan: WainscotingElevationPlan) -> float:
    """Minimum stile setback (mm) required from a specific pier boundary condition."""
    if edge_kind == "internal_corner":
        return max(plan.stile_margin_mm, plan.min_internal_corner_clearance_mm)
    if edge_kind == "external_corner":
        return max(plan.stile_margin_mm, plan.min_external_corner_clearance_mm)
    if edge_kind in {"door_casing", "window_casing", "cabinet_edge"}:
        return max(plan.stile_margin_mm, plan.min_casing_clearance_mm)
    return plan.stile_margin_mm


def solve_golden_column_count(
    avail_width_mm: float,
    upper_frame_height_mm: float,
    moulding_profile_mm: float,
    mullion_gap_mm: float,
    min_inner_cavity_mm: float,
    *,
    preferred_max_panel_width_mm: float = 1100.0,
) -> int:
    """Choose the number of moulding columns whose upper aspect ratio best tracks ``phi``."""
    min_outer_w = min_inner_cavity_mm + 2.0 * moulding_profile_mm
    if avail_width_mm < min_outer_w:
        return 0

    max_cols = max(1, int((avail_width_mm + mullion_gap_mm) // (min_outer_w + mullion_gap_mm)))
    best_k = 1
    best_cost = float("inf")
    for k in range(1, min(max_cols, 12) + 1):
        col_w = (avail_width_mm - (k - 1) * mullion_gap_mm) / k
        inner_w = col_w - 2.0 * moulding_profile_mm
        if inner_w < min_inner_cavity_mm:
            continue
        ratio = upper_frame_height_mm / max(col_w, 1e-6)
        # Penalize deviation from classical golden proportion (1.618) and overly wide saggy panels
        cost = abs(ratio - GOLDEN_RATIO)
        if col_w > preferred_max_panel_width_mm:
            cost += (col_w - preferred_max_panel_width_mm) / 350.0
        if col_w < 340.0 and k > 1:
            cost += (340.0 - col_w) / 150.0
        if cost < best_cost:
            best_cost = cost
            best_k = k
    return best_k


def partition_wainscoting_elevation(
    plan: WainscotingElevationPlan,
    *,
    auto_cull: bool = True,
    align_golden_chair_rail: bool = False,
) -> WainscotingElevationPlan:
    """
    Generate or repair all upper & lower wainscoting frames across every pier.

    When ``auto_cull=True``, narrow piers below ``min_pier_width_mm`` or with
    insufficient clear inner cavity (``< min_inner_cavity_mm``) are cleanly
    stripped of faux sliver frames and annotated with ``cull_reason``.
    """
    rebuilt = WainscotingElevationPlan.from_dict(plan.to_dict())
    if align_golden_chair_rail:
        rebuilt.chair_rail_top_mm = compute_golden_chair_rail_top_mm(
            rebuilt.wall_height_mm,
            rebuilt.skirting_height_mm,
            rebuilt.cornice_height_mm,
            rebuilt.chair_rail_profile_mm,
        )
    if rebuilt.chair_rail_projection_mm < rebuilt.skirting_thickness_mm:
        rebuilt.chair_rail_projection_mm = round(rebuilt.skirting_thickness_mm + 8.0, 1)

    lower_y0 = rebuilt.skirting_height_mm + max(rebuilt.rail_margin_mm, rebuilt.min_skirting_gap_mm)
    lower_y1 = rebuilt.chair_rail_bottom_mm - rebuilt.rail_margin_mm
    lower_h = max(0.0, lower_y1 - lower_y0)

    upper_y0 = rebuilt.chair_rail_top_mm + rebuilt.rail_margin_mm
    upper_y1 = (rebuilt.wall_height_mm - rebuilt.cornice_height_mm) - rebuilt.rail_margin_mm
    upper_h = max(0.0, upper_y1 - upper_y0)

    new_piers: list[WallPier] = []
    for pier in rebuilt.piers:
        left_clear = required_edge_clearance_mm(pier.left_edge_kind, rebuilt)
        right_clear = required_edge_clearance_mm(pier.right_edge_kind, rebuilt)
        avail_w = pier.width_mm - left_clear - right_clear
        single_inner_w = avail_w - 2.0 * rebuilt.moulding_profile_mm

        too_narrow = pier.width_mm < rebuilt.min_pier_width_mm or single_inner_w < rebuilt.min_inner_cavity_mm
        if too_narrow and auto_cull:
            new_piers.append(
                WallPier(
                    id=pier.id,
                    label=pier.label,
                    x_start_mm=pier.x_start_mm,
                    width_mm=pier.width_mm,
                    left_edge_kind=pier.left_edge_kind,
                    right_edge_kind=pier.right_edge_kind,
                    panel_columns=0,
                    upper_frames=[],
                    lower_frames=[],
                    has_skirting=pier.has_skirting,
                    cull_reason=(
                        f"Narrow pier {pier.width_mm:.0f} mm (clear inner {single_inner_w:.0f} mm < "
                        f"{rebuilt.min_inner_cavity_mm:.0f} mm): faux narrow moulding frame auto-culled."
                    ),
                )
            )
            continue

        cols = (
            pier.panel_columns
            if pier.panel_columns > 0
            else solve_golden_column_count(
                avail_w,
                max(upper_h, 400.0),
                rebuilt.moulding_profile_mm,
                rebuilt.mullion_gap_mm,
                rebuilt.min_inner_cavity_mm,
            )
        )
        if cols <= 0:
            cols = 1 if not auto_cull else 0

        uppers: list[MouldingFrame] = []
        lowers: list[MouldingFrame] = []
        if cols > 0:
            col_w = (avail_w - (cols - 1) * rebuilt.mullion_gap_mm) / cols
            for idx in range(cols):
                fx = round(pier.x_start_mm + left_clear + idx * (col_w + rebuilt.mullion_gap_mm), 2)
                fw = round(col_w, 2)
                if upper_h > 2.0 * rebuilt.moulding_profile_mm + 40.0:
                    uppers.append(
                        MouldingFrame(
                            id=f"{pier.id}_U{idx + 1}",
                            pier_id=pier.id,
                            tier="upper",
                            x_mm=fx,
                            y_mm=round(upper_y0, 2),
                            width_mm=fw,
                            height_mm=round(upper_h, 2),
                            profile_width_mm=rebuilt.moulding_profile_mm,
                        )
                    )
                if lower_h > 2.0 * rebuilt.moulding_profile_mm + 40.0:
                    lowers.append(
                        MouldingFrame(
                            id=f"{pier.id}_L{idx + 1}",
                            pier_id=pier.id,
                            tier="lower",
                            x_mm=fx,
                            y_mm=round(lower_y0, 2),
                            width_mm=fw,
                            height_mm=round(lower_h, 2),
                            profile_width_mm=rebuilt.moulding_profile_mm,
                        )
                    )

        new_piers.append(
            WallPier(
                id=pier.id,
                label=pier.label,
                x_start_mm=pier.x_start_mm,
                width_mm=pier.width_mm,
                left_edge_kind=pier.left_edge_kind,
                right_edge_kind=pier.right_edge_kind,
                panel_columns=cols,
                upper_frames=uppers,
                lower_frames=lowers,
                has_skirting=pier.has_skirting,
                cull_reason=None,
            )
        )

    rebuilt.piers = new_piers
    return rebuilt


def audit_wainscoting_elevation(
    plan: WainscotingElevationPlan,
    *,
    min_golden_ratio: float = 1.25,
    max_golden_ratio: float = 1.95,
    max_sliver_aspect_ratio: float = 6.5,
    max_axis_misalignment_mm: float = 2.0,
) -> dict[str, Any]:
    """
    Deterministically audit a European wainscoting elevation for Gate ``G28``.

    Checks:
      1. Golden-ratio upper:lower chair-rail split (target ``phi = 1.618``)
      2. Narrow-pier faux sliver frame culling (``pier_width < min_pier_width_mm``
         or ``inner_width < min_inner_cavity_mm`` or extreme sliver ratio)
      3. Internal corner (阴角) and external corner (阳角) stile clearances
      4. Door/window casing & pier boundary containment
      5. Skirting junction breathing gap, chair-rail/cornice margins, and
         chair-rail projection >= skirting thickness hierarchy
      6. Zero overlapping frames & vertical upper/lower axis alignment
    """
    violations: list[dict[str, Any]] = []

    def add_v(rule: str, target: str, message: str, observed: Any, threshold: Any) -> None:
        violations.append(
            {
                "rule": rule,
                "target": target,
                "message": message,
                "observed": observed,
                "threshold": threshold,
            }
        )

    # 1. Golden-ratio dado / chair-rail & skirting hierarchy
    lower_z = plan.lower_zone_height_mm
    upper_z = plan.upper_zone_height_mm
    ratio = plan.tier_height_ratio
    if lower_z <= 250.0 or upper_z <= 400.0 or not (min_golden_ratio <= ratio <= max_golden_ratio):
        add_v(
            "golden_ratio_chair_rail",
            "Elevation:ChairRail",
            (
                f"Upper:lower wainscoting proportion ({ratio:.2f}) deviates outside classical "
                f"golden-ratio band [{min_golden_ratio:.2f}, {max_golden_ratio:.2f}] (phi=1.62)."
            ),
            {
                "ratio": round(ratio, 3),
                "upper_zone_mm": round(upper_z, 1),
                "lower_zone_mm": round(lower_z, 1),
                "chair_rail_top_mm": plan.chair_rail_top_mm,
            },
            {"ratio_band": [min_golden_ratio, max_golden_ratio], "target_phi": round(GOLDEN_RATIO, 3)},
        )

    if plan.skirting_height_mm < 60.0 or plan.skirting_thickness_mm < 12.0:
        add_v(
            "skirting_junction",
            "Elevation:Skirting",
            "Baseboard skirting height (<60 mm) or thickness (<12 mm) is below classical trim standards.",
            {"height_mm": plan.skirting_height_mm, "thickness_mm": plan.skirting_thickness_mm},
            {"min_height_mm": 60.0, "min_thickness_mm": 12.0},
        )

    if plan.chair_rail_projection_mm < plan.skirting_thickness_mm:
        add_v(
            "skirting_junction",
            "Elevation:ChairRailProjection",
            "Chair-rail projection is thinner than baseboard skirting, breaking classical relief hierarchy.",
            {
                "chair_rail_projection_mm": plan.chair_rail_projection_mm,
                "skirting_thickness_mm": plan.skirting_thickness_mm,
            },
            f">= {plan.skirting_thickness_mm} mm",
        )

    active_pier_count = 0
    culled_pier_count = 0
    total_frames = 0
    min_corner_clear_obs: float | None = None
    min_skirting_gap_obs: float | None = None

    for pier in plan.piers:
        if pier.left_edge_kind not in VALID_EDGE_KINDS or pier.right_edge_kind not in VALID_EDGE_KINDS:
            add_v(
                "pier_edge_kind",
                pier.id,
                f"Invalid pier boundary edge kind ({pier.left_edge_kind}, {pier.right_edge_kind}).",
                {"left": pier.left_edge_kind, "right": pier.right_edge_kind},
                sorted(VALID_EDGE_KINDS),
            )

        frames = pier.all_frames()
        total_frames += len(frames)
        if not frames:
            culled_pier_count += 1
            continue
        active_pier_count += 1

        # 2. Narrow-pier illogical sliver frame check
        if pier.width_mm < plan.min_pier_width_mm:
            add_v(
                "narrow_pier_sliver_frame",
                pier.id,
                (
                    f"Pier '{pier.label}' is only {pier.width_mm:.0f} mm wide (< {plan.min_pier_width_mm:.0f} mm) "
                    "but still contains moulding frames; auto-cull narrow piers to avoid cramped faux trim."
                ),
                {"pier_width_mm": pier.width_mm, "frame_count": len(frames)},
                f"0 frames when pier_width < {plan.min_pier_width_mm:.0f} mm",
            )

        for f in frames:
            if f.tier not in VALID_TIERS:
                add_v("frame_tier", f.id, f"Unknown tier '{f.tier}'.", f.tier, sorted(VALID_TIERS))
            if f.inner_width_mm < plan.min_inner_cavity_mm or f.inner_height_mm < 100.0:
                add_v(
                    "narrow_pier_sliver_frame",
                    f.id,
                    (
                        f"Frame {f.id} clear inner cavity ({f.inner_width_mm:.0f} x {f.inner_height_mm:.0f} mm) "
                        "collapses into an illogical narrow sliver."
                    ),
                    {"inner_width_mm": round(f.inner_width_mm, 1), "inner_height_mm": round(f.inner_height_mm, 1)},
                    {"min_inner_width_mm": plan.min_inner_cavity_mm, "min_inner_height_mm": 100.0},
                )
            elif f.tier == "upper" and (f.height_mm / max(f.inner_width_mm, 1.0)) > max_sliver_aspect_ratio:
                add_v(
                    "narrow_pier_sliver_frame",
                    f.id,
                    f"Upper frame {f.id} aspect ratio ({f.height_mm / f.inner_width_mm:.2f}) is an overly skinny sliver.",
                    round(f.height_mm / f.inner_width_mm, 2),
                    f"<= {max_sliver_aspect_ratio}",
                )

            # 3. Left & right corner / casing clearances & pier containment
            left_gap = f.x_mm - pier.x_start_mm
            right_gap = pier.x_end_mm - f.x_end_mm
            for side_name, gap_mm, edge_kind in (
                ("left", left_gap, pier.left_edge_kind),
                ("right", right_gap, pier.right_edge_kind),
            ):
                if edge_kind == "internal_corner":
                    min_corner_clear_obs = gap_mm if min_corner_clear_obs is None else min(min_corner_clear_obs, gap_mm)
                    if gap_mm < plan.min_internal_corner_clearance_mm - 0.5:
                        add_v(
                            "internal_corner_clearance",
                            f"{f.id}:{side_name}",
                            (
                                f"Frame {f.id} is {gap_mm:.1f} mm from internal corner "
                                f"(< {plan.min_internal_corner_clearance_mm:.0f} mm inside-corner miter clearance)."
                            ),
                            round(gap_mm, 1),
                            f">= {plan.min_internal_corner_clearance_mm} mm",
                        )
                elif edge_kind == "external_corner":
                    min_corner_clear_obs = gap_mm if min_corner_clear_obs is None else min(min_corner_clear_obs, gap_mm)
                    if gap_mm < plan.min_external_corner_clearance_mm - 0.5:
                        add_v(
                            "external_corner_clearance",
                            f"{f.id}:{side_name}",
                            (
                                f"Frame {f.id} is {gap_mm:.1f} mm from external corner "
                                f"(< {plan.min_external_corner_clearance_mm:.0f} mm corner-bead protection margin)."
                            ),
                            round(gap_mm, 1),
                            f">= {plan.min_external_corner_clearance_mm} mm",
                        )
                elif edge_kind in {"door_casing", "window_casing", "cabinet_edge"}:
                    if gap_mm < plan.min_casing_clearance_mm - 0.5:
                        add_v(
                            "casing_clearance",
                            f"{f.id}:{side_name}",
                            (
                                f"Frame {f.id} crowds {edge_kind} at {gap_mm:.1f} mm "
                                f"(< {plan.min_casing_clearance_mm:.0f} mm architrave reveal)."
                            ),
                            round(gap_mm, 1),
                            f">= {plan.min_casing_clearance_mm} mm",
                        )
                elif gap_mm < 0.0:
                    add_v(
                        "pier_bounds",
                        f"{f.id}:{side_name}",
                        f"Frame {f.id} overhangs pier '{pier.id}' boundary by {abs(gap_mm):.1f} mm.",
                        round(gap_mm, 1),
                        ">= 0.0 mm",
                    )

            # 4. Vertical skirting, chair-rail & cornice clearances
            if f.tier == "lower":
                skirt_gap = f.y_mm - (plan.skirting_height_mm if pier.has_skirting else 0.0)
                min_skirting_gap_obs = skirt_gap if min_skirting_gap_obs is None else min(min_skirting_gap_obs, skirt_gap)
                if skirt_gap < plan.min_skirting_gap_mm - 0.5:
                    add_v(
                        "skirting_junction",
                        f.id,
                        (
                            f"Lower frame {f.id} gap above baseboard skirting is {skirt_gap:.1f} mm "
                            f"(< {plan.min_skirting_gap_mm:.0f} mm skirting junction breathing margin)."
                        ),
                        round(skirt_gap, 1),
                        f">= {plan.min_skirting_gap_mm} mm",
                    )
                rail_gap = plan.chair_rail_bottom_mm - f.y_top_mm
                if rail_gap < 50.0 - 0.5:
                    add_v(
                        "chair_rail_clearance",
                        f.id,
                        f"Lower frame {f.id} collides or crowds chair-rail bottom ({rail_gap:.1f} mm < 50 mm).",
                        round(rail_gap, 1),
                        ">= 50.0 mm",
                    )
            elif f.tier == "upper":
                rail_top_gap = f.y_mm - plan.chair_rail_top_mm
                if rail_top_gap < 50.0 - 0.5:
                    add_v(
                        "chair_rail_clearance",
                        f.id,
                        f"Upper frame {f.id} crowds chair-rail top ({rail_top_gap:.1f} mm < 50 mm).",
                        round(rail_top_gap, 1),
                        ">= 50.0 mm",
                    )
                cornice_gap = (plan.wall_height_mm - plan.cornice_height_mm) - f.y_top_mm
                if cornice_gap < 50.0 - 0.5:
                    add_v(
                        "cornice_clearance",
                        f.id,
                        f"Upper frame {f.id} crowds ceiling cornice ({cornice_gap:.1f} mm < 50 mm).",
                        round(cornice_gap, 1),
                        ">= 50.0 mm",
                    )

        # 5. Same-tier horizontal overlap & mullion gap check
        for tier_name, tier_frames in (("upper", pier.upper_frames), ("lower", pier.lower_frames)):
            ordered = sorted(tier_frames, key=lambda item: item.x_mm)
            for a, b in zip(ordered, ordered[1:]):
                gap = b.x_mm - a.x_end_mm
                if gap < 40.0 - 0.5:
                    add_v(
                        "frame_overlap",
                        f"{a.id}|{b.id}",
                        f"Adjacent {tier_name} frames {a.id} and {b.id} overlap or pinch ({gap:.1f} mm < 40 mm).",
                        round(gap, 1),
                        ">= 40.0 mm",
                    )

        # 6. Upper-to-lower column vertical axis alignment
        if pier.upper_frames and pier.lower_frames:
            u_sorted = sorted(pier.upper_frames, key=lambda item: item.x_mm)
            l_sorted = sorted(pier.lower_frames, key=lambda item: item.x_mm)
            if len(u_sorted) != len(l_sorted):
                add_v(
                    "tier_column_alignment",
                    pier.id,
                    f"Pier {pier.id} upper ({len(u_sorted)}) and lower ({len(l_sorted)}) column counts disagree.",
                    {"upper_cols": len(u_sorted), "lower_cols": len(l_sorted)},
                    "equal paired columns",
                )
            else:
                for uf, lf in zip(u_sorted, l_sorted):
                    dx_left = abs(uf.x_mm - lf.x_mm)
                    dx_right = abs(uf.x_end_mm - lf.x_end_mm)
                    if max(dx_left, dx_right) > max_axis_misalignment_mm:
                        add_v(
                            "tier_column_alignment",
                            f"{uf.id}|{lf.id}",
                            f"Upper frame {uf.id} and lower frame {lf.id} vertical stiles drift by {max(dx_left, dx_right):.1f} mm.",
                            round(max(dx_left, dx_right), 2),
                            f"<= {max_axis_misalignment_mm} mm",
                        )

    return {
        "project_id": plan.project_id,
        "wall_length_mm": round(plan.total_wall_length_mm(), 1),
        "wall_height_mm": plan.wall_height_mm,
        "tier_height_ratio": round(ratio, 3),
        "golden_ratio_target": round(GOLDEN_RATIO, 3),
        "pier_count": len(plan.piers),
        "active_pier_count": active_pier_count,
        "culled_pier_count": culled_pier_count,
        "frame_count": total_frames,
        "min_corner_clearance_mm": None if min_corner_clear_obs is None else round(min_corner_clear_obs, 1),
        "min_skirting_gap_mm": None if min_skirting_gap_obs is None else round(min_skirting_gap_obs, 1),
        "violations": violations,
        "passed": len(violations) == 0,
    }


def export_wainscoting_svg(
    plan: WainscotingElevationPlan,
    out_path: str | Path | None = None,
    *,
    width_px: int = 1040,
    height_px: int = 580,
) -> str:
    """Render a Swiss-minimalist architectural wainscoting elevation SVG (strictly upright text)."""
    audit = audit_wainscoting_elevation(plan)
    wall_len = max(plan.total_wall_length_mm(), 1000.0)
    wall_h = max(plan.wall_height_mm, 2000.0)

    pad_l, pad_r, pad_t, pad_b = 96.0, 120.0, 74.0, 82.0
    draw_w = width_px - pad_l - pad_r
    draw_h = height_px - pad_t - pad_b
    scale = min(draw_w / wall_len, draw_h / wall_h)
    ox = pad_l + (draw_w - wall_len * scale) * 0.5
    oy = pad_t + (draw_h - wall_h * scale) * 0.5

    def sx(x_mm: float) -> float:
        return ox + x_mm * scale

    def sy(y_mm: float) -> float:
        return oy + (wall_h - y_mm) * scale

    verdict_str = "PASS" if audit["passed"] else f"FAIL ({len(audit['violations'])})"
    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width_px} {height_px}" '
        f'width="{width_px}" height="{height_px}" style="background:#ffffff">',
        "<style>"
        "text{font-family:ui-monospace,'SF Mono',Menlo,Consolas,monospace;fill:#111111}"
        ".title{font:700 13px 'Inter','Helvetica Neue',Arial,sans-serif;fill:#111111}"
        ".meta{font-size:10px;fill:#64748b}"
        ".dim{font-size:9.5px;fill:#334155}"
        ".cull{font-size:8.5px;fill:#b45309;font-weight:600}"
        "</style>",
        '<defs><pattern id="cullHatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
        '<line x1="0" y1="0" x2="0" y2="8" stroke="#f59e0b" stroke-width="1" stroke-opacity="0.35"/>'
        "</pattern></defs>",
        f'<text class="title" x="28" y="30">{escape(plan.title)}</text>',
        f'<text class="meta" x="28" y="46">ArchLux G28 European Wainscoting · '
        f'Ratio {audit["tier_height_ratio"]:.2f} (phi=1.62) · '
        f'Active Piers {audit["active_pier_count"]} · Culled {audit["culled_pier_count"]} · '
        f'{verdict_str}</text>',
        f'<line x1="28" y1="54" x2="{width_px - 28}" y2="54" stroke="#111111" stroke-width="0.75"/>',
    ]

    # Wall shell, cornice, chair rail, and baseboard skirting
    x0, y_top = sx(0.0), sy(wall_h)
    w_px, h_px = wall_len * scale, wall_h * scale
    parts.append(f'<rect x="{x0:.2f}" y="{y_top:.2f}" width="{w_px:.2f}" height="{h_px:.2f}" fill="#fafafa" stroke="#111111" stroke-width="1.4"/>')
    # Cornice band
    parts.append(
        f'<rect x="{x0:.2f}" y="{sy(wall_h):.2f}" width="{w_px:.2f}" height="{plan.cornice_height_mm * scale:.2f}" '
        'fill="#e2e8f0" stroke="#475569" stroke-width="0.7"/>'
    )
    # Chair rail (dado) band
    parts.append(
        f'<rect x="{x0:.2f}" y="{sy(plan.chair_rail_top_mm):.2f}" width="{w_px:.2f}" '
        f'height="{plan.chair_rail_profile_mm * scale:.2f}" fill="#e2e8f0" stroke="#111111" stroke-width="0.9"/>'
    )
    # Baseboard skirting band
    parts.append(
        f'<rect x="{x0:.2f}" y="{sy(plan.skirting_height_mm):.2f}" width="{w_px:.2f}" '
        f'height="{plan.skirting_height_mm * scale:.2f}" fill="#cbd5e1" stroke="#111111" stroke-width="0.9"/>'
    )

    # Piers & frames
    for pier in plan.piers:
        px = sx(pier.x_start_mm)
        pw = pier.width_mm * scale
        if not pier.all_frames():
            # Cleanly hatched culled narrow pier
            parts.append(
                f'<rect x="{px:.2f}" y="{sy(wall_h - plan.cornice_height_mm):.2f}" width="{pw:.2f}" '
                f'height="{(wall_h - plan.cornice_height_mm - plan.skirting_height_mm) * scale:.2f}" '
                'fill="url(#cullHatch)" stroke="#d97706" stroke-width="0.6" stroke-dasharray="3 3"/>'
            )
            cx = px + pw * 0.5
            cy = sy(plan.chair_rail_top_mm + plan.upper_zone_height_mm * 0.5)
            parts.append(f'<text class="cull" x="{cx:.1f}" y="{cy:.1f}" text-anchor="middle">CULLED</text>')
            parts.append(f'<text class="cull" x="{cx:.1f}" y="{cy + 12:.1f}" text-anchor="middle">{pier.width_mm:.0f}mm</text>')
        for f in pier.all_frames():
            fx = sx(f.x_mm)
            fy = sy(f.y_top_mm)
            fw = f.width_mm * scale
            fh = f.height_mm * scale
            pw_in = max(0.0, f.inner_width_mm) * scale
            ph_in = max(0.0, f.inner_height_mm) * scale
            ix = sx(f.x_mm + f.profile_width_mm)
            iy = sy(f.y_top_mm - f.profile_width_mm)
            stroke = "#111111" if f.inner_width_mm >= plan.min_inner_cavity_mm else "#d93a1c"
            parts.append(f'<rect x="{fx:.2f}" y="{fy:.2f}" width="{fw:.2f}" height="{fh:.2f}" fill="#ffffff" stroke="{stroke}" stroke-width="1.2"/>')
            if pw_in > 2.0 and ph_in > 2.0:
                parts.append(f'<rect x="{ix:.2f}" y="{iy:.2f}" width="{pw_in:.2f}" height="{ph_in:.2f}" fill="none" stroke="{stroke}" stroke-width="0.65"/>')
                # Corner 45-deg miter lines
                parts.append(
                    f'<path d="M{fx:.1f},{fy:.1f} L{ix:.1f},{iy:.1f} '
                    f'M{fx + fw:.1f},{fy:.1f} L{ix + pw_in:.1f},{iy:.1f} '
                    f'M{fx:.1f},{fy + fh:.1f} L{ix:.1f},{iy + ph_in:.1f} '
                    f'M{fx + fw:.1f},{fy + fh:.1f} L{ix + pw_in:.1f},{iy + ph_in:.1f}" '
                    f'stroke="{stroke}" stroke-width="0.45" stroke-opacity="0.55"/>'
                )

        # Pier width dimension chain along bottom
        dim_y = sy(0.0) + 26.0
        parts.append(
            f'<line x1="{px:.2f}" y1="{dim_y:.2f}" x2="{px + pw:.2f}" y2="{dim_y:.2f}" stroke="#475569" stroke-width="0.75"/>'
            f'<line x1="{px:.2f}" y1="{dim_y - 4:.2f}" x2="{px:.2f}" y2="{dim_y + 4:.2f}" stroke="#475569" stroke-width="0.75"/>'
            f'<line x1="{px + pw:.2f}" y1="{dim_y - 4:.2f}" x2="{px + pw:.2f}" y2="{dim_y + 4:.2f}" stroke="#475569" stroke-width="0.75"/>'
            f'<text class="dim" x="{px + pw * 0.5:.1f}" y="{dim_y + 13:.1f}" text-anchor="middle">{pier.width_mm:.0f}</text>'
        )

    # Openings (doors & windows drawn cleanly on top)
    for op in plan.openings:
        ox1 = sx(op.x_start_mm)
        ow = op.width_mm * scale
        oy_top = sy(op.head_mm)
        oh = (op.head_mm - op.sill_mm) * scale
        fill = "#f1f5f9" if op.kind == "door" else "#e0f2fe"
        parts.append(
            f'<rect x="{ox1:.2f}" y="{oy_top:.2f}" width="{ow:.2f}" height="{oh:.2f}" '
            f'fill="{fill}" stroke="#334155" stroke-width="1.25"/>'
        )
        parts.append(
            f'<text class="dim" x="{ox1 + ow * 0.5:.1f}" y="{oy_top + oh * 0.5:.1f}" text-anchor="middle">'
            f'{escape(op.label)} ({op.width_mm:.0f})</text>'
        )

    # Right-side vertical height callouts (Cornice / Upper / Chair-Rail / Lower / Skirting)
    rx = sx(wall_len) + 18.0
    for y_mm, lbl in (
        (wall_h, f"CLG {wall_h:.0f}"),
        (plan.chair_rail_top_mm, f"DADO {plan.chair_rail_top_mm:.0f}"),
        (plan.skirting_height_mm, f"SKIRT {plan.skirting_height_mm:.0f}"),
        (0.0, "FFL 0"),
    ):
        yy = sy(y_mm)
        parts.append(
            f'<line x1="{sx(wall_len):.1f}" y1="{yy:.1f}" x2="{rx + 6:.1f}" y2="{yy:.1f}" '
            'stroke="#64748b" stroke-width="0.6" stroke-dasharray="2 2"/>'
            f'<text class="dim" x="{rx + 10:.1f}" y="{yy + 3:.1f}">{lbl}</text>'
        )

    parts.append("</svg>")
    svg = "\n".join(parts)
    if out_path is not None:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(svg, encoding="utf-8")
    return svg


def build_demo_wainscoting_elevation() -> WainscotingElevationPlan:
    """Clean-room 6,200 mm residential feature wall passing Gate G28 with auto-culled narrow piers."""
    raw = WainscotingElevationPlan(
        project_id="archlux-demo-wainscoting-01",
        title="Clean-Room European Living Elevation — Golden-Ratio Wainscoting & Pier Culling",
        wall_height_mm=3000.0,
        skirting_height_mm=120.0,
        skirting_thickness_mm=18.0,
        cornice_height_mm=90.0,
        chair_rail_top_mm=compute_golden_chair_rail_top_mm(3000.0, 120.0, 90.0, 55.0),
        chair_rail_profile_mm=55.0,
        chair_rail_projection_mm=28.0,
        moulding_profile_mm=38.0,
        stile_margin_mm=100.0,
        rail_margin_mm=100.0,
        mullion_gap_mm=100.0,
        min_pier_width_mm=420.0,
        min_inner_cavity_mm=160.0,
        min_internal_corner_clearance_mm=80.0,
        min_external_corner_clearance_mm=90.0,
        min_casing_clearance_mm=75.0,
        min_skirting_gap_mm=80.0,
        piers=[
            WallPier(
                id="Pier_EntryReturn",
                label="Entry Narrow Return",
                x_start_mm=0.0,
                width_mm=310.0,
                left_edge_kind="internal_corner",
                right_edge_kind="door_casing",
            ),
            WallPier(
                id="Pier_SofaMain",
                label="Main Feature Bay",
                x_start_mm=1260.0,
                width_mm=2680.0,
                left_edge_kind="door_casing",
                right_edge_kind="window_casing",
            ),
            WallPier(
                id="Pier_WindowCorner",
                label="Window Narrow Jamb",
                x_start_mm=5340.0,
                width_mm=260.0,
                left_edge_kind="window_casing",
                right_edge_kind="external_corner",
            ),
            WallPier(
                id="Pier_SideReturn",
                label="Return Wing",
                x_start_mm=5600.0,
                width_mm=600.0,
                left_edge_kind="external_corner",
                right_edge_kind="internal_corner",
            ),
        ],
        openings=[
            WallOpening(
                id="Door_Entry",
                kind="door",
                label="Entry Door",
                x_start_mm=310.0,
                width_mm=950.0,
                sill_mm=0.0,
                head_mm=2150.0,
                casing_width_mm=70.0,
            ),
            WallOpening(
                id="Win_Terrace",
                kind="window",
                label="Terrace Window",
                x_start_mm=3940.0,
                width_mm=1400.0,
                sill_mm=450.0,
                head_mm=2400.0,
                casing_width_mm=60.0,
            ),
        ],
    )
    return partition_wainscoting_elevation(raw, auto_cull=True, align_golden_chair_rail=True)


__all__ = [
    "GOLDEN_RATIO",
    "VALID_EDGE_KINDS",
    "VALID_TIERS",
    "MouldingFrame",
    "WallOpening",
    "WallPier",
    "WainscotingElevationPlan",
    "compute_golden_chair_rail_top_mm",
    "required_edge_clearance_mm",
    "solve_golden_column_count",
    "partition_wainscoting_elevation",
    "audit_wainscoting_elevation",
    "export_wainscoting_svg",
    "build_demo_wainscoting_elevation",
]
