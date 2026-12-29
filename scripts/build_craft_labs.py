"""Build the three standalone construction workbenches and the sample shop sheet.

Run with `python -m scripts.build_craft_labs`. The only browser inputs are
inline code and synthetic measurements from the corresponding Python demos.
"""

from __future__ import annotations

import json
from pathlib import Path

from archlux import (
    __version__, compile_shop_sheet, demo_ceiling_cove_spec, demo_shop_sheet_spec,
    demo_wardrobe_spec, demo_wet_area_spec,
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
}


def render(name):
    gate, _, title, subtitle, figure, accent, demo = LABS[name]
    links = " ".join(f'<a href="{key}_lab.html">{row[1]}</a>' for key, row in LABS.items() if key != name)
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
    spec = demo_shop_sheet_spec()
    (DOCS / "examples/shop-sheet.json").write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    compile_shop_sheet(spec, DOCS / "shop_sheet.svg", out_html=DOCS / "shop_sheet.html")


if __name__ == "__main__":
    main()
