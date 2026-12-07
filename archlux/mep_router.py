"""
ArchLux 5-Layer 3D MEP Auto-Router & G16 Construction Rules (`archlux.mep_router`)
==================================================================================

Deterministically generates complete 3D Mechanical, Electrical & Plumbing (MEP)
point placements and orthogonal 3D conduit/pipe networks directly from an
``ArchitecturalPlan``:

  1. ``lighting``     — Ceiling circuits (z = H - 0.12m) + latch-side switches (1.30m) + 3000K/4000K fixtures
  2. ``power``        — Floor/skirting trunks (z = 0.06m) + room-aware outlets (TV, bedside, GFCI, IP44 wet)
  3. ``data_elv``     — Cat6A / Fiber low-voltage floor runs separated >= 300mm from parallel power trunks
  4. ``water_supply`` — Ceiling-routed hot/cold supply headers (z = H - 0.22m) dropping to wet fixtures
  5. ``drainage``     — Under-slab gravity waste lines with enforced >= 1.5% downward slope to soil stack

Also compiles ``G16_MEP_CONSTRUCTION_RULES`` (hard code-gate blocking switches
behind door swings, low/unprotected wet-zone sockets, zero-slope drainage, and
unshielded power/data parallel EMI clashes).
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

from archlux.plan_schema import ArchitecturalPlan, DoorSpec, RoomSpec

MEP_SYSTEM_META: dict[str, dict[str, Any]] = {
    "lighting": {
        "layer": "04_MEP_LIGHTING",
        "label_en": "Lighting Circuits",
        "label_zh": "照明回路",
        "color_hex": "#F59E0B",
        "dxf_aci": 2,
        "conduit_spec": "PVC-20mm / 3x1.5mm2 Cu",
    },
    "power": {
        "layer": "04_MEP_POWER",
        "label_en": "Power & Outlets",
        "label_zh": "插座动力回路",
        "color_hex": "#EF4444",
        "dxf_aci": 1,
        "conduit_spec": "PVC-20mm / 3x2.5mm2 Cu",
    },
    "data_elv": {
        "layer": "04_MEP_DATA_ELV",
        "label_en": "Data / Fiber ELV",
        "label_zh": "弱电网线回路",
        "color_hex": "#38BDF8",
        "dxf_aci": 4,
        "conduit_spec": "PVC-20mm / Cat6A Shielded",
    },
    "water_supply": {
        "layer": "04_MEP_WATER",
        "label_en": "Cold & Hot Water Supply",
        "label_zh": "冷热水给水管",
        "color_hex": "#3B82F6",
        "dxf_aci": 5,
        "conduit_spec": "PPR DN20 Insulated Twin",
    },
    "drainage": {
        "layer": "04_MEP_DRAINAGE",
        "label_en": "Sloped Gravity Drainage",
        "label_zh": "坡度排水管",
        "color_hex": "#22C55E",
        "dxf_aci": 3,
        "conduit_spec": "PVC-U DN50/DN110 (Slope >= 2.0%)",
    },
}


@dataclass
class MEPPoint:
    """Single electrical switch, outlet, luminaire, data jack, or plumbing termination."""

    id: str
    system: str       # key in MEP_SYSTEM_META
    point_type: str   # "switch", "outlet_general", "outlet_bedside", "outlet_tv", "outlet_gfci", "outlet_wet_ip44", "outlet_ac", "downlight_4000k", "cove_led_3000k", "data_rj45", "water_point", "drain_point"
    room_id: str
    circuit_id: str
    x: float
    y: float
    z: float          # elevation above FFL (m)
    ip44_splash_proof: bool = False
    kelvin: int | None = None
    door_id: str | None = None
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MEPRun:
    """3D orthogonal conduit or pipe run belonging to a single system & circuit."""

    id: str
    system: str
    circuit_id: str
    room_id: str
    layer: str
    conduit_spec: str
    points_3d: list[tuple[float, float, float]] = field(default_factory=list)
    slope_pct: float | None = None  # populated for drainage runs

    @property
    def length_m(self) -> float:
        total = 0.0
        for i in range(len(self.points_3d) - 1):
            a, b = self.points_3d[i], self.points_3d[i + 1]
            total += math.sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 + (b[2] - a[2]) ** 2)
        return round(total, 3)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["length_m"] = self.length_m
        d["color_hex"] = MEP_SYSTEM_META[self.system]["color_hex"]
        return d


@dataclass
class MEPLayout:
    """Complete 5-layer MEP layout for an ArchitecturalPlan."""

    project_id: str
    points: list[MEPPoint] = field(default_factory=list)
    runs: list[MEPRun] = field(default_factory=list)

    def circuits_summary(self) -> list[dict[str, Any]]:
        by_cid: dict[str, dict[str, Any]] = {}
        for r in self.runs:
            entry = by_cid.setdefault(
                r.circuit_id,
                {
                    "circuit_id": r.circuit_id,
                    "system": r.system,
                    "layer": r.layer,
                    "color_hex": MEP_SYSTEM_META[r.system]["color_hex"],
                    "conduit_spec": r.conduit_spec,
                    "run_count": 0,
                    "length_m": 0.0,
                    "point_count": 0,
                },
            )
            entry["run_count"] += 1
            entry["length_m"] = round(entry["length_m"] + r.length_m, 2)
        for p in self.points:
            if p.circuit_id in by_cid:
                by_cid[p.circuit_id]["point_count"] += 1
        return sorted(by_cid.values(), key=lambda x: (x["system"], x["circuit_id"]))

    def length_by_system(self) -> dict[str, float]:
        totals: dict[str, float] = {k: 0.0 for k in MEP_SYSTEM_META}
        for r in self.runs:
            totals[r.system] = round(totals.get(r.system, 0.0) + r.length_m, 2)
        return totals

    def filter_by_system(self, systems: set[str] | list[str]) -> "MEPLayout":
        allow = set(systems)
        return MEPLayout(
            project_id=self.project_id,
            points=[p for p in self.points if p.system in allow],
            runs=[r for r in self.runs if r.system in allow],
        )

    def filter_by_circuit(self, circuit_id: str) -> "MEPLayout":
        return MEPLayout(
            project_id=self.project_id,
            points=[p for p in self.points if p.circuit_id == circuit_id],
            runs=[r for r in self.runs if r.circuit_id == circuit_id],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "systems": MEP_SYSTEM_META,
            "points": [p.to_dict() for p in self.points],
            "runs": [r.to_dict() for r in self.runs],
            "length_by_system_m": self.length_by_system(),
            "circuits": self.circuits_summary(),
        }


def compute_latch_side_switch_xy(
    door: DoorSpec,
    target_room: RoomSpec | None,
    *,
    offset_along_wall_m: float = 0.22,
    wall_standoff_m: float = 0.09,
) -> tuple[float, float]:
    """
    Place a wall switch strictly on the door's LATCH / HANDLE side (never behind
    the door swing leaf!) at 1.30m height, nudged cleanly inside `target_room`.
    """
    hx, hy = door.hinge_point
    lx, ly = door.latch_point
    # Direction from hinge -> latch along the wall plane
    dx, dy = lx - hx, ly - hy
    L = max(math.hypot(dx, dy), 1e-6)
    ux, uy = dx / L, dy / L

    # Step past latch jamb along the wall
    sx = lx + ux * offset_along_wall_m
    sy = ly + uy * offset_along_wall_m

    # Offset slightly into the destination room side (same side the door swings into,
    # or room center direction) so switch sits on the room's accessible wall face
    nx, ny = door.swing_normal
    if target_room is not None:
        rcx, rcy = target_room.center
        if (rcx - lx) * nx + (rcy - ly) * ny < 0.0:
            nx, ny = -nx, -ny
        sx += nx * wall_standoff_m
        sy += ny * wall_standoff_m
        # Clamp strictly inside target room interior margin so switch never floats outside wall
        sx = max(min(target_room.x0, target_room.x1) + 0.08, min(max(target_room.x0, target_room.x1) - 0.08, sx))
        sy = max(min(target_room.y0, target_room.y1) + 0.08, min(max(target_room.y0, target_room.y1) - 0.08, sy))
    else:
        sx += nx * wall_standoff_m
        sy += ny * wall_standoff_m

    return (round(sx, 3), round(sy, 3))


def _ortho_path_3d(
    src_xy: tuple[float, float],
    src_z: float,
    dst_xy: tuple[float, float],
    dst_z: float,
    route_z: float,
    *,
    x_first: bool = True,
) -> list[tuple[float, float, float]]:
    """Generate clean axis-aligned 3D orthogonal conduit path (vertical riser -> horizontal trunk -> vertical drop)."""
    sx, sy = round(src_xy[0], 3), round(src_xy[1], 3)
    dx, dy = round(dst_xy[0], 3), round(dst_xy[1], 3)
    rz = round(route_z, 3)
    pts: list[tuple[float, float, float]] = [(sx, sy, round(src_z, 3))]
    if abs(rz - src_z) > 1e-3:
        pts.append((sx, sy, rz))
    if x_first:
        if abs(dx - sx) > 1e-3:
            pts.append((dx, sy, rz))
        if abs(dy - sy) > 1e-3:
            pts.append((dx, dy, rz))
    else:
        if abs(dy - sy) > 1e-3:
            pts.append((sx, dy, rz))
        if abs(dx - sx) > 1e-3:
            pts.append((dx, dy, rz))
    if abs(dst_z - rz) > 1e-3:
        pts.append((dx, dy, round(dst_z, 3)))
    return pts


def _sloped_drain_path_3d(
    fixture_xy: tuple[float, float],
    stack_xy: tuple[float, float],
    *,
    slope_pct: float = 2.0,
    stack_invert_z: float = -0.18,
) -> tuple[list[tuple[float, float, float]], float]:
    """Generate orthogonal under-slab gravity drainage line sloping continuously downward toward soil stack."""
    fx, fy = round(fixture_xy[0], 3), round(fixture_xy[1], 3)
    sx, sy = round(stack_xy[0], 3), round(stack_xy[1], 3)
    horiz_1 = abs(sx - fx)
    horiz_2 = abs(sy - fy)
    total_horiz = max(horiz_1 + horiz_2, 0.1)
    slope = slope_pct / 100.0
    z_start = round(stack_invert_z + total_horiz * slope, 4)
    z_mid = round(stack_invert_z + horiz_2 * slope, 4)
    pts = [
        (fx, fy, 0.05),  # trap stub above slab
        (fx, fy, z_start),
        (sx, fy, z_mid),
        (sx, sy, round(stack_invert_z, 4)),
    ]
    return pts, round(slope_pct, 2)


def route_mep_for_plan(plan: ArchitecturalPlan) -> MEPLayout:
    """
    Auto-generate complete 5-layer 3D MEP point placements & orthogonal conduit/pipe
    networks obeying architectural construction rules (G16-clean by construction).
    """
    points: list[MEPPoint] = []
    runs: list[MEPRun] = []
    db_x, db_y = plan.db_box_xy
    elv_x, elv_y = plan.elv_box_xy
    # Enforce >= 0.35m spacing between ELV hub and DB box for G16 EMI compliance
    if math.hypot(elv_x - db_x, elv_y - db_y) < 0.35:
        elv_x = db_x + 0.40

    run_idx = 0
    pt_idx = 0

    def _next_pid(prefix: str) -> str:
        nonlocal pt_idx
        pt_idx += 1
        return f"{prefix}_{pt_idx:02d}"

    def _next_rid(prefix: str) -> str:
        nonlocal run_idx
        run_idx += 1
        return f"{prefix}_{run_idx:02d}"

    # 1. Door latch-side lighting switches (1,300mm height, never behind door swing!)
    switched_rooms: set[str] = set()
    for door in plan.doors:
        room = plan.room_by_id(door.room_to)
        if room is None:
            continue
        sx, sy = compute_latch_side_switch_xy(door, room)
        cid = f"C1-LIGHT-{room.id.upper()}"
        sw = MEPPoint(
            id=_next_pid("SW"),
            system="lighting",
            point_type="switch",
            room_id=room.id,
            circuit_id=cid,
            x=sx, y=sy, z=1.30,
            door_id=door.id,
            ip44_splash_proof=room.is_wet_zone,
            notes=f"Latch-side switch for {door.id} (1300mm FFL)",
        )
        points.append(sw)
        switched_rooms.add(room.id)

    # 2. Per-room ceiling luminaires (4000K downlights + 3000K cove LEDs) & lighting runs
    for room in plan.rooms:
        cid = f"C1-LIGHT-{room.id.upper()}"
        rcx, rcy = room.center
        ceil_run_z = round(room.ceiling_h - 0.12, 3)

        # Fallback entry switch for open-plan rooms without hinged doors (e.g., living loft)
        if room.id not in switched_rooms:
            sx = round(room.x0 + 0.28, 3)
            sy = round(room.y0 + 0.25, 3)
            points.append(
                MEPPoint(
                    id=_next_pid("SW"),
                    system="lighting",
                    point_type="switch",
                    room_id=room.id,
                    circuit_id=cid,
                    x=sx, y=sy, z=1.30,
                    notes=f"Open-plan entry switch ({room.name})",
                )
            )

        # Primary 4000K architectural downlights (2-point or 4-point grid depending on area)
        dl_coords = (
            [(room.x0 + room.width * 0.30, room.y0 + room.depth * 0.35),
             (room.x0 + room.width * 0.70, room.y0 + room.depth * 0.35),
             (room.x0 + room.width * 0.30, room.y0 + room.depth * 0.72),
             (room.x0 + room.width * 0.70, room.y0 + room.depth * 0.72)]
            if room.area_m2 >= 14.0
            else [(rcx, rcy)]
        )
        room_switches = [p for p in points if p.system == "lighting" and p.room_id == room.id and p.point_type == "switch"]
        anchor_sw = room_switches[0]

        # Trunk from DB box -> room switch
        runs.append(
            MEPRun(
                id=_next_rid("R_LGT"),
                system="lighting",
                circuit_id=cid,
                room_id=room.id,
                layer=MEP_SYSTEM_META["lighting"]["layer"],
                conduit_spec=MEP_SYSTEM_META["lighting"]["conduit_spec"],
                points_3d=_ortho_path_3d((db_x, db_y), 1.65, (anchor_sw.x, anchor_sw.y), anchor_sw.z, ceil_run_z),
            )
        )
        prev_xy = (anchor_sw.x, anchor_sw.y)
        prev_z = anchor_sw.z
        for dx, dy in dl_coords:
            dl = MEPPoint(
                id=_next_pid("DL"),
                system="lighting",
                point_type="downlight_4000k",
                room_id=room.id,
                circuit_id=cid,
                x=round(dx, 3), y=round(dy, 3), z=round(room.ceiling_h - 0.02, 3),
                kelvin=4000,
                ip44_splash_proof=room.is_wet_zone,
                notes="4000K neutral architectural downlight",
            )
            points.append(dl)
            runs.append(
                MEPRun(
                    id=_next_rid("R_LGT"),
                    system="lighting",
                    circuit_id=cid,
                    room_id=room.id,
                    layer=MEP_SYSTEM_META["lighting"]["layer"],
                    conduit_spec=MEP_SYSTEM_META["lighting"]["conduit_spec"],
                    points_3d=_ortho_path_3d(prev_xy, prev_z, (dl.x, dl.y), dl.z, ceil_run_z),
                )
            )
            prev_xy, prev_z = (dl.x, dl.y), dl.z

        if room.has_cove_led:
            cove_pt = MEPPoint(
                id=_next_pid("COVE"),
                system="lighting",
                point_type="cove_led_3000k",
                room_id=room.id,
                circuit_id=cid,
                x=round(rcx, 3), y=round(room.y1 - 0.14, 3), z=round(room.ceiling_h - 0.08, 3),
                kelvin=3000,
                notes="3000K warm architectural recessed cove LED",
            )
            points.append(cove_pt)
            runs.append(
                MEPRun(
                    id=_next_rid("R_LGT"),
                    system="lighting",
                    circuit_id=cid,
                    room_id=room.id,
                    layer=MEP_SYSTEM_META["lighting"]["layer"],
                    conduit_spec=MEP_SYSTEM_META["lighting"]["conduit_spec"],
                    points_3d=_ortho_path_3d(prev_xy, prev_z, (cove_pt.x, cove_pt.y), cove_pt.z, ceil_run_z),
                )
            )

    # 3. Functional power outlets & data/ELV points per room & furniture
    for room in plan.rooms:
        pwr_cid = f"C2-PWR-{room.id.upper()}"
        elv_cid = f"C3-DATA-{room.id.upper()}"
        room_wzs = [wz for wz in plan.wet_zones if wz.room_id == room.id]
        room_furn = [f for f in plan.furniture if f.room_id == room.id]

        def _safe_wet_xy(cand_x: float, cand_y: float) -> tuple[float, float]:
            """Ensure bathroom/wet outlets maintain >= 0.65m horizontal clearance from shower/wet zones."""
            cx, cy = cand_x, cand_y
            for wz in room_wzs:
                if wz.zone_kind == "shower" and wz.distance_to_point(cx, cy) < 0.65:
                    # Shift away from wet zone toward dry wall edge inside room
                    cx = max(room.x0 + 0.15, min(wz.x0, wz.x1) - 0.72)
            return round(cx, 3), round(cy, 3)

        room_outlets: list[MEPPoint] = []
        for f in room_furn:
            if f.category == "nightstand":
                room_outlets.append(
                    MEPPoint(
                        id=_next_pid("SKT"),
                        system="power",
                        point_type="outlet_bedside",
                        room_id=room.id,
                        circuit_id=pwr_cid,
                        x=round(f.cx, 3), y=round(room.y1 - 0.08, 3), z=0.65,
                        notes=f"Bedside power + USB-C ({f.name}, 650mm)",
                    )
                )
            elif f.category == "console":
                # TV / dressing console power + shielded Cat6A RJ45 data jack
                ox, oy = round(f.cx, 3), round(min(room.y1 - 0.08, f.cy + 0.12), 3)
                room_outlets.append(
                    MEPPoint(
                        id=_next_pid("SKT"),
                        system="power",
                        point_type="outlet_tv",
                        room_id=room.id,
                        circuit_id=pwr_cid,
                        x=ox, y=oy, z=0.42,
                        notes=f"Console/Media power cluster ({f.name})",
                    )
                )
                data_pt = MEPPoint(
                    id=_next_pid("LAN"),
                    system="data_elv",
                    point_type="data_rj45",
                    room_id=room.id,
                    circuit_id=elv_cid,
                    x=round(ox - 0.35, 3), y=oy, z=0.42,
                    notes="Cat6A RJ45 + Fiber conduit (offset >= 350mm from power)",
                )
                points.append(data_pt)
                # Route ELV via an EMI-safe horizontal corridor offset >= 380mm from wall power trunks
                emi_y = round(data_pt.y - 0.40 if data_pt.y > room.center[1] else data_pt.y + 0.40, 3)
                elv_pts = [
                    (round(elv_x, 3), round(elv_y, 3), 1.40),
                    (round(elv_x, 3), round(elv_y, 3), 0.06),
                    (round(elv_x, 3), emi_y, 0.06),
                    (data_pt.x, emi_y, 0.06),
                    (data_pt.x, data_pt.y, 0.06),
                    (data_pt.x, data_pt.y, data_pt.z),
                ]
                runs.append(
                    MEPRun(
                        id=_next_rid("R_ELV"),
                        system="data_elv",
                        circuit_id=elv_cid,
                        room_id=room.id,
                        layer=MEP_SYSTEM_META["data_elv"]["layer"],
                        conduit_spec=MEP_SYSTEM_META["data_elv"]["conduit_spec"],
                        points_3d=elv_pts,
                    )
                )
            elif f.category == "kitchen_base":
                # Splash-resistant GFCI countertop outlets at 1,150mm FFL
                room_outlets.append(
                    MEPPoint(
                        id=_next_pid("GFCI"),
                        system="power",
                        point_type="outlet_gfci",
                        room_id=room.id,
                        circuit_id=f"C2-PWR-GFCI-{room.id.upper()}",
                        x=round(room.x0 + 0.12, 3), y=round(f.cy - 0.65, 3), z=1.22,
                        ip44_splash_proof=True,
                        notes="Kitchen countertop GFCI outlet (1220mm FFL, splash-protected)",
                    )
                )
            elif f.category == "vanity":
                ox, oy = _safe_wet_xy(f.cx - 0.35, room.y1 - 0.08)
                room_outlets.append(
                    MEPPoint(
                        id=_next_pid("WP"),
                        system="power",
                        point_type="outlet_wet_ip44",
                        room_id=room.id,
                        circuit_id=f"C2-PWR-WET-{room.id.upper()}",
                        x=ox, y=oy, z=1.35,
                        ip44_splash_proof=True,
                        notes="Bathroom IP44 splash-proof vanity socket (1350mm FFL, >=650mm from shower)",
                    )
                )

        # Ensure every habitable dry room also has an AC spur + general floor-level socket
        if not room.is_wet_zone and room.room_type in ("bedroom", "living", "study"):
            room_outlets.append(
                MEPPoint(
                    id=_next_pid("AC"),
                    system="power",
                    point_type="outlet_ac",
                    room_id=room.id,
                    circuit_id=f"C2-AC-{room.id.upper()}",
                    x=round(room.x0 + 0.60, 3), y=round(room.y1 - 0.08, 3), z=2.25,
                    notes="Dedicated 20A AC isolator spur (2250mm FFL)",
                )
            )
            if not any(p.point_type == "outlet_general" for p in room_outlets):
                room_outlets.append(
                    MEPPoint(
                        id=_next_pid("SKT"),
                        system="power",
                        point_type="outlet_general",
                        room_id=room.id,
                        circuit_id=pwr_cid,
                        x=round(room.x0 + room.width * 0.50, 3), y=round(room.y0 + 0.10, 3), z=0.35,
                        notes="General convenience wall socket (350mm FFL)",
                    )
                )

        for idx_o, o in enumerate(room_outlets):
            points.append(o)
            # Floor-routed power trunk (x_first=True to keep separation from ELV y-first trunk!)
            src_xy = (db_x, db_y) if idx_o == 0 else (room_outlets[idx_o - 1].x, room_outlets[idx_o - 1].y)
            src_z = 1.55 if idx_o == 0 else room_outlets[idx_o - 1].z
            route_z = 0.06 if o.point_type != "outlet_ac" else round(room.ceiling_h - 0.25, 3)
            runs.append(
                MEPRun(
                    id=_next_rid("R_PWR"),
                    system="power",
                    circuit_id=o.circuit_id,
                    room_id=room.id,
                    layer=MEP_SYSTEM_META["power"]["layer"],
                    conduit_spec=MEP_SYSTEM_META["power"]["conduit_spec"],
                    points_3d=_ortho_path_3d(src_xy, src_z, (o.x, o.y), o.z, route_z, x_first=True),
                )
            )

    # 4. Water Supply (Hot+Cold ceiling headers) & 5. Gravity Sloped Drainage (>= 2.0%)
    wx_r, wy_r = plan.water_riser_xy
    dx_s, dy_s = plan.drain_stack_xy
    for f in plan.furniture:
        room = plan.room_by_id(f.room_id)
        ceil_h = room.ceiling_h if room else plan.ceiling_h
        if f.needs_water:
            wp = MEPPoint(
                id=_next_pid("WTR"),
                system="water_supply",
                point_type="water_point",
                room_id=f.room_id,
                circuit_id=f"W1-WATER-{f.room_id.upper()}",
                x=round(f.cx, 3), y=round(f.cy, 3), z=0.55 if f.category != "shower" else 1.10,
                notes=f"Hot/Cold supply point for {f.name}",
            )
            points.append(wp)
            runs.append(
                MEPRun(
                    id=_next_rid("R_WTR"),
                    system="water_supply",
                    circuit_id=wp.circuit_id,
                    room_id=f.room_id,
                    layer=MEP_SYSTEM_META["water_supply"]["layer"],
                    conduit_spec=MEP_SYSTEM_META["water_supply"]["conduit_spec"],
                    points_3d=_ortho_path_3d((wx_r, wy_r), ceil_h - 0.22, (wp.x, wp.y), wp.z, ceil_h - 0.22),
                )
            )
        if f.needs_drain:
            dp = MEPPoint(
                id=_next_pid("DRN"),
                system="drainage",
                point_type="drain_point",
                room_id=f.room_id,
                circuit_id=f"D1-DRAIN-{f.room_id.upper()}",
                x=round(f.cx, 3), y=round(f.cy, 3), z=0.0,
                notes=f"Gravity drain trap for {f.name}",
            )
            points.append(dp)
            pts_3d, slope = _sloped_drain_path_3d((dp.x, dp.y), (dx_s, dy_s), slope_pct=2.0)
            runs.append(
                MEPRun(
                    id=_next_rid("R_DRN"),
                    system="drainage",
                    circuit_id=dp.circuit_id,
                    room_id=f.room_id,
                    layer=MEP_SYSTEM_META["drainage"]["layer"],
                    conduit_spec=MEP_SYSTEM_META["drainage"]["conduit_spec"],
                    points_3d=pts_3d,
                    slope_pct=slope,
                )
            )

    return MEPLayout(project_id=plan.project_id, points=points, runs=runs)


def _point_in_door_swing_deadzone(x: float, y: float, door: DoorSpec) -> bool:
    """Return True if point (x, y) lies inside the swept swing dead-zone behind a hinged door leaf."""
    if door.door_type in ("sliding", "opening"):
        return False
    hx, hy = door.hinge_point
    lx, ly = door.latch_point
    r = door.width_m
    dist = math.hypot(x - hx, y - hy)
    if dist < 0.04 or dist > r + 0.04:
        return False
    # Check angle lies inside [0°, swing_angle_deg] between closed-leaf vector u and swing normal n
    ux, uy = (lx - hx) / max(r, 1e-6), (ly - hy) / max(r, 1e-6)
    nx, ny = door.swing_normal
    vx, vy = (x - hx) / dist, (y - hy) / dist
    proj_u = vx * ux + vy * uy
    proj_n = vx * nx + vy * ny
    if proj_n <= 0.05:
        return False
    ang_deg = math.degrees(math.atan2(proj_n, proj_u))
    return 0.0 < ang_deg <= door.swing_angle_deg + 4.0


def audit_mep_construction_rules(
    plan: ArchitecturalPlan,
    layout: MEPLayout,
    *,
    min_wet_outlet_z_m: float = 1.20,
    min_wet_horizontal_clearance_m: float = 0.60,
    min_drainage_slope_pct: float = 1.0,
    min_power_data_separation_m: float = 0.10,
) -> list[dict[str, Any]]:
    """
    Deterministic G16 MEP construction-rule audit. Returns a list of structured violation dicts:
      1. Switch placed inside a hinged door swing dead-zone (behind open door leaf).
      2. Wet-zone / bathroom outlet placed below 1,200mm, lacking IP44 cover, or < 600mm from shower/tub.
      3. Drainage pipe run with gravity slope < 1.0% (or sloping uphill).
      4. Parallel unshielded power & ELV/data horizontal runs closer than 100mm over > 0.5m overlap.
    """
    violations: list[dict[str, Any]] = []

    # 1. Switch behind hinged door swing check
    for pt in layout.points:
        if pt.point_type == "switch":
            for door in plan.doors:
                if _point_in_door_swing_deadzone(pt.x, pt.y, door):
                    violations.append(
                        {
                            "rule": "G16_SWITCH_BEHIND_DOOR",
                            "target": f"{pt.id}@{door.id}",
                            "message": f"Switch '{pt.id}' falls inside hinged door '{door.id}' swing dead-zone; relocate to latch/handle side at 1300mm.",
                            "observed": {"x": pt.x, "y": pt.y, "z": pt.z, "door_hinge": door.hinge_point},
                            "threshold": "Outside door swing arc on latch side",
                        }
                    )

        # 2. Wet-zone outlet height, IP44 protection & horizontal clearance check
        if pt.system == "power" and pt.point_type.startswith("outlet"):
            room = plan.room_by_id(pt.room_id)
            if room is not None and room.is_wet_zone:
                if pt.z < min_wet_outlet_z_m or not pt.ip44_splash_proof:
                    violations.append(
                        {
                            "rule": "G16_WET_ZONE_UNSAFE_OUTLET",
                            "target": f"{pt.id}:{room.id}",
                            "message": f"Wet-zone outlet '{pt.id}' in '{room.name}' violates safety code (z={pt.z:.2f}m < {min_wet_outlet_z_m:.2f}m or missing IP44 splash cover).",
                            "observed": {"z_m": pt.z, "ip44_splash_proof": pt.ip44_splash_proof},
                            "threshold": {"min_z_m": min_wet_outlet_z_m, "ip44_splash_proof": True},
                        }
                    )
                for wz in plan.wet_zones:
                    if wz.room_id == room.id and wz.zone_kind in ("shower", "tub"):
                        d_wz = wz.distance_to_point(pt.x, pt.y)
                        if d_wz < min_wet_horizontal_clearance_m:
                            violations.append(
                                {
                                    "rule": "G16_WET_ZONE_UNSAFE_OUTLET",
                                    "target": f"{pt.id}:{wz.id}",
                                    "message": f"Outlet '{pt.id}' is only {d_wz*1000:.0f}mm from wet zone '{wz.id}' (minimum {min_wet_horizontal_clearance_m*1000:.0f}mm required).",
                                    "observed": {"distance_m": round(d_wz, 3)},
                                    "threshold": {"min_distance_m": min_wet_horizontal_clearance_m},
                                }
                            )

    # 3. Gravity drainage slope verification
    for run in layout.runs:
        if run.system == "drainage":
            # Verify both declared slope_pct AND actual 3D geometry slope on horizontal under-slab segments
            geom_slope: float | None = None
            horiz_total = 0.0
            drop_total = 0.0
            for i in range(len(run.points_3d) - 1):
                a, b = run.points_3d[i], run.points_3d[i + 1]
                dh = math.hypot(b[0] - a[0], b[1] - a[1])
                if dh >= 0.05:
                    horiz_total += dh
                    drop_total += (a[2] - b[2])  # positive = downward toward stack
            if horiz_total > 0.05:
                geom_slope = (drop_total / horiz_total) * 100.0
            eff_slope = geom_slope if geom_slope is not None else (run.slope_pct if run.slope_pct is not None else 0.0)
            if eff_slope < min_drainage_slope_pct:
                violations.append(
                    {
                        "rule": "G16_DRAINAGE_SLOPE_INSUFFICIENT",
                        "target": run.id,
                        "message": f"Drainage pipe '{run.id}' has insufficient gravity slope ({eff_slope:.2f}% < {min_drainage_slope_pct:.2f}%).",
                        "observed": {"slope_pct": round(eff_slope, 3)},
                        "threshold": {"min_slope_pct": min_drainage_slope_pct},
                    }
                )

    # 4. Power vs Data/ELV parallel floor EMI clearance check
    def _horiz_segs(run: MEPRun) -> list[tuple[float, float, float, float, float]]:
        segs = []
        for i in range(len(run.points_3d) - 1):
            a, b = run.points_3d[i], run.points_3d[i + 1]
            if math.hypot(b[0] - a[0], b[1] - a[1]) >= 0.50 and abs(a[2] - b[2]) < 0.05:
                segs.append((a[0], a[1], b[0], b[1], a[2]))
        return segs

    pwr_runs = [r for r in layout.runs if r.system == "power"]
    elv_runs = [r for r in layout.runs if r.system == "data_elv"]
    for pr in pwr_runs:
        for (px0, py0, px1, py1, pz) in _horiz_segs(pr):
            p_is_x = abs(py1 - py0) < 1e-3
            for er in elv_runs:
                for (ex0, ey0, ex1, ey1, ez) in _horiz_segs(er):
                    if abs(pz - ez) > 0.15:
                        continue
                    e_is_x = abs(ey1 - ey0) < 1e-3
                    if p_is_x and e_is_x:
                        sep = abs(py0 - ey0)
                        ov = min(max(px0, px1), max(ex0, ex1)) - max(min(px0, px1), min(ex0, ex1))
                        if ov > 0.50 and sep < min_power_data_separation_m:
                            violations.append(
                                {
                                    "rule": "G16_POWER_DATA_INTERFERENCE",
                                    "target": f"{pr.id}//{er.id}",
                                    "message": f"Parallel Power ({pr.id}) and Data/ELV ({er.id}) runs are only {sep*1000:.0f}mm apart over {ov:.2f}m.",
                                    "observed": {"separation_m": round(sep, 3), "overlap_m": round(ov, 2)},
                                    "threshold": {"min_separation_m": min_power_data_separation_m},
                                }
                            )
                    elif (not p_is_x) and (not e_is_x) and abs(px1 - px0) < 1e-3 and abs(ex1 - ex0) < 1e-3:
                        sep = abs(px0 - ex0)
                        ov = min(max(py0, py1), max(ey0, ey1)) - max(min(py0, py1), min(ey0, ey1))
                        if ov > 0.50 and sep < min_power_data_separation_m:
                            violations.append(
                                {
                                    "rule": "G16_POWER_DATA_INTERFERENCE",
                                    "target": f"{pr.id}//{er.id}",
                                    "message": f"Parallel Power ({pr.id}) and Data/ELV ({er.id}) runs are only {sep*1000:.0f}mm apart over {ov:.2f}m.",
                                    "observed": {"separation_m": round(sep, 3), "overlap_m": round(ov, 2)},
                                    "threshold": {"min_separation_m": min_power_data_separation_m},
                                }
                            )

    return violations
