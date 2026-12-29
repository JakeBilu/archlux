# Fabrication checks

Both [Maquette workshop](maquette_lab.html) and [Kitchen joinery QA](kitchen_qa_lab.html) run from a saved HTML file. Their examples are synthetic. Use the CLI for your own measurements. Run these commands from a checkout with ArchLux installed.

## G33 · Make a scale model

```sh
archlux maquette --input docs/examples/maquette.json --out-dir out/compact \
  --scale 75 --printer msla_compact_6in --auto-tile --json
archlux maquette --input docs/examples/maquette-l.json --out-dir out/villa \
  --scale 50 --printer fdm_256 --auto-tile --json
```

| Printer | Nominal XYZ in mm | Safe XYZ in mm | XY pixel | Layer | Key clearance per side |
| --- | --- | --- | --- | --- | --- |
| `msla_compact_6in` | 130 × 80 × 165 | 126 × 76 × 160 | 0.051 | 0.05 | 0.18 |
| `msla_mid_10in` | 218 × 123 × 235 | 214 × 119 × 230 | 0.048 | 0.05 | 0.18 |
| `fdm_256` | 256 × 256 × 256 | 256 × 256 × 256 | — | 0.20 | 0.25 |

These are generic presets. Both resin profiles assume a 405 nm LCD. Check actual margins and exposure calibration. A smaller `--bed X,Y,Z` can reserve room for supports. Use `--seam-clearance-mm` for the lateral fit and `--xy-clearance-mm` and `--z-clearance-mm` for stacking. Print a fit sample before a full set.

### Plan and cut rules

Use a saved metre-based `ArchitecturalPlan` or a [two-storey plan](examples/maquette.json) in real millimetres. Enter floors from the ground up with the same origin. Keep the slab thickness uniform per storey. For a [rectilinear L](examples/maquette-l.json), pass `slab.outline` as successive XY corners along the perimeter. The last edge closes automatically. Alternatively supply `slab.rectangles` as a connected union of `{x, y, width, depth}` objects. With only rooms and walls, the slab defaults to their bounding rectangle. A plain `roof_cap: true` repeats the last footprint.

The planner compares grids in both plate orientations and both key directions. It minimizes occupied cells among candidate layouts, then favors doorway thresholds and partition faces. It avoids cuts leaving a strip under 1.2 print mm on a split feature. The limit applies to material left by a cut. Curved features and exact grid intersections can require shorter triangles. The search is bounded and does not prove global optimality for arbitrary footprints. It refuses impossible Z heights, disconnected shells and unsafe seams.

- Every shared slab edge gets a stepped T tenon with a matching through mortise. Lower the receiving piece onto the key. Assemble each storey before stacking the storeys.
- Each `GF-T1.stl`, `1F-T1.stl` or `RF-T1.stl` has its own XY centre and starts at Z = 0. The portable `manifest.json` indexes files, keyed neighbours, vents, plate positions and fit features. Undo the counterclockwise `rotation_deg` about Z and add `center_mm` to recover the original print-scale XY positions. Feature `xy_mm` values are relative to that centre before rotation. Seam rectangles are absolute in the same assembly frame. Plate origins refer to the lower-left corner of the printed bounding box.
- The compiler reads the actual float32 triangles back. A passing tile has one connected boundary, one cyclic fan per vertex, paired oppositely directed edges, outward unit normals, positive signed volume and dimensions within the safe envelope. Validation finishes before any files are written. Use a fresh output directory for each kit.
- A first-fit placement estimate allows 2 mm between part bounding boxes. Resin volume uses signed solid volume in mm³ divided by 1,000. Mass assumes 1.12 g/mL. Supports, rafts, drain losses and wash resin are excluded. FDM volume is for a solid part, before slicer infill.

### Cup checks and supports

The model starts at the slab underside and builds towards +Z. At each change in geometry, G33 checks for new air regions with no side opening or path into previously open layers. This detects sealed voids and temporary cups, including closed rooms that only open above a sill. An open seam or doorway may remove the trap. Narrow mortises never count as drains.

By default G33 drills a vent and drain through the floor of each trap near opposite edges. Clearance is measured across the flats of a 32-sided bore. `--vent-diameter-mm` defaults to 2.6 mm and accepts at least 2.5 mm. If a clear pair cannot fit, the gate stops. `--no-auto-vent` blocks any detected trap for manual review. Check bores in the slicer and **keep them open above the plate and clear of supports**. Recheck cups after reorientation. The model check does not simulate peel forces or calculate resin support trees. See [Formlabs guidance on suction cups](https://formlabs.com/support/Preventing-suction-cups-in-PreForm/).

Walls, end piers and mullions must be at least 0.8 print mm for resin. FDM also checks perimeter width. `--auto-thicken` adjusts thin features and `--auto-support` adds removable ribs under long lintels. Review the adjustments before slicing.

```python
import json
from pathlib import Path
from archlux import lint_maquette_printability, tile_storey_maquette

plan = json.loads(Path("docs/examples/maquette-l.json").read_text())
opts = dict(printer="msla_compact_6in", scale=75)
gate = lint_maquette_printability(plan, auto_tile=True, strict=False, **opts)
if gate.passed:
    kit = tile_storey_maquette(plan, "out/kit", **opts)
    print(kit["tile_count"], kit["batch_count"], kit["resin_ml"])
```

Omit the output directory to dry-run `tile_storey_maquette`. The browser lab embeds the Python planner's solid recipes for all 18 combinations of the two examples, three printers and three scales. It meshes and verifies these locally and writes the ZIP in the browser. Refresh the recipes with `python -m scripts.build_maquette_lab` after changing the solver or either example.

## G34 · Review a kitchen run

```sh
archlux kitchen-qa --demo
archlux kitchen-qa --input docs/examples/kitchen.json --out-json out/review.json --json
archlux kitchen-qa --input kitchen-measurements.json --json
```

Start from [the complete measurement file](examples/kitchen.json) or **Export JSON** in the lab. Use one straight run per file. X increases along the worktop, Y runs from its front edge to the wall, and vertical drops are positive down from the finished surface. Dimensions are real mm except net louver area in cm². Measure all active fields. Use JSON `null` for absent `rack` or `basket` and `[]` for no sockets.

| Check | Measurement and rule |
| --- | --- |
| Rack | Exterior bay must equal its selected 600, 700, 800 or 900 module. Subtract hinge intrusion from internal depth and retain 260. |
| Basket | Choose 150, 200, 250 or 300. Subtract both carcass sides and the basket width, then divide by two. Each side must match the runner allowance within 0.5. Adjacent bay edges are 0–2 apart. |
| Prep | From outer sink rim to outer hob edge. `prep_min_mm` defaults to 600 and can be raised to 900. |
| Stone | 12, 15 or 20 sintered stone or quartz. A straight edge uses `apron_mm: 0`. Enter the **overall** 40–50 drop of a 45° mitre. The aluminium or plywood top rail occupies the front strip behind the worktop overhang. |
| Drawer | Drawer top = slab + rail thickness + `drawer_below_rail_mm`. Check the measured 55–85 chassis drop plus the manufacturer's `clearance_mm`. For gas, add `elbow_drop_mm` beneath the chassis and check 100 cm² or more of net free louver area. |
| Grip | Deduct the greater of apron drop and slab plus rail thickness from `front_top_mm`. Allow 25 for a G-profile or 18 for a 45° bevel. |
| Sink | Use `undermount` with a flush reveal, `topmount` or `flushmount`. Enter bowl and through-cut sizes and a uniform rim width. Leave at least 10 of bearing and 55 of stone front and rear. The flush rebate extends to the outside of the rim. |
| Hob | `hob.template` needs `locked: true`, an identified model and exact positive `width_mm`, `depth_mm` and `radius_mm`. Confirm the rating plate and supplier drawing. Range strings and missing radii give `HOLD_TEMPLATE_REQUIRED`. No cut is inferred. |
| Services | Deduct `service_mm` (default 35) from overall cabinet depth. Retain a full-depth exposed end and a rear notch sized to any retained skirting. The LED centreline is 40–80 from the rear wall. |
| Sockets | Measure the nearest horizontal plate edge to the sink rim, allowing 300 or more. Keep plates clear of the hob footprint. See [Suruhanjaya Tenaga domestic wiring guidance, §6.3](https://www.st.gov.my/contents/files/download/101/Garis%20Panduan%20Pendawaian%20Elektrik%20Pepasangan%20Domestik.pdf#page=27). |

`audit_kitchen_joinery(spec)` returns `metrics`, individual `checks` and blocking `violations`. The CLI exits 1 on a clash or hold. `lint_kitchen_joinery_qa(spec, strict=False)` returns the shared gate report. A range-only template keeps its hold even when other clashes exist.

These are project screening limits. The example uses synthetic appliance data. Confirm material-specific bridge widths, hardware, gas connections, ventilation, electrical work and the exact [model installation requirements](https://www.bosch-home.com.my/experience-bosch/kitchen-installation-guide/hobs/gas-hobs) with qualified installers. A pass does not certify an installation or authorize a cut.
