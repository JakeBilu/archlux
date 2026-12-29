"""G45 room-indexed readiness reports, measured intersections and gate roll-up.

Inputs are data objects, never file paths inside a project. Each discipline
runs on its own measured specification. Duplicate rooms share computation
only within this invocation, with no retained project or global cache.
"""

from __future__ import annotations

import json
import math
from copy import deepcopy
from html import escape
from pathlib import Path

from . import __version__
from ._craft import Audit, choice, items, number
from ._screening import NOTICE
from .accessibility_ms1184_qa import audit_accessibility, demo_accessibility_spec
from .acoustics_rt60_qa import audit_acoustics, demo_acoustics_spec
from .cctv_poe_layout import audit_cctv_poe, demo_cctv_poe_spec
from .ceiling_cove_qa import audit_ceiling_cove, demo_ceiling_cove_spec
from .dxf_architectural import audit_architectural_dxf, demo_dxf_spec
from .electrical_db_schedule import audit_electrical_db, demo_electrical_db_spec
from .entrance_gate_qa import audit_entrance_gate, demo_entrance_gate_spec
from .equatorial_daylight import audit_equatorial_daylight, demo_daylight_spec
from .facade_stair_ubbl_qa import audit_facade_stair, demo_facade_stair_spec
from .fire_egress_ubbl_qa import audit_fire_egress, demo_fire_egress_spec
from .handover_punchlist_qa import audit_handover_punchlist, demo_handover_punchlist_spec
from .hpl_sheet_nesting import audit_hpl_sheet_nesting, demo_sheet_nesting_spec
from .kitchen_joinery_qa import audit_kitchen_joinery, demo_kitchen_spec
from .maquette_stl import check_maquette_printability
from .quantity_reconciliation import audit_quantity_reconciliation, demo_quantity_takeoff_spec
from .roof_stormwater_pv_qa import audit_roof_stormwater_pv, demo_roof_stormwater_pv_spec
from .sanitary_plumbing_qa import audit_sanitary_plumbing, demo_sanitary_plumbing_spec
from .staircase_ergonomics_qa import audit_staircase, demo_staircase_spec
from .structural_reno_screening import audit_structural_reno, demo_structural_screening_spec
from .subcon_fourview_svg import _checked_sheet, demo_shop_sheet_spec
from .tropical_hvac_qa import audit_tropical_hvac, demo_tropical_hvac_spec, supply_hits
from .wardrobe_joinery_qa import audit_wardrobe_joinery, demo_wardrobe_spec
from .wet_area_qa import audit_wet_area, demo_wet_area_spec
from .wetworks_takeoff_svg import audit_wetworks_takeoff, demo_wetworks_spec

PROJECT_PRESETS = {"semi-d": "2-Storey Tropical Semi-D", "commercial": "Commercial Advisory Floor",
                   "homestay": "5-Bed Boutique Homestay"}
ROOMS = ("site", "entrance", "kitchen", "bathroom", "bedroom", "living", "office", "boardroom",
         "training", "lobby", "pantry", "dining", "media", "porch", "studio", "service")
GATES = {
    "G33": ("Model printability", "maquette_lab.html"),
    "G34": ("Kitchen joinery", "kitchen_qa_lab.html"),
    "G35": ("Wet areas", "wet_area_lab.html"),
    "G36": ("Wardrobes", "wardrobe_lab.html"),
    "G37": ("Ceiling coves", "ceiling_cove_lab.html"),
    "G38": ("Shop drawing", "shop_sheet.html"),
    "G39": ("Wet works", "wetworks_lab.html"),
    "G40": ("Stairs and façades", "facade_stair_lab.html"),
    "G41": ("Camera sightlines", "cctv_poe_lab.html"),
    "G42": ("Gate and driveway", "entrance_gate_lab.html"),
    "G43": ("Cooling and drains", "tropical_hvac_lab.html"),
    "G44": ("Acoustic privacy", "acoustics_lab.html"),
    "G45": ("Coordination", "studio_cockpit.html#coordination"),
    "G46": ("CAD drafting", "dxf_cad_lab.html"),
    "G47": ("Electrical board", "db_panel_lab.html"),
    "G48": ("Daylight and glare", "daylight_glare_lab.html"),
    "G49": ("Sanitary plumbing", "sanitary_plumbing_lab.html"),
    "G50": ("Sheet nesting", "sheet_nesting_lab.html"),
    "G51": ("Physical takeoff", "quantity_takeoff_lab.html"),
    "G52": ("Roof drainage and PV", "roof_stormwater_pv_lab.html"),
    "G53": ("Fire escape", "fire_egress_lab.html"),
    "G54": ("Structural changes", "structural_screening_lab.html"),
    "G55": ("Accessibility", "accessibility_lab.html"),
    "G56": ("Stair fabrication", "staircase_lab.html"),
    "G57": ("Handover closeout", "handover_punchlist_lab.html"),
}


def _model(spec):
    if set(spec) != {"plan", "options"} or not isinstance(spec["plan"], dict) or not isinstance(spec["options"], dict):
        raise ValueError("Provide a model plan and printer options")
    return check_maquette_printability(spec["plan"], **spec["options"])


def _sheet(spec):
    return _checked_sheet(spec)[1]


ENGINES = dict(G33=_model, G34=audit_kitchen_joinery, G35=audit_wet_area, G36=audit_wardrobe_joinery,
               G37=audit_ceiling_cove, G38=_sheet, G39=audit_wetworks_takeoff, G40=audit_facade_stair,
               G41=audit_cctv_poe, G42=audit_entrance_gate, G43=audit_tropical_hvac, G44=audit_acoustics,
               G46=audit_architectural_dxf, G47=audit_electrical_db, G48=audit_equatorial_daylight,
               G49=audit_sanitary_plumbing, G50=audit_hpl_sheet_nesting, G51=audit_quantity_reconciliation,
               G52=audit_roof_stormwater_pv, G53=audit_fire_egress, G54=audit_structural_reno,
               G55=audit_accessibility, G56=audit_staircase, G57=audit_handover_punchlist)


def _shared_room(commercial):
    ac, cove, camera = demo_tropical_hvac_spec(), demo_ceiling_cove_spec(), demo_cctv_poe_spec()
    ac["room"].update(width_mm=7200, length_mm=5600, height_mm=2700, use="training" if commercial else "living")
    ac["facades"][0]["wall_width_mm"] = 5600
    ac["facades"][1]["wall_width_mm"] = 7200
    ac["heat_gains"].update(occupants=10 if commercial else 5, equipment_w=1050 if commercial else 480)
    ac["unit"].update(style="cassette", hp=3, x_mm=2050, y_mm=2050, z_mm=2700,
                      down_deg=26, vertical_deg=20, width_mm=840, depth_mm=840, body_mm=280)
    ac["targets"] = []
    ac["drain"]["route_mm"] = [[2050, 2050, 2900], [2200, 4100, 2840], [2200, 4100, 50]]
    ac["drain"]["outlets"] = ac["drain"]["outlets"][:1]
    # Allow for the longest horizontal drain in the movable cassette study.
    cove["cassette"].update(run_mm=5100, fall_mm=60)
    cove.update(arch=None, span_mm=7200)
    for cam in camera["cameras"]:
        cam["z_mm"] = 2150
    camera["fans"][0]["z_mm"] = 2650
    camera["occluders"][0]["top_mm"] = 2700
    camera["ceiling_mm"] = 2700
    return {"kind": "training" if commercial else "living", "gates": {"G37": cove, "G41": camera, "G43": ac}}


def _massing_model(commercial, guest):
    """Generate an open circulation strip and partitions on each print level."""
    width = 19800 if guest else 16500 if commercial else 14500
    corners = [[100, 100], [width-100, 100], [width-100, 6400], [100, 6400]]
    levels = []
    for floor in range(1 if commercial else 2):
        walls = [dict(start=a, end=b, thickness=200) for a, b in zip(corners, corners[1:]+corners[:1])]
        if floor == 0:
            walls[0]["doors"] = [dict(offset=2100, width=1100)]
            dividers = [7400, width-3400]
        else:
            dividers = [5600, width-5600]
        walls.extend(dict(start=[x, 6400], end=[x, 1600], thickness=180) for x in dividers)
        levels.append({"slab": {"width": width, "depth": 6500, "thickness": 200}, "walls": walls})
    return {"plan": {"levels": levels},
            "options": {"scale": 100, "printer": "msla_compact_6in", "auto_tile": True}}


def _fabrication(stair):
    """Derive raw levels from the G40 straight flight and the three finish build-ups."""
    spec = demo_staircase_spec()
    flight = stair["flights"][0]
    rises = flight["risers_mm"]
    treads = []
    previous = spec["lower_finish_mm"]
    for rise, going in zip(rises[:-1], flight["goings_mm"], strict=True):
        step = spec["treads"][0].copy()
        step.update(rough_rise_mm=rise+previous-step["finish_mm"], going_mm=going)
        treads.append(step)
        previous = step["finish_mm"]
    spec["treads"] = treads
    spec["landing"]["rough_rise_mm"] = rises[-1]+previous-spec["upper_finish_mm"]
    spec["rough_height_mm"] = sum(rises)+spec["lower_finish_mm"]-spec["upper_finish_mm"]
    spec["rail"]["heights_mm"] = [stair["handrail_mm"]]*2
    return spec


def demo_project_manifest(preset="semi-d") -> dict:
    """Return one of three synthetic, editable multi-room manifests."""
    if preset not in PROJECT_PRESETS:
        raise ValueError("Select semi-d, commercial or homestay")
    commercial, guest = preset == "commercial", preset == "homestay"
    model = _massing_model(commercial, guest)
    panel = demo_electrical_db_spec("tpn_100" if commercial or guest else "tpn_60")
    if commercial:
        panel["use"] = "commercial"
    if guest:
        panel["enclosure_ways"] = 72
    stairs, kitchen = demo_facade_stair_spec(), demo_kitchen_spec()
    plumbing, cutlist = demo_sanitary_plumbing_spec(), demo_sheet_nesting_spec()
    roof, changes = demo_roof_stormwater_pv_spec(), demo_structural_screening_spec()
    access, closeout = demo_accessibility_spec(), demo_handover_punchlist_spec()
    escape_plan = demo_fire_egress_spec("office" if commercial else "homestay" if guest else "landed")
    if commercial:
        access["rooms"][1]["kind"] = "office"
        access["rooms"][0]["door"]["opening"] = "sliding"
        closeout["rooms"][2]["kind"] = "office"
        closeout["limits"]["ponding_hours"] = 48
        roof["use"] = "commercial"
        plumbing["water"].update(occupants=20, daily_l_per_person=60, usable_tank_l=1500)
        slab = changes["slabs"][0]
        slab.update(use="office", allowance_kn_m2=2.5)
        slab["loads"][1].update(kind="timber_platform", dry_kg=145, water_l=0, users_kg=0)
    if guest:
        access["ramp"]["rise_mm"] = 160
        closeout["limits"]["ponding_hours"] = 48
        closeout["rooms"][2]["kind"] = "bedroom"
        roof["intensity_mm_h"] = 300
        for joint, point in ((1, [3000, -2500]), (3, [15000, -2500]), (3, [15000, 2500])):
            node = len(escape_plan["nodes_mm"])
            escape_plan["nodes_mm"].append(point)
            escape_plan["links"].append([joint, node])
            bedroom = deepcopy(escape_plan["rooms"][1])
            bedroom["node"] = node
            escape_plan["rooms"].append(bedroom)
        escape_plan["keluar_signs"].append(3)
        escape_plan["emergency_lights"].append(3)
        plumbing["water"].update(occupants=12, usable_tank_l=2400, rainshower_bar=2)
        for branch in plumbing["branches"]:
            branch.update(idle=True, trap_seal_mm=75)
    cutlist["parts"][0]["quantity"] = 6 if guest else 4 if commercial else 2
    stairs["stair"]["handrail_mm"] = 950 if commercial else 900
    kitchen["hob"]["template"]["locked"] = not guest
    hood_level = 2630 if guest else 2300
    rooms = [
        {"kind": "site", "gates": {"G33": model, "G38": demo_shop_sheet_spec("reception" if commercial else "cabinet"),
                                   "G39": demo_wetworks_spec(), "G46": demo_dxf_spec(), "G47": panel,
                                   "G49": plumbing, "G51": demo_quantity_takeoff_spec(), "G52": roof,
                                   "G53": escape_plan, "G54": changes, "G55": access, "G57": closeout}},
        {"kind": "entrance", "gates": {"G40": stairs, "G42": demo_entrance_gate_spec(),
                                       "G56": _fabrication(stairs["stair"])}},
        {"kind": "pantry" if commercial else "kitchen", "gates": {"G34": kitchen, "G50": cutlist},
         "coordination": {"hood_ducts_mm": [[2150, 200, hood_level, 4450, 450, hood_level+180]],
                          "beams_mm": [[3050, 0, 2550, 3370, 4600, 3000]]}},
        {"kind": "bathroom", "gates": {"G35": demo_wet_area_spec()}},
        _shared_room(commercial),
    ]
    for i in range(5 if guest else 1):
        hvac, sound = demo_tropical_hvac_spec(), demo_acoustics_spec()
        if commercial:
            hvac["room"]["use"] = "office"
            hvac["heat_gains"].update(occupants=5, equipment_w=630)
            hvac["unit"]["hp"] = 2.5
            sound["room"]["use"] = "boardroom"
            sound["patches"][1]["area_m2"] = 12
        if guest:
            hvac["facades"][0]["orientation"] = ("W", "NW", "S", "SW", "N")[i]
            if i == 2:
                sound["partition"]["door"]["drop_seal"] = False
        gates = {"G43": hvac, "G44": sound}
        if not i:
            gates["G36"] = demo_wardrobe_spec()
            gates["G48"] = demo_daylight_spec()
            if commercial:
                gates["G48"]["room"]["target_lux"] = 300
        rooms.append({"kind": "boardroom" if commercial else "bedroom", "gates": gates})
    if guest:
        ac = rooms[4]["gates"]["G43"]
        ac["unit"]["x_mm"] = ac["drain"]["route_mm"][0][0] = 480
    return {"preset": preset, "rooms": rooms}


def _boxes(raw):
    result = []
    for shape in items(raw, "coordination solids", 48):
        box = [number(x, "solid coordinate", minimum=-1e6) for x in items(shape, "bounds", 6)]
        if len(box) != 6 or not all(a < b for a, b in zip(box[:3], box[3:])):
            raise ValueError("Each coordination solid needs increasing XYZ bounds")
        result.append(box)
    return result


def _coordinate(gates, receipts, context):
    checks = Audit("G45")
    ac, cove, camera, sound = (gates.get(key) for key in ("G43", "G37", "G41", "G44"))
    if not isinstance(context, dict) or context.keys() - {"hood_ducts_mm", "beams_mm"}:
        raise ValueError("Supply measured duct and beam solids")
    if context:
        if "G34" not in receipts:
            raise ValueError("Attach hood coordination to a kitchen")
        ducts, beams = _boxes(context["hood_ducts_mm"]), _boxes(context["beams_mm"])
        if not ducts:
            raise ValueError("Supply at least one measured exhaust run")
        for i, duct in enumerate(ducts):
            for j, beam in enumerate(beams):
                overlap = min(min(duct[k+3], beam[k+3])-max(duct[k], beam[k]) for k in range(3))
                checks.check("HOOD_BEAM", f"duct[{i}].beam[{j}]", overlap <= 0, overlap, "<= 0 mm",
                             "Reroute the hood duct around the structural beam.")
    if ac and sound:
        dims = ("width_mm", "length_mm", "height_mm")
        gap = max(abs(ac["room"][k]-sound["room"][k]) for k in dims)
        checks.check("ROOM_ENVELOPE", "G43 / G44", gap <= .1+1e-9, gap, "<= 0.1 mm",
                     "Align the room dimensions used for cooling and acoustics.")
    if "G48" in gates and (ac or sound):
        dims = ("width_mm", "length_mm", "height_mm")
        owner = "G43" if ac else "G44"
        gap = max(abs(gates[owner]["room"][k]-gates["G48"]["room"][k]) for k in dims)
        checks.check("DAYLIGHT_ENVELOPE", owner+" / G48", gap <= .1+1e-9, gap, "<= 0.1 mm",
                     "Check the daylight grid against the shared room envelope.")
    if ac:
        u = ac["unit"]
        x, y, z = (u[k] for k in ("x_mm", "y_mm", "z_mm"))
        if cove and u["style"] == "cassette":
            span, ledge = cove["span_mm"], cove["cove"]["shelf_mm"]
            clearance = min(x, span-x)-u["width_mm"]/2-ledge
            checks.minimum("CASSETTE_COVE", "G37 / G43", clearance, 0,
                           "Keep the full cassette footprint out of the side cove strips.")
            level = max(abs(ac["room"]["width_mm"]-span), abs(ac["room"]["height_mm"]-cove["ceiling_mm"]),
                        abs(z-cove["ceiling_mm"]), abs(u["body_mm"]-cove["cassette"]["body_mm"]))
            checks.check("CASSETTE_DATUM", "G37 / G43", level <= .1+1e-9, level, "<= 0.1 mm",
                         "Reconcile cassette depth, room span and finished ceiling datum.")
            margin = receipts["G37"]["metrics"]["plenum_spare_mm"]+cove["cassette"]["body_mm"]-u["body_mm"]
            checks.minimum("CASSETTE_PLENUM", "G37 / G43", margin, 0,
                           "Allow for the selected cassette, hangers and drain fall.")
        if camera:
            xs, ys = zip(*camera["room_mm"])
            error = max(abs(min(xs)), abs(min(ys)), abs(max(xs)-ac["room"]["width_mm"]),
                        abs(max(ys)-ac["room"]["length_mm"]), abs(camera["ceiling_mm"]-ac["room"]["height_mm"]))
            checks.check("CAMERA_DATUM", "G41 / G43", error <= .1+1e-9, error, "<= 0.1 mm",
                         "Use the same plan origin, bounds and ceiling for the camera and cooling layouts.")
            for i, fan in enumerate(camera["fans"]):
                target = f"G41 / G43 fan[{i}]"
                if u["style"] == "cassette":
                    gap = math.hypot(max(0., abs(x-fan["x_mm"])-u["width_mm"]/2),
                                     max(0., abs(y-fan["y_mm"])-u["depth_mm"]/2)) - fan["radius_mm"]
                    checks.minimum("CASSETTE_FAN", target, gap, 0,
                                   "Separate the cassette footprint from the projected fan sweep.")
                hits = supply_hits(u, fan)
                checks.check("SHARED_FAN_THROW", target, not hits, hits, [],
                             "Move the active air throw clear of the camera plan’s fan disc.")
                strobe = any(f["code"] == "FAN_STROBE" and f["item"] == i for f in receipts["G41"]["findings"])
                checks.check("SHARED_FAN_STROBE", target, not strobe, strobe, False,
                             "Coordinate the fan, camera height and air outlets to remove the strobe path.")
    return checks.report()


def _receipt(key, spec):
    if not isinstance(spec, dict):
        return _invalid(key)
    try:
        result = ENGINES[key](spec)
    except (ValueError, TypeError, KeyError, IndexError, ArithmeticError, AttributeError):
        return _invalid(key)
    if key == "G33":
        issue = dict(code="PRINTABILITY", target="model", passed=False, observed=None,
                     threshold="verified print", message="Check the model outline, tile seams, vents and print envelope.")
        return {"gate": key, "passed": result["passed"], "checks": [{"passed": result["passed"]}],
                "metrics": {"tile_count": result.get("tile_count", 0), "batches": result.get("batch_count", 0)},
                "violations": [] if result["passed"] else [issue]}
    if any(v["code"] == "INVALID_SPEC" for v in result["violations"]):
        return _invalid(key)
    return result


def _invalid(key):
    finding = dict(code="INVALID_SPEC", target=key, passed=False, observed=None, threshold="valid measurements",
                   message="Check the room measurements against the discipline template.")
    return {"gate": key, "passed": False, "status": "INVALID_SPEC", "metrics": {},
            "checks": [finding], "violations": [finding], "warnings": []}


def _brief(key, receipt):
    m = receipt.get("metrics", {})
    if receipt.get("status") == "INVALID_SPEC":
        return "Review inputs"
    if key == "G33":
        return "1 tile" if m["tile_count"] == 1 else f'{m["tile_count"]} tiles'
    if key == "G34":
        if receipt.get("status") == "HOLD_TEMPLATE_REQUIRED":
            return "Template on hold"
        return f'{m["chassis_clearance_mm"]:.1f} mm chassis clearance'
    if key == "G35":
        return f'{m["ponding_l"]:.1f} L ponding'
    if key == "G36":
        return f'{m["clear_aisle_mm"]:.0f} mm aisle'
    if key == "G37":
        return f'{m["plenum_spare_mm"]:.0f} mm spare'
    if key == "G38":
        return f'{m["collision_count"]} collisions'
    if key == "G39":
        return f'{m["elevation_count"]} elevations'
    if key == "G40":
        return f'{m["headroom_mm"]:.0f} mm clear'
    if key == "G41":
        return f'{m["face_coverage_pct"]:.1f}% coverage'
    if key == "G42":
        return f'{m["min_clearance_mm"]:.1f} mm apron'
    if key == "G43":
        return f'{m["load_btu_h"]:.0f} BTU/h'
    if key == "G44":
        decay = f'{m["rt60_max_s"]:.2f} s peak' if m["rt60_max_s"] is not None else "Unbounded decay"
        return decay + (f' · {m["composite_stc"]:.1f} dB estimate' if "composite_stc" in m else "")
    if key == "G46":
        return f'{m["max_drift_mm"]:.2f} mm drift · {m["collision_count"]} collisions'
    if key == "G47":
        return f'{m["used_ways"]}/{m["ways"]} ways · {m["imbalance_pct"]:.1f}% spread'
    if key == "G48":
        return f'{m["median_lux"]:.0f} lx median · {m["glare_count"]} hotspots'
    if key == "G49":
        return f'{m["tdh_m"]:.2f} m TDH · {m["min_recess_spare_mm"]:g} mm recess spare'
    if key == "G50":
        if m["unplaced_count"]:
            return f'{m["unplaced_count"]} unplaced · review seams'
        return f'{m["sheet_count"]} sheets · {m["utilization_pct"]:.1f}% used'
    if key == "G51":
        drift = m["max_drift_pct"]
        return "Unmeasured scope" if drift is None else f'{drift:.2f}% peak drift · {m["electrical_pcs"]} points'
    if key == "G52":
        return f'{m["runoff_l_s"]:.2f} L/s · {m["array_kwp"]:.2f} kWp'
    if key == "G53":
        walk = "No usable exit" if m["travel_mm"] is None else f'{m["travel_mm"]/1000:.1f} m travel'
        return f'{m["occupants"]} people · {walk}'
    if key == "G54":
        ratio = m["removal_pct"]
        wall = "No walls" if ratio is None else f'{ratio:.1f}% removed'
        return f'{wall} · {m["peak_kn_m2"]:.2f} kN/m²'
    if key == "G55":
        return f'{m["minimum_turn_mm"]:.0f} mm turn · {m["minimum_door_mm"]:.0f} mm door'
    if key == "G56":
        return f'{m["riser_count"]} rises · {m["riser_spread_mm"]:.1f} mm spread'
    if key == "G57":
        return f'{m["verified_count"]}/{m["pin_count"]} verified · {m["blocking_count"]} blocking'
    checks = receipt["checks"]
    if len(checks) == 1 and checks[0]["code"] == "HOOD_BEAM":
        overlap = checks[0]["observed"]
        label = "overlap" if overlap > 0 else "clearance"
        return f"Duct {label} {abs(overlap):.1f} mm"
    if len(checks) == 1 and checks[0]["code"] == "ROOM_ENVELOPE":
        return f'{checks[0]["observed"]:.1f} mm room mismatch'
    gaps = [c["observed"] for c in checks if c["code"] in ("CASSETTE_COVE", "CASSETTE_FAN")]
    if gaps:
        return f"Smallest plan clearance {min(gaps):.1f} mm"
    return "1 shared check" if len(checks) == 1 else f"{len(checks)} shared checks"


def _record(key, receipt, room_id, label):
    issues = [{k: v[k] for k in ("code", "target", "message")} for v in receipt["violations"]]
    warnings = list(receipt.get("warnings", []))
    record = dict(room_id=room_id, room=label, status="HOLD" if issues else "WARN" if warnings else "PASS",
                  checks=len(receipt["checks"]), evidence=_brief(key, receipt), issues=issues, warnings=warnings)
    if key == "G45":
        # Preserve the actual shared measurements for downstream coordination.
        record["measurements"] = [dict(row) for row in receipt["checks"]]
        for row in record["measurements"]:
            if isinstance(row["observed"], float):
                row["observed"] = round(row["observed"], 6)
    return record


def _aggregate(preset, rooms, records):
    matrix, warnings, violations, checks = [], [], [], []
    for key, (title, lab) in GATES.items():
        rows = records[key]
        status = "NA"
        if rows:
            status = max((r["status"] for r in rows), key=("PASS", "WARN", "HOLD").index)
        matrix.append(dict(gate=key, title=title, lab=lab, status=status, results=rows))
        for r in rows:
            where = r["room_id"]+" / "+key
            warnings.extend(f"{where} · {w}" for w in r["warnings"])
            checks.append(dict(code=key, target=r["room_id"], passed=not r["issues"], observed=len(r["issues"]),
                               threshold=0, message=title))
            for issue in r["issues"]:
                violations.append(dict(code=issue["code"], target=where+" / "+issue["target"], passed=False,
                                       observed=None, threshold=0, message=issue["message"]))
    counts = {s: sum(row["status"] == s for row in matrix) for s in ("PASS", "WARN", "HOLD", "NA")}
    active = len(GATES)-counts["NA"]
    score = 100*(counts["PASS"]+.5*counts["WARN"])/active
    status = "HOLD" if violations else "WARN" if warnings else "PASS"
    return dict(gate="G45", project=PROJECT_PRESETS.get(preset, "Measured project"), version=__version__,
                passed=not violations, status=status, rooms=rooms, matrix=matrix, checks=checks,
                violations=violations, violation_count=len(violations), warnings=warnings,
                metrics=dict(room_count=len(rooms), gates_run=active, counts=counts, score_pct=score,
                             check_count=sum(r["checks"] for row in matrix for r in row["results"])))


def _project(manifest):
    if not isinstance(manifest, dict) or manifest.keys() - {"preset", "rooms"}:
        raise ValueError("Expected a project with rooms")
    preset = manifest.get("preset", "custom")
    if preset != "custom" and preset not in PROJECT_PRESETS:
        raise ValueError("Unknown preset")
    rooms, counters, cache = [], {}, {}
    records = {key: [] for key in GATES}
    for i, room in enumerate(items(manifest["rooms"], "rooms", 100), 1):
        if not isinstance(room, dict) or room.keys() - {"kind", "gates", "coordination"}:
            raise ValueError("Use typed rooms with gate measurements")
        kind = choice(room, "kind", ROOMS)
        gates = room["gates"]
        if not isinstance(gates, dict) or not gates or gates.keys()-ENGINES.keys():
            raise ValueError("Supply discipline measurements from G33–G57, excluding derived G45")
        counters[kind] = counters.get(kind, 0)+1
        label = kind.title()+" "+str(counters[kind])
        room_id = f"R{i:02d}"
        rooms.append(dict(id=room_id, label=label))
        receipts = {}
        for key in ENGINES:
            if key not in gates:
                continue
            spec = gates[key]
            try:
                signature = key+json.dumps(spec, sort_keys=True, separators=(",", ":"), allow_nan=False)
            except (ValueError, TypeError):
                receipt = _invalid(key)
            else:
                if signature not in cache:
                    cache[signature] = _receipt(key, spec)
                receipt = cache[signature]
            receipts[key] = receipt
            records[key].append(_record(key, receipt, room_id, label))
        try:
            # A bad wardrobe must not hide a measurable duct, cove or fan clash.
            valid = {k: gates[k] for k, r in receipts.items() if r.get("status") != "INVALID_SPEC"}
            shared = _coordinate(valid, receipts, room.get("coordination", {}))
        except (ValueError, KeyError, TypeError, IndexError, ArithmeticError, AttributeError):
            shared = _invalid("G45")
        if shared["checks"]:
            records["G45"].append(_record("G45", shared, room_id, label))
    if not rooms:
        raise ValueError("No measured rooms")
    return _aggregate(preset, rooms, records)


def audit_project(manifest: dict) -> dict:
    """Audit every declared room without running unchecked paths or reflecting room names."""
    try:
        return _project(manifest)
    except (ValueError, TypeError, KeyError, IndexError, ArithmeticError, AttributeError, RecursionError):
        bad = Audit("G45")
        bad.check("INVALID_SPEC", "project", False, None, "valid manifest",
                  "Supply a nonempty rooms list with a known room kind, gate IDs and optional measured coordination.")
        return bad.report(project="Measured project", rooms=[], matrix=[], version=__version__)


REPORT_STYLE = """
:root{font:100%/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums;color:#1b3330;background:#FFFFFF}
body{margin:0}main{max-inline-size:75rem;margin:auto;padding:clamp(1rem,3vi,2.5rem)}
h1,h2,p{margin:0}h1{font-size:clamp(1.65rem,1.2rem + 2vi,2.7rem);line-height:1.15;letter-spacing:-.04em}
h2{margin-top:1.25rem;font-size:1rem}.kicker{font:600 .8rem ui-monospace,monospace;letter-spacing:.075em;margin-bottom:.75rem}
.summary{display:flex;align-items:center;flex-wrap:wrap;gap:1rem;padding-block:.9rem;border-block:1px solid;margin-block:1rem}
.status{font:700 .83rem ui-monospace,monospace;padding:.25rem .4rem;color:#3c5350;background:#eff4f4;display:inline-block}
.PASS{background:#e0f4ec;color:#09553e}.WARN{background:#fff1ce;color:#684306}.HOLD{background:#ffe9e1;color:#972a15}
.scroll{overflow:auto}table{border-collapse:collapse;inline-size:100%;min-inline-size:37rem;font-size:.875rem}
th,td{padding:.5rem .65rem .5rem 0;text-align:left;border-bottom:1px solid #c4cfcb;vertical-align:top}
thead th{font-size:.75rem;letter-spacing:.06em;text-transform:uppercase}tbody th{font-family:ui-monospace,monospace}
small{display:block;color:#435c57}li{margin-bottom:.4rem}footer{font-size:.8rem;color:#435c57;margin-top:1.15rem}
:focus-visible{outline:3px solid #005eaa;outline-offset:3px}li,td{overflow-wrap:anywhere}
@page{size:A4;margin:12mm}
@media print{
 main{padding:0}h1{font-size:19pt}.summary{margin-block:3mm;padding-block:2mm;gap:4mm}
 .scroll{overflow:visible}table{min-inline-size:0;font-size:8.5pt;line-height:1.35}th,td{padding:1mm}
 .status{padding:.12rem .3rem}ul{padding-inline-start:4mm}li{margin-bottom:.25rem}
 .status,thead th{font-size:8pt}tr,li{break-inside:avoid}h2{break-after:avoid}li,footer{font-size:8pt}
}
"""
REPORT_NOTE = ("Design screening only. Verify local rules, survey, equipment, privacy and life safety before issue. "
               "Cooling and glare refer to the selected hour. Acoustic ratings and annual daylight metrics are "
               "estimates. Confirm board and cable selections with a competent electrical designer. "
               "A licensed plumber and submitting person must verify sanitary designs. "
               "Check stock, grain and surveyed quantities before release. "
               "Verify user access, finished stair dimensions and signed inspection evidence on site. "+NOTICE)


def render_readiness_html(report: dict) -> str:
    """Standalone, printable scorecard from an audit result. No assets or scripts."""
    if report.get("gate") != "G45" or not report.get("matrix"):
        raise ValueError("A complete project audit is required to print the scorecard")

    def badge(state):
        if state not in ("PASS", "WARN", "HOLD", "NA"):
            raise ValueError("Unexpected readiness status")
        return f'<span class="status {state}">{state}</span>'

    m = report["metrics"]
    rows, notes = [], []
    for row in report["matrix"]:
        evidence = []
        for result in row["results"]:
            tag = escape(result["room_id"]+" "+result["room"])
            evidence.append(tag+" · "+escape(result["evidence"]))
            for issue in result["issues"]:
                notes.append(f'<li><b>{tag} · {escape(row["gate"])} · {escape(issue["code"])}</b> '
                             f'{escape(issue["message"])}</li>')
            for message in result["warnings"]:
                notes.append(f'<li><b>{tag} · {escape(row["gate"])}</b> {escape(message)}</li>')
        detail = "<br>".join(evidence) if evidence else "Outside the declared scope"
        rows.append(f'<tr><th scope="row">{escape(row["gate"])}</th><td>{escape(row["title"])}</td>'
                    f'<td>{badge(row["status"])}</td><td>{detail}</td></tr>')
    findings = "<ul>"+"".join(notes)+"</ul>" if notes else "<p>No open findings in the declared scope.</p>"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pre-construction readiness · ArchLux v{__version__}</title>
<style>{REPORT_STYLE}</style></head>
<body><main>
<p class="kicker">ARCHLUX / PRE-CONSTRUCTION READINESS / V{__version__}</p>
<h1>{escape(report["project"])}</h1>
<div class="summary">{badge(report["status"])} <b>{m["score_pct"]:.1f}%</b>
<span>{int(m["room_count"])} spaces</span><span>{int(m["gates_run"])} active gates</span>
<span>Findings · {int(report["violation_count"])}</span><span>Warnings · {len(report["warnings"])}</span></div>
<div class="scroll" tabindex="0" role="region" aria-label="Readiness results">
<table><thead><tr><th scope="col">Gate</th><th scope="col">Discipline</th>
<th scope="col">Status</th><th scope="col">Space and measurement</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div>
<h2>Review before issue</h2>{findings}
<footer>{REPORT_NOTE} NA means the discipline was outside the supplied scope.</footer>
</main></body></html>"""


def compile_project_audit(manifest: dict, *, out_json: str | Path | None = None,
                          out_html: str | Path | None = None) -> dict:
    """Write readiness evidence even when a measured project is on hold."""
    if out_json and out_html and Path(out_json).resolve() == Path(out_html).resolve():
        raise ValueError("Use distinct report paths")
    report = audit_project(manifest)
    outputs = []
    if out_json:
        outputs.append((Path(out_json), json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False)))
    if out_html and report["matrix"]:
        outputs.append((Path(out_html), render_readiness_html(report)))
    for path, data in outputs:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data+"\n", encoding="utf-8")
    return report
