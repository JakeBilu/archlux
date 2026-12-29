# Roof, fire and structural design screens

**Early design screening only.** Obtain endorsement from a Professional Engineer (PE), Principal Submitting Person (PSP) and Bomba as applicable. Confirm the adopted state by-laws and local authority (PBT) submission route. A passing screen grants no approval to build, demolish or occupy. Each example is synthetic.

| Gate | Workbench | Input | Drawing | Register |
| --- | --- | --- | --- | --- |
| G52 | [Roof drainage and PV](roof_stormwater_pv_lab.html) | [Catchments](examples/roof-stormwater-pv.json) | [Roof plan](examples/roof-stormwater-pv.svg) | [Flows and solar](examples/roof-stormwater-pv.csv) |
| G53 | [Fire escape](fire_egress_lab.html) | [Network](examples/fire-egress.json) | [Escape routes](examples/fire-egress.svg) | [Room checks](examples/fire-egress.csv) |
| G54 | [Structural changes](structural_screening_lab.html) | [Wall and slab measurements](examples/structural-screening.json) | [Load patches](examples/structural-screening.svg) | [Structural register](examples/structural-screening.csv) |

```sh
archlux roof-stormwater-pv --input docs/examples/roof-stormwater-pv.json --out-svg out/roof.svg --out-csv out/flows.csv
archlux fire-egress --preset office --out-json out/office.json --out-svg out/routes.svg
archlux structural-screening --input docs/examples/structural-screening.json --out-csv out/load.csv --out-json out/changes.json
archlux benchmark-studio --with-safety-suite
archlux audit-project --preset semi-d --out-html out/readiness.html
```

Each lab works offline. Edit a slider or type a value. **Load clashes** provides a negative control. **Export JSON** saves measurements accepted by `--input`. The CLI’s `--out-json` saves the full audit. Each command accepts `--demo`, `--json`, `--out-svg` and `--out-csv`. Review drawings and tables remain available on a hold. Invalid input produces no drawing or table. Check the current exit code before using earlier files. Exit 1 indicates a hold or invalid data. The last CSV column records the overall gate outcome.

## G52 · Drainage and photovoltaics

### Study storm and catchments

The [Department of Irrigation and Drainage’s MSMA 2nd edition, Chapter 4](https://www.water.gov.my/jps/resources/MSMA2ndEdition_august_2012.pdf#page=117) describes short-duration roof rainfall, wind exposure, sizing charts and overflow provision. Obtain local intensity-duration-frequency data for each application. MSMA uses a five-minute design duration in the usual case, with a 20-year recurrence interval for eaves and 100 years for box gutters. ArchLux applies one study intensity to every zone. Run distinct cases if the applicable storms differ. The examples use a 200–300 mm/h study range. Replace their intensities with verified local design inputs.

Enter separate rectangular roof plans in mm, the net exposed vertical area in m² and the downstream gutter and outlets. Use the critical wind direction. For this single-slope model, `effective area = width × run / 1,000,000 + 0.5 × wind_wall_m2`. With a roof runoff coefficient of one, `Q = intensity_mm_h × effective area / 3600` in L/s. The main roof has 116 m² effective area and receives 8.056 L/s at 250 mm/h. The glazed canopy adds 0.667 L/s to the total and drains independently.

- **Gutter.** Use the shallowest section. Working depth excludes the entire freeboard. With width `b` and working depth `h` in metres, `A = bh`, `R = A/(b+2h)` and `Q = 1000 A R^(2/3) √slope / n`. Check a straight box gutter with constant fall between 1:200 and 1:40. Allow 200 mm residential or 300 mm commercial base width. Eaves fall is at least 1:500. The study reserves 50 mm of box freeboard or 25 mm at the eaves.
- **Pipe.** The indicative inlet is `1000 × 0.62 × area × √(2gh)` in L/s with SI dimensions. Require half a bore of head and cap flow at `1000 × area × 1.5` per pipe to screen vertical duty. Use the lower result. Check manufacturer charts, real throat geometry, bends, debris, sumps, air entrainment and downstream backwater separately.
- **Emergency overflow.** A concealed box needs independent external discharge even with multiple outlets. Close one downpipe. Design for the larger of its equal runoff share or the shortfall after the remaining outlets. The scupper must fit above working depth and below the rim. Available head is the smaller of clear opening height and level to 20 mm below the rim. The free-discharge proxy is `1700 × width × head^1.5` L/s in metres. The example passes 11.243 L/s with a blocked water level of 218 mm in a 250 mm gutter. Verify every independent sump, overflow route, ponding load and spill destination. The model assumes hydraulic connection within one catchment.
- **Covering.** Starting pitch screens are 3° for metal sheet, 17.5° for tiles and 5° for polycarbonate or glazed skylights. Check product-specific laps, span and minimum pitch. Provide at least 150 mm flashing at an abutment in this study.

### PV layout

X runs along the ridge. Y increases toward the eave. Set `pv` to null for an unoccupied roof. Each array uses projected module length `length × cos(tilt)` with plan gaps, rectangular skylights `[x, y, width, length]` and valley segments `[x1, y1, x2, y2]`. Each projected panel must clear every edge and valley by at least 600 mm. The skylight buffer also starts at 600 mm. Increase either for actual access and shadows. Confirm fire access with Bomba. [KPKT’s solar planning guidance, section 7.4](https://www.kpkt.gov.my/kpkt/resources/user_1/MENGENAI%20KPKT/PEKELILING/2025/PK_KSU_KPKT_BIL.4_2025_GP_PEMBANGUNAN_LADANG_SOLAR.pdf#page=49) points designers to the applicable rooftop PV fire guidance. These dimensions are internal checks.

At the example latitude of 1.5° N the self-wash screen starts at 10°. Use the location and orientation to obtain **plane-of-array** equivalent sun hours. The entered hours already account for that exposure, so latitude is recorded without a second angular correction. The annual proxy is `installed kWp × hours/day × 365 × performance ratio`. Twenty-one 510 W modules give 10.71 kWp and about 13,111 kWh/year at 4.3 hours/day and 0.78 performance. Confirm shading, losses and irradiance separately. Module plus mounting mass divided by projected module area gives 13.72 kg/m² in the example. Check actual rail reactions, wind uplift, waterproofing and supporting members with the PE.

## G53 · Fire escape and life safety

Model one storey or fire compartment at a time. [Negeri Sembilan’s gazetted UBBL amendments, by-laws 165, 172, 174 and 194 and the Seventh Schedule](https://jkt.kpkt.gov.my/wp-content/uploads/2025/11/NEGERI-SEMBILAN-UKBS-1984-PINDAAN-2021-N.S.P.U.14.pdf#page=211) provide a comparison. Actual state rules, premises classification and exceptions require confirmation. The homestay comparison uses hotel distances. The landed row is a conservative internal screen.

| Study | Ordinary travel | Sprinklered travel | Single direction |
| --- | ---: | ---: | ---: |
| Landed dwelling | 30 m | 45 m | 15 m |
| Homestay | 30 m | 45 m | 15 m |
| Office | 45 m | 60 m | 15 m |

1. Trace a connected orthogonal network in `nodes_mm` and `links`. Use zero-based waypoint indices. Mark each bend, intersection, remote occupied point, stair approach, exit and device. Include the actual route around obstructions. Limit each model to one plane, 96 waypoints and 160 links. A stair node marks a landing. Model the protected stair and final discharge separately. The engine cannot identify an omitted room or an untraced obstruction.
2. Room load is the larger of declared people and rounded-up area load. Allow 10 m²/person for office and kitchen, 20 for sleeping and living areas, 1.5 for a meeting room and at least two people per bedroom. Hallways add only declared occupants. The office example has 150 m² of office space and a 7.5 m² meeting room, giving 20 people at level 3.
3. Only the landed study below 30 people on levels 1–2 allows one exit. Other examples require at least two. Identify the same downstream stair or discharge with the same `route_group`. The independence check requires distinct groups and 5 m conservative clear separation, subtracting both door half-widths from centre distance. Model usable, unlocked, protected exit approaches. The preliminary clear width is 850 mm for landed and 900 mm otherwise. At 50 people the screen requires outward swing. It compares aggregate group width with 550 mm per started 100 people. These simplifications do not verify stair capacity, actual fire separation, accessibility or cumulative discharge.
4. Shortest walks follow the network. The furthest location between endpoints is included. Two routes that rejoin share a common path through their last common node. The model compares deterministic shortest paths to independent exit pairs and measures the walk to the last shared node for each pair. It uses the earliest genuine split. Check alternate paths manually when several routes have equal length. Sprinkler credit changes the two-way travel limit only. KELUAR signs and emergency luminaires are required at exits, bends, junctions and stairs. A serviced ABC extinguisher must be within 15 m walked reach in this study. Confirm hazard class, rating and medium separately.
5. Check kitchen heat alarms and photoelectric smoke alarms elsewhere, including bedrooms and halls. Require interconnected detection and at least one unit per started 30 m² for heat or 60 m² for smoke. Verify actual obstruction, spacing and coverage. Each bedroom must show an operable rescue opening, a safe destination, both clear dimensions at least 450 mm, area at least 0.33 m² and sill at most 1,100 mm. These screening dimensions use the [English Approved Document B dwelling comparison, paragraph 3.6](https://assets.publishing.service.gov.uk/media/67d02386f5aaff610c9f5f06/Approved_Document_B__fire_safety__volume_1_-_Dwellings__2019_edition_incorporating_2020_and_2022_amendments.pdf#page=30). A window never counts as a storey exit. Review the rescue height and safe access with Bomba.

## G54 · Removing masonry and checking suspended loads

This gate flags changes for review. It cannot establish whether an existing wall is load-bearing, choose a beam section, authorize cutting near a column or establish an allowable slab load. Confirm actual permits with the PBT. For example, [Putrajaya’s building-control guide](https://www.ppj.gov.my/storage/prosedur/164/164.pdf#page=7) describes submission material for party-wall changes.

### Wall intervals and lintels

Enter the length of each independent baseline. Use increasing pairs of millimetre stations for `voids_mm` and `removals_mm`. Each new opening adds its clear span to the removal interval union. Existing voids are excluded from both existing masonry and demolition. A repeated cut is counted once. Enter the surveyed stations of the nearest structural faces in `pier_faces_mm`. An empty list declares that no structural face intersects this baseline.

Report demolition / existing masonry both including and excluding party walls. In the example, 2,700 mm removed from 17,100 mm gives **15.79%** overall. Excluding the 4,000 mm shared wall gives **20.61%**. Hold for PE and municipal PBT submission when either ratio reaches 25%, a cut comes within 300 mm of a pier face, a party-wall nib changes or load-bearing masonry is disturbed. `major_pct` may tighten the study threshold. Smaller changes may still require approval.

Measure lintel top from finished floor. Clear soffit height is top less depth and must be at least 2,100 mm for the screen. Check each seat and the uninterrupted support behind it. Adjacent lintels cannot share the same bearing length. Keep at least 300 mm of stable return at either end. The preliminary comparisons are 200 mm bearing and span/12 depth for reinforced concrete, 150 mm bearing and span/20 depth for steel. Steel spans above 2,400 mm also use 200 mm seats. Confirm the load path, actual pier and masonry strength, reinforcement, corrosion and fire protection, lateral stability and temporary shoring with the PE.

### Slab additions

Each load uses a rectangular support footprint `[x, y, width, length]` in mm, dry mass, water volume, occupants and any verified removed mass on the same footprint. Use the actual bearing area. Model individual pads separately if warranted. The example includes an island and a freestanding bath. Other options include timber and cement platforms, skylight kerbs, aquaria and jacuzzis.

```text
Net force (kN) = (dry kg + water L × 1 kg/L + users kg − removed kg) × 9.80665 / 1000
Added pressure (kN/m²) = net force / support footprint area
```

The slab check combines positive additions at every footprint overlap. Removing mass elsewhere gives no relief at a heavy patch. The receipt includes the signed total, the local peak, contributing items and the governing rectangle. A 265 kg net bath over 1.9 m² gives **1.368 kN/m²**. The internal reference envelopes are 1.5 kN/m² for residential floors, 2.5 for offices and 0.75 for roof studies, capped further by the entered allowance. Exceeding this on a suspended slab gives **HOLD FOR PE VERIFICATION**. These comparisons cannot allocate unused live load to new permanent work. Verify code combinations, local reactions, bending, shear, punching, support, deflection and foundation effects independently. A ground-supported declaration skips only this suspended-floor comparison.

## Project integration

All three example manifests place G52–G54 at site level. The [25-gate cockpit](studio_cockpit.html) offers one controlled change per new discipline. Try blocking the scupper outlet, locking the second exit or reducing lintel depth. Export the manifest and rerun `archlux audit-project --input project.json`. Check every finding even where a percentage score looks high.

Regenerate the three standalone labs and their examples with `python -m scripts.build_craft_labs`, then the cockpit and manifests with `python -m scripts.build_studio_cockpit`. Run `python -m scripts.benchmark_cockpit` for twenty timed, deterministic audits per project after warm-up.
