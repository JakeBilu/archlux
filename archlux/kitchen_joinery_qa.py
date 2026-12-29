"""G34 pre-cut screening for a straight kitchen run, measured in millimetres.

X runs along the counter and Y runs from its front to the rear wall. Vertical
drops are measured down from the finished worktop unless a field names another
datum. This is a shop drawing review. Appliance instructions, local approval
and the fabricator's material-specific limits remain necessary.
"""

from __future__ import annotations

import math
from typing import Any


DISH_RACK_MODULES_MM = (600, 700, 800, 900)
SPICE_BASKET_MODULES_MM = (150, 200, 250, 300)
HOLD_TEMPLATE_REQUIRED = "HOLD_TEMPLATE_REQUIRED"


def demo_kitchen_spec() -> dict[str, Any]:
    """Return a fresh, wholly synthetic example. The template is illustrative."""
    return {
        "stone": {"depth_mm": 630, "thickness_mm": 12, "edge": "straight", "apron_mm": 0},
        "base": {
            "outer_depth_mm": 600, "service_mm": 35, "carcass_depth_mm": 565,
            "end_panel_depth_mm": 600, "side_mm": 18,
            "rail_thickness_mm": 18, "rail_depth_mm": 50, "drawer_below_rail_mm": 75,
            "grip": "g_profile", "front_top_mm": 58,
            "retained_skirting": True, "skirting_depth_mm": 12, "skirting_height_mm": 90,
            "notch_depth_mm": 15, "notch_height_mm": 95,
        },
        "rack": {"bay_mm": 800, "module_mm": 800, "internal_depth_mm": 285, "hinge_mm": 20},
        "basket": {"bay_mm": 200, "module_mm": 200, "center_x_mm": 1750,
                   "basket_width_mm": 138, "runner_side_mm": 13},
        "sink": {
            "mount": "undermount", "center_x_mm": 650, "center_y_mm": 315,
            "bowl_width_mm": 700, "bowl_depth_mm": 450, "rim_mm": 20,
            "cutout_width_mm": 700, "cutout_depth_mm": 450,
        },
        "hob": {
            "type": "lpg", "center_x_mm": 2300, "center_y_mm": 315,
            "bay_mm": 900, "width_mm": 780, "depth_mm": 480,
            "chassis_drop_mm": 70, "clearance_mm": 5, "elbow_drop_mm": 24, "louver_cm2": 120,
            "template": {"locked": True, "model": "Demo 780", "width_mm": 740,
                         "depth_mm": 440, "radius_mm": 10},
        },
        "prep_min_mm": 600, "led_from_wall_mm": 65,
        "sockets": [{"center_x_mm": 1400, "width_mm": 86}],
    }


def _number(value) -> bool:
    return type(value) in (float, int) and math.isfinite(value)


def _dimension(group, key, *, zero=False):
    value = group[key]
    if not _number(value) or value < 0 or (not zero and value == 0):
        raise ValueError(f"Expected a finite {'non-negative' if zero else 'positive'} {key}")
    return value


def _exact_template(template) -> bool:
    if not isinstance(template, dict) or template.get("locked") is not True:
        return False
    model = template.get("model")
    if not isinstance(model, str) or model.strip().casefold() in ("", "tbc", "tbd", "unknown", "generic"):
        return False
    if any("range" in k for k in template):
        return False
    values = [template.get(k) for k in ("width_mm", "depth_mm", "radius_mm")]
    return (all(_number(v) and v > 0 for v in values)
            and values[2] <= min(values[:2]) / 2)


def _run(spec, checks, metrics):
    def check(code, target, ok, observed, threshold, message):
        checks.append(dict(code=code, target=target, passed=bool(ok), observed=observed,
                           threshold=threshold, message=message))

    def minimum(code, target, value, limit, message):
        check(code, target, value >= limit, value, limit, message)

    if not isinstance(spec, dict):
        raise ValueError("Expected a kitchen specification object")
    stone, base, sink, hob = (spec[k] for k in ("stone", "base", "sink", "hob"))
    if not all(isinstance(v, dict) for v in (stone, base, sink, hob)):
        raise ValueError("Stone, base, sink and hob must be measurement objects")

    # Check the data lock first. Never derive a cutout from the appliance
    # envelope, a nominal cabinet width or the midpoint of a range.
    template = hob.get("template")
    locked = _exact_template(template)
    check("HOB_TEMPLATE" if locked else HOLD_TEMPLATE_REQUIRED, "hob.template", locked, locked, True,
          "Lock a rating-plate model, exact cutout width and depth, and corner radius R.")
    metrics["template_locked"] = locked
    side = _dimension(base, "side_mm")
    rack = spec["rack"]
    if rack is not None:
        bay, module = (_dimension(rack, key) for key in ("bay_mm", "module_mm"))
        clear = _dimension(rack, "internal_depth_mm") - _dimension(rack, "hinge_mm", zero=True)
        metrics["rack_clear_depth_mm"] = clear
        check("RACK_MODULE", "rack.bay_mm", bay == module and module in DISH_RACK_MODULES_MM,
              [bay, module], list(DISH_RACK_MODULES_MM), "Match the upper bay to a standard pull-down rack.")
        minimum("RACK_DEPTH", "rack.internal_depth_mm", clear, 260,
                "Leave 260 mm clear behind the hinge plates.")

    hx, hy, hob_bay, hw, hd = (_dimension(hob, k) for k in (
        "center_x_mm", "center_y_mm", "bay_mm", "width_mm", "depth_mm"))
    basket = spec["basket"]
    if basket is not None:
        bay, module, bx, width, runner = (_dimension(basket, k) for k in (
            "bay_mm", "module_mm", "center_x_mm", "basket_width_mm", "runner_side_mm"))
        available = (bay - 2 * side - width) / 2
        adjacent = abs(hx - bx) - (hob_bay + bay) / 2
        metrics.update(runner_side_mm=available, basket_hob_gap_mm=adjacent)
        check("BASKET_MODULE", "basket.bay_mm", bay == module and module in SPICE_BASKET_MODULES_MM,
              [bay, module], list(SPICE_BASKET_MODULES_MM), "Match the pull-out to a standard base bay.")
        check("RUNNER_CLEARANCE", "basket.runner_side_mm", abs(available - runner) <= 0.5,
              available, [runner - 0.5, runner + 0.5], "Match runner space on each side within 0.5 mm.")
        check("BASKET_ADJACENCY", "basket.center_x_mm", 0 <= adjacent <= 2, adjacent, [0, 2],
              "Place the spice bay beside the hob without overlap or an intervening bay.")

    depth, t = (_dimension(stone, k) for k in ("depth_mm", "thickness_mm"))
    apron = _dimension(stone, "apron_mm", zero=True)
    edge = stone["edge"]
    check("STONE_THICKNESS", "stone.thickness_mm", t in (12, 15, 20), t, [12, 15, 20],
          "Select a 12, 15 or 20 mm slab.")
    check("EDGE_PROFILE", "stone.apron_mm",
          (edge == "straight" and apron == 0) or (edge == "mitred" and 40 <= apron <= 50),
          apron, "straight 0 or mitred 40–50", "Set the overall 45° apron drop, or zero for a straight edge.")

    outer = _dimension(base, "outer_depth_mm")
    service = _dimension({"service_mm": base.get("service_mm", 35)}, "service_mm")
    body, panel, rail, rail_depth = (_dimension(base, k) for k in (
        "carcass_depth_mm", "end_panel_depth_mm", "rail_thickness_mm", "rail_depth_mm"))
    metrics.update(service_mm=service, required_carcass_depth_mm=outer - service)
    minimum("COUNTER_DEPTH", "stone.depth_mm", depth, outer, "Cover the full cabinet depth.")
    check("SERVICE_CAVITY", "base.carcass_depth_mm", abs(body + service - outer) <= 0.1,
          body, outer - service, "Deduct the service cavity inside the nominal cabinet depth.")
    check("END_PANEL", "base.end_panel_depth_mm", abs(panel - outer) <= 0.1, panel, outer,
          "Return the exposed end panel to the rear wall.")
    if type(base["retained_skirting"]) is not bool:
        raise ValueError("retained_skirting must be true or false")
    if base["retained_skirting"]:
        for axis in ("depth", "height"):
            field = f"notch_{axis}_mm"
            minimum(f"SKIRTING_{axis.upper()}", f"base.{field}", _dimension(base, field, zero=True),
                    _dimension(base, f"skirting_{axis}_mm"), "Allow for the retained tile skirting in the rear notch.")

    # Compare vertical envelopes using one datum. The front rail competes
    # with the apron for the same grip space, so their drops do not add.
    chassis = _dimension(hob, "chassis_drop_mm")
    clearance = _dimension(hob, "clearance_mm")
    drawer = t + rail + _dimension(base, "drawer_below_rail_mm", zero=True)
    grip_min = {"g_profile": 25, "bevel_45": 18}.get(base["grip"])
    if grip_min is None:
        raise ValueError("Choose g_profile or bevel_45 for the finger grip")
    finger = _dimension(base, "front_top_mm") - max(t + rail, apron)
    metrics.update(drawer_top_mm=drawer, chassis_clearance_mm=drawer - chassis,
                   finger_clearance_mm=finger, edge_drop_mm=max(t, apron))
    check("HOB_PROJECTION", "hob.chassis_drop_mm", 55 <= chassis <= 85, chassis, [55, 85],
          "Review the measured hob drop outside the 55–85 mm design range.")
    minimum("HOB_DRAWER", "base.drawer_below_rail_mm", drawer - chassis, clearance,
            "Lower the drawer below the hob chassis and required air gap.")
    minimum("FINGER_GRIP", "base.front_top_mm", finger, grip_min,
            "Lower the front or reduce the apron to clear the finger grip.")
    if hob["type"] in ("lpg", "gas"):
        gap = drawer - chassis - _dimension(hob, "elbow_drop_mm")
        metrics["elbow_clearance_mm"] = gap
        minimum("GAS_ELBOW", "hob.elbow_drop_mm", gap, clearance,
                "Clear the gas elbow and its required gap above the drawer.")
        minimum("GAS_LOUVER", "hob.louver_cm2", _dimension(hob, "louver_cm2", zero=True), 100,
                "Provide at least 100 cm² net free base louver area and verify the appliance instructions.")
    elif hob["type"] != "induction":
        raise ValueError("Choose lpg, gas or induction for the hob type")

    def webs(name, y, span):
        front, rear = y - span / 2, depth - y - span / 2
        metrics[f"{name}_front_web_mm"] = front
        metrics[f"{name}_rear_web_mm"] = rear
        for position, value in (("front", front), ("rear", rear)):
            minimum(f"{name.upper()}_{position.upper()}_WEB", f"{name}.center_y_mm", value, 55,
                    f"Keep 55 mm of stone at the {position} of the {name} cut.")
        return front, rear

    if locked:
        w, d = template["width_mm"], template["depth_mm"]
        check("HOB_TEMPLATE_FIT", "hob.template", w < hw and d < hd and w <= hob_bay - 2 * side,
              [w, d], [min(hw, hob_bay - 2 * side), hd],
              "Keep the cutout inside the appliance perimeter and between the carcass sides.")
        front, rear = webs("hob", hy, d)
        minimum("HOB_RAIL", "base.rail_depth_mm", front - (depth - outer), rail_depth,
                "Keep the front top rail clear of the hob cutout.")
        minimum("HOB_SERVICE", "hob.center_y_mm", rear, service,
                "Keep the hob chassis out of the service cavity.")

    mount = sink.get("mount")
    check("SINK_MOUNT", "sink.mount", mount in ("undermount", "topmount", "flushmount"),
          mount if isinstance(mount, str) else None, ["undermount", "topmount", "flushmount"],
          "Declare how the sink rim meets the stone.")
    sx, sy, bowl_w, bowl_d, rim, sw, sd = (_dimension(sink, k) for k in (
        "center_x_mm", "center_y_mm", "bowl_width_mm", "bowl_depth_mm",
        "rim_mm", "cutout_width_mm", "cutout_depth_mm"))
    rim_width, rim_depth = bowl_w + 2 * rim, bowl_d + 2 * rim
    bearing = min((rim_width - sw) / 2, (rim_depth - sd) / 2)
    metrics["sink_rim_bearing_mm"] = bearing
    # Undermount uses a flush reveal. Drop-in and flush bowls must pass
    # through the hole. A flush rebate extends to the full outside rim.
    opening_ok = (sw == bowl_w and sd == bowl_d) if mount == "undermount" else (sw >= bowl_w and sd >= bowl_d)
    check("SINK_RIM", "sink.rim_mm", opening_ok and bearing >= 10, bearing, 10,
          "Check the mount reveal and retain 10 mm of rim bearing on all four sides.")
    webs("sink", sy, max(sd, rim_depth) if mount == "flushmount" else sd)
    minimum("SINK_FIT", "sink.center_y_mm", min(sy, depth - sy), rim_depth / 2,
            "Keep the entire sink rim inside the worktop.")
    minimum("HOB_FIT", "hob.center_y_mm", min(hy, depth - hy), hd / 2,
            "Keep the entire hob inside the worktop.")
    prep = abs(hx - sx) - (hw + rim_width) / 2
    prep_min = spec.get("prep_min_mm", 600)
    if not _number(prep_min) or not 600 <= prep_min <= 900:
        raise ValueError("prep_min_mm must be between 600 and 900 mm")
    metrics["prep_mm"] = prep
    minimum("PREP_ZONE", "prep_min_mm", prep, prep_min, "Reserve uninterrupted worktop between the sink and hob edges.")
    if basket is not None:
        minimum("BASKET_SINK", "basket.center_x_mm", abs(bx - sx) - (bay + rim_width) / 2, 0,
                "Keep the basket clear of the sink bowl and rim.")

    led = _dimension(spec, "led_from_wall_mm", zero=True)
    check("LED_OFFSET", "led_from_wall_mm", 40 <= led <= 80, led, [40, 80],
          "Set the channel 40–80 mm from the rear wall to limit hot spots and dark bands.")
    sockets = spec["sockets"]
    if not isinstance(sockets, list):
        raise ValueError("Supply a list of sockets, empty if none")
    gaps = []
    for i, socket in enumerate(sockets):
        x, width = (_dimension(socket, k) for k in ("center_x_mm", "width_mm"))
        gap = max(0., abs(x - sx) - (width + rim_width) / 2)
        gaps.append(gap)
        minimum("WET_SOCKET", f"sockets[{i}]", gap, 300,
                "Keep the nearest plate edge 300 mm horizontally from the sink rim.")
        minimum("SOCKET_OVER_HOB", f"sockets[{i}]", abs(x - hx) - (width + hw) / 2, 0,
                "Relocate the socket out of the hob footprint.")
    metrics["socket_clearances_mm"] = gaps


def audit_kitchen_joinery(spec: dict[str, Any]) -> dict[str, Any]:
    """Return unrounded measurements, every evaluated rule and blocking findings."""
    checks, metrics = [], {}
    try:
        _run(spec, checks, metrics)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        message = f"Missing measurement {exc}" if isinstance(exc, KeyError) else str(exc)
        checks.append(dict(code="INVALID_SPEC", target="kitchen", passed=False, observed=None,
                           threshold="finite kitchen measurements", message=message))
    issues = [c for c in checks if not c["passed"]]
    status = "CLASH" if issues else "PASS"
    if any(issue["code"] == HOLD_TEMPLATE_REQUIRED for issue in issues):
        status = HOLD_TEMPLATE_REQUIRED
    return dict(gate="G34", passed=not issues, status=status, metrics=metrics,
                checks=checks, violations=issues, violation_count=len(issues))
