"""G41 privacy-first optical planning for synthetic PoE camera layouts.

Plan X points right, Y up. Yaw turns counterclockwise from +X, pitch is
positive below horizontal. Heights are from the same finished floor. The
model uses a radial horizontal range and independent vertical angular limits.
"""

from __future__ import annotations

import math
from itertools import pairwise

from ._craft import Audit, audit, choice, flag, items, length, number

EPS = 1e-7
LENSES = {2.8: 100., 4.: 80.}


def demo_cctv_poe_spec():
    def camera(x, y, yaw):
        return dict(x_mm=x, y_mm=y, z_mm=2350, mount="wall", lens_mm=2.8, yaw_deg=yaw,
                    pitch_deg=30, range_mm=11000, ir=True, white_strobe=False, poe_w=12)
    return {
        "room_mm": [[0, 0], [7200, 0], [7200, 5600], [0, 5600]],
        "ceiling_mm": 3200, "clip_probe_mm": 1000, "face_mm": 1600, "max_face_angle_deg": 50,
        "cameras": [camera(300, 300, 38), camera(6900, 5300, 218)], "pairs": [[0, 1]],
        "occluders": [
            {"polygon_mm": [[5500, 0], [5650, 0], [5650, 1400], [7200, 1400], [7200, 1550], [5500, 1550]],
             "base_mm": 0, "top_mm": 3200},
        ],
        "zones": [
            {"kind": "bathroom", "polygon_mm": [[5750, 150], [7050, 150], [7050, 1250], [5750, 1250]],
             "base_mm": 0, "top_mm": 2100},
            {"kind": "pet", "polygon_mm": [[2600, 1900], [4300, 1900], [4300, 3100], [2600, 3100]],
             "base_mm": 0, "top_mm": 1300},
        ],
        "glass": [{"segment_mm": [[5800, 800], [6900, 800]], "base_mm": 0, "top_mm": 2600}],
        "fans": [{"x_mm": 3600, "y_mm": 2800, "z_mm": 2850, "radius_mm": 720}],
        "doorways": [{"segment_mm": [[2900, 0], [4000, 0]], "inward_deg": 90}],
        "nvr": {"location": "utility", "enclosure_mm": [600, 500, 500], "recorder_mm": [380, 300, 60],
                "min_free_l": 35, "ventilated": True, "heat_w": 70, "airflow_m3_h": 32,
                "temperature_rise_c": 10, "poe_ports": 4, "poe_budget_w": 60},
    }


def _point(raw):
    x, y = items(raw, "XY", 2)
    return tuple(number(v, "coordinate", minimum=-1e6) for v in (x, y))


def _segment(raw):
    a, b = [_point(p) for p in items(raw, "segment", 2)]
    if math.dist(a, b) <= EPS:
        raise ValueError("Measure a nonzero segment")
    return a, b


def _sub(a, b):
    return a[0]-b[0], a[1]-b[1]


def _cross(a, b):
    return a[0]*b[1] - a[1]*b[0]


def _edges(poly):
    return pairwise([*poly, poly[0]])


def _on(p, a, b):
    return (abs(_cross(_sub(p, a), _sub(b, a))) < EPS
            and all(min(u, v)-EPS <= x <= max(u, v)+EPS for x, u, v in zip(p, a, b)))


def _intersects(a, b, c, d):
    if _on(a, c, d) or _on(b, c, d) or _on(c, a, b) or _on(d, a, b):
        return True
    ab, cd = _sub(b, a), _sub(d, c)
    return (_cross(ab, _sub(c, a))*_cross(ab, _sub(d, a)) < 0
            and _cross(cd, _sub(a, c))*_cross(cd, _sub(b, c)) < 0)


def _polygon(raw):
    poly = [_point(p) for p in items(raw, "polygon", 64)]
    if len(poly) < 3 or len(set(poly)) != len(poly) or abs(sum(_cross(a, b) for a, b in _edges(poly))) < EPS:
        raise ValueError("Provide a simple open list of three or more distinct polygon vertices")
    edges = list(_edges(poly))
    for i, (a, b) in enumerate(edges):
        for j in range(i+2, len(edges)):
            if i == 0 and j == len(edges)-1:
                continue
            if _intersects(a, b, *edges[j]):
                raise ValueError("A polygon cannot cross itself")
    return poly


def _inside(p, poly, *, border=True):
    inside = False
    x, y = p
    for (ax, ay), (bx, by) in _edges(poly):
        if (abs((x-ax)*(by-ay)-(y-ay)*(bx-ax)) < EPS
                and min(ax, bx)-EPS <= x <= max(ax, bx)+EPS
                and min(ay, by)-EPS <= y <= max(ay, by)+EPS):
            return border
        if (ay > y) != (by > y) and x < ax + (bx-ax)*(y-ay)/(by-ay):
            inside = not inside
    return inside


def _advance(p, d, r):
    return p[0]+d[0]*r, p[1]+d[1]*r


def _hits(origin, d, poly):
    """Positive ray parameters. Collinear segments include their endpoints."""
    out = []
    ox, oy = origin
    dx, dy = d
    # Keep the inner ray loop scalar. A room audit traverses the same
    # segments thousands of times for grid, disc and zone visibility.
    for (ax, ay), (bx, by) in (_edges(poly) if len(poly) > 2 else [poly]):
        ex, ey, x, y = bx-ax, by-ay, ax-ox, ay-oy
        denom = dx*ey-dy*ex
        side = x*dy-y*dx
        if abs(denom) < 1e-10:
            if abs(side) < EPS:
                for s in (x*dx+y*dy, (bx-ox)*dx+(by-oy)*dy):
                    if s > EPS:
                        out.append(s)
            continue
        dist, u = (x*ey-y*ex)/denom, side/denom
        if dist > EPS and -1e-10 <= u <= 1+1e-10:
            out.append(dist)
    return sorted(out)


def _spans(origin, d, poly, limit):
    hits = [s for s in _hits(origin, d, poly) if s < limit]
    for a, b in pairwise([0., *hits, limit]):
        if b-a > EPS and _inside(_advance(origin, d, (a+b)/2), poly):
            yield a, b


def _circle_cuts(origin, shape, radius):
    for a, b in (_edges(shape) if len(shape) > 2 else [shape]):
        edge, offset = _sub(b, a), _sub(a, origin)
        aa = edge[0]**2+edge[1]**2
        bb = offset[0]*edge[0]+offset[1]*edge[1]
        disc = bb*bb-aa*(offset[0]**2+offset[1]**2-radius*radius)
        if disc >= 0:
            for u in ((-bb-math.sqrt(disc))/aa, (-bb+math.sqrt(disc))/aa):
                if 0 < u < 1:
                    yield _advance(a, edge, u)


def _vertical(shape, ceiling):
    base, top = number(shape["base_mm"], "base"), length(shape, "top_mm")
    if not base < top <= ceiling:
        raise ValueError("Object heights must increase within the room")
    return base, top


def _bearing(v):
    return math.atan2(v[1], v[0])


def _dir(t):
    return math.cos(t), math.sin(t)


def _delta(t):
    return (t+math.pi) % math.tau - math.pi


def _band(z, base, top, a, b):
    """Union of pitch angles occupied by a vertical target along a ray."""
    angles = [math.atan2(z-v, r) for v in (top, base) for r in (max(a, EPS), b)]
    return min(angles), max(angles)


def _bounds(poly):
    xs, ys = zip(*poly)
    return min(xs), min(ys), max(xs), max(ys)


class _Lens:
    def __init__(self, camera, room, blocks, ceiling, probe):
        self.origin = _point([camera["x_mm"], camera["y_mm"]])
        self.z = length(camera, "z_mm")
        if not _inside(self.origin, room, border=False) or self.z > ceiling:
            raise ValueError("Position each optical centre inside the room and below the ceiling")
        if any(base <= self.z <= top and _inside(self.origin, p) for p, base, top in blocks):
            raise ValueError("The optical centre is embedded in an obstruction")
        self.mount = choice(camera, "mount", ("wall", "ceiling", "soffit"))
        self.ir = flag(camera, "ir")
        self.white = flag(camera, "white_strobe")
        self.watts = length(camera, "poe_w")
        lens = choice(camera, "lens_mm", LENSES)
        hfov = number(camera.get("hfov_deg", LENSES[lens]), "horizontal field", minimum=1, maximum=175)
        self.half = math.radians(hfov/2)
        derived = math.degrees(2*math.atan(math.tan(self.half)*9/16))
        vfov = number(camera.get("vfov_deg", derived), "vertical field", minimum=1, maximum=175)
        pitch = number(camera["pitch_deg"], "downward pitch", maximum=90)
        self.low, self.high = math.radians(pitch-vfov/2), math.radians(pitch+vfov/2)
        self.yaw = math.radians(number(camera["yaw_deg"], "yaw", minimum=-360, maximum=360))
        self.limit = length(camera, "range_mm")
        self.room, self.blocks = room, blocks
        # In a rectangular room a segment between two interior points
        # cannot exit the room. Retain ray clipping for every other outline.
        self.rectangle = len(room) == 4 and all(len(set(column)) == 2 for column in zip(*room))
        self.extent = _bounds(room)
        self.block_extents = [_bounds(poly) for poly, _, _ in blocks]
        self.plan_blockers = [room, *(poly for poly, lo, hi in blocks if lo <= self.z <= hi)]
        self.breaks = {-self.half, self.half}
        for poly in [room, *(p for p, _, _ in blocks)]:
            self._directions(self.breaks, poly)
            self._directions(self.breaks, _circle_cuts(self.origin, poly, min(self.limit, probe)))

    def _directions(self, cuts, pts):
        for pt in pts:
            a = _delta(_bearing(_sub(pt, self.origin))-self.yaw)
            if abs(a) < self.half:
                cuts.add(a)

    def _stop(self, offset):
        d = _dir(self.yaw+offset)
        return min((s for poly in self.plan_blockers for s in _hits(self.origin, d, poly)), default=math.inf)

    def diagram(self, probe):
        # Circle/edge and corner bearings partition the exact near-wall angle.
        blocked = sum(b-a for a, b in pairwise(sorted(self.breaks))
                      if self._stop((a+b)/2) < min(probe, self.limit))
        angles = {self.half*(i/36-1) for i in range(73)}
        for t in self.breaks:
            angles.update(s for s in (t-1e-6, t, t+1e-6) if abs(s) <= self.half)
        polygon = [list(self.origin)]
        for theta in sorted(angles):
            reach = min(self.limit, self._stop(theta))
            polygon.append(list(_advance(self.origin, _dir(self.yaw+theta), reach)))
        return dict(polygon_mm=polygon, wall_clip_pct=100*blocked/(2*self.half),
                    hfov_deg=math.degrees(2*self.half), vfov_deg=math.degrees(self.high-self.low),
                    visible_plan_m2=abs(sum(_cross(a, b) for a, b in _edges(polygon)))/2e6)

    def sees(self, point, z):
        distance = math.dist(point, self.origin)
        if distance < EPS or distance > self.limit+EPS:
            return False
        t = _bearing(_sub(point, self.origin))
        pitch = math.atan2(self.z-z, distance)
        if abs(_delta(t-self.yaw)) > self.half+1e-10 or not self.low-1e-10 <= pitch <= self.high+1e-10:
            return False
        d = _dir(t)
        x, y = point
        ax, ay, bx, by = self.extent
        inside = self.rectangle and ax <= x <= bx and ay <= y <= by
        if not inside and min(_hits(self.origin, d, self.room), default=math.inf) < distance-EPS:
            return False
        ox, oy = self.origin
        for (poly, base, top), (x0, y0, x1, y1) in zip(self.blocks, self.block_extents):
            # A separating axis rejects the entire ray before polygon clipping.
            if ((ox < x0-EPS and x < x0-EPS) or (ox > x1+EPS and x > x1+EPS)
                    or (oy < y0-EPS and y < y0-EPS) or (oy > y1+EPS and y > y1+EPS)
                    or (self.z < base-EPS and z < base-EPS) or (self.z > top+EPS and z > top+EPS)):
                continue
            for a, b in _spans(self.origin, d, poly, distance):
                heights = [self.z+(z-self.z)*r/distance for r in (a, b)]
                if min(heights) <= top+EPS and max(heights) >= base-EPS:
                    return False
        return True

    def _window(self, d, near, far, base, top):
        if far < near-EPS or far < EPS:
            return False
        lo, hi = _band(self.z, base, top, near, far)
        visible = [(max(self.low, lo), min(self.high, hi))]
        if visible[0][0] > visible[0][1]+1e-10:
            return False
        for poly, z0, z1 in self.blocks:
            for a, b in _spans(self.origin, d, poly, near):
                lower, upper = _band(self.z, z0, z1, a, b)
                rem = []
                for u, v in visible:
                    if u < lower-1e-10:
                        rem.append((u, min(v, lower)))
                    if v > upper+1e-10:
                        rem.append((max(u, upper), v))
                visible = rem
        return bool(visible)


    def visible_object(self, shape, base, top, *, radius=0):
        """Return a plan witness for a visible extruded polygon, pane or blade disc."""
        if (self.low > 1e-10 and base >= self.z) or (self.high < -1e-10 and top <= self.z):
            return None
        cuts = set(self.breaks)
        distances = [self.limit]
        for angle in (self.low, self.high):
            if EPS < abs(angle) < math.pi/2:
                for z in (base, top):
                    r = (self.z-z)/math.tan(angle)
                    if EPS < r < self.limit:
                        distances.append(r)
        if radius:
            v = _sub(shape, self.origin)
            dist = math.hypot(*v)
            if dist:
                centre = _bearing(v)
                widths = [0., math.asin(min(1., radius/dist))]
                for r in distances:
                    cos_alpha = (r*r+dist*dist-radius*radius)/(2*r*dist)
                    if abs(cos_alpha) <= 1:
                        widths.append(math.acos(cos_alpha))
                for spread in widths:
                    for sign in (-1, 1):
                        a = _delta(centre+sign*spread-self.yaw)
                        if abs(a) <= self.half:
                            cuts.add(a)
        else:
            self._directions(cuts, shape)
            for r in distances:
                self._directions(cuts, _circle_cuts(self.origin, shape, r))
            x0, y0, x1, y1 = _bounds(shape)
            cx = (x0+x1)/2-self.origin[0]
            cy = (y0+y1)/2-self.origin[1]
            hx, hy = (x1-x0)/2, (y1-y0)/2
        # Probe every angular cell, including tiny targets between ordinary
        # display rays. Extra samples handle partial-height screening.
        cuts.update(self.half*(i/24-1) for i in range(49))
        angles = sorted(cuts)
        for t in [*((a+b)/2 for a, b in pairwise(angles)), *angles]:
            d = _dir(self.yaw+t)
            if radius:
                along = d[0]*v[0]+d[1]*v[1]
                disc = radius*radius-_cross(v, d)**2
                if disc < -EPS:
                    continue
                side = math.sqrt(max(0., disc))
                if along+side < EPS or along-side > self.limit+EPS:
                    continue
            # A separating line through the lens rules out the entire
            # target before clipping against the room and occluders.
            # The margin covers _hits' endpoint tolerance even at 2 km.
            elif abs(cx*d[1]-cy*d[0]) > hx*abs(d[1])+hy*abs(d[0])+.001:
                continue
            limit = min(self.limit, min(_hits(self.origin, d, self.room), default=self.limit))
            if radius:
                spans = [(max(0., along-side), min(limit, along+side))]
            elif len(shape) == 2:
                spans = [(s, s) for s in _hits(self.origin, d, shape) if s <= limit+EPS]
            else:
                spans = _spans(self.origin, d, shape, limit)
            for a, b in spans:
                if self._window(d, a, b, base, top):
                    return list(_advance(self.origin, d, a))
        return None


def _recorder(nvr, cameras, result):
    location = choice(nvr, "location", ("utility", "under_stair", "tv_console", "cupboard"))
    outer, body = [[number(v, k, minimum=1) for v in items(nvr[k], k, 3)]
                   for k in ("enclosure_mm", "recorder_mm")]
    if len(outer) != 3 or len(body) != 3:
        raise ValueError("Use internal width, depth and height for both recorder and enclosure")
    spare = [a-b for a, b in zip(outer, body)]
    free = (math.prod(outer)-math.prod(body))/1e6
    result.check("NVR_FIT", "nvr", min(spare) > 0, spare, "positive gaps", "Leave space around the recorder.")
    result.minimum("NVR_VOLUME", "nvr", free, length(nvr, "min_free_l"),
                   "Allow the specified free air volume around the recorder.")
    vent = flag(nvr, "ventilated")
    if location == "tv_console":
        result.check("SHALLOW_CONSOLE", "nvr", vent or outer[1] > 300, [vent, outer[1]], "ventilated or > 300",
                     "Move the recorder out of a sealed shallow TV console.")
    # Sensible heat balance at nominal room density. Free space cannot
    # substitute for an open flow path or a measured cooling capacity.
    rise = number(nvr["temperature_rise_c"], "allowable temperature rise", minimum=.001)
    needed = 3600*length(nvr, "heat_w")/(1.2*1005*rise)
    flow = number(nvr["airflow_m3_h"], "air flow")
    airflow = flow if vent else 0.
    result.minimum("NVR_VENTILATION", "nvr", airflow, needed,
                   "Provide a ventilated utility or under-stair enclosure and verify cooling flow.")
    ports = nvr["poe_ports"]
    if type(ports) is not int or not 0 <= ports <= 1024:
        raise ValueError("Enter a whole PoE port count")
    total = sum(c.watts for c in cameras)
    result.minimum("POE_PORTS", "nvr", ports, len(cameras), "Allow one powered port per camera.")
    result.minimum("POE_BUDGET", "nvr", number(nvr["poe_budget_w"], "power budget"), total,
                   "Supply the combined peak night-mode demand.")
    result.metrics.update(free_volume_l=free, required_airflow_m3_h=needed, poe_load_w=total)


def _evaluate(spec, result: Audit):
    room = _polygon(spec["room_mm"])
    ceiling, probe, face = (length(spec, k) for k in ("ceiling_mm", "clip_probe_mm", "face_mm"))
    angle = number(spec["max_face_angle_deg"], "maximum face angle", minimum=1, maximum=89)
    if face >= ceiling:
        raise ValueError("Set the face plane below the ceiling")
    blocks = [(_polygon(b["polygon_mm"]), *_vertical(b, ceiling)) for b in items(spec["occluders"], "walls", 16)]
    cameras = [_Lens(c, room, blocks, ceiling, probe) for c in items(spec["cameras"], "cameras", 12)]
    if not cameras or len({(*c.origin, c.z) for c in cameras}) != len(cameras):
        raise ValueError("Use distinct camera positions")
    diagrams = []
    for i, c in enumerate(cameras):
        view = c.diagram(probe)
        diagrams.append(view)
        result.check("WALL_CLIP", f"camera[{i}]", view["wall_clip_pct"] <= 3+EPS,
                     view["wall_clip_pct"], 3, "Aim clear of nearby walls within the measured probe distance.")

    centre = [(min(axis)+max(axis))/2 for axis in zip(*room)]
    links, covered, pairs = [], set(), set()
    for raw in items(spec["pairs"], "pairs"):
        a, b = items(raw, "pair", 2)
        if not all(type(n) is int and 0 <= n < len(cameras) for n in (a, b)) or a == b:
            raise ValueError("Pair two different camera indices")
        if tuple(sorted((a, b))) in pairs:
            raise ValueError("Duplicate camera pairing")
        pairs.add(tuple(sorted((a, b))))
        first, second = cameras[a], cameras[b]
        diagonal = all((x-u)*(y-u) < 0 for x, y, u in zip(first.origin, second.origin, centre))
        ab = first.sees(second.origin, second.z)
        ba = second.sees(first.origin, first.z)
        links.append(dict(pair=[a, b], forward=ab, reverse=ba, diagonal=diagonal))
        covered.update((a, b))
        target = f"pair[{a},{b}]"
        result.check("DIAGONAL_PAIR", target, diagonal, diagonal, True,
                     "Place the paired cameras in opposite plan quadrants.")
        result.check("INTERLOCK", target, ab and ba, [ab, ba], [True, True],
                     "Both optical centres must be visible through active cones without obstruction.")
    result.check("UNPAIRED", "cameras", len(covered) == len(cameras), len(covered), len(cameras),
                 "Give each camera a diagonal partner.")

    door_views = []
    for i, door in enumerate(items(spec["doorways"], "doorways", 16)):
        a, b = _segment(door["segment_mm"])
        normal = _dir(math.radians(number(door["inward_deg"], "door heading", minimum=-360, maximum=360)))
        witnesses = []
        for f in (.15, .5, .85):
            p = _advance(a, _sub(b, a), f)
            if not _inside(p, room):
                raise ValueError("Door face targets must be on or inside the room boundary")
            seen = []
            for j, c in enumerate(cameras):
                v = _sub(c.origin, p)
                distance = math.hypot(*v, c.z-face)
                dot = (v[0]*normal[0]+v[1]*normal[1])/max(EPS, distance)
                if dot >= math.cos(math.radians(angle))-EPS and c.sees(p, face):
                    seen.append(j)
            witnesses.append(dict(point_mm=list(p), cameras=seen))
        door_views.append(witnesses)
        result.check("DOOR_FACE", f"doorway[{i}]", all(p["cameras"] for p in witnesses),
                     [len(p["cameras"]) for p in witnesses], "all three face targets",
                     "Cover the doorway from the front. Overhead-only views leave an under-lamp blind spot.")

    objects = []
    for i, fan in enumerate(items(spec["fans"], "fans", 16)):
        pos = _point([fan["x_mm"], fan["y_mm"]])
        z = length(fan, "z_mm")
        if not _inside(pos, room) or z > ceiling:
            raise ValueError("Keep fan centres within the room")
        objects.append(("fan", i, pos, z, z, length(fan, "radius_mm")))
    for i, pane in enumerate(items(spec["glass"], "glass", 24)):
        objects.append(("glass", i, _segment(pane["segment_mm"]), *_vertical(pane, ceiling), 0))
    for i, zone in enumerate(items(spec["zones"], "zones", 24)):
        kind = choice(zone, "kind", ("bathroom", "bed", "pet", "aviary"))
        poly = _polygon(zone["polygon_mm"])
        if not all(_inside(p, room) for p in poly):
            raise ValueError("Keep marked zones inside the room")
        objects.append((kind, i, poly, *_vertical(zone, ceiling), 0))
    findings = []
    for i, c in enumerate(cameras):
        for kind, j, shape, base, top, radius in objects:
            if kind == "glass" and not c.ir:
                continue
            if kind in ("pet", "aviary") and c.ir and not c.white:
                continue
            point = c.visible_object(shape, base, top, radius=radius)
            code, action = {
                "fan": ("FAN_STROBE", "Move the cone below the swept blade disc and recheck both lenses."),
                "glass": ("IR_GLARE", "Keep reflective glazing out of the active infrared cone."),
                "pet": ("IR_ONLY", "Use infrared without a white strobe around animals."),
                "aviary": ("IR_ONLY", "Use infrared without a white strobe around animals."),
            }.get(kind, ("PRIVACY", "Exclude all bed and bathroom sightlines."))
            target = f"camera[{i}].{kind}[{j}]"
            result.check(code, target, point is None, point is not None, False, action)
            if point is not None:
                findings.append(dict(camera=i, kind=kind, item=j, point_mm=point, code=code))
    _recorder(spec["nvr"], cameras, result)
    # Area coverage is sampled independently at the specified face height.
    left, bottom, right, upper = cameras[0].extent
    cells = [0, 0, 0]
    for i in range(20):
        for j in range(16):
            p = (left+(i+.5)*(right-left)/20, bottom+(j+.5)*(upper-bottom)/16)
            if not cameras[0].rectangle and not _inside(p, room):
                continue
            if any(lo <= face <= hi and x0-EPS <= p[0] <= x1+EPS and y0-EPS <= p[1] <= y1+EPS
                   and _inside(p, poly) for (poly, lo, hi), (x0, y0, x1, y1)
                   in zip(blocks, cameras[0].block_extents)):
                continue
            cells[min(2, sum(c.sees(p, face) for c in cameras))] += 1
    if not sum(cells):
        raise ValueError("The face grid has no usable room samples")
    passed = sum(c["passed"] for c in result.checks)
    result.metrics.update(score_pct=100*passed/len(result.checks), max_wall_clip_pct=max(v["wall_clip_pct"] for v in diagrams),
                          interlocked_pairs=sum(l["forward"] and l["reverse"] and l["diagonal"] for l in links),
                          face_coverage_pct=100*sum(cells[1:])/sum(cells), overlap_pct=100*cells[2]/sum(cells),
                          privacy_hits=sum(f["code"] == "PRIVACY" for f in findings))
    return dict(views=diagrams, links=links, door_faces=door_views, findings=findings, face_grid_counts=cells)


def audit_cctv_poe(spec: dict) -> dict:
    """G41 geometric interlock, privacy, glare and recorder review."""
    return audit("G41", spec, _evaluate)
