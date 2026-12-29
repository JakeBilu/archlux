"""G54 renovation screening. No member design or authority approval.

Measure masonry on each independent baseline and imposed additions on local
slab rectangles. A Professional Engineer must establish the real load path,
capacity, shoring sequence and bearing details before any demolition.
"""

from __future__ import annotations

from itertools import pairwise

from ._craft import choice, csv_text, fields, flag, issue, items, length, number
from ._screening import BLUE, INK, RULE, RUST, TEAL, Drawing, decimal, measured, screen

LINTELS = {"rc": (200, 12), "steel": (150, 20)}
LOAD_KINDS = ("stone_island", "bathtub", "timber_platform", "cement_platform", "skylight_kerb",
              "aquarium", "jacuzzi")
ENVELOPES = {"residential": 1.5, "office": 2.5, "roof": .75}
CSV_FIELDS = ("Item", "Type", "Length_mm", "Removed_mm", "Span_mm", "Bearing_L_mm", "Bearing_R_mm", "Depth_mm",
              "Soffit_mm", "Area_m2", "Delta_kN", "Peak_kN_m2", "Limit_kN_m2", "Result", "Gate")
EPS = 1e-8


def demo_structural_screening_spec():
    """Two internal baselines, an untouched party wall and a suspended floor."""
    def wall(length_mm, party=False):
        return dict(length_mm=length_mm, party=party, load_bearing=False, pier_faces_mm=[0, length_mm],
                    voids_mm=[], removals_mm=[], openings=[])

    a, b, c = wall(8000), wall(6000), wall(4000, True)
    a["openings"] = [dict(start_mm=2300, span_mm=1800, material="rc", depth_mm=200,
                          bearing_left_mm=200, bearing_right_mm=200, top_mm=2400)]
    b["removals_mm"] = [[2100, 3000]]
    b["voids_mm"] = [[4300, 5200]]
    return {
        "walls": [a, b, c], "major_pct": 25,
        "slabs": [dict(width_mm=6000, length_mm=4500, suspended=True, use="residential",
                       allowance_kn_m2=1.5, loads=[
                           dict(kind="stone_island", footprint_mm=[500, 700, 2400, 1000],
                                dry_kg=300, water_l=0, users_kg=0, removed_kg=40),
                           dict(kind="bathtub", footprint_mm=[3400, 2200, 1900, 1000],
                                dry_kg=55, water_l=150, users_kg=75, removed_kg=15),
                       ])],
    }


def _merge(intervals):
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(end, merged[-1][1])
        else:
            merged.append([start, end])
    return merged


def _intervals(raw, extent):
    intervals = []
    for pair in items(raw, "masonry intervals", 64):
        a, b = [number(station, "wall station", maximum=extent) for station in items(pair, "interval", 2)]
        if b <= a:
            raise ValueError("Give each wall interval increasing start and end stations")
        intervals.append([a, b])
    return _merge(intervals)


def _solid(extent, gaps):
    return [[a, b] for a, b in zip([0., *(p[1] for p in gaps)], [*(p[0] for p in gaps), extent], strict=True) if b > a]


def _lintel(raw, tag, retained, piers, result):
    start, span = raw["start_mm"], raw["span_mm"]
    end = start+span
    material = choice(raw, "material", LINTELS)
    depth = number(raw["depth_mm"], "lintel depth")
    bearing = [number(raw[key], key) for key in ("bearing_left_mm", "bearing_right_mm")]
    top = length(raw, "top_mm")
    # Only contiguous masonry immediately beside the clear span counts.
    left = max((start-a for a, b in retained if abs(b-start) <= EPS), default=0.)
    right = max((b-end for a, b in retained if abs(a-end) <= EPS), default=0.)
    for x in piers:
        if x <= start:
            left = min(left, start-x)
        elif x >= end:
            right = min(right, x-end)
        else:
            left = right = 0.
    minimum, divisor = LINTELS[material]
    minimum = max(minimum, 200 if span > 2400 else 150)
    first = len(result.checks)
    result.minimum("LINTEL_BEARING", tag, min(bearing), minimum,
                   "Provide the minimum retained end bearing on both sides.")
    result.minimum("BEARING_SUPPORT", tag, min(left-bearing[0], right-bearing[1]), 0,
                   "Locate both bearing seats entirely on retained masonry.")
    result.minimum("NIB_STABILITY", tag, min(left, right), 300,
                   "Review short returns beside openings and structural piers with the PE.")
    result.minimum("LINTEL_DEPTH", tag, depth, span/divisor,
                   "Confirm member depth, load transfer and deflection with a PE.")
    result.minimum("CLEAR_HEADROOM", tag, top-depth, 2100,
                   "Allow 2,100 mm to the underside of the lintel from the finished floor.")
    return dict(id=tag, material=material, start_mm=start, span_mm=span, depth_mm=depth,
                bearing_left_mm=bearing[0], bearing_right_mm=bearing[1],
                retained_left_mm=left, retained_right_mm=right, required_bearing_mm=minimum,
                required_depth_mm=span/divisor, soffit_mm=top-depth,
                status="PASS" if all(c["passed"] for c in result.checks[first:]) else "HOLD")


def _wall(raw, i, result):
    fields(raw, "length_mm party load_bearing pier_faces_mm voids_mm removals_mm openings")
    tag = f"W{i+1:02d}"
    first = len(result.checks)
    extent = number(raw["length_mm"], "baseline", minimum=1)
    party, bearing = flag(raw, "party"), flag(raw, "load_bearing")
    piers = sorted({number(p, "pier face", maximum=extent) for p in items(raw["pier_faces_mm"], "piers", 48)})
    voids = _intervals(raw["voids_mm"], extent)
    requests = _intervals(raw["removals_mm"], extent)
    spans = []
    for op in items(raw["openings"], "proposed openings", 32):
        fields(op, "start_mm span_mm material depth_mm bearing_left_mm bearing_right_mm top_mm")
        start = number(op["start_mm"], "opening start")
        end = start+number(op["span_mm"], "opening span", minimum=1)
        if end > extent or any(max(a, start) < min(b, end) for a, b in spans):
            raise ValueError("Keep clear spans separate and inside the wall")
        spans.append([start, end])
    masonry = _solid(extent, voids)
    existing = sum(b-a for a, b in masonry)
    if not existing:
        raise ValueError("A wall must contain existing masonry")
    cuts = _merge(requests+spans)
    removed = [[max(a, x), min(b, y)] for a, b in masonry for x, y in cuts if max(a, x) < min(b, y)]
    retained = _solid(extent, _merge(voids+cuts))
    demolished = sum(b-a for a, b in removed)
    nearest = min((max(a-x, x-b, 0.) for x in piers for a, b in removed), default=None)
    result.check("PARTY_WALL", tag, not (party and demolished), demolished if party else 0., 0,
                 "Stop party-wall alteration for PE and municipal PBT submission.")
    result.check("LOAD_PATH", tag, not (bearing and demolished), demolished if bearing else 0., 0,
                 "Do not remove a load-bearing wall without structural design and PBT review.")
    result.check("PIER_CLEARANCE", tag, nearest is None or nearest >= 300-EPS, nearest, 300,
                 "Keep demolition 300 mm from the structural pier face or refer to PE and PBT.")
    lintels = [_lintel(op, f"{tag}-L{j+1:02d}", retained, piers, result) for j, op in enumerate(raw["openings"])]
    # A short intervening pier cannot be counted twice as independent seating.
    ordered = sorted(lintels, key=lambda item: item["start_mm"])
    for left, right in pairwise(ordered):
        gap = right["start_mm"]-left["start_mm"]-left["span_mm"]
        required = left["bearing_right_mm"]+right["bearing_left_mm"]
        result.minimum("SHARED_BEARING", tag, gap, required, "Separate adjacent lintel bearing seats on the same nib.")
    return dict(id=tag, length_mm=extent, party=party, existing_mm=existing, demolished_mm=demolished,
                voids_mm=voids, removed_mm=removed, retained_mm=retained, pier_faces_mm=piers,
                pier_clearance_mm=nearest, lintels=lintels,
                status="PASS" if all(c["passed"] for c in result.checks[first:]) else "HOLD")


def _load(raw, width, length_mm, tag):
    fields(raw, "kind footprint_mm dry_kg water_l users_kg removed_kg")
    kind = choice(raw, "kind", LOAD_KINDS)
    x, y, w, h = [number(t, "load footprint") for t in items(raw["footprint_mm"], "footprint", 4)]
    if min(w, h) < 1 or x+w > width or y+h > length_mm:
        raise ValueError("Supply a positive load footprint within the slab")
    dry, water, users, removed = [number(raw[k], k) for k in ("dry_kg", "water_l", "users_kg", "removed_kg")]
    if dry+water+users <= 0:
        raise ValueError("Enter measured added mass, contents and occupancy")
    delta = (dry+water+users-removed)*9.80665/1000
    area = w*h/1e6
    return dict(id=tag, kind=kind, footprint_mm=[x, y, w, h], area_m2=area, delta_kn=delta, delta_kn_m2=delta/area)


def _slab(raw, i, result):
    fields(raw, "width_mm length_mm use suspended allowance_kn_m2 loads")
    tag = f"S{i+1:02d}"
    width, h = length(raw, "width_mm"), length(raw, "length_mm")
    use = choice(raw, "use", ENVELOPES)
    suspended = flag(raw, "suspended")
    envelope = min(ENVELOPES[use], length(raw, "allowance_kn_m2"))
    loads = [_load(row, width, h, f"{tag}-Q{j+1:02d}") for j, row in enumerate(items(raw["loads"], "loads", 40))]
    # Evaluate the actual intersections. A light or removed item elsewhere
    # cannot cancel a concentrated positive surcharge at a support footprint.
    xs, ys = set(), set()
    for load in loads:
        x, y, a, b = load["footprint_mm"]
        xs.update((x, x+a))
        ys.update((y, y+b))
    peak, witness, contributors = 0., None, []
    y_stations = sorted(ys)[:-1]
    for x in sorted(xs)[:-1]:
        active = [r for r in loads if r["footprint_mm"][0] <= x < r["footprint_mm"][0]+r["footprint_mm"][2]]
        for y in y_stations:
            cell = [r for r in active if r["footprint_mm"][1] <= y < r["footprint_mm"][1]+r["footprint_mm"][3]
                    and r["delta_kn_m2"] > 0]
            value = sum(r["delta_kn_m2"] for r in cell)
            if value > peak:
                peak, contributors = value, cell
    if contributors:
        # Report the whole intersection, not a subdivision caused by the
        # edge of an unrelated footprint elsewhere on the slab.
        boxes = [r["footprint_mm"] for r in contributors]
        x, y = max(p[0] for p in boxes), max(p[1] for p in boxes)
        witness = [x, y, min(p[0]+p[2] for p in boxes)-x, min(p[1]+p[3] for p in boxes)-y]
    ok = not suspended or peak <= envelope+1e-9
    result.check("SLAB_SURCHARGE", tag, ok, peak, envelope if suspended else "ground-supported",
                 "HOLD FOR PE VERIFICATION. Check local support, bending, shear and the full load combination.")
    return dict(id=tag, width_mm=width, length_mm=h, suspended=suspended, loads=loads, allowance_kn_m2=envelope,
                delta_kn=sum(r["delta_kn"] for r in loads), peak_kn_m2=peak, witness_mm=witness,
                contributors=[r["id"] for r in contributors], status="PASS" if ok else "HOLD")


def _evaluate(spec, result):
    fields(spec, "walls slabs major_pct")
    threshold = min(25., number(spec.get("major_pct", 25), "major threshold", minimum=.01, maximum=100))
    walls = [_wall(r, i, result) for i, r in enumerate(items(spec["walls"], "walls", 64))]
    existing, removal, ratios = [], [], []
    for group, label in ((walls, "including party walls"), ([r for r in walls if not r["party"]], "excluding party walls")):
        total = sum(r["existing_mm"] for r in group)
        removed = sum(r["demolished_mm"] for r in group)
        ratio = 100*removed/total if total else None
        existing.append(total)
        removal.append(removed)
        ratios.append(ratio)
        if total:
            result.check("MAJOR_REMOVAL", label, ratio < threshold-1e-9, ratio, f"< {threshold:g}%",
                         "Major masonry removal requires PE design and municipal PBT building plan submission.")
    triggers = {"PARTY_WALL", "LOAD_PATH", "PIER_CLEARANCE", "MAJOR_REMOVAL"}
    submit = any(not c["passed"] and c["code"] in triggers for c in result.checks)
    if walls:
        result.check("PE_PBT_SUBMISSION", "walls", not submit, submit, False,
                     "Hold demolition for PE endorsement and municipal PBT building plan submission.")
    slabs = [_slab(r, i, result) for i, r in enumerate(items(spec["slabs"], "slabs", 24))]
    if not walls and not slabs:
        raise ValueError("Measure at least one existing wall or slab")
    issues = any(not c["passed"] for c in result.checks)
    result.metrics.update(existing_mm=existing[0], demolished_mm=removal[0], removal_pct=ratios[0],
                          internal_existing_mm=existing[1], internal_demolished_mm=removal[1],
                          internal_removal_pct=ratios[1], lintel_count=sum(len(w["lintels"]) for w in walls),
                          delta_kn=sum(s["delta_kn"] for s in slabs),
                          peak_kn_m2=max((s["peak_kn_m2"] for s in slabs), default=0.),
                          pe_pbt_required=submit)
    return dict(walls=walls, slabs=slabs, major_pct=threshold,
                disposition="HOLD FOR PE VERIFICATION" if issues else "DESIGN SCREEN ONLY")


def audit_structural_reno(spec: dict) -> dict:
    """Reconcile the two wall denominators, lintel seats and local load patches."""
    return screen("G54", spec, _evaluate)


def _csv(report):
    rows = [CSV_FIELDS]
    for wall in report["walls"]:
        rows.append([wall["id"], "party" if wall["party"] else "internal", decimal(wall["existing_mm"]),
                     decimal(wall["demolished_mm"]), *([""]*9), wall["status"], report["status"]])
        for op in wall["lintels"]:
            rows.append([op["id"], op["material"], "", "", *(decimal(op[k]) for k in
                         ("span_mm", "bearing_left_mm", "bearing_right_mm", "depth_mm", "soffit_mm")),
                         "", "", "", "", op["status"], report["status"]])
    for slab in report["slabs"]:
        for load in slab["loads"]:
            rows.append([load["id"], load["kind"], *([""]*7), decimal(load["area_m2"]), decimal(load["delta_kn"]),
                         decimal(load["delta_kn_m2"]), decimal(slab["allowance_kn_m2"]) if slab["suspended"] else "",
                         slab["status"], report["status"]])
        rows.append([slab["id"], "suspended" if slab["suspended"] else "ground", *([""]*7),
                     decimal(slab["width_mm"]*slab["length_mm"]/1e6), decimal(slab["delta_kn"]),
                     decimal(slab["peak_kn_m2"]), decimal(slab["allowance_kn_m2"]) if slab["suspended"] else "",
                     slab["status"], report["status"]])
    return csv_text(rows)


def _svg(report):
    m = report["metrics"]
    height = 236+len(report["walls"])*84+m["lintel_count"]*32+len(report["slabs"])*210
    doc = Drawing(report, "Wall changes and floor surcharge", height)
    if report["walls"]:
        internal = m["internal_removal_pct"]
        note = "N/A" if internal is None else decimal(internal)+"%"
        doc.text(24, 85, f'Masonry removal   ·   all {decimal(m["removal_pct"])}%   /   internal {note}', BLUE, size=18)
        doc.text(24, 113, "Green · retained masonry   /   Red · demolition   /   White · existing void   /   Blue · lintel")
    else:
        doc.text(24, 85, "Slab additions", BLUE, size=18)
        doc.text(24, 113, "Blue outlines show the support footprints. Solid fill marks the governing overlap.")
    doc.text(976, 85, "PE + PBT submission required" if m["pe_pbt_required"] else report["disposition"],
             RUST if not report["passed"] else INK, "end", 16)
    y = 150
    for wall in report["walls"]:
        k = 670/wall["length_mm"]
        doc.text(24, y, wall["id"]+(" · party" if wall["party"] else " · internal"))
        doc.box(162, y-13, 670, 23, "white", RULE)
        for key, color in (("retained_mm", TEAL), ("removed_mm", RUST)):
            for a, b in wall[key]:
                doc.box(162+a*k, y-13, (b-a)*k, 23, color, "none", f'class="{key}" data-length-mm="{decimal(b-a)}"')
        for p in wall["pier_faces_mm"]:
            doc.line(162+k*p, y-19, 162+k*p, y+15, INK, 3)
        doc.text(976, y, decimal(wall["demolished_mm"])+" mm", anchor="end")
        for op in wall["lintels"]:
            a = op["start_mm"]-op["bearing_left_mm"]
            b = op["start_mm"]+op["span_mm"]+op["bearing_right_mm"]
            doc.line(162+max(0, a)*k, y-18, 162+min(b, wall["length_mm"])*k, y-18, BLUE, 6,
                     f'class="lintel" data-span-mm="{decimal(op["span_mm"])}"')
        for op in wall["lintels"]:
            y += 32
            doc.text(162, y, f'{op["id"]}  ·  {op["material"].upper()}   /   span {decimal(op["span_mm"])}'
                     f'   /   seats {decimal(op["bearing_left_mm"])} + {decimal(op["bearing_right_mm"])}'
                     f'   /   soffit {decimal(op["soffit_mm"])} mm', BLUE if op["status"] == "PASS" else RUST)
        y += 84
    for slab in report["slabs"]:
        k = min(450/slab["width_mm"], 174/slab["length_mm"])
        doc.box(24, y, slab["width_mm"]*k, slab["length_mm"]*k, "#f4f7f6")
        color = TEAL if slab["status"] == "PASS" else RUST
        for load in slab["loads"]:
            x, v, w, h = load["footprint_mm"]
            doc.box(24+x*k, y+v*k, w*k, h*k, "#c2dce8", BLUE, f'class="load" data-id="{load["id"]}"')
        if slab["witness_mm"]:
            x, v, w, h = slab["witness_mm"]
            doc.box(24+x*k, y+v*k, w*k, h*k, color, "none", 'class="peak"')
        doc.text(520, y+30, slab["id"]+"   /   "+slab["status"], color, size=18)
        doc.text(520, y+65, "Added load   "+decimal(slab["delta_kn"])+" kN")
        doc.text(520, y+98, "Local peak   "+decimal(slab["peak_kn_m2"])+" kN/m²", color)
        doc.text(520, y+131, "Screen   "+decimal(slab["allowance_kn_m2"])+" kN/m²" if slab["suspended"]
                 else "Ground supported · verify foundation")
        y += 210
    return doc.finish()


def render_structural_screening_svg(spec):
    return _svg(measured(audit_structural_reno(spec)))


def render_structural_screening_csv(spec):
    return _csv(measured(audit_structural_reno(spec)))


def compile_structural_screening(spec, out_svg=None, *, out_csv=None, out_json=None):
    return issue(audit_structural_reno(spec), out_json, (out_svg, _svg), (out_csv, _csv))
