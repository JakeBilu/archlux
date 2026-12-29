# Access, stair fabrication and handover

These are **site screening tools**. Confirm the applicable standards, actual user needs, substrate, fixtures and signed site evidence with the responsible professionals. A passing result cannot certify accessibility, structural adequacy, electrical safety or contractual completion. The examples are synthetic. Keep private survey records outside the public tree.

| Gate | Offline lab | Editable measurements | Review drawing | Register |
| --- | --- | --- | --- | --- |
| G55 | [Barrier-free access](accessibility_lab.html) | [Rooms and ramp](examples/accessibility.json) | [Turn clearances](examples/accessibility.svg) | [Room schedule](examples/accessibility.csv) |
| G56 | [Stair fabrication](staircase_lab.html) | [Slabs and treads](examples/staircase.json) | [1:1 section](examples/staircase.svg) | [Tread schedule](examples/staircase.csv) |
| G57 | [Handover closeout](handover_punchlist_lab.html) | [Plan and pins](examples/handover-punchlist.json) | [1:1 pin plan](examples/handover-punchlist.svg) | [Retest evidence](examples/handover-punchlist.csv) |

## Reproduce a review

```sh
archlux accessibility --input docs/examples/accessibility.json --out-svg out/access.svg --out-csv out/access.csv
archlux staircase --input docs/examples/staircase.json --out-svg out/flight.svg --out-csv out/treads.csv
archlux handover-punchlist --input docs/examples/handover-punchlist.json --out-json out/review.json --out-svg out/pins.svg --out-csv out/retests.csv
archlux audit-project --preset semi-d --out-html out/readiness.html
archlux benchmark-studio --with-handover-suite
```

Each standalone lab runs locally. Change a slider or type a measured value. **Load clashes** demonstrates failures. **Reset** restores the example. **Export JSON** saves an input for the command line. The CLI’s `--out-json` saves the full audit. Use `--demo` for an example without an input file. The lab edits selected example measurements. Use the JSON schema shown by its export to change the number of rooms, treads or pins.

A `WARN` keeps an advisory visible. A `HOLD` returns exit code 1 and still permits issue of the marked review sheet and CSV. An `INVALID_SPEC` returns 1 and issues no new drawing or table. Check the status before opening any earlier files at those paths. The last CSV column gives the complete gate result. Comparisons use unrounded measurements. Drawing and table values display up to three decimal places. Full-size sheets map each viewBox unit to one millimetre. Print at actual size or tile the sheet and check a known dimension before use.

## G55 · Barrier-free access

Compare the study with the current MS 1184 and ISO 21542 requirements for the project. [Putrajaya’s submission checklist](https://osc.ppj.gov.my/form/17) identifies the local accessibility documents. The [KPKT universal design guide](https://jkt.kpkt.gov.my/wp-content/d/sites/default/files/2022-02/Lampiran_GP_Universal_Design.pdf#page=19) gives context for ramp slope, width and edge protection. These references inform the review. The following project settings are screening assumptions.

1. Enter up to 32 rectangular rooms in millimetres. Each room starts at the top left. X increases to the right and Y into the room. `turn_mm` is the proposed centre. `fixtures_mm` contains `[x, y, width, depth]` rectangles. Measure the available radius to the closest wall, fixture, folded seat or inward door sweep. For a rectangle this is the Euclidean distance to its nearest point, including a corner. The available diameter must reach 1,500 mm. The schedule’s margin is radial. Check route continuity, manoeuvring and side transfers separately.
2. Put the door on the top wall. Measure the installed clear width after hardware. Below 850 mm holds, 850–899 mm advises review, and 900 mm is preferred. Allow 900 mm unobstructed inside the entry. Inward leaves sweep a quarter-circle from the left jamb. Bathrooms and toilets require a sliding or outward leaf and outside emergency release. Check the outside swing on the adjacent plan. Use a flush threshold where possible. Any rise requires a bevel. The study cap is 12 mm, or 20 mm at a declared existing entry. Verify the real transition profile.
3. A `bathroom` includes a shower. Use `toilet` with `shower` set to `null` for a WC without one. A `bedroom`, `office` or `corridor` uses null wet records. Mount the seat on the right wall at `seat_y_mm`. Check the deployed footprint separately from the folded obstruction. The screen uses 450–480 mm seat height, at least 400 mm depth, a folded projection no greater than 150 mm and verified backing. Provide a handheld shower with holder and mixer 800–1,100 mm above finished floor.
4. Provide a supported L grip or paired horizontal and vertical bars. Compare grip diameter with 35–45 mm and clear knuckle space with 50–75 mm. The horizontal grip is at least 600 mm long and 700–850 mm high. The vertical grip starts at or below that height and reaches at least 1,200 mm. Confirm individual reach, anchors and proof of load resistance.
5. Use the installed wet pendulum reading, with 36 PTV as the minimum. The [HSE slip assessment guide](https://www.hse.gov.uk/pubns/geis2.pdf#page=3) distinguishes wet pendulum performance and barefoot test conditions. Require product class R10 or higher for the WC, R11 or higher for a shower and **independent wet barefoot evidence**. An R class alone cannot establish barefoot suitability.
6. Set `ramp` to `null` only for a level approach. Otherwise compare horizontal run divided by rise with 12 or more. The example’s 1,950 mm run and 150 mm rise give 1:13. Require at least 1,200 mm clear width, two level landings each at least 1,200 mm long, and 100 mm upstands at both exposed edges. Check run limits, intermediate landings, drainage and handrails locally.

## G56 · Stair fabrication

Use one measured flight of 2–40 rises. Check the [G40 stair envelope](landed-site.md) for headroom and applicable local requirements. [Approved Document K](https://www.gov.uk/government/publications/protection-from-falling-collision-and-impact-approved-document-k) provides an international comparison for stairs and guarding. The workshop limits below remain project screens.

- **Finished levels.** Enter each structural rise to a tread and the final rise to the upper slab. Reconcile their sum with the independent `rough_height_mm`. At each station, finished level equals accumulated raw rise plus local finish minus the lower floor build-up. Difference successive levels, starting at zero. The example’s first rise is `180 + 15 − 30 = 165 mm`. Its last is `160 + 20 − 15 = 165 mm`. A 2 mm patch on one tread increases one rise and reduces the next by 2 mm. The resulting 4 mm spread exceeds the default 3 mm allowance.
- **Uniformity and stride.** Compare the maximum minus minimum for each of the finished rises and goings, including end conditions. Choose a limit of 3–5 mm. Screen each rise at 100–180 mm, going at 250 mm or more and Blondel stride `2R + G` at 600–640 mm. The landing uses the last approach going for its stride without adding horizontal length.
- **Radial winders.** Supply exactly one of a straight `going_mm` or `winder`. Measure straight goings between nosings. A radial tread uses `(inner_radius_mm + walkline_mm) × angle_deg × π / 180`. Its narrow arc must reach 100 mm. Locate the walkline 300–500 mm from the narrow end, within the inner half. The example’s 245 mm inner radius, 300 mm offset and 30° sweep give 285.361 mm. The SVG shows the developed section. Survey non-radial treads separately.
- **Edges and guards.** Check the landing edge too. Keep the nosing at 25 mm or less and verify both contrast and slip resistance. Select a rounded or bevelled edge, or a flush profile with zero projection. The screen flags a sharp or hooked profile even at small projections. Record the largest clear sphere at each opening. A closed rise has zero gap. All baluster, glass bottom, post and open-riser gaps must be strictly below 100 mm. Triangle throats must be strictly below 150 mm. Supply measured lists for applicable guard types. The screen also checks any extra reported openings.
- **Hand support.** Record heights above the pitch line at both ends and changes of pitch. Compare against 900–1,000 mm, a 32–50 mm grip, at least 40 mm continuous wall clearance and 300 mm horizontal extensions at both landings. The rail line joins the measured ends. Verify all intermediate stations, construction details and restraint independently.

## G57 · Defect liability period closeout

Give each of up to 48 non-overlapping rectangular rooms a `kind` and `bounds_mm` in a common plan coordinate system. The first room is `R01`. Each room measures at least 400 mm each way. Supply 1–128 pins with unique integer IDs from 1 to 9,999. Each pin must lie in its named room. A wall point may refer to either adjoining room. Only fixed trade and state names are accepted.

The plan preserves each original coordinate. Numbered labels move onto clear positions in that room. When a cluster exhausts those positions, further labels use a dedicated column with leader lines. The CSV retains the measured point. Sorted pin IDs make exports independent of input ordering.

| Trade | Required evidence | Study check |
| --- | --- | --- |
| `waterproofing` | Hold duration, residual depth after draining, soffit moisture change | Set a 24–48 h minimum and a 2–3 mm maximum. Require zero soffit change. |
| `tiling` | Hollow area as a percentage of one tile | At most 5% in `standard`. Require 0% in `traffic_corner` and `shower_floor`. Never average tiles. |
| `joinery` | Signed step and skew at the reveal | Each absolute deviation must be at most 1.5 mm. |
| `electrical` | Two documented RCD trip times at 1× and 5× IΔn | Both must be positive and within the selected 30–40 ms project ceiling. A missing trip holds the pin. |
| `painting`, `hardware`, `plaster` | Visual review | Enter `test` as `null`. Record verification separately. |

A `critical` or `major` item holds handover while `open` or `rectified`. It needs `verified_closed` and satisfactory evidence. An unresolved `cosmetic` item raises a warning. Missing or failed physical retests hold at any severity. The verified percentage counts only accepted closures. Multiple failures on one pin count once toward the number of blocking items.

Use records from the competent electrical person. The [Energy Commission domestic wiring guide](https://www.st.gov.my/sites/default/files/2026-04/Garis-Panduan-Pendawaian-Elektrik-Pepasangan-Domestik.pdf#page=59) differentiates test conditions. The common project ceiling here is deliberately conservative, especially at 1×. The tool does not prescribe an electrical test procedure or authorize energisation. Confirm device type, local requirements and certified results independently. Keep dated evidence, sign-off and the agreed defect scope separately. This register cannot replace a formal [CIDB workmanship assessment](https://www.cidb.gov.my/eng/qlassic-quality-assessment-system-for-building-construction-works/).

## Studio integration

The [25-gate cockpit](studio_cockpit.html) assigns G55 and G57 to the site and G56 to the entrance. The three example projects derive the straight staircase’s initial finish levels from the G40 flight. The standalone stair example uses winders. The gate inputs remain independently editable. Reconcile any subsequent design changes across disciplines. Try an 820 mm doorway, a 45 mm lower build-up or a rectified waterproofing pin, then re-audit the exported manifest in Python.

Rebuild with `python -m scripts.build_craft_labs` and `python -m scripts.build_studio_cockpit`. Use `python -m scripts.benchmark_cockpit` for twenty measured audits per project.
