"""
ArchLux Single-Source CAD DXF, Dimension-Chain Plan & BQ Engine (`archlux.cad_bq`)
==================================================================================

Zero-dependency clean-room architectural drafting & quantity-surveying toolkit
driven by the same ``ArchitecturalPlan`` + ``MEPLayout`` SSOT:

  1. **Standard Layered ASCII DXF (`export_plan_to_dxf`)**:
     Exports AutoCAD R2000/AC1015-compatible millimeter DXF with exact layers:
     ``01_SHELL``, ``02_FURNITURE``, ``03_LIGHTING_RCP``, ``04_ELECTRICAL_MEP``
     (plus 5 MEP sub-layers), and ``05_DIMENSIONS``.
  2. **Swiss-Minimalist Bilingual Dimension-Chain SVG (`render_plan_svg`)**:
     Clean editorial architectural vector plan (white paper, hairline dimension
     chains, door arcs, bilingual EN/中文 labels, optional 5-layer MEP toggle).
  3. **Automated Bill of Quantities (`compute_bill_of_quantities`)**:
     Deterministic takeoff of walls, floors, ceilings, custom joinery (lm & m2),
     doors/windows, and all 5 MEP conduit/pipe systems using generic open-source
     indicative international reference USD rates (zero private studio pricing).
  4. **G17 Triple Reconciliation Audit (`audit_plan_calibration_and_clearance`)**:
     Verifies scale calibration (<=1.5% error), dimension-chain closure,
     walkway clear passage (>=850mm), and door-leaf swing collision clearance.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from archlux.mep_router import MEP_SYSTEM_META, MEPLayout, route_mep_for_plan
from archlux.plan_schema import ArchitecturalPlan, DoorSpec, FurnitureSpec

STANDARD_CAD_LAYERS: dict[str, dict[str, Any]] = {
    "01_SHELL": {"aci": 7, "ltype": "CONTINUOUS", "desc": "Architectural walls, doors, windows"},
    "02_FURNITURE": {"aci": 8, "ltype": "CONTINUOUS", "desc": "Furniture and bespoke cabinetry"},
    "03_LIGHTING_RCP": {"aci": 2, "ltype": "DASHED", "desc": "Reflected ceiling plan downlights and cove LEDs"},
    "04_ELECTRICAL_MEP": {"aci": 1, "ltype": "CONTINUOUS", "desc": "MEP points and conduit overview"},
    "04_MEP_LIGHTING": {"aci": 2, "ltype": "CONTINUOUS", "desc": "Lighting circuit conduits"},
    "04_MEP_POWER": {"aci": 1, "ltype": "CONTINUOUS", "desc": "Power outlet trunks"},
    "04_MEP_DATA_ELV": {"aci": 4, "ltype": "DASHED", "desc": "Cat6A / fiber ELV runs"},
    "04_MEP_WATER": {"aci": 5, "ltype": "CONTINUOUS", "desc": "Hot and cold water supply pipes"},
    "04_MEP_DRAINAGE": {"aci": 3, "ltype": "DASHED", "desc": "Sloped gravity drainage pipes"},
    "05_DIMENSIONS": {"aci": 6, "ltype": "CONTINUOUS", "desc": "Outer dimension chains and bilingual room tags"},
}

# Generic international open-source indicative reference rates (USD) — NEVER private studio pricing!
GENERIC_INDICATIVE_USD_RATES: dict[str, tuple[str, float]] = {
    "wall_plaster_finish": ("m2", 42.0),
    "floor_oak_plank": ("m2", 115.0),
    "floor_travertine_tile": ("m2", 135.0),
    "ceiling_gypsum_matte": ("m2", 48.0),
    "cove_led_3000k": ("m", 38.0),
    "custom_joinery_linear": ("m", 680.0),
    "custom_joinery_wardrobe_m2": ("m2", 460.0),
    "interior_door_set": ("nos", 520.0),
    "exterior_glazing_m2": ("m2", 340.0),
    "mep_lighting_run": ("m", 18.0),
    "mep_power_run": ("m", 22.0),
    "mep_data_elv_run": ("m", 16.0),
    "mep_water_supply_run": ("m", 32.0),
    "mep_drainage_run": ("m", 44.0),
    "mep_point_fixture": ("nos", 45.0),
}


@dataclass
class BQLineItem:
    """Single deterministic Bill of Quantities line item."""

    code: str
    category: str
    description: str
    description_zh: str
    quantity: float
    unit: str
    unit_rate_usd: float
    subtotal_usd: float
    source_note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BQReport:
    """Complete quantity takeoff & indicative reference estimate derived from SSOT plan."""

    project_id: str
    title: str
    currency: str = "USD"
    disclaimer: str = "Indicative generic international reference estimate for open-source planning only; substitute local contractor rates before tender."
    total_floor_area_m2: float = 0.0
    items: list[BQLineItem] = field(default_factory=list)
    total_usd: float = 0.0
    mep_lengths_m: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "title": self.title,
            "currency": self.currency,
            "disclaimer": self.disclaimer,
            "total_floor_area_m2": self.total_floor_area_m2,
            "total_usd": self.total_usd,
            "mep_lengths_m": self.mep_lengths_m,
            "items": [i.to_dict() for i in self.items],
        }


# ---------------------------------------------------------------------------
# Pure-Python Clean-Room AutoCAD R2000 (AC1015) ASCII DXF Writer (mm units)
# ---------------------------------------------------------------------------
class _DXFBuilder:
    """Minimal, spec-compliant ASCII DXF writer (mm units, explicit layers)."""

    def __init__(self) -> None:
        self._entities: list[str] = []

    @staticmethod
    def _mm(v: float) -> float:
        return round(v * 1000.0, 2)

    def add_line(self, layer: str, x0: float, y0: float, x1: float, y1: float) -> None:
        self._entities.append(
            f"0\nLINE\n8\n{layer}\n"
            f"10\n{self._mm(x0)}\n20\n{self._mm(y0)}\n30\n0.0\n"
            f"11\n{self._mm(x1)}\n21\n{self._mm(y1)}\n31\n0.0\n"
        )

    def add_polyline(self, layer: str, pts: list[tuple[float, float]], closed: bool = False) -> None:
        if len(pts) < 2:
            return
        flag = 1 if closed else 0
        body = [f"0\nLWPOLYLINE\n8\n{layer}\n90\n{len(pts)}\n70\n{flag}\n"]
        for x, y in pts:
            body.append(f"10\n{self._mm(x)}\n20\n{self._mm(y)}\n")
        self._entities.append("".join(body))

    def add_circle(self, layer: str, cx: float, cy: float, r: float) -> None:
        self._entities.append(
            f"0\nCIRCLE\n8\n{layer}\n10\n{self._mm(cx)}\n20\n{self._mm(cy)}\n30\n0.0\n40\n{self._mm(r)}\n"
        )

    def add_arc(self, layer: str, cx: float, cy: float, r: float, a0_deg: float, a1_deg: float) -> None:
        self._entities.append(
            f"0\nARC\n8\n{layer}\n10\n{self._mm(cx)}\n20\n{self._mm(cy)}\n30\n0.0\n"
            f"40\n{self._mm(r)}\n50\n{round(a0_deg % 360.0, 2)}\n51\n{round(a1_deg % 360.0, 2)}\n"
        )

    def add_text(self, layer: str, x: float, y: float, height_m: float, text: str) -> None:
        safe = text.replace("\n", " ")
        self._entities.append(
            f"0\nTEXT\n8\n{layer}\n10\n{self._mm(x)}\n20\n{self._mm(y)}\n30\n0.0\n"
            f"40\n{self._mm(height_m)}\n1\n{safe}\n"
        )

    def add_dimension_bar(self, layer: str, x0: float, y0: float, x1: float, y1: float, text_offset_m: float = 0.14) -> None:
        """Draw architectural dimension line with extension ticks and millimeter measurement."""
        self.add_line(layer, x0, y0, x1, y1)
        dist = math.hypot(x1 - x0, y1 - y0)
        if dist < 1e-4:
            return
        tx, ty = (x1 - x0) / dist, (y1 - y0) / dist
        nx, ny = -ty, tx
        tick = 0.06
        for (px, py) in ((x0, y0), (x1, y1)):
            self.add_line(layer, px - nx * tick, py - ny * tick, px + nx * tick, py + ny * tick)
            # 45-degree architectural slash tick
            sx, sy = (tx + nx) * 0.045, (ty + ny) * 0.045
            self.add_line(layer, px - sx, py - sy, px + sx, py + sy)
        mx, my = 0.5 * (x0 + x1) + nx * text_offset_m, 0.5 * (y0 + y1) + ny * text_offset_m
        self.add_text(layer, mx - 0.18, my, 0.11, f"{int(round(dist * 1000))}")

    def build(self) -> str:
        layer_defs = []
        for lname, meta in STANDARD_CAD_LAYERS.items():
            layer_defs.append(
                f"0\nLAYER\n2\n{lname}\n70\n0\n62\n{meta['aci']}\n6\n{meta['ltype']}\n"
            )
        header = (
            "0\nSECTION\n2\nHEADER\n"
            "9\n$ACADVER\n1\nAC1015\n"
            "9\n$INSUNITS\n70\n4\n"
            "0\nENDSEC\n"
        )
        tables = (
            "0\nSECTION\n2\nTABLES\n"
            "0\nTABLE\n2\nLTYPE\n70\n2\n"
            "0\nLTYPE\n2\nCONTINUOUS\n70\n0\n3\nSolid line\n72\n65\n73\n0\n40\n0.0\n"
            "0\nLTYPE\n2\nDASHED\n70\n0\n3\nDashed __ __\n72\n65\n73\n2\n40\n300.0\n49\n180.0\n49\n-120.0\n"
            "0\nENDTAB\n"
            f"0\nTABLE\n2\nLAYER\n70\n{len(STANDARD_CAD_LAYERS)}\n"
            + "".join(layer_defs)
            + "0\nENDTAB\n0\nENDSEC\n"
        )
        entities = "0\nSECTION\n2\nENTITIES\n" + "".join(self._entities) + "0\nENDSEC\n0\nEOF\n"
        return header + tables + entities


def export_plan_to_dxf(
    plan: ArchitecturalPlan,
    out_path: str | Path,
    *,
    mep_layout: MEPLayout | None = None,
) -> Path:
    """Export standard 5-discipline layered ASCII `.dxf` (mm units) directly from SSOT plan."""
    mep = mep_layout or route_mep_for_plan(plan)
    dxf = _DXFBuilder()

    # 1. 01_SHELL — Double-line walls, door leaves + swing arcs, window triple-lines
    for w in plan.walls:
        L = max(w.length_m, 1e-6)
        nx, ny = -(w.y1 - w.y0) / L, (w.x1 - w.x0) / L
        ht = w.thickness_m * 0.5
        poly = [
            (w.x0 + nx * ht, w.y0 + ny * ht),
            (w.x1 + nx * ht, w.y1 + ny * ht),
            (w.x1 - nx * ht, w.y1 - ny * ht),
            (w.x0 - nx * ht, w.y0 - ny * ht),
        ]
        dxf.add_polyline("01_SHELL", poly, closed=True)

    for d in plan.doors:
        hx, hy = d.hinge_point
        lx, ly = d.latch_point
        nx, ny = d.swing_normal
        r = d.width_m
        # Draw open door leaf + quarter swing arc
        open_x, open_y = hx + nx * r, hy + ny * r
        dxf.add_line("01_SHELL", hx, hy, open_x, open_y)
        a_closed = math.degrees(math.atan2(ly - hy, lx - hx)) % 360.0
        a_open = math.degrees(math.atan2(open_y - hy, open_x - hx)) % 360.0
        diff = (a_open - a_closed) % 360.0
        if diff <= 180.0:
            dxf.add_arc("01_SHELL", hx, hy, r, a_closed, a_open)
        else:
            dxf.add_arc("01_SHELL", hx, hy, r, a_open, a_closed)

    for win in plan.windows:
        L = max(win.width_m, 1e-6)
        nx, ny = -(win.y1 - win.y0) / L, (win.x1 - win.x0) / L
        for off in (-0.04, 0.0, 0.04):
            dxf.add_line("01_SHELL", win.x0 + nx * off, win.y0 + ny * off, win.x1 + nx * off, win.y1 + ny * off)

    # 2. 02_FURNITURE — Rotated furniture/cabinetry footprints + labels
    for f in plan.furniture:
        rad = math.radians(f.rot_z_deg)
        c, s = math.cos(rad), math.sin(rad)
        hw, hd = f.width_m * 0.5, f.depth_m * 0.5
        corners = []
        for lx, ly in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)):
            corners.append((f.cx + lx * c - ly * s, f.cy + lx * s + ly * c))
        dxf.add_polyline("02_FURNITURE", corners, closed=True)
        dxf.add_text("02_FURNITURE", f.cx - hw * 0.6, f.cy, 0.09, f.name)

    # 3. 03_LIGHTING_RCP & 4. 04_ELECTRICAL_MEP (plus 5 sub-layers)
    for pt in mep.points:
        if pt.point_type in ("downlight_4000k", "cove_led_3000k"):
            dxf.add_circle("03_LIGHTING_RCP", pt.x, pt.y, 0.065)
            dxf.add_text("03_LIGHTING_RCP", pt.x + 0.09, pt.y, 0.07, f"{pt.id} {pt.kelvin or ''}K")
        else:
            dxf.add_circle("04_ELECTRICAL_MEP", pt.x, pt.y, 0.05)
            dxf.add_text("04_ELECTRICAL_MEP", pt.x + 0.08, pt.y, 0.065, f"{pt.id} H={int(pt.z*1000)}")

    for run in mep.runs:
        pts_2d = [(p[0], p[1]) for p in run.points_3d]
        dxf.add_polyline(run.layer, pts_2d, closed=False)
        dxf.add_polyline("04_ELECTRICAL_MEP", pts_2d, closed=False)

    # 5. 05_DIMENSIONS — Bilingual room annotations + outer millimeter dimension chains
    x0, y0, x1, y1 = plan.bounds_2d()
    for r in plan.rooms:
        rcx, rcy = r.center
        dxf.add_text("05_DIMENSIONS", rcx - 0.55, rcy + 0.10, 0.14, f"{r.name} ({r.area_m2:.1f} m2)")
        dxf.add_text("05_DIMENSIONS", rcx - 0.45, rcy - 0.12, 0.10, f"{int(r.width*1000)} x {int(r.depth*1000)} mm")

    # Overall exterior dimension chains (South + West + segmented bays)
    dxf.add_dimension_bar("05_DIMENSIONS", x0, y0 - 0.65, x1, y0 - 0.65, text_offset_m=-0.22)
    dxf.add_dimension_bar("05_DIMENSIONS", x0 - 0.65, y0, x0 - 0.65, y1, text_offset_m=0.16)
    for dc in plan.dimension_chains:
        if dc.axis == "x":
            cur = x0
            for seg in dc.segments_m:
                dxf.add_dimension_bar("05_DIMENSIONS", cur, y0 - 0.35, cur + seg, y0 - 0.35, text_offset_m=-0.16)
                cur += seg
        else:
            cur = y0
            for seg in dc.segments_m:
                dxf.add_dimension_bar("05_DIMENSIONS", x1 + 0.35, cur, x1 + 0.35, cur + seg, text_offset_m=0.14)
                cur += seg

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(dxf.build(), encoding="utf-8")
    return out


def render_plan_svg(
    plan: ArchitecturalPlan,
    *,
    mep_layout: MEPLayout | None = None,
    show_mep: bool = True,
    width_px: int = 1120,
) -> str:
    """Render a Swiss-minimalist bilingual architectural floorplan with dimension chains as pure SVG."""
    mep = mep_layout or route_mep_for_plan(plan)
    x0, y0, x1, y1 = plan.bounds_2d()
    margin = 1.25
    span_x = max(x1 - x0 + 2 * margin, 1.0)
    span_y = max(y1 - y0 + 2 * margin, 1.0)
    scale = width_px / span_x
    height_px = int(round(span_y * scale))

    def sx(x: float) -> float:
        return (x - (x0 - margin)) * scale

    def sy(y: float) -> float:
        # Flip Y so +Y North is UP on architectural sheet
        return ((y1 + margin) - y) * scale

    els: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width_px} {height_px}" width="{width_px}" height="{height_px}" style="background:#fff;font-family:Inter,-apple-system,sans-serif">',
        f'<text x="28" y="34" font-size="16" font-weight="600" fill="#111">{plan.title} · {plan.title_zh}</text>',
        f'<text x="28" y="54" font-size="11" fill="#666" font-family="ui-monospace,monospace">TOTAL {plan.total_floor_area_m2():.2f} m² · MILLIMETER DIMENSION CHAINS · ARCHLUX SSOT</text>',
    ]

    # Room fills
    for r in plan.rooms:
        rx, ry = sx(min(r.x0, r.x1)), sy(max(r.y0, r.y1))
        rw, rh = r.width * scale, r.depth * scale
        fill = "#F4F6F8" if r.is_wet_zone else "#FAF8F5"
        els.append(f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}" fill="{fill}" stroke="none"/>')

    # Furniture footprints
    for f in plan.furniture:
        bx0, by0, bx1, by1 = f.bbox_2d()
        fx, fy = sx(bx0), sy(by1)
        fw, fh = (bx1 - bx0) * scale, (by1 - by0) * scale
        fill = "#EDE6DC" if f.is_custom_joinery else "#FFFFFF"
        stroke = "#786C5E" if f.is_custom_joinery else "#8C8C8C"
        els.append(f'<rect x="{fx:.1f}" y="{fy:.1f}" width="{fw:.1f}" height="{fh:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="1"/>')
        els.append(f'<text x="{fx + fw/2:.1f}" y="{fy + fh/2 + 3:.1f}" font-size="9" text-anchor="middle" fill="#555">{f.label_zh}</text>')

    # Walls
    for w in plan.walls:
        sw = max(2.0, w.thickness_m * scale)
        els.append(
            f'<line x1="{sx(w.x0):.1f}" y1="{sy(w.y0):.1f}" x2="{sx(w.x1):.1f}" y2="{sy(w.y1):.1f}" stroke="#141414" stroke-width="{sw:.1f}" stroke-linecap="square"/>'
        )

    # Windows
    for win in plan.windows:
        els.append(
            f'<line x1="{sx(win.x0):.1f}" y1="{sy(win.y0):.1f}" x2="{sx(win.x1):.1f}" y2="{sy(win.y1):.1f}" stroke="#38BDF8" stroke-width="4"/>'
        )

    # Door swing arcs
    for d in plan.doors:
        hx, hy = d.hinge_point
        nx, ny = d.swing_normal
        ox, oy = hx + nx * d.width_m, hy + ny * d.width_m
        els.append(f'<line x1="{sx(d.x0):.1f}" y1="{sy(d.y0):.1f}" x2="{sx(d.x1):.1f}" y2="{sy(d.y1):.1f}" stroke="#fff" stroke-width="{max(4.0, 0.18*scale):.1f}"/>')
        els.append(f'<line x1="{sx(hx):.1f}" y1="{sy(hy):.1f}" x2="{sx(ox):.1f}" y2="{sy(oy):.1f}" stroke="#111" stroke-width="1.5"/>')
        lx, ly = d.latch_point
        r_px = d.width_m * scale
        els.append(
            f'<path d="M {sx(lx):.1f} {sy(ly):.1f} A {r_px:.1f} {r_px:.1f} 0 0 0 {sx(ox):.1f} {sy(oy):.1f}" fill="none" stroke="#999" stroke-width="1" stroke-dasharray="3 3"/>'
        )

    # Optional 5-layer MEP runs
    if show_mep:
        for run in mep.runs:
            col = MEP_SYSTEM_META[run.system]["color_hex"]
            pts_str = " ".join(f"{sx(p[0]):.1f},{sy(p[1]):.1f}" for p in run.points_3d)
            dash = ' stroke-dasharray="5 3"' if run.system in ("data_elv", "drainage") else ""
            els.append(f'<polyline points="{pts_str}" fill="none" stroke="{col}" stroke-width="1.4" opacity="0.78"{dash}/>')
        for pt in mep.points:
            col = MEP_SYSTEM_META[pt.system]["color_hex"]
            els.append(f'<circle cx="{sx(pt.x):.1f}" cy="{sy(pt.y):.1f}" r="3.2" fill="{col}" stroke="#fff" stroke-width="0.8"/>')

    # Bilingual Room Labels
    for r in plan.rooms:
        rcx, rcy = r.center
        els.append(f'<text x="{sx(rcx):.1f}" y="{sy(rcy) - 6:.1f}" font-size="12" font-weight="600" text-anchor="middle" fill="#111">{r.label_zh} · {r.name}</text>')
        els.append(f'<text x="{sx(rcx):.1f}" y="{sy(rcy) + 10:.1f}" font-size="10" text-anchor="middle" fill="#666" font-family="ui-monospace,monospace">{int(r.width*1000)} × {int(r.depth*1000)} mm · {r.area_m2:.1f} m²</text>')

    # Outer millimeter dimension chains
    def _dim_h(xa: float, xb: float, y_pos: float) -> None:
        els.append(f'<line x1="{sx(xa):.1f}" y1="{sy(y_pos):.1f}" x2="{sx(xb):.1f}" y2="{sy(y_pos):.1f}" stroke="#222" stroke-width="0.8"/>')
        for xp in (xa, xb):
            els.append(f'<line x1="{sx(xp):.1f}" y1="{sy(y_pos)-5:.1f}" x2="{sx(xp):.1f}" y2="{sy(y_pos)+5:.1f}" stroke="#222" stroke-width="0.8"/>')
        els.append(f'<text x="{sx(0.5*(xa+xb)):.1f}" y="{sy(y_pos)-4:.1f}" font-size="10" text-anchor="middle" fill="#111" font-family="ui-monospace,monospace">{int(round(abs(xb-xa)*1000))}</text>')

    def _dim_v(ya: float, yb: float, x_pos: float) -> None:
        els.append(f'<line x1="{sx(x_pos):.1f}" y1="{sy(ya):.1f}" x2="{sx(x_pos):.1f}" y2="{sy(yb):.1f}" stroke="#222" stroke-width="0.8"/>')
        for yp in (ya, yb):
            els.append(f'<line x1="{sx(x_pos)-5:.1f}" y1="{sy(yp):.1f}" x2="{sx(x_pos)+5:.1f}" y2="{sy(yp):.1f}" stroke="#222" stroke-width="0.8"/>')
        els.append(f'<text x="{sx(x_pos)-8:.1f}" y="{sy(0.5*(ya+yb))+3:.1f}" font-size="10" text-anchor="end" fill="#111" font-family="ui-monospace,monospace">{int(round(abs(yb-ya)*1000))}</text>')

    _dim_h(x0, x1, y0 - 0.72)
    _dim_v(y0, y1, x0 - 0.55)
    for dc in plan.dimension_chains:
        if dc.axis == "x":
            cur = x0
            for seg in dc.segments_m:
                _dim_h(cur, cur + seg, y0 - 0.36)
                cur += seg
        else:
            cur = y0
            for seg in dc.segments_m:
                _dim_v(cur, cur + seg, x1 + 0.55)
                cur += seg

    els.append("</svg>")
    return "\n".join(els)


# ---------------------------------------------------------------------------
# Deterministic Bill of Quantities (BQ) Estimator (Generic Reference Rates)
# ---------------------------------------------------------------------------
def compute_bill_of_quantities(
    plan: ArchitecturalPlan,
    *,
    mep_layout: MEPLayout | None = None,
    rates: dict[str, tuple[str, float]] | None = None,
) -> BQReport:
    """Compute complete architectural & MEP Bill of Quantities from SSOT plan."""
    mep = mep_layout or route_mep_for_plan(plan)
    rtable = rates or GENERIC_INDICATIVE_USD_RATES
    items: list[BQLineItem] = []

    def _add(code: str, cat: str, en: str, zh: str, qty: float, rate_key: str, note: str = "") -> None:
        unit, rate = rtable[rate_key]
        q = round(qty, 2)
        if q <= 0.0:
            return
        items.append(
            BQLineItem(
                code=code,
                category=cat,
                description=en,
                description_zh=zh,
                quantity=q,
                unit=unit,
                unit_rate_usd=rate,
                subtotal_usd=round(q * rate, 2),
                source_note=note,
            )
        )

    # 1. Wall finish area (both faces of interior walls + inner face of exterior walls minus openings)
    door_area = sum(d.width_m * d.height_m for d in plan.doors)
    win_area = sum(w.width_m * w.height_m for w in plan.windows)
    gross_wall_face_area = sum(w.length_m * w.height_m * (1.0 if w.is_exterior else 2.0) for w in plan.walls)
    net_wall_area = max(0.0, gross_wall_face_area - door_area - win_area)
    _add("01-WALL", "Architectural Shell", "Limewash / Travertine Wall Finishes (Net of Openings)", "墙面微水泥/洞石饰面（扣门窗洞口）", net_wall_area, "wall_plaster_finish")

    # 2. Floor finishes grouped by finish type
    oak_m2 = sum(r.area_m2 for r in plan.rooms if r.floor_finish == "oak_plank")
    tile_m2 = sum(r.area_m2 for r in plan.rooms if r.floor_finish != "oak_plank")
    _add("02-FLR-OAK", "Flooring", "Engineered Wide-Plank Oak Flooring", "宽幅实木复合橡木地板", oak_m2, "floor_oak_plank")
    _add("02-FLR-STN", "Flooring", "Large-Format Travertine / Stone Floor Tile", "大规格洞石/防滑石材地砖", tile_m2, "floor_travertine_tile")

    # 3. Ceilings & 3000K recessed cove LEDs
    total_area = plan.total_floor_area_m2()
    _add("03-CEIL", "Ceiling & Cove", "Architectural Gypsum Ceiling & Shadow Pelmets", "极简石膏吊顶与暗藏窗帘盒", total_area, "ceiling_gypsum_matte")
    cove_len = sum(r.width * 0.90 for r in plan.rooms if r.has_cove_led)
    _add("03-COVE", "Ceiling & Cove", "3000K High-CRI Recessed Architectural Cove LED", "3000K 高显指暗藏灯槽灯带", cove_len, "cove_led_3000k")

    # 4. Bespoke Joinery (linear meters for consoles/kitchen/vanities + projection m2 for full-height wardrobes)
    joinery_lm = sum(max(f.width_m, f.depth_m) for f in plan.furniture if f.is_custom_joinery and f.category != "wardrobe")
    wardrobe_m2 = sum(max(f.width_m, f.depth_m) * f.height_m for f in plan.furniture if f.is_custom_joinery and f.category == "wardrobe")
    _add("04-JOIN-LM", "Bespoke Joinery", "Custom Floating Consoles, Kitchen Run & Stone Vanities", "定制悬浮胡桃木柜/橱柜/石材浴室柜（按延米）", joinery_lm, "custom_joinery_linear")
    _add("04-JOIN-WR", "Bespoke Joinery", "Full-Height Custom Veneer Wardrobes (Elevation Area)", "通顶定制木皮衣柜（按投影面积）", wardrobe_m2, "custom_joinery_wardrobe_m2")

    # 5. Doors & Glazing
    _add("05-DOOR", "Doors & Glazing", "Architectural Timber / Acoustic Door Sets", "建筑室内平开门套件", float(len(plan.doors)), "interior_door_set")
    _add("05-GLAZ", "Doors & Glazing", "Low-E Aluminium Terrace Glazing & Windows", "断桥铝 Low-E 落地推拉门窗", win_area, "exterior_glazing_m2")

    # 6. 5-Layer MEP Conduit/Pipe Runs + Fixture Terminations
    mep_lens = mep.length_by_system()
    _add("06-MEP-LGT", "MEP Systems", "Lighting Conduit & Wiring (PVC-20 / 1.5mm2)", "照明回路管线（走顶）", mep_lens["lighting"], "mep_lighting_run")
    _add("06-MEP-PWR", "MEP Systems", "Power Socket Trunks (PVC-20 / 2.5mm2)", "插座动力回路管线（走地）", mep_lens["power"], "mep_power_run")
    _add("06-MEP-ELV", "MEP Systems", "Shielded Cat6A / Fiber ELV Conduit", "弱电网线/光纤管线（距强电≥300mm）", mep_lens["data_elv"], "mep_data_elv_run")
    _add("06-MEP-WTR", "MEP Systems", "Insulated PPR Hot & Cold Water Supply", "冷热水给水管（走顶可检修）", mep_lens["water_supply"], "mep_water_supply_run")
    _add("06-MEP-DRN", "MEP Systems", "PVC-U Sloped Gravity Drainage (>=2.0%)", "坡度重力排水管（坡度≥2.0%）", mep_lens["drainage"], "mep_drainage_run")
    _add("06-MEP-PTS", "MEP Systems", "Switches, IP44/GFCI Outlets, Downlights & Points", "开关/防溅插座/4000K筒灯及水电终端点位", float(len(mep.points)), "mep_point_fixture")

    total_usd = round(sum(i.subtotal_usd for i in items), 2)
    return BQReport(
        project_id=plan.project_id,
        title=plan.title,
        total_floor_area_m2=total_area,
        items=items,
        total_usd=total_usd,
        mep_lengths_m=mep_lens,
    )


def export_bq_markdown(report: BQReport) -> str:
    """Format a Swiss-minimal bilingual Markdown Bill of Quantities."""
    lines = [
        f"# Bill of Quantities — {report.title}",
        "",
        f"> Total Floor Area: **{report.total_floor_area_m2:.2f} m²** · Indicative Total: **{report.currency} {report.total_usd:,.2f}**  ",
        f"> *{report.disclaimer}*",
        "",
        "| Code | Category | Item (EN / 中文) | Qty | Unit | Rate (USD) | Subtotal (USD) |",
        "| :--- | :--- | :--- | ---: | :---: | ---: | ---: |",
    ]
    for it in report.items:
        lines.append(
            f"| `{it.code}` | {it.category} | {it.description} · {it.description_zh} | {it.quantity:.2f} | {it.unit} | {it.unit_rate_usd:,.2f} | {it.subtotal_usd:,.2f} |"
        )
    lines.append(f"| | | **INDICATIVE TOTAL** | | | | **{report.total_usd:,.2f}** |")
    return "\n".join(lines) + "\n"


def export_bq_html(report: BQReport, plan: ArchitecturalPlan | None = None, mep_layout: MEPLayout | None = None) -> str:
    """Format a clean zero-AI-clutter Swiss editorial HTML BQ + optional SVG dimension plan."""
    svg_block = render_plan_svg(plan, mep_layout=mep_layout) if plan is not None else ""
    rows_html = "\n".join(
        f"<tr><td class='m'>{it.code}</td><td>{it.category}</td><td><b>{it.description}</b><div class='zh'>{it.description_zh}</div></td>"
        f"<td class='n'>{it.quantity:.2f}</td><td class='c'>{it.unit}</td><td class='n'>{it.unit_rate_usd:,.2f}</td><td class='n'><b>{it.subtotal_usd:,.2f}</b></td></tr>"
        for it in report.items
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>BQ · {report.title}</title>
<style>
body{{margin:0;padding:40px;background:#fff;color:#111;font:400 14px/1.55 Inter,-apple-system,sans-serif;max-width:1120px;margin:0 auto}}
h1{{font-size:26px;letter-spacing:-.02em;margin:0 0 6px}}
.meta{{font:12px ui-monospace,monospace;color:#666;margin-bottom:24px;padding-bottom:14px;border-bottom:1px solid #111}}
table{{width:100%;border-collapse:collapse;margin-top:24px}}
th,td{{padding:10px 8px;border-bottom:1px solid #e5e5e5;text-align:left;vertical-align:top}}
th{{font:600 11px ui-monospace,monospace;text-transform:uppercase;letter-spacing:.08em;color:#666;border-bottom:1.5px solid #111}}
td.m{{font-family:ui-monospace,monospace;font-size:12px;color:#555}}
td.n{{text-align:right;font-variant-numeric:tabular-nums}}
td.c{{text-align:center;color:#666}}
.zh{{font-size:12px;color:#666}}
.tot td{{border-top:1.5px solid #111;border-bottom:0;font-size:15px;padding-top:14px}}
.note{{margin-top:18px;font-size:12px;color:#777}}
.plan{{margin:18px 0 28px;border:1px solid #e5e5e5;padding:12px}}
</style></head><body>
<h1>{report.title}</h1>
<div class="meta">AREA {report.total_floor_area_m2:.2f} m² · INDICATIVE ESTIMATE {report.currency} {report.total_usd:,.2f} · ARCHLUX v0.5.0 SSOT</div>
{f'<div class="plan">{svg_block}</div>' if svg_block else ''}
<table><thead><tr><th>Code</th><th>Category</th><th>Description</th><th style="text-align:right">Qty</th><th style="text-align:center">Unit</th><th style="text-align:right">Rate</th><th style="text-align:right">Subtotal</th></tr></thead>
<tbody>{rows_html}<tr class="tot"><td colspan="6"><b>INDICATIVE TOTAL ({report.currency})</b></td><td class="n"><b>{report.total_usd:,.2f}</b></td></tr></tbody></table>
<p class="note">{report.disclaimer}</p></body></html>"""


# ---------------------------------------------------------------------------
# G17 — Calibration, Dimension-Chain, Circulation Clearance & Door Collision Gate
# ---------------------------------------------------------------------------
def _boxes_overlap_2d(a: tuple[float, float, float, float], b: tuple[float, float, float, float], tol: float = 0.02) -> bool:
    return (
        min(a[2], b[2]) - max(a[0], b[0]) > tol
        and min(a[3], b[3]) - max(a[1], b[1]) > tol
    )


def audit_plan_calibration_and_clearance(
    plan: ArchitecturalPlan,
    *,
    max_calibration_error_pct: float = 1.5,
    max_chain_closure_error_m: float = 0.015,
    min_walkway_clearance_m: float = 0.85,
) -> list[dict[str, Any]]:
    """
    Deterministic G17 Architectural Plan Triple Reconciliation Audit:
      1. Scale calibration error <= 1.5% across all reference anchors.
      2. Dimension chain segment sum matches declared total (<= 15mm) and outer shell bounds.
      3. Door leaf swept swing arc has zero collision with furniture/joinery below door head height.
      4. Primary room circulation passage width between opposing obstacles >= 850mm.
    """
    violations: list[dict[str, Any]] = []

    # 1. Scale calibration check
    for cal in plan.calibrations:
        if cal.error_pct > max_calibration_error_pct:
            violations.append(
                {
                    "rule": "G17_SCALE_CALIBRATION_DRIFT",
                    "target": cal.label,
                    "message": f"Drawing calibration '{cal.label}' drifted {cal.error_pct:.2f}% (declared {cal.declared_m:.3f}m vs measured {cal.measured_m:.3f}m).",
                    "observed": {"error_pct": round(cal.error_pct, 3), "declared_m": cal.declared_m, "measured_m": cal.measured_m},
                    "threshold": {"max_error_pct": max_calibration_error_pct},
                }
            )

    # 2. Dimension chain reconciliation
    bx0, by0, bx1, by1 = plan.bounds_2d()
    span_x, span_y = bx1 - bx0, by1 - by0
    for dc in plan.dimension_chains:
        seg_sum = sum(dc.segments_m)
        err_decl = abs(seg_sum - dc.declared_total_m)
        if err_decl > max_chain_closure_error_m:
            violations.append(
                {
                    "rule": "G17_DIM_CHAIN_MISMATCH",
                    "target": dc.label,
                    "message": f"Dimension chain '{dc.label}' segments sum to {seg_sum:.3f}m != declared total {dc.declared_total_m:.3f}m (delta {err_decl*1000:.1f}mm).",
                    "observed": {"segments_sum_m": round(seg_sum, 4), "declared_total_m": dc.declared_total_m},
                    "threshold": {"max_closure_error_m": max_chain_closure_error_m},
                }
            )
        model_span = span_x if dc.axis == "x" else span_y
        err_model = abs(dc.declared_total_m - model_span)
        if err_model > 0.030:
            violations.append(
                {
                    "rule": "G17_DIM_CHAIN_MISMATCH",
                    "target": f"{dc.label}:ShellBounds",
                    "message": f"Dimension chain '{dc.label}' ({dc.declared_total_m:.3f}m) disagrees with modeled {dc.axis.upper()}-span ({model_span:.3f}m).",
                    "observed": {"declared_m": dc.declared_total_m, "model_span_m": round(model_span, 4)},
                    "threshold": {"max_span_delta_m": 0.030},
                }
            )

    # 3. Hinged door swing collision check against furniture / cabinetry
    for door in plan.doors:
        if door.door_type in ("sliding", "opening"):
            continue
        dbox = door.swing_bbox()
        for f in plan.furniture:
            if f.category in ("artwork", "rug"):
                continue
            if f.z_base_m >= door.height_m:
                continue
            fbox = f.bbox_2d()
            if _boxes_overlap_2d(dbox, fbox, tol=0.04):
                violations.append(
                    {
                        "rule": "G17_DOOR_SWING_COLLISION",
                        "target": f"{door.id}x{f.id}",
                        "message": f"Door '{door.id}' swing leaf collides with '{f.name}' ({f.id}). Relocate furniture or reverse door swing.",
                        "observed": {"door_swing_bbox": [round(v, 3) for v in dbox], "furniture_bbox": [round(v, 3) for v in fbox]},
                        "threshold": "Zero overlap between door swing arc and floor obstacles",
                    }
                )

    # 4. Minimum circulation passage clearance check (>= 850mm)
    # Checks clearance between primary room circulation obstacles (e.g., wardrobe vs opposite wall/doorway,
    # corridor width, or large opposing floor furniture facing each other across an aisle).
    aisle_cats = {"wardrobe", "kitchen_base", "console", "sofa", "bed", "dining_table", "vanity"}
    for room in plan.rooms:
        # Room net width/depth itself must allow >= 850mm passage
        if min(room.width, room.depth) < min_walkway_clearance_m:
            violations.append(
                {
                    "rule": "G17_WALKWAY_CLEARANCE_TOO_NARROW",
                    "target": room.id,
                    "message": f"Room '{room.name}' minimum clear width is {min(room.width, room.depth)*1000:.0f}mm (< {min_walkway_clearance_m*1000:.0f}mm).",
                    "observed": {"min_span_m": round(min(room.width, room.depth), 3)},
                    "threshold": {"min_walkway_m": min_walkway_clearance_m},
                }
            )
        rfurn = [f for f in plan.furniture if f.room_id == room.id and f.category in aisle_cats]
        # Check narrow corridor/kitchen/wardrobe facing wall clearance
        for f in rfurn:
            bx0, by0, bx1, by1 = f.bbox_2d()
            if f.category in ("wardrobe", "kitchen_base"):
                # Must leave >= 850mm clear working aisle in front of wardrobe / kitchen counter
                clear_left = bx0 - room.x0
                clear_right = room.x1 - bx1
                clear_bot = by0 - room.y0
                clear_top = room.y1 - by1
                # Pick dominant front clearance perpendicular to long axis of joinery
                if (by1 - by0) >= (bx1 - bx0):
                    front_clear = max(clear_left, clear_right)
                else:
                    front_clear = max(clear_bot, clear_top)
                if front_clear < min_walkway_clearance_m:
                    violations.append(
                        {
                            "rule": "G17_WALKWAY_CLEARANCE_TOO_NARROW",
                            "target": f"{room.id}:{f.id}",
                            "message": f"Joinery '{f.name}' leaves only {front_clear*1000:.0f}mm front aisle clearance (< {min_walkway_clearance_m*1000:.0f}mm minimum).",
                            "observed": {"front_clearance_m": round(front_clear, 3)},
                            "threshold": {"min_walkway_m": min_walkway_clearance_m},
                        }
                    )
        # Check opposing major furniture gap across an aisle (e.g., sofa vs coffee table is conversational ~450-650mm,
        # so check major architectural pieces like bed/sofa vs console/wardrobe/kitchen_base)
        for i in range(len(rfurn)):
            for j in range(i + 1, len(rfurn)):
                fa, fb = rfurn[i], rfurn[j]
                if {fa.category, fb.category} == {"bed", "bench"}:
                    continue
                ax0, ay0, ax1, ay1 = fa.bbox_2d()
                bx0, by0, bx1, by1 = fb.bbox_2d()
                ov_x = min(ax1, bx1) - max(ax0, bx0)
                ov_y = min(ay1, by1) - max(ay0, by0)
                if ov_y > 0.45:
                    gap_x = max(bx0 - ax1, ax0 - bx1)
                    if 0.05 < gap_x < min_walkway_clearance_m:
                        violations.append(
                            {
                                "rule": "G17_WALKWAY_CLEARANCE_TOO_NARROW",
                                "target": f"{fa.id}<->{fb.id}",
                                "message": f"Aisle between '{fa.name}' and '{fb.name}' is only {gap_x*1000:.0f}mm (< {min_walkway_clearance_m*1000:.0f}mm).",
                                "observed": {"gap_m": round(gap_x, 3)},
                                "threshold": {"min_walkway_m": min_walkway_clearance_m},
                            }
                        )
                if ov_x > 0.45:
                    gap_y = max(by0 - ay1, ay0 - by1)
                    if 0.05 < gap_y < min_walkway_clearance_m:
                        violations.append(
                            {
                                "rule": "G17_WALKWAY_CLEARANCE_TOO_NARROW",
                                "target": f"{fa.id}<->{fb.id}",
                                "message": f"Aisle between '{fa.name}' and '{fb.name}' is only {gap_y*1000:.0f}mm (< {min_walkway_clearance_m*1000:.0f}mm).",
                                "observed": {"gap_m": round(gap_y, 3)},
                                "threshold": {"min_walkway_m": min_walkway_clearance_m},
                            }
                        )

    return violations
