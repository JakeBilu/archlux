"""G46 · a restricted, round-trippable AC1027 drafting dialect in millimetres.

All geometry is modelspace geometry. Typed XDATA identifies relationships
such as segment-to-master and seat-to-table. The audit independently measures
the geometry and displayed labels read back from the emitted group pairs.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from itertools import pairwise
from pathlib import Path
from typing import Iterator
from unicodedata import east_asian_width

from ._craft import Audit, choice, items, length, number

LAYERS = {
    "A-WALL": (7, 35), "A-COLS": (8, 40), "A-DOOR": (1, 18), "A-GLAZ": (4, 18),
    "A-JOIN-BASE": (3, 20), "A-JOIN-UPPR": (5, 18), "A-FURN": (8, 18),
    "M-ELEC": (6, 18), "A-ANNO-DIMS": (2, 13), "A-ANNO-TEXT": (7, 15),
}
TAGS = {
    "living": "LIVING / 客厅", "kitchen": "KITCHEN / 厨房", "dining": "DINING / 餐厅",
    "office": "OFFICE / 办公室", "bedroom": "BEDROOM / 卧室", "bathroom": "BATH / 浴室",
    "study": "STUDY / 书房", "balcony": "BALCONY / 阳台", "corridor": "HALL / 走廊",
    "pantry": "PANTRY / 茶水间", "room": "ROOM / 房间",
}
TOLERANCE_MM = .05
H = 95
MAX_COORD = 1_000_000
MAX_ENTITIES = 6000
Point = tuple[float, float]


def demo_dxf_spec() -> dict:
    """An open living room beside a kitchen with independent dimension strings."""
    return {
        "walls": [[0, 0, 600, 150], [1500, 0, 9000, 150], [0, 150, 150, 5850],
                  [8850, 150, 9000, 5850], [0, 5850, 1800, 6000], [4200, 5850, 9000, 6000],
                  [5450, 150, 5600, 1700], [5450, 2900, 5600, 5850]],
        "columns": [[150, 5500, 500, 5850], [8500, 150, 8850, 500]],
        "glazing": [[1800, 5890, 4200, 5960]],
        "doors": [{"hinge_mm": [600, 150], "latch_mm": [1500, 150], "sweep_deg": 90}],
        "joinery": [
            {"kind": "base", "bounds_mm": [5700, 5250, 8800, 5850], "bottom_mm": 0, "height_mm": 850},
            {"kind": "upper", "bounds_mm": [5700, 5500, 8800, 5850], "bottom_mm": 1450,
             "height_mm": 800, "linetype": "DASHED"},
        ],
        "fixtures": [
            {"kind": "table", "bounds_mm": [2250, 2750, 3450, 3450]},
            {"kind": "sink", "bounds_mm": [5950, 5330, 6700, 5780]},
            {"kind": "hob", "bounds_mm": [7700, 5330, 8500, 5780]},
        ],
        "seats": [
            {"kind": "sofa", "bounds_mm": [1800, 1400, 3900, 2300], "front_deg": 90, "focus": 0},
            {"kind": "chair", "bounds_mm": [4075, 2725, 4825, 3475], "front_deg": 180, "focus": 0},
        ],
        "electrical_mm": [[450, 2050], [8630, 3050], [6890, 5110]],
        "rooms": [{"kind": "living", "at_mm": [2850, 4500], "height_mm": 160},
                  {"kind": "kitchen", "at_mm": [7150, 3600], "height_mm": 160}],
        "chains": [
            {"axis": "x", "scope": "exterior", "start_mm": 0, "baseline_mm": -360, "side": -1,
             "segments_mm": [600, 900, 3950, 3550], "overall_mm": 9000},
            {"axis": "y", "scope": "exterior", "start_mm": 0, "baseline_mm": -360, "side": -1,
             "segments_mm": [1700, 1200, 3100], "overall_mm": 6000},
            {"axis": "x", "scope": "interior", "start_mm": 5700, "baseline_mm": 4700, "side": -1,
             "segments_mm": [1200, 700, 1200], "overall_mm": 3100},
        ],
    }


def _scalar(value):
    return number(value, "coordinate", minimum=-MAX_COORD)


def _point(value) -> Point:
    x, y = items(value, "XY", 2)
    return _scalar(x), _scalar(y)


def _rectangle(raw):
    if isinstance(raw, list) and len(raw) == 4 and isinstance(raw[0], list):
        return [_point(point) for point in raw]
    a, b, x, y = [_scalar(v) for v in items(raw, "rectangle", 4)]
    if a >= x or b >= y:
        raise ValueError("Supply increasing rectangle bounds in mm")
    return [(a, b), (x, b), (x, y), (a, y)]


def _middle(points):
    return tuple((a+b)/2 for a, b in zip(points[0], points[2]))


def _fmt(n):
    result = f"{n:.6f}".rstrip("0").rstrip(".")
    return "0" if result == "-0" else result


def _make_entities(spec):
    entities = []

    def add(kind, layer, role, points, **fields):
        entities.append(dict(type=kind, layer=layer, role=role, points=points, **fields))

    def trace(layer, role, p, q):
        add("LINE", layer, role, [p, q])

    dim = "A-ANNO-DIMS"
    for key, layer, symbol in (("walls", "A-WALL", "wall"), ("columns", "A-COLS", "column"),
                               ("glazing", "A-GLAZ", "glass")):
        for j, rect in enumerate(items(spec[key], key, 500)):
            add("LWPOLYLINE", layer, f"{symbol}.{j}", _rectangle(rect))
    for i, door in enumerate(items(spec["doors"], "doors")):
        p, q = _point(door["hinge_mm"]), _point(door["latch_mm"])
        angle = number(door["sweep_deg"], "swing angle", minimum=-179, maximum=179)
        start = math.degrees(math.atan2(q[1]-p[1], q[0]-p[0]))
        radius = math.dist(p, q)
        end = start+angle
        add("ARC", "A-DOOR", f"swing.{i}", [p], radius=radius,
            start=min(start, end) % 360, end=max(start, end) % 360)
        trace("A-DOOR", f"leaf.{i}", p, (p[0]+radius*math.cos(math.radians(end)),
                                         p[1]+radius*math.sin(math.radians(end))))
    for i, box in enumerate(items(spec["joinery"], "joinery")):
        kind = choice(box, "kind", ("upper", "base"))
        line = box.get("linetype", "DASHED" if kind == "upper" else "CONTINUOUS")
        if line not in ("DASHED", "CONTINUOUS", "BYLAYER"):
            raise ValueError("Use a defined cabinet line type")
        add("LWPOLYLINE", "A-JOIN-UPPR" if kind == "upper" else "A-JOIN-BASE", f"{kind}.{i}",
            _rectangle(box["bounds_mm"]), levels=[number(box["bottom_mm"]), length(box, "height_mm")],
            linetype=line)
    for i, item in enumerate(items(spec["fixtures"], "fixtures", 250)):
        kind = choice(item, "kind", ("sink", "hob", "tv", "table", "furniture"))
        layer = "A-JOIN-BASE" if kind in ("sink", "hob") else "A-FURN"
        add("LWPOLYLINE", layer, f"{kind}.{i}", _rectangle(item["bounds_mm"]))
    for i, seat in enumerate(items(spec["seats"], "seats", 200)):
        kind = choice(seat, "kind", ("sofa", "chair"))
        idx = seat["focus"]
        if type(idx) is not int or not 0 <= idx < len(spec["fixtures"]):
            raise ValueError("Choose a seating focal object by its fixture index")
        points = _rectangle(seat["bounds_mm"])
        add("LWPOLYLINE", "A-FURN", f"{kind}.{i}.{idx}", points)
        t = math.radians(number(seat["front_deg"], "front angle", minimum=-360, maximum=360))
        x, y = _middle(points)
        radius = min(math.dist(points[0], points[1]), math.dist(points[1], points[2]))*.4
        dx, dy = radius*math.cos(t), radius*math.sin(t)
        trace("A-FURN", f"front.{i}", (x, y), (x+dx, y+dy))
        for j, k in enumerate((-.19, .19)):
            trace("A-FURN", f"arrow.{i}.{j}", (x+dx, y+dy), (x+.7*dx-k*dy, y+.7*dy+k*dx))
    for i, pt in enumerate(items(spec["electrical_mm"], "electrical points", 250)):
        x, y = _point(pt)
        for k in (0, 1):
            trace("M-ELEC", f"power.{i}.{k}", (x-65*k, y-65*(1-k)), (x+65*k, y+65*(1-k)))
    for i, room in enumerate(items(spec["rooms"], "room tags", 150)):
        add("MTEXT", "A-ANNO-TEXT", f"room.{i}", [_point(room["at_mm"])],
            text=TAGS[choice(room, "kind", TAGS)], height=length(room, "height_mm"), vertical=False)
    for i, chain in enumerate(items(spec["chains"], "chains", 40)):
        vertical = choice(chain, "axis", ("x", "y")) == "y"
        scope = choice(chain, "scope", ("interior", "exterior"))
        side = choice(chain, "side", (-1, 1))
        if type(side) is not int:
            raise ValueError("Select a side of the dimension line")
        baseline = _scalar(chain["baseline_mm"])
        origin = _scalar(chain["start_mm"])
        master = length(chain, "overall_mm")
        spans = items(chain["segments_mm"], "dimension segments", 60)
        if not spans:
            raise ValueError("Measure each dimension segment")

        def point(u, v):
            return (v, u) if vertical else (u, v)

        x = origin
        for j, width in enumerate([*spans, master]):
            value = number(width, "dimension", minimum=.001)
            total = j == len(spans)
            a = origin if total else x
            b = a+value
            y = baseline+side*360 if total else baseline
            role = f"master.{i}.{scope}" if total else f"segment.{i}.{j}"
            trace(dim, role, point(a, y), point(b, y))
            add("MTEXT", dim, f"total.{i}" if total else f"label.{i}.{j}",
                [point((a+b)/2, y+side*145)], text=_fmt(value), height=H, vertical=vertical)
            for k, pos in enumerate((a, b)):
                if k == 0 and j and not total:
                    continue
                tick = f"end.{i}.{k}" if total else f"tick.{i}.{j+k}"
                trace(dim, tick, point(pos-50, y-50), point(pos+50, y+50))
            x = b
    return entities


def _pairs(tags):
    return "".join(f"{code}\n{value}\n" for code, value in tags)


def _frame():
    """Static tables shared with the offline writer. Handles below 100 are reserved."""
    head = [(0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1027"),
            (9, "$DWGCODEPAGE"), (3, "ANSI_1252"), (9, "$HANDSEED"), (5, "10000"),
            (9, "$INSUNITS"), (70, 4), (9, "$MEASUREMENT"), (70, 1),
            (9, "$LUNITS"), (70, 2), (9, "$LUPREC"), (70, 2),
            (9, "$EXTMIN"), (10, "@x0"), (20, "@y0"), (30, 0),
            (9, "$EXTMAX"), (10, "@x1"), (20, "@y1"), (30, 0),
            (0, "ENDSEC"), (0, "SECTION"), (2, "CLASSES"), (0, "ENDSEC"),
            (0, "SECTION"), (2, "TABLES")]

    def table(name, handle, subclass, entries):
        head.extend([(0, "TABLE"), (2, name), (5, handle), (330, 0), (100, "AcDbSymbolTable"), (70, len(entries))])
        if name == "DIMSTYLE":
            head.extend([(100, "AcDbDimStyleTable"), (71, 1)])
        for ident, data in entries:
            head.extend([(0, name), (105 if name == "DIMSTYLE" else 5, ident), (330, handle),
                         (100, "AcDbSymbolTableRecord"), (100, subclass), *data])
        head.append((0, "ENDTAB"))

    table("VPORT", "1", "AcDbViewportTableRecord", [("10", [
        (2, "*ACTIVE"), (70, 0), (10, 0), (20, 0), (11, 1), (21, 1), (12, "@cx"), (22, "@cy"),
        (16, 0), (26, 0), (36, 1), (40, "@height"), (41, 1.5), (42, 50), (72, 100), (281, 0)])])
    lines = []
    for i, name in enumerate(("ByBlock", "ByLayer", "CONTINUOUS", "DASHED")):
        dashed = name == "DASHED"
        data = [(2, name), (70, 0), (3, "Hidden overhead" if dashed else ""), (72, 65),
                (73, 2 if dashed else 0), (40, 180 if dashed else 0)]
        if dashed:
            data.extend([(49, 120), (74, 0), (49, -60), (74, 0)])
        lines.append((f"{17+i:X}", data))
    table("LTYPE", "2", "AcDbLinetypeTableRecord", lines)
    layers = []
    for i, (name, (color, weight)) in enumerate({"0": (7, -3), **LAYERS}.items()):
        layers.append((f"{32+i:X}", [(2, name), (70, 0), (62, color),
                                     (6, "DASHED" if name == "A-JOIN-UPPR" else "CONTINUOUS"), (370, weight)]))
    table("LAYER", "3", "AcDbLayerTableRecord", layers)
    table("STYLE", "4", "AcDbTextStyleTableRecord", [
        (handle, [(2, name), (70, 0), (40, 0), (41, 1), (50, 0), (71, 0), (42, 95), (3, font), (4, "")])
        for handle, name, font in (("30", "Standard", "txt.shx"), ("31", "ARCHLUX", "msyh.ttc"))])
    table("VIEW", "5", "AcDbViewTableRecord", [])
    table("UCS", "6", "AcDbUCSTableRecord", [])
    table("APPID", "7", "AcDbRegAppTableRecord", [
        ("32", [(2, "ACAD"), (70, 0)]), ("33", [(2, "ARCHLUX"), (70, 0)])])
    table("DIMSTYLE", "8", "AcDbDimStyleTableRecord", [
        ("34", [(2, "Standard"), (70, 0), (40, 1), (140, 95), (340, "31")])])
    spaces = (("*Model_Space", "40", "41", "42", "51"), ("*Paper_Space", "43", "44", "45", "52"))
    table("BLOCK_RECORD", "9", "AcDbBlockTableRecord", [
        (record, [(2, name), (340, layout), (70, 4), (280, 1), (281, 0)])
        for name, record, _, _, layout in spaces])
    head.extend([(0, "ENDSEC"), (0, "SECTION"), (2, "BLOCKS")])
    for name, record, start, end, _ in spaces:
        head.extend([(0, "BLOCK"), (5, start), (330, record), (100, "AcDbEntity"), (8, 0),
                     (100, "AcDbBlockBegin"), (2, name), (70, 0), (10, 0), (20, 0), (30, 0),
                     (3, name), (1, ""), (0, "ENDBLK"), (5, end), (330, record), (100, "AcDbEntity"),
                     (8, 0), (100, "AcDbBlockEnd")])
    head.extend([(0, "ENDSEC"), (0, "SECTION"), (2, "ENTITIES")])
    tail = [(0, "ENDSEC"), (0, "SECTION"), (2, "OBJECTS"),
            (0, "DICTIONARY"), (5, "46"), (330, 0), (100, "AcDbDictionary"), (281, 1),
            (3, "ACAD_GROUP"), (350, "47"), (3, "ACAD_LAYOUT"), (350, "50"),
            (0, "DICTIONARY"), (5, "47"), (330, "46"), (100, "AcDbDictionary"), (281, 1),
            (0, "DICTIONARY"), (5, "50"), (330, "46"), (100, "AcDbDictionary"), (281, 1),
            (3, "Model"), (350, "51"), (3, "Layout1"), (350, "52")]
    for i, (_, record, _, _, layout) in enumerate(spaces):
        tail.extend([(0, "LAYOUT"), (5, layout), (330, "50"), (100, "AcDbPlotSettings"),
                     (1, ""), (2, "none_device"), (4, ""), (6, ""), (40, 0), (41, 0), (42, 0), (43, 0),
                     (44, 420), (45, 297), (142, 1), (143, 1), (70, 1024 if not i else 0), (72, 1),
                     (100, "AcDbLayout"), (1, "Layout1" if i else "Model"), (70, 1), (71, i), (10, 0), (20, 0),
                     (11, 420), (21, 297), (14, 0), (24, 0), (34, 0), (15, 420), (25, 297), (35, 0), (330, record)])
    tail.extend([(0, "ENDSEC"), (0, "EOF")])
    return _pairs(head), _pairs(tail)


DXF_HEADER, DXF_TRAILER = _frame()


def _tags(e, handle) -> Iterator[tuple]:
    kind, pts = e["type"], e["points"]
    yield from [(0, kind), (5, handle), (330, "40"), (100, "AcDbEntity"), (8, e["layer"]),
                (6, e.get("linetype", "BYLAYER"))]
    if kind == "LWPOLYLINE":
        yield from [(100, "AcDbPolyline"), (90, len(pts)), (70, 1)]
        for x, y in pts:
            yield from [(10, _fmt(x)), (20, _fmt(y))]
    else:
        subclass = {"ARC": "AcDbCircle", "LINE": "AcDbLine", "MTEXT": "AcDbMText"}[kind]
        x, y = pts[0]
        yield from [(100, subclass), (10, _fmt(x)), (20, _fmt(y)), (30, 0)]
        if kind == "LINE":
            yield from [(11, _fmt(pts[1][0])), (21, _fmt(pts[1][1])), (31, 0)]
        elif kind == "ARC":
            yield from [(40, _fmt(e["radius"])), (100, "AcDbArc"), (50, _fmt(e["start"])), (51, _fmt(e["end"]))]
        else:
            vertical = int(e["vertical"])
            yield from [(40, _fmt(e["height"])), (41, 0), (71, 5), (72, 1), (1, e["text"]),
                        (7, "ARCHLUX"), (11, 1-vertical), (21, vertical), (31, 0)]
    yield from [(1001, "ARCHLUX"), (1000, e["role"])]
    for z in e.get("levels", ()):
        yield 1040, _fmt(z)


def _encode(entities):
    if not 1 <= len(entities) <= MAX_ENTITIES:
        raise ValueError("Supply a bounded architectural drawing")
    # Set the initial view from actual drawing coordinates. Labels extend
    # beyond insertion points, and hinges need room for the entire sweep.
    points = [p for e in entities for p in e["points"]]
    for e in entities:
        if e["type"] == "MTEXT":
            a, b, c, d = _text_bounds(e)
            points.extend(((a, b), (c, d)))
        if e["type"] == "ARC":
            x, y = e["points"][0]
            r = e["radius"]
            points.extend(((x-r, y-r), (x+r, y+r)))
    xs, ys = zip(*points)
    x, y, u, v = min(xs), min(ys), max(xs), max(ys)
    header = DXF_HEADER
    for key, n in (("@x0", x), ("@y0", y), ("@x1", u), ("@y1", v),
                   ("@cx", (x+u)/2), ("@cy", (y+v)/2), ("@height", 1.15*max(v-y, (u-x)/1.5))):
        header = header.replace(key, _fmt(n))
    body = "".join(_pairs(_tags(e, f"{i:X}")) for i, e in enumerate(entities, 256))
    return header+body+DXF_TRAILER


def _records(section):
    record = None
    for code, value in section:
        if code == 0:
            if record is not None:
                yield record
            record = defaultdict(list)
        if record is None:
            raise ValueError("Expected a DXF record boundary")
        record[code].append(value)
    if record is not None:
        yield record


def _one(record, code):
    value, = record[code]
    return value


def _val(record, code):
    return _scalar(float(_one(record, code)))


def _parse_entity(row):
    kind, role = _one(row, 0), _one(row, 1000)
    if not re.fullmatch(r"[a-z]+[.]\d{1,4}(?:[.](?:\d{1,4}|interior|exterior))?", role):
        raise ValueError("Malformed relationship key")
    if _one(row, 1001) != "ARCHLUX" or _one(row, 330) != "40" or row.get(67, ["0"]) != ["0"]:
        raise ValueError("Expected tagged modelspace geometry")
    subclasses = {"LINE": ["AcDbLine"], "LWPOLYLINE": ["AcDbPolyline"],
                  "ARC": ["AcDbCircle", "AcDbArc"], "MTEXT": ["AcDbMText"]}
    if kind not in subclasses or row[100] != ["AcDbEntity", *subclasses[kind]]:
        raise ValueError("Unsupported drawing object")
    fields = {"LINE": {11, 21, 30, 31}, "ARC": {40, 50, 51, 30},
              "LWPOLYLINE": {90, 70, 1040}, "MTEXT": {1, 7, 11, 21, 30, 31, 40, 41, 71, 72}}
    if row.keys()-fields[kind]-{0, 5, 330, 100, 8, 6, 10, 20, 67, 1000, 1001}:
        raise ValueError("Unsupported group code or transformed entity")
    layer = _one(row, 8)
    line = _one(row, 6).upper()
    if layer not in LAYERS or line not in ("BYLAYER", "CONTINUOUS", "DASHED"):
        raise ValueError("Unknown layer or line type")
    points = [(_scalar(float(a)), _scalar(float(b))) for a, b in zip(row[10], row[20], strict=True)]
    e = dict(type=kind, layer=layer, role=role, points=points, linetype=line)
    if kind == "LWPOLYLINE":
        if int(_one(row, 90)) != len(points) or len(points) != 4:
            raise ValueError("Require a four-corner outline")
        e.update(closed=int(_one(row, 70)) == 1, levels=[_scalar(float(z)) for z in row[1040]])
    else:
        if len(points) != 1 or _val(row, 30) != 0:
            raise ValueError("Expected planar millimetre geometry")
        if kind == "LINE":
            if _val(row, 31) != 0:
                raise ValueError("Expected a planar line")
            points.append((_val(row, 11), _val(row, 21)))
        elif kind == "ARC":
            e.update(start=_val(row, 50), end=_val(row, 51), radius=_val(row, 40))
        else:
            value = _one(row, 1)
            vector = (_val(row, 11), _val(row, 21), _val(row, 31))
            if (vector not in ((1, 0, 0), (0, 1, 0)) or _val(row, 41) != 0 or _one(row, 71) != "5"
                    or _one(row, 72) != "1" or _one(row, 7) != "ARCHLUX" or not 20 <= _val(row, 40) <= 500):
                raise ValueError("Require unwrapped, centred architectural lettering")
            if value not in TAGS.values() and not re.fullmatch(r"[0-9]{1,7}(?:[.][0-9]{1,6})?", value):
                raise ValueError("Use a native bilingual tag or decimal measurement")
            e.update(text=value, height=_val(row, 40), vertical=bool(vector[1]))
    return e


def parse_architectural_dxf(source: str | bytes | Path) -> dict:
    """Read the emitted dialect, rejecting unmeasurable transformations and opaque entities."""
    if isinstance(source, Path):
        if source.stat().st_size > 4_000_000:
            raise ValueError("Drawing exceeds the readback limit")
        source = source.read_bytes()
    if isinstance(source, bytes):
        source = source.decode("utf-8")
    if not isinstance(source, str) or len(source) > 4_000_000 or "\0" in source:
        raise ValueError("Supply an AC1027 text drawing")
    fields = source.splitlines()
    if not fields or len(fields) % 2 or any(len(v) > 255 for v in fields):
        raise ValueError("Incomplete DXF group pairs")
    pairs = [(int(c), v) for c, v in zip(fields[::2], fields[1::2])]
    if pairs.pop() != (0, "EOF"):
        raise ValueError("Missing DXF end marker")
    sections, handles = {}, set()
    current = None
    it = iter(pairs)
    for code, value in it:
        if current is None:
            tag, current = next(it, (0, ""))
            if (code, value) != (0, "SECTION") or tag != 2 or current in sections:
                raise ValueError("Invalid section sequence")
            sections[current] = []
        elif (code, value) == (0, "ENDSEC"):
            current = None
        else:
            if code in (5, 105) and current != "HEADER":
                if value in handles or not re.fullmatch("[0-9A-F]{1,4}", value):
                    raise ValueError("Duplicate or invalid DXF handle")
                handles.add(value)
            sections[current].append((code, value))
    if current is not None or list(sections) != ["HEADER", "CLASSES", "TABLES", "BLOCKS", "ENTITIES", "OBJECTS"]:
        raise ValueError("Missing DXF section")
    header = sections["HEADER"]
    for key, code, value in (("$ACADVER", 1, "AC1027"), ("$INSUNITS", 70, "4"), ("$MEASUREMENT", 70, "1")):
        if header.count((9, key)) != 1 or header[header.index((9, key))+1] != (code, value):
            raise ValueError("Use AC1027 metric modelspace in millimetres")
    tables = defaultdict(dict)
    for record in _records(sections["TABLES"]):
        kind = _one(record, 0)
        if kind in ("TABLE", "ENDTAB"):
            continue
        name = _one(record, 2)
        if name in tables[kind]:
            raise ValueError("Duplicate table entry")
        tables[kind][name] = record
    if (set(tables["LAYER"]) != {"0", *LAYERS} or _one(tables["STYLE"]["ARCHLUX"], 3) != "msyh.ttc"
            or "ARCHLUX" not in tables["APPID"] or _one(tables["BLOCK_RECORD"]["*Model_Space"], 5) != "40"):
        raise ValueError("Missing layer, text style or application registration")
    dash = tables["LTYPE"]["DASHED"]
    if (_val(dash, 73) != 2 or list(map(float, dash[49])) != [120., -60.] or _val(dash, 40) != 180):
        raise ValueError("Undefined or solid overhead dash pattern")
    layers = {name: _one(data, 6).upper() for name, data in tables["LAYER"].items() if name != "0"}
    raw = list(_records(sections["ENTITIES"]))
    if not 1 <= len(raw) <= MAX_ENTITIES or any(5 not in r for r in raw):
        raise ValueError("Invalid drawing entity count or handle")
    entities = [_parse_entity(r) for r in raw]
    if len({e["role"] for e in entities}) != len(entities):
        raise ValueError("Repeated drawing relationship")
    return dict(version="AC1027", units="mm", layers=layers, entities=entities)


def _text_bounds(e):
    x, y = e["points"][0]
    # Reserve extra clearance for broad glyphs and different font metrics.
    w = e["height"]*sum(1.12 if east_asian_width(c) in ("W", "F") else .8 for c in e["text"])
    h = e["height"]*1.45
    if e["vertical"]:
        w, h = h, w
    return x-w/2-10, y-h/2-10, x+w/2+10, y+h/2+10


def _intersects(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _line_box(a, b, rect):
    """Slab clipping includes tangencies and line ends inside the label."""
    low, high = 0., 1.
    for i in (0, 1):
        delta = b[i]-a[i]
        if delta == 0:
            if not rect[i] <= a[i] <= rect[i+2]:
                return False
        else:
            u, v = (rect[i]-a[i])/delta, (rect[i+2]-a[i])/delta
            low, high = max(low, min(u, v)), min(high, max(u, v))
            if low > high:
                return False
    return True


def _arc_box(e, rect):
    (x, y), = e["points"]
    r, start = e["radius"], e["start"]
    span = (e["end"]-start) % 360
    angles = [math.radians(start), math.radians(e["end"])]
    for i in (0, 2):
        dx, dy = (rect[i]-x)/r, (rect[i+1]-y)/r
        if abs(dx) <= 1:
            t = math.acos(dx)
            angles.extend([t, -t])
        if abs(dy) <= 1:
            t = math.asin(dy)
            angles.extend([t, math.pi-t])
    for k, t in enumerate(angles):
        if k > 1 and (math.degrees(t)-start) % 360 > span+1e-8:
            continue
        px, py = x+r*math.cos(t), y+r*math.sin(t)
        if rect[0]-1e-8 <= px <= rect[2]+1e-8 and rect[1]-1e-8 <= py <= rect[3]+1e-8:
            return True
    return False


def _collisions(entities):
    """Bucket actual edge extents and query only cells touched by label envelopes."""
    cells, wide, geometry = defaultdict(list), [], []

    def buckets(bounds):
        a, b, c, d = [math.floor(k/800) for k in bounds]
        if (c-a+1)*(d-b+1) > 256:
            return None
        return [(x, y) for x in range(a, c+1) for y in range(b, d+1)]

    def index(rect, role, test, text=False):
        keys = buckets(rect)
        slot = len(geometry)
        if keys is None:
            wide.append(slot)
        else:
            for key in keys:
                cells[key].append(slot)
        geometry.append((rect, role, test, text))

    for e in entities:
        pts, role = e["points"], e["role"]
        if e["type"] == "MTEXT":
            continue
        if e["type"] == "ARC":
            r = e["radius"]
            x, y = pts[0]
            index((x-r, y-r, x+r, y+r), role, lambda bounds, e=e: _arc_box(e, bounds))
            continue
        for a, b in pairwise(pts+pts[:1] if e["type"] == "LWPOLYLINE" else pts):
            box = (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))
            index(box, role, lambda rect, a=a, b=b: _line_box(a, b, rect))
    hits = []
    for label in entities:
        if label["type"] != "MTEXT":
            continue
        bounds, role = _text_bounds(label), label["role"]
        slots = set(wide)
        for key in buckets(bounds):
            slots.update(cells[key])
        seen = set()
        for pos in sorted(slots):
            box, name, test, text = geometry[pos]
            if name not in seen and _intersects(box, bounds) and (text or test(bounds)):
                hits.append(dict(label=role, other=name, code="LABEL_OVERLAP" if text else "TEXT_OVER_LINE"))
                seen.add(name)
                if len(hits) > 2048:
                    raise ValueError("Too many colliding labels")
        index(bounds, role, None, True)
    return hits


_ROLES = {
    "LWPOLYLINE": {"wall": "A-WALL", "column": "A-COLS", "glass": "A-GLAZ", "base": "A-JOIN-BASE",
                   "upper": "A-JOIN-UPPR", "sink": "A-JOIN-BASE", "hob": "A-JOIN-BASE",
                   "table": "A-FURN", "tv": "A-FURN", "furniture": "A-FURN", "sofa": "A-FURN", "chair": "A-FURN"},
    "LINE": {"leaf": "A-DOOR", "arrow": "A-FURN", "front": "A-FURN", "power": "M-ELEC",
             "tick": "A-ANNO-DIMS", "end": "A-ANNO-DIMS", "master": "A-ANNO-DIMS", "segment": "A-ANNO-DIMS"},
    "ARC": {"swing": "A-DOOR"},
    "MTEXT": {"room": "A-ANNO-TEXT", "label": "A-ANNO-DIMS", "total": "A-ANNO-DIMS"},
}


def _dimensions(lookup, result):
    chain_ids = sorted({int(k.split(".")[1]) for k in lookup
                        if k.split(".")[0] in {"tick", "end", "segment", "master", "label", "total"}})
    chains = []
    for i in chain_ids:
        row, = [k for k in lookup if k.startswith(f"master.{i}.")]
        p, q = lookup[row]["points"]
        axis = 0 if p[1] == q[1] else 1
        target = f"chain[{i}]"
        master = q[axis]-p[axis]
        prefix = f"segment.{i}."
        count = sum(k.startswith(prefix) for k in lookup)
        if not count:
            raise ValueError("Incomplete dimension chain")
        first = lookup[prefix+"0"]["points"][0]
        tic = first[1-axis]
        geometry = max(abs(p[1-axis]-q[1-axis]), abs(first[axis]-p[axis]))
        total = lookup[f"total.{i}"]
        printed = float(total["text"])
        value_gap = abs(printed-master)
        if total["vertical"] != bool(axis) or master <= 0 or p[1-axis] == tic:
            raise ValueError("Invalid master dimension")
        actual, labels, expect = [], [], first[axis]
        for j in range(count):
            a, b = lookup[prefix+str(j)]["points"]
            tag = lookup[f"label.{i}.{j}"]
            if b[axis] <= a[axis] or tag["vertical"] != bool(axis):
                raise ValueError("Dimension stations must increase along the master axis")
            actual.append(b[axis]-a[axis])
            labels.append(float(tag["text"]))
            value_gap = max(value_gap, abs(actual[-1]-labels[-1]))
            geometry = max(geometry, abs(a[axis]-expect), abs(a[1-axis]-tic), abs(b[1-axis]-tic))
            expect = b[axis]
        for j in range(count+1):
            tick = lookup[f"tick.{i}.{j}"]["points"]
            station = lookup[prefix+str(min(j, count-1))]["points"][int(j == count)]
            geometry = max(geometry, math.dist(station, _middle_of_line(tick)))
        for j in range(2):
            tick = lookup[f"end.{i}.{j}"]["points"]
            geometry = max(geometry, math.dist((p, q)[j], _middle_of_line(tick)))
        geometry = max(geometry, abs(expect-q[axis]))
        drift = max(abs(math.fsum(actual)-master), abs(math.fsum(labels)-printed))
        for code, gap, message in (
            ("DIMENSION_CLOSURE", drift, "Reconcile the segment sum with the overall dimension."),
            ("DIMENSION_STATIONS", geometry, "Close the gaps at dimension stations and ticks."),
            ("DIMENSION_LABEL", value_gap, "Match each displayed dimension to the measured line."),
        ):
            result.check(code, target, gap <= TOLERANCE_MM+1e-8, round(gap, 6), TOLERANCE_MM, message)
        chains.append(dict(axis="xy"[axis], scope=row.split(".")[2], overall_mm=master, segments_mm=actual,
                           displayed_mm=labels, drift_mm=round(drift, 6), station_error_mm=round(geometry, 6),
                           label_error_mm=round(value_gap, 6)))
    return chains


def _middle_of_line(points):
    return tuple((a+b)/2 for a, b in zip(*points))


def _evaluate_drawing(drawing, result):
    entities, layers = drawing["entities"], drawing["layers"]
    by_name = {e["role"]: e for e in entities}
    groups = defaultdict(list)
    for e in entities:
        role = e["role"].split(".")[0]
        if _ROLES[e["type"]].get(role) != e["layer"]:
            raise ValueError("Unexpected entity type or AIA layer")
        groups[role].append(e)
        if e["type"] == "LWPOLYLINE":
            pts = e["points"]
            turns = [(b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0])
                     for a, b, c in zip(pts, pts[1:]+pts[:1], pts[2:]+pts[:2])]
            if not (min(turns) > 0 or max(turns) < 0):
                raise ValueError("Provide non-crossing, convex corner outlines")
        if e["type"] == "LINE" and math.dist(*e["points"]) < .001:
            raise ValueError("Zero-length line")
        if role == "room" and e["text"] not in TAGS.values():
            raise ValueError("Use a bilingual room tag")
    if not groups["wall"] or not groups["master"] or not groups["room"]:
        raise ValueError("Supply walls, room tags and dimension chains")
    count = len(groups["master"])
    if (len(groups["segment"]) != len(groups["label"]) or len(groups["total"]) != count
            or len(groups["tick"]) != len(groups["label"])+count or len(groups["end"]) != 2*count
            or len(groups["leaf"]) != len(groups["swing"])
            or len(groups["front"]) != len(groups["chair"])+len(groups["sofa"])):
        raise ValueError("Missing or extra annotation, swing or direction record")
    open_edges = sum(e["type"] == "LWPOLYLINE" and not e["closed"] for e in entities)
    result.check("CLOSED_OUTLINES", "plan", not open_edges, open_edges, 0, "Close every wall and furniture outline.")
    dash = layers["A-JOIN-UPPR"] == "DASHED"
    result.check("OVERHEAD_LAYER", "A-JOIN-UPPR", dash, dash, True, "Give the overhead layer a defined dash pattern.")
    for e in groups["swing"]:
        span = (e["end"]-e["start"]) % 360
        if e["radius"] <= 0:
            raise ValueError("Invalid swing radius")
        a, b = by_name[e["role"].replace("swing.", "leaf.")]["points"]
        x, y = e["points"][0]
        distances = [math.dist(b, (x+e["radius"]*math.cos(math.radians(t)),
                                   y+e["radius"]*math.sin(math.radians(t)))) for t in (e["start"], e["end"])]
        result.check("DOOR_SWING", e["role"], abs(span-90) <= 1e-6 and math.dist(a, (x, y)) < .001
                     and min(distances) <= .001, span, 90, "Draw a 90° arc terminating on its open leaf.")
    for e in groups["base"]+groups["upper"]:
        bottom, height = e["levels"]
        if height <= 0 or bottom < 0:
            raise ValueError("Measure a positive cabinet height above finished floor")
        if e["layer"] == "A-JOIN-BASE":
            result.check("BASE_COUNTER", e["role"], abs(bottom+height-850) <= .05, bottom+height, 850,
                         "Coordinate the worktop at 850 mm above finished floor.")
        else:
            result.minimum("OVERHEAD_HEIGHT", e["role"], bottom, 1400, "Raise the underside to 1,400 mm or higher.")
            visible = e["linetype"] == "DASHED" or (e["linetype"] == "BYLAYER" and dash)
            result.check("OVERHEAD_DASH", e["role"], visible, e["linetype"], "DASHED",
                         "Use an unfilled dashed outline above sinks and hobs.")
    dots = []
    for e in groups["sofa"]+groups["chair"]:
        _, i, ref = e["role"].split(".")
        focus = by_name.get("table."+ref) or by_name.get("tv."+ref)
        if focus is None:
            raise ValueError("Link every seat to a table or TV")
        center, dest = _middle(e["points"]), _middle(focus["points"])
        a, b = by_name["front."+i]["points"]
        if math.dist(a, center) > .001 or math.dist(center, dest) < .001:
            raise ValueError("Draw the front vector at the seat centre toward a distinct object")
        dot = sum((d-o)*(v-u) for o, d, u, v in zip(center, dest, a, b))/(math.dist(center, dest)*math.dist(a, b))
        dots.append(dot)
        result.minimum("SEAT_FACING", e["role"], dot, .5, "Turn the seat toward its focal table or TV.")
    chains = _dimensions(by_name, result)
    hits = _collisions(entities)
    for code, message in (("TEXT_OVER_LINE", "Move labels off walls, ticks, fittings and door arcs."),
                          ("LABEL_OVERLAP", "Separate the overlapping label envelopes.")):
        matches = sum(h["code"] == code for h in hits)
        result.check(code, "plan", not matches, matches, 0, message)
    result.metrics.update(entity_count=len(entities), layer_count=len(layers), chain_count=len(chains),
                          max_drift_mm=max(c["drift_mm"] for c in chains), collision_count=len(hits),
                          room_count=len(groups["room"]), swing_count=len(groups["swing"]),
                          upper_count=len(groups["upper"]), min_facing_cosine=min(dots, default=None))
    return result.report(chains=chains, collisions=hits, version="AC1027", units="mm")


def audit_architectural_dxf(source) -> dict:
    """Audit a drawing, typed measurements or a canonical ArchitecturalPlan."""
    result = Audit("G46")
    try:
        if not isinstance(source, (str, bytes, Path)):
            source = _encode(_make_entities(_measurements(source)))
        return _evaluate_drawing(parse_architectural_dxf(source), result)
    except (TypeError, KeyError, ValueError, OSError, IndexError, AttributeError, ArithmeticError):
        result.check("INVALID_SPEC", "drawing", False, None, "G46",
                     "Use a complete metric drawing with supported AIA layers, geometry and bilingual tags.")
        return result.report()


def render_architectural_dxf(spec) -> str:
    """Compile and verify a UTF-8 DXF string for modelspace."""
    drawing = _encode(_make_entities(_measurements(spec)))
    result = audit_architectural_dxf(drawing)
    if not result["passed"]:
        raise ValueError("G46 blocked the drawing — "+result["violations"][0]["message"])
    return drawing


def compile_architectural_dxf(spec, out_dxf: str | Path) -> dict:
    """Write only a drawing whose actual group pairs passed G46."""
    drawing = render_architectural_dxf(spec)
    path = Path(out_dxf)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(drawing.replace("\n", "\r\n").encode("utf-8"))
    return audit_architectural_dxf(path)


def _wall_sections(segment, width, openings):
    """Split a measured wall centreline at collinear door and window spans."""
    x, y, u, v = segment
    span = math.hypot(u-x, v-y)
    if span <= 0 or width <= 0:
        raise ValueError("Wall and glazing dimensions must be positive")
    a, b = (u-x)/span, (v-y)/span
    cuts = []
    for x0, y0, x1, y1 in openings:
        if max(abs((i-x)*b-(j-y)*a) for i, j in ((x0, y0), (x1, y1))) > .05:
            continue
        low, high = sorted(((x0-x)*a+(y0-y)*b, (x1-x)*a+(y1-y)*b))
        if high > 0 and low < span:
            cuts.append((max(0., low), min(span, high)))
    start = 0.
    for end, after in sorted(cuts)+[(span, span)]:
        if end-start > .001:
            yield [[x+t*a-s*b*width/2, y+t*b+s*a*width/2]
                   for t, s in ((start, -1), (end, -1), (end, 1), (start, 1))]
        start = max(after, start)


def plan_to_dxf_spec(plan):
    """Convert canonical metre geometry, omitting titles, identifiers and free-form labels."""
    from .plan_schema import ArchitecturalPlan

    if not isinstance(plan, ArchitecturalPlan):
        raise ValueError("Expected a measured plan")
    fields = ("walls", "columns", "glazing", "doors", "joinery", "fixtures", "seats", "electrical_mm",
              "rooms", "chains")
    spec = {key: [] for key in fields}

    def segment(obj):
        return [n*1000 for n in (obj.x0, obj.y0, obj.x1, obj.y1)]

    openings = [segment(d) for d in [*plan.windows, *plan.doors]]
    for wall in plan.walls:
        spec["walls"].extend(_wall_sections(segment(wall), wall.thickness_m*1000, openings))
    for window in plan.windows:
        spec["glazing"].extend(_wall_sections(segment(window), 80, []))
    for door in plan.doors:
        if door.door_type in ("opening", "sliding"):
            if door.door_type == "sliding":
                spec["glazing"].extend(_wall_sections(segment(door), 60, []))
            continue
        if door.door_type not in ("single", "double") or door.hinge_at not in ("start", "end"):
            raise ValueError("Use single, double, sliding or clear openings")
        a, b = [[k*1000 for k in xy] for xy in (door.hinge_point, door.latch_point)]
        side = door.swing_side*(1 if door.hinge_at == "start" else -1)
        if door.door_type == "double":
            middle = list(_middle_of_line([a, b]))
            spec["doors"].append(dict(hinge_mm=b, latch_mm=middle, sweep_deg=-side*door.swing_angle_deg))
            b = middle
        spec["doors"].append(dict(hinge_mm=a, latch_mm=b, sweep_deg=side*door.swing_angle_deg))
    for pt in (plan.db_box_xy, plan.elv_box_xy):
        spec["electrical_mm"].append([coord*1000 for coord in pt])
    seats, targets = [], []
    for obj in plan.furniture:
        t = math.radians(obj.rot_z_deg)
        co, si = math.cos(t), math.sin(t)
        box = [[1000*obj.cx+500*(a*obj.width_m*co-b*obj.depth_m*si),
                1000*obj.cy+500*(a*obj.width_m*si+b*obj.depth_m*co)]
               for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        if obj.category in ("kitchen_base", "kitchen_upper", "wall_cabinet"):
            spec["joinery"].append(dict(kind="base" if obj.category == "kitchen_base" else "upper",
                                        bounds_mm=box, bottom_mm=1000*obj.z_base_m, height_mm=1000*obj.height_m))
        elif obj.category in ("armchair", "chair", "sofa"):
            seats.append((obj, box))
        else:
            kind = {"coffee_table": "table", "dining_table": "table", "table": "table",
                    "tv": "tv", "hob": "hob", "sink": "sink"}.get(obj.category, "furniture")
            if kind in ("table", "tv"):
                targets.append((obj.room_id, len(spec["fixtures"]), (obj.cx, obj.cy)))
            spec["fixtures"].append(dict(kind=kind, bounds_mm=box))
    for obj, box in seats:
        focal = [(math.dist((obj.cx, obj.cy), center), j) for room, j, center in targets if room == obj.room_id]
        if focal:
            spec["seats"].append(dict(kind="sofa" if obj.category == "sofa" else "chair",
                                       bounds_mm=box, front_deg=obj.rot_z_deg % 360, focus=min(focal)[1]))
        else:
            spec["fixtures"].append(dict(kind="furniture", bounds_mm=box))
    x0, y0, x1, y1 = [1000*v for v in plan.bounds_2d()]
    count = {"x": 0, "y": 0}
    for c in plan.dimension_chains:
        x_axis = c.axis == "x"
        spec["chains"].append(dict(axis=c.axis, start_mm=x0 if x_axis else y0, side=-1, scope="exterior",
                                   baseline_mm=(y0 if x_axis else x0)-400-850*count[c.axis],
                                   segments_mm=[z*1000 for z in c.segments_m], overall_mm=1000*c.declared_total_m))
        count[c.axis] += 1
    if not plan.dimension_chains:
        for axis, start, base, span in (("x", x0, y0, x1-x0), ("y", y0, x0, y1-y0)):
            spec["chains"].append(dict(axis=axis, start_mm=start, side=-1, scope="exterior", baseline_mm=base-400,
                                       segments_mm=[span], overall_mm=span))
    # Only canonical plans require automatic tags. An explicitly supplied
    # annotation position in a drafting spec is always audited as measured.
    geometry = _make_entities(spec)
    for i, room in enumerate(plan.rooms):
        kind = room.room_type if room.room_type in TAGS else "room"
        cx, cy = [n*1000 for n in room.center]
        candidates = sorted([(a, b) for a in range(-4, 5) for b in range(-4, 5)],
                            key=lambda v: v[0]*v[0]+v[1]*v[1])
        tag = dict(kind=kind, at_mm=[cx, cy], height_mm=120)
        for a, b in candidates:
            pos = [cx+a*room.width*100, cy+b*room.depth*100]
            label = dict(type="MTEXT", role=f"room.{i}", text=TAGS[kind], points=[pos], height=120, vertical=False)
            rect = _text_bounds(label)
            if (rect[0] < cx-room.width*500 or rect[2] > cx+room.width*500
                    or rect[1] < cy-room.depth*500 or rect[3] > cy+room.depth*500):
                continue
            if not any(c["label"] == label["role"] for c in _collisions(geometry+[label])):
                tag["at_mm"] = pos
                geometry.append(label)
                break
        spec["rooms"].append(tag)
    return spec


def _measurements(source):
    if isinstance(source, dict):
        if "dimension_chains" in source and "project_id" in source:
            from .plan_schema import ArchitecturalPlan
            return plan_to_dxf_spec(ArchitecturalPlan.from_dict(source))
        return source
    return plan_to_dxf_spec(source)
