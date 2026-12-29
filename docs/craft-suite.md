# Interior construction checks and four-view drawings

The examples use **millimetres** and synthetic dimensions. Start with a lab, choose **Load clashes** to see failure cases, then edit the inputs. **Export JSON** saves measurements accepted by the corresponding CLI command. **Save SVG** captures the displayed drawing. The three labs work offline from a local HTML file.

| Gate | Standalone lab or viewer | Input template | Command |
| --- | --- | --- | --- |
| G35 | [Wet areas](wet_area_lab.html) | [Wet-area JSON](examples/wet-area.json) | `archlux wet-area-qa` |
| G36 | [Wardrobes](wardrobe_lab.html) | [Wardrobe JSON](examples/wardrobe.json) | `archlux wardrobe-qa` |
| G37 | [Ceiling coves](ceiling_cove_lab.html) | [Cove JSON](examples/ceiling-cove.json) | `archlux ceiling-cove-qa` |
| G38 | [Shop sheet](shop_sheet.html) · [SVG](shop_sheet.svg) | [Assembly JSON](examples/shop-sheet.json) | `archlux shop-sheet` |

The limits below are **project screening criteria**. A passing check covers the supplied geometry and measurements only. Confirm tolerances, applicable regulations, installation details, service access and fixing loads with the project team before issue. Keep private measurements and exports outside the public repository.

## Interpreting the report

```sh
archlux wet-area-qa --input docs/examples/wet-area.json --out-checklist out/ponding.json --out-json out/wet.json
archlux wardrobe-qa --input docs/examples/wardrobe.json --json
archlux ceiling-cove-qa --input docs/examples/ceiling-cove.json --json
archlux shop-sheet --input docs/examples/shop-sheet.json --out-svg out/sheet.svg --out-html out/sheet.html
archlux shop-sheet --check out/sheet.svg --out-json out/drawing.json
```

Use `--demo` instead of `--input` to run a built-in example. The JSON report includes `checks`, `violations`, `warnings` and `metrics`. Each measurement check records its target, observation, threshold and suggested action. `PASS` exits 0. `CLASH` and `INVALID_SPEC` exit 1. Unreadable files and invalid compilation requests also exit 1 and write diagnostics to standard error. Warnings identify preferred ranges for review.

The Python functions `audit_wet_area`, `audit_wardrobe_joinery` and `audit_ceiling_cove` return the full measurement reports. Use the matching `lint_wet_area_qa`, `lint_wardrobe_joinery_qa`, `lint_ceiling_cove_qa` or `lint_shop_sheet` with a dictionary or path to raise an `ArchLuxGateError` on failure. Pass `strict=False` to inspect a failed gate. Run `archlux benchmark-studio --with-craft-suite` to include all four examples in a [studio benchmark](studio-benchmark.md).

## G35 · Wet-area floor and walls

The entrance is at Y = 0. The dry perimeter sets Z = 0. The shower occupies the rear `shower_length_mm` of a rectangular room. For a point trap, measure `x_mm` from the left wall and `y_mm` from the **front of that zone**. A linear channel spans the shower rear wall. Enter positive `fall_mm` from the high perimeter to the trap. A positive `grate_offset_mm` signals a proud edge.

Four triangular faces drain to a point trap. The channel has a single inclined plane. Intermediate measurements can expose a flat spot concealed by an acceptable average. In either zone, add contour stations ordered from the trap (`at = 0`) to the perimeter (`at = 1`). Each station gives the fraction of the horizontal run and the rise above the trap. The equal rises below form a level band.

```json
{
  "drain": "point",
  "x_mm": 1000,
  "y_mm": 1000,
  "fall_mm": 12.5,
  "stations": [{"at": 0.5, "rise_mm": 6.25}, {"at": 0.75, "rise_mm": 6.25}]
}
```

- The preferred face slope is 1:80 to 1:100. The gate flags a reverse fall, any face or corner valley flatter than 1:120, and a face steeper than 1:45. Supply additional stations where site conditions vary. The model cannot infer unmeasured irregularities.
- Recess the shower 15–25 mm or select a flush full-width linear channel. The water stop starts at 20 mm with 25 mm preferred. The 24–48 h test waterline must cover every high point and leave positive freeboard.
- The volume calculation clips each triangle at `ponding.level_mm` and integrates the water depth. One square metre under 1 mm of water equals 1 L. With both traps plugged, the sample gives **158.27 L**, **46 mm** maximum static head and **13 mm** freeboard. It assumes an empty room, without fixture displacement. A blank checklist still requires actual readings. Verify cure, plug integrity and allowed loading before filling. See the [manufacturer’s water-test guidance](https://www.schluter.com/schluter-us/en_US/faq/shower-system-water-test-how-to).
- Enter measured general and splash upturns of at least 300 mm and 1,800 mm respectively. Compare covered widths against the full niche and threshold widths. Use zero niche width and coverage if absent.
- Set `seat` to `null` when absent. The height range is 430–480 mm above finished floor, with folded projection up to 95 mm. The smaller of shower length and screen distance, less deployed projection, must leave 550 mm. A hollow or lightweight wall requires structural backing. The 150 kg rating applies to the complete seat anchorage. Verify the load path through fasteners and supporting construction separately, as illustrated by the [US Access Board guidance on bathing rooms](https://www.access-board.gov/ada/guides/chapter-6-bathing-rooms/).
- Use `tile.layout` of `center` to equalise cuts or `edge` to start with a full tile. Courses across room width, both floor zones, long walls and full height include 1.5–2 mm grout. Cuts below 60 mm fail. Subtract `wall_openings_m2` once. Order area uses 10–12% waste and rounds pieces then boxes upwards. These are area allowances. Check individual openings, pattern matching and offcut reuse on the setting-out drawings.

## G36 · Wardrobe and garment lift

Each `panels` entry describes a flat HPL face. `seams_x_mm` and `seams_y_mm` are increasing centreline positions measured from the corresponding panel edge. Use `joint` of `none` for unsplit stock, `seam` with a zero gap, or `reveal` with a 6 mm gap. Half the reveal comes off each adjoining piece. Each rectangular piece must fit a 1,220 × 2,440 mm sheet allowing rotation. The calculation assumes unrestricted grain direction. Confirm grade, bend direction and process with the supplier for cabinet corners at R65 or larger and toe kicks at R55 or larger.

X runs along the facade. Y runs from the rear wall towards the aisle. Z increases upwards from finished floor. The rail starts directly above the pivot. At angle θ from vertical, its Y and Z coordinates are `pivot_y + arm × sin(θ)` and `pivot_z + arm × cos(θ)`. Use rail widths 560–1,150 mm, arm lengths 520–580 mm and garment lengths 1,050–1,150 mm.

The solver checks continuous contact at box edges, corners and travel extrema for two radial arms, a rail and a vertical garment envelope. The rail uses a 12 mm half-section and the arms use 8 mm. `sweep.arc` contains 61 drawing positions. Contact angles are computed independently of those positions. Set `drawers` to `null` to omit the chest. Add fixed obstacles with increasing bounds in this form.

```json
{"kind": "shelf", "bounds_mm": [40, 490, 1790, 80, 500, 1800]}
```

The six coordinates are X, Y, Z minima followed by X, Y, Z maxima. Valid kinds are `shelf`, `header`, `handle` and `drawer`. Drawer clearance is the smallest signed hem gap **while their footprints overlap**. A negative gap signals vertical overlap and `null` means the plan projections never coincide. The lab’s preview percentage changes only the displayed position.

For the aisle, subtract the larger intrusion of the open door and extended lift from the closed-door clearance. The target is selectable from 900 to 1,000 mm. Top-hung sliding doors need confirmed header support and a track-free floor. Deduct at least 35 mm for rear services within the nominal depth, retain a full-depth exposed end, and measure both axes of the skirting notch.

## G37 · Indirect light and ceiling services

X starts at the left wall. Z starts at finished floor. Supply a flat finished ceiling and optionally a circular tunnel `arch` with a spring level and rise. Set `arch` to `null` for a straight cove alone. The lab audits both sections even when displaying one.

The shelf projects from each wall. The tape sits `setback_mm` behind the front and `drop_mm` below the local soffit or spring. For a missing upstand, set `lip_above_led_mm` to the negative of `emitter_rise_mm`. The model intersects sightlines with the shelf, lip face and lip top. Both sides are checked from eye heights of 1,150 and 1,650 mm at 17 positions and the selected observer position. Endpoints bound the continuous intercept for this symmetric two-dimensional profile. The observer range starts 150 mm inside the lip on each side.

A passing section needs zero visible emitters, a lip at least 40 mm above the tape, positive clearance for the ray to the upper wash target and a flush soffit without a downstand. A taller lip can hide the emitter while clipping the wash. This model screens occlusion only. Confirm brightness, distribution, reflectance and access separately.

The plenum equals slab elevation less finished ceiling elevation. Reserve a 240–298 mm cassette body, the hanger allowance and the greater of measured gravity fall or horizontal run divided by 100. Check the selected unit’s [installation details](https://www.daikin.eu/content/dam/document-library/installation-manuals/ac/sky-air/fcq-c/FCQ-C7VEB-FCQH-D7VEB_Installation%20manuals_English.pdf#page=8) for drain routing. Subtract the declared hatch obstruction from both sides to retain 450 × 450 mm clear.

For a flanged 240 V track, enter one or two board layers of 12–15 mm each. A beam or furring crossing leaves only board depth. Between battens, measure the free bay depth behind the board and the clear bay width. Total depth remains limited by the plenum. Curtain pocket clear widths are 150 mm for single, 200 mm for double and 220 mm for motorised double tracks.

## G38 · Single-page fabrication sheet

Use `--preset cabinet`, `--preset reception`, `--preset stage` or `--preset joinery` as a starting point. The JSON contains overall width, depth and height, panel and top thicknesses, plinth height and setback, rear service depth and left-to-right bay widths. The bay chain must equal the overall width. For a flush base set both plinth values to zero.

The [A3 landscape sheet](shop_sheet.svg) uses 0.5 pt strokes, hidden lines, section hatching and millimetre dimensions. The orthographic views share a scale. The axonometric view fits its own frame. Use written dimensions for fabrication. Dense bay chains use a left-to-right schedule below the ticks. A chain that would exceed the readable schedule fails compilation.

`render_shop_sheet_svg` generates the XML. `audit_shop_sheet` parses the emitted coordinates, checks conservative monospaced label bounds and compares each leader against labels and other leaders. Connected elbows within a single leader are intentional. The gate also rejects unmeasurable transforms and missing views. Use `--check` on the original SVG dialect. The HTML viewer lets you inspect a single view on a phone. Printing restores all four views on one sheet. Verify openings, supports, joints, fixings and site dimensions before release.

To rebuild the self-contained pages and sample inputs from the source templates, run `python -m scripts.build_craft_labs` from the repository root.
