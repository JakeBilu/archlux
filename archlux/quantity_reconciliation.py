"""G51 physical takeoff. Reconcile a measured plan with its trade schedule.

Rooms are separate, non-overlapping scopes in their own coordinate systems.
All input geometry is in millimetres. Schedule field suffixes fix the units.
Finish returns and skirting returns are measured independently.
"""

from __future__ import annotations

import math
from itertools import pairwise

from ._craft import Audit, audit, choice, count, csv_text, fields, flag, issue, items, length, number
from ._plan_geometry import EPS, _cross, _edges, _inside, _on, _point, _polygon, _sub

TRADES = {
    "wall_finish_m2": ("Wall finish", "m²"),
    "waterproofing_m2": ("Waterproofing", "m²"),
    "skirting_m": ("Skirting", "m"),
    "plaster_ceiling_m2": ("Plaster ceiling", "m²"),
    "l_box_m": ("L-box", "m"),
    "cove_m": ("Cove", "m"),
    "pelmet_m": ("Curtain pelmet", "m"),
    "electrical_pcs": ("Electrical points", "pcs"),
}
CSV_FIELDS = ("Trade", "Unit", "Measured", "Declared", "Difference", "Drift_pct", "Result", "Gate")


def demo_quantity_takeoff_spec() -> dict:
    """One measured wet room with a floating plan origin and two exposed ends."""
    return {
        "rooms": [{
            "polygon_mm": [[0, 0], [4200, 0], [4200, 3000], [0, 3000]],
            "height_mm": 2700,
            "openings": [
                dict(kind="door", edge=0, offset_mm=480, width_mm=900, height_mm=2100,
                     sill_mm=0, reveal_mm=100, verified=True),
                dict(kind="window", edge=1, offset_mm=900, width_mm=1200, height_mm=1000,
                     sill_mm=1000, reveal_mm=80, verified=True),
            ],
            "wet": dict(shower_spans=[dict(edge=2, offset_mm=3000, width_mm=1200),
                                      dict(edge=3, offset_mm=0, width_mm=1200)],
                        shower_height_mm=1800, upturn_mm=300, kerbs=[dict(run_mm=1200, height_mm=150, faces=2)]),
            "built_ins": [dict(footprint_mm=[[3600, 3000], [2000, 3000], [2000, 2500], [3600, 2500]],
                               flush_mm=1600, exposed_returns_mm=1000)],
            "l_box_mm": [[[200, 200], [4000, 200], [4000, 2800]]],
            "cove_mm": [[[300, 300], [3900, 300], [3900, 2700]]],
            "pelmet_mm": [[[4100, 750], [4100, 2250]]],
            "electrical_points_mm": [[2400, 400], [3200, 400], [3200, 2000],
                                      [2200, 2000], [1450, 80], [3700, 2400]],
        }],
        "schedule": dict(wall_finish_m2=36.652, waterproofing_m2=20.88, skirting_m=12.9,
                         plaster_ceiling_m2=12.6, l_box_m=6.4, cove_m=6, pelmet_m=1.5, electrical_pcs=6),
        "warning_pct": 2, "hold_pct": 5,
    }


def _dot(a, b):
    return a[0]*b[0]+a[1]*b[1]


def _area(poly):
    # Translate first to reduce cancellation for small rooms on a large plan.
    return abs(math.fsum(_cross(_sub(a, poly[0]), _sub(b, poly[0])) for a, b in _edges(poly)))/2


def _segment_inside(a, b, poly):
    """Partition at all boundary crossings, including a concave notch or vertex."""
    if not _inside(a, poly) or not _inside(b, poly):
        return False
    u = _sub(b, a)
    squared = _dot(u, u)
    if squared < EPS**2:
        raise ValueError("A measured path needs distinct consecutive points")
    stations = {0., 1.}
    for c, d in _edges(poly):
        v, offset = _sub(d, c), _sub(c, a)
        det = _cross(u, v)
        if abs(det) <= EPS:
            for p in (c, d):
                if _on(p, a, b):
                    stations.add(_dot(_sub(p, a), u)/squared)
            continue
        t, s = _cross(offset, v)/det, _cross(offset, u)/det
        if 0 < t < 1 and -EPS <= s <= 1+EPS:
            stations.add(t)
    for x, y in pairwise(sorted(stations)):
        mid = (x+y)/2
        if not _inside((a[0]+mid*u[0], a[1]+mid*u[1]), poly):
            return False
    return True


def _path_length(raw, room):
    total = 0.
    for strip in items(raw, "paths", 48):
        points = [_point(p) for p in items(strip, "path", 64)]
        if len(points) < 2:
            raise ValueError("Trace at least two points per path")
        for a, b in pairwise(points):
            if not _segment_inside(a, b, room):
                raise ValueError("Keep entire paths in the room")
            total += math.dist(a, b)
    return total


def _span(raw, walls):
    edge = count(raw["edge"], "edge", minimum=0, maximum=len(walls)-1)
    start = number(raw["offset_mm"], "edge offset")
    end = start+length(raw, "width_mm")
    if end > math.dist(*walls[edge])+EPS:
        raise ValueError("A wall span runs beyond its plan edge")
    return edge, start, end


def _openings(raw, walls, height, tag, result):
    area = returns = 0.
    spans, doors = [], []
    for j, item in enumerate(items(raw, "openings", 64)):
        fields(item, "kind edge offset_mm width_mm height_mm sill_mm reveal_mm verified")
        kind = choice(item, "kind", ("door", "window"))
        edge, a, b = _span(item, walls)
        h, sill = length(item, "height_mm"), number(item["sill_mm"], "sill height")
        depth = number(item["reveal_mm"], "reveal depth")
        if h+sill > height or (kind == "door" and sill):
            raise ValueError("Openings must fit the wall and doors must start at the floor")
        if any(edge == k and min(b, y) > max(a, x)+EPS and min(h+sill, top) > max(sill, base)+EPS
               for k, x, y, base, top in spans):
            raise ValueError("Do not deduct overlapping openings")
        spans.append((edge, a, b, sill, h+sill))
        verified = flag(item, "verified")
        result.check("VERIFIED_OPENING", f"{tag} / {kind} {j+1}", verified, verified, True,
                     "Verify the opening before deducting it or counting its reveals.")
        if verified:
            area += (b-a)*h
            returns += depth*(2*h+(b-a)*(1 if kind == "door" else 2))
            if kind == "door":
                doors.append((edge, a, b))
    return area, returns, doors


def _membrane(wet, walls, area, perimeter, height, tag, result):
    if wet is None:
        return dict(shower_m2=0., upturn_m2=0., kerb_m2=0., waterproofing_m2=0.)
    fields(wet, "shower_spans shower_height_mm upturn_mm kerbs")
    spans = []
    for span in items(wet["shower_spans"], "shower spans", 64):
        edge, start, end = _span(fields(span, "edge offset_mm width_mm"), walls)
        if any(edge == k and min(end, b) > max(start, a)+EPS for k, a, b in spans):
            raise ValueError("Mark each shower span only once")
        spans.append((edge, start, end))
    shower = sum(b-a for _, a, b in spans)
    high = number(wet["shower_height_mm"], "shower membrane", maximum=height)
    low = number(wet["upturn_mm"], "perimeter membrane", maximum=height)
    if spans:
        result.minimum("SHOWER_HEIGHT", tag, high, 1800, "Allow the full shower splash-zone height.")
    if perimeter-shower > EPS:
        result.minimum("DRY_UPTURN", tag, low, 300, "Extend the dry-zone membrane up the perimeter.")
    kerb = 0.
    for row in items(wet["kerbs"], "kerbs", 32):
        fields(row, "run_mm height_mm faces")
        kerb += length(row, "run_mm")*length(row, "height_mm")*count(row["faces"], "faces", maximum=2)
    splash, dry = shower*high, max(0., perimeter-shower)*low
    return dict(shower_m2=splash/1e6, upturn_m2=dry/1e6, kerb_m2=kerb/1e6,
                waterproofing_m2=(area+splash+dry+kerb)/1e6)


def _contact(edge, segment):
    """Return shared stations along an edge for collinear segments."""
    a, b = edge
    c, d = segment
    v, span = _sub(b, a), math.dist(a, b)
    if max(abs(_cross(v, _sub(p, a))) for p in (c, d)) > EPS*span:
        return None
    x, y = sorted(_dot(v, _sub(p, a))/span for p in (c, d))
    start, stop = max(x, 0.), min(y, span)
    return (start, stop) if stop > start+EPS else None


def _overlap(left, right):
    """Separating axes of rectangular cabinet footprints. Touching is fine."""
    for a, b in (*_edges(left), *_edges(right)):
        v = _sub(b, a)
        x = [_cross(v, _sub(p, a)) for p in left]
        y = [_cross(v, _sub(p, a)) for p in right]
        if min(max(x), max(y))-max(min(x), min(y)) <= EPS*math.dist(a, b):
            return False
    return True


def _joinery(raw, room, walls, doors, tag, result):
    cabinets = []
    for cabinet in items(raw, "built-ins", 32):
        fields(cabinet, "footprint_mm flush_mm exposed_returns_mm")
        poly = _polygon(cabinet["footprint_mm"])
        if len(poly) != 4 or any(abs(_dot(_sub(poly[i-1], p), _sub(poly[(i+1)%4], p))) > EPS
                                 for i, p in enumerate(poly)):
            raise ValueError("Use rectangular footprints with the back edge first")
        if not all(_segment_inside(a, b, room) for a, b in _edges(poly)):
            raise ValueError("Keep cabinet footprints within the room")
        if any(_overlap(poly, other) for other in cabinets):
            raise ValueError("Cabinet footprints overlap")
        cabinets.append(poly)
    total_flush = total_returns = 0.
    for i, poly in enumerate(cabinets):
        flush = returns = 0.
        for j, side in enumerate(_edges(poly)):
            contact = 0.
            for k, wall in enumerate(walls):
                overlap = _contact(wall, side)
                if not overlap:
                    continue
                a, b = overlap
                if any(k == edge and min(b, y) > max(a, x)+EPS for edge, x, y in doors):
                    raise ValueError("A cabinet overlaps a door opening")
                contact += b-a
            if j == 0 and abs(contact-math.dist(*side)) > EPS:
                raise ValueError("The first cabinet edge must be flush to the wall")
            flush += contact
            if j in (1, 3):
                shared = 0.
                for n, other in enumerate(cabinets):
                    if i == n:
                        continue
                    for edge in _edges(other):
                        overlap = _contact(side, edge)
                        if overlap:
                            shared += overlap[1]-overlap[0]
                returns += max(0., math.dist(*side)-contact-shared)
        for key, value, code in (("flush_mm", flush, "CABINET_SPAN"),
                                 ("exposed_returns_mm", returns, "SKIRTING_RETURNS")):
            declared = number(raw[i][key], key)
            result.check(code, f"{tag} / cabinet {i+1}", abs(declared-value) <= .1+EPS, declared, value,
                         "Trace wall contact and exposed ends from the cabinet footprint within 0.1 mm.")
        total_flush += flush
        total_returns += returns
    return total_flush, total_returns


def _room(raw, i, result):
    fields(raw, "polygon_mm height_mm openings wet built_ins l_box_mm cove_mm pelmet_mm electrical_points_mm")
    tag = f"R{i+1:02d}"
    poly = _polygon(raw["polygon_mm"])
    walls = list(_edges(poly))
    height = number(raw["height_mm"], "room height", minimum=1)
    area = _area(poly)
    if area < 1:
        raise ValueError("Measure a nonzero usable room polygon")
    perimeter = sum(math.dist(a, b) for a, b in walls)
    gross = perimeter*height
    deduct, reveals, doors = _openings(raw["openings"], walls, height, tag, result)
    membrane = _membrane(raw["wet"], walls, area, perimeter, height, tag, result)
    flush, returns = _joinery(raw["built_ins"], poly, walls, doors, tag, result)
    gaps = sum(b-a for _, a, b in doors)
    points = [_point(p) for p in items(raw["electrical_points_mm"], "electrical points", 500)]
    if any(not _inside(p, poly) for p in points):
        raise ValueError("Electrical points must be inside the measured room")
    return dict(id=tag, floor_m2=area/1e6, perimeter_m=perimeter/1000, gross_wall_m2=gross/1e6,
                openings_m2=deduct/1e6, reveals_m2=reveals/1e6, door_clear_m=gaps/1000,
                flush_m=flush/1000, exposed_returns_m=returns/1000,
                wall_finish_m2=(gross-deduct+reveals)/1e6, **membrane,
                skirting_m=max(0., perimeter-gaps-flush+returns)/1000, plaster_ceiling_m2=area/1e6,
                l_box_m=_path_length(raw["l_box_mm"], poly)/1000, cove_m=_path_length(raw["cove_mm"], poly)/1000,
                pelmet_m=_path_length(raw["pelmet_mm"], poly)/1000, electrical_pcs=len(points))


def _evaluate(spec, result: Audit):
    fields(spec, "rooms schedule warning_pct hold_pct")
    warning = number(spec.get("warning_pct", 2), "warning threshold", maximum=100)
    hold = number(spec.get("hold_pct", 5), "hold threshold", maximum=100)
    if warning >= hold:
        raise ValueError("The warning threshold must be below the hold threshold")
    schedule = fields(spec["schedule"], " ".join(TRADES))
    rooms = [_room(r, i, result) for i, r in enumerate(items(spec["rooms"], "rooms", 64))]
    if not rooms:
        raise ValueError("Trace at least one room")
    rows = []
    for key, (label, unit) in TRADES.items():
        measured = sum(r[key] for r in rooms)
        declared = (count(schedule[key], label, minimum=0, maximum=1_000_000) if unit == "pcs"
                    else number(schedule[key], label, maximum=1e9))
        difference = declared-measured
        # A nonzero declaration with no measured scope is a hold, never infinity.
        drift = 100*abs(difference)/measured if measured else (None if declared else 0.)
        state = ("HOLD" if drift is None or drift > hold+1e-9 else
                 "WARN" if drift > warning+1e-9 else "PASS")
        if state == "WARN":
            result.warnings.append(f"{label} differs by {drift:.2f}% from the drawing.")
        result.check("SCHEDULE_DRIFT", label, state != "HOLD", drift, hold,
                     f"Reconcile the declared {label.lower()} with the measured {unit}.")
        rows.append(dict(key=key, trade=label, unit=unit, measured=measured, declared=declared,
                         difference=difference, drift_pct=drift, status=state))
        result.metrics[key] = measured
    result.metrics.update(room_count=len(rooms), warning_count=len(result.warnings),
                          hold_count=sum(r["status"] == "HOLD" for r in rows),
                          max_drift_pct=max((r["drift_pct"] for r in rows), default=0.)
                          if all(r["drift_pct"] is not None for r in rows) else None)
    return dict(rooms=rooms, reconciliation=rows, warning_pct=warning, hold_pct=hold)


def audit_quantity_reconciliation(spec: dict) -> dict:
    """Return comparisons, room arithmetic and independent hold and warning states."""
    report = audit("G51", spec, _evaluate)
    if report["status"] != "INVALID_SPEC":
        report["status"] = "HOLD" if report["violations"] else "WARN" if report["warnings"] else "PASS"
    return report


def _checked(spec):
    report = audit_quantity_reconciliation(spec)
    if "reconciliation" not in report:
        raise ValueError("Valid geometry and schedule required")
    return report


def _value(n):
    if n is None:
        return "N/A"
    return f"{n:.6f}".rstrip("0").rstrip(".") if abs(n) >= .0000005 else "0"


def _table(report):
    rows = [CSV_FIELDS]
    for row in report["reconciliation"]:
        rows.append([row["trade"], row["unit"], *(_value(row[k]) for k in
                     ("measured", "declared", "difference", "drift_pct")), row["status"], report["status"]])
    return rows


def _csv(report):
    return csv_text(_table(report))


def render_quantity_csv(spec: dict) -> str:
    """Export measured and declared quantities with signed differences."""
    return _csv(_checked(spec))


def _svg(report):
    lines = ['<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="498" viewBox="0 0 1100 498" '
             'role="img" fill="#163432" font-family="monospace" font-size="15">',
             '<title>G51 · Measured and declared quantities</title>',
             '<rect width="1100" height="498" fill="white"/>',
             f'<text x="20" y="36" font-size="22" font-weight="bold">G51 / {report["status"]} · Trade quantities</text>']
    for i, row in enumerate(_table(report)):
        y = 85+i*45
        color = {"HOLD": "#9b2e16", "WARN": "#825126"}.get(row[-2], "#163432")
        lines.append(f'<path d="M20 {y-27}H1080" stroke="#c8d3cf"/>')
        for x, value in zip((20, 210, 280, 415, 550, 685, 855, 975), row, strict=True):
            if value == "Drift_pct":
                value = "Drift (%)"
            lines.append(f'<text x="{x}" y="{y}" fill="{color}">{value}</text>')
    lines.append('</svg>')
    return "\n".join(lines)+"\n"


def render_quantity_svg(spec: dict) -> str:
    """Export a standalone reconciliation table."""
    return _svg(_checked(spec))


def compile_quantity_reconciliation(spec, out_csv=None, *, out_svg=None, out_json=None):
    """Export measured schedules even when differences need review."""
    return issue(audit_quantity_reconciliation(spec), out_json, (out_csv, _csv), (out_svg, _svg))
