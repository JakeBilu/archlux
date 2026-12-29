"""G44 six-band diffuse-field estimates and partition leakage screening.

Absorption values are editable scenario assumptions. The speech and
composite isolation results are design proxies, not laboratory ratings.
"""

from __future__ import annotations

import math
from itertools import combinations

from ._craft import Audit, audit, choice, flag, items, length, number

BANDS_HZ = (125, 250, 500, 1000, 2000, 4000)
ABSORPTION = {
    "porcelain": (.01, .01, .015, .02, .02, .02),
    "plasterboard": (.26, .14, .07, .05, .04, .07),
    "concrete": (.02, .02, .02, .02, .03, .04),
    "laminated_glass": (.18, .10, .06, .04, .03, .02),
    "timber_parquet": (.12, .08, .07, .06, .06, .07),
    "pet_slats": (.42, .65, .82, .87, .81, .74),
    "velvet_drapery": (.14, .32, .55, .70, .72, .68),
    "upholstered_sofa": (.25, .44, .58, .68, .72, .68),
    "rug": (.03, .10, .24, .38, .48, .54),
    "microperforated_ceiling": (.43, .68, .82, .85, .78, .63),
}
TARGETS = {
    "bedroom": (.40, .65), "living": (.40, .65), "dining": (.40, .65),
    "office": (.45, .60), "boardroom": (.45, .60), "training": (.45, .60),
    "media": (.25, .40), "podcast": (.25, .40),
}
RATINGS = {"drywall": 45, "brick": 50, "glass_10mm": 33, "acoustic_pvb_12_76": 38,
           "solid_door": 35, "acoustic_door": 42}
TREATMENTS = ("velvet_drapery", "rug", "pet_slats")
WALL_PAIRS = (("north", "south"), ("east", "west"))
MODULATION_HZ = (.63, .8, 1, 1.25, 1.6, 2, 2.5, 3.15, 4, 5, 6.3, 8, 10, 12.5)
EPS = 1e-8


def demo_acoustics_spec() -> dict:
    return {
        "room": {"use": "bedroom", "width_mm": 5400, "length_mm": 4600, "height_mm": 3000},
        "method": "eyring", "speech_dba": 65, "background_dba": 35,
        "faces": {"floor": "timber_parquet", "ceiling": "plasterboard",
                  "north": "plasterboard", "south": "concrete", "east": "concrete", "west": "laminated_glass"},
        "patches": [
            {"face": "west", "material": "velvet_drapery", "area_m2": 7},
            {"face": "north", "material": "pet_slats", "area_m2": 11},
            {"face": "floor", "material": "rug", "area_m2": 6},
        ],
        "sofa_m2": 3,
        "treatment_faces": {"velvet_drapery": "west", "rug": "floor", "pet_slats": "north"},
        "partition": {"width_mm": 2200, "height_mm": 2500, "wall": "drywall", "target_stc": 35,
                      "flanking_mm2": 0, "door": {"width_mm": 900, "height_mm": 2100,
                      "material": "acoustic_pvb_12_76", "undercut_mm": 15, "drop_seal": True, "residual_mm": .5}},
    }


def _materials(spec):
    table = dict(ABSORPTION)
    overrides = spec.get("absorption", {})
    if not isinstance(overrides, dict):
        raise ValueError("Provide named six-band absorption coefficients")
    for name, raw in overrides.items():
        if name not in table or len(items(raw, "coefficients", 6)) != 6:
            raise ValueError("Supply six coefficients for each known material")
        table[name] = tuple(number(v, "absorption coefficient", maximum=1) for v in raw)
    return table


def _surfaces(spec, table):
    r = spec["room"]
    w, d, h = [number(r[k], k, minimum=1)/1000 for k in ("width_mm", "length_mm", "height_mm")]
    areas = {"floor": w*d, "ceiling": w*d, "north": w*h, "south": w*h, "east": d*h, "west": d*h}
    if set(spec["faces"]) != set(areas):
        raise ValueError("Measure all six room boundaries exactly once")
    base = {name: choice(spec["faces"], name, table) for name in areas}
    remaining, applied = dict(areas), {name: [] for name in areas}
    for row in items(spec["patches"], "surface treatments"):
        face, material = choice(row, "face", areas), choice(row, "material", table)
        area = number(row["area_m2"], "treatment area")
        remaining[face] -= area
        if remaining[face] < -EPS:
            raise ValueError("Finish patches exceed the available face area")
        applied[face].append((material, area))
    absorption = {}
    for face in areas:
        parts = [(base[face], max(0., remaining[face])), *applied[face]]
        absorption[face] = [sum(table[k][i]*a for k, a in parts) for i in range(6)]
    return w*d*h, areas, base, remaining, absorption


def _times(volume, area, boundary, furniture):
    def decay(effective):
        if effective <= 0:
            return None
        seconds = .161*volume/effective
        return seconds if math.isfinite(seconds) else None

    sabine = decay(boundary+furniture)
    if boundary >= area:
        return sabine, 0.
    eyring_den = -area*math.log1p(-boundary/area)+furniture
    return sabine, decay(eyring_den)


def _required(volume, area, furniture, seconds, method):
    """Invert the chosen RT model to obtain the boundary absorption target."""
    effective = .161*volume/seconds-furniture
    if method == "sabine":
        return effective
    if effective < 0:
        return effective  # Already too much furniture to reach this time.
    return -area*math.expm1(-effective/area)


def speech_proxy(times, snr_db):
    """Unweighted modulation transfer across 500–4000 Hz for comparisons."""
    noise_factor = 1/(1+10**(-snr_db/10))
    indices = []
    for rt in times[2:]:
        for f in MODULATION_HZ:
            mtf = 0 if rt is None else noise_factor/math.hypot(1, 2*math.pi*f*rt/13.8)
            level = 10*math.log10(max(1e-12, mtf)/max(1e-12, 1-mtf))
            indices.append(max(0., min(1., (level+15)/30)))
    return sum(indices)/len(indices)


def _dot(a, b):
    return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]


def _cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def _minimum_mix(constraints):
    """Minimise total added area at the vertices of a bounded 3-D polytope."""
    if all(b >= -EPS for _, b in constraints):
        return [0., 0., 0.]
    best = None
    for (a, d), (b, e), (c, f) in combinations(constraints, 3):
        bc = _cross(b, c)
        det = _dot(a, bc)
        if abs(det) < 1e-12:
            continue
        ca, ab = _cross(c, a), _cross(a, b)
        x = [(d*bc[i]+e*ca[i]+f*ab[i])/det for i in range(3)]
        if min(x) < -EPS or (best is not None and sum(x) >= sum(best)-EPS):
            continue
        if all(_dot(k, x) <= limit+EPS for k, limit in constraints):
            best = [max(0., v) for v in x]
    return best


def _prescriptions(spec, table, faces, remaining, bands):
    selected = spec["treatment_faces"]
    deltas, capacity, routes = [], [], {}
    for j, name in enumerate(TREATMENTS):
        face = choice(selected, name, faces)
        if face == "ceiling" or (name == "rug") != (face == "floor"):
            raise ValueError("Fit rugs to the floor and curtains and slats to walls")
        routes.setdefault(face, []).append(j)
        deltas.append([table[name][i]-table[faces[face]][i] for i in range(6)])
        capacity.append(max(0., remaining[face]))
    # Each inequality is coefficients dot added areas <= available absorption.
    rules = []
    for i, band in enumerate(bands):
        delta = tuple(d[i] for d in deltas)
        rules.extend([(tuple(-v for v in delta), band["boundary_m2"]-band["min_absorption_m2"]),
                      (delta, band["max_absorption_m2"]-band["boundary_m2"])])
    for face, ids in routes.items():
        rules.append((tuple(int(i in ids) for i in range(3)), max(0., remaining[face])))
    options = {}
    for i, name in enumerate(TREATMENTS):
        rules.append((tuple(-int(j == i) for j in range(3)), 0.))
        lo, hi, possible = 0., capacity[i], True
        for vec, limit in rules:
            if abs(vec[i]) < 1e-12:
                possible &= limit >= -EPS
            elif vec[i] < 0:
                lo = max(lo, limit/vec[i])
            else:
                hi = min(hi, limit/vec[i])
        options[name] = dict(face=selected[name], available_m2=capacity[i],
                             required_m2=lo if possible and lo <= hi+EPS else None)
    mix = _minimum_mix(rules)
    combined = None
    if mix is not None:
        combined = dict(areas_m2=dict(zip(TREATMENTS, mix)), total_m2=sum(mix))
    return dict(individual=options, combined=combined)


def composite_partition(partition: dict) -> dict:
    """Area-weighted transmitted power with open leakage counted only once."""
    width, height = length(partition, "width_mm"), length(partition, "height_mm")
    gross = width*height
    wall = choice(partition, "wall", RATINGS)
    rating = number(partition.get("wall_stc", RATINGS[wall]), "wall STC", maximum=100)
    door = partition["door"]
    leaf_area = open_area = leaf_rating = 0.
    if door is not None:
        w, h = length(door, "width_mm"), length(door, "height_mm")
        gap = number(door["undercut_mm"], "door undercut")
        if w > width or h > height or gap >= h:
            raise ValueError("Fit the whole door opening and gap within the partition")
        sealed = flag(door, "drop_seal")
        residual = number(door["residual_mm"], "remaining gap", maximum=gap) if sealed else gap
        leaf = choice(door, "material", RATINGS)
        leaf_rating = number(door.get("door_stc", RATINGS[leaf]), "door STC", maximum=100)
        leaf_area, open_area = w*h, w*residual
    flank = number(partition["flanking_mm2"], "equivalent bypass area", maximum=gross)
    if leaf_area+flank > gross or gross <= 0:
        raise ValueError("Flanking openings must fit the remaining wall")
    transmitted = ((gross-leaf_area-flank)*10**(-rating/10)
                   + (leaf_area-open_area)*10**(-leaf_rating/10) + open_area+flank)
    est = -10*math.log10(transmitted/gross)
    return dict(composite_stc=est, wall_stc=rating, partition_loss_db=rating-est,
                open_leak_mm2=open_area+flank, undercut_leak_mm2=open_area)


def _evaluate(spec, result: Audit):
    method = choice(spec, "method", ("sabine", "eyring"))
    use = choice(spec["room"], "use", TARGETS)
    low, high = TARGETS[use]
    table = _materials(spec)
    volume, areas, base, remaining, energy = _surfaces(spec, table)
    surface = sum(areas.values())
    sofa = number(spec["sofa_m2"], "exposed upholstery")
    bands, times = [], []
    for i, hz in enumerate(BANDS_HZ):
        boundary = sum(row[i] for row in energy.values())
        furniture = sofa*table["upholstered_sofa"][i]
        sabine, eyring = _times(volume, surface, boundary, furniture)
        rt = sabine if method == "sabine" else eyring
        times.append(rt)
        result.check("RT60_BAND", f"{hz} Hz", rt is not None and low-EPS <= rt <= high+EPS,
                     rt, [low, high], "Bring the selected octave-band decay time within the room target.")
        bands.append(dict(hz=hz, boundary_m2=boundary, furniture_m2=furniture,
                          mean_alpha=boundary/surface, sabine_s=sabine, eyring_s=eyring,
                          min_absorption_m2=_required(volume, surface, furniture, high, method),
                          max_absorption_m2=_required(volume, surface, furniture, low, method)))
    flutter = []
    for a, b in WALL_PAIRS:
        mid = [sum(energy[face][2:5])/(3*areas[face]) for face in (a, b)]
        risk = max(mid) < .15-EPS
        result.check("FLUTTER_PAIR", a+" / "+b, not risk, mid, "at least one face ≥ 0.15",
                     "Break the hard parallel reflection path with a treated wall.")
        if risk:
            flutter.append([a, b])
    speech = number(spec["speech_dba"], "speech dBA", maximum=130)
    background = number(spec["background_dba"], "background dBA", maximum=130)
    proxy = speech_proxy(times, speech-background)
    if use in ("office", "training", "boardroom"):
        result.minimum("SPEECH_PROXY", "room", proxy, .60,
                       "Reduce reverberation or background noise and test speech intelligibility.")
    result.metrics.update(volume_m3=volume, boundary_m2=surface, target_low_s=low, target_high_s=high,
                          rt60_min_s=min((t for t in times if t is not None), default=None),
                          rt60_max_s=None if None in times else max(times), sti_proxy=proxy,
                          flutter_count=len(flutter))
    partition = spec["partition"]
    if partition is not None:
        info = composite_partition(partition)
        target = number(partition["target_stc"], "privacy target", maximum=100)
        result.minimum("PARTITION_PRIVACY", "partition", info["composite_stc"], target,
                       "Check the door, drop seal and bypass openings against the privacy target.")
        result.metrics.update(info)
    treatment = _prescriptions(spec, table, base, remaining, bands)
    mix = treatment["combined"]
    result.metrics["treatment_m2"] = None if mix is None else mix["total_m2"]
    if mix is None:
        result.warnings.append("No combination on the selected faces meets all six bands. Review the base finishes.")
    return dict(method=method, bands=bands, flutter_pairs=flutter, treatment=treatment)


def audit_acoustics(spec: dict) -> dict:
    """G44 Sabine, Eyring, flutter, treatment and partition leakage report."""
    return audit("G44", spec, _evaluate)
