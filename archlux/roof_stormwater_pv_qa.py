"""G52 roof drainage, blocked-outlet overflow and photovoltaic layout.

Screen independent, rectangular catchments using projected plan dimensions.
The orifice, weir and yield models are design proxies. Confirm local rainfall,
outlet charts, fire access and structural resistance before issue.
"""

from __future__ import annotations

import math

from ._craft import choice, count, csv_text, fields, flag, issue, items, length, number
from ._screening import BLUE, INK, RULE, RUST, TEAL, Drawing, decimal, measured, screen

PITCH_DEG = {"metal_sheet": 3, "tile": 17.5, "polycarbonate": 5, "glass_skylight": 5}
CSV_FIELDS = ("Catchment", "Roof", "Area_m2", "Runoff_L_s", "Gutter_L_s", "Outlets_L_s",
              "Blocked_required_L_s", "Overflow_L_s", "PV_modules", "PV_kWp", "PV_kg_m2",
              "Yield_kWh_year", "Result", "Gate")
GRAVITY = 9.80665


def demo_roof_stormwater_pv_spec():
    """A main metal roof, one skylight and a separately drained glass canopy."""
    return {
        "intensity_mm_h": 250, "use": "residential",
        "catchments": [
            {
                "width_mm": 12000, "run_mm": 8500, "wind_wall_m2": 28, "cover": "metal_sheet",
                "pitch_deg": 6, "abutment": True, "flashing_mm": 180,
                "gutter": dict(kind="box", width_mm=300, depth_mm=250, freeboard_mm=90,
                               run_mm=12000, fall_mm=75, manning_n=.013, straight=True),
                "downpipes": dict(count=1, diameter_mm=110),
                "overflow": dict(width_mm=450, crest_mm=170, height_mm=80, external=True),
                "skylights_mm": [[9900, 2500, 1100, 1800]], "valleys_mm": [[10800, 6500, 12000, 8000]],
                "pv": dict(x_mm=900, y_mm=900, rows=3, columns=7, module_width_mm=1100,
                           module_length_mm=2100, gap_x_mm=40, gap_y_mm=100, tilt_deg=12,
                           module_w=510, module_kg=26, mounting_kg=5, allowance_kg_m2=18,
                           setback_mm=600, skylight_buffer_mm=600, latitude_deg=1.5,
                           plane_sun_hours_day=4.3, performance_ratio=.78),
            },
            {
                "width_mm": 3000, "run_mm": 2200, "wind_wall_m2": 6, "cover": "glass_skylight",
                "pitch_deg": 7, "abutment": True, "flashing_mm": 160,
                "gutter": dict(kind="eaves", width_mm=150, depth_mm=120, freeboard_mm=30,
                               run_mm=3000, fall_mm=10, manning_n=.013, straight=True),
                "downpipes": dict(count=1, diameter_mm=75), "overflow": None,
                "skylights_mm": [], "valleys_mm": [], "pv": None,
            },
        ],
    }


def gutter_capacity_l_s(width_mm, water_depth_mm, slope, manning_n=.013):
    """Manning full working section of a rectangular open channel."""
    b = number(width_mm, "channel width", minimum=1)/1000
    h = number(water_depth_mm, "working depth")/1000
    grade = number(slope, "gradient", minimum=-1e6)
    roughness = number(manning_n, "Manning n", minimum=.009, maximum=.1)
    area = b*h
    radius = area/(b+2*h)
    return 1000*area*radius**(2/3)*math.sqrt(max(0, grade))/roughness


def _hydraulics(zone, tag, q, use, result):
    g = fields(zone["gutter"], "kind width_mm depth_mm freeboard_mm run_mm fall_mm manning_n straight")
    box = choice(g, "kind", ("box", "eaves")) == "box"
    width = number(g["width_mm"], "gutter width", minimum=1)
    depth = number(g["depth_mm"], "gutter depth", minimum=1)
    reserve = number(g["freeboard_mm"], "freeboard", maximum=depth)
    grade = number(g["fall_mm"], "gutter fall", minimum=-1e6)/number(g["run_mm"], "run", minimum=1)
    working = depth-reserve
    capacity = gutter_capacity_l_s(width, working, grade, g["manning_n"])
    straight = flag(g, "straight")
    if box:
        result.minimum("BOX_WIDTH", tag, width, 300 if use == "commercial" else 200,
                       "Review box gutter width for maintenance and design occupancy.")
        result.check("BOX_ALIGNMENT", tag, straight, straight, True, "Run directly to the sump without bends.")
        result.between("GUTTER_GRADE", tag, grade, 1/200, 1/40, "Use a constant box gutter fall of 1:200 to 1:40.")
    else:
        result.minimum("GUTTER_GRADE", tag, grade, 1/500, "Provide at least 1:500 fall on an eaves gutter.")
    result.minimum("FREEBOARD", tag, reserve, 50 if box else 25, "Keep a reserve above the normal water line.")
    result.minimum("GUTTER_FLOW", tag, capacity, q, "Increase the working channel section or split the catchment.")

    pipes = fields(zone["downpipes"], "diameter_mm count")
    n = count(pipes["count"], "downpipe count", minimum=0, maximum=48)
    diameter = number(pipes["diameter_mm"], "internal bore", minimum=1, maximum=1000)
    area = math.pi*(diameter/2000)**2
    orifice = 1000*.62*area*math.sqrt(2*GRAVITY*working/1000)
    vertical = 1000*area*1.5
    single = min(orifice, vertical)
    result.minimum("OUTLET_HEAD", tag, working, diameter/2, "Check sump depth and inlet submergence.")
    result.minimum("DOWNPIPE_FLOW", tag, n*single, q, "Check inlet and vertical capacity at simultaneous runoff.")

    weir = zone["overflow"]
    # No credit for cross-feed beyond other functioning inlets. Provide at
    # least one full tributary share even when those inlets have spare duty.
    blocked = max(q/max(n, 1), q-max(0, n-1)*single) if box or weir is not None else 0.
    spill = 0.
    stage = None
    if box:
        result.check("BOX_OVERFLOW", tag, weir is not None, weir is not None, True,
                     "Provide an independent emergency overflow from every concealed box gutter.")
    if weir is not None:
        fields(weir, "width_mm crest_mm height_mm external")
        b = number(weir["width_mm"], "weir width", minimum=1)/1000
        crest = number(weir["crest_mm"], "crest level")
        opening = length(weir, "height_mm")
        external = flag(weir, "external")
        result.check("SAFE_DISCHARGE", tag, external, external, True,
                     "Discharge visibly outside, independently of the blocked system.")
        result.check("WEIR_LEVEL", tag, crest >= working and crest+opening <= depth,
                     [crest, crest+opening], [working, depth], "Place the clear opening within the freeboard.")
        head = max(0., min(opening, depth-20-crest))/1000
        spill = 1700*b*head**1.5 if external else 0.
        stage = crest+1000*(blocked/(1700*b))**(2/3) if external else None
    if box or weir is not None:
        result.minimum("BLOCKED_OUTLET", tag, spill, blocked,
                       "Size overflow for one clogged outlet while retaining 20 mm to the rim.")
    return dict(gutter_kind=g["kind"], pipe_count=n, pipe_diameter_mm=diameter,
                working_depth_mm=working, grade=grade, gutter_l_s=capacity, orifice_l_s=orifice,
                vertical_l_s=vertical, downpipes_l_s=n*single, blocked_required_l_s=blocked,
                overflow_l_s=spill, blocked_water_level_mm=stage, freeboard_mm=reserve)


def _valley_clearance(rect, line):
    """Minimum segment-to-rectangle distance, also detecting a crossing."""
    x, y, w, h = rect
    a, b, c, d = line
    dx, dy = c-a, d-b
    start, stop = 0., 1.
    for origin, delta, lo, hi in ((a, dx, x, x+w), (b, dy, y, y+h)):
        if delta:
            p, q = sorted(((lo-origin)/delta, (hi-origin)/delta))
            start, stop = max(start, p), min(stop, q)
        elif not lo <= origin <= hi:
            break
    else:
        if start <= stop:
            return 0.
    best = min(math.hypot(max(x-u, u-x-w, 0.), max(y-v, v-y-h, 0.)) for u, v in ((a, b), (c, d)))
    for u in (x, x+w):
        for v in (y, y+h):
            t = min(1., max(0., ((u-a)*dx+(v-b)*dy)/(dx*dx+dy*dy)))
            best = min(best, math.hypot(u-a-t*dx, v-b-t*dy))
    return best


def _array(zone, tag, width, run, result):
    lights, valleys = [], []
    for shape in items(zone["skylights_mm"], "skylight bounds", 16):
        x, y, w, h = [number(v, "skylight coordinate") for v in items(shape, "bounds", 4)]
        if not w or not h or x+w > width or y+h > run:
            raise ValueError("Keep each skylight inside its catchment")
        lights.append([x, y, w, h])
    for shape in items(zone["valleys_mm"], "valleys", 16):
        a, b, c, d = [number(v, "valley coordinate") for v in items(shape, "line", 4)]
        if max(a, c) > width or max(b, d) > run or math.hypot(a-c, b-d) < 1:
            raise ValueError("Trace a nonzero valley segment on the roof")
        valleys.append([a, b, c, d])
    geometry = dict(skylights_mm=lights, valleys_mm=valleys)
    if zone["pv"] is None:
        return dict(**geometry, panels_mm=[], array_kwp=0., load_kg_m2=0., yield_kwh_year=0.,
                    edge_mm=None, valley_mm=None, skylight_mm=None, setback_mm=None)
    pv = fields(zone["pv"], "x_mm y_mm rows columns module_width_mm module_length_mm gap_x_mm gap_y_mm "
                            "tilt_deg module_w module_kg mounting_kg allowance_kg_m2 setback_mm "
                            "skylight_buffer_mm latitude_deg plane_sun_hours_day performance_ratio")
    x, y = (number(pv[k], k, minimum=-1e6) for k in ("x_mm", "y_mm"))
    rows, cols = (count(pv[k], k, maximum=60) for k in ("rows", "columns"))
    if rows*cols > 400:
        raise ValueError("Split arrays above 400 modules into independent roof zones")
    tilt = number(pv["tilt_deg"], "tilt", maximum=85)
    latitude = number(pv["latitude_deg"], "latitude", minimum=-10, maximum=10)
    w = number(pv["module_width_mm"], "module width", minimum=1, maximum=5000)
    h = number(pv["module_length_mm"], "module length", minimum=1, maximum=5000)*math.cos(math.radians(tilt))
    dx, dy = w+number(pv["gap_x_mm"]), h+number(pv["gap_y_mm"])
    panels = [[x+i*dx, y+j*dy, w, h] for j in range(rows) for i in range(cols)]
    edge = min(x, y, width-x-(cols-1)*dx-w, run-y-(rows-1)*dy-h)
    setback = max(600., number(pv["setback_mm"]))
    buffer = max(600., number(pv["skylight_buffer_mm"]))
    valley = min((_valley_clearance(p, line) for line in valleys for p in panels), default=None)
    light = min((math.hypot(max(u-x1-w, x1-u-a, 0.), max(v-y1-h, y1-v-b, 0.))
                 for x1, y1, _, _ in panels for u, v, a, b in lights), default=None)
    result.minimum("PV_PERIMETER", tag, edge, setback, "Maintain eave, ridge and side access around all modules.")
    if valley is not None:
        result.minimum("PV_VALLEY", tag, valley, setback, "Keep modules clear of the drainage valley.")
    if light is not None:
        result.minimum("SKYLIGHT_BUFFER", tag, light, buffer, "Clear the skylight maintenance and shadow buffer.")
    result.minimum("SELF_WASH", tag, tilt, 10, "Review cleaning access and set at least 10° tilt for this screen.")
    mass = length(pv, "module_kg")+number(pv["mounting_kg"])
    load = mass*1e6/(w*h)
    result.check("PV_SURCHARGE", tag, load <= length(pv, "allowance_kg_m2")+1e-9, load, pv["allowance_kg_m2"],
                 "Refer module, rail and ballast loads and local support reactions to the PE.")
    kwp = len(panels)*length(pv, "module_w")/1000
    sun = number(pv["plane_sun_hours_day"], "plane sun hours", minimum=.01, maximum=12)
    pr = number(pv["performance_ratio"], "performance ratio", minimum=.01, maximum=1)
    return dict(**geometry, panels_mm=panels, array_kwp=kwp, load_kg_m2=load,
                yield_kwh_year=kwp*sun*365*pr, latitude_deg=latitude, setback_mm=setback,
                edge_mm=edge, valley_mm=valley, skylight_mm=light)


def _evaluate(spec, result):
    fields(spec, "intensity_mm_h use catchments")
    rain = number(spec["intensity_mm_h"], "rainfall", minimum=1, maximum=1000)
    use = choice(spec, "use", ("residential", "commercial"))
    result.minimum("CLOUDBURST", "storm", rain, 200,
                   "Use at least the 200 mm/h study storm and verify the local design intensity.")
    records = []
    for i, zone in enumerate(items(spec["catchments"], "roof zones", 16)):
        fields(zone, "width_mm run_mm wind_wall_m2 cover pitch_deg abutment flashing_mm "
                     "gutter downpipes overflow pv skylights_mm valleys_mm")
        tag, first = f"R{i+1:02d}", len(result.checks)
        width, run = (number(zone[k], k, minimum=1) for k in ("width_mm", "run_mm"))
        cover = choice(zone, "cover", PITCH_DEG)
        pitch = number(zone["pitch_deg"], "roof pitch", maximum=85)
        result.minimum("ROOF_PITCH", tag, pitch, PITCH_DEG[cover], "Confirm minimum installed pitch for this covering.")
        flashing = number(zone["flashing_mm"], "flashing")
        if flag(zone, "abutment"):
            result.minimum("FLASHING", tag, flashing, 150, "Turn the abutment flashing up at least 150 mm.")
        area = width*run/1e6+.5*number(zone["wind_wall_m2"], "wind wall")
        q = rain*area/3600
        hydraulic = _hydraulics(zone, tag, q, use, result)
        array = _array(zone, tag, width, run, result)
        ok = all(row["passed"] for row in result.checks[first:])
        records.append(dict(id=tag, cover=cover, width_mm=width, run_mm=run, effective_m2=area, runoff_l_s=q,
                            status="PASS" if ok else "HOLD", **hydraulic, **array))
    if not records:
        raise ValueError("Provide at least one measured roof catchment")
    result.metrics.update(catchment_count=len(records), effective_m2=sum(r["effective_m2"] for r in records),
                          runoff_l_s=sum(r["runoff_l_s"] for r in records),
                          minimum_flow_margin_l_s=min(min(r["gutter_l_s"], r["downpipes_l_s"])-r["runoff_l_s"]
                                                      for r in records),
                          module_count=sum(len(r["panels_mm"]) for r in records),
                          array_kwp=sum(r["array_kwp"] for r in records),
                          yield_kwh_year=sum(r["yield_kwh_year"] for r in records),
                          peak_load_kg_m2=max(r["load_kg_m2"] for r in records))
    return dict(catchments=records, intensity_mm_h=rain)


def audit_roof_stormwater_pv(spec: dict) -> dict:
    """Screen each roof independently, retaining outlet and PV geometry."""
    return screen("G52", spec, _evaluate)


def _csv(report):
    rows = [CSV_FIELDS]
    for r in report["catchments"]:
        rows.append([r["id"], r["cover"], *(decimal(r[k]) for k in ("effective_m2", "runoff_l_s", "gutter_l_s",
                     "downpipes_l_s", "blocked_required_l_s", "overflow_l_s")), len(r["panels_mm"]),
                     decimal(r["array_kwp"]), decimal(r["load_kg_m2"]), decimal(r["yield_kwh_year"]),
                     r["status"], report["status"]])
    return csv_text(rows)


def _svg(report):
    doc = Drawing(report, "Stormwater and rooftop PV", 140+len(report["catchments"])*350)
    for i, r in enumerate(report["catchments"]):
        y = 85+350*i
        color = TEAL if r["status"] == "PASS" else RUST
        w, h = r["width_mm"], r["run_mm"]
        k = min(438/w, 256/h)
        left, top = 26+(438-w*k)/2, y+31+(256-h*k)/2
        doc.text(24, y, f'{r["id"]}  ·  {r["cover"].replace("_", " ")}  ·  {r["status"]}', color, size=18)
        doc.box(left, top, w*k, h*k, "#eff3f1")
        margin = r["setback_mm"]
        if margin is not None and min(w, h) > 2*margin:
            doc.box(left+margin*k, top+margin*k, (w-2*margin)*k, (h-2*margin)*k, "none", TEAL,
                    f'class="setback" data-mm="{decimal(margin)}" stroke-dasharray="4 4"')
        for x, v, a, b in r["skylights_mm"]:
            doc.box(left+x*k, top+v*k, a*k, b*k, "#ffedce", RUST, 'class="skylight"')
        for a, b, c, d in r["valleys_mm"]:
            doc.line(left+a*k, top+b*k, left+c*k, top+d*k, BLUE, 3, 'class="valley"')
        for x, v, a, b in r["panels_mm"]:
            x1, y1, x2, y2 = max(0., x), max(0., v), min(w, x+a), min(h, v+b)
            if x2 > x1 and y2 > y1:
                doc.box(left+x1*k, top+y1*k, (x2-x1)*k, (y2-y1)*k, "#c2dce8", BLUE, 'class="module"')
        doc.line(left, top+h*k, left+w*k, top+h*k, BLUE, 4, 'class="gutter"')
        doc.text(26, y+310, f'{decimal(w)} × {decimal(h)} mm   /   {len(r["panels_mm"])} modules', INK)
        doc.text(510, y+228, f'{r["gutter_kind"].capitalize()} gutter   /   '
                 f'{r["pipe_count"]} × Ø{decimal(r["pipe_diameter_mm"])} mm', BLUE)
        doc.text(510, y, f'{decimal(r["effective_m2"])} m²  ·  {decimal(report["intensity_mm_h"])} mm/h', BLUE, size=17)
        peak = max(r[k] for k in ("runoff_l_s", "gutter_l_s", "downpipes_l_s", "overflow_l_s"))
        for j, (key, label) in enumerate((("runoff_l_s", "Runoff"), ("gutter_l_s", "Gutter"),
                                          ("downpipes_l_s", "Outlets"), ("blocked_required_l_s", "One blocked"),
                                          ("overflow_l_s", "Overflow"))):
            dy = y+39+j*42
            doc.text(510, dy, label)
            doc.box(630, dy-13, 210, 14, "#e7efed", "none")
            doc.box(630, dy-13, 210*r[key]/peak, 14, BLUE if j in (0, 3) else color, "none",
                    f'class="{key}" data-l-s="{decimal(r[key])}"')
            doc.text(975, dy, decimal(r[key])+" L/s", anchor="end")
        doc.text(510, y+258, f'{decimal(r["array_kwp"])} kWp  ·  {decimal(r["load_kg_m2"])} kg/m²')
        doc.text(510, y+286, f'Annual proxy   {decimal(r["yield_kwh_year"])} kWh')
        doc.line(24, y+330, 976, y+330, RULE)
    return doc.finish()


def render_roof_stormwater_pv_svg(spec):
    return _svg(measured(audit_roof_stormwater_pv(spec)))


def render_roof_stormwater_pv_csv(spec):
    return _csv(measured(audit_roof_stormwater_pv(spec)))


def compile_roof_stormwater_pv(spec, out_svg=None, *, out_csv=None, out_json=None):
    return issue(audit_roof_stormwater_pv(spec), out_json, (out_svg, _svg), (out_csv, _csv))
