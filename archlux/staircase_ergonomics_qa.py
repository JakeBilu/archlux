"""G56. Measure one finished flight, including both floor build-ups.

Goings are nosing-to-nosing. Radial winders use the developed arc at a
declared offset from the inside edge. Continue to check G40 headroom,
local stair rules, structural restraint and the actual finished assembly.
"""

from __future__ import annotations

import math

from ._craft import choice, csv_text, fields, flag, issue, items, number
from ._screening import BLUE, INK, RULE, RUST, TEAL, decimal, measured
from ._site_review import NOTICE, Sheet, review, status

CSV_FIELDS = ("Step", "Profile", "Rough_rise_mm", "Finish_mm", "Finished_level_mm", "Riser_mm",
              "Going_mm", "Narrow_end_mm", "Stride_mm", "Nosing_mm", "Open_gap_mm", "Nosing_profile",
              "Contrasting", "Slip_resistant", "Step_result", "Gate")
EDGE_FIELDS = "rough_rise_mm open_gap_mm nosing_mm nosing_profile contrasting slip_resistant"


def demo_staircase_spec():
    """A sixteen-riser flight with three consecutive 30-degree winders."""
    def edge(rise):
        return dict(rough_rise_mm=rise, open_gap_mm=0, nosing_mm=18, nosing_profile="rounded",
                    contrasting=True, slip_resistant=True)

    treads = []
    for i in range(15):
        turn = 6 <= i < 9
        treads.append(dict(**edge(180 if i == 0 else 165), finish_mm=15, going_mm=None if turn else 285,
                           winder=dict(inner_radius_mm=245, angle_deg=30) if turn else None))
    return dict(rough_height_mm=2650, lower_finish_mm=30, upper_finish_mm=20, tolerance_mm=3,
                width_mm=1100, walkline_mm=300, treads=treads, landing=edge(160),
                guard=dict(kind="mixed", baluster_gaps_mm=[88, 90, 92], glass_bottom_gaps_mm=[70],
                           glass_post_gaps_mm=[32, 36], triangle_gaps_mm=[135, 140]),
                rail=dict(diameter_mm=42, min_wall_gap_mm=55, continuous=True, heights_mm=[940, 950, 955],
                          bottom_extension_mm=320, top_extension_mm=320))


def _going(tread, offset, tag, result):
    if tread["winder"] is None:
        return number(tread["going_mm"], "finished going", minimum=1, maximum=2000), None
    if tread["going_mm"] is not None:
        raise ValueError("Specify either a radial winder or a straight going")
    winder = fields(tread["winder"], "inner_radius_mm angle_deg")
    radius = number(winder["inner_radius_mm"], "inside radius", maximum=5000)
    angle = math.radians(number(winder["angle_deg"], "sweep angle", minimum=.1, maximum=90))
    narrow = radius*angle
    result.minimum("WINDER_NARROW_END", tag, narrow, 100, "Review the inner arc and child footing.")
    return (radius+offset)*angle, narrow


def _guards(guard, result):
    fields(guard, "kind baluster_gaps_mm glass_bottom_gaps_mm glass_post_gaps_mm triangle_gaps_mm")
    kind = choice(guard, "kind", ("mixed", "balusters", "glass", "solid"))
    maxima = {}
    for key, code, need, limit in (
        ("baluster", "BALUSTER_GAP", kind in ("balusters", "mixed"), 100),
        ("glass_bottom", "GLASS_BOTTOM", kind in ("glass", "mixed"), 100),
        ("glass_post", "GLASS_POST", kind in ("glass", "mixed"), 100),
        ("triangle", "TRIANGLE_THROAT", kind != "solid", 150),
    ):
        gaps = [number(v, "clear aperture") for v in items(guard[key+"_gaps_mm"], key, 512)]
        largest = max(gaps, default=None)
        maxima[key] = largest
        if need or gaps:
            result.check(code, "guard", largest is not None and largest < limit, largest, f"< {limit} mm",
                         f"Measure every {key.replace('_', ' ')} gap and exclude a {limit} mm sphere.")
    return maxima


def _handrail(rail, result):
    fields(rail, "diameter_mm min_wall_gap_mm continuous heights_mm bottom_extension_mm top_extension_mm")
    result.between("RAIL_DIAMETER", "rail", number(rail["diameter_mm"]), 32, 50, "Provide a graspable rail profile.")
    result.minimum("RAIL_CLEARANCE", "rail", number(rail["min_wall_gap_mm"]), 40,
                   "Check continuous finger space at walls and brackets.")
    continuous = flag(rail, "continuous")
    result.check("RAIL_CONTINUITY", "rail", continuous, continuous, True, "Carry support through the flight and bends.")
    heights = [number(v, "rail height", maximum=3000) for v in items(rail["heights_mm"], "pitch heights", 128)]
    if len(heights) < 2:
        raise ValueError("Measure rail height at both ends and all changes of pitch")
    result.check("RAIL_HEIGHT", "rail", min(heights) >= 900 and max(heights) <= 1000,
                 [min(heights), max(heights)], [900, 1000], "Check all rail heights above the pitch line.")
    extensions = [number(rail[side+"_extension_mm"], side+" extension", maximum=5000) for side in ("bottom", "top")]
    for side, value in zip(("bottom", "top"), extensions, strict=True):
        result.minimum("RAIL_EXTENSION", side, value, 300, "Allow a horizontal rail extension at the landing.")
    return dict(heights_mm=heights, extensions_mm=extensions)


def _evaluate(spec, result):
    fields(spec, "rough_height_mm lower_finish_mm upper_finish_mm tolerance_mm width_mm walkline_mm "
                 "treads landing guard rail")
    lower, upper = (number(spec[k], k, maximum=500) for k in ("lower_finish_mm", "upper_finish_mm"))
    height = number(spec["rough_height_mm"], "structural height", minimum=1, maximum=20000)
    tolerance = number(spec["tolerance_mm"], "uniformity tolerance", minimum=3, maximum=5)
    width = number(spec["width_mm"], "clear width", minimum=1, maximum=6000)
    offset = number(spec["walkline_mm"], "walkline offset", maximum=width)
    treads = items(spec["treads"], "intermediate treads", 39)
    if not treads:
        raise ValueError("Provide a flight with at least one intermediate tread")
    rough = run = previous = 0.
    steps, goings = [], []
    winders = 0
    for i, raw in enumerate([*treads, spec["landing"]]):
        last = i == len(treads)
        fields(raw, EDGE_FIELDS if last else EDGE_FIELDS+" finish_mm going_mm winder")
        tag, first = f"S{i+1:02d}", len(result.checks)
        rise = number(raw["rough_rise_mm"], "structural rise", minimum=1, maximum=1000)
        finish = upper if last else number(raw["finish_mm"], "tread build-up", maximum=500)
        rough += rise
        level = rough+finish-lower
        riser = level-previous
        previous = level
        result.between("FINISHED_RISER", tag, riser, 100, 180, "Review finished rise, including both floor build-ups.")
        going = narrow = None
        if not last:
            going, narrow = _going(raw, offset, tag, result)
            goings.append(going)
            winders += narrow is not None
            result.minimum("WALKLINE_GOING", tag, going, 250, "Measure the finished going on the walking line.")
        # The final rise is approached over the preceding tread. The landing
        # contributes no additional horizontal distance to the section.
        stride = 2*riser+goings[-1]
        result.between("BLONDEL", tag, stride, 600, 640, "Bring two finished rises plus one going into 600–640 mm.")
        nose, gap = number(raw["nosing_mm"]), number(raw["open_gap_mm"])
        result.check("NOSING", tag, nose <= 25, nose, 25, "Keep the projecting lip at or below 25 mm.")
        edge = choice(raw, "nosing_profile", ("rounded", "bevelled", "flush", "sharp", "hooked"))
        safe_edge = edge in ("rounded", "bevelled") or (edge == "flush" and nose == 0)
        result.check("NOSING_PROFILE", tag, safe_edge, edge, "rounded, bevelled or flush without projection",
                     "Remove the projecting catch or sharp edge. Verify the actual profile on site.")
        for code, key, message in (("CONTRAST", "contrasting", "Provide a contrasting strip across the nosing."),
                                   ("ANTI_SLIP", "slip_resistant", "Verify the slip-resistant nosing insert.")):
            ok = flag(raw, key)
            result.check(code, tag, ok, ok, True, message)
        result.check("OPEN_RISER", tag, gap < 100, gap, "< 100 mm", "An open riser must exclude a 100 mm sphere.")
        profile = "landing" if last else "winder" if narrow is not None else "straight"
        steps.append(dict(id=tag, profile=profile, x_mm=run, rough_rise_mm=rise, finish_mm=finish,
                          level_mm=level, riser_mm=riser, going_mm=going, narrow_mm=narrow, stride_mm=stride,
                          nosing_mm=nose, nosing_profile=edge, open_gap_mm=gap, contrasting=raw["contrasting"],
                          slip_resistant=raw["slip_resistant"], status=status(result.checks[first:])))
        run += going or 0.
    result.check("FLOOR_CLOSURE", "flight", abs(rough-height) <= 1e-7, rough, height,
                 "Reconcile measured structural rises with the independent floor-to-floor height.")
    if winders:
        result.between("WALKLINE_OFFSET", "flight", offset, 300, min(500, width/2),
                       "Locate the walkline 300–500 mm from the narrow edge and within the inner half.")
    risers = [s["riser_mm"] for s in steps]
    spread = max(risers)-min(risers)
    variance = max(goings)-min(goings)
    for code, delta, key, values in (("RISER_SPREAD", spread, "riser_mm", risers),
                                     ("GOING_SPREAD", variance, "going_mm", goings)):
        ok = delta <= tolerance+1e-7
        result.check(code, "flight", ok, delta, tolerance, "Reconcile the largest and smallest finished dimensions.")
        if not ok:
            extremes = (min(values), max(values))
            for step in steps:
                if step[key] in extremes:
                    step["status"] = "HOLD"
    gaps = _guards(spec["guard"], result)
    handrail = _handrail(spec["rail"], result)
    strides = [s["stride_mm"] for s in steps]
    result.metrics.update(riser_count=len(steps), winder_count=winders, finished_height_mm=previous,
                          run_mm=run, first_riser_mm=risers[0], last_riser_mm=risers[-1],
                          riser_spread_mm=spread, going_spread_mm=variance, stride_min_mm=min(strides),
                          stride_max_mm=max(strides), max_open_gap_mm=max(s["open_gap_mm"] for s in steps),
                          max_guard_gap_mm=max((v for k, v in gaps.items() if k != "triangle" and v is not None), default=0.),
                          max_triangle_mm=gaps["triangle"])
    return dict(steps=steps, rail=handrail, guard_gaps_mm=gaps, lower_finish_mm=lower,
                upper_finish_mm=upper, walkline_mm=offset, tolerance_mm=tolerance)


def audit_staircase(spec: dict) -> dict:
    """Check actual finished levels, winders, nosings, apertures and continuous support."""
    return review("G56", spec, _evaluate)


def _csv(report):
    keys = ("rough_rise_mm", "finish_mm", "level_mm", "riser_mm", "going_mm", "narrow_mm",
            "stride_mm", "nosing_mm", "open_gap_mm")
    rows = [CSV_FIELDS]
    for s in report["steps"]:
        rows.append([s["id"], s["profile"], *(decimal(s[k]) for k in keys), s["nosing_profile"],
                     "yes" if s["contrasting"] else "no", "yes" if s["slip_resistant"] else "no",
                     s["status"], report["status"]])
    return csv_text(rows)


def _svg(report):
    steps, m = report["steps"], report["metrics"]
    bottom, top = report["rail"]["extensions_mm"]
    lo, hi = report["rail"]["heights_mm"][0], report["rail"]["heights_mm"][-1]
    run = m["run_mm"]
    x0 = max(420, bottom+120)
    left = max(2850, x0+run+max(420, top+120))
    peak = max(0, *(s["level_mm"] for s in steps), steps[0]["level_mm"]+lo, steps[-1]["level_mm"]+hi)
    base = peak+460
    foot = base-min(0, *(s["level_mm"]-s["finish_mm"] for s in steps), -report["lower_finish_mm"])
    width, height = left+2130, max(foot+500, 1560+120*len(steps))
    doc = Sheet(report, "Finished stair section", width, height)
    doc.text(90, 132, doc.title, 84, doc.color)
    doc.text(90, 249, f'1:1 mm   /   Developed run {decimal(run)}   /   Rise {decimal(m["finished_height_mm"])}'
             f'   /   Walkline {decimal(report["walkline_mm"])}', 55, BLUE)
    doc.text(left+80, 132, "Tread schedule   /   mm", 82)
    columns = (80, 395, 720, 1045, 1380, 1745)
    for x, label in zip(columns, ("Step", "Rise", "Going", "Build", "2R+G", "Check"), strict=True):
        doc.text(left+x, 294, label, 53, BLUE)
    doc.line(left, 335, width-80, 335, RULE, 4)
    doc.line(x0-330, base, x0, base, INK, 9)
    doc.line(x0-330, base+report["lower_finish_mm"], x0, base+report["lower_finish_mm"], BLUE, 4)
    previous = base
    for i, s in enumerate(steps):
        x, y = x0+s["x_mm"], base-s["level_mm"]
        end = x+(s["going_mm"] or 330)
        color = RUST if s["status"] != "PASS" else BLUE if s["profile"] == "winder" else INK
        nose = min(s["nosing_mm"], end-x)
        face = x+nose
        if nose:
            doc.line(x, previous, face, previous, color, 7)
        dash = ' stroke-dasharray="10 12"' if s["open_gap_mm"] else ""
        doc.line(face, previous, face, y, color, 7, f'class="riser" data-step="{s["id"]}"'+dash)
        doc.line(x, y, end, y, color, 8, f'class="{s["profile"]}" data-step="{s["id"]}"')
        doc.line(x, y+s["finish_mm"], end, y+s["finish_mm"], RULE, 4, 'class="substrate"')
        doc.line(x, y, face, y, RUST if s["status"] == "HOLD" else TEAL, 12, 'class="nose"')
        previous = y
        values = [s["id"], *(decimal(s[k]) for k in ("riser_mm", "going_mm", "finish_mm", "stride_mm")), s["status"]]
        for dx, value in zip(columns, values, strict=True):
            doc.text(left+dx, 438+120*i, value, 51, color)
    a, b = base-steps[0]["level_mm"]-lo, previous-hi
    doc.line(x0-bottom, a, x0, a, BLUE, 10)
    doc.line(x0, a, x0+run, b, BLUE, 10, 'class="rail"')
    doc.line(x0+run, b, x0+run+top, b, BLUE, 10)
    row = 570+120*len(steps)
    doc.line(left+80, row-80, width-80, row-80, RULE, 4)
    doc.text(left+80, row+48, "Full-flight spread   /   mm", 69, BLUE)
    doc.text(left+80, row+158, f'Rise {decimal(m["riser_spread_mm"])}   /   Going {decimal(m["going_spread_mm"])}'
             f'   /   Limit {decimal(report["tolerance_mm"])}', 62)
    doc.text(left+80, row+340, "Largest clear apertures   /   mm", 69, BLUE)
    doc.text(left+80, row+450, f'Guard {decimal(m["max_guard_gap_mm"])}   /   Open rise {decimal(m["max_open_gap_mm"])}'
             f'   /   Triangle {decimal(m["max_triangle_mm"])}', 62)
    doc.text(90, height-280, "Blue treads are winders. Red marks review. Dashed rises are open. Rail joins the end heights.", 54)
    doc.text(90, height-132, NOTICE, 45)
    return doc.finish()


def render_staircase_svg(spec):
    return _svg(measured(audit_staircase(spec)))


def render_staircase_csv(spec):
    return _csv(measured(audit_staircase(spec)))


def compile_staircase(spec, out_svg=None, *, out_csv=None, out_json=None):
    return issue(audit_staircase(spec), out_json, (out_svg, _svg), (out_csv, _csv))
