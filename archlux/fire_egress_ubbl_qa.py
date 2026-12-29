"""G53 early means-of-escape review for a single storey or compartment.

Waypoints describe walked centrelines to final exits or protected stairs.
The purpose, exit independence and equipment are project declarations.
A PE, PSP and Bomba must confirm the actual classification and route design.
"""

from __future__ import annotations

import heapq
import math
from itertools import combinations

from ._craft import choice, count, csv_text, fields, flag, issue, items, number
from ._plan_geometry import _intersects, _point
from ._screening import BLUE, INK, RULE, RUST, TEAL, Drawing, decimal, measured, screen

# Non-sprinklered / sprinklered travel and common path, metres. The landed
# row is an internal screen. The homestay row uses a hotel comparison.
LIMITS_M = {"landed": (30, 45, 15), "homestay": (30, 45, 15), "office": (45, 60, 15)}
LOAD_M2 = {"office": 10, "meeting": 1.5, "bedroom": 20, "living": 20, "kitchen": 10, "hallway": None}
CSV_FIELDS = ("Room", "Purpose", "Area_m2", "Occupants", "Travel_m", "Common_m", "ABC_m", "Detector",
              "Units", "Required_units", "Window_m2", "Room_result", "Gate")


def demo_fire_egress_spec(use="homestay"):
    """Two independent exits, one common leg with two bends and a short spur."""
    if use not in LIMITS_M:
        raise ValueError("Select landed, homestay or office")

    def room(purpose, area, people, node):
        window = None
        if purpose == "bedroom":
            window = dict(clear_width_mm=700, clear_height_mm=900, sill_mm=900, operable=True, safe_landing=True)
        return dict(purpose=purpose, area_m2=area, people=people, node=node,
                    detector="heat" if purpose == "kitchen" else "photoelectric", interconnected=True,
                    detectors=math.ceil(area/(30 if purpose == "kitchen" else 60)), window=window)

    rooms = [room("hallway", 32, 0, 2)]
    if use == "office":
        rooms.extend([room("office", 150, 15, 7), room("meeting", 7.5, 5, 8)])
    else:
        rooms.extend([room("bedroom", 18, 2, 7), room("kitchen", 20, 2, 8), room("bedroom", 19, 2, 5)])
    return {
        "use": use, "level": 3 if use == "office" else 2, "sprinklered": False,
        "nodes_mm": [[0, 0], [3000, 0], [9000, 0], [15000, 0], [18000, 0],
                     [9000, 4000], [13000, 4000], [13000, 7000], [3000, 4500]],
        "links": [[0, 1], [1, 2], [2, 3], [3, 4], [2, 5], [5, 6], [6, 7], [1, 8]],
        "exits": [dict(node=0, route_group=1, clear_mm=1000, swing="out", available=True, protected=True),
                  dict(node=4, route_group=2, clear_mm=1000, swing="out", available=True, protected=True)],
        "stairs": [0, 4], "keluar_signs": [0, 1, 2, 4, 5, 6], "emergency_lights": [0, 1, 2, 4, 5, 6],
        "extinguishers": [dict(node=2, kind="ABC", serviced=True)], "rooms": rooms,
    }


def _node(value, n):
    return count(value, "node index", minimum=0, maximum=n-1)


def _stations(values, n):
    nodes = [_node(v, n) for v in items(values, "stations", n)]
    if len(set(nodes)) != len(nodes):
        raise ValueError("Do not duplicate a device station")
    return set(nodes)


def _network(spec):
    points = [_point(xy) for xy in items(spec["nodes_mm"], "walking nodes", 96)]
    n = len(points)
    if n < 2 or len(set(points)) != n:
        raise ValueError("Supply distinct, connected waypoints on one floor")
    graph, edges = [{} for _ in points], []
    for raw in items(spec["links"], "walk links", 160):
        i, j = sorted(_node(v, n) for v in items(raw, "link", 2))
        a, b = points[i], points[j]
        if i == j or i in graph[j] or (a[0] != b[0] and a[1] != b[1]):
            raise ValueError("Use distinct horizontal or vertical links and add each bend as a waypoint")
        for u, v, _ in edges:
            if {i, j}.isdisjoint((u, v)) and _intersects(a, b, points[u], points[v]):
                raise ValueError("Insert an explicit junction where route lines cross")
        for p, q in ((i, j), (j, i)):
            x, y = points[p]
            dx, dy = points[q][0]-x, points[q][1]-y
            if any(dx*(points[k][0]-x)+dy*(points[k][1]-y) > 0 for k in graph[p]):
                raise ValueError("Route segments cannot overlap")
        dist = math.dist(a, b)
        graph[i][j] = graph[j][i] = dist
        edges.append([i, j, dist])
    if not all(math.isfinite(d) for d in _routes(graph, 0)[0]):
        raise ValueError("All walking nodes must be connected")
    return points, graph, sorted(edges)


def _routes(graph, source):
    """Shortest walked lengths and deterministic next hops toward one device."""
    distances, parent = [math.inf]*len(graph), [None]*len(graph)
    queue = [(0., source)]
    distances[source] = 0.
    while queue:
        dist, i = heapq.heappop(queue)
        if dist != distances[i]:
            continue
        for j, length_mm in graph[i].items():
            new = dist+length_mm
            if new < distances[j]:
                distances[j], parent[j] = new, i
                heapq.heappush(queue, (new, j))
    return distances, parent


def _worst(edges, distances):
    """The furthest point on a straight run can sit between two nodes."""
    if not distances:
        return None, None
    best, station = -1., None
    for a, b, length_mm in edges:
        x = min(length_mm, max(0., (distances[b]+length_mm-distances[a])/2))
        value = min(distances[a]+x, distances[b]+length_mm-x)
        if value > best:
            best, station = value, [a, b, x]
    return best, station


def _common(i, paths, pairs, nearest):
    # On a reconverging network, the last shared node, not the first fork,
    # determines how far one must walk before two independent paths exist.
    if not pairs:
        return nearest[i] if nearest else None
    walked = {}
    for end, (distance, parent) in paths.items():
        node, trace = i, {}
        while node is not None:
            trace[node] = distance[i]-distance[node]
            node = parent[node]
        walked[end] = trace
    return min(max(walked[a][p] for p in walked[a].keys() & walked[b].keys()) for a, b in pairs)


def _room(raw, i, points, result):
    fields(raw, "purpose area_m2 people node detector detectors interconnected window")
    purpose = choice(raw, "purpose", LOAD_M2)
    tag = f"R{i+1:02d}"
    node = _node(raw["node"], len(points))
    area = number(raw["area_m2"], "room area", minimum=.01, maximum=10000)
    declared = count(raw["people"], "people", minimum=0, maximum=10000)
    factor = LOAD_M2[purpose]
    people = max(declared, math.ceil(area/factor) if factor else 0, 2 if purpose == "bedroom" else 0)
    detector = choice(raw, "detector", ("photoelectric", "heat", "none"))
    devices = count(raw["detectors"], "detector count", minimum=0)
    linked = flag(raw, "interconnected")
    required = "heat" if purpose == "kitchen" else "photoelectric"
    units = math.ceil(area/(30 if purpose == "kitchen" else 60))
    start = len(result.checks)
    result.check("DETECTOR_TYPE", tag, detector == required, detector, required,
                 "Use heat detection in the kitchen and photoelectric smoke detection elsewhere.")
    result.minimum("DETECTOR_COVERAGE", tag, devices, units, "Review detector count and actual spacing.")
    result.check("INTERCONNECTION", tag, linked, linked, True, "Verify interconnection across the alarm system.")
    window = raw["window"]
    clear = None
    if purpose == "bedroom":
        result.check("BEDROOM_ESCAPE", tag, window is not None, window is not None, True,
                     "Review a clear, openable emergency escape window with the PSP and Bomba.")
        if window is not None:
            fields(window, "clear_width_mm clear_height_mm sill_mm operable safe_landing")
            w, h = number(window["clear_width_mm"]), number(window["clear_height_mm"])
            sill = number(window["sill_mm"])
            clear = w*h/1e6
            result.minimum("WINDOW_WIDTH", tag, w, 450, "Check the unobstructed width with the sash open.")
            result.minimum("WINDOW_HEIGHT", tag, h, 450, "Check the unobstructed height with the sash open.")
            result.minimum("WINDOW_AREA", tag, clear, .33, "Allow 0.33 m² clear opening for this screen.")
            result.check("WINDOW_SILL", tag, sill <= 1100, sill, 1100, "Check the sill from the finished floor.")
            usable = [flag(window, "operable"), flag(window, "safe_landing")]
            result.check("WINDOW_ACCESS", tag, all(usable), usable, [True, True],
                         "Verify operation and a safe landing or rescue route. Never assume a safe drop.")
    elif window is not None:
        raise ValueError("Use the escape-window record only for a bedroom")
    return dict(id=tag, node=node, purpose=purpose, occupants=people, area_m2=area, detector=detector, detectors=devices,
                required_detectors=units, window_m2=clear,
                status="PASS" if all(c["passed"] for c in result.checks[start:]) else "HOLD")


def _exits(spec, points, graph, occupants, result):
    use = choice(spec, "use", LIMITS_M)
    level = count(spec["level"], "level", maximum=100)
    required = 1 if use == "landed" and level <= 2 and occupants < 30 else 2
    outward = occupants >= 50
    ends, usable = [], []
    for i, door in enumerate(items(spec["exits"], "exits", 12)):
        fields(door, "node route_group clear_mm swing available protected")
        node = _node(door["node"], len(points))
        if node in ends or len(graph[node]) != 1:
            raise ValueError("Each exit must terminate a distinct measured approach")
        ends.append(node)
        group = count(door["route_group"], "route group")
        clear = number(door["clear_mm"], "clear opening", maximum=10000)
        swing = choice(door, "swing", ("in", "out"))
        available, protected = flag(door, "available"), flag(door, "protected")
        tag = f"E{i+1:02d}"
        result.check("EXIT_AVAILABLE", tag, available and protected, [available, protected], [True, True],
                     "Verify an unobstructed, unlocked route to safety or a protected stair.")
        width = 850 if use == "landed" else 900
        result.minimum("EXIT_WIDTH", tag, clear, width, "Measure the net opening with the door and hardware in place.")
        result.check("EXIT_SWING", tag, not outward or swing == "out", swing, "out at 50 people",
                     "Provide outward swing for this occupant load and confirm local exit requirements.")
        if available and protected and clear >= width and (not outward or swing == "out"):
            usable.append((node, group, clear))
    pairs = []
    for (a, group, width), (b, other, w) in combinations(usable, 2):
        if group != other and math.dist(points[a], points[b])-(width+w)/2 >= 5000:
            pairs.append((a, b))
    # Find the largest mutually separated set. Counting groups alone can
    # overstate independence if two of the doors are too close together.
    separated = {frozenset(pair) for pair in pairs}
    available = 0
    for size in range(len(usable), 0, -1):
        if any(all(frozenset(pair) in separated for pair in combinations(group, 2))
               for group in combinations([door[0] for door in usable], size)):
            available = size
            break
    result.minimum("INDEPENDENT_EXITS", "storey", available, required,
                   "Separate independent discharges by at least 5 m clear and verify their approach routes.")
    # Shared discharge groups contribute their widest usable door only.
    widths = {}
    for _, group, width in usable:
        widths[group] = max(widths.get(group, 0), width)
    demand = math.ceil(occupants/100)*550
    result.minimum("AGGREGATE_WIDTH", "storey", sum(widths.values()), demand,
                   "Review exit capacity, stair widths and cumulative discharge at the final exit.")
    return ends, usable, pairs, required, available


def _evaluate(spec, result):
    fields(spec, "use level sprinklered nodes_mm links exits stairs keluar_signs emergency_lights extinguishers rooms")
    points, graph, edges = _network(spec)
    rooms = [_room(r, i, points, result) for i, r in enumerate(items(spec["rooms"], "rooms", 100))]
    load = sum(r["occupants"] for r in rooms)
    if not load:
        raise ValueError("Model at least one occupied room")
    ends, usable, pairs, required, independent = _exits(spec, points, graph, load, result)
    if any(room["node"] in ends for room in rooms):
        raise ValueError("Locate remote room points away from the exits")
    routes = {node: _routes(graph, node) for node, _, _ in usable}
    nearest = [min(d[i] for d, _ in routes.values()) for i in range(len(points))] if usable else []
    travel, travel_point = _worst(edges, nearest)
    common = [_common(i, routes, pairs, nearest) for i in range(len(points))]
    single = max(common) if pairs else travel
    limits = LIMITS_M[spec["use"]]
    limit = limits[int(flag(spec, "sprinklered"))]*1000
    dead = limits[2]*1000
    result.check("TRAVEL_DISTANCE", "storey", travel is not None and travel <= limit+1e-7, travel, limit,
                 "Shorten the walked route to an available exit or provide another independent exit.")
    result.check("DEAD_END", "storey", single is not None and single <= dead+1e-7, single, dead,
                 "Reduce single-direction travel before genuinely independent escape paths split.")
    stairs, signs, lamps = (_stations(spec[k], len(points)) for k in ("stairs", "keluar_signs", "emergency_lights"))
    turns = {i for i, linked in enumerate(graph) if len(linked) >= 3 or
             (len(linked) == 2 and len({points[j][0] for j in linked}) == 2
              and len({points[j][1] for j in linked}) == 2)}
    stations = sorted(turns | stairs | set(ends))
    for code, device, note in (("KELUAR", signs, "Provide visible KELUAR direction signs at exits, turns and stairs."),
                               ("EMERGENCY_LIGHT", lamps, "Check emergency lighting at exits, turns and stairs.")):
        missing = sorted(set(stations)-device)
        result.check(code, "route nodes", not missing, missing, [], note)
    abc = []
    for extinguisher in items(spec["extinguishers"], "extinguishers", 32):
        fields(extinguisher, "node kind serviced")
        node = _node(extinguisher["node"], len(points))
        kind = choice(extinguisher, "kind", ("ABC", "water", "CO2"))
        if flag(extinguisher, "serviced") and kind == "ABC":
            abc.append(node)
    traces = [_routes(graph, j)[0] for j in sorted(set(abc))]
    coverage = [min(d[i] for d in traces) for i in range(len(points))] if traces else []
    reach, abc_point = _worst(edges, coverage)
    result.check("ABC_REACH", "storey", reach is not None and reach <= 15000+1e-7, reach, 15000,
                 "Bring a serviced ABC extinguisher within 15 m walked reach and check the hazard-specific medium.")
    for room in rooms:
        i = room["node"]
        distance = nearest[i] if nearest else None
        extinguisher = coverage[i] if coverage else None
        room.update(travel_mm=distance, common_mm=common[i], abc_mm=extinguisher)
        if (distance is None or distance > limit+1e-7 or common[i] > dead+1e-7
                or extinguisher is None or extinguisher > 15000+1e-7):
            room["status"] = "HOLD"
    result.metrics.update(occupants=load, required_exits=required, independent_exits=independent, usable_exits=len(usable),
                          travel_mm=travel, travel_limit_mm=limit, dead_end_mm=single, dead_end_limit_mm=dead,
                          abc_reach_mm=reach, required_stations=len(stations))
    return dict(rooms=rooms, nodes_mm=[list(p) for p in points], links=edges, exit_nodes=ends,
                usable_nodes=sorted(routes), needed_nodes=stations, signs=sorted(signs), lights=sorted(lamps),
                stairs=sorted(stairs), abc_nodes=sorted(set(abc)), common_mm=common,
                travel_witness=travel_point, abc_witness=abc_point)


def audit_fire_egress(spec: dict) -> dict:
    """Compute walked travel, independence, equipment reach and bedroom checks."""
    return screen("G53", spec, _evaluate)


def _csv(report):
    def metres(value):
        return decimal(value/1000 if value is not None else None)

    rows = [CSV_FIELDS]
    for r in report["rooms"]:
        rows.append([r["id"], r["purpose"], decimal(r["area_m2"]), r["occupants"], metres(r["travel_mm"]),
                     metres(r["common_mm"]), metres(r["abc_mm"]), r["detector"], r["detectors"],
                     r["required_detectors"], decimal(r["window_m2"]), r["status"], report["status"]])
    return csv_text(rows)


def _svg(report):
    doc = Drawing(report, "Escape paths and detection", 573+len(report["rooms"])*32)
    points, m = report["nodes_mm"], report["metrics"]
    xs, ys = zip(*points, strict=True)
    width, height = max(xs)-min(xs), max(ys)-min(ys)
    scale = min(866/max(1, width), 215/max(1, height))
    cx, cy = (min(xs)+max(xs))/2, (min(ys)+max(ys))/2
    xy = [(500+(x-cx)*scale, 242+(y-cy)*scale) for x, y in points]
    doc.text(24, 82, f'{m["occupants"]} people   ·   {m["usable_exits"]} usable exits   ·   '
             f'{m["required_exits"]} independent exits required', BLUE, size=18)
    for a, b, length_mm in report["links"]:
        doc.line(*xy[a], *xy[b], BLUE, 5, f'class="walk" data-nodes="{a} {b}" data-mm="{decimal(length_mm)}"')
    for i, (x, y) in enumerate(xy):
        exit_node = i in report["exit_nodes"]
        missing = i in report["needed_nodes"] and (i not in report["signs"] or i not in report["lights"])
        color = RUST if missing or (exit_node and i not in report["usable_nodes"]) else TEAL if exit_node else INK
        doc.box(x-11, y-11, 22, 22, color, "none", f'class="node" data-node="{i}"')
        doc.text(x, y+5, i, "white", "middle", 13)
        if exit_node:
            doc.text(x, y+33, "EXIT" if i in report["usable_nodes"] else "HOLD", color, "middle")
        if i in report["abc_nodes"]:
            doc.text(x, y-19, "ABC", RUST, "middle")
    doc.text(24, 408, "Walked travel, common path and ABC reach in mm", BLUE, size=16)
    doc.text(970, 408, "  /  ".join(decimal(m[k]) for k in ("travel_mm", "dead_end_mm", "abc_reach_mm")),
             INK, "end", 16)
    doc.line(24, 424, 976, 424, RULE)
    columns = (24, 211, 288, 387, 505, 635, 730, 910)
    for x, title in zip(columns, ("Room", "Node", "People", "Travel m", "Common m", "ABC m", "Detector", "Result"), strict=True):
        doc.text(x, 450, title, BLUE)
    for j, r in enumerate(report["rooms"]):
        y = 482+32*j
        data = [r["id"]+" · "+r["purpose"], r["node"], r["occupants"]]
        data.extend(decimal(r[k]/1000 if r[k] is not None else None) for k in ("travel_mm", "common_mm", "abc_mm"))
        data.extend([f'{r["detectors"]} × {r["detector"]}', r["status"]])
        for x, value in zip(columns, data, strict=True):
            doc.text(x, y, value, INK if r["status"] == "PASS" else RUST)
    return doc.finish()


def render_fire_egress_svg(spec):
    return _svg(measured(audit_fire_egress(spec)))


def render_fire_egress_csv(spec):
    return _csv(measured(audit_fire_egress(spec)))


def compile_fire_egress(spec, out_svg=None, *, out_csv=None, out_json=None):
    return issue(audit_fire_egress(spec), out_json, (out_svg, _svg), (out_csv, _csv))
