"""G35 screed levels, plugged-trap ponding, waterproofing and tile setting out.

Coordinates are real millimetres. Y increases from the entrance to the shower.
The dry perimeter is Z = 0. Point trap coordinates are local to their zone.
"""

from __future__ import annotations

import math
from itertools import pairwise

from ._craft import Audit, audit, choice, flag, items, length, number


def demo_wet_area_spec():
    return {
        "room": {"width_mm": 2000, "length_mm": 3200, "height_mm": 2900, "shower_length_mm": 1200},
        "dry": {"drain": "point", "x_mm": 1000, "y_mm": 1000, "fall_mm": 12.5},
        "shower": {"drain": "linear", "channel_width_mm": 2000, "drop_mm": 20, "fall_mm": 14},
        "threshold_mm": 25,
        "ponding": {"hours": 24, "level_mm": 12},
        "membrane": {"general_mm": 350, "splash_mm": 1900, "niche_width_mm": 600,
                     "niche_covered_mm": 600, "threshold_width_mm": 850, "threshold_covered_mm": 850},
        "seat": {"height_mm": 455, "folded_mm": 80, "projection_mm": 440, "screen_distance_mm": 1120,
                 "substrate": "masonry", "backing_plate": False, "rated_kg": 160},
        "tile": {"width_mm": 600, "height_mm": 600, "grout_mm": 2, "layout": "center",
                 "wall_openings_m2": 1.785, "waste_pct": 10, "pieces_per_box": 4},
    }


def optimize_tile_grid(span_mm: float, tile_mm: float, grout_mm: float = 2, *, layout="center") -> dict:
    """Maximize the shorter end cut with equal edges and whole interior units."""
    span = number(span_mm, "span_mm", minimum=0.01)
    tile = number(tile_mm, "tile_mm", minimum=1)
    grout = number(grout_mm, "grout_mm", maximum=20)
    if layout not in ("center", "edge"):
        raise ValueError("Tile layout must be center or edge")
    count = math.ceil((span + grout) / (tile + grout))
    if count > 10000:
        raise ValueError("Check the units of a grid with more than 10,000 tiles per course")
    tail = span - (count - 1) * (tile + grout)
    # At the minimum count, equalising the two cuts maximises the smaller
    # one. A further whole interior tile would decrease both cuts.
    best = span if count == 1 else (tail + tile) / 2
    first, last = (best, best) if layout == "center" or count == 1 else (tile, max(0., tail))
    return dict(span_mm=span, count=count, first_mm=first, last_mm=last,
                pitch_mm=tile + grout, min_cut_mm=min(first, last), optimized_cut_mm=best,
                joint_centres_mm=[first + grout / 2 + i * (tile + grout) for i in range(count - 1)])


def _volume(face, level):
    """Clip a single planar triangle at the waterline and integrate depth."""
    polygon = []
    for a, b in pairwise([*face, face[0]]):
        if a[2] <= level:
            polygon.append(a)
        if (a[2] <= level) != (b[2] <= level):
            t = (level - a[2]) / (b[2] - a[2])
            polygon.append([a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), level])
    volume = 0.
    for b, c in pairwise(polygon[1:]):
        a = polygon[0]
        area = abs((b[0]-a[0])*(c[1]-a[1]) - (c[0]-a[0])*(b[1]-a[1])) / 2
        volume += area * (level - (a[2] + b[2] + c[2]) / 3)
    return volume / 1_000_000  # cubic millimetres to litres


def _zone(name, zone, width, origin, depth, drop, water, result):
    kind = choice(zone, "drain", ("point", "linear"))
    fall = number(zone["fall_mm"], "fall_mm", minimum=-1000)
    bottom = -drop - fall
    # The optional measured stations are nested contours. This prevents an
    # average fall from masking a level patch or a local reverse grade.
    profile = [(0., 0.)]
    for station in items(zone.get("stations", []), "stations"):
        f = number(station["at"], "station fraction", maximum=1)
        if not profile[-1][0] < f < 1:
            raise ValueError("Screed station fractions must increase strictly inside (0, 1)")
        profile.append((f, number(station["rise_mm"], "rise_mm", minimum=-1000)))
    profile.append((1., fall))
    result.check("GRATE_LEVEL", name, number(zone.get("grate_offset_mm", 0), "grate offset", minimum=-100) <= 0,
                 zone.get("grate_offset_mm", 0), "<= 0 mm", "Remove any proud grate edge that dams runoff.")
    if kind == "linear":
        if name != "shower":
            raise ValueError("Use a point trap in the entrance zone")
        channel = length(zone, "channel_width_mm")
        result.check("CHANNEL_WIDTH", name, abs(channel - width) <= 1e-8, channel, width,
                     "Run the linear channel across the full shower width.")
        trap = [width / 2, origin + depth, bottom]
        # Each tuple describes one run. Its two low points coincide for a FT.
        facets = [("channel", depth, (0, depth), (width, depth), (0, 0), (width, 0))]
    else:
        x, y = length(zone, "x_mm"), length(zone, "y_mm")
        if not (x < width and y < depth):
            raise ValueError(f"{name} floor trap must be strictly inside its zone")
        trap = [x, origin + y, bottom]
        corners = [(0, 0), (width, 0), (width, depth), (0, depth), (0, 0)]
        facets = [(side, run, (x, y), (x, y), a, b)
                  for side, run, (a, b) in zip(("front", "right", "rear", "left"),
                                              (y, width - x, depth - y, x), pairwise(corners))]

    def at(a, b, f, rise):
        return [a[0] + f * (b[0] - a[0]), origin + a[1] + f * (b[1] - a[1]), bottom + rise]

    triangles, runs = [], []
    for side, span, a, b, c, d in facets:
        for index, ((f, h), (g, k)) in enumerate(pairwise(profile), 1):
            run = span * (g - f)
            slope = (k - h) / run
            # A point trap also has a valley from each perimeter corner.
            valley = (k - h) / ((g - f) * max(math.dist(a, c), math.dist(b, d)))
            if not math.isfinite(slope) or not math.isfinite(valley):
                raise ValueError("Screed stations must have a measurable separation")
            target = f"{name}.{side}.{index}"
            result.minimum("BACKFALL", target, slope, 0, "Reverse the local fall towards the trap.")
            result.minimum("PONDING", target, min(slope, valley), 1 / 120,
                           "No drainage path may be flatter than 1:120.")
            result.check("SLIP_SLOPE", target, slope <= 1 / 45 + 1e-9, slope, "<= 1:45",
                         "Reduce the face slope to at most 1:45.")
            runs.append(dict(side=side, run_mm=run, rise_mm=k-h, slope=slope, valley_slope=valley,
                             on_target=1/100-1e-9 <= slope <= 1/80+1e-9))
            p, q = at(a, c, f, h), at(b, d, f, h)
            r, s = at(a, c, g, k), at(b, d, g, k)
            triangles.append([p, r, s])
            if p != q:
                triangles.append([p, s, q])
    if not all(r["on_target"] for r in runs):
        result.warnings.append(f"{name} has faces outside the preferred 1:80 to 1:100 fall.")
    return dict(drain=kind, trap_mm=trap, runs=runs, triangles_mm=triangles,
                water_l=sum(_volume(t, water) for t in triangles))


def _tiling(spec, room, result: Audit):
    width, dry, shower, height = room
    w, h = length(spec, "width_mm"), length(spec, "height_mm")
    if min(w, h) < 1:
        raise ValueError("Tile module must be at least 1 mm")
    grout = number(spec["grout_mm"], "grout_mm", maximum=20)
    layout = choice(spec, "layout", ("center", "edge"))
    waste = number(spec["waste_pct"], "waste_pct")
    units = spec["pieces_per_box"]
    if type(units) is not int or not 1 <= units <= 1000:
        raise ValueError("pieces_per_box must be a positive integer up to 1000")
    result.between("GROUT", "tile.grout_mm", grout, 1.5, 2, "Set grout between 1.5 and 2 mm.")
    result.between("WASTE", "tile.waste_pct", waste, 10, 12, "Allow 10–12% extra tile.")
    grid = {}
    for key, span, unit in (("width", width, w), ("dry", dry, h), ("shower", shower, h),
                            ("length", dry + shower, w), ("height", height, h)):
        row = optimize_tile_grid(span, unit, grout, layout=layout)
        result.minimum("TILE_SLIVER", "tile." + key, row["min_cut_mm"], 60,
                       "Centre the module or change tile size to leave 60 mm at both ends.")
        grid[key] = row
    floor = width * (dry + shower) / 1e6
    wall = 2 * (width + dry + shower) * height / 1e6 - number(spec["wall_openings_m2"], "wall openings")
    if wall < 0:
        raise ValueError("Wall openings exceed gross wall area")
    purchase = (floor + wall) * (1 + waste / 100)
    tiles = math.ceil(purchase * 1e6 / (w * h) - 1e-10)
    result.metrics.update(floor_m2=floor, walls_m2=wall, net_area_m2=floor + wall, order_area_m2=purchase,
                          min_cut_mm=min(row["min_cut_mm"] for row in grid.values()),
                          tile_count=tiles, boxes=math.ceil(tiles / units))
    return grid


def _evaluate(spec, result: Audit):
    room = spec["room"]
    width, depth, height, wet = (length(room, k) for k in (
        "width_mm", "length_mm", "height_mm", "shower_length_mm"))
    if wet >= depth:
        raise ValueError("The shower must leave a positive entrance zone")
    dry = depth - wet
    step = number(spec["threshold_mm"], "threshold_mm")
    drop = number(spec["shower"]["drop_mm"], "drop_mm", minimum=-100)
    flush = drop == 0 and spec["shower"]["drain"] == "linear"
    result.check("SHOWER_DROP", "shower", flush or 15 <= drop <= 25, drop, "15–25 mm or flush channel",
                 "Recess the shower or provide a flush linear drain.")
    result.minimum("WATER_STOP", "threshold_mm", step, 20, "Provide at least a 20 mm water stop.")
    if 20 <= step < 25:
        result.warnings.append("Confirm the threshold detail where the water stop is below 25 mm.")
    test = spec["ponding"]
    hours = number(test["hours"], "ponding hours")
    water = number(test["level_mm"], "water level", minimum=-1000)
    zones = {
        "dry": _zone("dry", spec["dry"], width, 0, dry, 0, water, result),
        "shower": _zone("shower", spec["shower"], width, dry, wet, drop, water, result),
    }
    elevations = [p[2] for zone in zones.values() for tri in zone["triangles_mm"] for p in tri]
    result.between("TEST_DURATION", "ponding.hours", hours, 24, 48, "Allow 24 to 48 hours for the test.")
    result.check("FLOOD_COVER", "ponding.level_mm", water > max(elevations), water, max(elevations),
                 "The test level must cover all screed high points.")
    result.check("OVERTOP", "ponding.level_mm", water < step, water, step,
                 "Keep a positive freeboard at the door stop.")
    volume = sum(zone["water_l"] for zone in zones.values())
    head = max(0., water - min(elevations))
    result.metrics.update(ponding_l=volume, static_head_mm=head, freeboard_mm=step - water,
                          test_hours=hours, shower_drop_mm=drop)
    membrane = spec["membrane"]
    for name, limit in (("general", 300), ("splash", 1800)):
        upturn = number(membrane[name + "_mm"], name + " upturn")
        result.between("MEMBRANE_" + name.upper(), "membrane." + name, upturn, limit, height,
                       f"Turn the {name} membrane up at least {limit} mm within the wall height.")
    for key in ("threshold", "niche"):
        span = number(membrane[key + "_width_mm"], key + " width")
        if key == "threshold" and not 0 < span <= width:
            raise ValueError("Enter a positive threshold width within the room")
        coverage = number(membrane[key + "_covered_mm"], key + " coverage")
        result.minimum("MEMBRANE_" + key.upper(), "membrane." + key, coverage, span,
                       f"Continue the membrane across the entire {key}.")
    seat = spec["seat"]
    if seat is not None:
        result.between("SEAT_HEIGHT", "seat.height_mm", length(seat, "height_mm"), 430, 480,
                       "Set the seat 430–480 mm above finished floor.")
        folded = length(seat, "folded_mm")
        result.check("SEAT_FOLDED", "seat.folded_mm", folded <= 95, folded, 95,
                     "Keep the folded projection within 95 mm.")
        clear = min(wet, length(seat, "screen_distance_mm")) - length(seat, "projection_mm")
        result.minimum("SEAT_LEGROOM", "seat", clear, 550, "Allow 550 mm beyond the deployed seat.")
        result.metrics["legroom_mm"] = clear
        substrate = choice(seat, "substrate", ("masonry", "concrete", "hollow", "lightweight"))
        backed = flag(seat, "backing_plate")
        result.check("SEAT_BACKING", "seat.substrate", substrate in ("masonry", "concrete") or backed,
                     substrate, "solid or backed", "Verify a solid substrate or a structural backing plate.")
        result.minimum("SEAT_RATING", "seat.rated_kg", number(seat["rated_kg"], "seat rating"), 150,
                       "Verify a 150 kg or higher rating for the complete seat anchorage.")
    grid = _tiling(spec["tile"], (width, dry, wet, height), result)
    checklist = {
        "hours": hours, "test_level_mm": water, "static_head_mm": head,
        "volume_l": volume, "freeboard_mm": step - water,
        "steps": [
            "Confirm cure time, test loading and containment with the responsible installer.",
            "Inspect upturns, niches, penetrations and threshold continuity.",
            "Plug both traps and verify the plugs. Mark the start level and time.",
            "Record the end level and time, evaporation reference and any visible leakage.",
            "Drain under supervision and confirm positive runoff to both traps.",
        ],
        "start_reading_mm": None, "end_reading_mm": None, "observations": "",
    }
    return dict(zones=zones, grid=grid, checklist=checklist)


def audit_wet_area(spec: dict) -> dict:
    """Return G35 checks, screed triangles, quantities and a blank test record."""
    return audit("G35", spec, _evaluate)
