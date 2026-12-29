"""Build the standalone construction workbenches and checked sample sheets.

Run with `python -m scripts.build_craft_labs`. The only browser inputs are
inline code and synthetic measurements from the corresponding Python demos.
"""

from __future__ import annotations

import json
from pathlib import Path

from archlux import (
    __version__, compile_shop_sheet, demo_ceiling_cove_spec, demo_shop_sheet_spec,
    demo_wardrobe_spec, demo_wet_area_spec, demo_wetworks_spec, demo_cctv_poe_spec,
    demo_facade_stair_spec, demo_entrance_gate_spec, compile_wetworks_takeoff,
    demo_tropical_hvac_spec, demo_acoustics_spec,
    demo_dxf_spec, demo_electrical_db_spec, demo_daylight_spec,
    render_architectural_dxf, render_db_csv, render_db_svg,
    demo_sanitary_plumbing_spec, demo_sheet_nesting_spec, demo_quantity_takeoff_spec,
    compile_sanitary_plumbing, compile_sheet_nesting, compile_quantity_reconciliation,
    demo_roof_stormwater_pv_spec, demo_fire_egress_spec, demo_structural_screening_spec,
    compile_roof_stormwater_pv, compile_fire_egress, compile_structural_screening,
    demo_accessibility_spec, demo_staircase_spec, demo_handover_punchlist_spec,
    compile_accessibility, compile_staircase, compile_handover_punchlist,
)

from archlux._screening import NOTICE
from archlux._site_review import NOTICE as SITE_NOTICE
from archlux.accessibility_ms1184_qa import CSV_FIELDS as ACCESS_FIELDS, RATINGS as FLOOR_CLASSES
from archlux.staircase_ergonomics_qa import CSV_FIELDS as STAIR_FIELDS
from archlux.handover_punchlist_qa import CSV_FIELDS as PIN_FIELDS, MEASURES, PIN_RADIUS, PIN_PITCH
from archlux.roof_stormwater_pv_qa import CSV_FIELDS as ROOF_FIELDS, PITCH_DEG, GRAVITY
from archlux.fire_egress_ubbl_qa import CSV_FIELDS as FIRE_FIELDS, LIMITS_M, LOAD_M2
from archlux.structural_reno_screening import CSV_FIELDS as STRUCTURAL_FIELDS, LINTELS, ENVELOPES
from archlux.acoustics_rt60_qa import ABSORPTION, BANDS_HZ, RATINGS, TARGETS, MODULATION_HZ
from archlux.dxf_architectural import DXF_HEADER, DXF_TRAILER, H, LAYERS, TAGS, TOLERANCE_MM
from archlux.electrical_db_schedule import (
    SUPPLIES, ENCLOSURES, AREAS, AMPACITY, TEMPERATURES, CORRECTION, EV, CSV_FIELDS,
)
from archlux.equatorial_daylight import CELL_MM, FACES, GLASS_VT
from archlux.hpl_sheet_nesting import VISIBLE, CSV_FIELDS as CUTLIST_FIELDS
from archlux.quantity_reconciliation import TRADES, CSV_FIELDS as QUANTITY_FIELDS
from archlux.sanitary_plumbing_qa import BRANCH_RULES, BAR_HEAD_M
from archlux.tropical_hvac_qa import CAPACITY_BTU_H, GLAZING, ORIENTATIONS, PEOPLE_W, BTU_H_PER_W

SOURCE = Path(__file__).parent / "craft"
DOCS = SOURCE.parents[1] / "docs"
LABS = {
    "wet_area": ("35", "Wet area", "Wet-area drainage", "Screed, waterproofing, seat and tile layout",
                 "Screed contours and tile courses", "#10627A", demo_wet_area_spec),
    "wardrobe": ("36", "Wardrobe", "Wardrobe joinery", "HPL setting out, garment lift and dressing clearance",
                 "Lift travel and panel layout", "#825126", demo_wardrobe_spec),
    "ceiling_cove": ("37", "Ceiling", "Ceiling coves", "LED shielding, cassette drainage and recessed tracks",
                     "Sightlines and plenum section", "#50538A", demo_ceiling_cove_spec),
    "wetworks": ("39", "Wet works", "Wet-works takeoff", "Floor quantities, counter scope and measured wall elevations",
                 "Plan and paired elevations", "#235F5B", demo_wetworks_spec),
    "facade_stair": ("40", "Stairs", "Stairs and façades", "Continuous headroom, glass guards and wind deflection",
                     "Stair section and façade details", "#385195", demo_facade_stair_spec),
    "cctv_poe": ("41", "Cameras", "Camera sightlines", "PoE coverage, blind spots and protected rooms",
                 "Visibility and privacy plan", "#066853", demo_cctv_poe_spec),
    "entrance_gate": ("42", "Entrances", "Gate and driveway", "Pier finishes, car clearance and security door supports",
                      "Gate plan, driveway and door", "#8A4524", demo_entrance_gate_spec),
    "tropical_hvac": ("43", "Cooling", "Tropical cooling", "Solar gain, humidity, supply throw and drain fall",
                      "Cooling load and pipe section", "#126179", demo_tropical_hvac_spec),
    "acoustics": ("44", "Acoustics", "Room acoustics", "Octave-band decay, flutter echo and door leakage",
                  "Decay curve and partition section", "#59508A", demo_acoustics_spec),
    "dxf_cad": ("46", "CAD", "Architectural DXF", "Millimetre modelspace, dimension strings and bilingual lettering",
                "Layered plan and dimension closure", "#235879", demo_dxf_spec),
    "db_panel": ("47", "DB panel", "Distribution board", "Phase balance, protective devices and voltage drop",
                 "Maximum demand and DIN rails", "#126456", demo_electrical_db_spec),
    "daylight_glare": ("48", "Daylight", "Equatorial daylight", "Seasonal sun, lightwells and glare at screens and pillows",
                       "Workplane illuminance and sun path", "#8C4D11", demo_daylight_spec),
    "sanitary_plumbing": ("49", "Plumbing", "Sanitary plumbing", "Branch falls, trap seals, kitchen grease and booster duty",
                          "Drainage profile and water supply", "#12617A", demo_sanitary_plumbing_spec),
    "sheet_nesting": ("50", "Nesting", "Sheet nesting", "Grain-locked HPL and plywood blanks, saw cuts and reusable offcuts",
                      "Cutting layout and stock balance", "#805126", demo_sheet_nesting_spec),
    "quantity_takeoff": ("51", "Takeoff", "Quantity takeoff", "Check eight trade quantities against a measured room",
                         "Floor plan and schedule differences", "#126456", demo_quantity_takeoff_spec),
    "roof_stormwater_pv": ("52", "Roof &amp; PV", "Roof drainage &amp; PV", "Cloudburst runoff, blocked outlets and rooftop solar access",
                           "Roof plan and drainage capacity", "#155C78", demo_roof_stormwater_pv_spec),
    "fire_egress": ("53", "Fire escape", "Fire escape", "Measure travel to safety, single-direction paths and equipment reach",
                    "Escape network and room checks", "#933719", demo_fire_egress_spec),
    "structural_screening": ("54", "Structure", "Structural changes", "Check demolition, lintel seats and local slab surcharge",
                             "Wall elevations and load footprints", "#43548A", demo_structural_screening_spec),
    "accessibility": ("55", "Access", "Barrier-free access", "Turning space, rescue access and seated shower controls",
                      "Bathroom plan and reach zones", "#176057", demo_accessibility_spec),
    "staircase": ("56", "Stairs", "Stair fabrication", "Finished rises, radial winders and child-safe openings",
                  "Developed section and step variation", "#30557D", demo_staircase_spec),
    "handover_punchlist": ("57", "Closeout", "Handover closeout", "Locate snags and check the evidence behind each closure",
                           "Defect plan and inspection register", "#8B401F", demo_handover_punchlist_spec),
}


def model(name):
    tables = {
        "tropical_hvac": dict(capacity=CAPACITY_BTU_H, glassData=GLAZING, orientations=ORIENTATIONS,
                              people=PEOPLE_W, conversion=BTU_H_PER_W),
        "acoustics": dict(alpha=ABSORPTION, bands=BANDS_HZ, ratings=RATINGS,
                          limits=TARGETS, modulation=MODULATION_HZ),
        "dxf_cad": dict(dxfHeader=DXF_HEADER, dxfTrailer=DXF_TRAILER, layers=LAYERS, tags=TAGS,
                        dimHeight=H, tolerance=TOLERANCE_MM),
        "db_panel": dict(supplies=SUPPLIES, enclosures=ENCLOSURES, areas=AREAS, ampacity=AMPACITY,
                         temperatures=TEMPERATURES, correction=CORRECTION, ev=EV, csvFields=CSV_FIELDS),
        "daylight_glare": dict(cellSize=CELL_MM, faces=FACES, glazing=GLASS_VT),
        "sanitary_plumbing": dict(branchRules=BRANCH_RULES, barHead=BAR_HEAD_M),
        "sheet_nesting": dict(visibleKinds=VISIBLE, csvFields=CUTLIST_FIELDS),
        "quantity_takeoff": dict(trades=TRADES, csvFields=QUANTITY_FIELDS),
        "roof_stormwater_pv": dict(csvFields=ROOF_FIELDS, pitches=PITCH_DEG, gravity=GRAVITY),
        "fire_egress": dict(csvFields=FIRE_FIELDS, limitsM=LIMITS_M, loadM2=LOAD_M2,
                            officeExample=demo_fire_egress_spec("office")),
        "structural_screening": dict(csvFields=STRUCTURAL_FIELDS, lintels=LINTELS, envelopes=ENVELOPES),
        "accessibility": dict(csvFields=ACCESS_FIELDS, floorClasses=FLOOR_CLASSES),
        "staircase": dict(csvFields=STAIR_FIELDS),
        "handover_punchlist": dict(csvFields=PIN_FIELDS, measures=MEASURES, pinRadius=PIN_RADIUS, pinPitch=PIN_PITCH),
    }
    data = "".join(f"const {key}={json.dumps(value, separators=(',', ':'))};\n"
                   for key, value in tables.get(name, {}).items())
    if name == "tropical_hvac":
        data += (SOURCE/"air_throw.js").read_text(encoding="utf-8")
    if int(LABS[name][0]) >= 49:
        data += (SOURCE/"physical.js").read_text(encoding="utf-8")
    if int(LABS[name][0]) >= 52:
        note = SITE_NOTICE if int(LABS[name][0]) >= 55 else NOTICE
        data += "const screeningNote="+json.dumps(note)+";\n"
        data += (SOURCE/"screening.js").read_text(encoding="utf-8")
    if int(LABS[name][0]) >= 55:
        data += (SOURCE/"site_review.js").read_text(encoding="utf-8")
    return data+(SOURCE / f"{name}.js").read_text(encoding="utf-8")


def render(name):
    gate, _, title, subtitle, figure, accent, demo = LABS[name]
    links = " ".join(
        f'<a href="{key}_lab.html">{row[1]}</a>' for key, row in LABS.items()
        if key != name and (int(row[0]) >= 46 and (int(row[0])-46)//3 == (int(gate)-46)//3
                            or int(row[0]) < 46 and int(gate) < 46 and (int(row[0])-35)//4 == (int(gate)-35)//4)
    )
    html = (SOURCE / "workbench.html").read_text(encoding="utf-8")
    values = {
        "VERSION": __version__, "GATE": gate, "TITLE": title, "SUBTITLE": subtitle,
        "FIGURE": figure, "ACCENT": accent, "NAV": links, "NAME": name,
        "SCREEN_NOTE": ('<p class="sub"><strong>Site screening only.</strong> Verify measurements '
                        'with the responsible professionals.</p>' if int(gate) >= 55 else
                        '<p class="sub"><strong>Early screening only.</strong> Obtain PE, PSP and Bomba '
                        'endorsement as applicable.</p>' if int(gate) >= 52 else ""),
        "DATA": json.dumps(demo(), indent=2, allow_nan=False).replace("<", "\\u003c"),
        "MODEL": model(name),
    }
    for key, value in values.items():
        html = html.replace("{{" + key + "}}", value)
    return html


def main():
    for name, row in LABS.items():
        (DOCS / f"{name}_lab.html").write_text(render(name), encoding="utf-8")
        path = DOCS / "examples" / (name.replace("_", "-") + ".json")
        path.write_text(json.dumps(row[-1](), indent=2) + "\n", encoding="utf-8")
    compile_wetworks_takeoff(demo_wetworks_spec(), DOCS / "wetworks.svg")
    examples = DOCS / "examples"
    (examples/"dxf-cad.dxf").write_bytes(render_architectural_dxf(demo_dxf_spec()).encode("utf-8"))
    panel = demo_electrical_db_spec()
    (examples/"db-panel.csv").write_bytes(render_db_csv(panel).replace("\r\n", "\n").encode("utf-8"))
    (examples/"db-panel.svg").write_text(render_db_svg(panel)+"\n", encoding="utf-8")
    for name, compile_example in (("sanitary_plumbing", compile_sanitary_plumbing),
                                  ("sheet_nesting", compile_sheet_nesting),
                                  ("quantity_takeoff", compile_quantity_reconciliation),
                                  ("roof_stormwater_pv", compile_roof_stormwater_pv),
                                  ("fire_egress", compile_fire_egress),
                                  ("structural_screening", compile_structural_screening),
                                  ("accessibility", compile_accessibility),
                                  ("staircase", compile_staircase),
                                  ("handover_punchlist", compile_handover_punchlist)):
        stem = examples/name.replace("_", "-")
        report = compile_example(LABS[name][-1](), out_svg=stem.with_suffix(".svg"), out_csv=stem.with_suffix(".csv"))
        if not report["passed"]:
            raise ValueError(f"Unable to release {name} example")
    spec = demo_shop_sheet_spec()
    (DOCS / "examples/shop-sheet.json").write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    compile_shop_sheet(spec, DOCS / "shop_sheet.svg", out_html=DOCS / "shop_sheet.html")


if __name__ == "__main__":
    main()
