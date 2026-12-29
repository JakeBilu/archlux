# Plumbing, sheet cutting and physical takeoff

Each lab contains its own controls, drawing and calculations. Download the HTML to work offline. **Export JSON** saves inputs for the matching Python command. The CLI’s `--out-json` writes the audit, including the individual checks, findings and derived quantities. Inputs and exports use fixed field names and physical measurements. Keep job-specific files outside the public examples.

| Gate | Offline workbench | Input | Drawing | Register |
| --- | --- | --- | --- | --- |
| G49 | [Sanitary plumbing](sanitary_plumbing_lab.html) | [Branches and supply](examples/sanitary-plumbing.json) | [Riser](examples/sanitary-plumbing.svg) | [Branches](examples/sanitary-plumbing.csv) |
| G50 | [Sheet nesting](sheet_nesting_lab.html) | [Stock and blanks](examples/sheet-nesting.json) | [1:1 layout](examples/sheet-nesting.svg) | [Cutlist](examples/sheet-nesting.csv) |
| G51 | [Quantity takeoff](quantity_takeoff_lab.html) | [Room and schedule](examples/quantity-takeoff.json) | [Trade table](examples/quantity-takeoff.svg) | [Reconciliation](examples/quantity-takeoff.csv) |

```sh
archlux sanitary-plumbing --input docs/examples/sanitary-plumbing.json --out-svg out/riser.svg --out-json out/drains.json
archlux sheet-nesting --input docs/examples/sheet-nesting.json --out-svg out/sheets.svg --out-csv out/cutlist.csv
archlux quantity-takeoff --input docs/examples/quantity-takeoff.json --out-csv out/takeoff.csv --out-json out/survey.json
archlux benchmark-studio --with-physical-suite
archlux audit-project --preset semi-d --out-html out/readiness.html
```

All three commands also accept `--demo`, `--json`, `--out-csv` and `--out-svg`. A blocking finding returns exit code 1. Valid G49 and G51 review drawings and registers remain available on a hold. G50 withholds both fabrication files on any finding. In the G49 and G51 registers, `Result` applies to one line and `Gate` gives the whole audit status. Always check the current exit code before using files left by an earlier run.

## G49 · Drainage and water supply

**Design screening only.** Have a licensed plumber and submitting person verify the site, applicable SPAN guidance, local UBBL requirements and equipment. The Department of Standards Malaysia describes building sanitary design in [MS 1402 Part 1][building] and sewerage systems in [MS 1228][sewerage]. The numeric windows below are explicit ArchLux assumptions. A pass gives no statutory approval.

[building]: https://mysol.jsm.gov.my/preview-file/eyJpdiI6IkF1SUE5SVg3NGRLMURPUlM5V2FFcnc9PSIsInZhbHVlIjoiQnRHbi9jd1hJd2VxdllmdERNUUcxZz09IiwibWFjIjoiMDM4NTUwYWFmNGQ3NzZmZDJkN2Y3MWE1Y2E5NjE5ZmQwMTFiOGM4YjJmYTBjZDE2ZjhlYzA4ZGYxZThjNDBiZiJ9
[sewerage]: https://mysol.jsm.gov.my/preview-file/eyJpdiI6IkNJNnJZempRVzMrRWozYjlZWGVCdHc9PSIsInZhbHVlIjoiamkyY3ZydGJwZitqNUZDMWVxOFJuUT09IiwibWFjIjoiYjU1MmQxNDBkMmRmMmJjNjBjMmYzOTA1ZTI2NGNiYzFlOWVmOWJmNzc4YTBmZTEwOGYwNjU3MjMwMzBkN2IzMSJ9

### Measure each branch from trap to stack

| Fixture | Minimum nominal bore | Fall per horizontal run | Maximum unvented reach | Maximum rodding gap |
| --- | ---: | ---: | ---: | ---: |
| `wc` | 100 mm | 1:80 to 1:40 | 6,000 mm | 12,000 mm |
| `basin` | 50 mm | 1:50 to 1:20 | 1,700 mm | 6,000 mm |
| `shower`, `sink`, `floor_trap` | 50 mm | 1:50 to 1:20 | 3,000 mm | 6,000 mm |
| `washing`, `condensate` | 40 mm | 1:40 to 1:20 | 1,500 mm | 6,000 mm |

- Enter horizontal `run_mm` and signed `fall_mm` per leg. Positive is downhill. Check every leg for shallow or excessive fall, including reversals hidden by a good average. The self-cleansing proxy uses Manning’s half-full velocity `(D/4)^(2/3) × √slope / 0.011 ≥ 0.6 m/s` with nominal bore `D` in metres. Confirm actual bore, discharge, loading, bends and stack ventilation separately.
- Allow the outside diameter, cover and deepest cumulative fall in the recess. The WC example needs `110 + 20 + 40 + 30 = 200 mm` within 220 mm. A positive `chase_mm` without recorded structural approval blocks release and adds no depth. Obtain the structural engineer’s approval for the specific detail before cutting.
- List distinct `cleanouts_mm` in ascending order, starting at 0. Check the last interval to the stack too. Review additional access at changes of direction. Water seals are at least 50 mm, rising to 75 mm for a floor trap or any `idle` fixture. Arrange replenishment between guest stays.
- Set `vent` to `open` or `aav` with `vent_at_mm` measured along the branch. For `none` use a null station and check the entire run. Verify local acceptance, air supply, access, positive-pressure relief and siphon risk. Confirm an air gap and enter `indirect: true` for condensate.
- The SVG scales each branch independently. Use the register for measurements.

### Kitchen and water service

Add simultaneous peak flows in L/s. Check both rated throughput and effective interceptor volume. In the example, `(0.30 + 0.20) × 60 = 30 L`. Removing the lid and basket in sequence needs the larger lift above the body, leaving `680 − 380 − 240 = 60 mm` spare. Verify actual drain-down peaks, approved retention time, grease storage, service access and maintenance frequency.

Usable reserve is occupants × daily litres per person × reserve hours / 24. The example provides 1,200 L for a 1,080 L requirement. Check the pump curve at the simultaneous demand. Use one equivalent bore and include the fittings once. The [EPA EPANET manual](https://nepis.epa.gov/Exe/ZyPURL.cgi?Dockey=P10113EM.TXT) discusses the limits of the Hazen–Williams water friction model.

```text
Q = flow_l_s / 1000                   D = pipe_id_mm / 1000
L = run_m + fittings_m                C = hw_c
friction_m = 10.67 × L × Q^1.852 / (C^1.852 × D^4.87)
TDH_m = static_lift_m + friction_m + max(1.5, rainshower_bar) × 100000 / 9806.65
```

At 0.6 L/s, 25 mm bore, 44 m equivalent length and C = 140, loss is 3.41 m. Static lift of 6 m and 1.8 bar at the shower require 27.76 m total. Verify the actual terminal requirement, typically screened here at 1.5–2.0 bar. The independent gravity path assumes an elevated header and the same equivalent pipe characteristics at `bypass_flow_l_s`. It checks a reduced service pressure with the booster off. Verify elevations, fallback demand, isolation, backflow protection, suction conditions and transient pressures separately.

## G50 · Grain-locked sheet cutting

Supply a `sheet` and a `parts` list. Stock defaults to 1,220 × 2,440 mm with 10 mm trim on each edge and 3.2 mm saw kerf. Use up to three decimal places in mm, up to 96 part types and 256 pieces per batch. The solver groups by `material` (`hpl` or `plywood`), `finish` (`oak`, `walnut`, `birch`, `plain`, `teak` or `ash`) and thickness. Run distinct batches for other stock differences.

1. Specify the length **along** the sheet grain and the width across it. Lock `front`, `end_panel`, `fascia`, `panel` and `plinth`. A false lock on a visible part is a finding. Only explicitly unlocked `back`, `shelf` and `carcass` blanks may turn by 90°. A locked blank that fits only when turned needs a revised seam or dimension. The minor dimension may never exceed 1,220 mm, even on wider custom stock.
2. For curved HPL, replace `width_mm` with a `bend` object. The outside length is `(radius_mm + substrate_mm) × angle_deg × π/180 + sum(tangent_tails_mm)`. The example has 80 mm inside radius, 18 mm substrate, 90° sweep and 100 + 180 mm leads. Its developed blank rounds up to **433.939 mm**. Use at least 65 mm inside radius for panels or 55 mm for plinths. Confirm laminate grade, grain, forming process, substrate and springback with the fabricator.
3. The guillotine solver compares long-edge and area orderings with alternative split directions. For repeated doors it also tries fronts first. It selects fewer sheets, then more adjacent matching fronts, then more reusable area. It reports the exact count for the chosen layout. Global optimality and a continuous pattern across separate sheets are outside the check.
4. Every cut partitions a free rectangle. Blade loss is charged between pieces, with only the remaining material charged at an edge. Gross area equals parts + saw paths + trim + all remaining rectangles. Utilization is blank area / gross area. Waste is its complement and includes reusable material. The inventory identifies the sheet and origin of every remainder and marks those fitting at least 150 × 300 mm in either orientation.
5. The example uses **five sheets** for 12 pieces, with 65.91% utilization and ten reusable remnants. SVG coordinates are millimetres from the top left of each stock rectangle. Arrows follow the grain, `R` marks a quarter turn and dashed boxes mark reusable stock. Print at 100% scale. In [OpenCutList’s CSV importer](https://docs.opencutlist.org/features/import) select comma separation and a millimetre model. Map Designation, Length, Width, Thickness, Quantity, Material and Tags. The file preserves original blank dimensions. Check axis orientation after import.

## G51 · Reconcile the schedule

Provide one to 64 measured room scopes and one schedule covering exactly those rooms. Each simple `polygon_mm` uses local XY pairs without a duplicate closing point. Number wall edges from zero in drawing order. A span starts at `offset_mm` along the selected edge. The browser edits the rectangular example. Python also checks non-rectangular rooms, multiple cabinets and traced polylines.

| Trade | Measurement basis | Example |
| --- | --- | ---: |
| Wall finish | Perimeter × height − verified apertures + reveals on both jambs and head, plus sill for windows | 36.652 m² |
| Waterproofing | Polygon floor + full shower spans × splash height + remaining perimeter × upturn + separate kerb faces | 20.88 m² |
| Skirting | Perimeter − verified door clears − cabinet wall contacts + exposed end returns | 12.9 m |
| Plaster ceiling | Full horizontal projection of the room polygon | 12.6 m² |
| L-box, cove and pelmet | Sum of surveyed path segments in each independent list | 6.4, 6 and 1.5 m |
| Electrical | One point per recorded position inside or on the room | 6 pcs |

An unverified opening blocks issue and contributes neither deductions nor returns. Place each rectangular cabinet’s back edge first, flush with a room wall. The gate measures all wall contacts, removes shared side lengths between neighbours, and compares `flush_mm` and `exposed_returns_mm` against the footprints within 0.1 mm. It uses the measured lengths in the schedule even if the recorded values differ. Overlapping cabinets, doors blocked by cabinets and paths crossing a concave room boundary fail input checks.

Set `wet` to null for dry rooms. The wet example uses 12.6 m² floor, 2.4 m of shower walls at 1.8 m, 12 m of remaining perimeter at 0.3 m and two kerb faces of 1.2 × 0.15 m. The splash and dry lengths are disjoint. This convention includes threshold continuity in the remaining perimeter. Confirm upturn transitions, openings and kerb faces in the project detail. Count each traced path once. Split scopes with different wall heights, ceiling voids or finish extents before comparison.

`difference = declared − measured`. Absolute drift is `100 × |difference| / measured`. With default thresholds, 2% passes, above 2% through 5% warns, and above 5% holds. A nonzero declaration against zero geometry is a hold with null drift (`N/A` in CSV). Both zero gives zero drift. Set `warning_pct` below `hold_pct` to change the thresholds. Findings on geometry remain independent of schedule drift.

## Project and repeatability

The [19-gate cockpit](studio_cockpit.html) assigns G49 and the G51 survey scope to the site and G50 to the kitchen or pantry. Each demo’s G51 schedule covers the illustrated room only. In a measured project, assign each trade scope once to the relevant space. G45 derives the coordination row. Review the [scoring rules](building-physics.md) and all holds before issue.

From a checkout, run `python -m scripts.build_craft_labs` and `python -m scripts.build_studio_cockpit` to rebuild the examples. `python -m scripts.benchmark_cockpit` measures twenty in-memory audits of each checked-in project after warm-up, rotating the order, retaining all checks and comparing every result with its reference. It exits 1 if any median reaches 120 ms.
