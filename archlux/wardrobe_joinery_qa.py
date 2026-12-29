"""G36 wardrobe sheet layout, continuous lift sweep and dressing clearance.

Coordinates in mm. X runs along the facade, Y from rear wall into the aisle,
Z upwards from finished floor. The arm starts vertical and swings outwards.
"""

from __future__ import annotations

import math
from itertools import pairwise

from ._craft import Audit, audit, choice, flag, items, length, number

EPS = 1e-8


def demo_wardrobe_spec():
    return {
        "cabinet": {"width_mm": 1000, "height_mm": 2400, "outer_depth_mm": 600, "service_mm": 35,
                    "carcass_depth_mm": 565, "end_panel_depth_mm": 600, "retained_skirting": True,
                    "skirting_depth_mm": 12, "skirting_height_mm": 90, "notch_depth_mm": 15, "notch_height_mm": 95},
        "panels": [{"width_mm": 1800, "height_mm": 2400, "seams_x_mm": [900], "seams_y_mm": [],
                    "joint": "reveal", "gap_mm": 6}],
        "corner_radius_mm": 75, "toe_radius_mm": 55,
        "doors": {"kind": "sliding", "beam_supported": True, "bottom_track_mm": 0, "leaf_mm": 510,
                  "header_height_mm": 110, "header_depth_mm": 80, "clear_opening_mm": 950},
        "aisle_mm": 1360, "min_aisle_mm": 900,
        "lift": {"center_x_mm": 500, "width_mm": 900, "pivot_y_mm": 300, "pivot_z_mm": 1600,
                 "arm_mm": 550, "travel_deg": 105, "garment_mm": 1100, "garment_depth_mm": 100},
        "drawers": {"x_mm": 50, "width_mm": 900, "front_mm": 520, "bottom_mm": 80, "top_mm": 650,
                    "handle_width_mm": 200, "handle_projection_mm": 28},
        "obstacles": [],
    }


def _pieces(span, seams, gap):
    cuts = [0., *(number(t, "seam position") for t in items(seams, "seams", 32)), span]
    widths = [b - a - gap * ((a > 0) + (b < span)) / 2 for a, b in pairwise(cuts)]
    if min(widths) <= 0:
        raise ValueError("Seams must increase inside the panel and leave material around every reveal")
    return widths


def _sheets(spec, result):
    sheets = []
    for i, panel in enumerate(items(spec["panels"], "HPL panels")):
        w, h = length(panel, "width_mm"), length(panel, "height_mm")
        vertical, horizontal = panel.get("seams_x_mm", []), panel.get("seams_y_mm", [])
        joint = choice({"joint": panel.get("joint", "none")}, "joint", ("none", "reveal", "seam"))
        gap = number(panel.get("gap_mm", 0), "joint gap")
        split = bool(vertical or horizontal)
        valid = (joint == "seam" or (joint == "reveal" and abs(gap - 6) < EPS)) if split else joint == "none"
        if joint != "reveal" and gap:
            valid = False
        result.check("HPL_JOINT", f"panels[{i}]", valid, [joint, gap], "seam or 6 mm reveal",
                     "Mark each intentional sheet split as a seam or a 6 mm shadow groove.")
        widths, heights = _pieces(w, vertical, gap), _pieces(h, horizontal, gap)
        pieces = [[x, y] for x in widths for y in heights]
        largest = sorted([max(widths), max(heights)])
        result.check("HPL_SHEET", f"panels[{i}]", largest[0] <= 1220 and largest[1] <= 2440,
                     largest, [1220, 2440], "Split oversized pieces within the 1,220 × 2,440 mm sheet.")
        sheets.append(dict(widths_mm=widths, heights_mm=heights, pieces_mm=pieces))
    if not sheets:
        raise ValueError("Supply at least one HPL panel")
    for key, limit in (("corner", 65), ("toe", 55)):
        radius = number(spec[key + "_radius_mm"], key + " radius")
        result.minimum("HPL_" + key.upper() + "_RADIUS", key, radius, limit,
                       f"Use R{limit} or larger and check the selected laminate grade.")
        result.metrics[key + "_arc_mm"] = math.pi * radius / 2
    result.metrics["piece_count"] = sum(len(s["pieces_mm"]) for s in sheets)
    return sheets


def _candidates(rect, radius, end):
    """All event angles of a circular tip or rotating radial segment vs a box."""
    y0, z0, y1, z1 = rect
    values = {0., end, math.pi / 2}
    for y in (y0, y1):
        if abs(y) <= radius:
            a = math.asin(y / radius)
            values.update((a, math.pi - a))
        for z in (z0, z1):
            values.add(math.atan2(y, z))
    for z in (z0, z1):
        if abs(z) <= radius:
            values.add(math.acos(z / radius))
    return sorted(t for t in values if 0 <= t <= end)


def _touches(rect, radius, angle, arm):
    """Ray/box intervals. A rod or garment translates at fixed arm radius."""
    lo, hi = (0. if arm else radius), radius
    for a, b, direction in ((rect[0], rect[2], math.sin(angle)), (rect[1], rect[3], math.cos(angle))):
        if abs(direction) < 1e-12:
            if not a - EPS <= 0 <= b + EPS:
                return False
            continue
        u, v = sorted((a / direction, b / direction))
        lo, hi = max(lo, u), min(hi, v)
    return lo <= hi + EPS


def _sweep(lift, obstacles):
    x, py, pz, width, r, hang, depth = (length(lift, key) for key in (
        "center_x_mm", "pivot_y_mm", "pivot_z_mm", "width_mm", "arm_mm", "garment_mm", "garment_depth_mm"))
    end = math.radians(number(lift["travel_deg"], "lift travel", minimum=1, maximum=180))
    a, b = x - width / 2, x + width / 2
    # X interval, half depth, overhang below/above the centreline, radial link.
    parts = (("garment", a, b, depth/2, hang, 0, False), ("rod", a, b, 12, 12, 12, False),
             ("left arm", a-8, a+8, 8, 8, 8, True), ("right arm", b-8, b+8, 8, 8, 8, True))
    hits, gaps = [], []
    for i, obstacle in enumerate(obstacles):
        x0, y0, z0, x1, y1, z1 = obstacle["bounds_mm"]
        for part, left, right, half, below, above, arm in parts:
            if right < x0 or left > x1:
                continue
            # Minkowski expansion of the obstacle gives the exact centre
            # limits of the moving rectangular garment, rod or link.
            rect = (y0 - py - half, z0 - pz - above, y1 - py + half, z1 - pz + below)
            events = _candidates(rect, r, end)
            if part == "garment" and obstacle["kind"] == "drawer":
                overlaps = [t for t in events if rect[0]-EPS <= r * math.sin(t) <= rect[2]+EPS]
                if overlaps:
                    gaps.append(pz + r*math.cos(max(overlaps)) - hang - z1)
            first = next((t for t in events if _touches(rect, r, t, arm)), None)
            if first is not None:
                hits.append(dict(kind=obstacle["kind"], obstacle=i, part=part, angle_deg=math.degrees(first)))
    # Plotting samples never decide collision or clearance.
    sweep = []
    for i in range(61):
        angle = end * i / 60
        z = pz + r * math.cos(angle)
        sweep.append(dict(angle_deg=math.degrees(angle), y_mm=py + r*math.sin(angle),
                          z_mm=z, hem_mm=z-hang))
    reach = py + r * math.sin(min(math.pi/2, end)) + max(depth/2, 12)
    return dict(arc=sweep, collisions=hits, drawer_gap_mm=min(gaps, default=None),
                max_reach_mm=reach, min_hem_mm=sweep[-1]["hem_mm"])


def _obstacles(spec, result, width, height, outer, service):
    doors = spec["doors"]
    h, d = length(doors, "header_height_mm"), length(doors, "header_depth_mm")
    if h >= height or d >= outer:
        raise ValueError("Door header must fit the cabinet section")
    obstacles = [dict(kind="header", bounds_mm=[0, outer-d, height-h, width, outer, height])]
    chest = spec["drawers"]
    if chest is not None:
        x = number(chest["x_mm"], "drawer X")
        w, front, top = (length(chest, k) for k in ("width_mm", "front_mm", "top_mm"))
        bottom = number(chest["bottom_mm"], "drawer bottom")
        hw = length(chest, "handle_width_mm")
        proj = number(chest["handle_projection_mm"], "handle projection")
        if not (x + w <= width and hw <= w and service < front <= outer and bottom < top <= height):
            raise ValueError("Drawer chest and handles must fit the bay")
        result.check("HANDLE_DOOR", "drawers", front + proj <= outer, front + proj, outer,
                     "Recess handles clear of the closed door plane.")
        pitch = (top - bottom) / 3
        for i in range(3):
            z = bottom + i*pitch
            obstacles.append(dict(kind="drawer", bounds_mm=[x, service, z, x+w, front, z+pitch]))
            if proj:
                z1 = z + pitch - min(15, pitch/4)
                obstacles.append(dict(kind="handle", bounds_mm=[
                    x + (w-hw)/2, front, z1 - min(20, pitch/2), x + (w+hw)/2, front+proj, z1]))
    for item in items(spec.get("obstacles", []), "obstacles"):
        kind = choice(item, "kind", ("header", "handle", "drawer", "shelf"))
        box = [number(v, "obstacle bounds") for v in items(item["bounds_mm"], "bounds_mm", 6)]
        if len(box) != 6 or not all(a < b for a, b in zip(box[:3], box[3:])):
            raise ValueError("Use increasing XYZ min and max obstacles")
        obstacles.append(dict(kind=kind, bounds_mm=box))
    return obstacles


def _evaluate(spec, result: Audit):
    sheets = _sheets(spec, result)
    cabinet = spec["cabinet"]
    width, height, outer, body, panel = (length(cabinet, k) for k in (
        "width_mm", "height_mm", "outer_depth_mm", "carcass_depth_mm", "end_panel_depth_mm"))
    service = number(cabinet["service_mm"], "service_mm")
    result.minimum("REAR_CAVITY", "cabinet.service_mm", service, 35, "Leave 35 mm behind the carcass.")
    result.check("CARCASS_DEPTH", "cabinet", abs(body + service - outer) <= 0.1 + EPS, body, outer - service,
                 "Deduct the cavity inside the nominal depth.")
    result.check("END_PANEL", "cabinet", abs(panel - outer) <= 0.1 + EPS, panel, outer,
                 "Extend the visible end panel to full depth.")
    if flag(cabinet, "retained_skirting"):
        for axis in ("depth", "height"):
            k = f"notch_{axis}_mm"
            result.minimum(f"SKIRTING_{axis.upper()}", k, number(cabinet[k], k),
                           length(cabinet, f"skirting_{axis}_mm"), "Clear the retained rear tile skirting.")
    doors, lift = spec["doors"], spec["lift"]
    kind = choice(doors, "kind", ("sliding", "swing"))
    if kind == "sliding":
        result.check("HEADER_SUPPORT", "doors", flag(doors, "beam_supported"), doors["beam_supported"], True,
                     "Confirm beam support for the top-hung door.")
        result.check("BOTTOM_TRACK", "doors", number(doors["bottom_track_mm"], "bottom track") == 0,
                     doors["bottom_track_mm"], 0, "Keep the top-hung sliding threshold track-free.")
    swing = length(doors, "leaf_mm") if kind == "swing" else 0.
    for code, key, lo, hi in (("LIFT_WIDTH", "width_mm", 560, 1150), ("LIFT_ARM", "arm_mm", 520, 580),
                              ("GARMENT_LENGTH", "garment_mm", 1050, 1150)):
        result.between(code, "lift." + key, length(lift, key), lo, hi,
                       f"Check the hardware schedule against {lo}–{hi} mm.")
    obstacles = _obstacles(spec, result, width, height, outer, service)
    sweep = _sweep(lift, obstacles)
    clear_width = length(doors, "clear_opening_mm")
    x, y, z = lift["center_x_mm"], lift["pivot_y_mm"], lift["pivot_z_mm"]
    required = lift["width_mm"] + 16 + 2*abs(width/2 - x)
    result.minimum("LIFT_BAY", "doors", min(width, clear_width), required,
                   "Keep both arms inside the clear centred opening.")
    half = max(lift["garment_depth_mm"]/2, 12)
    result.check("LIFT_PIVOT", "lift", y - half >= service and y + half <= outer, [y-half, y+half], [service, outer],
                 "Move the pivot and stowed garment inside the carcass.")
    result.minimum("LIFT_HEAD", "lift", height, z + lift["arm_mm"] + 12,
                   "Allow for the stowed rod above the pivot.")
    result.minimum("HEM_FLOOR", "lift", sweep["min_hem_mm"], 0, "Keep the lowered hem above the floor.")
    for obstacle in ("header", "handle", "drawer", "shelf"):
        contacts = [c for c in sweep["collisions"] if c["kind"] == obstacle]
        result.check("LIFT_" + obstacle.upper(), "lift", not contacts, len(contacts), 0,
                     f"Clear the {obstacle} through the full lift sweep.")
    minimum = number(spec.get("min_aisle_mm", 900), "aisle target", minimum=900, maximum=1000)
    aisle = length(spec, "aisle_mm")
    door_clear = aisle - swing
    lift_clear = aisle - max(0., sweep["max_reach_mm"] - outer)
    clear = min(door_clear, lift_clear)
    result.minimum("DRESSING_AISLE", "aisle_mm", clear, minimum,
                   "Retain the specified aisle with the door open and the lift in use.")
    if minimum <= clear < 1000:
        result.warnings.append("Check the dressing route against the preferred 1,000 mm clearance.")
    result.metrics.update(door_clear_mm=door_clear, lift_clear_mm=lift_clear, clear_aisle_mm=clear,
                          min_hem_mm=sweep["min_hem_mm"], drawer_gap_mm=sweep["drawer_gap_mm"],
                          collision_count=len(sweep["collisions"]), required_carcass_depth_mm=outer-service)
    return dict(sheets=sheets, sweep=sweep, obstacles=obstacles)


def audit_wardrobe_joinery(spec: dict) -> dict:
    """Return G36 sheet pieces, obstacle contacts, clearance metrics and a sampled plot."""
    return audit("G36", spec, _evaluate)
