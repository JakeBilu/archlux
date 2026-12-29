# Landed site checks · G39–G42

These four checks use synthetic examples and measured geometry. **A passing result covers only the stated project limits and modelling assumptions.** Verify the applicable state rules, surveys, design actions, approvals and selected equipment before construction.

| Check | Interactive example | Input | Command |
| --- | --- | --- | --- |
| G39 | [Wet works](wetworks_lab.html) · [A3 SVG](wetworks.svg) | [Takeoff](examples/wetworks.json) | `archlux wetworks` |
| G40 | [Stairs and façades](facade_stair_lab.html) | [Stair, barrier and door](examples/facade-stair.json) | `archlux facade-stair-qa` |
| G41 | [Camera sightlines](cctv_poe_lab.html) | [Room, equipment and masks](examples/cctv-poe.json) | `archlux cctv-poe` |
| G42 | [Gate and driveway](entrance_gate_lab.html) | [Entrance and apron](examples/entrance-gate.json) | `archlux entrance-gate-qa` |

Open an HTML file locally, choose **Load clashes** and inspect the measurement register. **Export JSON** saves the measurements. Each matching CLI command accepts `--input` or `--demo`, `--json` and `--out-json`. Use millimetres unless a field indicates degrees, mass, pressure, area, power or air flow. Keep site records and private layouts outside the public repository.

```sh
archlux wetworks --input docs/examples/wetworks.json --out-svg out/works.svg --out-html out/works.html
archlux wetworks --check out/works.svg --json
archlux facade-stair-qa --input docs/examples/facade-stair.json --out-json out/stair.json
archlux cctv-poe --input docs/examples/cctv-poe.json --out-json out/coverage.json
archlux entrance-gate-qa --input docs/examples/entrance-gate.json --out-json out/entrance.json
archlux benchmark-studio --with-landed-suite --out-md out/site.md
```

The reports include `checks`, `violations`, `metrics` and `warnings`. A failure identifies the measured item and the required change. `PASS` exits 0. `CLASH` or `INVALID_SPEC` exits 1. Unreadable input or output also exits 1 and reports a diagnostic on standard error. In Python use `lint_wetworks_takeoff`, `lint_facade_stair_ubbl_qa`, `lint_cctv_poe_layout` and `lint_entrance_gate_qa` with `strict=False` to inspect a failed gate without raising an exception.

## G39 · Quantities and paired elevations

Plan X runs right and Y down from the top left. `width_mm` and `length_mm` bound the drawing. For each operation enter its start coordinates and actual work dimensions. The sheet is diagrammatic. Use the written dimensions.

- `areas` accepts `floor`, `screed`, `tiling`, `apron`, `cast_counter` and `brick_counter`. The last two require explicit booleans for both `tiling_workmanship` and `tile_supply`. A counter can include labour while excluding tile purchase. IN and OUT show these decisions independently.
- `walls` accepts `masonry`, `demolition` and `window_infill`. An axis of `x` or `y` sets the positive run direction. Provide a measured `length_mm` and `height_mm`. For window infill, enter `sill_mm` from finished floor to the bottom of the brick-up. Height is the infill itself. Measured zero is valid. An unknown sill blocks issue.
- Horizontal and vertical totals sum work operations, including stacked layers. They do not represent the area of the union of footprints. Each item reports m² and square feet using 304.8 mm per foot.
- The compiler allocates departure points, balances the two margins and orders orthogonal elbows. Line colour and dash pattern link each wall to its elevation. One page holds up to twelve plan operations and five elevations. Split dense or unreadable schedules across separate inputs.
- The compiler accepts a closed set of fields and trade names. The SVG contains the numerical takeoff in metadata for independent reconstruction. It rejects extra names, unknown fields, absent elevations and changed lettering. `--check` verifies the actual bounds and intersections against a fresh drawing. Preserve the original export for readback. A private survey can still be sensitive, even without labels.

The example contains five horizontal operations totalling 67.80 m² and three elevations totalling 28.12 m². The HTML print viewer restores a single A3 landscape page.

## G40 · Stair section, glass barrier and sliding door

The X axis follows the developed path of travel. Z is height above the starting floor. Enter one more riser than going per flight. The first nosing is at X = 0 and Z = the first riser. The landing follows the final riser. For a turn, unfold the next flight along the same travel axis and keep all levels on the original datum.

**Headroom** is the vertical difference between the pitch line and a soffit. Supply a continuous ceiling plus local slabs and beams using start and end distances and absolute soffit levels. Over each pitch and soffit overlap the difference is linear. Checking both endpoints finds the true minimum for these piecewise-linear profiles, even between nosings. The example’s lowest point is 2,195 mm at X = 1,540 mm.

| Project check | Tested value |
| --- | --- |
| Riser and going | At most 180 mm and at least 255 mm respectively |
| Comfort rule | 550–700 mm for twice the rise plus going |
| Flight and uniformity | At most 16 risers per flight and up to 3 mm full spread for either dimension |
| Handrail | 900–1,000 mm above the pitch |
| Headroom | 2,000 mm minimum, with a warning below 2,150 mm |

**Check the applicable law separately.** Malaysia’s Local Government Department explains that its [published UBBL is a model](https://jkt.kpkt.gov.my/2022/10/d-bm-609/). The [2021 amendment to by-law 106](https://jkt.kpkt.gov.my/wp-content/d/sites/default/files/2022-01/PEWARTAAN%20UKBS%201984%20SECARA%20G.N%20%28GAZETTE%20NOTIFICATION%29.pdf#page=144) changed 255 to 275 mm. [Model by-laws 106–110](https://jkt.kpkt.gov.my/wp-content/d/sites/default/files/2022-10/UKBS%201984%201C.pdf#page=53) call for uniform steps, 825–900 mm rails measured at nosings, a landing rail of at least 900 mm and different residential and non-residential landing rules. The `model_review` fields flag selected differences, including the residential 1,800 mm landing depth and 4,250 mm rise interval. A project pass can still carry these warnings. Confirm the gazetted state provisions and occupancy with the approving authority.

For the guard, enter the actual fall and the largest clear openings, including end and bottom gaps. The screen uses 1,100 mm for a balcony, 1,000 mm for a void and a 100 mm maximum gap. From 600 mm of fall, the barrier must use tempered laminated glass and PVB or SGP. The four example thicknesses are nominal overall build-ups. A thickness alone cannot verify the plies, retention after breakage, fixings or structural capacity.

For an exposed slider, select the heavy exterior profile and enter the governing section inertia **in mm⁴**. The lab uses cm⁴ and multiplies by 10,000 on export. Apply the site pressure in kPa over the tributary width, using `q = pressure × width / 1000` in N/mm. The [simply supported uniform-load model](https://courses.grainger.illinois.edu/tam251/fa2016/BeamDeflectionTables.pdf#page=3) gives `5qL⁴ / (384 E Ix)` at midspan with aluminium E = 69,000 N/mm². Compare with L/240 for laminated glazing and L/175 otherwise. The 0.75–1.20 kPa band is a project screen. Obtain the actual design pressures, support conditions and supplier test data. Verify the weather seals, sill rebate, open drainage path and the measured water-bar height above the drain invert against the specified head.

## G41 · Paired camera sightlines and privacy

Supply a simple room polygon without a repeated closing vertex. X goes right and Y up. Yaw increases counterclockwise from positive X. Pitch increases downwards from horizontal. Place optical centres inside the room. The example uses approximate horizontal fields of 100° for a 2.8 mm lens and 80° for a 4 mm lens. Supply measured `hfov_deg` and `vfov_deg` for the actual sensor. Without a vertical field the tool estimates one from a rectilinear 16:9 image.

- `pairs` contains zero-based indices. Both cameras must see the other optical centre through the horizontal and vertical cones and clear any intervening opaque prism. The example also checks opposing quadrants about the plan bounding-box centre. Mutual visibility is one anti-tamper measure.
- The wall check measures the fraction of horizontal field intercepted inside `clip_probe_mm`, 1,000 mm in the example. It partitions the cone at wall corners and probe-circle intersections. Over 3% fails. The plan tint uses lens-height obstructions.
- Each doorway uses a segment, an inward direction and three face targets at 15%, 50% and 85% of its width. Every target must be visible from a sufficiently frontal angle. The sample uses 1,600 mm face height and 50° maximum incidence. Face coverage and overlap use a separate 20 × 16 grid. The score is the percentage of passing checks. A high score never cancels an individual failure.
- Enter opaque walls as `occluders` with a polygon, base and top. Protected `bed` and `bathroom` prisms must remain outside active sightlines. Exposed `pet` and `aviary` zones require infrared and no white strobe. The cone also checks the swept horizontal disc of each fan and any pane exposed to active IR. Reposition, lower or shield the lens, then verify actual night conditions. See [Axis guidance on infrared reflections](https://whitepapers.axis.com/en-us/ir-reflections-in-dome-cameras).
- This is a geometric screening model. It uses target boundaries, angular subdivisions and vertical obstruction intervals. Partial-height occlusion, distortion, reflections and changing furniture can affect the actual image. Confirm privacy masks, purpose, permissions and usable facial detail on site. The lab loads no camera streams.

NVR dimensions are internal width, depth and height. Free volume subtracts the recorder envelope from the enclosure. A sealed shallow TV console fails. The thermal screen uses sensible heat balance with 1.2 kg/m³ air density and 1,005 J/(kg·K) heat capacity. Enter total heat dissipation, allowable temperature rise and measured through-flow. The sample needs 20.90 m³/h for 70 W and a 10 °C rise. Also verify recorder inlet temperatures, cable space, manufacturer ventilation requirements, PoE ports and the sum of peak camera loads.

## G42 · Finished gate opening, driveway and heavy entrance leaf

Measure `rough_opening_mm` between structural pier faces. Subtract the two actual finish build-ups, then compare the resulting clear width with the catalogue assembly and both side-fitting allowances. An order of 4,877 mm against 4,671 mm clear is **206 mm oversized**. With 15 mm fittings each side the full shortfall is 236 mm. A proposal to cut the RC pier always fails.

Measure `parking.center_x_mm` from the finished left pier. The parked bumper setback is bay depth less the front-wall gap and the sum of wheelbase and overhangs. The model uses two equal gate halves. For double swing it checks each circular sector. For a bi-fold or trackless bi-fold it follows two equal synchronised panels per half with the free end on the gate line. It checks maximum inward reach over the actual bumper width, half the leaf thickness and the specified buffer. Confirm the manufacturer's actual linkage, hinges and stopping position. A geometric clearance check does not cover crush protection, force limitation or electrical controls. See the [HSE guidance on powered gate safety](https://www.hse.gov.uk/work-equipment-machinery/powered-gates/safety.htm).

Enter `profile_mm` as increasing pairs of horizontal distance and level from road to porch. The model extends each end level horizontally. It interpolates straight grades, assumes fixed wheelbase with point contacts and places the flat underside one clearance distance normal to the axle chord. The solver evaluates changes of axle support, body ends crossing grade breaks and interior extrema. For every minimum it records the contact station, road and underside levels and both wheel locations. A zero or negative gap fails. The reported approach, breakover and departure angles describe the vehicle dimensions alone.

The sample sedan is 4,900 mm long and has a 135 mm clearance. The SUV preset is 5,100 mm long and has 155 mm clearance. The preset does not account for passengers, tyre deflection, steering, suspension travel, body accessories or a nonuniform undertray. Allow a real operating margin and verify the vehicle and surveyed profile.

For the entrance door, the leaf mass is area times measured areal mass plus hardware. The static gravity moment in N·m is `mass × 9.80665 × (half width − pivot offset) / 1000` with dimensions in mm. That is the support bending demand. Opening effort and closer torque require separate data. Enter the tested rating of the **complete set**. A pivot needs a paired floor and header assembly rated at least 150 kg and at least the measured mass. The alternative is five or more heavy ball-bearing hinges. Both systems need adequate moment rating and structural jamb and lintel anchorage.

Obstacle bounds are `[left, bottom, right, top]` from the support axis. The leaf sweeps counterclockwise from positive X. Its heel sweeps the opposite sector. Obstacles expand by half the leaf thickness along both coordinates for a conservative clearance check. Switching the example to edge hinges extends the reach and brings the shoe cabinet into the sweep.

## Reproducibility

Run `python -m scripts.build_craft_labs` to regenerate the standalone construction and site labs, synthetic inputs and checked sample drawings. The [studio benchmark](studio-benchmark.md) accepts either set of fixtures independently. All site calculations and drawing exports run locally.
