"""G48 equatorial solar paths, aperture clipping and workplane screening.

X is east, Y is north and Z is up. The sky integral uses the relative CIE
overcast luminance distribution. The 12 representative days are a design
comparison, not a weather-file or calibrated annual daylight assessment.
"""

from __future__ import annotations

import calendar
import math
from datetime import date
from itertools import pairwise

from ._craft import Audit, audit, choice, items, number

CELL_MM = 500
GLASS_VT = {"clear": .82, "tinted": .44, "low_e": .55, "solar_control": .32}
FACES = {"W": (0, -1), "E": (0, 1), "S": (1, -1), "N": (1, 1)}
EPS = 1e-8
RAD = math.pi/180


def demo_daylight_spec() -> dict:
    return {
        "room": {"width_mm": 5400, "length_mm": 4600, "height_mm": 3000,
                 "workplane_mm": 750, "target_lux": 200, "wall_reflectance": .60, "floor_reflectance": .32},
        "location": {"latitude_deg": 1.5, "longitude_deg": 103.75, "utc_offset_h": 8,
                     "year": 2026, "month": 4, "day": 21, "hour": 15.5, "time_basis": "solar"},
        "sky": {"diffuse_horizontal_lux": 14500, "direct_normal_lux": 78000},
        "windows": [{"face": "W", "offset_mm": 650, "width_mm": 2700,
                     "sill_mm": 800, "head_mm": 2500, "overhang_mm": 1600, "gap_mm": 150,
                     "glass": "low_e", "sheer": False}],
        "skylights": [{"bounds_mm": [2700, 1900, 4400, 3400], "depth_mm": 600,
                       "well_reflectance": .68, "glass": "low_e"}],
        "targets": [
            {"kind": "monitor", "position_mm": [1600, 1650, 1100], "azimuth_deg": 270},
            {"kind": "pillow", "position_mm": [4300, 3800, 650]},
        ],
    }


def _solar_terms(julian):
    """Solar declination in radians and equation of time in minutes."""
    t = (julian-2451545)/36525
    mean = ((280.46646+t*(36000.76983+.0003032*t)) % 360)*RAD
    anomaly = (357.52911+t*(35999.05029-.0001537*t))*RAD
    e = .016708634-t*(.000042037+.0000001267*t)
    center = (math.sin(anomaly)*(1.914602-t*(.004817+.000014*t))
              + math.sin(2*anomaly)*(.019993-.000101*t)+.000289*math.sin(3*anomaly))
    omega = (125.04-1934.136*t)*RAD
    longitude = mean+(center-.00569-.00478*math.sin(omega))*RAD
    obliquity = (23+(26+(21.448-t*(46.815+t*(.00059-.001813*t)))/60)/60+.00256*math.cos(omega))*RAD
    decl = math.asin(math.sin(obliquity)*math.sin(longitude))
    y = math.tan(obliquity/2)**2
    equation = (y*math.sin(2*mean)-2*e*math.sin(anomaly)+4*e*y*math.sin(anomaly)*math.cos(2*mean)
                -.5*y*y*math.sin(4*mean)-1.25*e*e*math.sin(2*anomaly))
    return decl, 4*equation/RAD


def solar_position(latitude_deg, month, hour, *, day=21, year=2026, longitude_deg=103.75,
                   utc_offset_h=8, time_basis="solar") -> dict:
    """Geometric sun vector and azimuth clockwise from true north, without refraction."""
    latitude = number(latitude_deg, "latitude", minimum=1, maximum=5)*RAD
    longitude = number(longitude_deg, "longitude", minimum=-180, maximum=180)
    zone = number(utc_offset_h, "UTC offset", minimum=-12, maximum=14)
    local = number(hour, "hour", maximum=24)
    if (time_basis not in ("solar", "civil") or any(type(v) is not int for v in (year, month, day))
            or not 1901 <= year <= 2099 or local >= 24):
        raise ValueError("Use a valid calendar date and solar or civil time")
    jd0 = date(year, month, day).toordinal()+1721424.5
    if time_basis == "civil":
        dec, eq = _solar_terms(jd0+(local-zone)/24)
        solar = local+longitude/15-zone+eq/60
    else:
        solar, eq = local, 0.
        for _ in range(3):
            dec, eq = _solar_terms(jd0+(solar-longitude/15-eq/60)/24)
    angle = (solar-12)*15*RAD
    east = -math.cos(dec)*math.sin(angle)
    north = math.cos(latitude)*math.sin(dec)-math.sin(latitude)*math.cos(dec)*math.cos(angle)
    up = math.sin(latitude)*math.sin(dec)+math.cos(latitude)*math.cos(dec)*math.cos(angle)
    return dict(azimuth_deg=math.atan2(east, north)/RAD % 360,
                altitude_deg=math.asin(max(-1., min(1., up)))/RAD, declination_deg=dec/RAD,
                equation_minutes=eq, solar_hour=solar % 24, east=east, north=north, up=up)


def lightwell_efficiency(width_mm, length_mm, depth_mm, reflectance):
    """Well cavity ratio and a fitted diffuse efficiency for a rectangular shaft."""
    width = number(width_mm, "well width", minimum=1)
    length = number(length_mm, "well length", minimum=1)
    depth = number(depth_mm, "well depth")
    rho = number(reflectance, "well reflectance", maximum=.76)
    wcr = 5*depth*(width+length)/(width*length)
    return wcr, math.exp(-wcr*(.16368-.144678*rho))


def _area(polygon):
    if len(polygon) < 3:
        return 0.
    return abs(sum(a*d-b*c for (a, b), (c, d) in pairwise(polygon+polygon[:1])))/2


def _clip(polygon, width, depth):
    """Clip a convex beam projection against the four walls."""
    for i, bound, sign in ((0, 0, 1), (0, width, -1), (1, 0, 1), (1, depth, -1)):
        if not polygon:
            break
        output = []
        a = polygon[-1]
        inside = sign*(a[i]-bound) >= 0
        for b in polygon:
            new_inside = sign*(b[i]-bound) >= 0
            if new_inside != inside:
                t = (bound-a[i])/(b[i]-a[i])
                q = a[1-i]+t*(b[1-i]-a[1-i])
                output.append((q, bound) if i else (bound, q))
            if new_inside:
                output.append(b)
            a, inside = b, new_inside
        polygon = output
    return polygon if _area(polygon) > EPS else []


def _beam(opening, sun, z, dims):
    sx, sy, up = sun
    if up <= EPS:
        return [], 0.
    if opening["face"] == "roof":
        a, b, c, d = opening["bounds"]
        x, y = sx*opening["depth"]/up, sy*opening["depth"]/up
        # The ceiling and roof rectangles must both admit the same ray.
        a, b, c, d = max(a, a-x), max(b, b-y), min(c, c-x), min(d, d-y)
        if c <= a or d <= b:
            return [], 0.
        x, y = sx*(dims[2]-z)/up, sy*(dims[2]-z)/up
        poly = [(a-x, b-y), (c-x, b-y), (c-x, d-y), (a-x, d-y)]
        flux_area = up*(c-a)*(d-b)
    else:
        k, sign = FACES[opening["face"]]
        incidence = sign*sun[k]
        if incidence <= EPS:
            return [], 0.
        left, right = opening["start"], opening["end"]
        top = min(opening["head"], opening["head"]+opening["gap"]-opening["shade"]*up/incidence)
        bottom = max(z, opening["sill"])
        if top <= bottom:
            return [], 0.
        poly = []
        for u, level in ((left, bottom), (right, bottom), (right, top), (left, top)):
            x, y = (u, opening["edge"]) if k else (opening["edge"], u)
            poly.append((x-sx*(level-z)/up, y-sy*(level-z)/up))
        flux_area = incidence*(top-bottom)*(right-left)
    return _clip(poly, *dims[:2]), flux_area


def _contains(poly, x, y):
    if not poly:
        return False
    pos = neg = False
    a = poly[-1]
    for b in poly:
        value = (b[0]-a[0])*(y-a[1])-(b[1]-a[1])*(x-a[0])
        pos |= value > EPS
        neg |= value < -EPS
        if pos and neg:
            return False
        a = b
    return True


def _vertical_factor(height, shade, gap):
    """Relative incident flux from the CIE overcast sky on an infinitely wide shaded façade."""
    if not shade:
        return (math.pi/2+4/3)*3/(7*math.pi)
    total = 0.
    n = 12
    step = math.pi/(2*n)
    cosines = [math.cos((j+.5)*step) for j in range(n)]
    for i in range(n):
        beta = (i+.5)*step
        tangent = shade*math.tan(beta)
        scale = (1+2*math.sin(beta))*math.cos(beta)**2
        for cosine in cosines:
            visible = max(0., 1-max(0., tangent/cosine-gap)/height)
            total += scale*cosine*visible
    return total*2*step*step*3/(7*math.pi)


def _sky_factor(opening, x, y, z, height):
    """Midpoint quadrature of projected solid angle, with the CIE sky normalised to Eh."""
    if opening["face"] == "roof":
        a, b, c, d = opening["bounds"]
        plane = height-z
        horizontal = True
        a, b, c, d = a-x, b-y, c-x, d-y
    else:
        k, _ = FACES[opening["face"]]
        plane = abs((x, y)[k]-opening["edge"])
        transverse = (y, x)[k]
        a, c = opening["start"]-transverse, opening["end"]-transverse
        b, d = max(0., opening["sill"]-z), opening["head"]-z
        d = min(d, (d+opening["gap"])*plane/(plane+opening["shade"]))
        if d <= b:
            return 0.
        horizontal = False
    # Refine near a large, close aperture without making distant points costly.
    nu = min(24, max(4, math.ceil(2*(c-a)/plane)))
    nv = min(24, max(4, math.ceil(2*(d-b)/plane)))
    du, dv = (c-a)/nu, (d-b)/nv
    total = 0.
    ordinates = [b+(j+.5)*dv for j in range(nv)]
    for i in range(nu):
        r2 = plane*plane+(a+(i+.5)*du)**2
        for v in ordinates:
            rr = r2+v*v
            distance = math.sqrt(rr)
            alt = (plane if horizontal else v)/distance
            total += (1+2*alt)*alt*plane/(rr*distance)
    return total*du*dv*3/(7*math.pi)*opening["vt"]*opening["efficiency"]


def _openings(spec, dims):
    result = []
    width, depth, height = dims

    def transmittance(o):
        glass = choice(o, "glass", GLASS_VT)
        return number(o.get("vt", GLASS_VT[glass]), "visible transmittance", maximum=1)

    for idx, window in enumerate(items(spec["windows"], "windows", 12)):
        face = choice(window, "face", FACES)
        k, sign = FACES[face]
        start = number(window["offset_mm"], "offset")
        end = start+number(window["width_mm"], "window width", minimum=1)
        sill = number(window["sill_mm"], "sill")
        head = number(window["head_mm"], "window head")
        gap = number(window["gap_mm"], "overhang gap")
        shade = number(window["overhang_mm"], "overhang")
        if end > dims[1-k] or head <= sill or head > height or type(window["sheer"]) is not bool:
            raise ValueError("Fit window and shade to the selected façade")
        vt = transmittance(window)*(.18 if window["sheer"] else 1)
        factor = _vertical_factor(head-sill, shade, gap)
        result.append(dict(id=f"window[{idx}]", face=face, start=start, end=end, edge=dims[k] if sign > 0 else 0,
                           sill=sill, head=head, gap=gap, shade=shade, vt=vt, efficiency=1.,
                           bounds=(start, sill, end, head), diffuse_area=vt*(end-start)*(head-sill)*factor))
    for idx, skylight in enumerate(items(spec["skylights"], "skylights", 8)):
        a, b, c, d = [number(v, "roof coordinate") for v in items(skylight["bounds_mm"], "skylight", 4)]
        if not (0 <= a < c <= width and 0 <= b < d <= depth):
            raise ValueError("Place the roof opening inside the ceiling")
        shaft = number(skylight["depth_mm"], "well depth")
        rho = number(skylight["well_reflectance"], "well reflectance", maximum=1)
        wcr, eff = lightwell_efficiency(c-a, d-b, shaft, min(.76, rho))
        vt = transmittance(skylight)
        result.append(dict(id=f"roof[{idx}]", face="roof", bounds=(a, b, c, d), depth=shaft,
                           wcr=wcr, efficiency=eff, vt=vt, diffuse_area=vt*(c-a)*(d-b)*eff))
    for i, entry in enumerate(result):
        a, b, c, d = entry["bounds"]
        for other in result[:i]:
            if entry["face"] == other["face"]:
                x, y, u, v = other["bounds"]
                if min(c, u) > max(a, x) and min(d, v) > max(b, y):
                    raise ValueError("Do not overlap openings on the same face")
    return result


def _stations(length):
    count = max(1, math.floor(length/CELL_MM+.5))
    start = (length-CELL_MM*(count-1))/2
    coordinates = [start+i*CELL_MM for i in range(count)]
    widths = [CELL_MM]*count
    widths[0] = widths[-1] = start+CELL_MM/2 if count > 1 else length
    return coordinates, widths


def _paint(values, polygon, xs, ys, lux):
    """Scan-convert a convex patch at cell centres, including rays tangent to an edge."""
    from bisect import bisect_left, bisect_right

    if not polygon or lux <= 0:
        return
    # Project each edge only onto the rows it actually spans. Preserve the
    # inclusive end points and the interpolation order of the full-grid test.
    rows = [[] for _ in ys]
    for (a, b), (c, d) in pairwise(polygon+polygon[:1]):
        start = bisect_left(ys, min(b, d)-EPS)
        stop = bisect_right(ys, max(b, d)+EPS)
        for j in range(start, stop):
            if abs(b-d) < EPS:
                rows[j].extend((a, c))
            else:
                rows[j].append(a+(c-a)*(ys[j]-b)/(d-b))
    for j, cuts in enumerate(rows):
        if cuts:
            left, right = bisect_left(xs, min(cuts)-EPS), bisect_right(xs, max(cuts)+EPS)
            for i in range(j*len(xs)+left, j*len(xs)+right):
                values[i] = max(values[i], lux)


def _median(values, weights):
    halfway = sum(weights)/2
    total = 0.
    sorted_pairs = sorted(zip(values, weights))
    for i, (lux, area) in enumerate(sorted_pairs):
        total += area
        if abs(total-halfway) < EPS and i+1 < len(values):
            return (lux+sorted_pairs[i+1][0])/2
        if total >= halfway:
            return lux
    return sorted_pairs[-1][0]


def _evaluate(spec, result: Audit):
    room = spec["room"]
    dims = tuple(number(room[k], k, minimum=500, maximum=25000) for k in ("width_mm", "length_mm", "height_mm"))
    width, depth, height = dims
    plane = number(room["workplane_mm"], "workplane", maximum=height-100)
    target = number(room["target_lux"], "daylight target", minimum=150, maximum=300)
    rho = [number(room[k], k, maximum=1) for k in ("wall_reflectance", "floor_reflectance")]
    openings = _openings(spec, dims)
    albedo = max(rho+[o["well_reflectance"] for o in spec["skylights"]])
    result.check("ALBEDO_CAP", "materials", albedo <= .76, albedo, .76,
                 "Use measured finishes at or below 0.76 reflectance.")
    wall, floor = [min(.76, v) for v in rho]
    sky = spec["sky"]
    diffuse = number(sky["diffuse_horizontal_lux"], "diffuse horizontal lux", maximum=150000)
    direct = number(sky["direct_normal_lux"], "direct normal lux", maximum=160000)
    location = spec["location"]
    sun = solar_position(**location)
    sun_path = [solar_position(**{**location, "hour": h/2}) for h in range(10, 41)]
    xs, dx = _stations(width)
    ys, dy = _stations(depth)
    weights = [u*v for v in dy for u in dx]
    surface = 2*(width*depth+height*(width+depth))
    if len(weights)*len(openings) > 8000:
        raise ValueError("Separate very large multi-aperture plans into daylight zones")
    # Uniform first bounce: share diffuse flux equally between floor and walls.
    sky_bounce = sum(o["diffuse_area"] for o in openings)*(floor+wall)/2/surface
    factors = [sum(_sky_factor(o, x, y, plane, height) for o in openings) for y in ys for x in xs]

    def solve(position, capture=False):
        up = position["up"]
        vector = (position["east"], position["north"], up)
        beam = direct*math.exp(-.13*(1/max(.05, up)-1)) if up > EPS else 0.
        sky_lux = diffuse*math.sqrt(up) if up > EPS else 0.
        bounce = sky_lux*sky_bounce
        beams = [0.]*len(factors)
        patches = []
        for o in openings:
            face_lux = beam*o["vt"]
            poly, projected = _beam(o, vector, 0., dims) if face_lux else ([], 0.)
            desk, _ = _beam(o, vector, plane, dims) if face_lux else ([], 0.)
            reach = min(projected, _area(poly)*max(0., up))
            bounce += face_lux*(reach*floor+(projected-reach)*wall)/surface
            _paint(beams, desk, xs, ys, face_lux*up)
            if capture:
                patches.append(dict(source=o["id"], floor_mm=poly, workplane_mm=desk,
                                    floor_m2=_area(poly)/1e6, workplane_m2=_area(desk)/1e6,
                                    normal_lux=face_lux, direct_lux=face_lux*max(0., up)))
        return sky_lux, bounce, beams, patches

    sky_lux, bounce, beams, patches = solve(sun, True)
    lux = [factor*sky_lux+bounce+beam for factor, beam in zip(factors, beams)]
    median = _median(lux, weights)
    result.minimum("WORKPLANE_MEDIAN", "workplane", median, target,
                   "Review clear glazing, lightwell depth and the daylight target at this hour.")
    vector = (sun["east"], sun["north"], sun["up"])
    risks = []
    for i, obj in enumerate(items(spec["targets"], "glare targets", 32)):
        kind = choice(obj, "kind", ("monitor", "tv", "pillow"))
        x, y, z = [number(q, "target position") for q in items(obj["position_mm"], "target XYZ", 3)]
        if x > width or y > depth or z > height:
            raise ValueError("Place all measured glare targets inside the room")
        if kind == "pillow":
            incidence = max(0., sun["up"])
        else:
            azimuth = number(obj["azimuth_deg"], "screen outward azimuth", maximum=360)*RAD
            incidence = max(0., sun["east"]*math.sin(azimuth)+sun["north"]*math.cos(azimuth))
        peak, source, required = 0., None, None
        for o, patch in zip(openings, patches):
            poly, _ = _beam(o, vector, z, dims)
            value = incidence*patch["normal_lux"]
            if value > peak and _contains(poly, x, y):
                peak, source, required = value, o["id"], None
                if o["face"] != "roof":
                    k, sign = FACES[o["face"]]
                    distance = abs(o["edge"]-(x, y)[k])
                    required = max(0., (o["head"]+o["gap"]-z)*sign*vector[k]/sun["up"]-distance)
        note = ("Review a roof diffuser or external shading above the well." if source and source.startswith("roof")
                else "Test a deeper overhang, lower-VT solar glass or a recessed sheer curtain.")
        result.check("GLARE_HOTSPOT", f"{kind}[{i}]", peak <= 2500+EPS, peak, 2500, note)
        risks.append(dict(kind=kind, position_mm=[x, y, z], source=source, direct_lux=peak,
                          shade_depth_mm=required, recommendation=note if peak > 2500+EPS else None))
    # Ten hourly midpoints on the 21st of each month, weighted by month length.
    hours = 0
    daylit, overlit = [0]*len(lux), [0]*len(lux)
    year = location.get("year", 2026)
    for month in range(1, 13):
        days = calendar.monthrange(year, month)[1]
        for h in range(8, 18):
            sample = solar_position(**{**location, "month": month, "day": 21, "hour": h+.5})
            ambient, reflected, rays, _ = solve(sample)
            hours += days
            for i, ray in enumerate(rays):
                if factors[i]*ambient+reflected+ray >= 300-EPS:
                    daylit[i] += days
                if ray > 1000+EPS:
                    overlit[i] += days
    cells = [dict(x_mm=xs[i % len(xs)], y_mm=ys[i//len(xs)], area_m2=area/1e6,
                  direct_lux=beams[i], sky_lux=factors[i]*sky_lux, bounce_lux=bounce, lux=lux[i],
                  daylight_factor_pct=100*(factors[i]+sky_bounce), daylit_hours=daylit[i], exposed_hours=overlit[i])
             for i, area in enumerate(weights)]
    result.metrics.update(altitude_deg=sun["altitude_deg"], azimuth_deg=sun["azimuth_deg"],
                          grid_count=len(lux), workplane_mm=plane, median_lux=median, min_lux=min(lux),
                          max_lux=max(lux), bounce_lux=bounce, daylight_factor_pct=100*(_median(factors, weights)+sky_bounce),
                          sky_lux=sky_lux, max_target_lux=max((v["direct_lux"] for v in risks), default=0.),
                          sunlit_floor_m2=sum(p["floor_m2"] for p in patches),
                          sda_proxy_pct=100*sum(w for i, w in enumerate(weights) if daylit[i]*2 >= hours)/(width*depth),
                          ase_proxy_pct=100*sum(w for i, w in enumerate(weights) if overlit[i] > 250)/(width*depth),
                          sample_hours=hours, glare_count=sum(v["direct_lux"] > 2500+EPS for v in risks))
    wells = [dict(source=o["id"], cavity_ratio=o["wcr"], efficiency=o["efficiency"])
             for o in openings if o["face"] == "roof"]
    return dict(sun=sun, sun_path=sun_path, patches=patches, wells=wells, targets=risks,
                grid=dict(spacing_mm=CELL_MM, columns=len(xs), rows=len(ys), cells=cells))


def audit_equatorial_daylight(spec: dict) -> dict:
    """Return a workplane grid, direct patches, glare witnesses and sampled daylight metrics."""
    return audit("G48", spec, _evaluate)
