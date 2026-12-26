"""Shared millimetre drawing primitives for the interior construction detail sheet."""

from __future__ import annotations

import math
from dataclasses import dataclass
from html import escape

from archlux.architectural_junctions import Junction, Point, _rect

WIDTH, HEIGHT = 1360, 960
# Layer, ACI, ink, wash and hatch pitch. Zero pitch means no hatching.
_PENS = {
    "FRAME": (8, "#97a5a8", "none", 0),
    "TITLE": (7, "#142f3a", "none", 0),
    "NOTES": (7, "#283e48", "none", 0),
    "DIMENSIONS": (4, "#006d71", "none", 0),
    "HATCH": (8, "#8b9896", "none", 0),
    "GYPSUM": (7, "#25414a", "#eef2f2", 6),
    "BLACK": (7, "#152730", "#152730", 0),
    "PLYWOOD": (32, "#714f36", "#f2e3cb", 5),
    "LAMINATE": (34, "#604c3a", "#e6cfac", 5),
    "METAL": (5, "#234953", "#a9bfc5", 0),
    "LED": (2, "#ce650f", "#ffb541", 0),
    "TILE": (3, "#305857", "#d1e1dd", 7),
    "CEMENT": (9, "#586b70", "#e5e8e6", 9),
    "SEAL": (8, "#65716a", "#b9c6c5", 0),
}


@dataclass(frozen=True)
class Entity:
    layer: str
    points: tuple[Point, ...]
    text: str = ""
    height: float = 0.0
    centered: bool = False


@dataclass(frozen=True)
class Dimension:
    start: Point
    end: Point
    line: Point
    midpoint: Point
    picture: list[Entity]


def _hatch(points, pitch):
    """Intersect x+y = c with a simple polygon, including concave profiles."""
    sums = [x + y for x, y in points]
    value = pitch * math.ceil(min(sums) / pitch)
    while value < max(sums):
        hits = []
        for a, b in zip(points, points[1:] + points[:1]):
            lo, hi = sum(a), sum(b)
            if min(lo, hi) <= value < max(lo, hi):
                t = (value - lo) / (hi - lo)
                hits.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
        hits.sort()
        for a, b in zip(hits[::2], hits[1::2]):
            if math.dist(a, b) > 0.1:
                yield Entity("HATCH", (a, b))
        value += pitch


def _clip(points, axis, limit, sign=1):
    """Clip a profile to a drafting break without changing its scale."""
    out = []
    for a, b in zip(points, points[1:] + points[:1]):
        inside = sign * (a[axis] - limit) <= 0
        if inside:
            out.append(a)
        if inside != (sign * (b[axis] - limit) <= 0):
            t = (limit - a[axis]) / (b[axis] - a[axis])
            out.append(tuple(u + t * (v - u) for u, v in zip(a, b)))
    return out


class Sheet:
    def __init__(self):
        self.entities = []
        self.dimensions = []
        self.origin = (0, 0)

    def at(self, p):
        return (p[0] + self.origin[0], p[1] + self.origin[1])

    def line(self, a, b, layer="NOTES"):
        self.entities.append(Entity(layer, (self.at(a), self.at(b))))

    def label(self, p, text, height=4.1, layer="NOTES", centered=False):
        self.entities.append(Entity(layer, (self.at(p),), text, height, centered))

    def polygon(self, points, layer):
        if not points:
            return
        layer = layer.upper()
        pts = tuple(self.at(p) for p in points)
        self.entities.append(Entity(layer, pts))
        if pitch := _PENS[layer][3]:
            self.entities.extend(_hatch(pts, pitch))

    def parts(self, junction, *, omit=(), clip_height=None):
        for p in junction.parts:
            if p.role in omit:
                continue
            profile = p.profile_mm
            if clip_height is not None:
                profile = _clip(profile, 1, clip_height)
            self.polygon(profile, p.finish)

    def detail(self, left, bottom, right, top, number, title, subtitle):
        self.origin = (0, 0)
        self.polygon(_rect(left, bottom, right, top), "FRAME")
        self.label((left + 10, top - 17), f"DTL-{number:02}", 7, "DIMENSIONS")
        self.label((left + 62, top - 17), title, 7, "TITLE")
        self.label((left + 10, bottom + 10), subtitle, 4.3)
        self.line((left, top - 26), (right, top - 26), "FRAME")

    def leader(self, point, elbow, text):
        self.line(point, elbow)
        self.line(elbow, (elbow[0] + 10, elbow[1]))
        self.label((elbow[0] + 12, elbow[1] - 1.5), text)

    def dim(self, a, b, at):
        """Native aligned DXF dimension and its identical plotted SVG picture."""
        a, b = self.at(a), self.at(b)
        horizontal = a[1] == b[1]
        if not horizontal and a[0] != b[0]:
            raise ValueError("Dimensions require parallel witness lines")
        k = 1 if horizontal else 0
        line = self.origin[k] + at
        direction = 1 if line >= a[k] else -1
        length = math.dist(a, b)
        if not length:
            raise ValueError("Zero-length dimension")
        picture = []

        def project(p, u, v):
            return (p[0] + u, line + v) if horizontal else (line + v, p[1] + u)

        def stroke(p, q):
            picture.append(Entity("DIMENSIONS", (p, q)))

        for point in (a, b):
            stroke(project(point, 0, point[k] - line + direction), project(point, 0, 3 * direction))
            stroke(project(point, -1.8, -1.8), project(point, 1.8, 1.8))
        stroke(project(a, -2, 0), project(b, 2, 0))
        mid = project(a, length / 2, 3 if horizontal else 8)
        if not horizontal:
            mid = (mid[0], mid[1] - 1.6)
        picture.append(Entity("DIMENSIONS", (mid,), f"{length:g}", 4.6, True))
        self.dimensions.append(Dimension(a, b, project(b, 0, 0), mid, picture))


def draw_sheet(details: list[Junction]) -> Sheet:
    s = Sheet()
    gap, cove, pelmet, cabinet, wet, jolly, flush, _ = details
    s.label((20, 920), "ARCHLUX", 15, "TITLE")
    s.label((154, 923), "INTERIOR CONSTRUCTION   /   STANDARD SECTIONS", 8, "DIMENSIONS")
    s.label((1114, 923), "01    /    06 DETAILS     +     1:1 MM", 7, "TITLE")
    s.line((20, 908), (1340, 908), "TITLE")
    s.label(
        (20, 14),
        "All dimensions in millimetres. Verify substrates, waterproofing and service clearances on site.",
        4.6,
    )
    s.label((1105, 14), "MODEL SPACE     /     1 UNIT = 1 MM", 4.6, "DIMENSIONS")

    s.detail(
        20,
        590,
        450,
        892,
        1,
        "GYPSUM W-SHADOW GAP",
        "Folded black lining   /   1.2 sheet   /   clear reveal measured between returns",
    )
    s.origin = (142, 719)
    s.polygon(_rect(-45, -72, 0, 115), "cement")
    s.parts(gap)
    w, depth = gap.measurements["gap_width_mm"], gap.measurements["gap_depth_mm"]
    left = gap.parts[0].profile_mm[1][0]
    s.dim((left, 0), (left + w, 0), -37)
    s.dim((left + w, 0), (left + w, depth), 155)
    s.leader((left + w / 2, depth), (52, 80), "Folded W-channel with black recess")
    s.leader((17, 0), (64, -59), "L-bead return")
    s.leader((103, 12.5), (148, 48), "12.5 plasterboard")
    s.label((-112, 84), "MASONRY", 4.4)
    s.line((-80, 82), (-45, 82))

    s.detail(
        460,
        590,
        890,
        892,
        2,
        "UPLIGHT COVE   /   3000K",
        "Keep the lip above the shelf. Check the sightline to the far edge of the ceiling wash.",
    )
    s.origin = (515, 645)
    s.parts(cove)
    p, setback, lip = (cove.measurements[k] for k in ("shelf_proj_mm", "led_setback_mm", "lip_upstand_mm"))
    s.dim((0, 0), (p, 0), -20)
    s.dim((p - setback, 22.5), (p, 22.5), 59)
    s.dim((p, 12.5), (p, 12.5 + lip), 150)
    s.dim((0, 0), (0, 180), -28)
    s.line((p - setback, 22.5), (p + 200, 180), "LED")
    s.line((p - setback, 22.5), (0, 180), "LED")
    s.leader((p - setback, 22.5), (58, 119), "3000K LED on aluminium channel")
    s.leader((p, 34.5), (182, 53), "Upstand above shelf")

    s.detail(
        900,
        590,
        1340,
        892,
        3,
        "DOUBLE CURTAIN PELMET",
        "Double S-fold track pocket   /   anchor both channels into continuous plywood",
    )
    s.origin = (960, 649)
    s.parts(pelmet)
    w, h = pelmet.measurements["width_mm"], pelmet.measurements["depth_mm"]
    s.line((0, -10), (0, 183), "METAL")
    s.dim((0, 0), (w, 0), -21)
    s.dim((w, 0), (w, h), 288)
    s.dim((0, h), (0, h + 18), -26)
    s.leader((w * 0.28, h - 14), (64, 87), "Sheer track")
    s.leader((w * 0.72, h - 14), (108, 52), "Drape track")
    s.leader((w - 10, h + 18), (212, 198), "Plywood backer")

    s.detail(
        20,
        285,
        805,
        580,
        4,
        "CABINET   /   REAR VOID AND SKIRTING NOTCH",
        "Broken section at 150 above floor. Exposed gable closes to wall above the relief. Separate front doors by 1.8.",
    )
    s.origin = (100, 340)
    s.polygon(_rect(-22, -15, 0, 166), "cement")
    s.line((-30, 0), (638, 0))
    s.parts(cabinet, omit=("end_gable", "scribe", "side_panel", "door_2"), clip_height=150)
    data = cabinet.measurements
    s.parts(jolly, omit=("top_grout_seal",))
    d, toe, toe_h = data["depth_mm"], data["toe_recess_mm"], data["toe_height_mm"]
    s.dim((0, 150), (data["rear_void_mm"], 150), 182)
    s.dim((0, 0), (d, 0), -21)
    s.dim((d - toe, 0), (d, 0), 33)
    s.dim((d, 0), (d, toe_h), d + 26)
    s.leader((20, 130), (79, 164), "Clear wiring void")
    s.leader((39, 88), (105, 107), "9 back panel")
    s.leader((d - toe - 18, 30), (468, 41), "Toe kick")
    s.leader((d - 8, 143), (620, 166), "Door")
    # Separate section through the exposed end panel at the same datum.
    s.origin = (372, 436)
    s.label((-10, 110), "GABLE CUT   /   REAR EDGE", 4.3, "TITLE")
    gable = next(p for p in cabinet.parts if p.role == "end_gable")
    cut = _clip(_clip(gable.profile_mm, 0, 80), 1, 103)
    s.polygon(cut, "laminate")
    s.parts(jolly)
    s.dim((0, 0), (0, data["notch_height_mm"]), -24)
    s.dim((0, 0), (data["notch_depth_mm"], 0), -10)
    s.leader((data["notch_depth_mm"], 92), (99, 85), "Rear relief")
    s.leader((6, 45), (103, 40), "Existing tile")

    s.detail(
        815,
        285,
        1340,
        580,
        6,
        "JOLLY MITER AND FLUSH SKIRTING",
        "Porcelain with a sealed top bevel   /   flush option with a recessed black reveal",
    )
    s.origin = (880, 350)
    s.polygon(_rect(-22, 0, 0, 144), "cement")
    s.parts(jolly)
    s.line((-27, 0), (54, 0))
    s.dim((11, 0), (11, 90), 34)
    s.dim((0, 0), (11, 0), -21)
    s.leader((9, 90), (31, 139), "Sealed bevel")
    s.label((-27, 167), "PROJECTING", 4.5, "TITLE")
    s.origin = (1065, 380)
    s.label((-66, 137), "CORNER PLAN   /   45 DEG", 4.5, "TITLE")
    tile = jolly.parts[0]
    n = len(tile.profile_mm)
    for i in (0, 2 * n):
        outline = [
            (tile.vertices[k][0] * 1000 - 1000, tile.vertices[k][1] * 1000) for k in (i, i + 1, i + n + 1, i + n)
        ]
        s.polygon(_clip(_clip(outline, 0, -77, -1), 1, -45, -1), "tile")
    s.line((0, 0), (11, 11), "BLACK")
    s.leader((6, 6), (22, 53), "Jolly joint")
    s.origin = (1210, 343)
    s.label((-27, 195), "FLUSH", 4.5, "TITLE")
    s.polygon(_rect(-34, 0, -11, 160), "cement")
    s.parts(flush)
    s.line((-40, 0), (65, 0))
    s.dim((0, 90), (0, 100), 34)
    s.dim((-10, 160), (0, 160), 176)
    s.leader((-9, 96), (34, 62), "10 x 10 reveal")

    s.detail(
        20,
        36,
        1340,
        275,
        5,
        "WET-AREA DROP CURB   /   SCREED FALL",
        "Slope to the linear drain. Coordinate the membrane return and termination with the selected waterproofing system.",
    )
    s.origin = (237, 152)
    s.parts(wet)
    drop, run = wet.measurements["drop_mm"], wet.measurements["run_mm"]
    start = wet.parts[2].profile_mm[0][0]
    end = run + start
    s.dim((start, -drop), (end, -drop), 47)
    s.dim((0, -drop), (0, 0), 49)
    s.dim((end, -drop - 12.5), (end, -drop), end + 56)
    s.line((end, -drop), (end + 60, -drop), "DIMENSIONS")
    s.leader((-4, -4), (-60, 57), "8 x 8 chamfer")
    s.label((-178, 15), "DRY   /   FFL 0", 5, "TITLE")
    s.label((120, -18), "WET   /   FFL -35", 5, "TITLE")
    s.label((490, -12), "FALL   1 : 80", 5, "DIMENSIONS")
    s.line((453, -20), (600, -22), "DIMENSIONS")
    s.line((588, -18), (600, -22), "DIMENSIONS")
    s.line((588, -26), (600, -22), "DIMENSIONS")
    s.leader((end + 18, -51), (905, 11), "Linear drain")
    return s


def _fmt(x):
    return f"{x:.6f}".rstrip("0").rstrip(".") if isinstance(x, float) else str(x)


def svg(sheet: Sheet) -> str:
    """Plot in physical millimetres with y-up CAD points converted to SVG coordinates."""
    lines = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}mm" height="{HEIGHT}mm" '
            f'viewBox="0 0 {WIDTH} {HEIGHT}" font-family="Inter, DejaVu Sans, sans-serif">'
        ),
        "<title>ArchLux interior construction details, 1:1 millimetres</title>",
        '<rect width="100%" height="100%" fill="#fff"/>',
    ]
    for entity in [*sheet.entities, *(e for dim in sheet.dimensions for e in dim.picture)]:
        layer = entity.layer
        _, color, fill, _ = _PENS[layer]
        if entity.text:
            x, y = entity.points[0]
            weight = 680 if layer == "TITLE" or entity.height >= 7 else 520
            anchor = "middle" if entity.centered else "start"
            lines.append(
                f'<text x="{_fmt(x)}" y="{_fmt(HEIGHT - y)}" font-size="{entity.height * 1.25:g}" '
                f'text-anchor="{anchor}" fill="{color}" font-weight="{weight}">{escape(entity.text)}</text>'
            )
        else:
            pts = " ".join(f"{_fmt(x)},{_fmt(HEIGHT - y)}" for x, y in entity.points)
            tag = "polygon" if len(entity.points) > 2 else "polyline"
            width = {"FRAME": 0.4, "DIMENSIONS": 0.42, "NOTES": 0.4, "HATCH": 0.23}.get(layer, 0.65)
            lines.append(
                f'<{tag} points="{pts}" fill="{fill if tag == "polygon" else "none"}" '
                f'stroke="{color}" stroke-linejoin="round" stroke-width="{width}"/>'
            )
    return "\n".join([*lines, "</svg>", ""])


def dxf(sheet: Sheet) -> str:
    """ASCII R2000 model space with anonymous picture blocks for aligned dimensions."""
    lines = []
    serial = 0

    def handle():
        nonlocal serial
        serial += 1
        return f"{serial:X}"

    def emit(*pairs):
        lines.extend(_fmt(v) for v in pairs)

    def point(code, xy):
        emit(code, xy[0], code + 10, xy[1], code + 20, 0)

    def table(name, rows):
        owner = handle()
        emit(0, "TABLE", 2, name, 5, owner, 330, 0, 100, "AcDbSymbolTable", 70, len(rows))
        if name == "DIMSTYLE":
            emit(100, "AcDbDimStyleTable", 71, 1)
        for ident, subclass, attrs in rows:
            emit(
                0,
                name,
                105 if name == "DIMSTYLE" else 5,
                ident,
                330,
                owner,
                100,
                "AcDbSymbolTableRecord",
                100,
                subclass,
                *attrs,
            )
        emit(0, "ENDTAB")

    def entity_header(kind, owner, layer, subclass):
        emit(0, kind, 5, handle(), 330, owner, 100, "AcDbEntity", 8, layer, 100, subclass)

    def entity(e, owner):
        pts = e.points
        if e.text:
            entity_header("TEXT", owner, e.layer, "AcDbText")
            point(10, pts[0])
            emit(40, e.height, 1, e.text, 7, "Standard", 72, int(e.centered))
            point(11, pts[0])
            emit(100, "AcDbText", 73, 0)
        elif len(pts) == 2:
            entity_header("LINE", owner, e.layer, "AcDbLine")
            point(10, pts[0])
            point(11, pts[1])
        else:
            entity_header("LWPOLYLINE", owner, e.layer, "AcDbPolyline")
            emit(90, len(pts), 70, 1)
            for x, y in pts:
                emit(10, x, 20, y)

    emit(
        0,
        "SECTION",
        2,
        "HEADER",
        9,
        "$ACADVER",
        1,
        "AC1015",
        9,
        "$INSUNITS",
        70,
        4,
        9,
        "$MEASUREMENT",
        70,
        1,
        9,
        "$HANDSEED",
        5,
        "10000",
        9,
        "$EXTMIN",
    )
    point(10, (0, 0))
    emit(9, "$EXTMAX")
    point(10, (WIDTH, HEIGHT))
    emit(0, "ENDSEC", 0, "SECTION", 2, "TABLES")
    table(
        "LTYPE",
        [
            (handle(), "AcDbLinetypeTableRecord", (2, name, 70, 0, 3, "Solid", 72, 65, 73, 0, 40, 0))
            for name in ("ByBlock", "ByLayer", "Continuous")
        ],
    )
    table(
        "LAYER",
        [
            (handle(), "AcDbLayerTableRecord", (2, name, 70, 0, 62, color, 6, "Continuous"))
            for name, color in [("0", 7), *((key, val[0]) for key, val in _PENS.items())]
        ],
    )
    style = handle()
    table(
        "STYLE",
        [
            (
                style,
                "AcDbTextStyleTableRecord",
                (2, "Standard", 70, 0, 40, 0, 41, 1, 50, 0, 71, 0, 42, 4.6, 3, "txt", 4, ""),
            )
        ],
    )
    table(
        "DIMSTYLE",
        [(handle(), "AcDbDimStyleTableRecord", (2, "Standard", 70, 0, 40, 1, 140, 4.6, 144, 1, 271, 1, 340, style))],
    )
    blocks = {"*Model_Space": handle(), "*Paper_Space": handle()}
    pictures = {f"*D{i}": dim for i, dim in enumerate(sheet.dimensions, 1)}
    blocks.update((name, handle()) for name in pictures)
    table("BLOCK_RECORD", [(ident, "AcDbBlockTableRecord", (2, name)) for name, ident in blocks.items()])
    emit(0, "ENDSEC", 0, "SECTION", 2, "BLOCKS")
    for name, owner in blocks.items():
        entity_header("BLOCK", owner, "0", "AcDbBlockBegin")
        emit(2, name, 70, int(name in pictures))
        point(10, (0, 0))
        emit(3, name, 1, "")
        if name in pictures:
            for e in pictures[name].picture:
                entity(e, owner)
        entity_header("ENDBLK", owner, "0", "AcDbBlockEnd")
    emit(0, "ENDSEC", 0, "SECTION", 2, "ENTITIES")
    model = blocks["*Model_Space"]
    for e in sheet.entities:
        entity(e, model)
    for name, dim in pictures.items():
        entity_header("DIMENSION", model, "DIMENSIONS", "AcDbDimension")
        emit(2, name)
        point(10, dim.line)
        point(11, dim.midpoint)
        emit(70, 33, 1, "<>", 3, "Standard", 100, "AcDbAlignedDimension")
        point(13, dim.start)
        point(14, dim.end)
    emit(0, "ENDSEC", 0, "EOF")
    return "\n".join(lines) + "\n"
