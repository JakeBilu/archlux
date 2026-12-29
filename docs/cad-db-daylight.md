# CAD, distribution boards and daylight

Start with the [CAD lab](dxf_cad_lab.html), [distribution board lab](db_panel_lab.html) or [daylight lab](daylight_glare_lab.html). All calculations and downloads run locally. The [Studio Cockpit](studio_cockpit.html) brings the three gates into a 16-row review. For complete project inputs, see the [manifest guide](building-physics.md#g45--multi-room-manifest).

```sh
archlux dxf-cad --input docs/examples/dxf-cad.json --out-dxf out/plan.dxf
archlux dxf-cad --check out/plan.dxf --out-json out/drawing.json
archlux db-panel --input docs/examples/db-panel.json --out-json out/board.json --out-csv out/board.csv --out-svg out/board.svg
archlux daylight-glare --input docs/examples/daylight-glare.json --out-json out/daylight.json
archlux benchmark-studio --with-design-suite --out-md out/design.md
```

Use `--demo` for a synthetic case or `--json` for the full result on stdout. A blocking finding returns exit 1. A complete board or daylight study can still export evidence of a clash. A failing drawing cannot replace a checked DXF.

## G46 · Architectural drawing

[Plan measurements](examples/dxf-cad.json) · [Checked DXF](examples/dxf-cad.dxf)

Coordinates are 1:1 modelspace millimetres. The [Autodesk header reference](https://help.autodesk.com/cloudhelp/2017/ENU/AutoCAD-DXF/files/GUID-A85E8E67-27CD-4C59-BE61-4DC9FADBE74A.htm) identifies `AC1027` as the 2013 format, readable in 2018 applications. `$INSUNITS=4` denotes millimetres. The file uses ASCII group pairs and [native UTF-8 strings](https://ezdxf.readthedocs.io/en/stable/dxfinternals/fileencoding.html). The bilingual MTEXT style names `msyh.ttc`. Supply a compatible CJK font on the viewing workstation. No typeface is embedded.

| AIA-style layer | Geometry |
| --- | --- |
| `A-WALL`, `A-COLS`, `A-GLAZ` | Closed lightweight polylines for walls, columns and glazing |
| `A-DOOR` | Open leaf and 90° arc from the hinge |
| `A-JOIN-BASE`, `A-JOIN-UPPR` | Unfilled counter, sink and hob outlines, dashed overhead cabinetry |
| `A-FURN` | Furniture, focal objects, seats and front vectors |
| `M-ELEC` | Electrical reference points |
| `A-ANNO-DIMS`, `A-ANNO-TEXT` | Dimension lines, ticks, decimal labels and English/Chinese room tags |

- Use rectangles `[xmin, ymin, xmax, ymax]` or four ordered, convex XY corners. Supply actual wall pieces around openings. For an `ArchitecturalPlan`, `plan_to_dxf_spec` converts metres to millimetres, cuts collinear openings, chooses room tags from approved types and discards project titles and names.
- A signed door sweep selects its opening direction. A seat uses `front_deg` counterclockwise from +X and a zero-based `focus` index into `fixtures`. The front must lie within 60° of the table or TV. The canonical adapter treats `rot_z_deg` as the +X front bearing and associates the nearest same-room table or TV. Unpaired seats remain unmarked furniture. Review these conventions and supply explicit bearings and targets for a fabrication check.
- Check the base worktop at 850 mm and the overhead underside at or above 1,400 mm. The overhead linetype must resolve to `DASHED`. Layer visibility in the browser also controls the initial on/off state in the file. Hidden geometry remains in the audit.
- Dimension strings use explicit lines, ticks and centred MTEXT. Each `chain` declares an axis, starting coordinate, baseline, side, segments and master. The reader remeasures segment lengths, label values, station continuity and tick centres. Each tolerance is inclusive at 0.05 mm. A matching total cannot excuse two incorrect labels.
- Text clearance uses conservative glyph envelopes, spatial buckets and actual line and circular-arc intersections. The viewer’s fonts may have different advances. Check final plots on the receiving system.

The standard-library reader accepts the emitted tagged dialect. Preserve the `ARCHLUX` XDATA relationships, modelspace ownership, layers and supported entity types when exchanging files. Arbitrary third-party DXFs, transformed text or exploded tags require separate CAD review. The existing `cad-bq` command continues to produce its earlier R2000 output.

## G47 · Distribution board

[Panel measurements](examples/db-panel.json) · [Schedule SVG](examples/db-panel.svg) · [Circuit CSV](examples/db-panel.csv)

Use these calculations for coordination. A competent electrical designer must establish the permitted supply, verify current local rules, confirm device and cable data, and check fault current, selectivity, earthing, bonding, disconnection, harmonics, surge protection and enclosure heating before issue.

### Supply and maximum demand

Choose `single_63`, `single_100`, `tpn_60` or `tpn_100`. These are example ratings. The model uses 230 V line-to-neutral and 400 V line-to-line. A single-phase estimate above 12 kVA triggers a supply review even on a nominal 100 A board. Confirm the actual service and declared demand using [TNB’s supply handbook](https://www.mytnb.com.my/-/media/Project/TNB/myTNBportal/Documents/Residential/Get-Electricity/ESAH-Complete-version-31.pdf#page=32).

- Single-phase current is real watts divided by `230 × power_factor`. A balanced three-phase load uses `√3 × 400 × power_factor`. The larger of this current and `rated_a` governs. EV profiles also apply their nominal current floor. The design current `Ib` governs branch protection before diversity.
- Residential demand is calculated within each phase. Lighting contributes 66%. General power uses the first 10 A plus half the remainder. Cooking uses the first 10 A plus 30% of the remainder and 5 A for an integrated control socket. Standard socket circuits keep the largest and 40% of the rest. Instantaneous water heaters keep the two largest and 25% of the rest. Storage heaters, cooling, pumps, submains and EVs retain full demand. These are screening assumptions based on the [household diversity table](https://www.st.gov.my/contents/files/policies/nocategory/2024-12-19/Electricity%20Regulations%201994.pdf#page=215).
- The commercial example uses simultaneous operation. A documented `utilisation` factor from 0.1 to 1 can reduce intermittent socket, power or cooking demand. A reduction prompts review. It never reduces EV design current.
- `phase` 0 permits reassignment. Values 1–3 lock single-phase circuits. Every three-phase circuit appears on all three lines. Largest-first assignment is refined by moves and exchanges, prioritising overload and excessive spread. Spread is `100 × (maximum − minimum) / mean`. A large fixed load can make the 10–15% project limit infeasible. The engine reports the remaining clash.
- The example uses 33.31 kW connected and about 30.52 kVA diversified demand. The busbar is checked against the full connected current on each phase and the incoming protective rating. The main switch and Type 2 SPD use two poles on 1P or four on TPN.

### Protection and cable runs

The schedule checks general branches and splash-protected sockets in otherwise dry locations at 30 mA. Use `wet`, `bath` or `pool` for wet conditions, which require a 10 mA check. Do not classify a wet floor as a general socket location. Confirm the location with [Electricity Regulations 1994, regulation 36](https://www.st.gov.my/sites/default/files/2026-02/Electricity-Regulations-1994.pdf#page=47).

Select `ev_7` (7 kW, 1P, 32 A), `ev_11` (11 kW, 3P, 16 A) or `ev_22` (22 kW, 3P, 32 A). Each needs a dedicated circuit and individual residual protection. Enter Type B or Type A with verified built-in DC detection of at most 6 mA. The value zero means no detector. See the [Energy Commission EV guidance](https://www.st.gov.my/apakah-perlindungan-elektrik-utama-yang-diperlukan-untuk-evcs) and [IEC-based charging design guidance](https://www.electrical-installation.org/enwiki/EV_charging_-_electrical_installation_design).

Use `rccb: null` for an individual RCBO or an index into `rccbs` for a shared RCCB plus branch MCB. The rail model assumes full-width devices. MCBs occupy 1 or 3 ways, RCBOs and RCCBs 2 or 4. Each device stays on one rail. The 24-way example has two 12-way rails. Other enclosures use 18-way rails. Leave at least 20% of the nameplate positions spare and verify actual vendor widths. The 40-module example requires 54 ways. The 52-module extended case requires 72.

Select the actual installation method. The examples assume B2 multicore copper in conduit or trunking in air. The [Energy Commission domestic guide](https://www.st.gov.my/ms/contents/files/download/101/Garis%20Panduan%20Pendawaian%20Elektrik%20Pepasangan%20Domestik.pdf#page=67) and the [IEC-based sizing guide](https://www.electrical-installation.org/enwiki/General_method_for_cable_sizing) explain installation and correction factors. Check the applicable edition of MS IEC 60364-5-52 and manufacturer data.

- Choose 1.5, 2.5, 4, 6, 10, 16 or 25 mm². The two- and three-loaded-conductor tables are separate. Correct the 30 °C rating by the temperature and grouping factors. At 35 °C the multipliers are 0.94 for PVC and 0.96 for XLPE. Between temperatures, the next warmer tabulated value is used.
- Check `Ib ≤ In ≤ Iz` with `In` the protective rating and `Iz` the corrected cable capacity. The minimum area is the first listed section satisfying capacity and voltage drop with that breaker. A blank means the combination needs review.
- Use the one-way run in metres and include the upstream drop. The [steady-load calculation](https://www.electrical-installation.org/enwiki/Calculation_of_voltage_drop_in_steady_load_conditions) uses a conservative copper resistance of `23.7 / area` Ω/km and reactance of 0.08 Ω/km. The screening limits are [3% for lighting and 5% for other loads](https://www.electrical-installation.org/enwiki/Maximum_voltage_drop_limit).

Check `Board_result` in the CSV as well as each branch. A branch can pass while the enclosure or supply fails.

## G48 · Equatorial sun and daylight

[Daylight measurements](examples/daylight-glare.json) · [Interactive heatmap](daylight_glare_lab.html)

The default room is 5,400 × 4,600 × 3,000 mm at 1.5° N. X points east and Y north. The window offset increases along X for north and south openings, and along Y for east and west. Supply true bearings clockwise from north. A screen’s azimuth points out of its display face. A pillow is horizontal.

### Time and geometry

- Use `solar` for local apparent solar time. Use `civil` for clock time with longitude east and UTC offset. The example uses 103.75° E and UTC+8. Date, equation of time and longitude determine where noon falls on that clock. The geometric solar position uses the Julian date and Meeus-style solar terms without atmospheric refraction. See [NOAA’s calculation notes](https://www.gml.noaa.gov/grad/solcalc/calcdetails.html).
- At solar noon on 21 June 2026 the sun is about 68.06° above the northern horizon. On 21 December it is about 65.06° above the southern horizon. Test both seasons and the low east and west sun.
- Each side window has a sill, head, full-width horizontal overhang and vertical gap above the head. Rays clear the shade and project onto the floor and workplane. The resulting polygon is clipped to the room. A skylight uses the intersection of the projected top and bottom openings. A deep shaft can block the beam entirely.
- Visible transmission, `vt`, is distinct from the cooling model’s SHGC. Override each example glazing factor with measured product data. The drawn sheer uses a simple 0.18 multiplier. Confirm actual fabric transmission and scattering.

### Illuminance and glare

The default workplane is 750 mm above the floor. The solver centres stations on a 500 mm grid and weights the edge cells to account for the full room area. The downloadable grid contains direct, sky, bounce and total lux, daylight factor and sampled hours. The aperture outlines and targets are drawn separately from the cell centres.

The two sky inputs are reference illuminances in lux. Above the horizon the diffuse value scales with the square root of the sun’s up component. A simple air-mass attenuation reduces direct normal light at low angles. Both are zero at night. The model combines a direct beam with a diffuse CIE overcast distribution for design comparisons.

- The sky integral evaluates projected solid angles through each visible opening. Relative sky luminance varies with altitude β as `1 + 2 sin β`. The integral is normalised to the diffuse horizontal illuminance. The daylight factor excludes direct sun. See the [daylight-factor calculation reference](https://energyplus.readthedocs.io/en/stable/guides/engineering-reference/7.2-daylight-factor-calculation.html).
- A rectangular shaft has a well cavity ratio `2.5 × depth × perimeter / area`. Diffuse transmission uses the [EnergyPlus lightwell efficiency fit](https://energyplus.readthedocs.io/en/stable/guides/engineering-reference/7.6-daylighting-devices.html). Direct transmission is traced geometrically through the two rims.
- For one diffuse bounce, the solver assigns the direct flux reaching the floor to that finish and the remaining intercepted flux to the walls. Diffuse incident flux is shared equally. It spreads the reflected flux over the room surface area. Reflectances above 0.76 trigger a finding and are capped for the estimate.
- G48 compares the area-weighted median with a user-selected 150–300 lx target. A separate test uses direct illuminance at each target centre, elevation and surface normal. Over 2,500 lx triggers a glare finding. For a side-window hit, `shade_depth_mm` is the grazing projection. Test a greater depth and rerun. Also consider lower-VT glass, sheers or a roof diffuser as appropriate.

The seasonal screen samples the midpoint of each hour between 08:00 and 18:00 on the 21st of every month, weighted by days in the month. The **sDA proxy** reports the area with at least 300 lx for half the sampled hours. The **ASE proxy** reports the area above 1,000 lx of direct sun for more than 250 hours. Both are informational. A pass at one hour can coexist with high seasonal exposure. The model excludes nearby buildings, site obstructions, internal partitions, specular reflections, weather files and glare probability. For annual assessment, follow [ANSI/IES LM-83](https://ies.org/products/approved-method-ies-spatial-daylight-autonomy-sda-and-annual-sunlight-exposure-ase/) with project-specific geometry and weather data.

## Project scope

In `audit-project`, put `G46` and `G47` under the site or service space and `G48` in its measured room. G45 checks the daylight envelope against the cooling or acoustic geometry. Each discipline can still block issue independently. The browser’s master-dimension, enclosure and shade choices use results from the corresponding Python audits. Export the manifest to repeat them locally.

Regenerate the examples from a checkout with `python -m scripts.build_craft_labs` and `python -m scripts.build_studio_cockpit`. Both builders use the same synthetic inputs as the command line.
