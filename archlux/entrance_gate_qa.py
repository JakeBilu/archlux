"""G42 finished pier opening, folding gate, vehicle profile and entrance leaf.

The driveway section uses rigid wheel contacts and a straight underside
parallel to the axle chord. All lengths are in millimetres, masses in kg.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from itertools import pairwise

from ._craft import Audit, audit, choice, flag, items, length, number


def demo_entrance_gate_spec() -> dict:
    return {
        "gate": {"rough_opening_mm": 4771, "left_finish_mm": 50, "right_finish_mm": 50,
                 "catalogue_mm": 4600, "fit_each_mm": 15, "cut_rc": False,
                 "kind": "trackless_bifold", "leaf_thickness_mm": 50, "bumper_buffer_mm": 100},
        "parking": {"bay_depth_mm": 6750, "front_gap_mm": 350, "center_x_mm": 1540},
        "vehicle": {"width_mm": 1840, "wheelbase_mm": 2875, "front_overhang_mm": 1025,
                    "rear_overhang_mm": 1000, "clearance_mm": 135},
        "profile_mm": [[0, 0], [850, 45], [3350, 335], [4300, 385], [4750, 405]],
        "door": {"width_mm": 1524, "height_mm": 2438, "thickness_mm": 65,
                 "areal_mass_kg_m2": 32, "hardware_mass_kg": 7,
                 "support": "pivot", "pivot_offset_mm": 160, "floor_header_set": True,
                 "hinge_count": 5, "heavy_ball_bearing": True,
                 "rated_kg": 160, "rated_moment_nm": 1000,
                 "jamb_anchored": True, "lintel_anchored": True, "travel_deg": 90,
                 "obstacles": [
                     {"kind": "shoe_cabinet", "bounds_mm": [780, 1270, 1780, 1620]},
                     {"kind": "column", "bounds_mm": [-700, -180, -360, 210]},
                 ]},
    }


def _profile(values):
    points = []
    for point in items(values, "driveway stations", 32):
        if len(items(point, "station", 2)) != 2:
            raise ValueError("Each station is [distance, level]")
        x, z = [number(n, "driveway coordinate", minimum=-1e6) for n in point]
        if points:
            u, v = points[-1]
            if x-u < .01 or abs(z-v) >= x-u:
                raise ValueError("Use increasing driveway stations and slopes below 100 percent")
        points.append((x, z))
    if len(points) < 2:
        raise ValueError("Measure both ends of the apron")
    return points


def _root(f, a, b):
    """Isolate a crossing on a known monotone interval."""
    fa, fb = f(a), f(b)
    if abs(fa) < 1e-10:
        return a
    if abs(fb) < 1e-10:
        return b
    if (fa < 0) == (fb < 0):
        return None
    for _ in range(48):
        mid = (a+b)/2
        if (f(mid) < 0) == (fa < 0):
            a = mid
        else:
            b = mid
    return (a+b)/2


def _quadratic(a, b, c):
    if abs(a) < 1e-12:
        return [-c/b] if abs(b) > 1e-12 else []
    disc = b*b-4*a*c
    if disc < 0:
        return []
    q = -.5*(b+math.copysign(math.sqrt(disc), b))
    return [q/a, c/q] if q else [0.]


def vehicle_clearance(profile_mm: list, vehicle: dict) -> dict:
    """Find the minimum continuous vertical gap along a piecewise-linear road.

    A pose is parameterised by rear contact X. Switch support intervals at
    each axle/grade transition. Within one interval, pitch slope p is monotone.
    A straight chassis can touch only at a body end or a road vertex. End-gap
    derivatives have a linear numerator in p. Vertex-gap curvature changes at
    the roots of a quadratic. This catches a crest between display samples.
    """
    points = _profile(profile_mm)
    wheel, front, rear, h = (length(vehicle, k) for k in (
        "wheelbase_mm", "front_overhang_mm", "rear_overhang_mm", "clearance_mm"))
    if wheel < 1:
        raise ValueError("Measure wheelbase in millimetres")
    slopes = [0.] + [(z1-z0)/(x1-x0) for (x0, z0), (x1, z1) in pairwise(points)] + [0.]
    xs = [x for x, _ in points]

    def road(x):
        i = bisect_right(xs, x)
        u, z = points[max(0, i-1)]
        return z + (x-u)*slopes[i]

    def axle(x, sign):
        # Strictly sub-100% grades give one forward chord of fixed length.
        z = road(x)
        offset = _root(lambda t: math.hypot(t, road(x+sign*t)-z)-wheel, 0, wheel)
        return x+sign*offset

    events = {xs[0]-wheel-front-h, xs[-1]+rear+h, *xs, *(axle(x, -1) for x in xs)}
    ends = [-rear, 0., wheel, wheel+front]
    regions = ("rear", "belly", "front")
    minima = {}
    pose_count = 0

    for lo, hi in pairwise(sorted(events)):
        if hi-lo < 1e-8:
            continue
        mid = (lo+hi)/2
        ahead = axle(mid, 1)
        m, n = (slopes[bisect_right(xs, x)] for x in (mid, ahead))
        delta = (n-m)/wheel
        k = (road(ahead) - n*(ahead-mid) - road(mid))/wheel

        def pitch(x):
            t = (k+delta*(x-mid)) / math.hypot(1, n)
            return math.tan(math.atan(n) + math.asin(max(-1., min(1., t))))

        def station(p):
            return mid + ((p-n)/math.hypot(1, p)-k)/delta

        def end_x(x, u):
            p = pitch(x)
            return x + (u-h*p)/math.hypot(1, p)

        candidates = {lo, hi}
        for u in ends:
            # End X can turn back, particularly on long overhangs.
            cuts = [lo, hi]
            if delta and abs(n-u*delta) > 1e-12:
                p = (h*delta-1)/(n-u*delta)
                if abs(p) < 1 and lo < (x := station(p)) < hi:
                    cuts.insert(1, x)
                    candidates.add(x)
            for a, b in pairwise(cuts):
                x1, x2 = sorted((end_x(a, u), end_x(b, u)))
                for v in xs:
                    if x1 < v < x2:
                        candidates.add(_root(lambda x: end_x(x, u)-v, a, b))
            if delta:
                for grade in slopes:
                    c = (m-grade)*n - delta*(h-grade*u)
                    if abs(c) > 1e-12:
                        p = -(m-grade+delta*(u+grade*h))/c
                        if abs(p) < 1 and lo < (x := station(p)) < hi:
                            candidates.add(x)

        if delta:
            # For a fixed road vertex X, gap = z(x)+p(X-x)+h*sqrt(1+p²)-Z.
            # Its second derivative with respect to p, up to a common
            # nonzero factor, is a*p²+b*p+c as below.
            roots = _quadratic(2*m*n - 1 - h*delta, 3*(m+n), 2-m*n - h*delta)
            cuts = sorted([lo, hi] + [station(p) for p in roots if abs(p) < 1 and lo < station(p) < hi])
            for v in xs:
                def derivative(x):
                    p = pitch(x)
                    c = 1/math.hypot(1, p)
                    return (m-p)*(1+n*p)*c**3 + delta*(v-x+h*p*c)

                for a, b in pairwise(cuts):
                    x = _root(derivative, a, b)
                    if x is not None:
                        candidates.add(x)

        for x in sorted(candidates):
            pose_count += 1
            p, z = pitch(x), road(x)
            c = 1/math.hypot(1, p)
            edges = [x+(u-h*p)*c for u in ends]
            for name, (a, b) in zip(regions, pairwise(edges)):
                for v in (a, b, *(v for v in xs if a < v < b)):
                    body_z = z + p*(v-x) + h/c
                    gap = body_z-road(v)
                    if name not in minima or gap < minima[name]["clear_mm"]-1e-8:
                        minima[name] = dict(clear_mm=gap, x_mm=v, road_z_mm=road(v), underside_z_mm=body_z,
                                            rear_mm=[x, z], front_mm=[x+wheel*c, z+wheel*c*p],
                                            angle_deg=math.degrees(math.atan(p)))
    return dict(minima=minima, critical=min(minima, key=lambda name: minima[name]["clear_mm"]),
                evaluated_poses=pose_count)


def gate_reach(kind, half_width, offset):
    """Maximum inward excursion at a lateral distance from the nearer hinge.

    For paired equal folding panels of length L the free end travels on the
    gate line. The outer segment sweeps y=(2L cos(t)-x)tan(t), maximised at
    cos(t)=(x/2L)^(1/3) or at the elbow where x=L cos(t).
    """
    if offset >= half_width:
        return 0.
    if kind == "double_swing":
        return math.sqrt(max(0., half_width**2-offset**2))
    leaf = half_width/2
    if offset <= leaf/math.sqrt(2):
        return math.sqrt(max(0., leaf**2-offset**2))
    return 2*leaf*(1-(offset/(2*leaf))**(2/3))**1.5


def _gate(spec, result):
    g, park, v = spec["gate"], spec["parking"], spec["vehicle"]
    clear = length(g, "rough_opening_mm") - sum(number(g[k], k) for k in ("left_finish_mm", "right_finish_mm"))
    cat = length(g, "catalogue_mm")
    fit = number(g["fit_each_mm"], "side allowance")
    if clear <= 0:
        raise ValueError("Pier finishes consume the opening")
    result.minimum("CLEAR_OPENING", "gate", clear, cat+2*fit,
                   "Measure between finished piers and allow for both fittings before ordering.")
    cut = flag(g, "cut_rc")
    result.check("RC_COLUMN", "gate", not cut, cut, False, "Do not cut the structural pier to fit the gate.")
    kind = choice(g, "kind", ("bifold", "trackless_bifold", "double_swing"))
    car_length = sum(length(v, k) for k in ("wheelbase_mm", "front_overhang_mm", "rear_overhang_mm"))
    width = length(v, "width_mm")
    center = number(park["center_x_mm"], "vehicle centre")
    bumper = length(park, "bay_depth_mm") - number(park["front_gap_mm"], "front parking gap") - car_length
    result.minimum("BAY_DEPTH", "parking", bumper, 0, "Reserve vehicle length and the front parking gap.")
    lateral = min(center, clear-center)-width/2
    result.minimum("BAY_WIDTH", "parking", lateral, 0, "Keep the full vehicle between finished piers.")
    half = cat/2
    thick = length(g, "leaf_thickness_mm")/2
    offset = max(0., lateral - (clear-cat)/2 - thick)
    reach = gate_reach(kind, half, offset) + thick
    buffer = number(g["bumper_buffer_mm"], "bumper buffer")
    result.minimum("GATE_SWING", "parking", bumper-reach, buffer,
                   "Clear the folded wing and the specified buffer at the nearest bumper corner.")
    result.metrics.update(clear_opening_mm=clear, oversize_mm=max(0., cat-clear), fitting_margin_mm=clear-cat-2*fit,
                          vehicle_length_mm=car_length, bumper_mm=bumper, gate_reach_mm=reach,
                          bumper_margin_mm=bumper-reach-buffer)
    return dict(half_width_mm=half, nearest_corner_mm=offset, hinge_inset_mm=(clear-cat)/2)


def _sector_contact(rect, radius, end):
    """First angle of a rotating radial link against an expanded obstacle."""
    if not radius:
        return None
    x, y, u, v = rect
    angles = {0., end, math.pi/2}
    for a in (x, u):
        if abs(a) <= radius:
            angles.add(math.acos(a/radius))
        for b in (y, v):
            angles.add(math.atan2(b, a))
    for b in (y, v):
        if 0 <= b <= radius:
            angle = math.asin(b/radius)
            angles.update((angle, math.pi-angle))
    for t in sorted(a for a in angles if 0 <= a <= end):
        lo, hi = 0., radius
        for start, stop, direction in ((x, u, math.cos(t)), (y, v, math.sin(t))):
            if abs(direction) < 1e-12:
                if start > 0 or stop < 0:
                    hi = -1
                    break
                continue
            a, b = sorted((start/direction, stop/direction))
            lo, hi = max(lo, a), min(hi, b)
        if lo <= hi+1e-8:
            return math.degrees(t)
    return None


def _security_door(d, result):
    width, height, thickness = [length(d, k) for k in ("width_mm", "height_mm", "thickness_mm")]
    support = choice(d, "support", ("pivot", "hinges"))
    offset = number(d["pivot_offset_mm"], "pivot offset") if support == "pivot" else 0.
    if offset >= width/2:
        raise ValueError("Place an offset pivot between the heel and the leaf centreline")
    mass = width*height*length(d, "areal_mass_kg_m2")/1e6 + number(d["hardware_mass_kg"], "hardware mass")
    # Static gravity moment about the support line with a central mass.
    moment = mass * 9.80665 * (width/2-offset) / 1000
    rated = number(d["rated_kg"], "assembly mass rating")
    rating = max(150., mass) if support == "pivot" else mass
    result.minimum("SUPPORT_RATING", "door", rated, rating,
                   "Rate the complete support set for this leaf, with at least 150 kg for pivots.")
    result.minimum("SUPPORT_MOMENT", "door", number(d["rated_moment_nm"], "moment rating"), moment,
                   "Verify the support assembly against the static gravity moment.")
    if support == "pivot":
        paired = flag(d, "floor_header_set")
        result.check("PIVOT_SET", "door", paired and offset > 0, [paired, offset], "offset floor and header set",
                     "Use an offset heavy-duty floor pivot with a matching header pivot.")
    else:
        count = d["hinge_count"]
        if type(count) is not int or not 0 <= count <= 100:
            raise ValueError("Enter a whole number of hinges")
        heavy = flag(d, "heavy_ball_bearing")
        result.check("HEAVY_HINGES", "door", count >= 5 and heavy, [count, heavy], [5, True],
                     "Use at least five heavy ball-bearing hinges with verified assembly capacity.")
    for key in ("jamb", "lintel"):
        anchored = flag(d, key+"_anchored")
        result.check(key.upper()+"_ANCHOR", "door", anchored, anchored, True,
                     f"Verify the structural {key} anchorage.")
    end = math.radians(number(d["travel_deg"], "door travel", minimum=1, maximum=180))
    hits = []
    for i, obj in enumerate(items(d["obstacles"], "swing obstacles")):
        kind = choice(obj, "kind", ("shoe_cabinet", "column", "wall", "fixture"))
        x, y, u, v = [number(c, "obstacle limit", minimum=-1e6)
                      for c in items(obj["bounds_mm"], "bounds", 4)]
        if x >= u or y >= v:
            raise ValueError("Use increasing [left, bottom, right, top] bounds from the pivot axis")
        # A half-thickness box expansion conservatively includes leaf corners.
        half = thickness/2
        for part, radius, rect in (("leaf", width-offset, (x-half, y-half, u+half, v+half)),
                                   ("heel", offset, (-u-half, -v-half, -x+half, -y+half))):
            t = _sector_contact(rect, radius, end)
            if t is not None:
                hits.append(dict(obstacle=i, kind=kind, part=part, angle_deg=t))
    result.check("DOOR_SWING", "door", not hits, len(hits), 0, "Clear both the leaf and the pivot heel.")
    result.metrics.update(leaf_mass_kg=mass, gravity_moment_nm=moment, support_required_kg=rating,
                          swing_radius_mm=width-offset, door_contacts=len(hits))
    return hits


def _evaluate(spec, result: Audit):
    gate = _gate(spec, result)
    drive = vehicle_clearance(spec["profile_mm"], spec["vehicle"])
    for zone in ("front", "belly", "rear"):
        gap = drive["minima"][zone]["clear_mm"]
        code = {"front": "APPROACH", "belly": "BREAKOVER", "rear": "DEPARTURE"}[zone]
        result.check(code, zone, gap > 1e-7, gap, "> 0 mm",
                     f"Ease the grade transition to clear the {zone} of the vehicle.")
        result.metrics[zone+"_gap_mm"] = gap
    v = spec["vehicle"]
    result.metrics.update(
        min_clearance_mm=drive["minima"][drive["critical"]]["clear_mm"],
        approach_deg=math.degrees(math.atan(v["clearance_mm"]/v["front_overhang_mm"])),
        breakover_deg=2*math.degrees(math.atan(2*v["clearance_mm"]/v["wheelbase_mm"])),
        departure_deg=math.degrees(math.atan(v["clearance_mm"]/v["rear_overhang_mm"])),
    )
    hits = _security_door(spec["door"], result)
    return dict(gate_sweep=gate, vehicle_sweep=drive, door_contacts=hits)


def audit_entrance_gate(spec: dict) -> dict:
    """Check pier finishes, parked-car and apron clearance and the security door."""
    return audit("G42", spec, _evaluate)
