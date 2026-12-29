"""G49 tropical sanitary branches, grease separation and domestic supply.

The windows here are coordination proxies. A licensed plumber and submitting
person must check the applicable MS 1402, MS 1228, SPAN and local UBBL
requirements, equipment duties, backflow protection and structural details.
All gradients use horizontal developed run. A positive drop is downhill.
"""

from __future__ import annotations

import math
from itertools import pairwise

from ._craft import Audit, audit, choice, count, csv_text, fields, flag, issue, items, length, number

# Nominal bore, min/max fall per unit run, max unvented run and rodding gap (mm).
BRANCH_RULES = {
    "wc": (100, 1/80, 1/40, 6000, 12000),
    "basin": (50, 1/50, 1/20, 1700, 6000),
    "shower": (50, 1/50, 1/20, 3000, 6000),
    "sink": (50, 1/50, 1/20, 3000, 6000),
    "floor_trap": (50, 1/50, 1/20, 3000, 6000),
    "condensate": (40, 1/40, 1/20, 1500, 6000),
    "washing": (40, 1/40, 1/20, 1500, 6000),
}
BAR_HEAD_M = 100_000 / (1000 * 9.80665)


def demo_sanitary_plumbing_spec() -> dict:
    """Synthetic bathroom, wet kitchen and two independent supply paths."""
    def branch(fixture, diameter, segments, recess, vent, seal, idle=False):
        return dict(fixture=fixture, diameter_mm=diameter, outside_mm=diameter+10,
                    segments=[dict(run_mm=r, fall_mm=f) for r, f in segments],
                    cover_mm=20, recess_mm=recess, chase_mm=0, structural_approval=False,
                    cleanouts_mm=[0], trap_seal_mm=seal, idle=idle,
                    vent="open" if vent else "none", vent_at_mm=vent)

    return {
        "branches": [
            branch("wc", 100, [(2400, 40), (1800, 30)], 220, 2200, 50),
            branch("floor_trap", 50, [(2800, 70)], 160, None, 75, True),
            branch("basin", 50, [(2200, 55)], 150, 1400, 50),
            branch("sink", 50, [(1500, 35), (1700, 40)], 170, 1500, 50),
            branch("washing", 40, [(1400, 42)], 130, None, 50),
        ],
        "grease": dict(fixture_flows_l_s=[.30, .20], rated_flow_l_s=.6, retention_s=60,
                       working_volume_l=35, body_height_mm=380, lid_lift_mm=80,
                       basket_lift_mm=240, cabinet_clear_mm=680),
        "water": dict(occupants=6, daily_l_per_person=180, reserve_hours=24, usable_tank_l=1200,
                      flow_l_s=.6, pipe_id_mm=25, run_m=32, fittings_m=12, hw_c=140,
                      static_lift_m=6, rainshower_bar=1.8, pump_head_m=32,
                      bypass=True, bypass_drop_m=3.5, bypass_flow_l_s=.1, bypass_min_bar=.2),
    }


def hazen_williams_head_m(flow_l_s, pipe_id_mm, run_m, fittings_m=0, hw_c=140):
    """SI friction head for water, including fitting equivalent length."""
    flow = number(flow_l_s, "flow", maximum=1000) / 1000
    diameter = number(pipe_id_mm, "internal diameter", minimum=1) / 1000
    distance = number(run_m, "run") + number(fittings_m, "equivalent length")
    coefficient = number(hw_c, "Hazen-Williams C", minimum=1, maximum=200)
    return 10.67 * distance * flow**1.852 / (coefficient**1.852 * diameter**4.87)


def _branch(b, i, result):
    fields(b, "fixture diameter_mm outside_mm segments cover_mm recess_mm chase_mm structural_approval "
              "cleanouts_mm trap_seal_mm idle vent vent_at_mm indirect")
    name = choice(b, "fixture", BRANCH_RULES)
    bore, low, high, arm, gap = BRANCH_RULES[name]
    tag = f"B{i+1:02d} {name}"
    diameter = number(b["diameter_mm"], "nominal diameter", minimum=1, maximum=500)
    outside = number(b["outside_mm"], "outside diameter", minimum=diameter)
    result.minimum("PIPE_DIAMETER", tag, diameter, bore, "Allow the fixture's full nominal pipe bore.")
    if name == "condensate":
        indirect = flag(b, "indirect")
        result.check("INDIRECT_WASTE", tag, indirect, indirect, True,
                     "Check an indirect, air-gapped condensate discharge with the plumber.")
    run = fall = deepest = 0.
    profile = [[0., 0.]]
    slopes = []
    for j, segment in enumerate(items(b["segments"], "branch segments", 32)):
        fields(segment, "run_mm fall_mm")
        span = number(segment["run_mm"], "horizontal run", minimum=1)
        drop = number(segment["fall_mm"], "vertical drop", minimum=-1e6)
        slope = drop/span
        slopes.append(slope)
        target = f"{tag} / leg {j+1}"
        result.minimum("MIN_SLOPE", target, slope, low, "Increase the fall to limit sediment build-up.")
        result.check("MAX_SLOPE", target, slope <= high+1e-9, slope, high,
                     "Reduce the fall to limit solids stranding.")
        # At half-full the hydraulic radius of a circular pipe is D/4.
        velocity = (diameter/4000)**(2/3)*math.sqrt(max(0., slope))/.011
        result.minimum("SELF_CLEANSING", target, velocity, .6,
                       "Review the half-full velocity screen and expected discharge.")
        run += span
        fall += drop
        deepest = max(deepest, fall)
        profile.append([run, fall])
    if not slopes:
        raise ValueError("Each fixture needs a measured branch")
    cover = number(b["cover_mm"], "cover")
    recess, chase = number(b["recess_mm"], "recess"), number(b["chase_mm"], "chase")
    approved = flag(b, "structural_approval")
    result.check("SLAB_CHASE", tag, not chase or approved, chase, "0 mm unless approved",
                 "Stop slab chasing until the structural engineer approves the detail.")
    spare = recess+(chase if approved else 0)-outside-cover-deepest
    result.minimum("RECESS_BUDGET", tag, spare, 0, "Allow cover, full pipe OD and cumulative fall in the recess.")
    eyes = [number(x, "cleanout station", maximum=run) for x in items(b["cleanouts_mm"], "cleanouts", 64)]
    if eyes != sorted(set(eyes)):
        raise ValueError("List distinct rodding stations in increasing order")
    spacing = max(y-x for x, y in pairwise([0., *eyes, run]))
    result.check("RODDING_ACCESS", tag, bool(eyes) and eyes[0] == 0, eyes, "eye at 0 mm",
                 "Provide accessible rodding at the head of the branch.")
    result.check("CLEANOUT_SPACING", tag, spacing <= gap, spacing, gap,
                 "Add access along the run, including the last reach to the stack.")
    idle = flag(b, "idle")
    seal = number(b["trap_seal_mm"], "water seal")
    result.minimum("TRAP_SEAL", tag, seal, 75 if idle or name == "floor_trap" else 50,
                   "Deepen the seal and plan replenishment during long idle periods.")
    vent = choice(b, "vent", ("none", "open", "aav"))
    if vent == "none":
        if b["vent_at_mm"] is not None:
            raise ValueError("An unvented branch has a null vent station")
        unvented = run
    else:
        unvented = number(b["vent_at_mm"], "vent station", maximum=run)
    result.check("VENT_DISTANCE", tag, unvented <= arm, unvented, arm,
                 "Locate a vent or locally accepted AAV closer to the trap to limit siphonage.")
    return dict(id=tag, diameter_mm=diameter, run_mm=run, fall_mm=fall, deepest_fall_mm=deepest,
                profile_mm=profile, slopes=slopes, min_slope=low, max_slope=high, recess_spare_mm=spare,
                cleanouts_mm=eyes, max_cleanout_gap_mm=spacing, trap_seal_mm=seal, vent=vent, unvented_mm=unvented)


def _grease(g, result):
    fields(g, "fixture_flows_l_s rated_flow_l_s retention_s working_volume_l body_height_mm "
              "lid_lift_mm basket_lift_mm cabinet_clear_mm")
    flows = items(g["fixture_flows_l_s"], "simultaneous flows", 24)
    if not flows:
        raise ValueError("Enter at least one contributing fixture flow")
    peak = sum(number(x, "fixture flow", minimum=.001) for x in flows)
    required = peak*length(g, "retention_s")
    lift = max(length(g, "lid_lift_mm"), length(g, "basket_lift_mm"))
    spare = length(g, "cabinet_clear_mm")-length(g, "body_height_mm")-lift
    result.minimum("GREASE_FLOW", "interceptor", number(g["rated_flow_l_s"]), peak,
                   "Size the interceptor for simultaneous peak discharge.")
    result.minimum("GREASE_VOLUME", "interceptor", number(g["working_volume_l"]), required,
                   "Allow effective liquid volume for the chosen retention time.")
    result.minimum("BASKET_CLEARANCE", "interceptor", spare, 0,
                   "Leave space above the body to remove both lid and basket.")
    result.metrics.update(peak_flow_l_s=peak, retention_volume_l=required, basket_spare_mm=spare)


def _supply(w, result):
    fields(w, "occupants daily_l_per_person reserve_hours usable_tank_l flow_l_s pipe_id_mm run_m "
              "fittings_m hw_c static_lift_m rainshower_bar pump_head_m bypass bypass_drop_m "
              "bypass_flow_l_s bypass_min_bar")
    reserve = count(w["occupants"], "occupants")*length(w, "daily_l_per_person")*length(w, "reserve_hours")/24
    result.minimum("TANK_RESERVE", "tank", number(w["usable_tank_l"]), reserve,
                   "Increase usable storage for the design occupancy and reserve period.")
    run, fittings = length(w, "run_m"), number(w["fittings_m"])
    static = number(w["static_lift_m"], "static lift")
    target = number(w["rainshower_bar"], "terminal pressure", maximum=20)
    head = number(w["pump_head_m"], "available pump head")
    args = (w["pipe_id_mm"], run, fittings, w["hw_c"])
    friction = hazen_williams_head_m(length(w, "flow_l_s"), *args)
    required = static+friction+max(1.5, target)*BAR_HEAD_M
    residual = (head-static-friction)/BAR_HEAD_M
    result.minimum("RAINSHOWER_TARGET", "terminal", target, 1.5,
                   "Check the rainshower data sheet, typically 1.5 to 2.0 bar at flow.")
    result.minimum("PUMP_TDH", "booster", head, required,
                   "Check the pump curve at design flow against static, friction and terminal head.")
    live = flag(w, "bypass")
    drop = number(w["bypass_drop_m"], "gravity drop", minimum=-1e6)
    loss = hazen_williams_head_m(length(w, "bypass_flow_l_s"), *args)
    gravity = (drop-loss)/BAR_HEAD_M
    minimum = length(w, "bypass_min_bar")
    result.check("GRAVITY_BYPASS", "upper floor", live and gravity >= minimum-1e-9,
                 gravity if live else None, minimum, "Verify a protected gravity path at upper-floor fallback flow.")
    result.metrics.update(required_reserve_l=reserve, equivalent_length_m=run+fittings, friction_m=friction,
                          tdh_m=required, residual_bar=residual, bypass_bar=gravity if live else None)


def _evaluate(spec, result: Audit):
    fields(spec, "branches grease water")
    rows = [_branch(b, i, result) for i, b in enumerate(items(spec["branches"], "branches", 48))]
    if not rows:
        raise ValueError("Provide at least one discharge branch")
    _grease(spec["grease"], result)
    _supply(spec["water"], result)
    result.metrics.update(branch_count=len(rows), min_recess_spare_mm=min(r["recess_spare_mm"] for r in rows))
    return dict(branches=rows)


def audit_sanitary_plumbing(spec: dict) -> dict:
    """Screen measured branches, kitchen interceptor and supply paths."""
    return audit("G49", spec, _evaluate)


def _csv(report):
    rows = [["Branch", "Bore_mm", "Run_mm", "Fall_mm", "Recess_spare_mm", "Seal_mm", "Vent", "Unvented_mm",
             "Max_rodding_gap_mm", "Result", "Gate"]]
    for r in report["branches"]:
        status = "CLASH" if any(c["target"].startswith(r["id"]) for c in report["violations"]) else "PASS"
        rows.append([r["id"], *(f"{r[k]:.3f}" for k in ("diameter_mm", "run_mm", "fall_mm", "recess_spare_mm",
                                                         "trap_seal_mm")), r["vent"], f'{r["unvented_mm"]:.3f}',
                     f'{r["max_cleanout_gap_mm"]:.3f}', status, report["status"]])
    return csv_text(rows)


def _station(row, distance, y, scale):
    """Map an access point to its position on the piecewise branch profile."""
    for ((start, level), (end, _)), slope in zip(pairwise(row["profile_mm"]), row["slopes"], strict=True):
        if distance <= end:
            return 235+420*distance/row["run_mm"], y+scale*(level+slope*(distance-start))
    raise ValueError("Station outside the branch")


def _svg(report):
    rows = report["branches"]
    metrics = report["metrics"]
    h = 210+len(rows)*84
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 {h}" width="960" height="{h}" '
             'role="img" font-family="monospace" fill="#163432" font-size="15">',
             '<title>Sanitary riser and branch falls</title>',
             f'<rect width="960" height="{h}" fill="white"/>',
             f'<text x="20" y="28" font-weight="bold">G49 / {report["status"]} · Branch falls in mm · schematic</text>',
             '<text x="20" y="60">Fixture / bore</text><text x="235" y="60">Developed run → stack</text>',
             '<text x="700" y="60">Seal / vent / spare</text>',
             f'<path d="M655 40 V{h-132} m-9 -10 l9 10 9 -10" stroke="#135d70" stroke-width="5" fill="none"/>']
    for i, row in enumerate(rows):
        y = 100+84*i
        tag = row["id"]
        bad = any(c["target"].startswith(tag) for c in report["violations"])
        color = "#9b2e16" if bad else "#126456"
        scale = 31/max(1., max(abs(fall) for _, fall in row["profile_mm"]))
        points = " ".join(f'{235+420*x/row["run_mm"]:.3f},{y+scale*z:.3f}' for x, z in row["profile_mm"])
        parts.extend([
            f'<g id="B{i+1:02d}" data-fall-mm="{row["fall_mm"]}" stroke="{color}" fill="none">',
            f'<path d="M208 {y-13} v22 a9 9 0 0 0 18 0 v-9 h9" stroke-width="3"/>',
            f'<polyline points="{points}" stroke-width="4"/>'])

        for eye in row["cleanouts_mm"]:
            x, v = _station(row, eye, y, scale)
            parts.append(f'<rect class="cleanout" x="{x-4:.3f}" y="{v-4:.3f}" width="8" height="8" '
                         f'stroke-width="2" fill="white" data-station-mm="{eye}"/>')
        if row["vent"] != "none":
            x, v = _station(row, row["unvented_mm"], y, scale)
            parts.append(f'<path class="vent" data-station-mm="{row["unvented_mm"]}" '
                         f'd="M{x:.3f} {v:.3f} V{y-16}" stroke="#135d70" stroke-width="2"/>')
            if row["vent"] == "open":
                parts.append(f'<circle cx="{x:.3f}" cy="{y-16}" r="4" stroke-width="2" fill="white"/>')
            else:
                parts.append(f'<path d="M{x-6:.3f} {y-16} h12" stroke-width="3"/>')
        parts.extend([
            '</g>',
            f'<text x="20" y="{y}" fill="{color}">{tag.upper().replace("_", " ")} · {row["diameter_mm"]:g}</text>',
            f'<text x="20" y="{y+24}">{"CLASH" if bad else "PASS"}</text>',
            f'<text x="244" y="{y+49}">{row["run_mm"]:g} run · {row["fall_mm"]:g} fall</text>',
            f'<text x="700" y="{y}">{row["trap_seal_mm"]:g} · {row["vent"].upper()} · {row["recess_spare_mm"]:g}</text>',
            f'<text x="700" y="{y+24}">{row["unvented_mm"]:g} unvented</text>'])
    parts.extend([
        f'<text x="20" y="{h-94}">Square · cleanout     Circle · open vent     Cap · AAV     Local fall scales</text>',
        f'<text x="20" y="{h-68}">Interceptor ≥ {metrics["retention_volume_l"]:.1f} L · '
        f'Basket spare {metrics["basket_spare_mm"]:.1f} mm · Reserve ≥ {metrics["required_reserve_l"]:.1f} L</text>',
        f'<text x="20" y="{h-42}">Booster TDH {metrics["tdh_m"]:.2f} m · Terminal {metrics["residual_bar"]:.2f} bar</text>',
        f'<text x="20" y="{h-16}">Screening only. Licensed plumber and submitting person to verify before issue.</text>',
        '</svg>'])
    return "\n".join(parts)+"\n"


def render_sanitary_svg(spec: dict) -> str:
    """Draw a schematic with a local profile scale for each branch."""
    report = audit_sanitary_plumbing(spec)
    if "branches" not in report:
        raise ValueError("Valid branch measurements required")
    return _svg(report)


def render_sanitary_csv(spec: dict) -> str:
    """Return the branch measurements and findings as a CSV register."""
    report = audit_sanitary_plumbing(spec)
    if "branches" not in report:
        raise ValueError("Valid branch measurements required")
    return _csv(report)


def compile_sanitary_plumbing(spec, out_svg=None, *, out_csv=None, out_json=None):
    """Write a riser, branch register and/or audit, retaining measured clashes."""
    return issue(audit_sanitary_plumbing(spec), out_json, (out_svg, _svg), (out_csv, _csv))
