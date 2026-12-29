"""G55. Check a measured turning location, safe entry and seated shower controls.

The study uses rectangular, finished room dimensions, an entry along y=0
and a folding seat on the right wall. Local MS 1184 and ISO 21542 review,
occupant fit, actual backing and wet surface evidence remain essential.
"""

from __future__ import annotations

import math

from ._craft import choice, csv_text, fields, flag, issue, items, number
from ._screening import BLUE, INK, RULE, RUST, TEAL, decimal, measured
from ._site_review import NOTICE, Sheet, review, status

CSV_FIELDS = ("Space", "Use", "Turn_diameter_mm", "Turn_margin_mm", "Door_clear_mm", "Threshold_mm",
              "Opening", "Folded_mm", "Seat_height_mm", "Holder_mm", "Mixer_mm", "Grip_mm",
              "Wet_PTV", "Product_class", "Rise_mm", "Run_mm", "Ramp_width_mm", "Bottom_landing_mm",
              "Top_landing_mm", "Left_kerb_mm", "Right_kerb_mm", "Bottom_level", "Top_level", "Space_result", "Gate")
RATINGS = ("R9", "R10", "R11", "R12", "R13")
TURN_RADIUS = 750.


def demo_accessibility_spec():
    """Three finished spaces on one level approach with an external ramp."""
    def room(kind, w, h, turn, fixtures):
        return dict(kind=kind, width_mm=w, depth_mm=h, turn_mm=turn, fixtures_mm=fixtures,
                    door=dict(offset_mm=450, clear_mm=950, opening="sliding", emergency_release=True,
                              threshold_mm=0, bevelled=False, existing=False), shower=None, floor=None)

    bath = room("bathroom", 3000, 2600, [1400, 1320], [[2300, 120, 600, 650], [50, 1880, 580, 650]])
    bath["door"].update(opening="out", clear_mm=900, threshold_mm=8, bevelled=True)
    bath["floor"] = dict(wet_ptv=42, rating="R11", barefoot_verified=True)
    bath["shower"] = dict(
        seat_y_mm=1580, width_mm=500, depth_mm=430, height_mm=465, backed=True, folded_mm=95,
        handheld=True, holder_mm=980, mixer_mm=940,
        bars=dict(form="L", backed=True, diameter_mm=40, wall_gap_mm=55, horizontal_height_mm=780,
                  horizontal_length_mm=700, vertical_bottom_mm=750, vertical_top_mm=1350),
    )
    return dict(rooms=[bath, room("bedroom", 4000, 3500, [1100, 1700], [[2100, 950, 1800, 2200]]),
                       room("corridor", 1850, 3600, [925, 1650], [])],
                ramp=dict(rise_mm=150, run_mm=1950, width_mm=1300, top_landing_mm=1500,
                          bottom_landing_mm=1300, top_level=True, bottom_level=True,
                          left_kerb_mm=100, right_kerb_mm=100))


def _gap(x, y, rect):
    a, b, w, d = rect
    return math.hypot(max(a-x, x-a-w, 0.), max(b-y, y-b-d, 0.))


def _overlap(a, b):
    x, y, w, h = a
    u, v, c, d = b
    return x < u+c and u < x+w and y < v+d and v < y+h


def _shower(raw, width, depth, fixtures, tag, result):
    result.check("SHOWER_SEAT", tag, raw is not None, raw is not None, True,
                 "Show the fold-down shower seat and seated controls.")
    if raw is None:
        return None
    fields(raw, "seat_y_mm width_mm depth_mm height_mm backed folded_mm handheld holder_mm mixer_mm bars")
    y = number(raw["seat_y_mm"])
    w = number(raw["width_mm"], "seat width", minimum=1)
    d, h, folded = (number(raw[k], k) for k in ("depth_mm", "height_mm", "folded_mm"))
    footprint = [width-d, y-w/2, d, w]
    fits = (0 <= y-w/2 and y+w/2 <= depth and d <= width and 0 < folded <= d
            and not any(_overlap(footprint, f) for f in fixtures))
    result.check("SEAT_FIT", tag, fits, footprint, "unobstructed", "Keep the deployed seat clear of fittings.")
    result.between("SEAT_HEIGHT", tag, h, 450, 480, "Set the seat height from finished floor.")
    result.minimum("SEAT_DEPTH", tag, d, 400, "Allow at least 400 mm usable seat depth.")
    result.between("FOLDED_PROJECTION", tag, folded, 1, 150, "Check the folded seat and wheelchair approach.")
    for code, key, note in (("SEAT_BACKING", "backed", "Verify structural support behind the seat."),
                            ("HANDHELD", "handheld", "Provide a reachable handheld shower.")):
        ok = flag(raw, key)
        result.check(code, tag, ok, ok, True, note)
    for key, code in (("holder_mm", "HOLDER_REACH"), ("mixer_mm", "MIXER_REACH")):
        result.between(code, tag, number(raw[key]), 800, 1100, "Position the control within seated reach above floor.")
    bars = fields(raw["bars"], "form backed diameter_mm wall_gap_mm horizontal_height_mm horizontal_length_mm "
                               "vertical_bottom_mm vertical_top_mm")
    form = choice(bars, "form", ("L", "pair", "horizontal", "vertical", "none"))
    result.check("GRAB_FORM", tag, form in ("L", "pair"), form, "L or pair", "Provide horizontal and vertical grips.")
    supported = flag(bars, "backed")
    result.check("GRAB_BACKING", tag, supported, supported, True, "Verify the load path at each grab-bar fixing.")
    for code, key, lo, hi, note in (
        ("GRAB_DIAMETER", "diameter_mm", 35, 45, "Check the graspable diameter."),
        ("KNUCKLE_CLEARANCE", "wall_gap_mm", 50, 75, "Check the clear knuckle gap to the finished wall."),
        ("GRAB_HEIGHT", "horizontal_height_mm", 700, 850, "Review horizontal grip height above floor."),
    ):
        result.between(code, tag, number(bars[key]), lo, hi, note)
    result.minimum("GRAB_LENGTH", tag, number(bars["horizontal_length_mm"]), 600,
                   "Provide continuous horizontal support.")
    low, high = number(bars["vertical_bottom_mm"]), number(bars["vertical_top_mm"])
    result.check("VERTICAL_GRIP", tag, low <= bars["horizontal_height_mm"] and high >= 1200,
                 [low, high], [bars["horizontal_height_mm"], 1200], "Extend the vertical grip through the transfer zone.")
    return [width-folded, y-w/2, folded, w]


def _room(raw, i, result):
    fields(raw, "kind width_mm depth_mm turn_mm fixtures_mm door shower floor")
    kind = choice(raw, "kind", ("bathroom", "toilet", "bedroom", "corridor", "office"))
    bath = kind in ("bathroom", "toilet")
    tag, start = f"R{i+1:02d}", len(result.checks)
    w, d = (number(raw[k], k, minimum=1, maximum=50000) for k in ("width_mm", "depth_mm"))
    x, y = [number(v, "turning centre") for v in items(raw["turn_mm"], "centre", 2)]
    if x > w or y > d:
        raise ValueError("Measure the turning centre inside the room")
    fixtures = []
    for rect in items(raw["fixtures_mm"], "fixtures", 64):
        a, b, u, v = [number(t, "fixture coordinate") for t in items(rect, "fixture", 4)]
        if min(u, v) < 1 or a+u > w or b+v > d:
            raise ValueError("Measure each obstruction within the finished room")
        fixtures.append([a, b, u, v])
    door = fields(raw["door"], "offset_mm clear_mm opening emergency_release threshold_mm bevelled existing")
    offset, clear = number(door["offset_mm"]), number(door["clear_mm"])
    if offset+clear > w:
        raise ValueError("Keep the clear doorway inside the entry wall")
    opening = choice(door, "opening", ("sliding", "out", "in"))
    release = flag(door, "emergency_release")
    result.minimum("DOOR_CLEAR", tag, clear, 850, "Measure the net clear opening with the leaf and hardware installed.")
    narrow = 850 <= clear < 900
    if narrow:
        result.warnings.append(f"{tag} · Aim for a preferred 900 mm clear doorway.")
    if bath:
        result.check("RESCUE_OPENING", tag, opening != "in", opening, "out or sliding",
                     "An inward bathroom door can be blocked by a fall.")
        result.check("EMERGENCY_RELEASE", tag, release, release, True, "Provide outside emergency release.")
    lip = number(door["threshold_mm"])
    bevel = flag(door, "bevelled")
    limit = 20 if flag(door, "existing") else 12
    result.check("THRESHOLD", tag, lip <= limit and (lip == 0 or bevel), [lip, bevel], limit,
                 "Use a flush entry or bevel any permitted rise.")
    wet = rating = seat = None
    if bath:
        floor = fields(raw["floor"], "wet_ptv rating barefoot_verified")
        wet = number(floor["wet_ptv"], "wet pendulum", maximum=200)
        rating = choice(floor, "rating", RATINGS)
        bare = flag(floor, "barefoot_verified")
        result.minimum("WET_PTV", tag, wet, 36, "Verify wet pendulum evidence for the installed finish.")
        result.check("WET_CLASS", tag, RATINGS.index(rating) >= (2 if raw["shower"] else 1),
                     rating, "R11" if raw["shower"] else "R10", "Review product class for the wet zone.")
        result.check("BAREFOOT", tag, bare, bare, True, "Confirm separate wet barefoot suitability.")
        if kind == "bathroom" or raw["shower"] is not None:
            seat = _shower(raw["shower"], w, d, fixtures, tag, result)
    elif raw["shower"] is not None or raw["floor"] is not None:
        raise ValueError("Use a bathroom record for wet rooms")
    obstacles = fixtures+([seat] if seat else [])
    # Door swing is a quarter-disc hinged at the left jamb. Clip the centre
    # to the forward half-plane before measuring distance to the sweep.
    radius = min([x, w-x, y, d-y, *(_gap(x, y, f) for f in obstacles)])
    if opening == "in":
        swing = (max(0., math.hypot(x-offset, y)-clear) if x >= offset
                 else math.hypot(offset-x, max(y-clear, 0.)))
        radius = min(radius, swing)
    approach = [offset, 0, clear, 900]
    entry = d >= 900 and not any(_overlap(approach, f) for f in obstacles)
    result.check("ENTRY_ZONE", tag, entry, entry, True, "Keep the first 900 mm inside the doorway clear.")
    result.minimum("TURN_CIRCLE", tag, 2*radius, 1500, "Move the turning centre or clear the 1,500 mm disc.")
    transfer = None
    if seat:
        shower = raw["shower"]
        transfer = dict(seat_height_mm=shower["height_mm"], mixer_mm=shower["mixer_mm"],
                        holder_mm=shower["holder_mm"], grip_mm=shower["bars"]["diameter_mm"])
    return dict(id=tag, kind=kind, width_mm=w, depth_mm=d, turn_mm=[x, y], fixtures_mm=fixtures,
                opening=opening, transfer=transfer,
                seat_mm=seat, offset_mm=offset, clear_mm=clear, threshold_mm=lip, wet_ptv=wet, rating=rating,
                turn_diameter_mm=2*radius, margin_mm=radius-TURN_RADIUS, status=status(result.checks[start:], narrow))


def _evaluate(spec, result):
    fields(spec, "rooms ramp")
    rooms = [_room(r, i, result) for i, r in enumerate(items(spec["rooms"], "rooms", 32))]
    if not rooms:
        raise ValueError("Supply the measured rooms")
    ramp, ratio = spec["ramp"], None
    if ramp is not None:
        first = len(result.checks)
        fields(ramp, "rise_mm run_mm width_mm top_landing_mm bottom_landing_mm top_level bottom_level "
                     "left_kerb_mm right_kerb_mm")
        rise, run = (number(ramp[k], k, minimum=1) for k in ("rise_mm", "run_mm"))
        ratio = run/rise
        result.minimum("RAMP_GRADE", "ramp", ratio, 12, "Limit the slope to 1:12 or gentler.")
        result.minimum("RAMP_WIDTH", "ramp", number(ramp["width_mm"]), 1200, "Allow 1,200 mm clear width.")
        for end in ("bottom", "top"):
            result.minimum("LANDING_LENGTH", end, number(ramp[end+"_landing_mm"]), 1200, "Provide a clear landing.")
            level = flag(ramp, end+"_level")
            result.check("LEVEL_LANDING", end, level, level, True, "Verify the landing is level.")
        for side in ("left", "right"):
            result.minimum("EDGE_KERB", side, number(ramp[side+"_kerb_mm"]), 100, "Protect the exposed ramp edge.")
        ramp = dict(ramp, status=status(result.checks[first:]))
    result.metrics.update(room_count=len(rooms), minimum_turn_mm=min(r["turn_diameter_mm"] for r in rooms),
                          minimum_door_mm=min(r["clear_mm"] for r in rooms), ramp_ratio=ratio,
                          wet_ptv=min((r["wet_ptv"] for r in rooms if r["wet_ptv"] is not None), default=None))
    return dict(rooms=rooms, ramp=ramp)


def audit_accessibility(spec: dict) -> dict:
    """Review entry, wheelchair turning, seated reach, wet grip and the approach."""
    return review("G55", spec, _evaluate)


def _csv(report):
    rows = [CSV_FIELDS]
    for r in report["rooms"]:
        t = r["transfer"] or {}
        rows.append([r["id"], r["kind"], decimal(r["turn_diameter_mm"]), decimal(r["margin_mm"]),
                     decimal(r["clear_mm"]), decimal(r["threshold_mm"]), r["opening"],
                     decimal(r["seat_mm"][2] if r["seat_mm"] else None),
                     *(decimal(t.get(k)) for k in ("seat_height_mm", "holder_mm", "mixer_mm", "grip_mm")),
                     decimal(r["wet_ptv"]), r["rating"] or "N/A", *([""]*9), r["status"], report["status"]])
    ramp = report["ramp"]
    if ramp:
        rows.append(["A01", "ramp", *([""]*12),
                     *(decimal(ramp[k]) for k in ("rise_mm", "run_mm", "width_mm", "bottom_landing_mm",
                                                   "top_landing_mm", "left_kerb_mm", "right_kerb_mm")),
                     "yes" if ramp["bottom_level"] else "no", "yes" if ramp["top_level"] else "no",
                     ramp["status"], report["status"]])
    return csv_text(rows)


def _svg(report):
    doc = Sheet(report, "Accessible spaces", 1000, 160+285*len(report["rooms"]), full_size=False)
    doc.text(24, 37, doc.title, 22, doc.color)
    ratio = report["metrics"]["ramp_ratio"]
    doc.text(976, 37, "Level approach" if ratio is None else "Ramp   1:"+decimal(ratio), 18, BLUE, "end")
    for i, r in enumerate(report["rooms"]):
        top = 65+285*i
        doc.line(24, top, 976, top, RULE)
        w, d = r["width_mm"], r["depth_mm"]
        cx, cy = r["turn_mm"]
        x1, y1 = min(0, cx-TURN_RADIUS), min(0, cy-TURN_RADIUS)
        x2, y2 = max(w, cx+TURN_RADIUS), max(d, cy+TURN_RADIUS)
        k = min(420/(x2-x1), 235/(y2-y1))
        a, b = 240-(x1+x2)*k/2, top+143-(y1+y2)*k/2
        doc.box(a, b, w*k, d*k, "#f2f6f5")
        for x, y, u, v in r["fixtures_mm"]:
            doc.box(a+x*k, b+y*k, u*k, v*k, "#d3dcd9")
        if r["seat_mm"]:
            x, y, u, v = r["seat_mm"]
            x = max(0, x)
            v = max(0, min(d, y+v)-max(0, y))
            if v:
                doc.box(a+x*k, b+max(0, y)*k, (w-x)*k, v*k, BLUE)
        doc.line(a+r["offset_mm"]*k, b, a+(r["offset_mm"]+r["clear_mm"])*k, b, BLUE, 5)
        x, y = r["turn_mm"]
        color = TEAL if r["margin_mm"] >= 0 else RUST
        doc.circle(a+x*k, b+y*k, TURN_RADIUS*k, "none", color, 2, 'class="turn" data-diameter-mm="1500"')
        doc.text(495, top+55, f'{r["id"]}   ·   {r["kind"]}   /   {r["status"]}', 20, INK)
        doc.text(495, top+97, "Available turning diameter   "+decimal(r["turn_diameter_mm"])+" mm", 17, color)
        doc.text(495, top+138, f'Door   {decimal(r["clear_mm"])} mm   /   {r["opening"]}   /   '
                 f'Lip   {decimal(r["threshold_mm"])} mm')
        if r["rating"]:
            doc.text(495, top+179, f'Wet PTV   {decimal(r["wet_ptv"])}   /   Product   {r["rating"]}')
        t = r["transfer"]
        if t:
            doc.text(495, top+222, f'Seat {decimal(t["seat_height_mm"])}   /   Holder {decimal(t["holder_mm"])}'
                     f'   /   Mixer {decimal(t["mixer_mm"])}   /   Grip Ø{decimal(t["grip_mm"])} mm', 14, BLUE)
        else:
            doc.text(495, top+222, "Circle   1,500 mm   /   Blue   clear opening", 14, BLUE)
    doc.text(24, 130+285*len(report["rooms"]), NOTICE, 13)
    return doc.finish()


def render_accessibility_svg(spec):
    return _svg(measured(audit_accessibility(spec)))


def render_accessibility_csv(spec):
    return _csv(measured(audit_accessibility(spec)))


def compile_accessibility(spec, out_svg=None, *, out_csv=None, out_json=None):
    return issue(audit_accessibility(spec), out_json, (out_svg, _svg), (out_csv, _csv))
