"""G39 wet-works quantities, exterior leaders and paired wall elevations.

The plan origin is its upper left corner. Each rectangle is an operation,
so stacked finish and substrate areas are scheduled independently. Only
numeric measurements and a closed vocabulary can reach the drawing.
"""

from __future__ import annotations

import json
import math
from itertools import combinations, pairwise
from pathlib import Path
from xml.etree import ElementTree as ET

from ._craft import Audit, audit, choice, items, length, number

AREAS = {"screed": "SCREED", "floor": "FLOOR", "tiling": "TILING", "apron": "APRON",
         "cast_counter": "CAST COUNTER", "brick_counter": "BRICK COUNTER"}
WALLS = {"masonry": "MASONRY", "demolition": "DEMOLITION", "window_infill": "WINDOW INFILL"}
COLOURS = ("#23655D", "#9E452C", "#3F518C", "#705027", "#764672")
INK, MUTED, RED = "#172D29", "#405C57", "#AE391B"
WIDTH, HEIGHT = 1584, 1120
NS = "{http://www.w3.org/2000/svg}"


def demo_wetworks_spec() -> dict:
    return {
        "width_mm": 9600, "length_mm": 6900,
        "areas": [
            {"kind": "screed", "x_mm": 0, "y_mm": 0, "width_mm": 5200, "length_mm": 3600},
            {"kind": "floor", "x_mm": 0, "y_mm": 3600, "width_mm": 5200, "length_mm": 3300},
            {"kind": "tiling", "x_mm": 5200, "y_mm": 0, "width_mm": 4400, "length_mm": 3600},
            {"kind": "apron", "x_mm": 5200, "y_mm": 3600, "width_mm": 4400, "length_mm": 3300},
            {"kind": "cast_counter", "x_mm": 6900, "y_mm": 400, "width_mm": 2400, "length_mm": 650,
             "tiling_workmanship": True, "tile_supply": False},
        ],
        "walls": [
            {"kind": "masonry", "axis": "x", "x_mm": 0, "y_mm": 3600, "length_mm": 5200, "height_mm": 2950},
            {"kind": "demolition", "axis": "y", "x_mm": 5200, "y_mm": 0, "length_mm": 3600, "height_mm": 2850},
            {"kind": "window_infill", "axis": "x", "x_mm": 5700, "y_mm": 0, "length_mm": 2100,
             "height_mm": 1200, "sill_mm": 900},
        ],
    }


def _int(x):
    return math.floor(x+.5+1e-9)


def _mm(n):
    return f"{n:.3f}".rstrip("0").rstrip(".")


def _area(w, h):
    return {"m2": w*h/1e6, "sqft": w*h/92903.04}


def _amount(row):
    def display(n):
        v = _int(n*100)
        return f"{v//100}.{v%100:02d}"
    return f'{display(row["m2"])} m² / {display(row["sqft"])} sqft'


def _scope(item):
    return "Tiling work " + ("IN" if item["tiling_workmanship"] else "OUT") + " / Tile supply " + (
        "IN" if item["tile_supply"] else "OUT")


def _fields(row, allowed):
    if not isinstance(row, dict) or row.keys() - set(allowed.split()):
        raise ValueError("Only approved measurement fields are allowed. Remove names and free text.")


def _measure(spec, result):
    _fields(spec, "width_mm length_mm areas walls")
    width, depth = length(spec, "width_mm"), length(spec, "length_mm")
    areas, walls = [], []
    for i, area in enumerate(items(spec["areas"], "horizontal areas", 12), 1):
        kind = choice(area, "kind", AREAS)
        counter = kind.endswith("counter")
        _fields(area, "kind x_mm y_mm width_mm length_mm" + (" tiling_workmanship tile_supply" if counter else ""))
        code = f"H{i:02d}"
        x, y = number(area["x_mm"]), number(area["y_mm"])
        w, h = length(area, "width_mm"), length(area, "length_mm")
        result.check("AREA_BOUNDS", code, x+w <= width and y+h <= depth, [x+w, y+h], [width, depth],
                     "Keep the whole takeoff rectangle inside the measured plan.")
        row = dict(id=code, **area, **_area(w, h))
        if counter:
            clear = all(type(area.get(k)) is bool for k in ("tiling_workmanship", "tile_supply"))
            result.check("COUNTER_SCOPE", code, clear, clear, True,
                         "State tiling workmanship and finish tile supply separately.")
            if clear:
                row["scope"] = _scope(area)
            else:
                # Keep unvalidated values out of reports and drawings.
                row.pop("tiling_workmanship", None)
                row.pop("tile_supply", None)
        areas.append(row)
    for i, wall in enumerate(items(spec["walls"], "vertical walls", 5), 1):
        kind = choice(wall, "kind", WALLS)
        window = kind == "window_infill"
        _fields(wall, "kind axis x_mm y_mm length_mm height_mm" + (" sill_mm" if window else ""))
        code = f"W{i:02d}"
        x, y, axis = number(wall["x_mm"]), number(wall["y_mm"]), choice(wall, "axis", ("x", "y"))
        run = length(wall, "length_mm")
        ends = [x+(run if axis == "x" else 0), y+(run if axis == "y" else 0)]
        result.check("WALL_BOUNDS", code, ends[0] <= width and ends[1] <= depth, ends, [width, depth],
                     "Measure the complete wall run within the plan boundary.")
        height = number(wall["height_mm"], "wall height") if wall.get("height_mm") is not None else 0.
        result.check("WALL_HEIGHT", code, height > 0, height, "> 0", "Measure wall height for the paired elevation.")
        sill = 0.
        if window:
            surveyed = wall.get("sill_mm") is not None
            if surveyed:
                sill = number(wall["sill_mm"], "window sill")
            result.check("SILL_DATUM", code, surveyed, surveyed, True, "Record the sill datum from finished floor.")
        walls.append(dict(id=code, kind=kind, x_mm=x, y_mm=y, axis=axis, length_mm=run, height_mm=height,
                          sill_mm=sill, **_area(run, height)))
    if not walls and not areas:
        raise ValueError("Supply at least one measured operation")
    result.metrics.update(horizontal_m2=sum(a["m2"] for a in areas), vertical_m2=sum(w["m2"] for w in walls),
                          area_count=len(areas), wall_count=len(walls), elevation_count=0)
    return areas, walls


def _routes(rectangles):
    """Assign the nearer margin with a six-label capacity, then route ordered elbows."""
    # Each area gets a distinct horizontal departure level. Assign short
    # rectangles first so nested strips can use their true on-plan height.
    used, routes = [], []
    for x, y, w, h, i in sorted(rectangles, key=lambda r: (r[3], r[4])):
        slots = sorted(range(y+1, y+h), key=lambda a: (abs(2*a-2*y-h), a))
        slot = next((a for a in slots if all(abs(a-b) >= 4 for b in used)), None)
        if slot is None or w < 3:
            raise ValueError("Separate very thin or coincident areas onto a readable sheet")
        used.append(slot)
        routes.append((x+(x+w)-WIDTH, i, slot, x, x+w))
    routes.sort()
    left_count = min(6, max(len(routes)-6, sum(row[0] <= 0 for row in routes)))
    for side, group in ((-1, routes[:left_count]), (1, routes[left_count:])):
        n = len(group)
        for j, (_, i, src, left, right) in enumerate(sorted(group, key=lambda r: r[2])):
            dest = _int(110 + (j+.5)*556/n)
            rank = j if dest < src else n-j-1
            elbow = WIDTH//2 + side*(439 + 9*rank)
            end = WIDTH//2 + side*493
            points = [(left if side == -1 else right, src), (elbow, src), (elbow, dest), (end, dest)]
            yield i, side, dest, points


class _Sheet:
    def __init__(self, spec):
        self.svg = [
            '<svg xmlns="http://www.w3.org/2000/svg" width="420mm" height="297mm" viewBox="0 0 1584 1120" '
            'role="img" aria-label="Wet works plan and elevations" font-family="monospace" stroke-width="0.5pt" '
            'style="font-variant-numeric:tabular-nums">',
            "<metadata>" + json.dumps(spec, separators=(",", ":"), allow_nan=False) + "</metadata>",
        ]
        self.rect(0, 0, WIDTH, HEIGHT, "#FFFFFF", "none")

    def rect(self, x, y, w, h, fill="none", stroke=INK):
        self.svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke}"/>')

    def line(self, a, b, c, d, color=INK, weight=1, dash="none", role="ink"):
        self.svg.append(f'<line x1="{a}" y1="{b}" x2="{c}" y2="{d}" stroke="{color}" '
                        f'stroke-width="{weight}" stroke-dasharray="{dash}" data-line="{role}"/>')

    def label(self, x, y, text, size=17, color=INK, anchor="start", role="note"):
        advance = _int(len(text)*size*.61)
        self.svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}" '
                        f'dominant-baseline="central" textLength="{advance}" lengthAdjust="spacingAndGlyphs" '
                        f'data-label="{role}">{text}</text>')

    def draw(self, spec, areas, walls):
        self.label(36, 42, "ARCHLUX  /  WET WORKS", 28)
        self.label(1548, 42, "G39  /  A3  /  MM", 18, RED, "end")
        self.line(36, 76, 1548, 76)
        self.label(792, 97, "PLAN  /  W × L", 16, MUTED, "middle")
        w, h = spec["width_mm"], spec["length_mm"]
        k = min(824/w, 518/h)
        x0, y0 = _int((WIDTH-w*k)/2), _int(390-h*k/2)
        self.rect(x0, y0, _int(w*k), _int(h*k), "#F8FAF9")
        rectangles = []
        for i, row in enumerate(areas):
            x, y = x0+_int(row["x_mm"]*k), y0+_int(row["y_mm"]*k)
            a, b = _int(row["width_mm"]*k), _int(row["length_mm"]*k)
            rectangles.append((x, y, a, b, i))
            color = ("#E7EFEF", "#EFEAE2", "#E2ECE4", "#F5F3EE")[i%4]
            self.rect(x, y, a, b, "#C9D5D4" if "scope" in row else color)
            if row["kind"] == "tiling":
                for u in range(x+26, x+a, 26):
                    self.line(u, y, u, y+b, "#B4CAC3")
                for v in range(y+26, y+b, 26):
                    self.line(x, v, x+a, v, "#B4CAC3")

        for i, side, y, pts in _routes(rectangles):
            row = areas[i]
            code = row["id"]
            x = 24 if side == -1 else 1292
            for (a, b), (c, d) in pairwise(pts):
                if (a, b) != (c, d):
                    self.line(a, b, c, d, MUTED, 1, "none", code)
            self.rect(pts[0][0]-3, pts[0][1]-3, 6, 6, RED, RED)
            self.label(x, y-30, code+"  "+AREAS[row["kind"]], 17, RED, "start", code)
            dims = _mm(row["width_mm"])+" × "+_mm(row["length_mm"])+" mm"
            self.label(x, y-6, dims, 16, INK, "start", code)
            self.label(x, y+17, _amount(row), 16, MUTED, "start", code)
            if "scope" in row:
                self.label(x, y+39, row["scope"], 13, INK, "start", code)

        self.line(36, 701, 1548, 701)
        self.label(36, 728, "ELEVATIONS  /  L × H  /  SILL FROM FINISHED FLOOR", 17, MUTED)
        for i, row in enumerate(walls):
            axis, kind = row["axis"], row["kind"]
            x, y = x0+_int(row["x_mm"]*k), y0+_int(row["y_mm"]*k)
            run, high, sill = row["length_mm"], row["height_mm"], row["sill_mm"]
            dx, dy = (_int(run*k), 0) if axis == "x" else (0, _int(run*k))
            color = COLOURS[i]
            dash = ("none", "11 5", "3 4", "15 4 3 4", "6 4")[i]
            self.line(x, y, x+dx, y+dy, color, 7, dash, row["id"])
            # An elevation and its plan stroke share an index, colour and
            # line pattern. Sill and brick-up height use the same local scale.
            space = 1512/len(walls)
            cx = 36+_int((i+.5)*space)
            scale = min((space-60)/run, 143/(high+sill))
            a, b, step = _int(scale*run), _int(scale*high), _int(scale*sill)
            if min(a, b, max(dx, dy)) < 2:
                raise ValueError("Wall dimensions are too small for a readable paired elevation")
            u = cx-a//2
            self.svg.append(f'<g data-elevation="{row["id"]}">')
            self.label(cx, 766, row["id"]+"  "+WALLS[kind], 17, color, "middle")
            self.rect(u, 938-b-step, a, b, "#F2F4F3", color)
            self.line(u, 938-b-step, u+a, 938-b-step, color, 5, dash)
            self.line(u-9, 938, u+a+9, 938, MUTED)
            if kind == "window_infill":
                for pos in (u, u+a):
                    self.line(pos, 938-step, pos, 938, color, 1, "4 3")
                self.label(cx, 1019, "Sill "+_mm(sill)+" mm", 15, MUTED, "middle")
            self.label(cx, 968, _mm(run)+" × "+_mm(high)+" mm", 17, INK, "middle")
            self.label(cx, 993, _amount(row), 16, MUTED, "middle")
            self.svg.append("</g>")
        self.line(36, 1046, 1548, 1046)
        self.label(36, 1080, "H  /  PLAN OPERATION     W  /  WALL AND PAIRED ELEVATION", 16, MUTED)
        self.label(1548, 1080, "IN = INCLUDED    OUT = EXCLUDED    /    NTS", 16, MUTED, "end")
        self.svg.append("</svg>")
        return "\n".join(self.svg)


def _overlap(a, b):
    return a[0] <= b[2] and a[1] <= b[3] and b[0] <= a[2] and b[1] <= a[3]


def _readback(root, expected, areas, walls, result):
    """Check actual vector coordinates and compare all content against a clean rebuild."""
    labels, leaders, elevations, wall_marks = [], [], [], []
    margin_ok = True
    seen = set()
    for node in root.iter():
        if node.tag == NS+"text":
            x, y, size, width = (number(float(node.attrib[k]), k, minimum=-1e6)
                                 for k in ("x", "y", "font-size", "textLength"))
            width = max(width, .61*size*len(node.text or ""))
            x -= width*{"start": 0, "middle": .5, "end": 1}[node.attrib["text-anchor"]]
            box = (x-1, y-size*.67, x+width+1, y+size*.67)
            labels.append(box)
            role = node.get("data-label", "")
            if role.startswith("H"):
                seen.add(role)
                margin_ok &= box[2] < 360 or box[0] > 1224
        elif node.tag == NS+"line":
            code = node.get("data-line", "")
            if code.startswith("H"):
                x, y, u, v = (number(float(node.attrib[k]), k, minimum=-1e6) for k in ("x1", "y1", "x2", "y2"))
                if x != u and y != v:
                    raise ValueError("Expected orthogonal leader segments")
                leaders.append((code, (min(x, u)-.5, min(y, v)-.5, max(x, u)+.5, max(y, v)+.5)))
            elif code.startswith("W"):
                wall_marks.append(code)
        elif node.tag == NS+"g":
            elevations.append(node.get("data-elevation"))
        if len(leaders)+len(labels) > 350:
            raise ValueError("Too many annotations")
    wall_ids = [r["id"] for r in walls]
    area_ids = {r["id"] for r in areas}
    complete = wall_marks == elevations == wall_ids
    result.check("PAIRED_ELEVATION", "sheet", complete, len(elevations), len(walls),
                 "Provide one measured elevation for each vertical operation on the same page.")
    result.check("EXTERIOR_LABELS", "sheet", margin_ok and seen == area_ids == {r[0] for r in leaders},
                 len(seen), len(areas), "Route every area quantity to the white margin.")
    collisions = sum(_overlap(a, b) for a, b in combinations(labels, 2))
    collisions += sum(_overlap(a, b) for a in labels for _, b in leaders)
    crossings = sum(_overlap(a, b) for (i, a), (j, b) in combinations(leaders, 2) if i != j)
    outside = sum(x < 0 or y < 0 or u > WIDTH or v > HEIGHT for x, y, u, v in labels)
    result.check("LABEL_COLLISION", "sheet", collisions+outside == 0, collisions+outside, 0,
                 "Separate the takeoff labels from each other and from leaders within the sheet.")
    result.check("LEADER_CROSSING", "sheet", crossings == 0, crossings, 0, "Keep the leader paths disjoint.")
    # Check text nodes, attribute values and elements. A submitted caption,
    # title or hidden free-form attribute cannot become an approved label.
    def signature(tree):
        return [(n.tag, len(n), n.attrib, "" if n.tag == NS+"metadata" else (n.text or "").strip(),
                 (n.tail or "").strip()) for n in tree.iter()]

    clean = signature(root) == signature(expected)
    result.check("APPROVED_CONTENT", "sheet", clean, clean, True,
                 "Use the generated sheet without extra names, text or drawing overrides.")
    result.metrics.update(elevation_count=len(elevations), label_count=len(labels), collision_count=collisions,
                          outside_count=outside, leader_crossings=crossings, leader_count=len({r[0] for r in leaders}))


def _evaluate(spec, result, actual=None):
    areas, walls = _measure(spec, result)
    if all(c["passed"] for c in result.checks):
        expected = ET.fromstring(_Sheet(spec).draw(spec, areas, walls))
        _readback(expected if actual is None else actual, expected, areas, walls, result)
    return dict(areas=areas, walls=walls)


def audit_wetworks_takeoff(spec: dict) -> dict:
    """Return the horizontal and vertical schedules and a verified page audit."""
    return audit("G39", spec, _evaluate)


def audit_wetworks_svg(svg: str) -> dict:
    """Read a compiled sheet and regenerate the permitted vocabulary from its measurements."""
    result = Audit("G39")
    try:
        if not isinstance(svg, str) or len(svg) > 1_000_000 or "<!" in svg or "<?" in svg:
            raise ValueError("Unexpected markup")
        root = ET.fromstring(svg)

        def unique_fields(pairs):
            if len(dict(pairs)) != len(pairs):
                raise ValueError("Duplicate measurement")
            return dict(pairs)

        spec = json.loads(root.findtext(NS+"metadata"), object_pairs_hook=unique_fields)
        return result.report(**_evaluate(spec, result, root))
    except (KeyError, ValueError, TypeError, IndexError, ArithmeticError, ET.ParseError, RecursionError):
        result.check("INVALID_SPEC", "sheet", False, None, "plain G39 SVG",
                     "Only generated G39 measurements and approved trade labels may appear on this sheet.")
        return result.report()


def render_wetworks_svg(spec: dict) -> str:
    report = audit_wetworks_takeoff(spec)
    if not report["passed"]:
        raise ValueError("G39 blocked output — "+report["violations"][0]["message"])
    return _Sheet(spec).draw(spec, report["areas"], report["walls"])


def render_wetworks_html(spec: dict) -> str:
    svg = render_wetworks_svg(spec)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Wet works · G39 takeoff</title>
<style>
body{{margin:0;background:#FFFFFF;color:#172D29;font:100%/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums}}
header{{display:flex;flex-wrap:wrap;gap:1rem;padding:1rem;align-items:center;border-bottom:1px solid #9aada7}}
h1{{font-size:1.25rem;margin:0 auto 0 0}}button{{font:inherit;padding:.55rem;background:white;border:1px solid;cursor:pointer}}
:focus-visible{{outline:3px solid #075cbe;outline-offset:2px}}main{{overflow:auto;max-height:calc(100dvh - 6rem)}}
svg{{display:block;inline-size:100%;min-inline-size:86rem;block-size:auto}}
@page{{size:A3 landscape;margin:0}}
@media print{{header{{display:none}}main{{max-height:none;overflow:visible}}svg{{inline-size:420mm;min-inline-size:0;block-size:297mm}}}}
</style></head><body>
<header><h1>Wet works · plan and elevations</h1><button id="print" type="button">Print A3</button></header>
<main tabindex="0" aria-label="Scrollable takeoff drawing">
{svg}
</main>
<script>document.getElementById("print").addEventListener("click",()=>window.print());</script>
</body></html>"""


def compile_wetworks_takeoff(spec: dict, out_svg: str | Path, *, out_html: str | Path | None = None) -> dict:
    paths = [Path(out_svg)]
    if out_html is not None:
        paths.append(Path(out_html))
        if paths[0].resolve() == paths[1].resolve():
            raise ValueError("Use distinct output paths")
    svg = render_wetworks_svg(spec)
    report = audit_wetworks_svg(svg)
    if not report["passed"]:
        raise ValueError("G39 readback blocked the sheet")
    data = [svg] if out_html is None else [svg, render_wetworks_html(spec)]
    for path, content in zip(paths, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content+"\n", encoding="utf-8")
    return report
