"""G50 deterministic guillotine layouts for HPL and plywood sheet goods.

X runs across the stock. Y follows the grain. All cut coordinates are integer
micrometres internally. A bend replaces the across-grain width with a developed
blank, rounded *up* to that resolution. Sheets of different stock never mix.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ._craft import Audit, audit, choice, count, csv_text, fields, flag, issue, items, number

VISIBLE = ("front", "end_panel", "fascia", "panel", "plinth")
KINDS = (*VISIBLE, "carcass", "shelf", "back")
FINISHES = ("oak", "walnut", "birch", "plain", "teak", "ash")
CSV_FIELDS = ("Designation", "Length", "Width", "Thickness", "Quantity", "Material", "Tags")
DEFAULT_SHEET = dict(width_mm=1220, length_mm=2440, trim_mm=10, kerf_mm=3.2)
MAX_PARTS = 256


def demo_sheet_nesting_spec() -> dict:
    """Two matching doors, an end, a curved return and hidden plywood pieces."""
    def part(kind, width, length, quantity, visible):
        return dict(kind=kind, material="hpl" if visible else "plywood", finish="oak" if visible else "birch",
                    thickness_mm=.8 if visible else 18, width_mm=width, length_mm=length,
                    quantity=quantity, grain_locked=visible)

    curved = part("panel", 0, 880, 1, True)
    del curved["width_mm"]
    curved["bend"] = dict(radius_mm=80, substrate_mm=18, angle_deg=90, tangent_tails_mm=[100, 180])
    return {
        "sheet": DEFAULT_SHEET.copy(),
        "parts": [
            part("front", 560, 2120, 2, True), part("end_panel", 600, 2280, 1, True),
            part("fascia", 110, 1100, 2, True), curved,
            part("carcass", 565, 2250, 2, False), part("shelf", 1050, 520, 3, False),
            part("back", 1620, 780, 1, False),
        ],
    }


def developed_arc_mm(radius_mm, substrate_mm, angle_deg, tangent_tails_mm):
    """Unrounded outside arc plus the two straight leads, all in millimetres."""
    r = number(radius_mm, "inside radius", minimum=.001, maximum=5000)
    t = number(substrate_mm, "substrate thickness", minimum=.001, maximum=200)
    angle = number(angle_deg, "sweep", minimum=.001, maximum=360)
    a, b = items(tangent_tails_mm, "tangent tails", 2)
    return (r+t)*math.radians(angle)+number(a, "lead in")+number(b, "lead out")


def _um(value, name, *, low=.001, high=5000):
    scaled = number(value, name, minimum=low, maximum=high)*1000
    if abs(scaled-round(scaled)) > 1e-6:
        raise ValueError("Use dimensions to 0.001 mm")
    return round(scaled)


def _part(raw, i, result):
    fields(raw, "kind material finish thickness_mm width_mm length_mm quantity grain_locked bend")
    kind = choice(raw, "kind", KINDS)
    material = choice(raw, "material", ("hpl", "plywood"))
    finish = choice(raw, "finish", FINISHES)
    thick = _um(raw["thickness_mm"], "thickness", high=200)
    quantity = count(raw["quantity"], "quantity", maximum=MAX_PARTS)
    length = _um(raw["length_mm"], "blank length", high=100000)
    locked = flag(raw, "grain_locked")
    tag = f"P{i+1:02d}"
    result.check("GRAIN_LOCK", tag, locked or kind not in VISIBLE, locked, "visible faces locked",
                 "Keep the stock grain along the specified length of every visible face.")
    developed = None
    if "bend" in raw:
        if material != "hpl" or kind not in VISIBLE or "width_mm" in raw:
            raise ValueError("A visible HPL bend replaces the flat width")
        bend = fields(raw["bend"], "radius_mm substrate_mm angle_deg tangent_tails_mm")
        developed = developed_arc_mm(**bend)
        result.minimum("COLD_BEND_RADIUS", tag, bend["radius_mm"], 55 if kind == "plinth" else 65,
                       "Increase the inside radius and confirm the selected laminate's cold-bend limit.")
        width = math.ceil(developed*1000)
    else:
        width = _um(raw["width_mm"], "blank width", high=100000)
    return dict(id=tag, kind=kind, material=material, finish=finish, thickness_mm=thick/1000,
                quantity=quantity, width_mm=width/1000, length_mm=length/1000, developed_mm=developed,
                grain_locked=locked or kind in VISIBLE)


@dataclass
class _Sheet:
    """All rectangles are disjoint (x, y, width, length) in micrometres."""
    free: list[tuple]
    pieces: list[tuple] = field(default_factory=list)
    kerfs: list[tuple] = field(default_factory=list)

    def cut(self, index, w, h, kerf, token, rotate, vertical):
        x, y, a, b = self.free.pop(index)
        self.pieces.append((token, rotate, (x, y, w, h)))
        # The first cut crosses the entire parent. The second only crosses
        # its retained strip. At an outer edge the blade may overrun the stock.
        dx, dy = min(kerf, a-w), min(kerf, b-h)
        right_h, lower_w = (b, w) if vertical else (h, a)
        if dx:
            self.kerfs.append((x+w, y, dx, right_h))
        if dy:
            self.kerfs.append((x, y+h, lower_w, dy))
        if a-w > dx:
            self.free.append((x+w+dx, y, a-w-dx, right_h))
        if b-h > dy:
            self.free.append((x, y+h+dy, lower_w, b-h-dy))


def _reusable(w, h):
    return min(w, h) >= 150000 and max(w, h) >= 300000


def _pack(pieces, stock, kerf, long_first, fronts):
    """Best short-side fit, deterministic tie order by sheet, cut and rotation."""
    sheets = []
    # Competing long-edge and area orderings also try opposite split policies.
    def priority(piece):
        token, w, h, _ = piece
        order = (-max(w, h), -w*h) if long_first else (-w*h, -max(w, h))
        return token.split("-")[0] not in fronts, *order

    for token, w, h, locked in sorted(pieces, key=priority):
        orientations = [(w, h, False)]
        if not locked and w != h:
            orientations.append((h, w, True))
        best = None
        for j in range(len(sheets)+1):
            opening = j == len(sheets)
            if opening and best:
                break
            for k, (_, _, a, b) in enumerate([stock] if opening else sheets[j].free):
                for width, height, rotated in orientations:
                    dx, dy = a-width, b-height
                    if dx < 0 or dy < 0:
                        continue
                    rank = (min(dx, dy), max(dx, dy))
                    if best is None or rank < best[0]:
                        # Preserve the larger offcut, or the longer full strip.
                        vertical = dx*b >= dy*a if long_first else dx >= dy
                        best = rank, j, k, width, height, rotated, vertical
        _, j, k, width, height, rotated, vertical = best
        if j == len(sheets):
            sheets.append(_Sheet([stock]))
        sheets[j].cut(k, width, height, kerf, token, rotated, vertical)
    return sheets


def _score(sheets, fronts, kerf):
    reusable = [w*h for sheet in sheets for _, _, w, h in sheet.free if _reusable(w, h)]
    # Prefer side-by-side matching door blanks when this needs no extra stock.
    pairs = 0
    for sheet in sheets:
        positions = {(token.split("-")[0], x, y, w) for token, _, (x, y, w, _) in sheet.pieces}
        pairs += sum((tag, x+w+kerf, y, w) in positions for tag, x, y, w in positions if tag in fronts)
    return len(sheets), -pairs, -sum(reusable), -max(reusable, default=0)


def _rect(rect):
    x, y, w, h = rect
    return dict(x_mm=x/1000, y_mm=y/1000, width_mm=w/1000, length_mm=h/1000)


def _evaluate(spec, result: Audit):
    fields(spec, "sheet parts")
    sheet = {**DEFAULT_SHEET, **fields(spec.get("sheet", {}), "width_mm length_mm trim_mm kerf_mm")}
    width = _um(sheet["width_mm"], "sheet width")
    height = _um(sheet["length_mm"], "sheet length")
    trim = _um(sheet["trim_mm"], "edge trim", low=0)
    kerf = _um(sheet["kerf_mm"], "saw kerf", low=0, high=50)
    w, h = width-2*trim, height-2*trim
    if min(w, h) <= 0:
        raise ValueError("Trim must leave a usable sheet")
    parts, groups = [], {}
    total = 0
    for i, raw in enumerate(items(spec["parts"], "part types", 96)):
        part = _part(raw, i, result)
        parts.append(part)
        total += part["quantity"]
        if total > MAX_PARTS:
            raise ValueError("Separate cutlists exceeding 256 pieces into batches")
        a, b = round(part["width_mm"]*1000), round(part["length_mm"]*1000)
        fit = (a <= w and b <= h) or (not part["grain_locked"] and b <= w and a <= h)
        fits = fit and min(a, b) <= 1220000
        result.check("SEAM_REQUIRED", part["id"], fits, [a/1000, b/1000], [w/1000, h/1000],
                     "Split the panel at an approved seam or reduce the blank within grain and trim limits.")
        if fits:
            key = (part["material"], part["finish"], part["thickness_mm"])
            group = groups.setdefault(key, [])
            group.extend((f'{part["id"]}-{n+1:03d}', a, b, part["grain_locked"]) for n in range(part["quantity"]))
    if not parts:
        raise ValueError("Supply at least one part")
    sheets, offcuts = [], []
    used_area = saw_area = left_area = reusable_area = placed = 0
    fronts = {part["id"] for part in parts if part["kind"] == "front" and part["quantity"] > 1}
    for (material, finish, thickness), group in groups.items():
        modes = [set(), fronts] if any(token.split("-")[0] in fronts for token, *_ in group) else [set()]
        options = [_pack(group, (trim, trim, w, h), kerf, mode, first) for mode in (True, False) for first in modes]
        for layout in min(options, key=lambda layouts: _score(layouts, fronts, kerf)):
            index = len(sheets)+1
            pieces = [dict(id=token, rotated=rotated, **_rect(rect)) for token, rotated, rect in layout.pieces]
            free = [dict(sheet=index, reusable=_reusable(a, b), **_rect((x, y, a, b))) for x, y, a, b in layout.free]
            offcuts.extend(free)
            used = sum(a*b for _, _, (_, _, a, b) in layout.pieces)
            saw = sum(a*b for _, _, a, b in layout.kerfs)
            left = sum(a*b for _, _, a, b in layout.free)
            result.check("AREA_BALANCE", f"S{index:02d}", used+saw+left == w*h,
                         (used+saw+left)/1e12, w*h/1e12, "Check the cut areas against the trimmed sheet.")
            sheets.append(dict(sheet=index, material=material, finish=finish, thickness_mm=thickness,
                               placements=pieces, kerfs=[_rect(r) for r in layout.kerfs],
                               utilization_pct=100*used/(width*height)))
            placed += len(pieces)
            used_area += used
            saw_area += saw
            left_area += left
            reusable_area += sum(a*b for _, _, a, b in layout.free if _reusable(a, b))
    gross = len(sheets)*width*height
    pct = 100*used_area/gross if gross else 0.
    result.metrics.update(sheet_count=len(sheets), piece_count=total, placed_count=placed, unplaced_count=total-placed,
                          utilization_pct=pct, waste_pct=100-pct if gross else 0., stock_m2=gross/1e12,
                          parts_m2=used_area/1e12, kerf_m2=saw_area/1e12, offcut_m2=left_area/1e12,
                          trim_m2=(gross-len(sheets)*w*h)/1e12, reusable_m2=reusable_area/1e12,
                          reusable_count=sum(r["reusable"] for r in offcuts))
    return dict(sheet=sheet, cutlist=parts, sheets=sheets, offcuts=offcuts)


def audit_hpl_sheet_nesting(spec: dict) -> dict:
    """Return the selected layout, including diagnostic partial nests on hold."""
    return audit("G50", spec, _evaluate)


def _checked(spec):
    report = audit_hpl_sheet_nesting(spec)
    if not report["passed"]:
        raise ValueError("Resolve all grain, bend and seam findings before issuing a cutlist")
    return report


def _mm(value):
    # A label midway across an odd number of micrometres needs a fourth
    # decimal place. Apply the same half-up rule as the browser exporter.
    ticks = math.floor(abs(value)*10000+.5)
    sign = "-" if ticks and value < 0 else ""
    return sign+f"{ticks/10000:.4f}".rstrip("0").rstrip(".")


def _csv(report):
    rows = [CSV_FIELDS]
    for part in report["cutlist"]:
        rows.append([part["id"]+"-"+part["kind"], _mm(part["length_mm"]), _mm(part["width_mm"]),
                     _mm(part["thickness_mm"]), part["quantity"], part["material"]+"-"+part["finish"],
                     "grain-locked" if part["grain_locked"] else "rotatable"])
    return csv_text(rows)


def render_cutlist_csv(spec: dict) -> str:
    """OpenCutList import columns. Use millimetres as the model unit."""
    return _csv(_checked(spec))


def _svg(report):
    stock = report["sheet"]
    w, h = stock["width_mm"], stock["length_mm"]
    margin = 120
    sheets = report["sheets"]
    rows = max(1, round(math.sqrt(len(sheets)/3)))
    cols = math.ceil(len(sheets)/rows)
    page_w = cols*(w+margin)+margin
    page_h = math.ceil(len(sheets)/cols)*(h+margin*2)+margin
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{_mm(page_w)}mm" height="{_mm(page_h)}mm" '
             f'viewBox="0 0 {_mm(page_w)} {_mm(page_h)}" role="img" font-family="monospace" fill="#163432">',
             '<title>G50 · Millimetre cutting layout · Grain runs down each sheet</title>',
             '<desc>Solid parts, dark saw paths and dashed reusable offcuts. R indicates rotation.</desc>',
             f'<rect width="{_mm(page_w)}" height="{_mm(page_h)}" fill="white"/>']

    def box(rect, style):
        x, y, a, b = (_mm(rect[k]) for k in ("x_mm", "y_mm", "width_mm", "length_mm"))
        return f'<rect x="{x}" y="{y}" width="{a}" height="{b}" {style}/>'

    for i, layout in enumerate(sheets):
        j = layout["sheet"]
        x = margin+i%cols*(w+margin)
        y = 2*margin+i//cols*(h+margin*2)
        title = f'S{j:02d} · {layout["material"]} / {layout["finish"]} · {_mm(layout["thickness_mm"])} mm'
        font = _mm(min(55, w/(.65*len(title))))
        parts.extend([f'<g id="S{j:02d}" transform="translate({_mm(x)} {_mm(y)})">',
                      f'<text x="0" y="-85" font-size="{font}">{title}</text>',
                      f'<text x="0" y="-22" font-size="{font}">{_mm(w)} × {_mm(h)} mm · grain ↓</text>',
                      f'<rect width="{_mm(w)}" height="{_mm(h)}" fill="#f0f2f1" stroke="#163432" stroke-width="2"/>',
                      f'<path d="M-48 0 V{_mm(h)} l-18 -32 m18 32 18 -32" stroke="#126456" stroke-width="6" fill="none"/>'])
        for k in layout["kerfs"]:
            parts.append(box(k, 'class="kerf" fill="#526763"'))
        for r in layout["placements"]:
            label = r["id"]+(" R" if r["rotated"] else "")
            px, py = r["x_mm"]+r["width_mm"]/2, r["y_mm"]+r["length_mm"]/2
            narrow, long = sorted([r["width_mm"], r["length_mm"]])
            size = min(64, long/13, narrow/3.4)
            rotation = -90 if r["width_mm"] < r["length_mm"] else 0
            fill = "#dbece7" if layout["material"] == "hpl" else "#f1e4ce"
            parts.append(box(r, f'class="part" id="{r["id"]}" fill="{fill}" stroke="#163432" stroke-width="1"'))
            parts.extend([f'<g transform="translate({_mm(px)} {_mm(py)}) rotate({rotation})" text-anchor="middle" '
                          f'font-size="{_mm(size)}">',
                          f'<text y="{_mm(-.32*size)}">{label}</text>',
                          f'<text y="{_mm(1.1*size)}">{_mm(r["width_mm"])} × {_mm(r["length_mm"])}</text></g>'])
        for r in report["offcuts"]:
            if r["sheet"] == j and r["reusable"]:
                parts.append(box(r, 'class="offcut" fill="#fff" stroke="#126456" stroke-width="2" stroke-dasharray="12 8"'))
                size = min(42, r["width_mm"]/13, r["length_mm"]/3)
                parts.append(f'<text x="{_mm(r["x_mm"]+r["width_mm"]/2)}" '
                             f'y="{_mm(r["y_mm"]+r["length_mm"]/2)}" text-anchor="middle" '
                             f'font-size="{_mm(size)}" fill="#126456">{_mm(r["width_mm"])} × {_mm(r["length_mm"])}</text>')
        parts.append("</g>")
    return "\n".join([*parts, "</svg>"])+"\n"


def render_sheet_nesting_svg(spec: dict) -> str:
    """One drawing unit per millimetre, including the exported physical size."""
    return _svg(_checked(spec))


def compile_sheet_nesting(spec, out_svg=None, *, out_csv=None, out_json=None):
    """Write the diagnostic receipt, releasing fabrication files only on pass."""
    return issue(audit_hpl_sheet_nesting(spec), out_json, (out_svg, _svg), (out_csv, _csv), only_on_pass=True)
