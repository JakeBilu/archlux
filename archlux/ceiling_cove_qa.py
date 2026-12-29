"""G37 section rays for straight ceiling coves and circular tunnel arches.

All coordinates are in mm from the left wall and the finished floor. An L-lip
has finite thickness. The wash must clear its inside edge, while sightlines
from either eye level must be cut off before reaching either bare emitter.
"""

from __future__ import annotations

import math

from ._craft import Audit, audit, choice, flag, length, number


def demo_ceiling_cove_spec():
    return {
        "span_mm": 4800, "ceiling_mm": 2700, "slab_mm": 3100, "observer_mm": 2150,
        "cove": {"shelf_mm": 170, "setback_mm": 90, "drop_mm": 190, "emitter_rise_mm": 25,
                 "lip_above_led_mm": 45, "lip_thickness_mm": 12.5,
                 "wash_run_mm": 170, "downstand_mm": 0},
        "arch": {"spring_mm": 1760, "rise_mm": 900},
        "cassette": {"body_mm": 280, "hanger_mm": 35, "run_mm": 4500, "fall_mm": 50,
                     "hatch_width_mm": 480, "hatch_depth_mm": 480, "obstruction_mm": 0},
        "track": {"voltage_v": 240, "flanged": True, "board_mm": 12.5, "layers": 1,
                  "recess_mm": 30, "route": "between_battens", "bay_depth_mm": 65,
                  "bay_width_mm": 80, "body_width_mm": 26},
        "pelmet": {"kind": "motorized_double", "clear_width_mm": 225},
    }


def _profile(span, ceiling, arch, result):
    if arch is None:
        return None
    spring, rise = length(arch, "spring_mm"), length(arch, "rise_mm")
    if rise > span / 2:
        raise ValueError("Arch rise cannot exceed half its span")
    radius = span * span / (8 * rise) + rise / 2
    if not math.isfinite(radius):
        raise ValueError("Enter a measurable arch rise")
    result.minimum("ARCH_CROWN", "arch", ceiling, spring + rise,
                   "Keep the tunnel crown at or below finished ceiling.")
    return dict(spring_mm=spring, rise_mm=rise, radius_mm=radius)


def _trace(viewer, eye, side, span, shelf, inset, thickness, z, lip, rise):
    """Intersect a ray from the observer with the lip front, top and shelf."""
    def world(x):
        return x if side == "left" else span - x

    x = world(viewer)
    emitter = shelf - inset
    slope = (eye - z) / (x - emitter)
    front = z + slope * inset
    back = z + slope * (inset - thickness)
    top, base = z + lip, z - rise
    if front < base:
        # A ray from below the shelf meets its underside further in.
        hit = [world(emitter - rise / slope), base]
        shield = "shelf"
    elif front <= top + 1e-9:
        hit = [world(shelf), front]
        shield = "lip"
    elif back <= top + 1e-9:
        hit = [world(emitter + lip / slope), top]
        shield = "lip"
    else:
        hit = [world(emitter), z]
        shield = "visible"
    return dict(observer_mm=viewer, eye_mm=eye, side=side, emitter_mm=[world(emitter), z],
                front_z_mm=front, back_z_mm=back, hit_mm=hit, shield=shield,
                visible=shield == "visible", margin_mm=top - min(front, back))


def _optics(spec, result):
    span, high = length(spec, "span_mm"), length(spec, "ceiling_mm")
    c = spec["cove"]
    shelf, inset, thickness, drop, rise, run = (length(c, k) for k in (
        "shelf_mm", "setback_mm", "lip_thickness_mm", "drop_mm", "emitter_rise_mm", "wash_run_mm"))
    lip = number(c["lip_above_led_mm"], "lip above LED", minimum=-rise)
    down = number(c["downstand_mm"], "soffit downstand")
    if not thickness < inset < shelf or 2 * (shelf + run) > span:
        raise ValueError("The emitter must sit behind the lip and the wash must fit the span")
    near = shelf + 150
    if span <= 2 * near or high <= 1650:
        raise ValueError("Insufficient room for seated and standing observers")
    selected = number(spec["observer_mm"], "observer_mm", minimum=near, maximum=span - near)
    arch = _profile(span, high, spec["arch"], result)
    result.minimum("L_LIP", "cove.lip_above_led_mm", lip, 40, "Extend the L-lip at least 40 mm above the LED.")
    result.check("TOP_FLUSH", "cove.downstand_mm", down == 0, down, 0,
                 "Remove the downward return at the upper soffit.")
    # For fixed eye height and side, the intercept is monotone in distance.
    # Endpoints bound the continuous span, with intermediate rays for plotting.
    viewers = sorted({near + (span - 2*near) * i / 16 for i in range(17)} | {selected})
    traces = {}
    for name in (("cove", "arch") if arch else ("cove",)):
        soffit = high if name == "cove" else arch["spring_mm"]
        z = soffit - drop
        if z <= rise:
            raise ValueError("The cove shelf must be above floor level")
        target_x = shelf + run
        target_z = soffit
        if name == "arch":
            radius = arch["radius_mm"]
            offset = target_x - span / 2
            half_chord = math.sqrt(max(0, radius**2 - offset**2))
            target_z += arch["rise_mm"] - offset**2 / (radius + half_chord)
        clearance = (target_z - z) * (inset - thickness) / (inset + run) - lip
        rays = [_trace(viewer, eye, side, span, shelf, inset, thickness, z, lip, rise)
                for viewer in viewers for eye in (1150, 1650) for side in ("left", "right")]
        visible = sum(r["visible"] for r in rays)
        result.check("BARE_LED", name, visible == 0, visible, 0, "Block direct views of the bare emitter.")
        result.check("WASH_CLEARANCE", name, clearance > 1e-9, clearance, "> 0 mm",
                     "The shielding lip clips the far wash ray. Increase the recess or adjust setback.")
        traces[name] = dict(led_z_mm=z, lip_top_mm=z+lip, shelf_z_mm=z-rise,
                            wash_target_mm=[target_x, target_z], wash_clearance_mm=clearance,
                            visible_count=visible, rays=rays)
    result.metrics.update(ray_count=sum(len(v["rays"]) for v in traces.values()),
                          visible_rays=sum(v["visible_count"] for v in traces.values()),
                          wash_clearance_mm=min(v["wash_clearance_mm"] for v in traces.values()))
    return traces, arch


def _evaluate(spec, result: Audit):
    traces, arch = _optics(spec, result)
    plenum = length(spec, "slab_mm") - length(spec, "ceiling_mm")
    ac = spec["cassette"]
    body, hanger, run = (length(ac, key) for key in ("body_mm", "hanger_mm", "run_mm"))
    fall = number(ac["fall_mm"], "condensate fall", minimum=-1000)
    result.between("CASSETTE_BODY", "cassette.body_mm", body, 240, 298,
                   "Confirm the selected four-way cassette body.")
    result.minimum("CONDENSATE_FALL", "cassette.fall_mm", fall, run / 100,
                   "Allow at least 1:100 along the gravity drain run.")
    required = body + hanger + max(fall, run / 100)
    result.minimum("PLENUM", "slab_mm", plenum, required,
                   "Allow room for the cassette body, hangers and the full gravity fall.")
    obstruction = number(ac["obstruction_mm"], "hatch obstruction")
    clear = [length(ac, k) - obstruction for k in ("hatch_width_mm", "hatch_depth_mm")]
    result.check("ACCESS_HATCH", "cassette", min(clear) >= 450, clear, [450, 450],
                 "Keep a clear 450 × 450 mm maintenance opening.")
    result.metrics.update(plenum_mm=plenum, required_plenum_mm=required, plenum_spare_mm=plenum-required,
                          required_fall_mm=run/100, actual_fall_mm=fall, hatch_clear_mm=clear)

    track = spec["track"]
    v, flange = length(track, "voltage_v"), flag(track, "flanged")
    result.check("TRACK_SYSTEM", "track", v == 240 and flange, [v, flange], "240 V flanged",
                 "Confirm the plaster-in track voltage and plaster wings.")
    board = length(track, "board_mm")
    result.between("BOARD", "track.board_mm", board, 12, 15, "Use 12–15 mm plasterboard per layer.")
    layers = track["layers"]
    if type(layers) is not int or layers not in (1, 2):
        raise ValueError("Use one or two board layers")
    route = choice(track, "route", ("between_battens", "furring", "beam"))
    recess, width = length(track, "recess_mm"), length(track, "body_width_mm")
    available = board * layers
    if route == "between_battens":
        bay = number(track["bay_width_mm"], "batten spacing")
        if recess > available:
            result.minimum("BATTEN_WIDTH", "track.bay_width_mm", bay, width,
                           "Keep the recessed body between battens.")
        available += number(track["bay_depth_mm"], "bay depth")
    available = min(available, plenum)
    result.minimum("TRACK_CLASH", "track.recess_mm", available, recess,
                   "Move the track off the beam or furring, or provide enough board depth.")
    pocket = spec["pelmet"]
    limits = {"single": 150, "double": 200, "motorized_double": 220}
    kind = choice(pocket, "kind", limits)
    pelmet = number(pocket["clear_width_mm"], "pelmet clearance")
    result.minimum("PELMET", "pelmet.clear_width_mm", pelmet, limits[kind],
                   f"Allow {limits[kind]} mm clear inside the curtain pocket.")
    result.metrics.update(track_available_mm=available, track_spare_mm=available-recess,
                          required_pelmet_mm=limits[kind])
    return dict(sections=traces, arch=arch)


def audit_ceiling_cove(spec: dict) -> dict:
    """Return G37 line-of-sight intersections, wash, plenum and track checks."""
    return audit("G37", spec, _evaluate)
