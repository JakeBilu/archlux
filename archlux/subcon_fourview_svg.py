"""Single A3 landscape sheet with deterministic, collision-checked annotations.

No browser or font installation is needed. All text has an explicit advance
and no transformations. G38 reads back actual coordinates from the emitted
SVG and checks the complete annotation set, including the title block.
"""

from __future__ import annotations

import math
from html import escape
from itertools import accumulate, combinations, pairwise
from pathlib import Path
from xml.etree import ElementTree as ET

from . import __version__
from ._craft import Audit, choice, items, length, number

WIDTH, HEIGHT = 1587.4, 1122.52  # 420 × 297 mm at 96 CSS pixels/inch
CARD_W, CARD_H = 748., 430.
VIEWS = {"top": "TOP PLAN", "iso": "AXONOMETRIC ISO", "front": "FRONT ELEVATION", "side": "SIDE SECTION"}
ORIGINS = {"top": (36, 124), "iso": (802, 124), "front": (36, 572), "side": (802, 572)}
KINDS = ("cabinet", "reception", "stage", "joinery")
INK, MUTED, RED, LIGHT = "#1E302E", "#49625D", "#B7391B", "#E8EFEC"


def demo_shop_sheet_spec(kind="cabinet"):
    """Provide dimensions and bay widths for each example assembly."""
    if kind not in KINDS:
        raise ValueError("Choose a supported shop sheet type")
    w, d, h, top, toe, gap, bays = {
        "cabinet": (2400, 620, 940, 32, 90, 35, [450, 750, 750, 450]),
        "reception": (3200, 750, 1100, 45, 100, 60, [600, 1000, 1000, 600]),
        "stage": (4800, 2400, 360, 36, 60, 0, [1200] * 4),
        "joinery": (3000, 600, 2400, 25, 100, 35, [600, 900, 900, 600]),
    }[kind]
    return dict(kind=kind, width_mm=w, depth_mm=d, height_mm=h, bays_mm=bays,
                panel_mm=18, top_mm=top, toe_height_mm=toe, toe_setback_mm=50, service_mm=gap)


def _format(x):
    return f"{x:.3f}".rstrip("0").rstrip(".")


def _valid(spec):
    if not isinstance(spec, dict):
        raise ValueError("Supply dimensions as a JSON object")
    kind = choice(spec, "kind", KINDS)
    keys = ("width_mm", "depth_mm", "height_mm", "panel_mm", "top_mm")
    w, d, h, board, top = (length(spec, k) for k in keys)
    toe, setback, service = (number(spec[k], k) for k in ("toe_height_mm", "toe_setback_mm", "service_mm"))
    bays = [number(i, "bay width", minimum=1) for i in items(spec["bays_mm"], "bays_mm")]
    if not bays or abs(sum(bays) - w) > 1e-6:
        raise ValueError("Bay chain must close to the overall width")
    if top + toe + board >= h or setback + service + 2*board >= d or min(bays) <= 2*board:
        raise ValueError("Check the bay, panel, top, toe and service dimensions")
    if not toe and setback:
        raise ValueError("A zero-height plinth needs zero setback")
    return kind, w, d, h, board, top, toe, setback, service, bays


class _Sheet:
    def __init__(self):
        self.labels = self.leaders = 0
        self.lines = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="420mm" height="297mm" viewBox="0 0 {WIDTH} {HEIGHT}" '
            'role="img" aria-labelledby="sheet-title" font-family="monospace" stroke-width="0.5pt" '
            'style="font-variant-numeric:tabular-nums">',
            '<title id="sheet-title">Four-view fabrication drawing with dimensions in millimetres</title>',
            '<defs><pattern id="cut" width="7" height="7" patternUnits="userSpaceOnUse">'
            '<path d="M0 7L7 0" stroke="#65807B" stroke-width="0.5pt"/></pattern></defs>',
        ]
        self.box(0, 0, WIDTH, HEIGHT, "#FFFFFF", "none")

    def text(self, x, y, content, size=18, anchor="middle", color=INK):
        self.labels += 1
        width = len(content) * size * .62
        self.lines.append(
            f'<text id="label-{self.labels}" x="{_format(x)}" y="{_format(y)}" '
            f'font-size="{size}" text-anchor="{anchor}" dominant-baseline="central" fill="{color}" '
            f'textLength="{_format(width)}" lengthAdjust="spacingAndGlyphs">{escape(content)}</text>'
        )

    def box(self, x, y, w, h, fill="none", stroke=INK):
        self.lines.append(f'<rect x="{_format(x)}" y="{_format(y)}" width="{_format(w)}" height="{_format(h)}" '
                          f'fill="{fill}" stroke="{stroke}"/>')

    def path(self, points, *, fill="none", color=INK, hidden=False):
        dash = ' stroke-dasharray="7 4"' if hidden else ""
        coords = " ".join(f"{_format(x)},{_format(y)}" for x, y in points)
        close = "Z" if fill != "none" else ""
        self.lines.append(f'<path d="M{coords}{close}" stroke="{color}" fill="{fill}"{dash}/>')

    def leader(self, points):
        self.leaders += 1
        for (a, b), (c, d) in pairwise(points):
            if (a, b) == (c, d):
                continue
            self.lines.append(f'<line data-leader="{self.leaders}" x1="{_format(a)}" y1="{_format(b)}" '
                              f'x2="{_format(c)}" y2="{_format(d)}" stroke="{MUTED}"/>')

    def view(self, key):
        x, y = ORIGINS[key]
        self.lines.append(f'<g id="{key}" data-view="{key}">')
        self.box(x, y, CARD_W, CARD_H, stroke="#A8B9B4")
        self.text(x+22, y+25, f"0{list(VIEWS).index(key)+1}", 17, "start", RED)
        self.text(x+72, y+25, VIEWS[key], 19, "start")
        self.path([(x+20, y+43), (x+CARD_W-20, y+43)], color="#C8D4D1")
        return x, y

    def totals(self, a, b, w, h, real_w, real_h, y):
        # Put dimensions outside the geometry. The vertical value reads
        # horizontally, avoiding rotated glyph boxes and narrow-page ambiguity.
        mid = a + w/2
        self.path([(a, b-5), (a, y+73), (a, y+82), (a+w, y+82), (a+w, y+73), (a+w, b-5)], color=MUTED)
        for x in (a, a+w):
            self.path([(x-4, y+86), (x+4, y+78)])
        self.leader([(mid, y+82), (mid, y+76)])
        self.text(mid, y+61, _format(real_w))
        self.path([(a-4, b), (a-32, b), (a-24, b), (a-24, b+h), (a-32, b+h), (a-4, b+h)], color=MUTED)
        for t in (b, b+h):
            self.path([(a-28, t+4), (a-20, t-4)])
        self.leader([(a-24, b+h/2), (a-37, b+h/2)])
        self.text(a-43, b+h/2, _format(real_h), 17, "end")

    def chain(self, x, y, a, bottom, widths, scale):
        edges = [a + mm*scale for mm in accumulate(widths, initial=0)]
        centres = [(u+v)/2 for u, v in pairwise(edges)]
        for px in edges:
            self.path([(px, bottom+4), (px, y+332)], color=MUTED)
            self.path([(px-3, y+329), (px+3, y+323)])
        self.path([(a, y+326), (edges[-1], y+326)], color=MUTED)
        labels = list(map(_format, widths))
        pitch = (CARD_W - 50) / len(widths)
        # When bays are too dense for individual labels, keep the actual
        # dimension ticks and print a left-to-right chain schedule below.
        if (max(map(len, labels))*17*.62 + 10 > pitch
                or any(v - u < 2 for u, v in pairwise(centres))):
            rows = []
            for label in labels:
                if not rows or len(rows[-1]) + len(label) + 3 > 64:
                    rows.append(label)
                else:
                    rows[-1] += " / " + label
            if len(rows) > 3:
                raise ValueError("Bay schedule does not fit a readable single-page chain")
            for i, row in enumerate(rows):
                self.text(x+CARD_W/2, y+352+i*28, row, 16)
            return
        # Order left-running elbows from left to right and right-running
        # elbows in reverse. Monotone destinations keep the paths disjoint.
        for i, (source, label) in enumerate(zip(centres, labels)):
            dest = x + 25 + pitch * (i + .5)
            rank = i if dest <= source else len(centres) - i - 1
            bend = y + 337 + rank * 39 / max(1, len(centres)-1)
            self.leader([(source, y+326), (source, bend), (dest, bend), (dest, y+386)])
            self.text(dest, y+404, label, 17)


def render_shop_sheet_svg(spec: dict) -> str:
    """Compile the four views in one coordinate system and validate readback."""
    return _checked_sheet(spec)[0]


def _checked_sheet(spec: dict) -> tuple[str, dict]:
    """Return the exact SVG and its single XML readback for project audits."""
    try:
        kind, w, d, h, board, top, toe, setback, service, bays = _valid(spec)
    except (KeyError, TypeError, OverflowError) as exc:
        raise ValueError(f"Invalid shop sheet measurements — {exc}") from exc
    sheet = _Sheet()
    sheet.text(36, 48, "ARCHLUX", 31, "start")
    sheet.text(36, 87, "G38   /   FABRICATION", 16, "start", RED)
    sheet.text(794, 49, kind.upper() + "   /   FOUR-VIEW SHOP SHEET", 23)
    sheet.text(794, 86, "W " + _format(w) + "    D " + _format(d) + "    H " + _format(h), 18, color=MUTED)
    sheet.text(1550, 48, "A3   /   01", 20, "end")
    sheet.text(1550, 86, "MM   /   NTS", 16, "end", MUTED)
    scale = min(534/w, 208/max(h, d))
    for key in VIEWS:
        x, y = sheet.view(key)
        if key == "iso":
            k = min(572 / ((w+d)*math.sqrt(3)/2), 273 / (h + (w+d)/2))
            ox = x + CARD_W/2 - (w-d)*k*math.sqrt(3)/4
            oy = y + 204 + k*(h - (w+d)/2)/2

            def iso(u, v, z):
                return ox + (u-v)*k*math.sqrt(3)/2, oy + ((u+v)/2-z)*k

            # The visible side and end represent the same rebated plinth
            # and overhanging top as the orthographic views.
            sheet.path([iso(0, 0, 0), iso(w, 0, 0), iso(w, d, 0)], hidden=True, color=MUTED)
            sheet.path([iso(0, d, 0), iso(0, 0, 0), iso(0, 0, h)], hidden=True, color=MUTED)
            sheet.path([iso(w, service, 0), iso(w, d-setback, 0), iso(w, d-setback, toe),
                        iso(w, d, toe), iso(w, d, h-top), iso(w, service, h-top)], fill="#B7CAC6")
            sheet.path([iso(0, d-setback, 0), iso(w, d-setback, 0), iso(w, d-setback, toe),
                        iso(0, d-setback, toe)], fill="#A2B4AF")
            for i, (u, v) in enumerate(pairwise(accumulate(bays, initial=0))):
                sheet.path([iso(u, d, toe), iso(v, d, toe), iso(v, d, h-top), iso(u, d, h-top)],
                           fill=("#F7F6F0" if i % 2 else "#EDEEE6"))
            sheet.path([iso(0, d, h-top), iso(w, d, h-top), iso(w, d, h), iso(0, d, h)], fill="#D4D9D4")
            sheet.path([iso(w, 0, h-top), iso(w, d, h-top), iso(w, d, h), iso(w, 0, h)], fill="#BCC8C5")
            sheet.path([iso(0, 0, h), iso(w, 0, h), iso(w, d, h), iso(0, d, h)], fill="#FFFFFF")
            px, py = iso(w, d, 0)
            sheet.leader([(px, py+5), (px, y+366), (x+374, y+366), (x+374, y+386)])
            sheet.text(x+374, y+404, f"PLINTH {_format(toe)}   /   SETBACK {_format(setback)}", 17)
        else:
            horiz, vert = (w, d) if key == "top" else ((w, h) if key == "front" else (d, h))
            sw, sh = horiz * scale, vert * scale
            a, b = x + (CARD_W + 92 - sw)/2, y + 205 - sh/2
            sheet.totals(a, b, sw, sh, horiz, vert, y)
            t = top * scale
            if key == "top":
                sheet.box(a, b, sw, sh, "#FAFBFA")
                for delta in (service, d-board):
                    sheet.path([(a, b+delta*scale), (a+sw, b+delta*scale)], hidden=True)
                for px in list(accumulate(bays))[:-1]:
                    sheet.path([(a+px*scale, b+service*scale), (a+px*scale, b+sh)], hidden=True)
                sheet.leader([(a+sw/2, b+sh+5), (a+sw/2, y+362), (x+374, y+362), (x+374, y+386)])
                sheet.text(x+374, y+404, f"FRONT EDGE   /   {len(bays)} MODULES", 17)
            elif key == "front":
                sheet.box(a, b, sw, sh, "#FAFBFA")
                sheet.box(a, b, sw, t, LIGHT)
                if toe:
                    sheet.box(a, b+sh-toe*scale, sw, toe*scale, "#D0DCD7")
                for px in list(accumulate(bays))[:-1]:
                    sheet.path([(a+px*scale, b+t), (a+px*scale, b+sh-toe*scale)])
                for px in (a+board*scale, a+sw-board*scale):
                    sheet.path([(px, b+t), (px, b+sh-toe*scale)], hidden=True)
                sheet.chain(x, y, a, b+sh, bays, scale)
            else:
                sheet.box(a, b, sw, t, "url(#cut)")
                sheet.box(a, b+t, board*scale, sh-t-toe*scale, "url(#cut)")
                sheet.box(a+sw-(board+service)*scale, b+t, board*scale, sh-t-toe*scale, "url(#cut)")
                sheet.box(a+board*scale, b+sh-(toe+board)*scale, sw-(2*board+service)*scale, board*scale, LIGHT)
                if toe:
                    sheet.box(a+setback*scale, b+sh-toe*scale, sw-(setback+service)*scale, toe*scale, LIGHT)
                sheet.path([(a+sw, b+t), (a+sw, b+sh)], hidden=True, color=MUTED)
                sheet.chain(x, y, a, b+sh, [d-service, service] if service else [d], scale)
        sheet.lines.append("</g>")
    sheet.path([(36, 1033), (1550, 1033)])
    sheet.text(36, 1070, "VERIFY OPENINGS AND FIXINGS ON SITE", 16, "start", MUTED)
    sheet.text(800, 1070, f"TOP {_format(top)}   /   PANEL {_format(board)}   /   SERVICE {_format(service)}", 16)
    sheet.text(1550, 1070, f"ARCHLUX   /   {__version__}", 16, "end", RED)
    sheet.lines.append("</svg>")
    svg = "\n".join(sheet.lines)
    report = audit_shop_sheet(svg)
    if not report["passed"]:
        raise ValueError("G38 blocked shop sheet — " + report["violations"][0]["message"])
    return svg, report


def _intersect(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _measure(svg, report):
    """Read label advances and leader segments from the actual XML, never a receipt."""
    if not isinstance(svg, str) or len(svg) > 2_000_000 or "<!" in svg.upper():
        raise ValueError("Supply a single plain SVG sheet without a DTD")
    root = ET.fromstring(svg)
    def tag(el):
        return el.tag.removeprefix("{http://www.w3.org/2000/svg}")

    if root.tag != "{http://www.w3.org/2000/svg}svg" or root.get("width") != "420mm" or root.get("height") != "297mm":
        raise ValueError("Expected one A3 landscape SVG")
    if root.get("stroke-width") != "0.5pt" or root.get("font-family") != "monospace":
        raise ValueError("Expected half-point linework and monospaced lettering")
    if tuple(map(float, root.attrib["viewBox"].split())) != (0, 0, WIDTH, HEIGHT):
        raise ValueError("Unexpected shop sheet coordinate system")
    views, labels, leaders, collisions, outside = [], [], [], [], []
    ids, endpoints = set(), {}
    # This gate reads the compiler's plain SVG dialect. CSS overrides, moved
    # groups and nested viewports would invalidate the coordinates below.
    attributes = {
        "svg": "width height viewBox role aria-labelledby font-family stroke-width style",
        "title": "id", "defs": "", "pattern": "id width height patternUnits",
        "g": "id data-view",
        "text": "id x y font-size text-anchor dominant-baseline fill textLength lengthAdjust",
        "line": "data-leader x1 y1 x2 y2 stroke",
        "path": "d stroke fill stroke-dasharray stroke-width",
        "rect": "x y width height stroke fill",
    }

    def coord(element, prop):
        return number(float(element.attrib[prop]), prop, minimum=-1e6)

    for node in root.iter():
        key = tag(node)
        if key not in attributes or node.attrib.keys() - set(attributes[key].split()):
            raise ValueError("Unsupported drawing element or layout override")
        if key == "svg" and (node is not root or node.get("style") != "font-variant-numeric:tabular-nums"):
            raise ValueError("Expected one coordinate system with tabular numbers")
        if "id" in node.attrib:
            if node.attrib["id"] in ids:
                raise ValueError("Duplicate SVG identifier")
            ids.add(node.attrib["id"])
        if key == "g":
            view = node.get("data-view")
            titles = [child.text for child in node if tag(child) == "text"]
            if (view in VIEWS and node.get("id") == view and node in root and VIEWS[view] in titles
                    and len(titles) >= (3 if view == "iso" else 5)
                    and any(tag(child) == "line" for child in node)
                    and any(tag(child) == "path" for child in node)):
                views.append(view)
        if key == "text":
            if (len(node) or not node.text or not node.text.strip()
                    or node.get("lengthAdjust") != "spacingAndGlyphs"
                    or not node.attrib["id"].startswith("label-")):
                raise ValueError("Expected plain single-line text")
            x, y, size = (coord(node, k) for k in ("x", "y", "font-size"))
            if size < 16 or node.get("dominant-baseline") != "central":
                raise ValueError("Shop lettering requires a central baseline and a readable size")
            advance = coord(node, "textLength")
            if advance <= 0:
                raise ValueError("Expected a positive label advance")
            span = max(advance, len(node.text) * .62 * size)
            start = x - span * {"start": 0, "middle": .5, "end": 1}[node.attrib["text-anchor"]]
            bounds = (start - 2, y - .7*size, start + span + 2, y + .7*size)
            labels.append((node.attrib["id"], bounds))
        if key == "line":
            x, y, u, v = (coord(node, prop) for prop in ("x1", "y1", "x2", "y2"))
            if x != u and y != v:
                raise ValueError("G38 requires orthogonal leader segments")
            name = "leader-" + node.attrib["data-leader"]
            if name in endpoints and endpoints[name] != (x, y):
                raise ValueError("Disconnected leader segments")
            endpoints[name] = (u, v)
            bounds = (min(x, u)-.5, min(y, v)-.5, max(x, u)+.5, max(y, v)+.5)
            leaders.append((name, bounds))
        if len(labels) + len(leaders) > 1000:
            raise ValueError("Too many single-page annotations")
    complete = sorted(views) == sorted(VIEWS) and len(labels) >= 20 and len(endpoints) >= 8
    report.check("FOUR_VIEWS", "sheet", complete, views, list(VIEWS),
                 "Include TOP, ISO, FRONT and SIDE with their annotations.")
    for key, (a, b, c, d) in labels + leaders:
        if a < 0 or b < 0 or c > WIDTH or d > HEIGHT:
            outside.append(key)
    for (i, a), (j, b) in combinations(labels + leaders, 2):
        if i == j and i.startswith("leader-"):
            continue  # consecutive elbows belong to one connected leader
        if _intersect(a, b):
            collisions.append([i, j])
    report.check("ANNOTATION_BOUNDS", "sheet", not outside, outside, [], "Annotation outside the sheet.")
    report.check("LABEL_COLLISION", "sheet", not collisions, collisions, [], "Overlapping labels or leaders.")
    report.metrics.update(label_count=len(labels), leader_count=len(set(i for i, _ in leaders)),
                          collision_count=len(collisions), outside_count=len(outside), view_count=len(views))
    return dict(views=views, collisions=collisions, outside=outside)


def audit_shop_sheet(svg: str) -> dict:
    """Validate generated SVG, including out-of-bounds labels and leader crossings."""
    result = Audit("G38")
    try:
        return result.report(**_measure(svg, result))
    except (ET.ParseError, ValueError, TypeError, KeyError, OverflowError) as exc:
        result.check("INVALID_SPEC", "sheet", False, None, "plain shop SVG", str(exc))
        return result.report()


def render_shop_sheet_html(spec: dict) -> str:
    """Standalone viewer. A view selector aids inspection without changing print output."""
    svg = render_shop_sheet_svg(spec)
    options = "".join(f'<option value="{key}">{name.title()}</option>' for key, name in VIEWS.items())
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Four-view shop sheet · ArchLux v{__version__}</title>
<style>
body{{margin:0;background:#FFFFFF;color:#1e302e;font:100%/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums}}
header{{display:flex;flex-wrap:wrap;align-items:center;gap:.7rem 1rem;padding:1rem;border-block-end:1px solid #9caeaa}}
h1{{font-size:1.25rem;line-height:1.2;margin:0 auto 0 0}}
select,button{{font:inherit;color:inherit;border:1px solid #64736e;background:white;padding:.45rem;min-block-size:2.8rem;cursor:pointer}}
a{{color:inherit}}:focus-visible{{outline:3px solid #0769bc;outline-offset:2px}}
main{{overflow:auto;max-block-size:calc(100dvh - 6rem)}}
svg{{display:block;inline-size:100%;min-inline-size:80rem;block-size:auto}}
svg.focus{{min-inline-size:39rem;max-inline-size:70rem;margin:auto}}
@page{{size:A3 landscape;margin:0}}
@media print{{header{{display:none}}main{{overflow:visible;max-block-size:none}}svg,svg.focus{{inline-size:420mm;block-size:297mm;min-inline-size:0;max-inline-size:none}}}}
</style></head><body>
<header><h1>Four-view shop sheet</h1>
<label for="view">Inspect</label><select id="view"><option value="">Full sheet</option>{options}</select>
<button type="button" id="print">Print A3</button></header>
<main tabindex="0" aria-label="Scrollable fabrication drawing">
{svg}
</main>
<script>
const svg=document.querySelector("svg"), menu=document.getElementById("view"), full=svg.getAttribute("viewBox");
function inspect(key) {{
  svg.classList.toggle("focus",Boolean(key));
  const rect=key?document.getElementById(key).querySelector("rect"):null;
  svg.setAttribute("viewBox",rect?[rect.x.baseVal.value-5,rect.y.baseVal.value-5,758,440].join(" "):full);
  document.querySelector("main").scrollTo(0,0);
}}
menu.addEventListener("change",()=>inspect(menu.value));
document.getElementById("print").addEventListener("click",()=>window.print());
window.addEventListener("beforeprint",()=>inspect(""));
window.addEventListener("afterprint",()=>inspect(menu.value));
</script></body></html>"""


def compile_shop_sheet(spec: dict, out_svg: str | Path, *, out_html: str | Path | None = None) -> dict:
    """Validate all requested formats in memory, then publish the sheet."""
    paths = [Path(out_svg)]
    if out_html is not None:
        paths.append(Path(out_html))
        if paths[0].resolve() == paths[1].resolve():
            raise ValueError("SVG and HTML output paths must differ")
    svg, report = _checked_sheet(spec)
    payloads = [svg] if out_html is None else [svg, render_shop_sheet_html(spec)]
    for path, payload in zip(paths, payloads):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload + "\n", encoding="utf-8")
    return report
