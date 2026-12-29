"""G57. Physical defect register, measured retests and plan pin placement.

Only synthetic room codes, fixed categories and measured evidence are
accepted. A declared closure never cancels a failed inspection.
"""

from __future__ import annotations

import math

from ._craft import choice, count, csv_text, fields, issue, items, number
from ._screening import BLUE, INK, RULE, RUST, TEAL, decimal, measured
from ._site_review import NOTICE, Sheet, review

ROOMS = ("bathroom", "bedroom", "living", "kitchen", "entrance", "corridor", "office", "stair", "balcony",
         "pantry", "lobby", "utility", "terrace", "dining", "store")
TRADES = ("waterproofing", "tiling", "joinery", "electrical", "painting", "hardware", "plaster")
SEVERITIES = ("critical", "major", "cosmetic")
STATES = ("open", "rectified", "verified_closed")
ZONES = ("standard", "traffic_corner", "shower_floor")
MEASURES = ("duration_hours", "residual_pond_depth_mm", "soffit_moisture_delta_pct", "zone",
            "hollow_area_pct_per_tile", "step_mm", "skew_mm", "trip_1x_ms", "trip_5x_ms")
CSV_FIELDS = ("ID", "Room", "X_mm", "Y_mm", "Trade", "Severity", "Status", *MEASURES, "Retest", "Result", "Gate")
PIN_RADIUS = 98
PIN_PITCH = 232


def demo_handover_punchlist_spec():
    """One wet room, the entrance and living area after independent verification."""
    def pin(i, room, x, y, trade, severity, test):
        return dict(id=i, room=room, x_mm=x, y_mm=y, trade=trade, severity=severity, status="verified_closed", test=test)

    return dict(
        rooms=[dict(kind="bathroom", bounds_mm=[0, 0, 2800, 2600]),
               dict(kind="entrance", bounds_mm=[0, 2600, 2800, 1900]),
               dict(kind="living", bounds_mm=[2800, 0, 4400, 4500])],
        limits=dict(ponding_hours=24, pond_depth_mm=2, trip_ms=40),
        pins=[
            pin(1, "R01", 1190, 1380, "waterproofing", "critical",
                dict(duration_hours=48, residual_pond_depth_mm=1, soffit_moisture_delta_pct=0)),
            pin(2, "R01", 1320, 1430, "tiling", "major", dict(zone="shower_floor", hollow_area_pct_per_tile=0)),
            pin(3, "R03", 6150, 1000, "joinery", "major", dict(step_mm=.8, skew_mm=1)),
            pin(4, "R02", 680, 3270, "electrical", "critical", dict(trip_1x_ms=32, trip_5x_ms=18)),
            pin(5, "R03", 5200, 3370, "painting", "cosmetic", None),
        ],
    )


def _rooms(spec):
    rooms = {}
    for i, raw in enumerate(items(spec["rooms"], "plan spaces", 48)):
        fields(raw, "kind bounds_mm")
        kind = choice(raw, "kind", ROOMS)
        x, y, w, h = [number(v, "measured bounds", maximum=100000) for v in items(raw["bounds_mm"], "space", 4)]
        if min(w, h) < 400:
            raise ValueError("Use measured rooms at least 400 mm across")
        for space in rooms.values():
            a, b, u, v = space["bounds_mm"]
            if x < a+u and x+w > a and y < b+v and y+h > b:
                raise ValueError("Use distinct rooms without overlapping interiors")
        tag = f"R{i+1:02d}"
        rooms[tag] = dict(id=tag, kind=kind, bounds_mm=[x, y, w, h])
    if not rooms:
        raise ValueError("Measure at least one room")
    return rooms


def _inspection(trade, test, limits, tag, result):
    if trade not in TRADES[:4]:
        if test is not None:
            raise ValueError("Use a visual inspection only for a finish or hardware pin")
        return "visual", {}
    if test is None:
        result.check("TEST_MISSING", tag, False, None, trade, "Record a measured retest before closing this item.")
        return "missing", {}
    start = len(result.checks)
    if trade == "waterproofing":
        fields(test, "duration_hours residual_pond_depth_mm soffit_moisture_delta_pct")
        duration = number(test["duration_hours"], "hold time", maximum=1000)
        depth = number(test["residual_pond_depth_mm"], "residual depth")
        delta = number(test["soffit_moisture_delta_pct"], "soffit change", minimum=-100, maximum=100)
        result.minimum("POND_DURATION", tag, duration, limits["ponding_hours"], "Reconcile the full recorded hold time.")
        result.check("POND_DEPTH", tag, depth <= limits["pond_depth_mm"], depth, limits["pond_depth_mm"],
                     "Investigate standing water after draining.")
        result.check("SOFFIT_CHANGE", tag, delta == 0, delta, 0, "Verify zero change in the soffit moisture readings.")
    elif trade == "tiling":
        fields(test, "zone hollow_area_pct_per_tile")
        zone = choice(test, "zone", ZONES)
        hollow = number(test["hollow_area_pct_per_tile"], "hollow area", maximum=100)
        maximum = 5 if zone == "standard" else 0
        result.check("TILE_HOLLOW", tag, hollow <= maximum, hollow, maximum,
                     "Check each tile separately. Shower floors and traffic corners need full contact.")
    elif trade == "joinery":
        fields(test, "step_mm skew_mm")
        for key, code in (("step_mm", "REVEAL_STEP"), ("skew_mm", "REVEAL_SKEW")):
            value = number(test[key], key, minimum=-10000, maximum=10000)
            result.check(code, tag, abs(value) <= 1.5, value, "±1.5 mm", "Check signed joinery deviation at the reveal.")
    else:
        fields(test, "trip_1x_ms trip_5x_ms")
        for key, code in (("trip_1x_ms", "RCD_1X"), ("trip_5x_ms", "RCD_5X")):
            value = test[key]
            if value is not None:
                value = number(value, key, maximum=10000)
            result.check(code, tag, value is not None and 0 < value <= limits["trip_ms"], value, limits["trip_ms"],
                         "Obtain a valid trip-time record from the competent electrical person.")
    passed = all(r["passed"] for r in result.checks[start:])
    return "pass" if passed else "fail", {k: test[k] for k in MEASURES if k in test}


def _pin(raw, rooms, limits, result):
    fields(raw, "id x_mm y_mm room trade severity status test")
    index = count(raw["id"], "pin number", maximum=9999)
    tag = f"P{index:02d}"
    room = choice(raw, "room", rooms)
    trade = choice(raw, "trade", TRADES)
    severity, state = choice(raw, "severity", SEVERITIES), choice(raw, "status", STATES)
    x, y = number(raw["x_mm"]), number(raw["y_mm"])
    a, b, w, h = rooms[room]["bounds_mm"]
    if not (a <= x <= a+w and b <= y <= b+h):
        raise ValueError("Locate every measured pin in its declared room")
    retest, readings = _inspection(trade, raw["test"], limits, tag, result)
    closed = state == "verified_closed"
    serious = severity != "cosmetic"
    result.check("VERIFIED_CLOSURE", tag, closed or not serious, state, "verified_closed" if serious else "tracked",
                 "Require independent verification after rectifying a major or critical item.")
    if not serious and not closed:
        result.warnings.append(f"{tag} · Keep the cosmetic item on the closeout register.")
    passed = retest in ("pass", "visual")
    outcome = "HOLD" if not passed or (serious and not closed) else "PASS" if closed else "WARN"
    return dict(id=index, room=room, x_mm=x, y_mm=y, trade=trade, severity=severity, status=state,
                retest=retest, readings=readings, result=outcome)


def _candidates(x, y, width, room):
    # Walk concentric square rings before using the reserved gutter. All
    # candidates stay on the metric grid relative to the measured point.
    a, b, w, h = room
    for ring in range(5):
        for j in range(-ring, ring+1):
            for i in range(-ring, ring+1):
                if max(abs(i), abs(j)) != ring:
                    continue
                u, v = x+i*PIN_PITCH, y+j*PIN_PITCH
                if a+PIN_RADIUS <= u <= a+w-PIN_RADIUS and b+PIN_RADIUS <= v <= b+h-PIN_RADIUS:
                    yield u, v
    # This column is separated from every on-plan circle. It can never
    # run out of space, including when all defects share one coordinate.
    row = 0
    while True:
        yield width+PIN_PITCH, 120+PIN_PITCH*row
        row += 1


def _place(rooms, pins):
    boxes = [room["bounds_mm"] for room in rooms.values()]
    width = max(x+w for x, _, w, _ in boxes)
    height = max(y+h for _, y, _, h in boxes)
    placed = []
    for pin in pins:
        x, y = pin["x_mm"], pin["y_mm"]
        for u, v in _candidates(x, y, width, rooms[pin["room"]]["bounds_mm"]):
            if any(math.hypot(u-a, v-b) < PIN_PITCH for a, b in placed):
                continue
            if any(a-100 < u < a+320 and b-100 < v < b+250 for a, b, _, _ in boxes):
                continue
            if any((q["x_mm"], q["y_mm"]) != (x, y) and
                   math.hypot(u-q["x_mm"], v-q["y_mm"]) < PIN_RADIUS+20 for q in pins):
                continue
            pin["label_mm"] = [u, v]
            placed.append((u, v))
            break
    return [max(width, max(u for u, _ in placed)+PIN_RADIUS), max(height, max(v for _, v in placed)+PIN_RADIUS)]


def _evaluate(spec, result):
    fields(spec, "rooms limits pins")
    rules = fields(spec["limits"], "ponding_hours pond_depth_mm trip_ms")
    limits = dict(ponding_hours=number(rules["ponding_hours"], "ponding hours", minimum=24, maximum=48),
                  pond_depth_mm=number(rules["pond_depth_mm"], "depth limit", minimum=2, maximum=3),
                  trip_ms=number(rules["trip_ms"], "trip screen", minimum=30, maximum=40))
    rooms = _rooms(spec)
    rows = items(spec["pins"], "snag pins", 128)
    if not rows:
        raise ValueError("Provide measured inspections before assessing closeout")
    keys = [count(p["id"], "pin number", maximum=9999) for p in rows]
    if len(set(keys)) != len(keys):
        raise ValueError("Use a unique positive number for each snag pin")
    pins = [_pin(p, rooms, limits, result) for p in sorted(rows, key=lambda p: p["id"])]
    extent = _place(rooms, pins)
    pending = {sev: sum(p["severity"] == sev and p["result"] != "PASS" for p in pins) for sev in SEVERITIES}
    verified = sum(p["result"] == "PASS" for p in pins)
    result.metrics.update(pin_count=len(pins), verified_count=verified, closure_pct=100*verified/len(pins),
                          critical_pending=pending["critical"], major_pending=pending["major"],
                          cosmetic_pending=pending["cosmetic"], failed_retests=sum(p["retest"] in ("fail", "missing")
                                                                                 for p in pins),
                          blocking_count=sum(p["result"] == "HOLD" for p in pins))
    return dict(rooms=list(rooms.values()), pins=pins, limits=limits, extent_mm=extent)


def audit_handover_punchlist(spec: dict) -> dict:
    """Locate each pin, screen its physical evidence and reconcile verification."""
    return review("G57", spec, _evaluate)


def _csv(report):
    rows = [CSV_FIELDS]
    for pin in report["pins"]:
        test = pin["readings"]
        values = [test.get(k, "") if k == "zone" else decimal(test[k]) if k in test else "" for k in MEASURES]
        rows.append([pin["id"], pin["room"], decimal(pin["x_mm"]), decimal(pin["y_mm"]), pin["trade"],
                     pin["severity"], pin["status"], *values, pin["retest"], pin["result"], report["status"]])
    return csv_text(rows)


def _evidence(pin):
    t = pin["readings"]
    if pin["retest"] == "missing":
        return "Awaiting retest"
    if pin["trade"] == "waterproofing":
        return (f'{decimal(t["duration_hours"])} h   /   Residual {decimal(t["residual_pond_depth_mm"])} mm'
                f'   /   Soffit {decimal(t["soffit_moisture_delta_pct"])}%')
    if pin["trade"] == "tiling":
        return f'{t["zone"].replace("_", " ")}   /   Hollow {decimal(t["hollow_area_pct_per_tile"])}%'
    if pin["trade"] == "joinery":
        return f'Step {decimal(t["step_mm"])} mm   /   Skew {decimal(t["skew_mm"])} mm'
    if pin["trade"] == "electrical":
        return f'1× {decimal(t["trip_1x_ms"])} ms   /   5× {decimal(t["trip_5x_ms"])} ms'
    return "Visual inspection"


def _svg(report):
    pins, rooms, m = report["pins"], report["rooms"], report["metrics"]
    w, h = report["extent_mm"]
    left = max(1500, w+300)
    width = left+3900
    key_y = 940+len(pins)*155
    evidence_y = key_y+len(rooms)*120+160
    height = max(970+h, evidence_y+len(pins)*145+520)
    doc = Sheet(report, "Handover closeout", width, height)
    doc.text(120, 200, doc.title, 110, doc.color)
    doc.text(120, 402, f'1:1 mm   /   {m["verified_count"]} of {len(pins)} verified   /   '
             f'{m["blocking_count"]} blocking   /   {m["failed_retests"]} failed or missing retests', 76, BLUE)
    for room in rooms:
        x, y, a, b = room["bounds_mm"]
        doc.box(120+x, 590+y, a, b, "none", INK, 12, f'class="room" data-room="{room["id"]}"')
        doc.text(160+x, 698+y, room["id"], 83, BLUE)
    for p in pins:
        x, y = p["x_mm"]+120, p["y_mm"]+590
        a, b = p["label_mm"]
        if [a, b] != [p["x_mm"], p["y_mm"]]:
            doc.line(x, y, 120+a, 590+b, INK, 6, 'class="leader"')
        doc.circle(x, y, 15, INK, INK, 1, f'class="anchor" data-id="{p["id"]}"')
    columns = (80, 380, 810, 1720, 2440, 3380)
    for dx, name in zip(columns, ("Pin", "Room", "Trade", "Severity", "Status", "Review"), strict=True):
        doc.text(left+dx, 675, name, 82, BLUE)
    doc.line(left+80, 731, width-110, 731, RULE, 5)
    for i, p in enumerate(pins):
        a, b = p["label_mm"]
        color = TEAL if p["result"] == "PASS" else RUST if p["result"] == "HOLD" else "#915306"
        doc.circle(120+a, 590+b, PIN_RADIUS, color, "#FFFFFF", 5, f'class="pin" data-id="{p["id"]}"')
        doc.text(120+a, 611+b, p["id"], 62, "#FFFFFF", "middle", 'class="pin-label"')
        for dx, k in zip(columns, ("id", "room", "trade", "severity", "status", "result"), strict=True):
            doc.text(left+dx, 852+155*i, str(p[k]).replace("_", " "), 86, color)
    for i, room in enumerate(rooms):
        doc.text(left+80, key_y+i*120, room["id"]+"   /   "+room["kind"], 78)
    doc.line(left+80, evidence_y-145, width-110, evidence_y-145, RULE, 5)
    doc.text(left+80, evidence_y, "Retest evidence", 96, BLUE)
    for i, pin in enumerate(pins):
        row_y = evidence_y+190+145*i
        doc.text(left+80, row_y, pin["id"], 85)
        doc.text(left+380, row_y, _evidence(pin), 82)
        doc.text(left+3380, row_y, pin["retest"], 82, RUST if pin["retest"] in ("missing", "fail") else TEAL)
    doc.text(120, height-145, NOTICE, 58)
    return doc.finish()


def render_handover_punchlist_svg(spec):
    return _svg(measured(audit_handover_punchlist(spec)))


def render_handover_punchlist_csv(spec):
    return _csv(measured(audit_handover_punchlist(spec)))


def compile_handover_punchlist(spec, out_svg=None, *, out_csv=None, out_json=None):
    return issue(audit_handover_punchlist(spec), out_json, (out_svg, _svg), (out_csv, _csv))
