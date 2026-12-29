"""G40 measured stair sections, guarded edges and exterior screen members.

All lengths are in millimetres. X is developed travel from the first nosing,
Z is measured from the lower floor. Project checks and the Malaysian model
by-law comparison are reported separately. Neither is a structural approval.
"""

from __future__ import annotations

from itertools import pairwise

from ._craft import Audit, audit, choice, flag, items, length, number

ALUMINIUM_E_MPA = 69_000.
LAMINATES_MM = (10.76, 12.76, 13.52, 17.52)


def demo_facade_stair_spec() -> dict:
    return {
        "stair": {
            "flights": [{"risers_mm": [170]*12, "goings_mm": [280]*11, "landing_mm": 1800}],
            "handrail_mm": 900, "ceiling_mm": 4650,
            "soffits": [
                {"kind": "slab", "start_mm": 0, "end_mm": 1300, "z_start_mm": 3200, "z_end_mm": 3200},
                {"kind": "beam", "start_mm": 1300, "end_mm": 1540, "z_start_mm": 3300, "z_end_mm": 3300},
            ],
        },
        "barrier": {
            "location": "balcony", "fall_mm": 3100, "height_mm": 1100, "gaps_mm": [75, 85, 40],
            "glass": "tempered_laminated", "interlayer": "SGP", "thickness_mm": 13.52,
        },
        "door": {
            "profile": "heavy_exterior", "exposed": True, "laminated": True,
            "span_mm": 2600, "tributary_width_mm": 1200, "pressure_kpa": 1, "ix_mm4": 1450000,
            "weather_sealed": True, "rebated_sill": True, "weep_open": True,
            "water_bar_mm": 45, "drain_invert_mm": 10, "required_head_mm": 25,
        },
    }


def _pitch(stair, result):
    flights = items(stair["flights"], "flights", 20)
    if not flights:
        raise ValueError("Measure at least one stair flight")
    rises, goings, strides, segments, nosings, landings = [], [], [], [], [], []
    x = z = 0.
    for index, flight in enumerate(flights):
        target = f"stair.flights[{index}]"
        r = [number(v, "rise", minimum=.01) for v in items(flight["risers_mm"], "risers")]
        g = [number(v, "going", minimum=.01) for v in items(flight["goings_mm"], "goings")]
        if len(r) < 2 or len(g) != len(r)-1:
            raise ValueError("A flight needs at least two risers and one fewer going than risers")
        landing = number(flight["landing_mm"], "landing depth")
        if not landing and index < len(flights)-1:
            raise ValueError("Separate flights with a measured landing")
        rises.extend(r)
        goings.extend(g)
        result.check("FLIGHT_RISERS", target, len(r) <= 16, len(r), 16,
                     "Divide the flight at a landing within 16 risers.")
        points = []
        for i, rise in enumerate(r):
            if i:
                x += g[i-1]
                strides.extend([2*r[i-1] + g[i-1], 2*rise + g[i-1]])
            z += rise
            points.append([x, z])
        nosings.append(points)
        segments.extend(pairwise(points))
        if landing:
            segments.append(([x, z], [x + landing, z]))
            x += landing
        landings.append({"depth_mm": landing, "flight_rise_mm": sum(r), "end_mm": [x, z]})

    result.check("RISER", "stair", max(rises) <= 180, max(rises), 180,
                 "Keep every riser at or below 180 mm.")
    result.minimum("GOING", "stair", min(goings), 255, "Keep the project going at least 255 mm.")
    result.check("STRIDE", "stair", min(strides) >= 550 and max(strides) <= 700,
                 [min(strides), max(strides)], [550, 700], "Keep twice the rise plus going within 550–700 mm.")
    for values, code in ((rises, "RISE_SPREAD"), (goings, "GOING_SPREAD")):
        result.check(code, "stair", max(values)-min(values) <= 3+1e-9, max(values)-min(values), 3,
                     "Limit the full spread of step dimensions to 3 mm.")
    rail = number(stair["handrail_mm"], "handrail")
    result.between("HANDRAIL", "stair", rail, 900, 1000,
                   "Set the project handrail within 900–1,000 mm above the nosing.")
    # The requested project schedule differs from the 2021 model amendments.
    # Record the comparison without treating an unknown state as a jurisdiction.
    review = {
        "going_275": min(goings) >= 275,
        "nosing_rail_825_900": 825 <= rail <= 900,
        "uniform_steps": max(rises) == min(rises) and max(goings) == min(goings),
        "residential_landings": all(v["flight_rise_mm"] <= 4250 and v["depth_mm"] >= 1800 for v in landings),
    }
    if not all(review.values()):
        result.warnings.append("Review UBBL model by-laws 106–108 and the applicable state gazette. "
                               "The model uses a 275 mm going and 825–900 mm at stair nosings.")
    result.metrics.update(max_riser_mm=max(rises), min_going_mm=min(goings),
                          min_stride_mm=min(strides), max_stride_mm=max(strides),
                          rise_spread_mm=max(rises)-min(rises), going_spread_mm=max(goings)-min(goings),
                          total_rise_mm=z, developed_run_mm=x)
    return segments, nosings, landings, review


def _headroom(stair, segments, result):
    """Extrema of the difference of two affine lines are at overlap endpoints."""
    ceiling = length(stair, "ceiling_mm")
    extent = segments[-1][1][0]
    surfaces = [("ceiling", 0., extent, ceiling, ceiling)]
    for s in items(stair["soffits"], "soffits"):
        kind = choice(s, "kind", ("slab", "beam"))
        a, b = number(s["start_mm"], "soffit start"), length(s, "end_mm")
        if a >= b or a > extent:
            raise ValueError("Each soffit must have positive width and overlap the developed stair")
        surfaces.append((kind, a, b, length(s, "z_start_mm"), length(s, "z_end_mm")))
    minima = []
    for i, (kind, a, b, za, zb) in enumerate(surfaces):
        best = None
        for (u, zu), (v, zv) in segments:
            left, right = max(a, u), min(b, v)
            if right < left:
                continue
            for x in (left, right):
                floor = zu + (zv-zu)*(x-u)/(v-u)
                top = za + (zb-za)*(x-a)/(b-a)
                if best is None or top-floor < best["clear_mm"]:
                    best = dict(kind=kind, x_mm=x, pitch_z_mm=floor, soffit_z_mm=top, clear_mm=top-floor)
        if best is None:
            raise ValueError("Soffit outside the measured stair")
        minima.append(best)
        result.minimum("HEADROOM", "ceiling" if not i else f"stair.soffits[{i-1}]", best["clear_mm"], 2000,
                       "Keep at least 2,000 mm vertically clear throughout the pitch and landings.")
    worst = min(minima, key=lambda v: v["clear_mm"])
    clear = worst["clear_mm"]
    if clear < 2150:
        result.warnings.append("The smallest headroom is below the 2,150 mm comfort target.")
    result.metrics.update(headroom_mm=clear, headroom_x_mm=worst["x_mm"], comfort_margin_mm=clear-2150)
    return minima


def _barrier(b, result):
    location = choice(b, "location", ("balcony", "void"))
    fall = number(b["fall_mm"], "fall height")
    gaps = [number(v, "clear gap") for v in items(b["gaps_mm"], "clear gaps")]
    if not gaps:
        raise ValueError("Enter all clear openings, including edge gaps")
    height = number(b["height_mm"], "barrier height")
    required = 1100 if location == "balcony" else 1000
    result.minimum("BARRIER_HEIGHT", "barrier", height, required, f"Maintain a {required} mm barrier.")
    result.check("SPHERE_GAP", "barrier", max(gaps) <= 100, max(gaps), 100,
                 "Limit the largest opening including ends and the bottom gap to 100 mm.")
    glass = choice(b, "glass", ("tempered_laminated", "monolithic_toughened", "annealed_laminated", "annealed"))
    layer = choice(b, "interlayer", ("PVB", "SGP", "none"))
    t = length(b, "thickness_mm")
    if fall >= 600:
        result.check("LAMINATED_GUARD", "barrier", glass == "tempered_laminated" and layer in ("PVB", "SGP"),
                     [glass, layer], "tempered laminated with PVB or SGP",
                     "Use a tempered laminated assembly with a retained interlayer for this drop.")
        if t not in LAMINATES_MM:
            result.warnings.append("Confirm the non-standard glass build-up with the barrier engineer.")
    result.metrics.update(largest_gap_mm=max(gaps), required_barrier_mm=required, glass_thickness_mm=t)


def mullion_deflection(span_mm, tributary_width_mm, pressure_kpa, ix_mm4, *, laminated=True):
    """Simply supported uniform load, strong axis. 1 kPa = .001 N/mm²."""
    span = number(span_mm, "span", minimum=.01)
    width = number(tributary_width_mm, "tributary width", minimum=.01)
    pressure = number(pressure_kpa, "design pressure")
    ix = number(ix_mm4, "Ix in mm4", minimum=.01, maximum=1e12)
    if type(laminated) is not bool:
        raise ValueError("laminated must be a boolean")
    q = pressure * width / 1000
    limit = span / (240 if laminated else 175)
    coefficient = 5 * q * span**4 / (384 * ALUMINIUM_E_MPA)
    return dict(line_load_n_per_mm=q, deflection_mm=coefficient/ix, allowable_mm=limit,
                required_ix_mm4=coefficient/limit, deflection_margin_mm=limit-coefficient/ix)


def _door(d, result):
    profile = choice(d, "profile", ("heavy_exterior", "ultra-slim interior partition", "interior_partition"))
    exposed = flag(d, "exposed")
    beam = mullion_deflection(d["span_mm"], d["tributary_width_mm"], d["pressure_kpa"], d["ix_mm4"],
                              laminated=flag(d, "laminated"))
    seal, rebate, weep = (flag(d, k) for k in ("weather_sealed", "rebated_sill", "weep_open"))
    head = number(d["water_bar_mm"], "water bar") - number(d["drain_invert_mm"], "drain invert")
    required = length(d, "required_head_mm")
    if exposed:
        result.check("EXTERIOR_PROFILE", "door.profile", profile == "heavy_exterior", profile, "heavy_exterior",
                     "Specify an exposed-weather sliding system. Interior partitions are unsuitable.")
        result.between("WIND_PRESSURE", "door.pressure_kpa", d["pressure_kpa"], .75, 1.20,
                       "Review the design pressure against the project range and site wind design.")
        result.check("MULLION_DEFLECTION", "door.ix_mm4", beam["deflection_margin_mm"] >= -1e-9,
                     beam["deflection_mm"], beam["allowable_mm"], "Increase mullion Ix or reduce the span or tributary width.")
        result.check("WEATHER_SEAL", "door", seal and rebate, [seal, rebate], [True, True],
                     "Provide weather seals and a rebated sill for exterior exposure.")
        result.check("SILL_DRAIN", "door.weep_open", weep, weep, True,
                     "Keep the designed drainage path open to the exterior.")
        result.minimum("WATER_BAR_HEAD", "door", head, required,
                       "Maintain the specified head from the drain invert to the water bar.")
    result.metrics.update(beam, water_head_mm=head)


def _evaluate(spec, result: Audit):
    stair = spec["stair"]
    segments, nosings, landings, review = _pitch(stair, result)
    minima = _headroom(stair, segments, result)
    _barrier(spec["barrier"], result)
    _door(spec["door"], result)
    return dict(nosings_mm=nosings, landings=landings, headroom=minima, model_review=review)


def audit_facade_stair(spec: dict) -> dict:
    """G40 project screen with optional review warnings for model by-law differences."""
    return audit("G40", spec, _evaluate)
