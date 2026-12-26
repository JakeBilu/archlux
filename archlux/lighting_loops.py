"""
ArchLux Residential Two-Way Switch Loop Minimalist Auditor & 48V Magnetic Track Load Engine
===========================================================================================

Clean-room MIT module for residential lighting control schematic simplicity and
48V DC SELV magnetic track electrical engineering checks
(Gate ``G29_SWITCH_LOOP_AND_48V_TRACK_LOAD``):

1. **Minimalist Residential Two-Way / Intermediate Switch Loop Auditing**:
   Verifies one-way (1 switch), two-way (2 distinct switches, e.g. door entry +
   bedside or corridor ends), and intermediate (3+ switches) loop parity,
   prevents orphaned fixtures / dead switches, enforces legible gang plate
   limits (``<= 4`` gangs per wall plate), checks ergonomic separation between
   paired two-way switches (``>= 1,000 mm``), and catches mid-span wire-arc
   spaghetti crossings in minimalist switching diagrams.
2. **48V DC Magnetic Track Driver Headroom & Voltage-Drop Physics**:
   Computes exact two-part DC voltage drop (driver-to-track feeder + discrete
   per-head copper busbar drop along ``single_end``, ``center_feed``, or
   ``dual_end`` feed topologies at 50 deg C concealed-ceiling copper
   resistivity ``0.0193 ohm*mm2/m``), enforces ``>= 20%`` thermal/current driver
   headroom (``load_ratio <= 0.80``), ``<= 3.0%`` worst-case voltage drop
   (``<= 1.44 V`` at 48V DC), busbar continuous current limits (``<= 10 A``),
   and concealed driver maintenance hatch clearance (``>= 150 mm``).
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from archlux.electrical_layout import segments_properly_intersect

# Annealed copper resistivity at ~50 deg C concealed ceiling cavity temperature (ohm * mm^2 / m)
COPPER_RESISTIVITY_50C_OHM_MM2_PER_M: float = 0.0193

STANDARD_48V_DRIVER_SIZES_W: tuple[float, ...] = (100.0, 150.0, 200.0, 240.0, 300.0, 350.0, 400.0)
VALID_CONTROL_TYPES: frozenset[str] = frozenset({"one_way", "two_way", "intermediate"})
VALID_FEED_TOPOLOGIES: frozenset[str] = frozenset({"single_end", "center_feed", "dual_end"})


@dataclass
class SwitchPoint:
    """Physical lighting switch plate on a residential plan (mm)."""

    id: str
    room: str
    location_role: str  # "door_entry" | "bedside" | "corridor_end" | "stair_landing" | "local"
    x_mm: float
    y_mm: float
    gang_count: int = 1
    controlled_loop_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> SwitchPoint:
        return cls(
            id=str(raw["id"]),
            room=str(raw.get("room", "Room")),
            location_role=str(raw.get("location_role", "local")),
            x_mm=float(raw["x_mm"]),
            y_mm=float(raw["y_mm"]),
            gang_count=int(raw.get("gang_count", 1)),
            controlled_loop_ids=[str(x) for x in raw.get("controlled_loop_ids", [])],
        )


@dataclass
class LightingFixture:
    """Residential luminaire assigned to a switching loop (mm)."""

    id: str
    room: str
    fixture_type: str  # "downlight" | "cove_led" | "pendant" | "track_48v" | "wall_sconce"
    x_mm: float
    y_mm: float
    wattage_w: float
    cct_k: int = 3000
    loop_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> LightingFixture:
        return cls(
            id=str(raw["id"]),
            room=str(raw.get("room", "Room")),
            fixture_type=str(raw.get("fixture_type", "downlight")),
            x_mm=float(raw["x_mm"]),
            y_mm=float(raw["y_mm"]),
            wattage_w=float(raw.get("wattage_w", 9.0)),
            cct_k=int(raw.get("cct_k", 3000)),
            loop_id=str(raw.get("loop_id", "")),
        )


@dataclass
class SwitchLoop:
    """Logical residential lighting switching loop (1-way, 2-way, or intermediate)."""

    id: str
    label: str
    room: str
    control_type: str  # "one_way" | "two_way" | "intermediate"
    switch_ids: list[str] = field(default_factory=list)
    fixture_ids: list[str] = field(default_factory=list)
    wire_waypoints_mm: list[tuple[float, float]] = field(default_factory=list)
    color_hex: str = "#111111"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "room": self.room,
            "control_type": self.control_type,
            "switch_ids": list(self.switch_ids),
            "fixture_ids": list(self.fixture_ids),
            "wire_waypoints_mm": [[float(x), float(y)] for x, y in self.wire_waypoints_mm],
            "color_hex": self.color_hex,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> SwitchLoop:
        return cls(
            id=str(raw["id"]),
            label=str(raw.get("label", raw["id"])),
            room=str(raw.get("room", "Room")),
            control_type=str(raw.get("control_type", "one_way")),
            switch_ids=[str(s) for s in raw.get("switch_ids", [])],
            fixture_ids=[str(f) for f in raw.get("fixture_ids", [])],
            wire_waypoints_mm=[(float(pt[0]), float(pt[1])) for pt in raw.get("wire_waypoints_mm", [])],
            color_hex=str(raw.get("color_hex", "#111111")),
        )


@dataclass
class MagneticTrackHead:
    """Individual 48V DC magnetic luminaire clipped into a track rail."""

    id: str
    head_type: str  # "flood_linear" | "grille_spot" | "accent_spot" | "pendant" | "wall_washer"
    position_m: float
    wattage_w: float
    cct_k: int = 3000

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> MagneticTrackHead:
        return cls(
            id=str(raw["id"]),
            head_type=str(raw.get("head_type", "grille_spot")),
            position_m=float(raw["position_m"]),
            wattage_w=float(raw["wattage_w"]),
            cct_k=int(raw.get("cct_k", 3000)),
        )


@dataclass
class MagneticTrackRun:
    """48V DC SELV magnetic lighting track run with remote constant-voltage driver."""

    id: str
    label: str
    room: str
    loop_id: str
    length_m: float
    feeder_length_m: float = 2.5
    nominal_voltage_v: float = 48.0
    conductor_area_mm2: float = 2.5
    track_busbar_area_mm2: float = 2.5
    feed_topology: str = "single_end"  # "single_end" | "center_feed" | "dual_end"
    driver_rated_w: float = 200.0
    driver_rated_a: float | None = None
    driver_access_clear_mm: float = 200.0
    heads: list[MagneticTrackHead] = field(default_factory=list)

    def effective_driver_rated_a(self) -> float:
        if self.driver_rated_a is not None:
            return float(self.driver_rated_a)
        return float(self.driver_rated_w) / max(float(self.nominal_voltage_v), 1e-6)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "room": self.room,
            "loop_id": self.loop_id,
            "length_m": self.length_m,
            "feeder_length_m": self.feeder_length_m,
            "nominal_voltage_v": self.nominal_voltage_v,
            "conductor_area_mm2": self.conductor_area_mm2,
            "track_busbar_area_mm2": self.track_busbar_area_mm2,
            "feed_topology": self.feed_topology,
            "driver_rated_w": self.driver_rated_w,
            "driver_rated_a": self.driver_rated_a,
            "driver_access_clear_mm": self.driver_access_clear_mm,
            "heads": [h.to_dict() for h in self.heads],
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> MagneticTrackRun:
        return cls(
            id=str(raw["id"]),
            label=str(raw.get("label", raw["id"])),
            room=str(raw.get("room", "Room")),
            loop_id=str(raw.get("loop_id", "")),
            length_m=float(raw["length_m"]),
            feeder_length_m=float(raw.get("feeder_length_m", 2.5)),
            nominal_voltage_v=float(raw.get("nominal_voltage_v", 48.0)),
            conductor_area_mm2=float(raw.get("conductor_area_mm2", 2.5)),
            track_busbar_area_mm2=float(raw.get("track_busbar_area_mm2", 2.5)),
            feed_topology=str(raw.get("feed_topology", "single_end")),
            driver_rated_w=float(raw.get("driver_rated_w", 200.0)),
            driver_rated_a=None if raw.get("driver_rated_a") is None else float(raw["driver_rated_a"]),
            driver_access_clear_mm=float(raw.get("driver_access_clear_mm", 200.0)),
            heads=[MagneticTrackHead.from_dict(h) for h in raw.get("heads", [])],
        )


@dataclass
class LightingLoopPlan:
    """Combined residential switch-loop diagram and 48V magnetic track load schedule."""

    project_id: str
    title: str
    switches: list[SwitchPoint] = field(default_factory=list)
    fixtures: list[LightingFixture] = field(default_factory=list)
    loops: list[SwitchLoop] = field(default_factory=list)
    magnetic_tracks: list[MagneticTrackRun] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "title": self.title,
            "switches": [s.to_dict() for s in self.switches],
            "fixtures": [f.to_dict() for f in self.fixtures],
            "loops": [lp.to_dict() for lp in self.loops],
            "magnetic_tracks": [t.to_dict() for t in self.magnetic_tracks],
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> LightingLoopPlan:
        return cls(
            project_id=str(raw.get("project_id", "archlux-lighting-loops")),
            title=str(raw.get("title", "Residential Lighting Loops & 48V Track Schedule")),
            switches=[SwitchPoint.from_dict(s) for s in raw.get("switches", [])],
            fixtures=[LightingFixture.from_dict(f) for f in raw.get("fixtures", [])],
            loops=[SwitchLoop.from_dict(lp) for lp in raw.get("loops", [])],
            magnetic_tracks=[MagneticTrackRun.from_dict(t) for t in raw.get("magnetic_tracks", [])],
        )

    def save_json(self, path: str | Path) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        return out

    @classmethod
    def load_json(cls, path: str | Path) -> LightingLoopPlan:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def compute_48v_track_metrics(run: MagneticTrackRun) -> dict[str, Any]:
    """
    Compute exact 48V DC current headroom and worst-case round-trip voltage drop.

    Separates:
      * Remote driver-to-track feeder drop (``feeder_length_m``, ``conductor_area_mm2``)
      * Discrete per-head busbar drop along ``single_end``, ``center_feed``, or ``dual_end`` rails.
    """
    v_nom = max(float(run.nominal_voltage_v), 1e-6)
    r_feeder_per_m = 2.0 * COPPER_RESISTIVITY_50C_OHM_MM2_PER_M / max(float(run.conductor_area_mm2), 0.1)
    r_bus_per_m = 2.0 * COPPER_RESISTIVITY_50C_OHM_MM2_PER_M / max(float(run.track_busbar_area_mm2), 0.1)

    total_load_w = sum(max(0.0, float(h.wattage_w)) for h in run.heads)
    total_current_a = total_load_w / v_nom
    rated_w = max(float(run.driver_rated_w), 1e-6)
    rated_a = max(run.effective_driver_rated_a(), 1e-6)

    power_load_ratio = total_load_w / rated_w
    current_load_ratio = total_current_a / rated_a
    headroom_pct = (1.0 - max(power_load_ratio, current_load_ratio)) * 100.0

    # Feeder drop
    topo = run.feed_topology
    if topo == "dual_end":
        dv_feeder = r_feeder_per_m * max(0.0, run.feeder_length_m) * (0.5 * total_current_a)
    else:
        dv_feeder = r_feeder_per_m * max(0.0, run.feeder_length_m) * total_current_a

    # Per-head track busbar drop
    length_m = max(float(run.length_m), 1e-6)
    head_currents = [(max(0.0, min(length_m, float(h.position_m))), max(0.0, float(h.wattage_w)) / v_nom) for h in run.heads]
    dv_bus_max = 0.0
    worst_pos_m = 0.0

    if head_currents:
        if topo == "single_end":
            for pos_k, _ in head_currents:
                dv_k = sum(r_bus_per_m * cur_i * min(pos_i, pos_k) for pos_i, cur_i in head_currents)
                if dv_k > dv_bus_max:
                    dv_bus_max = dv_k
                    worst_pos_m = pos_k
        elif topo == "center_feed":
            mid = 0.5 * length_m
            left_side = [(mid - pos, cur) for pos, cur in head_currents if pos < mid]
            right_side = [(pos - mid, cur) for pos, cur in head_currents if pos >= mid]
            for side, sign in ((left_side, -1.0), (right_side, 1.0)):
                for dist_k, _ in side:
                    dv_k = sum(r_bus_per_m * cur_i * min(dist_i, dist_k) for dist_i, cur_i in side)
                    if dv_k > dv_bus_max:
                        dv_bus_max = dv_k
                        worst_pos_m = mid + sign * dist_k
        else:  # dual_end symmetric feeds at x=0 and x=L
            ordered = sorted(head_currents, key=lambda item: item[0])
            # Exact resistive superposition for parallel busbar fed at 0 and L
            i_left = sum(cur * (length_m - pos) / length_m for pos, cur in ordered)
            running_i = i_left
            prev_x = 0.0
            dv_acc = 0.0
            for pos_k, cur_k in ordered:
                dv_acc += r_bus_per_m * (pos_k - prev_x) * running_i
                if dv_acc > dv_bus_max:
                    dv_bus_max = dv_acc
                    worst_pos_m = pos_k
                running_i -= cur_k
                prev_x = pos_k

    dv_total_v = dv_feeder + dv_bus_max
    dv_pct = (dv_total_v / v_nom) * 100.0
    min_head_v = v_nom - dv_total_v

    return {
        "track_id": run.id,
        "label": run.label,
        "feed_topology": topo,
        "head_count": len(run.heads),
        "total_load_w": round(total_load_w, 2),
        "driver_rated_w": round(rated_w, 2),
        "total_current_a": round(total_current_a, 3),
        "driver_rated_a": round(rated_a, 3),
        "power_load_ratio": round(power_load_ratio, 4),
        "current_load_ratio": round(current_load_ratio, 4),
        "headroom_pct": round(headroom_pct, 2),
        "feeder_drop_v": round(dv_feeder, 4),
        "busbar_drop_v": round(dv_bus_max, 4),
        "voltage_drop_v": round(dv_total_v, 4),
        "voltage_drop_pct": round(dv_pct, 3),
        "min_head_voltage_v": round(min_head_v, 3),
        "worst_drop_pos_m": round(worst_pos_m, 2),
    }


def recommend_48v_track_fix(
    run: MagneticTrackRun,
    *,
    min_headroom_pct: float = 20.0,
    max_voltage_drop_pct: float = 3.0,
) -> MagneticTrackRun:
    """Return a repaired copy of ``MagneticTrackRun`` meeting >=20% headroom & <=3% voltage drop."""
    fixed = MagneticTrackRun.from_dict(run.to_dict())
    fixed.driver_access_clear_mm = max(fixed.driver_access_clear_mm, 180.0)
    for h in fixed.heads:
        h.position_m = max(0.05, min(fixed.length_m - 0.05, h.position_m))

    total_w = sum(max(0.0, h.wattage_w) for h in fixed.heads)
    req_w = total_w / max(1.0 - min_headroom_pct / 100.0, 0.2)
    chosen_w = next((sz for sz in STANDARD_48V_DRIVER_SIZES_W if sz >= req_w), math.ceil(req_w / 50.0) * 50.0)
    if fixed.driver_rated_w < chosen_w:
        fixed.driver_rated_w = float(chosen_w)
        fixed.driver_rated_a = None

    # Escalate feed topology & conductor gauge until voltage drop <= max_voltage_drop_pct
    for topo in (fixed.feed_topology, "center_feed", "dual_end"):
        fixed.feed_topology = topo
        if compute_48v_track_metrics(fixed)["voltage_drop_pct"] <= max_voltage_drop_pct:
            return fixed
    for gauge in (2.5, 4.0, 6.0):
        if fixed.conductor_area_mm2 < gauge:
            fixed.conductor_area_mm2 = gauge
        if compute_48v_track_metrics(fixed)["voltage_drop_pct"] <= max_voltage_drop_pct:
            return fixed
    return fixed


def _loop_segments(
    lp: SwitchLoop,
    sw_map: dict[str, SwitchPoint],
    fx_map: dict[str, LightingFixture],
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    if len(lp.wire_waypoints_mm) >= 2:
        pts = list(lp.wire_waypoints_mm)
        return [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    pts = []
    for sid in lp.switch_ids:
        if sid in sw_map:
            pts.append((sw_map[sid].x_mm, sw_map[sid].y_mm))
    for fid in lp.fixture_ids:
        if fid in fx_map:
            pts.append((fx_map[fid].x_mm, fx_map[fid].y_mm))
    return [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]


def audit_lighting_loops_and_48v_tracks(
    plan: LightingLoopPlan,
    *,
    max_gangs_per_plate: int = 4,
    min_two_way_switch_separation_mm: float = 1000.0,
    max_diagram_crossings: int = 0,
    min_driver_headroom_pct: float = 20.0,
    max_voltage_drop_pct: float = 3.0,
    max_busbar_current_a: float = 10.0,
    min_driver_access_clear_mm: float = 150.0,
) -> dict[str, Any]:
    """
    Audit residential switching-loop simplicity and 48V magnetic track loads
    for Gate ``G29_SWITCH_LOOP_AND_48V_TRACK_LOAD``.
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

    sw_map = {s.id: s for s in plan.switches}
    fx_map = {f.id: f for f in plan.fixtures}
    lp_map = {lp.id: lp for lp in plan.loops}

    # 1. Switch plate gang limits & dead switch checks
    for sw in plan.switches:
        if sw.gang_count < 1 or sw.gang_count > max_gangs_per_plate:
            add_v(
                "minimalist_gang_limit",
                sw.id,
                f"Switch plate {sw.id} has {sw.gang_count} gangs (exceeds minimalist residential limit <= {max_gangs_per_plate}).",
                sw.gang_count,
                f"1..{max_gangs_per_plate} gangs",
            )
        if len(sw.controlled_loop_ids) > sw.gang_count:
            add_v(
                "minimalist_gang_limit",
                sw.id,
                f"Switch plate {sw.id} controls {len(sw.controlled_loop_ids)} loops but is rated {sw.gang_count}-gang.",
                {"loops": len(sw.controlled_loop_ids), "gangs": sw.gang_count},
                "len(controlled_loop_ids) <= gang_count",
            )
        if not sw.controlled_loop_ids:
            add_v(
                "switch_control_parity",
                sw.id,
                f"Switch plate {sw.id} is a dead switch controlling 0 lighting loops.",
                0,
                ">= 1 loop",
            )
        for lid in sw.controlled_loop_ids:
            if lid not in lp_map:
                add_v(
                    "switch_control_parity",
                    f"{sw.id}->{lid}",
                    f"Switch {sw.id} references unknown lighting loop '{lid}'.",
                    lid,
                    "declared SwitchLoop.id",
                )

    # 2. Orphan fixture check
    for fx in plan.fixtures:
        if fx.loop_id not in lp_map or fx.id not in lp_map[fx.loop_id].fixture_ids:
            add_v(
                "orphan_fixture",
                fx.id,
                f"Fixture {fx.id} is orphaned or not registered in loop '{fx.loop_id}'.",
                fx.loop_id,
                "assigned to valid SwitchLoop",
            )

    # 3. Switching loop topology (1-way / 2-way / intermediate) & ergonomic switch spacing
    for lp in plan.loops:
        if lp.control_type not in VALID_CONTROL_TYPES:
            add_v(
                "switch_control_parity",
                lp.id,
                f"Loop {lp.id} uses invalid control_type '{lp.control_type}'.",
                lp.control_type,
                sorted(VALID_CONTROL_TYPES),
            )
        unique_sw = list(dict.fromkeys(lp.switch_ids))
        missing_sw = [sid for sid in unique_sw if sid not in sw_map]
        if missing_sw:
            add_v(
                "switch_control_parity",
                lp.id,
                f"Loop {lp.id} references unknown switch IDs: {missing_sw}.",
                missing_sw,
                "declared SwitchPoint IDs",
            )
        if lp.control_type == "one_way" and len(unique_sw) != 1:
            add_v(
                "switch_control_parity",
                lp.id,
                f"One-way loop {lp.id} must have exactly 1 switch (found {len(unique_sw)}).",
                len(unique_sw),
                1,
            )
        elif lp.control_type == "two_way" and len(unique_sw) != 2:
            add_v(
                "switch_control_parity",
                lp.id,
                f"Two-way loop {lp.id} must have exactly 2 paired switches (found {len(unique_sw)}).",
                len(unique_sw),
                2,
            )
        elif lp.control_type == "intermediate" and len(unique_sw) < 3:
            add_v(
                "switch_control_parity",
                lp.id,
                f"Intermediate multi-way loop {lp.id} requires >= 3 switches (found {len(unique_sw)}).",
                len(unique_sw),
                ">= 3",
            )

        if not lp.fixture_ids:
            add_v(
                "switch_control_parity",
                lp.id,
                f"Loop {lp.id} has 0 assigned fixtures.",
                0,
                ">= 1 fixture",
            )
        for fid in lp.fixture_ids:
            if fid not in fx_map:
                add_v(
                    "switch_control_parity",
                    f"{lp.id}->{fid}",
                    f"Loop {lp.id} references unknown fixture '{fid}'.",
                    fid,
                    "declared LightingFixture.id",
                )

        # Paired two-way / intermediate switches must be physically separated (not stacked on same stud)
        valid_sw_objs = [sw_map[sid] for sid in unique_sw if sid in sw_map]
        for i in range(len(valid_sw_objs)):
            for j in range(i + 1, len(valid_sw_objs)):
                a, b = valid_sw_objs[i], valid_sw_objs[j]
                if lp.id not in a.controlled_loop_ids:
                    add_v(
                        "switch_control_parity",
                        f"{lp.id}:{a.id}",
                        f"Switch {a.id} missing back-reference to loop {lp.id}.",
                        a.controlled_loop_ids,
                        f"contains '{lp.id}'",
                    )
                if lp.id not in b.controlled_loop_ids:
                    add_v(
                        "switch_control_parity",
                        f"{lp.id}:{b.id}",
                        f"Switch {b.id} missing back-reference to loop {lp.id}.",
                        b.controlled_loop_ids,
                        f"contains '{lp.id}'",
                    )
                dist = math.hypot(a.x_mm - b.x_mm, a.y_mm - b.y_mm)
                if dist < min_two_way_switch_separation_mm:
                    add_v(
                        "two_way_ergonomics",
                        f"{lp.id}:{a.id}|{b.id}",
                        (
                            f"Multi-way loop {lp.id} switches {a.id} and {b.id} are only {dist:.0f} mm apart "
                            f"(< {min_two_way_switch_separation_mm:.0f} mm); redundant two-way leg."
                        ),
                        round(dist, 1),
                        f">= {min_two_way_switch_separation_mm} mm",
                    )

    # 4. Minimalist switching loop diagram crossings
    seg_records: list[tuple[str, tuple[float, float], tuple[float, float]]] = []
    for lp in plan.loops:
        for p1, p2 in _loop_segments(lp, sw_map, fx_map):
            seg_records.append((lp.id, p1, p2))

    crossings = 0
    seen_cross: set[tuple[str, str]] = set()
    for i in range(len(seg_records)):
        lid_a, a1, a2 = seg_records[i]
        for j in range(i + 1, len(seg_records)):
            lid_b, b1, b2 = seg_records[j]
            if lid_a == lid_b:
                continue
            if segments_properly_intersect(a1, a2, b1, b2):
                pair = (min(lid_a, lid_b), max(lid_a, lid_b))
                crossings += 1
                if pair not in seen_cross:
                    seen_cross.add(pair)
                    if crossings > max_diagram_crossings:
                        add_v(
                            "loop_diagram_crossing",
                            f"{pair[0]}x{pair[1]}",
                            f"Switching loops {pair[0]} and {pair[1]} cross mid-span; reroute for minimalist schematic clarity.",
                            {"crossings": crossings},
                            f"<= {max_diagram_crossings} crossings",
                        )

    # 5. 48V Magnetic Track Driver Headroom, Voltage Drop, Busbar Limit & Maintenance Access
    track_reports: list[dict[str, Any]] = []
    min_headroom_obs: float | None = None
    max_vdrop_obs: float | None = None

    for trk in plan.magnetic_tracks:
        m = compute_48v_track_metrics(trk)
        track_reports.append(m)
        min_headroom_obs = m["headroom_pct"] if min_headroom_obs is None else min(min_headroom_obs, m["headroom_pct"])
        max_vdrop_obs = m["voltage_drop_pct"] if max_vdrop_obs is None else max(max_vdrop_obs, m["voltage_drop_pct"])

        if trk.loop_id not in lp_map:
            add_v(
                "track_48v_loop_link",
                trk.id,
                f"48V magnetic track {trk.id} references unknown switch loop '{trk.loop_id}'.",
                trk.loop_id,
                "declared SwitchLoop.id",
            )
        if trk.feed_topology not in VALID_FEED_TOPOLOGIES:
            add_v(
                "track_48v_topology",
                trk.id,
                f"48V track {trk.id} uses unknown feed topology '{trk.feed_topology}'.",
                trk.feed_topology,
                sorted(VALID_FEED_TOPOLOGIES),
            )
        if not trk.heads:
            add_v(
                "track_48v_heads",
                trk.id,
                f"48V track {trk.id} has 0 magnetic luminaire heads assigned.",
                0,
                ">= 1 head",
            )
        for h in trk.heads:
            if h.position_m < 0.0 or h.position_m > trk.length_m:
                add_v(
                    "track_48v_head_bounds",
                    f"{trk.id}:{h.id}",
                    f"Track head {h.id} position {h.position_m:.2f} m falls outside [0, {trk.length_m:.2f}] m.",
                    h.position_m,
                    f"[0.0, {trk.length_m}] m",
                )
        if m["headroom_pct"] < min_driver_headroom_pct - 1e-6:
            add_v(
                "track_48v_driver_headroom",
                trk.id,
                (
                    f"48V driver on {trk.id} has only {m['headroom_pct']:.1f}% headroom "
                    f"({m['total_load_w']:.1f} W / {m['driver_rated_w']:.0f} W, "
                    f"{m['total_current_a']:.2f} A / {m['driver_rated_a']:.2f} A; requires >= {min_driver_headroom_pct:.0f}%)."
                ),
                {
                    "headroom_pct": m["headroom_pct"],
                    "total_load_w": m["total_load_w"],
                    "driver_rated_w": m["driver_rated_w"],
                    "total_current_a": m["total_current_a"],
                    "driver_rated_a": m["driver_rated_a"],
                },
                f">= {min_driver_headroom_pct}% headroom (load <= {100.0 - min_driver_headroom_pct:.0f}%)",
            )
        if m["voltage_drop_pct"] > max_voltage_drop_pct + 1e-6:
            add_v(
                "track_48v_voltage_drop",
                trk.id,
                (
                    f"48V track {trk.id} worst-case voltage drop is {m['voltage_drop_v']:.2f} V "
                    f"({m['voltage_drop_pct']:.2f}% > {max_voltage_drop_pct:.1f}% limit; "
                    f"farthest head drops to {m['min_head_voltage_v']:.2f} V)."
                ),
                {
                    "voltage_drop_v": m["voltage_drop_v"],
                    "voltage_drop_pct": m["voltage_drop_pct"],
                    "min_head_voltage_v": m["min_head_voltage_v"],
                    "feed_topology": trk.feed_topology,
                    "conductor_area_mm2": trk.conductor_area_mm2,
                },
                f"<= {max_voltage_drop_pct}% (<= {trk.nominal_voltage_v * max_voltage_drop_pct / 100.0:.2f} V)",
            )
        if m["total_current_a"] > max_busbar_current_a + 1e-6:
            add_v(
                "track_48v_busbar_current",
                trk.id,
                f"48V track {trk.id} total current ({m['total_current_a']:.2f} A) exceeds {max_busbar_current_a:.1f} A busbar ceiling.",
                m["total_current_a"],
                f"<= {max_busbar_current_a} A",
            )
        if trk.driver_access_clear_mm < min_driver_access_clear_mm:
            add_v(
                "track_48v_driver_access",
                trk.id,
                f"48V driver on {trk.id} maintenance hatch clearance is {trk.driver_access_clear_mm:.0f} mm (< {min_driver_access_clear_mm:.0f} mm).",
                trk.driver_access_clear_mm,
                f">= {min_driver_access_clear_mm} mm",
            )

    return {
        "project_id": plan.project_id,
        "switch_count": len(plan.switches),
        "fixture_count": len(plan.fixtures),
        "loop_count": len(plan.loops),
        "track_count": len(plan.magnetic_tracks),
        "diagram_crossings": crossings,
        "min_driver_headroom_pct": min_headroom_obs,
        "max_voltage_drop_pct": max_vdrop_obs,
        "tracks": track_reports,
        "violations": violations,
        "passed": len(violations) == 0,
    }


def export_lighting_loops_svg(
    plan: LightingLoopPlan,
    out_path: str | Path | None = None,
    *,
    width_px: int = 1040,
    height_px: int = 620,
) -> str:
    """Render a Swiss-minimalist residential switch-loop diagram & 48V magnetic track load sheet SVG."""
    audit = audit_lighting_loops_and_48v_tracks(plan)
    sw_map = {s.id: s for s in plan.switches}
    fx_map = {f.id: f for f in plan.fixtures}

    # Plan coordinate bounds
    xs = [s.x_mm for s in plan.switches] + [f.x_mm for f in plan.fixtures]
    ys = [s.y_mm for s in plan.switches] + [f.y_mm for f in plan.fixtures]
    for lp in plan.loops:
        for px, py in lp.wire_waypoints_mm:
            xs.append(px)
            ys.append(py)
    min_x, max_x = (min(xs), max(xs)) if xs else (0.0, 6000.0)
    min_y, max_y = (min(ys), max(ys)) if ys else (0.0, 4000.0)
    span_x = max(max_x - min_x, 1000.0)
    span_y = max(max_y - min_y, 1000.0)

    plan_box_x, plan_box_y, plan_box_w, plan_box_h = 36.0, 72.0, 620.0, 490.0
    scale = min((plan_box_w - 80.0) / span_x, (plan_box_h - 80.0) / span_y)
    ox = plan_box_x + (plan_box_w - span_x * scale) * 0.5
    oy = plan_box_y + (plan_box_h - span_y * scale) * 0.5

    def sx(x_mm: float) -> float:
        return ox + (x_mm - min_x) * scale

    def sy(y_mm: float) -> float:
        return oy + (max_y - y_mm) * scale

    verdict_str = "PASS" if audit["passed"] else f"FAIL ({len(audit['violations'])})"
    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width_px} {height_px}" '
        f'width="{width_px}" height="{height_px}" style="background:#ffffff">',
        "<style>"
        "text{font-family:ui-monospace,'SF Mono',Menlo,Consolas,monospace;fill:#111111}"
        ".title{font:700 13px 'Inter','Helvetica Neue',Arial,sans-serif;fill:#111111}"
        ".meta{font-size:10px;fill:#64748b}"
        ".lbl{font-size:9px;fill:#111111}"
        "</style>",
        f'<text class="title" x="28" y="30">{escape(plan.title)}</text>',
        f'<text class="meta" x="28" y="46">ArchLux G29 Switch Loops &amp; 48V Magnetic Track · '
        f'Loops {audit["loop_count"]} · Crossings {audit["diagram_crossings"]} · '
        f'Min Headroom {audit["min_driver_headroom_pct"]}% · Max Drop {audit["max_voltage_drop_pct"]}% · '
        f'{verdict_str}</text>',
        f'<line x1="28" y1="54" x2="{width_px - 28}" y2="54" stroke="#111111" stroke-width="0.75"/>',
        f'<rect x="{plan_box_x:.1f}" y="{plan_box_y:.1f}" width="{plan_box_w:.1f}" height="{plan_box_h:.1f}" '
        'fill="#fafafa" stroke="#cbd5e1" stroke-width="0.9"/>',
    ]

    # Minimalist dashed switching loops
    for lp in plan.loops:
        segs = _loop_segments(lp, sw_map, fx_map)
        for a, b in segs:
            parts.append(
                f'<line x1="{sx(a[0]):.1f}" y1="{sy(a[1]):.1f}" x2="{sx(b[0]):.1f}" y2="{sy(b[1]):.1f}" '
                f'stroke="{escape(lp.color_hex)}" stroke-width="1.35" stroke-dasharray="5 3"/>'
            )

    # Fixtures
    for fx in plan.fixtures:
        cx, cy = sx(fx.x_mm), sy(fx.y_mm)
        if fx.fixture_type == "track_48v":
            parts.append(f'<rect x="{cx - 11:.1f}" y="{cy - 4:.1f}" width="22" height="8" fill="#111111"/>')
        else:
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="6" fill="#ffffff" stroke="#111111" stroke-width="1.2"/>')
        parts.append(f'<text class="lbl" x="{cx:.1f}" y="{cy - 10:.1f}" text-anchor="middle">{escape(fx.id)}</text>')

    # Switches
    for sw in plan.switches:
        cx, cy = sx(sw.x_mm), sy(sw.y_mm)
        parts.append(f'<rect x="{cx - 7:.1f}" y="{cy - 7:.1f}" width="14" height="14" fill="#d93a1c" stroke="#111111" stroke-width="0.9"/>')
        parts.append(f'<text class="lbl" x="{cx:.1f}" y="{cy + 18:.1f}" text-anchor="middle">{escape(sw.id)} ({sw.gang_count}G)</text>')

    # Right column: 48V Magnetic Track Load & Voltage-Drop Cards
    card_x = 678.0
    card_y = 72.0
    card_w = 334.0
    parts.append(f'<text class="title" x="{card_x:.1f}" y="{card_y + 14:.1f}">48V DC Magnetic Track Schedule</text>')
    cur_y = card_y + 28.0
    for trk_m in audit["tracks"]:
        ok_hr = trk_m["headroom_pct"] >= 20.0
        ok_vd = trk_m["voltage_drop_pct"] <= 3.0
        border = "#15803d" if (ok_hr and ok_vd) else "#d93a1c"
        parts.append(
            f'<rect x="{card_x:.1f}" y="{cur_y:.1f}" width="{card_w:.1f}" height="114" '
            f'fill="#ffffff" stroke="{border}" stroke-width="1"/>'
        )
        parts.append(f'<text class="lbl" x="{card_x + 10:.1f}" y="{cur_y + 18:.1f}" font-weight="700">{escape(trk_m["track_id"])} · {escape(trk_m["feed_topology"])}</text>')
        parts.append(
            f'<text class="meta" x="{card_x + 10:.1f}" y="{cur_y + 34:.1f}">'
            f'Load {trk_m["total_load_w"]:.1f}W / {trk_m["driver_rated_w"]:.0f}W · '
            f'{trk_m["total_current_a"]:.2f}A / {trk_m["driver_rated_a"]:.2f}A</text>'
        )
        # Load utilization bar (80% threshold line)
        bx, by, bw, bh = card_x + 10.0, cur_y + 44.0, card_w - 20.0, 12.0
        fill_w = min(bw, bw * max(0.0, trk_m["power_load_ratio"]))
        bar_col = "#15803d" if ok_hr else "#d93a1c"
        parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="#f1f5f9" stroke="#cbd5e1" stroke-width="0.6"/>')
        parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{fill_w:.1f}" height="{bh:.1f}" fill="{bar_col}"/>')
        parts.append(f'<line x1="{bx + bw * 0.8:.1f}" y1="{by - 3:.1f}" x2="{bx + bw * 0.8:.1f}" y2="{by + bh + 3:.1f}" stroke="#111111" stroke-width="1"/>')
        parts.append(
            f'<text class="lbl" x="{card_x + 10:.1f}" y="{cur_y + 74:.1f}">'
            f'Headroom: {trk_m["headroom_pct"]:.1f}% (&ge;20%) · Drop: {trk_m["voltage_drop_v"]:.2f}V ({trk_m["voltage_drop_pct"]:.2f}% &le;3%)</text>'
        )
        parts.append(
            f'<text class="meta" x="{card_x + 10:.1f}" y="{cur_y + 92:.1f}">'
            f'Farthest Head: {trk_m["min_head_voltage_v"]:.2f}V DC @ {trk_m["worst_drop_pos_m"]:.1f}m</text>'
        )
        cur_y += 128.0

    parts.append("</svg>")
    svg = "\n".join(parts)
    if out_path is not None:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(svg, encoding="utf-8")
    return svg


def build_demo_lighting_loop_plan() -> LightingLoopPlan:
    """Clean-room residential 2-way/intermediate switch loop + 48V magnetic track plan passing Gate G29."""
    switches = [
        SwitchPoint(
            id="SW_Living_Entry",
            room="Living",
            location_role="door_entry",
            x_mm=300.0,
            y_mm=600.0,
            gang_count=2,
            controlled_loop_ids=["L1_Living_Track48V", "L2_Living_Cove3000K"],
        ),
        SwitchPoint(
            id="SW_Hall_End",
            room="Living",
            location_role="corridor_end",
            x_mm=5600.0,
            y_mm=600.0,
            gang_count=1,
            controlled_loop_ids=["L1_Living_Track48V"],
        ),
        SwitchPoint(
            id="SW_Master_Door",
            room="Master",
            location_role="door_entry",
            x_mm=600.0,
            y_mm=3000.0,
            gang_count=2,
            controlled_loop_ids=["L3_Master_Main_3Way", "L4_Master_Track48V"],
        ),
        SwitchPoint(
            id="SW_Bed_Left",
            room="Master",
            location_role="bedside",
            x_mm=2400.0,
            y_mm=4100.0,
            gang_count=2,
            controlled_loop_ids=["L3_Master_Main_3Way", "L4_Master_Track48V"],
        ),
        SwitchPoint(
            id="SW_Bed_Right",
            room="Master",
            location_role="bedside",
            x_mm=4400.0,
            y_mm=4100.0,
            gang_count=1,
            controlled_loop_ids=["L3_Master_Main_3Way"],
        ),
    ]

    fixtures = [
        LightingFixture("FX_TRK_Liv_A", "Living", "track_48v", 2000.0, 1400.0, 60.0, 3000, "L1_Living_Track48V"),
        LightingFixture("FX_TRK_Liv_B", "Living", "track_48v", 4200.0, 1400.0, 58.0, 3000, "L1_Living_Track48V"),
        LightingFixture("FX_Cove_Liv", "Living", "cove_led", 1200.0, 300.0, 45.0, 3000, "L2_Living_Cove3000K"),
        LightingFixture("FX_DL_Mst_A", "Master", "downlight", 2400.0, 3300.0, 12.0, 4000, "L3_Master_Main_3Way"),
        LightingFixture("FX_DL_Mst_B", "Master", "downlight", 4200.0, 3300.0, 12.0, 4000, "L3_Master_Main_3Way"),
        LightingFixture("FX_TRK_Mst", "Master", "track_48v", 1500.0, 4100.0, 68.0, 3000, "L4_Master_Track48V"),
    ]

    loops = [
        SwitchLoop(
            id="L1_Living_Track48V",
            label="Living 48V Magnetic Track (2-Way)",
            room="Living",
            control_type="two_way",
            switch_ids=["SW_Living_Entry", "SW_Hall_End"],
            fixture_ids=["FX_TRK_Liv_A", "FX_TRK_Liv_B"],
            wire_waypoints_mm=[
                (300.0, 600.0),
                (2000.0, 1400.0),
                (4200.0, 1400.0),
                (5600.0, 600.0),
            ],
            color_hex="#d93a1c",
        ),
        SwitchLoop(
            id="L2_Living_Cove3000K",
            label="Living 3000K Cove LED (1-Way)",
            room="Living",
            control_type="one_way",
            switch_ids=["SW_Living_Entry"],
            fixture_ids=["FX_Cove_Liv"],
            wire_waypoints_mm=[(300.0, 600.0), (1200.0, 300.0)],
            color_hex="#d97706",
        ),
        SwitchLoop(
            id="L3_Master_Main_3Way",
            label="Master Downlights (Intermediate 3-Way)",
            room="Master",
            control_type="intermediate",
            switch_ids=["SW_Master_Door", "SW_Bed_Left", "SW_Bed_Right"],
            fixture_ids=["FX_DL_Mst_A", "FX_DL_Mst_B"],
            wire_waypoints_mm=[
                (600.0, 3000.0),
                (2400.0, 3300.0),
                (4200.0, 3300.0),
                (4400.0, 4100.0),
                (2400.0, 4100.0),
            ],
            color_hex="#0284c7",
        ),
        SwitchLoop(
            id="L4_Master_Track48V",
            label="Master 48V Track (2-Way)",
            room="Master",
            control_type="two_way",
            switch_ids=["SW_Master_Door", "SW_Bed_Left"],
            fixture_ids=["FX_TRK_Mst"],
            wire_waypoints_mm=[
                (600.0, 3000.0),
                (1500.0, 4100.0),
                (2400.0, 4100.0),
            ],
            color_hex="#4f46e5",
        ),
    ]

    tracks = [
        MagneticTrackRun(
            id="TRK_Living_Main",
            label="Living Feature 48V Recessed Track",
            room="Living",
            loop_id="L1_Living_Track48V",
            length_m=6.0,
            feeder_length_m=3.5,
            nominal_voltage_v=48.0,
            conductor_area_mm2=2.5,
            track_busbar_area_mm2=2.5,
            feed_topology="center_feed",
            driver_rated_w=200.0,
            driver_access_clear_mm=220.0,
            heads=[
                MagneticTrackHead("H_Liv_1", "flood_linear", 0.7, 18.0, 3000),
                MagneticTrackHead("H_Liv_2", "grille_spot", 1.5, 16.0, 3000),
                MagneticTrackHead("H_Liv_3", "accent_spot", 2.3, 12.0, 3000),
                MagneticTrackHead("H_Liv_4", "flood_linear", 3.0, 24.0, 3000),
                MagneticTrackHead("H_Liv_5", "grille_spot", 3.9, 16.0, 3000),
                MagneticTrackHead("H_Liv_6", "accent_spot", 4.7, 14.0, 3000),
                MagneticTrackHead("H_Liv_7", "wall_washer", 5.4, 18.0, 3000),
            ],
        ),
        MagneticTrackRun(
            id="TRK_Master_Perimeter",
            label="Master Suite 48V Grazing Track",
            room="Master",
            loop_id="L4_Master_Track48V",
            length_m=4.2,
            feeder_length_m=2.5,
            nominal_voltage_v=48.0,
            conductor_area_mm2=2.5,
            track_busbar_area_mm2=2.5,
            feed_topology="single_end",
            driver_rated_w=100.0,
            driver_access_clear_mm=200.0,
            heads=[
                MagneticTrackHead("H_Mst_1", "flood_linear", 0.6, 18.0, 3000),
                MagneticTrackHead("H_Mst_2", "grille_spot", 1.6, 16.0, 3000),
                MagneticTrackHead("H_Mst_3", "grille_spot", 2.7, 16.0, 3000),
                MagneticTrackHead("H_Mst_4", "wall_washer", 3.8, 18.0, 3000),
            ],
        ),
    ]

    return LightingLoopPlan(
        project_id="archlux-demo-lighting-01",
        title="Clean-Room Residential 2-Way Switch Loops & 48V Magnetic Track Schedule",
        switches=switches,
        fixtures=fixtures,
        loops=loops,
        magnetic_tracks=tracks,
    )


__all__ = [
    "COPPER_RESISTIVITY_50C_OHM_MM2_PER_M",
    "STANDARD_48V_DRIVER_SIZES_W",
    "VALID_CONTROL_TYPES",
    "VALID_FEED_TOPOLOGIES",
    "SwitchPoint",
    "LightingFixture",
    "SwitchLoop",
    "MagneticTrackHead",
    "MagneticTrackRun",
    "LightingLoopPlan",
    "compute_48v_track_metrics",
    "recommend_48v_track_fix",
    "audit_lighting_loops_and_48v_tracks",
    "export_lighting_loops_svg",
    "build_demo_lighting_loop_plan",
]
