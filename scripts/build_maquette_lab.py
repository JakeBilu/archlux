"""Refresh the offline lab's print-scale solid recipes from the Python solver.

Run `python -m scripts.build_maquette_lab` in the checkout. No binary STL or
test output is embedded. The browser meshes these primitives and packs a ZIP.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from archlux.maquette_stl import PRINTER_PROFILES, _prepare, _Settings

DOCS = Path(__file__).resolve().parents[1] / "docs"
START = '<script id="recipes" type="application/json">'
END = '</script>'


def _recipe(part, info):
    def ring(fit, base, kind):
        return [*fit.xy, fit.radius, fit.tip_radius, base, fit.height, kind]

    top = float(part.bounds[1][2])
    return {
        "id": info["tile_id"], "rotation": info["rotation_deg"], "slab": part.slab[5],
        "solid": part.solids, "voids": part.voids,
        "features": [ring(f, top, "pin") for f in part.pins]
                    + [ring(f, 0, "socket") for f in part.sockets]
                    + [ring(f, z, "bore") for z, f in part.bores],
        "joints": part.keys, "cups": info["cups"],
    }


def recipes():
    result = {"profiles": {name: asdict(p) for name, p in PRINTER_PROFILES.items()}, "kits": {}}
    for name in ("maquette", "maquette-l"):
        plan = json.loads((DOCS / "examples" / f"{name}.json").read_text(encoding="utf-8"))
        for printer in PRINTER_PROFILES:
            for scale in (50, 75, 100):
                cfg = _Settings(scale=scale, printer=printer, auto_tile=True)
                kit = [_recipe(part, info) for part, info in _prepare(plan, cfg)]
                result["kits"][f"{name}/{printer}/{scale}"] = kit
    return result


def main():
    path = DOCS / "maquette_lab.html"
    before, tail = path.read_text(encoding="utf-8").split(START)
    _, after = tail.split(END, 1)
    data = recipes()

    def encode(value):
        return json.dumps(value, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")

    lines = [f'"{k}":[\n' + ",\n".join(map(encode, kit)) + "]" for k, kit in data["kits"].items()]
    payload = '{"profiles":' + encode(data["profiles"]) + ',"kits":{\n' + ",\n".join(lines) + "\n}}"
    path.write_text(before + START + "\n" + payload + "\n" + END + after, encoding="utf-8")


if __name__ == "__main__":
    main()
