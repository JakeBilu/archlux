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
)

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
}


def render(name):
    gate, _, title, subtitle, figure, accent, demo = LABS[name]
    links = " ".join(
        f'<a href="{key}_lab.html">{row[1]}</a>' for key, row in LABS.items()
        if key != name and (int(row[0]) >= 39) == (int(gate) >= 39)
    )
    html = (SOURCE / "workbench.html").read_text(encoding="utf-8")
    values = {
        "VERSION": __version__, "GATE": gate, "TITLE": title, "SUBTITLE": subtitle,
        "FIGURE": figure, "ACCENT": accent, "NAV": links, "NAME": name,
        "DATA": json.dumps(demo(), indent=2, allow_nan=False).replace("<", "\\u003c"),
        "MODEL": (SOURCE / f"{name}.js").read_text(encoding="utf-8"),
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
    spec = demo_shop_sheet_spec()
    (DOCS / "examples/shop-sheet.json").write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    compile_shop_sheet(spec, DOCS / "shop_sheet.svg", out_html=DOCS / "shop_sheet.html")


if __name__ == "__main__":
    main()
