"""G47 distribution-board screening with explicit current and protection assumptions.

The schedule is for coordination. The competent designer must confirm the
supply, actual installation method, fault levels, earthing, disconnection,
harmonics, grouping and manufacturer data before specifying equipment.
"""

from __future__ import annotations

import csv
import io
import json
import math
from functools import lru_cache
from html import escape
from pathlib import Path

from ._craft import Audit, audit, choice, flag, items, number

SUPPLIES = {"single_63": (1, 63), "single_100": (1, 100), "tpn_60": (3, 60), "tpn_100": (3, 100)}
ENCLOSURES = (18, 24, 36, 54, 72)
AREAS = (1.5, 2.5, 4, 6, 10, 16, 25)
# B2 multicore copper in air at 30 °C, keyed by circuit phases. A 1P
# branch loads two conductors. The balanced 3P model loads three.
AMPACITY = {
    "pvc": {1: (16.5, 23, 30, 38, 52, 69, 90), 3: (15, 20, 27, 34, 46, 62, 80)},
    "xlpe": {1: (22, 30, 40, 51, 69, 91, 119), 3: (19.5, 26, 35, 44, 60, 80, 105)},
}
TEMPERATURES = (25, 30, 35, 40, 45, 50, 55, 60)
CORRECTION = {"pvc": (1.06, 1., .94, .87, .79, .71, .61, .50),
              "xlpe": (1.04, 1., .96, .91, .87, .82, .76, .71)}
EV = {"ev_7": (1, 7000, 32), "ev_11": (3, 11000, 16), "ev_22": (3, 22000, 32)}
SERVICES = ("lighting", "sockets", "power", "cooking", "instant_heater", "storage_heater",
            "cooling", "pump", "submain", *EV)
BREAKERS = (6, 10, 13, 16, 20, 25, 32, 40, 50, 63, 80, 100)
ZONES = ("general", "splash_socket", "wet", "bath", "pool")
RCD_CLASSES = ("A", "B", "AC", "none")


def demo_electrical_db_spec(supply="tpn_60") -> dict:
    """Synthetic RCBO schedule. A single-phase example has a smaller load mix."""
    phases, _ = SUPPLIES[supply]
    poles = phases+1

    def branch(kind, watts, breaker, size, run, zone="general", insulation="pvc"):
        n = EV[kind][0] if kind in EV else 1
        return dict(kind=kind, watts=watts, phases=n, phase=0, power_factor=1,
                    breaker_a=breaker, area_mm2=size, length_m=run, insulation=insulation,
                    installation="conduit", group_factor=1, zone=zone, rccb=None,
                    rcd_type="A", rcd_ma=10 if zone in ("wet", "bath", "pool") else 30,
                    dedicated=True, dc_detection_ma=6 if kind in EV else 0)

    circuits = [
        branch("lighting", 460, 6, 1.5, 23), branch("lighting", 690, 10, 1.5, 25),
        branch("sockets", 1380, 16, 2.5, 22), branch("sockets", 1150, 16, 2.5, 16),
        branch("sockets", 1840, 16, 2.5, 24, "splash_socket"), branch("power", 1610, 16, 2.5, 17),
        branch("cooling", 1610, 16, 2.5, 18), branch("cooling", 1840, 16, 2.5, 20),
        branch("cooling", 1380, 16, 2.5, 19), branch("pump", 690, 10, 2.5, 22, "wet"),
        branch("cooking", 3450, 20, 4, 16), branch("instant_heater", 3450, 20, 4, 18, "bath"),
        branch("storage_heater", 2300, 16, 2.5, 11, "bath"), branch("lighting", 460, 6, 1.5, 27),
        branch("ev_11", 11000, 16, 6, 31, "general", "xlpe"),
    ]
    if phases == 1:
        circuits = circuits[:3]+[branch("ev_7", 7000, 32, 10, 20)]
    return {
        "supply": supply, "use": "residential", "ambient_c": 35, "enclosure_ways": 54 if phases == 3 else 18,
        "isolator_a": 100, "isolator_poles": poles, "busbar_a": 125, "spd_type": 2, "spd_poles": poles,
        "max_imbalance_pct": 12, "upstream_drop_pct": .5, "rccbs": [], "circuits": circuits,
    }


def _integer(obj, field, choices):
    n = obj[field]
    if type(n) is not int or n not in choices:
        raise ValueError(f"Select a supported {field}")
    return n


def derating_factor(insulation, ambient_c):
    """Use the next warmer tabulated ambient when between design temperatures."""
    t = number(ambient_c, "ambient temperature", minimum=25, maximum=60)
    if insulation not in CORRECTION:
        raise ValueError("Select pvc or xlpe")
    return CORRECTION[insulation][next(i for i, v in enumerate(TEMPERATURES) if v >= t)]


def voltage_drop_pct(current_a, length_m, area_mm2, *, phases=1, power_factor=1.) -> float:
    """One-way run with 23.7 Ω mm²/km resistance and 0.08 Ω/km reactance."""
    if type(phases) is not int or phases not in (1, 3):
        raise ValueError("Use a one- or three-phase circuit")
    current = number(current_a, "load current")
    distance = number(length_m, "one-way run", maximum=5000)
    size = number(area_mm2, "copper area", minimum=1.5, maximum=25)
    if size not in AREAS:
        raise ValueError("Select a known copper section")
    pf = number(power_factor, "power factor", minimum=.1, maximum=1)
    factor, voltage = (2, 230) if phases == 1 else (math.sqrt(3), 400)
    impedance = 23.7*pf/size+.08*math.sqrt(1-pf*pf)
    return 100*factor*current*distance*impedance/1000/voltage


def _diversify(rows, ids, use):
    """Per-phase demand in amps, including every multiphase circuit on each pole."""
    if use == "commercial":
        # No household allowance. A designer can declare a justified
        # utilisation factor for non-continuous loads.
        return {i: rows[i]["ib_a"]*rows[i]["utilisation"] for i in ids}
    values = {}
    sizes = {}
    for i in ids:
        entry = rows[i]
        values[i] = entry["ib_a"]
        sizes.setdefault(entry["kind"], []).append(i)
    for kind, members in sizes.items():
        if kind == "lighting":
            for i in members:
                values[i] *= .66
        elif kind in ("power", "cooking"):
            total = sum(values[i]-5*rows[i]["control_socket"] for i in members)
            demand = min(total, 10)+max(0., total-10)*(.5 if kind == "power" else .3)
            for i in members:
                socket = 5*rows[i]["control_socket"]
                values[i] = (values[i]-socket)*demand/total+socket
        elif kind in ("sockets", "instant_heater"):
            keep, discount = (1, .40) if kind == "sockets" else (2, .25)
            ranked = sorted(members, key=lambda i: (-values[i], i))
            for i in ranked[keep:]:
                values[i] *= discount
    return values


def _balance(rows, phases, use, main, busbar, threshold):
    """Largest first followed by improving one-move and two-way exchanges."""
    fixed = [[] for _ in range(phases)]
    free = []
    for i, row in enumerate(rows):
        if row["phases"] == 3:
            for group in fixed:
                group.append(i)
        elif row["lock"]:
            fixed[row["lock"]-1].append(i)
        else:
            free.append(i)

    @lru_cache(maxsize=8192)
    def loads(group):
        value = _diversify(rows, group, use)
        return sum(value.values()), sum(rows[i]["ib_a"] for i in group)

    groups = [list(g) for g in fixed]
    for i in sorted(free, key=lambda i: (-rows[i]["ib_a"], i)):
        k = min(range(phases), key=lambda j: (*loads(tuple(sorted(groups[j]))), j))
        groups[k].append(i)

    def score(currents):
        md, full = zip(*currents)
        high, low = max(md), min(md)
        imbalance = 100*(high-low)*phases/sum(md)
        key = (max(0., high-main)+max(0., max(full)-busbar), max(0., imbalance-threshold),
               high, imbalance, max(full)-min(full))
        return tuple(math.floor(v*1e6+.5) for v in key)

    best = score([loads(tuple(sorted(g))) for g in groups])
    if phases > 1:
        for _ in range(min(len(free), 12)):
            replacement = None
            phase = {i: p for p, group in enumerate(groups) for i in group}
            currents = [loads(tuple(sorted(g))) for g in groups]
            for j, i in enumerate(free):
                a = phase[i]
                without = groups[a].copy()
                without.remove(i)
                options = [(p, None) for p in range(phases)]+[(phase[k], k) for k in free[j+1:]]
                for b, k in options:
                    if a == b:
                        continue
                    # Only two phases change. Keep the original trial order,
                    # including all exchanges and deterministic tie breaks.
                    left = without if k is None else without+[k]
                    right = groups[b]+[i]
                    if k is not None:
                        right.remove(k)
                    trial = currents.copy()
                    trial[a] = loads(tuple(sorted(left)))
                    trial[b] = loads(tuple(sorted(right)))
                    rank = score(trial)
                    if rank < best:
                        best, replacement = rank, groups.copy()
                        replacement[a], replacement[b] = left, right
            if replacement is None:
                break
            groups = replacement
    return [sorted(group) for group in groups]


def _pack(devices, ways):
    per_rail = 12 if ways == 24 else 18
    cursor, spans = 0, []
    for name, size in devices:
        remaining = per_rail-cursor % per_rail
        if remaining < size:
            cursor += remaining
        spans.append(dict(device=name, poles=size, rail=cursor//per_rail+1, first=cursor+1, last=cursor+size))
        cursor += size
    return spans, cursor


def _protection(device):
    return choice(device, "rcd_type", RCD_CLASSES), number(device["rcd_ma"], "trip current", maximum=1000)


def _circuit(c, i, supply_phases, buses, temperature, upstream, members, result):
    uid = f"C{i+1:02d}"
    kind = choice(c, "kind", SERVICES)
    zone = choice(c, "zone", ZONES)
    n = _integer(c, "phases", (1, 3))
    phase = _integer(c, "phase", range(4))
    if (n == 3 and phase) or phase > supply_phases:
        raise ValueError("Lock only single-pole loads to an available phase")
    result.check("SUPPLY_PHASES", uid, n <= supply_phases, n, supply_phases,
                 "Supply three-phase loads from a three-phase connection.")
    pf = number(c["power_factor"], "power factor", minimum=.1, maximum=1)
    watts = number(c["watts"], "real power", minimum=1)
    ib = watts/(230 if n == 1 else math.sqrt(3)*400)/pf
    rated = number(c.get("rated_a", 0), "nameplate current", maximum=1000)
    ib = max(ib, rated)
    breaker = _integer(c, "breaker_a", BREAKERS)
    group = c["rccb"]
    if group is not None and (type(group) is not int or not 0 <= group < len(buses)):
        raise ValueError("Select an existing split-bus RCCB or a dedicated RCBO")
    kind_rcd, ma = _protection(c if group is None else buses[group])
    threshold = 10 if zone in ("bath", "pool", "wet") else 30
    result.check("RESIDUAL_CURRENT", uid, kind_rcd != "none" and 0 < ma <= threshold, ma, threshold,
                 "Provide the required residual protection for the location.")
    if kind in EV:
        poles, power, current = EV[kind]
        ib = max(ib, current)
        result.check("EV_RATING", uid, poles == n and watts == power, [n, watts], [poles, power],
                     "Match the EV power and pole count to the selected charge point.")
        detector = number(c.get("dc_detection_ma", 0), "DC detection", maximum=1000)
        result.check("EV_DC_PROTECTION", uid, kind_rcd == "B" or (kind_rcd == "A" and 0 < detector <= 6),
                     [kind_rcd, detector], "B or A with ≤6 mA RDC-DD",
                     "Use Type B or Type A with verified built-in 6 mA DC detection.")
        result.check("EV_DEDICATED", uid, flag(c, "dedicated") and (group is None or members[group] == 1),
                     group, "individual RCBO or dedicated RCCB",
                     "Give each charge point a dedicated circuit and individual residual protection.")
    control = flag(c, "control_socket") if kind == "cooking" and "control_socket" in c else False
    if control:
        ib += 5
    utilisation = number(c.get("utilisation", 1), "utilisation factor", minimum=.1, maximum=1)
    if utilisation != 1 and (kind not in ("sockets", "power", "cooking") or control):
        raise ValueError("Only intermittent commercial power loads allow a declared reduction")
    area = number(c["area_mm2"], "cable size")
    if area not in AREAS:
        raise ValueError("Select a supported copper section")
    installation = choice(c, "installation", ("conduit", "trunking"))
    insulation = choice(c, "insulation", AMPACITY)
    run = number(c["length_m"], "one-way length", minimum=.01, maximum=5000)
    group_factor = number(c["group_factor"], "grouping factor", minimum=.1, maximum=1)
    factor = derating_factor(insulation, temperature)
    limit = 3 if kind == "lighting" else 5

    def evaluate(size):
        iz = AMPACITY[insulation][n][AREAS.index(size)]*factor*group_factor
        drop = voltage_drop_pct(ib, run, size, phases=n, power_factor=pf)+upstream
        return iz, drop

    iz, drop = evaluate(area)
    recommendation = next((size for size in AREAS if (pair := evaluate(size))[0] >= breaker-1e-9
                           and pair[1] <= limit+1e-9), None) if ib <= breaker+1e-9 else None
    result.minimum("BREAKER_LOAD", uid, breaker, ib, "Check the design current against the protective rating.")
    result.minimum("CABLE_CAPACITY", uid, iz, breaker, "Increase conductor capacity or review grouping and protection.")
    result.check("VOLTAGE_DROP", uid, drop <= limit+1e-9, drop, limit,
                 "Reduce the one-way run or increase copper area, including upstream drop.")
    return dict(id=uid, kind=kind, watts=watts, phases=n, lock=phase, power_factor=pf, ib_a=ib, breaker_a=breaker,
                rccb=group, rcd_type=kind_rcd, rcd_ma=ma, control_socket=control, utilisation=utilisation,
                dc_detection_ma=detector if kind in EV else None, dedicated=c["dedicated"] if kind in EV else None,
                length_m=run, area_mm2=area, insulation=insulation, installation=installation,
                temperature_factor=factor, group_factor=group_factor, iz_a=iz, drop_pct=drop,
                limit_pct=limit, min_area_mm2=recommendation, modules=n+(group is None))


def _evaluate(spec, result: Audit):
    phases, main = SUPPLIES[choice(spec, "supply", SUPPLIES)]
    use = choice(spec, "use", ("residential", "commercial"))
    ways = _integer(spec, "enclosure_ways", ENCLOSURES)
    switch = number(spec["isolator_a"], "main switch", maximum=1000)
    board = number(spec["busbar_a"], "busbar", maximum=1000)
    poles = _integer(spec, "isolator_poles", range(5))
    spd = _integer(spec, "spd_type", range(4))
    protected = _integer(spec, "spd_poles", range(5))
    threshold = number(spec["max_imbalance_pct"], "phase limit", minimum=10, maximum=15)
    temperature = number(spec["ambient_c"], "ambient", minimum=25, maximum=60)
    upstream = number(spec["upstream_drop_pct"], "feeder drop", maximum=20)
    result.minimum("MAIN_SWITCH", "DB", switch, main, "Match the isolator to the incoming rating.")
    result.check("ISOLATOR_POLES", "DB", poles == phases+1, poles, phases+1,
                 "Select the correct number of switched poles including neutral.")
    result.check("SURGE_PROTECTION", "DB", spd == 2 and protected == phases+1, [spd, protected], [2, phases+1],
                 "Provide the project Type 2 surge protection across all poles.")
    devices = [(name, size) for name, size in (("MAIN", poles), ("SPD", protected)) if size]
    buses = items(spec["rccbs"], "split-bus protection", 12)
    raw = items(spec["circuits"], "branch schedule", 72)
    if not raw:
        raise ValueError("Supply at least one branch")
    members = [sum(c["rccb"] == i for c in raw) for i in range(len(buses))]
    for i, bus in enumerate(buses):
        name = f"R{i+1:02d}"
        kind, ma = _protection(bus)
        size = _integer(bus, "poles", (2, 4))
        rating = number(bus["rated_a"], "RCCB rating", maximum=1000)
        result.check("RCCB_BUS", name, members[i] > 0 and size == phases+1 and kind != "none" and ma > 0
                     and rating >= main, [size, rating], [phases+1, main],
                     "Use a populated, protected split bus rated for the incomer and supply poles.")
    rows = [_circuit(c, i, phases, buses, temperature, upstream, members, result) for i, c in enumerate(raw)]
    if any(r["utilisation"] < 1 for r in rows):
        if use != "commercial":
            raise ValueError("Household diversity already accounts for utilisation")
        result.warnings.append("Confirm declared commercial utilisation with a measured demand profile.")
    for group in [*range(len(buses)), None]:
        if group is not None:
            devices.append((f"R{group+1:02d}", buses[group]["poles"]))
        devices.extend((r["id"], r["modules"]) for r in rows if r["rccb"] == group)
    groups = _balance(rows, phases, use, main, board, threshold)
    currents, connected = [], []
    for p, group in enumerate(groups, 1):
        diversified = _diversify(rows, group, use)
        currents.append(sum(diversified.values()))
        connected.append(sum(rows[i]["ib_a"] for i in group))
        for i in group:
            rows[i]["phase"] = "3P" if rows[i]["phases"] == 3 else f"L{p}"
            rows[i]["md_a"] = diversified[i]
    high = max(currents)
    imbalance = 100*(high-min(currents))*phases/sum(currents)
    connected_va = sum(r["ib_a"]*(230 if r["phases"] == 1 else math.sqrt(3)*400) for r in rows)
    md_va = sum(r["md_a"]*(230 if r["phases"] == 1 else math.sqrt(3)*400) for r in rows)
    md_w = sum(r["watts"]*(r["md_a"]/r["ib_a"]) for r in rows)
    result.check("MAIN_DEMAND", "DB", high <= main+1e-9, high, main,
                 "Reduce the largest diversified phase demand or review the incoming supply.")
    result.minimum("BUSBAR_RATING", "DB", board, max([main, *connected]),
                   "Rate the board for the incoming protection and full connected load per phase.")
    result.check("PHASE_IMBALANCE", "DB", imbalance <= threshold+1e-9, imbalance, threshold,
                 "Redistribute single-phase loads or revise the pinned circuits.")
    if phases == 1:
        result.check("SINGLE_PHASE_MD", "supply", md_va <= 12000+1e-6, md_va/1000, 12,
                     "Review the declared demand and three-phase supply with the utility.")
    layout, end = _pack(devices, ways)
    used = sum(width for _, width in devices)
    spare = ways-used
    suggested = next((n for n in ENCLOSURES if used <= .8*n and _pack(devices, n)[1] <= n), None)
    result.check("RAIL_FIT", "DB", end <= ways, end, ways, "Keep multipole devices together on one DIN rail.")
    result.minimum("SPARE_WAYS", "DB", spare, math.ceil(.2*ways), "Retain at least 20% of DIN modules as spare.")
    blocked = {c["target"] for c in result.checks if not c["passed"]}
    spans = {device["device"]: device for device in layout}
    for row in rows:
        row["status"] = "CLASH" if row["id"] in blocked else "PASS"
        slot = spans[row["id"]]
        row.update(first_way=slot["first"], last_way=slot["last"], rail=slot["rail"])
    result.metrics.update(phases=phases, incoming_a=main, circuit_count=len(rows),
                          connected_kw=sum(r["watts"] for r in rows)/1000, connected_kva=connected_va/1000,
                          md_kw=md_w/1000, md_kva=md_va/1000, max_phase_a=high, main_margin_a=main-high,
                          imbalance_pct=imbalance, ways=ways, used_ways=used, spare_ways=spare,
                          spare_pct=100*spare/ways, recommended_ways=suggested, rail_end=end,
                          max_drop_pct=max(row["drop_pct"] for row in rows))
    return dict(phase_currents_a=currents, phase_connected_a=connected, circuits=rows, devices=layout)


def audit_electrical_db(spec: dict) -> dict:
    """Return the assigned schedule and each protective and capacity check."""
    return audit("G47", spec, _evaluate)


CSV_FIELDS = ("Circuit", "Service", "Phase", "W", "Ib_A", "MD_A", "Breaker_A", "Iz_A", "Copper_mm2",
              "Insulation", "Run_m", "Drop_pct", "Limit_pct", "RCD", "Trip_mA", "Protection", "Ways", "Result",
              "Rail", "First_way", "Last_way", "EV_DC_mA", "EV_dedicated", "Min_Cu_mm2", "Board_result")


def _schedule(spec):
    result = audit_electrical_db(spec)
    if result["status"] == "INVALID_SPEC":
        raise ValueError("A complete electrical measurement set is required")
    return result


def render_db_csv(spec: dict) -> str:
    """Return a UTF-8 ready schedule with typed circuit names and explicit units."""
    return _csv(_schedule(spec))


def _csv(report):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\r\n")
    writer.writerow(CSV_FIELDS)
    for row in report["circuits"]:
        device = "RCBO" if row["rccb"] is None else f'R{row["rccb"]+1:02d}'
        writer.writerow((row["id"], row["kind"], row["phase"], _num(row["watts"]), f'{row["ib_a"]:.3f}',
                         f'{row["md_a"]:.3f}', row["breaker_a"], f'{row["iz_a"]:.3f}', _num(row["area_mm2"]),
                         row["insulation"], _num(row["length_m"]), f'{row["drop_pct"]:.3f}', row["limit_pct"],
                         row["rcd_type"], _num(row["rcd_ma"]), device, row["modules"], row["status"],
                         row["rail"], row["first_way"], row["last_way"],
                         "" if row["dc_detection_ma"] is None else _num(row["dc_detection_ma"]),
                         "" if row["dedicated"] is None else int(row["dedicated"]),
                         row["min_area_mm2"], report["status"]))
    return stream.getvalue()


def _num(n):
    return f"{n:g}"


def render_db_svg(spec: dict) -> str:
    """A scalable rail drawing and readable circuit schedule, including holds."""
    return _svg(_schedule(spec))


def _svg(report):
    m = report["metrics"]
    columns = 12 if m["ways"] == 24 else 18
    rails = math.ceil(max(m["rail_end"], m["ways"])/columns)
    table_y = 175+rails*54
    total_h = table_y+len(report["circuits"])*28+60+24*report["violation_count"]
    ink, alert = "#1e3533", "#a82e18"
    color = "#09604c" if report["passed"] else alert
    draw = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="{total_h}" '
            f'viewBox="0 0 1200 {total_h}" font-family="monospace" fill="{ink}">',
            "<title>G47 distribution board and circuit schedule</title>",
            '<rect width="100%" height="100%" fill="#FFFFFF"/>']

    def text(x, y, value, size=15, fill=ink):
        draw.append(f'<text x="{x}" y="{y}" fill="{fill}" font-size="{size}">{escape(str(value))}</text>')

    text(30, 38, "G47 / DISTRIBUTION BOARD", 24)
    text(1010, 38, report["status"], 22, color)
    phase = "   ".join(f"L{j+1} {a:.2f} A" for j, a in enumerate(report["phase_currents_a"]))
    text(30, 74, f'{phase}    MD {m["md_kva"]:.2f} kVA    Spread {m["imbalance_pct"]:.1f}%'
         f'    {m["used_ways"]} / {m["ways"]} ways    Spare {m["spare_pct"]:.1f}%')
    step = 1134//columns
    for j in range(m["ways"]):
        x, y = 30+j % columns*step, 96+j//columns*54
        draw.append(f'<rect x="{x}" y="{y}" width="{step-2}" height="42" fill="#eaf2ef"/>')
        text(x+8, y+26, j+1, 14)
    for device in report["devices"]:
        x, y = 30+(device["first"]-1) % columns*step, 96+(device["rail"]-1)*54
        fill = alert if device["last"] > m["ways"] else ink
        draw.append(f'<rect x="{x}" y="{y}" width="{step*device["poles"]-2}" height="42" fill="{fill}"/>')
        text(x+8, y+27, device["device"], 15, "#FFFFFF")
    xs = (30, 95, 288, 353, 430, 510, 585, 665, 760, 840, 930, 1050)
    headings = ("ID", "SERVICE", "PH", "Ib A", "MD A", "In A", "Iz A", "Cu mm²", "RUN m", "DROP %", "RCD mA", "CIRCUIT")
    for x, label in zip(xs, headings):
        text(x, table_y, label, 14)
    y = table_y
    for row in report["circuits"]:
        y += 28
        values = (row["id"], row["kind"], row["phase"], f'{row["ib_a"]:.2f}', f'{row["md_a"]:.2f}',
                  row["breaker_a"], f'{row["iz_a"]:.2f}', _num(row["area_mm2"]), _num(row["length_m"]),
                  f'{row["drop_pct"]:.2f}', row["rcd_type"]+" "+_num(row["rcd_ma"]), row["status"])
        for x, value in zip(xs, values):
            text(x, y, value, 14, ink if row["status"] == "PASS" else alert)
    for v in report["violations"]:
        y += 24
        text(30, y, v["target"]+"  "+v["code"]+"  "+v["message"], 13, alert)
    text(30, y+38, "Screening only. Confirm supply, protective devices and installation data with a competent designer.", 13)
    return "\n".join(draw+["</svg>"])


def compile_db_schedule(spec: dict, *, out_json=None, out_csv=None, out_svg=None) -> dict:
    """Write scheduling evidence even when the board is on hold."""
    report = _schedule(spec)
    outputs = []
    if out_json:
        outputs.append((Path(out_json), json.dumps(report, indent=2, allow_nan=False, ensure_ascii=False)+"\n"))
    if out_csv:
        outputs.append((Path(out_csv), _csv(report)))
    if out_svg:
        outputs.append((Path(out_svg), _svg(report)+"\n"))
    if len({path.resolve() for path, _ in outputs}) != len(outputs):
        raise ValueError("Use distinct schedule output paths")
    for path, data in outputs:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode("utf-8"))
    return report
