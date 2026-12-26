"""
ArchLux Perpendicular Architectural MEP Symbol Geometry & ST Malaysia Compliance
================================================================================

Clean-room MIT module for 2D architectural electrical / ELV / wet-area layout
drafting and deterministic verification (Gate ``G27_PERPENDICULAR_MEP_SYMBOLS``):

1. **90° Outward-Normal Wall / Cabinet Snap (``─∩(N)┼─``)**:
   Every outlet, switch, Cat6 data point, and 20A isolator snaps to its host
   structural wall or joinery cabinet face and projects strictly along the
   surface's unit outward normal ``(nx, ny)`` into the room interior.
2. **Strictly ``0°`` Upright Quantity & Code Labels**:
   Gang counts ``(N)`` and standard codes (``13A``, ``T`` = Cat6 RJ45, ``W`` =
   Weatherproof IP54/IP65, ``AC`` = 20A/32A Air-Con Isolator, ``WH`` = 20A
   Water Heater DP Switch, ``SP`` = Spur, ``SW`` = Switch, ``BL`` = Doorbell)
   are always placed upright at ``0°`` rotation (never inverted or sideways).
3. **Existing vs. New Multi-Color Channel Isolation**:
   Enforces strict status-to-layer/color channel isolation (``existing``,
   ``new``, ``relocate``) so site electricians immediately distinguish existing
   retained points from new hacking/concealed runs.
4. **Non-Crossing Local Circuits & Symbol Clearance**:
   Detects proper mid-span crossings between local circuit branches and flags
   colliding distinct outlets closer than ``120 mm`` center-to-center.
5. **ST Malaysia / MS IEC 60364 Wet-Zone Clearance**:
   Enforces ``>= 300 mm`` minimum horizontal clearance from sinks, basins,
   taps, and hobs for standard non-weatherproof outlets, and ``>= 600 mm``
   (or explicit ``W`` IP54+ weatherproof rating) around shower/bath wet zones.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Sequence
from xml.sax.saxutils import escape

VALID_POINT_CODES: frozenset[str] = frozenset(
    {"13A", "T", "W", "AC", "WH", "SP", "SW", "BL", "DB"}
)

VALID_STATUSES: frozenset[str] = frozenset({"existing", "new", "relocate"})

STATUS_LAYER_SPEC: dict[str, dict[str, str]] = {
    "existing": {
        "layer": "04_MEP_EXISTING",
        "color_hex": "#64748B",
        "tag": "EX",
        "label": "Existing Retained",
    },
    "new": {
        "layer": "04_MEP_NEW",
        "color_hex": "#D93A1C",
        "tag": "NEW",
        "label": "New Concealed",
    },
    "relocate": {
        "layer": "04_MEP_RELOCATE",
        "color_hex": "#D97706",
        "tag": "REL",
        "label": "Relocate",
    },
}

CODE_CATEGORY: dict[str, str] = {
    "13A": "power_13a",
    "SP": "power_13a",
    "T": "data_cat6",
    "W": "wet_ip54",
    "AC": "heavy_20a",
    "WH": "heavy_20a",
    "DB": "heavy_20a",
    "SW": "lighting",
    "BL": "lighting",
}


@dataclass(frozen=True)
class HostSegment:
    """A straight architectural wall or cabinet face in millimeters (XY plan)."""

    id: str
    x0_mm: float
    y0_mm: float
    x1_mm: float
    y1_mm: float
    outward_nx: float
    outward_ny: float
    host_kind: str = "wall"  # "wall" | "cabinet"
    thickness_mm: float = 150.0

    def length_mm(self) -> float:
        return math.hypot(self.x1_mm - self.x0_mm, self.y1_mm - self.y0_mm)

    def unit_tangent(self) -> tuple[float, float]:
        ln = max(self.length_mm(), 1e-6)
        return ((self.x1_mm - self.x0_mm) / ln, (self.y1_mm - self.y0_mm) / ln)

    def unit_normal(self) -> tuple[float, float]:
        ln = math.hypot(self.outward_nx, self.outward_ny)
        if ln < 1e-6:
            tx, ty = self.unit_tangent()
            return (-ty, tx)
        return (self.outward_nx / ln, self.outward_ny / ln)

    def point_at_t(self, t: float) -> tuple[float, float]:
        tc = max(0.0, min(1.0, float(t)))
        return (
            self.x0_mm + (self.x1_mm - self.x0_mm) * tc,
            self.y0_mm + (self.y1_mm - self.y0_mm) * tc,
        )

    def project_xy(self, x_mm: float, y_mm: float) -> tuple[float, float, float, float]:
        """Return ``(proj_x, proj_y, t_clamped, signed_normal_dist_mm)``."""
        dx = self.x1_mm - self.x0_mm
        dy = self.y1_mm - self.y0_mm
        l2 = max(dx * dx + dy * dy, 1e-6)
        t = max(0.0, min(1.0, ((x_mm - self.x0_mm) * dx + (y_mm - self.y0_mm) * dy) / l2))
        px = self.x0_mm + dx * t
        py = self.y0_mm + dy * t
        nx, ny = self.unit_normal()
        signed_d = (x_mm - px) * nx + (y_mm - py) * ny
        return (px, py, t, signed_d)


@dataclass(frozen=True)
class WetFixture:
    """Axis-aligned wet-area fixture footprint in millimeters."""

    id: str
    kind: str  # "sink" | "basin" | "hob" | "shower" | "bath" | "tap" | "washer"
    x0_mm: float
    y0_mm: float
    x1_mm: float
    y1_mm: float
    min_clearance_mm: float = 300.0  # ST Malaysia baseline >= 300mm (600mm for shower/bath)

    def effective_min_clearance_mm(self) -> float:
        if self.kind.lower() in {"shower", "bath"}:
            return max(float(self.min_clearance_mm), 600.0)
        return max(float(self.min_clearance_mm), 300.0)

    def distance_to_point_mm(self, x_mm: float, y_mm: float) -> float:
        cx = max(self.x0_mm, min(x_mm, self.x1_mm))
        cy = max(self.y0_mm, min(y_mm, self.y1_mm))
        return math.hypot(x_mm - cx, y_mm - cy)


@dataclass
class ElectricalPoint:
    """One architectural electrical/ELV point anchored to a wall or cabinet face."""

    id: str
    host_id: str
    x_mm: float
    y_mm: float
    code: str  # "13A" | "T" | "W" | "AC" | "WH" | "SP" | "SW" | "BL" | "DB"
    gangs: int = 1
    status: str = "new"  # "existing" | "new" | "relocate"
    mounting_height_mm: float = 300.0
    normal_angle_deg: float | None = None
    label_rotation_deg: float = 0.0
    layer: str | None = None
    circuit_id: str = "C1"
    room: str = "living"
    ip_rating: str = "IP20"
    note: str = ""

    def formatted_label(self) -> str:
        c = self.code.upper()
        if c == "T":
            return f"{self.gangs}x T" if self.gangs > 1 else "T"
        if c == "W":
            return f"{self.gangs}x W" if self.gangs > 1 else "W"
        if c in {"AC", "WH"}:
            return f"{c} 20A" if self.gangs == 1 else f"{self.gangs}x {c}"
        if c == "13A":
            return f"{self.gangs}x 13A" if self.gangs > 1 else "13A"
        return f"{self.gangs}x {c}" if self.gangs > 1 else c

    def expected_layer(self) -> str:
        spec = STATUS_LAYER_SPEC.get(self.status.lower(), STATUS_LAYER_SPEC["new"])
        return spec["layer"]

    def is_weatherproof(self) -> bool:
        if self.code.upper() == "W":
            return True
        ip = self.ip_rating.upper().strip()
        if ip.startswith("IP") and len(ip) >= 4 and ip[2:4].isdigit():
            return int(ip[2:4]) >= 44
        return False


@dataclass(frozen=True)
class LocalCircuitRun:
    """A 2D local circuit branch polyline connecting points in a room (mm)."""

    id: str
    circuit_id: str
    status: str  # "existing" | "new" | "relocate"
    category: str  # "power_13a" | "heavy_20a" | "data_cat6" | "lighting"
    waypoints_mm: tuple[tuple[float, float], ...]


@dataclass
class ElectricalLayoutPlan:
    """Single-source 2D architectural electrical layout in millimeters."""

    project_id: str
    title: str
    hosts: list[HostSegment] = field(default_factory=list)
    points: list[ElectricalPoint] = field(default_factory=list)
    wet_fixtures: list[WetFixture] = field(default_factory=list)
    circuits: list[LocalCircuitRun] = field(default_factory=list)

    def host_map(self) -> dict[str, HostSegment]:
        return {h.id: h for h in self.hosts}

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "title": self.title,
            "hosts": [asdict(h) for h in self.hosts],
            "points": [asdict(p) for p in self.points],
            "wet_fixtures": [asdict(w) for w in self.wet_fixtures],
            "circuits": [
                {
                    "id": c.id,
                    "circuit_id": c.circuit_id,
                    "status": c.status,
                    "category": c.category,
                    "waypoints_mm": [list(pt) for pt in c.waypoints_mm],
                }
                for c in self.circuits
            ],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ElectricalLayoutPlan":
        return cls(
            project_id=str(data.get("project_id", "archlux-mep")),
            title=str(data.get("title", "Architectural Electrical Layout")),
            hosts=[HostSegment(**h) for h in data.get("hosts", [])],
            points=[ElectricalPoint(**p) for p in data.get("points", [])],
            wet_fixtures=[WetFixture(**w) for w in data.get("wet_fixtures", [])],
            circuits=[
                LocalCircuitRun(
                    id=str(c["id"]),
                    circuit_id=str(c.get("circuit_id", "C1")),
                    status=str(c.get("status", "new")),
                    category=str(c.get("category", "power_13a")),
                    waypoints_mm=tuple((float(pt[0]), float(pt[1])) for pt in c.get("waypoints_mm", [])),
                )
                for c in data.get("circuits", [])
            ],
        )

    def save_json(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        return p

    @classmethod
    def load_json(cls, path: str | Path) -> "ElectricalLayoutPlan":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_dict(raw)


# ---------------------------------------------------------------------------
# Perpendicular Symbol Geometry (`─∩(N)┼─`) & Upright 0° Label Builder
# ---------------------------------------------------------------------------


def _angle_diff_deg(a: float, b: float) -> float:
    d = (float(a) - float(b) + 180.0) % 360.0 - 180.0
    return abs(d)


def snap_point_to_host(point: ElectricalPoint, host: HostSegment) -> ElectricalPoint:
    """Snap a point onto its host wall/cabinet face with exact 90° outward normal & 0° upright label."""
    px, py, _, _ = host.project_xy(point.x_mm, point.y_mm)
    nx, ny = host.unit_normal()
    norm_deg = round(math.degrees(math.atan2(ny, nx)) % 360.0, 3)
    return ElectricalPoint(
        id=point.id,
        host_id=host.id,
        x_mm=round(px, 2),
        y_mm=round(py, 2),
        code=point.code.upper(),
        gangs=int(point.gangs),
        status=point.status.lower(),
        mounting_height_mm=float(point.mounting_height_mm),
        normal_angle_deg=norm_deg,
        label_rotation_deg=0.0,
        layer=STATUS_LAYER_SPEC.get(point.status.lower(), STATUS_LAYER_SPEC["new"])["layer"],
        circuit_id=point.circuit_id,
        room=point.room,
        ip_rating=point.ip_rating,
        note=point.note,
    )


def snap_layout_perpendicular(plan: ElectricalLayoutPlan) -> ElectricalLayoutPlan:
    """Return a clean copy of ``plan`` with every point snapped perpendicular to its host."""
    hmap = plan.host_map()
    snapped_pts = [
        snap_point_to_host(pt, hmap[pt.host_id]) if pt.host_id in hmap else pt
        for pt in plan.points
    ]
    return ElectricalLayoutPlan(
        project_id=plan.project_id,
        title=plan.title,
        hosts=list(plan.hosts),
        points=snapped_pts,
        wet_fixtures=list(plan.wet_fixtures),
        circuits=list(plan.circuits),
    )


def generate_perpendicular_symbol_geometry(
    point: ElectricalPoint,
    host: HostSegment,
    *,
    stem_mm: float = 90.0,
    arc_radius_mm: float = 55.0,
    label_offset_mm: float = 210.0,
) -> dict[str, Any]:
    """
    Generate exact 2D millimeter vector geometry for the architectural
    perpendicular electrical symbol ``─∩(N)┼─`` projecting 90° along the host
    wall/cabinet outward normal, paired with a strictly ``0°`` upright label.
    """
    nx, ny = host.unit_normal()
    if point.normal_angle_deg is not None:
        rad = math.radians(point.normal_angle_deg)
        ux, uy = math.cos(rad), math.sin(rad)
    else:
        ux, uy = nx, ny
    # Right-hand tangent perpendicular to symbol axis
    tx, ty = -uy, ux

    bx, by = float(point.x_mm), float(point.y_mm)
    # Wall mounting bar (─) flush on the wall face
    bar_half = arc_radius_mm * 0.72
    base_bar = (
        (round(bx - tx * bar_half, 2), round(by - ty * bar_half, 2)),
        (round(bx + tx * bar_half, 2), round(by + ty * bar_half, 2)),
    )
    # Perpendicular stem projecting into room interior
    sx, sy = bx + ux * stem_mm, by + uy * stem_mm
    stem = ((round(bx, 2), round(by, 2)), (round(sx, 2), round(sy, 2)))

    # Arch dome (∩) centered at stem tip, opening back toward host wall
    arc_pts: list[tuple[float, float]] = []
    for k in range(13):
        theta = -math.pi * 0.5 + (math.pi * k / 12.0)
        px = sx + (ux * math.cos(theta) + tx * math.sin(theta)) * arc_radius_mm
        py = sy + (uy * math.cos(theta) + ty * math.sin(theta)) * arc_radius_mm
        arc_pts.append((round(px, 2), round(py, 2)))

    # Crossbar / gang ticks (┼) spaced cleanly along the perpendicular stem
    ticks: list[tuple[tuple[float, float], tuple[float, float]]] = []
    n_ticks = max(1, min(int(point.gangs), 4))
    for i in range(n_ticks):
        frac = 0.36 + (0.44 * (i + 1) / (n_ticks + 1))
        cx = bx + ux * (stem_mm * frac)
        cy = by + uy * (stem_mm * frac)
        th = arc_radius_mm * 0.65
        ticks.append(
            (
                (round(cx - tx * th, 2), round(cy - ty * th, 2)),
                (round(cx + tx * th, 2), round(cy + ty * th, 2)),
            )
        )

    # Strictly 0° upright label anchor offset past the symbol head
    lx = bx + ux * label_offset_mm
    ly = by + uy * label_offset_mm
    spec = STATUS_LAYER_SPEC.get(point.status.lower(), STATUS_LAYER_SPEC["new"])

    return {
        "point_id": point.id,
        "host_id": host.id,
        "code": point.code.upper(),
        "gangs": int(point.gangs),
        "status": point.status.lower(),
        "layer": point.layer or spec["layer"],
        "color_hex": spec["color_hex"],
        "normal_vec": [round(ux, 5), round(uy, 5)],
        "host_outward_normal": [round(nx, 5), round(ny, 5)],
        "base_bar_mm": base_bar,
        "stem_mm": stem,
        "arch_polyline_mm": arc_pts,
        "gang_ticks_mm": ticks,
        "label_text": point.formatted_label(),
        "label_anchor_mm": [round(lx, 2), round(ly, 2)],
        "label_rotation_deg": round(float(point.label_rotation_deg), 3),
    }


# ---------------------------------------------------------------------------
# Deterministic Geometry & ST Malaysia Wet-Zone Auditors (Used by Gate G27)
# ---------------------------------------------------------------------------


def segments_properly_intersect(
    a0: tuple[float, float],
    a1: tuple[float, float],
    b0: tuple[float, float],
    b1: tuple[float, float],
    *,
    eps: float = 1e-3,
) -> bool:
    """
    Return True iff 2D line segments ``a0->a1`` and ``b0->b1`` cross strictly
    in their interiors (shared endpoints at circuit junctions return False).
    """
    # Allow shared junction endpoints
    for pa in (a0, a1):
        for pb in (b0, b1):
            if math.hypot(pa[0] - pb[0], pa[1] - pb[1]) <= max(eps, 2.0):
                return False

    def _orient(p: tuple[float, float], q: tuple[float, float], r: tuple[float, float]) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    o1 = _orient(a0, a1, b0)
    o2 = _orient(a0, a1, b1)
    o3 = _orient(b0, b1, a0)
    o4 = _orient(b0, b1, a1)
    return (o1 * o2 < -eps) and (o3 * o4 < -eps)


def audit_electrical_layout(
    plan: ElectricalLayoutPlan,
    *,
    max_normal_angle_dev_deg: float = 2.0,
    max_host_snap_offset_mm: float = 25.0,
    max_label_rotation_deg: float = 0.5,
    min_symbol_spacing_mm: float = 120.0,
    min_wet_clearance_mm: float = 300.0,
) -> dict[str, Any]:
    """
    Run deterministic G27 perpendicular-symbol, label-orientation, status-layer,
    non-crossing circuit, symbol-collision, and ST Malaysia wet-zone checks.
    """
    hmap = plan.host_map()
    issues: list[dict[str, Any]] = []
    symbols: list[dict[str, Any]] = []

    def _add(rule: str, target: str, message: str, observed: Any, threshold: Any) -> None:
        issues.append(
            {
                "rule": rule,
                "target": target,
                "message": message,
                "observed": observed,
                "threshold": threshold,
            }
        )

    for pt in plan.points:
        code = pt.code.upper()
        status = pt.status.lower()
        if code not in VALID_POINT_CODES:
            _add("valid_code", pt.id, f"Unknown electrical code '{pt.code}'.", pt.code, sorted(VALID_POINT_CODES))
        if int(pt.gangs) < 1:
            _add("valid_gangs", pt.id, "Outlet gang count must be >= 1.", pt.gangs, ">= 1")
        if status not in VALID_STATUSES:
            _add("valid_status", pt.id, f"Unknown status '{pt.status}'.", pt.status, sorted(VALID_STATUSES))

        # Status vs Layer channel isolation (Existing vs New)
        expected_layer = pt.expected_layer()
        if pt.layer is not None and pt.layer != expected_layer:
            _add(
                "channel_isolation",
                pt.id,
                f"Status '{status}' point placed on mismatched layer '{pt.layer}' (expected '{expected_layer}').",
                {"status": status, "layer": pt.layer},
                expected_layer,
            )

        # Strictly 0° upright label rotation
        rot_err = _angle_diff_deg(pt.label_rotation_deg, 0.0)
        if rot_err > max_label_rotation_deg:
            _add(
                "upright_label",
                pt.id,
                "Symbol quantity/code label must stay strictly upright at 0 deg.",
                round(pt.label_rotation_deg, 2),
                f"<= {max_label_rotation_deg} deg",
            )

        # Host snap & 90° outward-normal perpendicularity
        host = hmap.get(pt.host_id)
        if host is None:
            _add("host_exists", pt.id, f"Host wall/cabinet '{pt.host_id}' not found.", pt.host_id, "existing host_id")
        else:
            px, py, _, _ = host.project_xy(pt.x_mm, pt.y_mm)
            snap_dist = math.hypot(pt.x_mm - px, pt.y_mm - py)
            if snap_dist > max_host_snap_offset_mm:
                _add(
                    "host_snap",
                    pt.id,
                    f"Electrical symbol sits {snap_dist:.1f} mm off host '{host.id}' face.",
                    round(snap_dist, 2),
                    f"<= {max_host_snap_offset_mm} mm",
                )
            nx, ny = host.unit_normal()
            expected_deg = math.degrees(math.atan2(ny, nx)) % 360.0
            if pt.normal_angle_deg is not None:
                ang_err = _angle_diff_deg(pt.normal_angle_deg, expected_deg)
                if ang_err > max_normal_angle_dev_deg:
                    _add(
                        "perpendicular_normal",
                        pt.id,
                        f"Symbol orientation deviates {ang_err:.1f} deg from host '{host.id}' 90 deg outward normal.",
                        {"symbol_deg": round(pt.normal_angle_deg, 2), "host_normal_deg": round(expected_deg, 2), "delta_deg": round(ang_err, 2)},
                        f"<= {max_normal_angle_dev_deg} deg",
                    )
            symbols.append(generate_perpendicular_symbol_geometry(pt, host))

        # ST Malaysia / MS IEC 60364 wet-zone horizontal clearance check
        for wf in plan.wet_fixtures:
            dist_mm = wf.distance_to_point_mm(pt.x_mm, pt.y_mm)
            req_mm = max(min_wet_clearance_mm, wf.effective_min_clearance_mm())
            if wf.kind.lower() in {"shower", "bath"}:
                if dist_mm < req_mm and not pt.is_weatherproof():
                    _add(
                        "st_wet_zone_clearance",
                        f"{pt.id}:{wf.id}",
                        f"Non-weatherproof '{code}' point is {dist_mm:.0f} mm from {wf.kind} '{wf.id}' (ST Malaysia requires >= {req_mm:.0f} mm or IP54+ W).",
                        round(dist_mm, 1),
                        f">= {req_mm:.0f} mm or W/IP44+",
                    )
            else:
                if dist_mm < req_mm and not pt.is_weatherproof():
                    _add(
                        "st_wet_zone_clearance",
                        f"{pt.id}:{wf.id}",
                        f"Point '{code}' is {dist_mm:.0f} mm from wet fixture '{wf.id}' (ST Malaysia requires >= {req_mm:.0f} mm clearance).",
                        round(dist_mm, 1),
                        f">= {req_mm:.0f} mm",
                    )

    # Symbol-to-symbol collision check (distinct symbols too close)
    pts = plan.points
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            d_mm = math.hypot(pts[i].x_mm - pts[j].x_mm, pts[i].y_mm - pts[j].y_mm)
            if d_mm < min_symbol_spacing_mm:
                _add(
                    "symbol_collision",
                    f"{pts[i].id}<->{pts[j].id}",
                    f"Symbols '{pts[i].id}' and '{pts[j].id}' overlap ({d_mm:.1f} mm < {min_symbol_spacing_mm:.0f} mm).",
                    round(d_mm, 1),
                    f">= {min_symbol_spacing_mm:.0f} mm",
                )

    # Local circuit non-crossing check across all branch segments
    segs: list[tuple[str, tuple[float, float], tuple[float, float]]] = []
    for run in plan.circuits:
        wpts = run.waypoints_mm
        for k in range(len(wpts) - 1):
            segs.append((run.id, wpts[k], wpts[k + 1]))
    for i in range(len(segs)):
        r1, a0, a1 = segs[i]
        for j in range(i + 1, len(segs)):
            r2, b0, b1 = segs[j]
            if r1 == r2:
                continue
            if segments_properly_intersect(a0, a1, b0, b1):
                _add(
                    "circuit_crossing",
                    f"{r1}x{r2}",
                    f"Local circuit runs '{r1}' and '{r2}' cross mid-span.",
                    {"run_a": r1, "run_b": r2},
                    "0 mid-span crossings",
                )

    counts_by_status = {
        s: sum(1 for p in plan.points if p.status.lower() == s)
        for s in ("existing", "new", "relocate")
    }
    return {
        "project_id": plan.project_id,
        "passed": len(issues) == 0,
        "point_count": len(plan.points),
        "host_count": len(plan.hosts),
        "wet_fixture_count": len(plan.wet_fixtures),
        "circuit_count": len(plan.circuits),
        "counts_by_status": counts_by_status,
        "violation_count": len(issues),
        "violations": issues,
        "symbols": symbols,
    }


# ---------------------------------------------------------------------------
# Clean-Room Swiss-Minimalist Vector SVG Exporter
# ---------------------------------------------------------------------------


def export_electrical_layout_svg(
    plan: ElectricalLayoutPlan,
    out_svg: str | Path | None = None,
    *,
    width_px: int = 1120,
    pad_mm: float = 420.0,
) -> str:
    """
    Export a crisp Swiss-minimalist architectural MEP plan SVG featuring:
      * Host walls & cabinet panels
      * Hatched blue ST Malaysia wet-zone fixtures + 300 mm safety halo
      * Non-crossing local circuit branches
      * True 90° outward-normal ``─∩(N)┼─`` symbols color-coded by Existing/New
      * Strictly ``0°`` upright quantity & code labels
    """
    all_x = [v for h in plan.hosts for v in (h.x0_mm, h.x1_mm)] + [p.x_mm for p in plan.points]
    all_y = [v for h in plan.hosts for v in (h.y0_mm, h.y1_mm)] + [p.y_mm for p in plan.points]
    min_x = (min(all_x) if all_x else 0.0) - pad_mm
    max_x = (max(all_x) if all_x else 5000.0) + pad_mm
    min_y = (min(all_y) if all_y else 0.0) - pad_mm
    max_y = (max(all_y) if all_y else 4000.0) + pad_mm

    span_x = max(max_x - min_x, 1000.0)
    span_y = max(max_y - min_y, 1000.0)
    scale = float(width_px - 80) / span_x
    header_px = 58
    height_px = int(round(span_y * scale)) + header_px + 54

    def sx(x_mm: float) -> float:
        return 40.0 + (x_mm - min_x) * scale

    def sy(y_mm: float) -> float:
        return header_px + (max_y - y_mm) * scale

    hmap = plan.host_map()
    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width_px} {height_px}" '
        f'width="{width_px}" height="{height_px}" style="background:#ffffff;font-family:Inter,Helvetica,Arial,sans-serif">',
        f'<text x="40" y="28" font-size="15" font-weight="700" fill="#111111">{escape(plan.title)}</text>',
        '<text x="40" y="44" font-size="10.5" font-family="ui-monospace,Menlo,monospace" fill="#6b7280">'
        'ARCHLUX PERPENDICULAR MEP SYMBOLS (G27) · 90° OUTWARD NORMAL · 0° UPRIGHT LABELS · ST MALAYSIA >=300MM WET CLEARANCE</text>',
        f'<line x1="40" y1="52" x2="{width_px - 40}" y2="52" stroke="#111111" stroke-width="0.75"/>',
    ]

    # Wet fixtures + 300mm ST clearance dashed envelope
    for wf in plan.wet_fixtures:
        clr = wf.effective_min_clearance_mm()
        x0, y0 = sx(wf.x0_mm), sy(wf.y1_mm)
        rw, rh = (wf.x1_mm - wf.x0_mm) * scale, (wf.y1_mm - wf.y0_mm) * scale
        parts.append(
            f'<rect x="{sx(wf.x0_mm - clr):.1f}" y="{sy(wf.y1_mm + clr):.1f}" '
            f'width="{(wf.x1_mm - wf.x0_mm + 2 * clr) * scale:.1f}" height="{(wf.y1_mm - wf.y0_mm + 2 * clr) * scale:.1f}" '
            f'fill="rgba(14,165,233,0.06)" stroke="#0284c7" stroke-width="0.8" stroke-dasharray="4 3"/>'
        )
        parts.append(
            f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{rw:.1f}" height="{rh:.1f}" '
            f'fill="rgba(14,165,233,0.16)" stroke="#0284c7" stroke-width="1.2"/>'
        )
        parts.append(
            f'<text x="{x0 + rw * 0.5:.1f}" y="{y0 + rh * 0.5 + 3:.1f}" text-anchor="middle" '
            f'font-size="9.5" font-family="ui-monospace,Menlo,monospace" fill="#0369a1">{escape(wf.kind.upper())} ({int(clr)}mm)</text>'
        )

    # Host walls & cabinets
    for h in plan.hosts:
        sw = max(2.0, (h.thickness_mm * scale) * (0.45 if h.host_kind == "wall" else 0.30))
        col = "#111111" if h.host_kind == "wall" else "#78716c"
        dash = "" if h.host_kind == "wall" else ' stroke-dasharray="6 3"'
        parts.append(
            f'<line x1="{sx(h.x0_mm):.1f}" y1="{sy(h.y0_mm):.1f}" x2="{sx(h.x1_mm):.1f}" y2="{sy(h.y1_mm):.1f}" '
            f'stroke="{col}" stroke-width="{sw:.1f}" stroke-linecap="square"{dash}/>'
        )

    # Local circuits
    for run in plan.circuits:
        if len(run.waypoints_mm) < 2:
            continue
        spec = STATUS_LAYER_SPEC.get(run.status.lower(), STATUS_LAYER_SPEC["new"])
        col = "#0284c7" if run.category == "data_cat6" else spec["color_hex"]
        pts_str = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in run.waypoints_mm)
        parts.append(
            f'<polyline points="{pts_str}" fill="none" stroke="{col}" stroke-width="1.05" '
            f'stroke-dasharray="5 3" opacity="0.72"/>'
        )

    # Perpendicular symbols + strictly 0° upright labels
    for pt in plan.points:
        host = hmap.get(pt.host_id)
        if host is None:
            continue
        sym = generate_perpendicular_symbol_geometry(pt, host)
        col = sym["color_hex"]
        if pt.code.upper() == "T":
            col = "#0284c7"
        elif pt.code.upper() in {"AC", "WH"}:
            col = "#4f46e5" if pt.status.lower() != "existing" else "#64748b"
        b0, b1 = sym["base_bar_mm"]
        s0, s1 = sym["stem_mm"]
        arc_d = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in sym["arch_polyline_mm"])
        parts.append(
            f'<g data-point="{escape(pt.id)}" data-status="{escape(pt.status)}">'
            f'<line x1="{sx(b0[0]):.1f}" y1="{sy(b0[1]):.1f}" x2="{sx(b1[0]):.1f}" y2="{sy(b1[1]):.1f}" stroke="{col}" stroke-width="1.8"/>'
            f'<line x1="{sx(s0[0]):.1f}" y1="{sy(s0[1]):.1f}" x2="{sx(s1[0]):.1f}" y2="{sy(s1[1]):.1f}" stroke="{col}" stroke-width="1.6"/>'
            f'<polyline points="{arc_d}" fill="none" stroke="{col}" stroke-width="1.6"/>'
        )
        for t0, t1 in sym["gang_ticks_mm"]:
            parts.append(
                f'<line x1="{sx(t0[0]):.1f}" y1="{sy(t0[1]):.1f}" x2="{sx(t1[0]):.1f}" y2="{sy(t1[1]):.1f}" stroke="{col}" stroke-width="1.4"/>'
            )
        lx, ly = sym["label_anchor_mm"]
        # Strictly 0° upright text (zero rotation transform)
        parts.append(
            f'<text x="{sx(lx):.1f}" y="{sy(ly) + 3.5:.1f}" text-anchor="middle" '
            f'font-size="10" font-weight="600" font-family="ui-monospace,Menlo,monospace" fill="{col}">'
            f'{escape(sym["label_text"])}</text></g>'
        )

    # Legend & 1000mm scale bar
    fy = height_px - 22
    parts.append(f'<line x1="40" y1="{fy - 14}" x2="{width_px - 40}" y2="{fy - 14}" stroke="#d1d5db" stroke-width="0.6"/>')
    parts.append(
        f'<text x="40" y="{fy}" font-size="10" font-family="ui-monospace,Menlo,monospace" fill="#111111">'
        'LEGEND:  ■ #64748B EXISTING   ■ #D93A1C NEW 13A/SW   ■ #0284C7 T=CAT6   ■ #4F46E5 20A AC/WH   ■ ST WET >=300MM</text>'
    )
    sb_w = 1000.0 * scale
    parts.append(
        f'<line x1="{width_px - 40 - sb_w:.1f}" y1="{fy - 3}" x2="{width_px - 40:.1f}" y2="{fy - 3}" stroke="#111111" stroke-width="2"/>'
        f'<text x="{width_px - 40 - sb_w * 0.5:.1f}" y="{fy + 10}" text-anchor="middle" font-size="9" font-family="ui-monospace,Menlo,monospace" fill="#374151">1,000 mm</text>'
    )
    parts.append("</svg>")
    svg_text = "\n".join(parts)
    if out_svg is not None:
        p = Path(out_svg)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(svg_text, encoding="utf-8")
    return svg_text


# ---------------------------------------------------------------------------
# Clean-Room Reference Electrical Layout Demo (Zero Client PII)
# ---------------------------------------------------------------------------


def build_demo_electrical_layout() -> ElectricalLayoutPlan:
    """
    Build a 100% clean-room reference architectural electrical layout (6.4 m x 4.4 m
    studio residence: Living + Kitchenette + Wet Bath) that passes Gate G27 with
    zero violations across Existing, New, Cat6 (T), Weatherproof (W), and 20A (AC/WH).
    """
    hosts = [
        HostSegment("W_North", 0.0, 4400.0, 6400.0, 4400.0, 0.0, -1.0, "wall", 150.0),
        HostSegment("W_South", 0.0, 0.0, 6400.0, 0.0, 0.0, 1.0, "wall", 150.0),
        HostSegment("W_West", 0.0, 0.0, 0.0, 4400.0, 1.0, 0.0, "wall", 150.0),
        HostSegment("W_East", 6400.0, 0.0, 6400.0, 4400.0, -1.0, 0.0, "wall", 150.0),
        HostSegment("W_BathDiv", 4400.0, 2200.0, 4400.0, 4400.0, -1.0, 0.0, "wall", 115.0),
        HostSegment("W_BathSouth", 4400.0, 2200.0, 6400.0, 2200.0, 0.0, 1.0, "wall", 115.0),
        HostSegment("Cab_TV_Console", 1100.0, 4050.0, 3400.0, 4050.0, 0.0, -1.0, "cabinet", 350.0),
    ]

    wet_fixtures = [
        WetFixture("WF_KitSink", "sink", 450.0, 0.0, 1250.0, 600.0, min_clearance_mm=300.0),
        WetFixture("WF_BathShower", "shower", 5350.0, 3250.0, 6400.0, 4400.0, min_clearance_mm=600.0),
        WetFixture("WF_BathBasin", "basin", 4500.0, 3750.0, 5100.0, 4400.0, min_clearance_mm=300.0),
    ]

    raw_points = [
        # Living TV Cabinet (New 2x 13A + New Cat6 T + Existing 13A)
        ElectricalPoint("P_TV_Power", "Cab_TV_Console", 1750.0, 4050.0, "13A", gangs=2, status="new", mounting_height_mm=450.0, circuit_id="C1_PWR", room="living"),
        ElectricalPoint("P_TV_Cat6", "Cab_TV_Console", 2250.0, 4050.0, "T", gangs=1, status="new", mounting_height_mm=450.0, circuit_id="C4_DATA", room="living"),
        ElectricalPoint("P_TV_Ex", "Cab_TV_Console", 2850.0, 4050.0, "13A", gangs=1, status="existing", mounting_height_mm=450.0, circuit_id="C0_EX", room="living"),
        # Living West Wall (Existing AC 20A high + New Sofa 2x 13A + Entry Light Switch)
        ElectricalPoint("P_Living_AC", "W_West", 0.0, 3500.0, "AC", gangs=1, status="existing", mounting_height_mm=2200.0, circuit_id="C2_20A", room="living"),
        ElectricalPoint("P_Sofa_Pwr", "W_West", 0.0, 1900.0, "13A", gangs=2, status="new", mounting_height_mm=350.0, circuit_id="C1_PWR", room="living"),
        # Kitchen South Wall (ST Malaysia >=300mm clear of sink x=450..1250!)
        ElectricalPoint("P_Kit_Counter1", "W_South", 1750.0, 0.0, "13A", gangs=2, status="new", mounting_height_mm=1150.0, circuit_id="C1_PWR", room="kitchen"),
        ElectricalPoint("P_Kit_Counter2", "W_South", 2500.0, 0.0, "13A", gangs=2, status="new", mounting_height_mm=1150.0, circuit_id="C1_PWR", room="kitchen"),
        ElectricalPoint("P_Kit_Hood", "W_South", 3350.0, 0.0, "SP", gangs=1, status="existing", mounting_height_mm=2100.0, circuit_id="C0_EX", room="kitchen"),
        # East Study/Dining Wall (Cat6 + Weatherproof Balcony/Utility Outlet)
        ElectricalPoint("P_Study_Cat6", "W_East", 6400.0, 1450.0, "T", gangs=2, status="new", mounting_height_mm=750.0, circuit_id="C4_DATA", room="study"),
        ElectricalPoint("P_Util_WP", "W_East", 6400.0, 650.0, "W", gangs=1, status="new", mounting_height_mm=1200.0, circuit_id="C1_PWR", room="utility", ip_rating="IP54"),
        # Bath South Partition (20A Water Heater DP Switch outside shower 600mm zone + Light Switch)
        ElectricalPoint("P_Bath_WH", "W_BathSouth", 4800.0, 2200.0, "WH", gangs=1, status="new", mounting_height_mm=1450.0, circuit_id="C3_20A", room="bath"),
        ElectricalPoint("P_Bath_SW", "W_BathDiv", 4400.0, 2750.0, "SW", gangs=2, status="existing", mounting_height_mm=1300.0, circuit_id="C5_LGT", room="living"),
    ]

    # Non-crossing local circuit branches (segregated power, 20A, and Cat6 runs)
    circuits = [
        LocalCircuitRun("R_PWR_WestSouth", "C1_PWR", "new", "power_13a", ((0.0, 1900.0), (1450.0, 1900.0), (1750.0, 950.0), (1750.0, 0.0), (2500.0, 0.0))),
        LocalCircuitRun("R_PWR_North", "C1_PWR", "new", "power_13a", ((1750.0, 4050.0), (1750.0, 3200.0), (950.0, 3200.0))),
        LocalCircuitRun("R_DATA_Cat6", "C4_DATA", "new", "data_cat6", ((2250.0, 4050.0), (2250.0, 2650.0), (3850.0, 2650.0), (3850.0, 1450.0), (6400.0, 1450.0))),
        LocalCircuitRun("R_HEAVY_WH", "C3_20A", "new", "heavy_20a", ((4800.0, 2200.0), (4800.0, 1850.0), (5850.0, 1850.0))),
    ]

    plan = ElectricalLayoutPlan(
        project_id="archlux-demo-mep-01",
        title="Clean-Room Studio Residence — Perpendicular Electrical & ELV Layout",
        hosts=hosts,
        points=raw_points,
        wet_fixtures=wet_fixtures,
        circuits=circuits,
    )
    return snap_layout_perpendicular(plan)
