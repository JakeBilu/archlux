"""G43 tropical design-hour cooling, supply throw and gravity drain checks.

The load is an explicit steady-state estimate at a selected solar hour. All
building coordinates are millimetres. Azimuth is clockwise from north for
glazing. Indoor plan yaw is counterclockwise from +X, as in the camera gate.
"""

from __future__ import annotations

import math
from itertools import pairwise

from ._craft import Audit, audit, choice, flag, items, length, number

BTU_H_PER_W = 3.412141633
# Illustrative screening values. Substitute tested product data where known.
GLAZING = {
    "clear_6mm": (.82, 5.8),
    "tinted": (.53, 5.7),
    "low_e_double": (.28, 1.9),
    "solar_laminated": (.35, 5.4),
}
CAPACITY_BTU_H = {1: 9300, 1.5: 12500, 2: 18000, 2.5: 23000, 3: 28000, 3.5: 32000, 4: 36000, 5: 46000}
ORIENTATIONS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
PEOPLE_W = {
    "bedroom": (65, 45), "living": (75, 55), "office": (75, 55),
    "training": (80, 65), "wet_kitchen": (100, 95), "dining": (80, 65),
}


def demo_tropical_hvac_spec() -> dict:
    return {
        "room": {"use": "bedroom", "width_mm": 5400, "length_mm": 4600, "height_mm": 3000,
                 "top_floor": True, "roof_u": 1.4, "roof_extra_k": 12, "wall_u": 1.8},
        "design": {"latitude_deg": 3, "day_of_year": 105, "solar_hour": 15.5,
                   "direct_normal_w_m2": 740, "diffuse_vertical_w_m2": 100,
                   "outdoor_c": 34, "indoor_c": 24, "outdoor_rh_pct": 70, "indoor_rh_pct": 55,
                   "fresh_air_l_s": 10, "infiltration_ach": .45, "allowance_pct": 5},
        "facades": [
            {"orientation": "W", "wall_width_mm": 4600,
             "windows": [{"width_mm": 3200, "height_mm": 2100, "glass": "solar_laminated",
                          "overhang_mm": 900, "gap_mm": 150}]},
            {"orientation": "N", "wall_width_mm": 5400,
             "windows": [{"width_mm": 1800, "height_mm": 1500, "glass": "tinted",
                          "overhang_mm": 600, "gap_mm": 100}]},
        ],
        "heat_gains": {"occupants": 2, "lighting_w": 130, "equipment_w": 230,
                     "cooking_w": 0, "moisture_kg_h": 0},
        "unit": {"style": "wall_split", "hp": 2, "inverter": True, "dehumidification": False,
                 "x_mm": 200, "y_mm": 1700, "z_mm": 2550, "yaw_deg": 0, "down_deg": 16,
                 "spread_deg": 32, "vertical_deg": 24, "throw_mm": 4700,
                 "width_mm": 900, "depth_mm": 300, "body_mm": 260},
        "targets": [
            {"kind": "pillow", "x_mm": 4200, "y_mm": 3650, "z_mm": 700, "radius_mm": 380},
            {"kind": "fan", "x_mm": 2700, "y_mm": 2400, "z_mm": 2750, "radius_mm": 720},
        ],
        "refrigerant": {"run_m": 12, "precharge_m": 15, "additional_charge_confirmed": False},
        "drain": {
            "route_mm": [[200, 1700, 2500], [2200, 1700, 2470], [2200, 4100, 2440], [2200, 4100, 50]],
            "outlets": [{"kind": "bathroom_trap", "point_mm": [2200, 4100, 50]},
                        {"kind": "rainwater_downpipe", "point_mm": [5200, 4300, 140]}],
            "destination": 0, "concealed": True, "insulated": True,
        },
    }


def humidity_ratio(temperature_c, rh_pct):
    """kg water/kg dry air at 101.325 kPa using a Magnus vapour-pressure fit."""
    t = number(temperature_c, "dry bulb °C", minimum=5, maximum=55)
    rh = number(rh_pct, "relative humidity", maximum=100)
    pv = rh/100 * .61094 * math.exp(17.625*t/(243.04+t))
    return .62198*pv/(101.325-pv)


def solar_vector(latitude_deg, day_of_year, solar_hour):
    """Unit east, north, up vector at local apparent solar time."""
    lat = math.radians(number(latitude_deg, "latitude", minimum=1, maximum=5))
    if type(day_of_year) is not int or not 1 <= day_of_year <= 366:
        raise ValueError("Enter the day of year from 1 to 366")
    hour = math.radians(15*(number(solar_hour, "solar hour", maximum=24)-12))
    dec = math.radians(23.45*math.sin(math.tau*(284+day_of_year)/365))
    return (-math.cos(dec)*math.sin(hour),
            math.cos(lat)*math.sin(dec)-math.sin(lat)*math.cos(dec)*math.cos(hour),
            math.sin(lat)*math.sin(dec)+math.cos(lat)*math.cos(dec)*math.cos(hour))


def _envelope(spec, m, area, height, dt):
    design, room = spec["design"], spec["room"]
    east, north, up = solar_vector(design["latitude_deg"], design["day_of_year"], design["solar_hour"])
    beam = number(design["direct_normal_w_m2"], "beam irradiance", maximum=1600)
    sky = number(design["diffuse_vertical_w_m2"], "diffuse irradiance", maximum=1000)
    wall_u = length(room, "wall_u")
    roof_u = length(room, "roof_u")
    roof_extra = number(room["roof_extra_k"], "roof temperature increment", maximum=60)
    m["roof_w"] = area*roof_u*(dt+roof_extra) if flag(room, "top_floor") else 0.
    m.update(glazing_m2=0., glass_conduction_w=0., solar_w=0., wall_w=0.,
             solar_altitude_deg=math.degrees(math.asin(max(-1., min(1., up)))))
    receipts = []
    perimeter = 0.
    for facade in items(spec["facades"], "exposed walls", 16):
        orientation = choice(facade, "orientation", ORIENTATIONS)
        az = ORIENTATIONS.index(orientation)*math.pi/4
        incidence = max(0., east*math.sin(az)+north*math.cos(az)) if up > 0 else 0.
        diffuse = sky if up > 0 else 0.
        width = length(facade, "wall_width_mm")
        perimeter += width
        opaque = width*height/1e6
        panes = []
        for window in items(facade["windows"], "windows", 40):
            w, h = length(window, "width_mm"), length(window, "height_mm")
            if h > height or w > width:
                raise ValueError("Glazing must fit its facade")
            glass = choice(window, "glass", GLAZING)
            shgc, u = GLAZING[glass]
            shgc = number(window.get("shgc", shgc), "SHGC", maximum=1)
            u = number(window.get("u_w_m2k", u), "glazing U", minimum=.01, maximum=10)
            projection, gap = number(window["overhang_mm"], "overhang"), number(window["gap_mm"], "head gap")
            shade = min(1., max(0., (projection*up/incidence-gap)/h)) if incidence > 1e-9 else 0.
            incident = diffuse+beam*incidence*(1-shade)
            surface = w*h/1e6
            opaque -= surface
            gain = surface*shgc*incident
            m["glazing_m2"] += surface
            m["glass_conduction_w"] += surface*u*dt
            m["solar_w"] += gain
            panes.append(dict(area_m2=surface, shgc=shgc, u_w_m2k=u, shaded_fraction=shade,
                              incident_w_m2=incident, solar_w=gain))
        if opaque < -1e-8:
            raise ValueError("Total glazing area exceeds its facade")
        # Sol-air screening increment with absorptance 0.45 and exterior
        # surface coefficient 20 W/(m² K). Overhang credit applies to glass.
        wall_load = max(0., opaque)*wall_u*(dt+.45*(diffuse+beam*incidence)/20)
        m["wall_w"] += wall_load
        receipts.append(dict(orientation=orientation, direct_cosine=incidence,
                             opaque_m2=max(0., opaque), wall_w=wall_load, windows=panes))
    if perimeter > 2*(room["width_mm"]+room["length_mm"])+1e-8:
        raise ValueError("Exposed walls exceed the rectangular perimeter")
    return receipts


def _load(spec, result):
    room, design, loads = spec["room"], spec["design"], spec["heat_gains"]
    width, depth, height = [length(room, k) for k in ("width_mm", "length_mm", "height_mm")]
    area = width*depth/1e6
    m = result.metrics
    m.update(area_m2=area, volume_m3=area*height/1000)
    outside, inside = (number(design[key], key, minimum=5, maximum=55) for key in ("outdoor_c", "indoor_c"))
    if outside <= inside:
        raise ValueError("Select a cooling design hour with outdoor temperature above the set point")
    dt = outside-inside
    facades = _envelope(spec, m, area, height, dt)
    occupants = loads["occupants"]
    if type(occupants) is not int or not 0 <= occupants <= 10000:
        raise ValueError("Enter a whole number of occupants")
    sensible, latent = PEOPLE_W[choice(room, "use", PEOPLE_W)]
    outdoor = humidity_ratio(outside, design["outdoor_rh_pct"])
    indoor = humidity_ratio(inside, design["indoor_rh_pct"])
    fresh = number(design["fresh_air_l_s"], "outdoor air")
    ach = number(design["infiltration_ach"], "infiltration ACH", maximum=100)
    airflow = fresh/1000 + m["volume_m3"]*ach/3600
    m.update(fresh_and_infiltration_l_s=airflow*1000, outdoor_ratio_g_kg=outdoor*1000,
             indoor_ratio_g_kg=indoor*1000, air_sensible_w=1.18*1006*airflow*dt,
             air_latent_w=1.18*2_501_000*airflow*max(0., outdoor-indoor),
             people_sensible_w=occupants*sensible, people_latent_w=occupants*latent,
             process_latent_w=number(loads["moisture_kg_h"], "moisture")*2_501_000/3600)
    for k in ("equipment_w", "lighting_w", "cooking_w"):
        m[k] = number(loads[k], k)
    m["sensible_w"] = sum(m[k] for k in ("roof_w", "wall_w", "solar_w", "glass_conduction_w",
                                        "air_sensible_w", "people_sensible_w", "equipment_w", "lighting_w", "cooking_w"))
    m["latent_w"] = m["people_latent_w"]+m["air_latent_w"]+m["process_latent_w"]
    total = m["sensible_w"]+m["latent_w"]
    if total < 1e-9:
        raise ValueError("Supply a nonzero design load")
    allowance = number(design["allowance_pct"], "design allowance", maximum=50)
    peak = total*(1+allowance/100)
    m.update(sensible_ratio=m["sensible_w"]/total, load_kw=peak/1000, load_btu_h=peak*BTU_H_PER_W,
             condensate_l_h=m["latent_w"]*3600/2_501_000)
    return facades


def _unit(u, result):
    m = result.metrics
    hp = number(u["hp"], "HP class", maximum=5)
    if hp not in CAPACITY_BTU_H:
        raise ValueError("Choose a supported HP class")
    capacity = number(u.get("rated_btu_h", CAPACITY_BTU_H[hp]), "rated capacity", minimum=1)
    inverter, dry = flag(u, "inverter"), flag(u, "dehumidification")
    required = m["load_btu_h"]
    recommended = next((size for size, rating in CAPACITY_BTU_H.items() if rating >= required-1e-8), None)
    ratio = capacity/required
    m.update(capacity_btu_h=capacity, capacity_ratio=ratio, recommended_hp=recommended)
    result.minimum("UNDERSIZED", "unit", ratio, .9, "Provide at least 90% of the selected peak load.")
    result.check("SHORT_CYCLING", "unit", ratio <= 1.35+1e-9 or inverter or dry, ratio, 1.35,
                 "Reduce fixed-speed capacity or verify dedicated dehumidification.")
    if recommended is None:
        result.warnings.append("The design load exceeds the example single-unit range. Review a zoned system.")
    if ratio > 1.35+1e-9 and (inverter or dry):
        result.warnings.append("Check minimum modulation and latent performance at part load.")
    if "latent_capacity_w" in u:
        result.minimum("LATENT_CAPACITY", "unit", number(u["latent_capacity_w"], "rated latent capacity"),
                       m["latent_w"], "Check the unit’s design-condition moisture removal.")


def _centre(obj, room):
    p = [number(obj[k], k) for k in ("x_mm", "y_mm", "z_mm")]
    if any(v > room[k] for v, k in zip(p, ("width_mm", "length_mm", "height_mm"))):
        raise ValueError("Locate units and target centres inside the room")
    return p


def _jets(unit):
    style = choice(unit, "style", ("wall_split", "cassette"))
    yaw = number(unit["yaw_deg"], "yaw", minimum=-360, maximum=360)
    down = number(unit["down_deg"], "downward angle", maximum=90)
    horizontal = number(unit["spread_deg"], "horizontal spread", minimum=1, maximum=180)
    vertical = number(unit["vertical_deg"], "vertical spread", minimum=1, maximum=170)
    distance = length(unit, "throw_mm")
    count = 4 if style == "cassette" else 1
    return [dict(yaw_deg=(yaw+90*i) % 360, half_deg=horizontal/2,
                 low_deg=down-vertical/2, high_deg=down+vertical/2, throw_mm=distance)
            for i in range(count)]


def _intercepts(source, jet, centre, radius):
    """Test a horizontal disc against a finite annular sector at its elevation."""
    dx, dy, dz = centre[0]-source[0], centre[1]-source[1], source[2]-centre[2]
    lo, hi = jet["low_deg"], jet["high_deg"]
    near, far = 0., jet["throw_mm"]
    if dz < 0:
        lo, hi, dz = -hi, -lo, -dz
    if not dz:
        if not lo <= 0 <= hi:
            return False
    else:
        if hi <= 0 or lo >= 90:
            return False
        near = dz/math.tan(math.radians(hi)) if hi < 90 else 0.
        if lo > 0:
            far = min(far, dz/math.tan(math.radians(lo)))
        if near > far+1e-8:
            return False
    angle = math.atan2(dy, dx) - math.radians(jet["yaw_deg"])
    offset = max(0., abs(math.atan2(math.sin(angle), math.cos(angle)))-math.radians(jet["half_deg"]))
    d = math.hypot(dx, dy)
    closest = max(near, min(far, d*math.cos(offset)))
    return math.hypot(d*math.sin(offset), d*math.cos(offset)-closest) <= radius+1e-8


def supply_hits(unit, target):
    """Return the active outlet indices that reach an equipment, pillow or fan disc."""
    source, centre = [[number(row[k], k) for k in ("x_mm", "y_mm", "z_mm")] for row in (unit, target)]
    radius = length(target, "radius_mm")
    return [i for i, jet in enumerate(_jets(unit)) if _intercepts(source, jet, centre, radius)]


def _airflow(spec, result):
    u, room = spec["unit"], spec["room"]
    source = _centre(u, room)
    for key in ("width_mm", "depth_mm", "body_mm"):
        length(u, key)
    jets = _jets(u)
    if u["style"] == "cassette":
        spare = min(min(source[0], room["width_mm"]-source[0])-u["width_mm"]/2,
                    min(source[1], room["length_mm"]-source[1])-u["depth_mm"]/2)
        result.minimum("CASSETTE_FIT", "unit", spare, 0,
                       "Keep the whole cassette footprint inside the ceiling plan.")
    rules = {
        "pillow": ("PILLOW_DRAFT", "Redirect the throw clear of the sleeping position."),
        "gas_hob": ("FLAME_THROW", "Keep the supply stream clear of the hob flame."),
        "dining_flame": ("FLAME_THROW", "Keep the supply stream clear of dining flames."),
        "fan": ("FAN_TURBULENCE", "Move the throw or fan clear of the swept blade disc."),
    }
    contacts = []
    for i, obj in enumerate(items(spec["targets"], "supply targets", 64)):
        kind = choice(obj, "kind", rules)
        code, message = rules[kind]
        centre, radius = _centre(obj, room), length(obj, "radius_mm")
        hits = [j for j, jet in enumerate(jets) if _intercepts(source, jet, centre, radius)]
        result.check(code, f"targets[{i}]", not hits, hits, [], message)
        if hits:
            contacts.append(dict(target=i, kind=kind, outlets=hits))
    result.metrics["throw_contacts"] = len(contacts)
    return jets, contacts


def _point(values):
    xyz = [number(v, "pipe coordinate", minimum=-1e6) for v in items(values, "pipe XYZ", 3)]
    if len(xyz) != 3:
        raise ValueError("Use three coordinates per drain station")
    return xyz


def _pipes(spec, result):
    pipe = spec["refrigerant"]
    run = length(pipe, "run_m")
    threshold = number(pipe["precharge_m"], "pre-charge length", minimum=15, maximum=25)
    confirmed = flag(pipe, "additional_charge_confirmed")
    result.check("REFRIGERANT_CHARGE", "refrigerant", run <= threshold or confirmed, run, threshold,
                 "Confirm additional charge and line limits with the selected unit supplier.")
    if run > threshold and confirmed:
        result.warnings.append("The line exceeds the pre-charge distance. Keep the additional-charge record.")
    d = spec["drain"]
    concealed, insulated = flag(d, "concealed"), flag(d, "insulated")
    result.check("DRAIN_INSULATION", "drain", not concealed or insulated, insulated, True,
                 "Insulate the concealed condensate line against sweating.")
    points = [_point(p) for p in items(d["route_mm"], "drain route", 64)]
    if len(points) < 2:
        raise ValueError("Measure the drain inlet and each change of grade to its discharge")
    outlets = []
    for outlet in items(d["outlets"], "drain outlets", 32):
        choice(outlet, "kind", ("bathroom_trap", "rainwater_downpipe"))
        outlets.append(_point(outlet["point_mm"]))
    selected = d["destination"]
    if type(selected) is not int or not 0 <= selected < len(outlets):
        raise ValueError("Select a surveyed drain outlet")
    result.check("DRAIN_OUTLET", "drain", math.dist(points[-1], outlets[selected]) <= .1,
                 points[-1], outlets[selected], "Terminate at the measured permitted drain connection.")
    distances = [math.dist(points[0][:2], p[:2]) for p in outlets]
    if distances[selected] > min(distances)+.1:
        result.warnings.append("A nearer surveyed outlet exists in plan. Confirm routing and local discharge rules.")
    segments = []
    for i, (a, b) in enumerate(pairwise(points)):
        span, fall = math.dist(a[:2], b[:2]), a[2]-b[2]
        if not span and not fall:
            raise ValueError("Remove duplicate pipe stations")
        slope = fall/span if span else None
        if slope is not None and not math.isfinite(slope):
            raise ValueError("Drain stations are too close together")
        result.check("DRAIN_FALL", f"drain.route_mm[{i}:{i+1}]", fall > 0 and fall >= span/100-1e-9,
                     fall, span/100, "Provide a continuous downward fall of at least 1:100 on every run.")
        segments.append(dict(run_mm=span, fall_mm=fall, slope=slope, required_mm=span/100))
    result.metrics.update(precharge_margin_m=threshold-run, drain_run_mm=sum(s["run_mm"] for s in segments),
                          drain_fall_mm=points[0][2]-points[-1][2],
                          drain_margin_mm=min(s["fall_mm"]-s["required_mm"] for s in segments))
    return segments


def _evaluate(spec, result: Audit):
    facades = _load(spec, result)
    _unit(spec["unit"], result)
    jets, contacts = _airflow(spec, result)
    segments = _pipes(spec, result)
    return dict(facades=facades, outlets=jets, contacts=contacts, drain_segments=segments)


def audit_tropical_hvac(spec: dict) -> dict:
    """Return a G43 design-hour sizing, throw and pipe report without side effects."""
    return audit("G43", spec, _evaluate)
