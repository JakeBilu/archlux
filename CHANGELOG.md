# Changelog

## 1.6.0 — Accessibility, stair fabrication and handover · 2026-12-30

- G55 and the [accessibility lab](docs/accessibility_lab.html) check measured turning locations, accessible entries, wet slip evidence, seated support and ramp landings.
- G56 and the [stair lab](docs/staircase_lab.html) account for the floor finishes at both ends, compare every rise and going, and check walklines, nosings, guard gaps and handrails. Export a 1:1 developed section and tread schedule.
- G57 and the [closeout lab](docs/handover_punchlist_lab.html) separate numbered pin labels while preserving their coordinates. Physical retests and independent verification determine readiness. Export a 1:1 plan and inspection register.
- Added `archlux accessibility`, `archlux staircase`, `archlux handover-punchlist` and `benchmark-studio --with-handover-suite`. The [Studio Cockpit](docs/studio_cockpit.html) covers 25 gates across three projects. See the [measurement guide](docs/accessibility-stairs-handover.md) for assumptions and examples. Runtime dependencies and the MIT license are unchanged.

## 1.5.0 — Roof stormwater, solar PV, fire escape and structural changes · 2026-12-30

- G52 and [the roof lab](docs/roof_stormwater_pv_lab.html) screen runoff, gutter and downpipe limits, blocked-outlet overflow, flashing and projected PV modules. `archlux roof-stormwater-pv` exports the plan and flow register.
- G53 and [the escape lab](docs/fire_egress_lab.html) trace walking routes, check independent exits and emergency equipment, and review bedroom windows and alarms. `archlux fire-egress --preset office` demonstrates a 20-person Level 3 office.
- G54 and [the renovation lab](docs/structural_screening_lab.html) reconcile demolished lengths with and without party walls, test lintel seats and locate overlapping slab loads. `archlux structural-screening` flags PE and PBT referrals.
- The [Studio Cockpit](docs/studio_cockpit.html) combines G33–G54. All three new screens export physical JSON, SVG and CSV offline. See the [measurement guide](docs/roof-fire-structure.md) and `benchmark-studio --with-safety-suite`. Designs require professional and authority review. Runtime dependencies are unchanged.
- Faster STL triangulation and vertex checks preserve the printable meshes. Each camera now prepares the room and obstruction edges once for all its rays.

**G17 compatibility.** The CAD takeoff and VR drawer now report physical quantities only. Read each item's `quantity` and `unit` (`m²`, `m` or `pcs`). The CLI returns `bq_items`. The old optional lookup table and extra summary fields have been removed.

## 1.4.0 — Sanitary plumbing, grain-locked sheet nesting and physical quantities · 2026-12-30

- G49 and [the plumbing lab](docs/sanitary_plumbing_lab.html) check pipe grades, recesses, trap seals, vent reach, grease retention, usable reserve and pump duty. `archlux sanitary-plumbing` exports a riser and branch register for licensed review.
- G50 and [the sheet lab](docs/sheet_nesting_lab.html) preserve visible grain, calculate curved HPL blanks and account for trim, kerf and reusable offcuts. `archlux sheet-nesting` releases a millimetre SVG and OpenCutList CSV on pass.
- G51 and [the takeoff lab](docs/quantity_takeoff_lab.html) compare eight physical quantities with measured geometry. `archlux quantity-takeoff` reports opening, cabinet and schedule discrepancies with configurable warning and hold thresholds.
- The [Studio Cockpit](docs/studio_cockpit.html) now covers G33–G51. Faster model triangulation, camera clipping, phase balancing and daylight projection retain the physical checks. Added `python -m scripts.benchmark_cockpit`, `benchmark-studio --with-physical-suite` and a [measurement guide](docs/plumbing-nesting-takeoff.md). No new runtime dependencies.

## 1.3.0 — Architectural DXF, distribution boards and equatorial daylight · 2026-12-30

- G46 and `archlux dxf-cad` compile and read back a metric AC1027 drawing. The [CAD lab](docs/dxf_cad_lab.html) toggles ten AIA layers, highlights text collisions and checks dimension closure, door arcs, overhead cabinetry and seating directions. The [sample DXF](docs/examples/dxf-cad.dxf) uses native UTF-8 room labels.
- G47 and `archlux db-panel` balance 1P circuits across the available phases, retain phase locks and check maximum demand, protective devices, EV charging, corrected cable capacity, voltage drop and spare ways. The [distribution board lab](docs/db_panel_lab.html) exports JSON, CSV and SVG schedules.
- G48 and `archlux daylight-glare` project direct sunlight, estimate diffuse daylight and measure glare at selected targets. Change location, month, glazing, overhang or lightwell depth in the [daylight lab](docs/daylight_glare_lab.html).
- The [Studio Cockpit](docs/studio_cockpit.html) now combines G33–G48 across all three projects. Added `benchmark-studio --with-design-suite` and a [measurement guide](docs/cad-db-daylight.md). No new runtime dependencies.

## 1.2.0 — Building physics and project readiness · 2026-12-30

- G43 and `archlux tropical-hvac` calculate design-hour cooling in kW and BTU/h. The [cooling lab](docs/tropical_hvac_lab.html) shows how glazing, overhangs, humidity and occupancy affect unit selection. The gate also checks air throw, charge length and condensate fall.
- G44 and `archlux acoustics` estimate six-band Sabine and Eyring decay, flag flutter paths and solve for treatment areas. The [acoustics lab](docs/acoustics_lab.html) compares partition leakage with the door seal open and engaged.
- G45 and `archlux audit-project` combine the declared G33–G44 checks with shared equipment geometry. The [Studio Cockpit](docs/studio_cockpit.html) includes three synthetic projects, room-level findings, editable clearances and JSON and printable HTML exports.
- Added a [measurement and scoring guide](docs/building-physics.md), browser-to-Python comparisons and a Pages workflow using pinned Node 24 actions and the GitHub Pages deployment API. The Python package has no new runtime dependencies.

## 1.1.0 — Landed site coordination and wet-works quantities · 2026-12-30

- G39 and `archlux wetworks` compile the [wet-works plan and paired elevations](docs/wetworks_lab.html). Readback verifies the exterior quantity labels, leader geometry, counter scope and approved trade text in the [A3 SVG](docs/wetworks.svg).
- G40 and `archlux facade-stair-qa` check the [stair and façade section](docs/facade_stair_lab.html), including the smallest headroom along each pitch, tempered laminate, openings, wind deflection and weather sill. Project thresholds and the Malaysian model by-law comparison are separate.
- G41 and `archlux cctv-poe` check [camera placement](docs/cctv_poe_lab.html), mutual visibility, frontal doorway coverage, protected zones, fan discs, glass, PoE load and recorder cooling.
- G42 and `archlux entrance-gate-qa` check the [entrance and apron](docs/entrance_gate_lab.html), including finished pier clearance, wing reach, three vehicle scrape zones and security-leaf supports and swing.
- Four standalone labs share synthetic JSON inputs with Python. Added `benchmark-studio --with-landed-suite` and a [measurement guide](docs/landed-site.md). No new runtime dependencies.

## 1.0.0 — Interior construction checks and shop drawings · 2026-12-30

- G35 and `archlux wet-area-qa` check local falls to point or linear drains, integrate ponding volume, screen seat and membrane details and calculate tile cuts and orders. The [wet-area lab](docs/wet_area_lab.html) exports a blank test record.
- G36 and `archlux wardrobe-qa` check flat sheet divisions, R65 and R55 corners, door and service clearances and the full lift trajectory. The [wardrobe lab](docs/wardrobe_lab.html) shows the moving rail and garment hem.
- G37 and `archlux ceiling-cove-qa` trace seated and standing sightlines and check cassette, drain, track and pelmet fit. Move the observer in the [ceiling lab](docs/ceiling_cove_lab.html).
- G38 and `archlux shop-sheet` compile one A3 [SVG](docs/shop_sheet.svg) and [print viewer](docs/shop_sheet.html). The readback gate checks all four views and flags text and leader collisions or out-of-bounds annotations.
- Added `archlux benchmark-studio --with-craft-suite`, [measurement examples and limits](docs/craft-suite.md), and offline browser-to-CLI regression tests. No additional runtime dependencies.

## 0.9.2 — Scale models and kitchen fabrication checks · 2026-12-30

- Added `archlux maquette --printer … --auto-tile` and G33 for compact and mid-size MSLA printers and 256 mm FDM. The planner preserves rectilinear footprints, keys shared seams and keeps vertical registration. Each STL passes a binary topology and envelope check before export.
- Added paired pressure-relief and drainage bores, a portable assembly manifest, resin volume and mass estimates, and plate placement.
- Added `archlux kitchen-qa` and G34 for cabinet hardware, stone profiles, rim and web widths, hob and drawer clearances, gas, services and sockets. Unverified cutouts return `HOLD_TEMPLATE_REQUIRED`.
- Added an offline [maquette workshop](docs/maquette_lab.html) with local STL ZIP export and a [kitchen lab](docs/kitchen_qa_lab.html) with live measured drawings and CLI-compatible JSON. See the [fabrication guide](docs/fabrication.md).

## 0.9.1 — Temporal LightMix curves, per-material Cryptomatte grades & cross-shot CIE `u'v'` coherence (`G32`) · 2026-12-27

- **Multi-Group Cryptomatte Linear Grading (`archlux.studio_stack.CryptomatteGroupGrade`)**:
  - Adds non-destructive per-material Cryptomatte post-grading (`apply_cryptomatte_group_grades`) inside `compose_studio_stack` with luminance-normalized tint and highlight protection so dark timber, brushed brass, and neutral plaster can be graded independently on IEEE-754 float32 masks.
- **Temporal LightMix Curves & Cross-Shot White-Balance Coherence (`archlux.studio_stack`, Gate `G32_TEMPORAL_LIGHTMIX_COHERENCE`)**:
  - Adds `LightMixKeyframe`, `build_day_to_evening_lightmix_keyframes`, C2 minimum-jerk `interpolate_lightmix_timeline`, `render_lightmix_timeline`, and `solve_sequence_coherence` (jointly aligns multi-room midtone exposure & neutral-surface CIE 1976 `(u', v')` white balance across cuts).
  - Adds Gate `G32_TEMPORAL_LIGHTMIX_COHERENCE` (`archlux lint-lightmix-sequence`), blocking frame-to-frame exposure flicker, chromaticity jumps, out-of-range Cryptomatte grades, cross-room exposure/WB drift, and per-frame `G5–G12` regressions.
- **Multi-Scene Benchmark & Zero-CDN LightMix Lab (`archlux.studio_benchmark`, `archlux.lightmix_lab`)**:
  - Adds `--with-sequence-coherence` on `archlux benchmark-studio` (verifying `G21 + G22 + G32 + G5–G12`) and an interactive **Day → Golden → Dusk → Evening C2 Temporal LightMix Scrubber** inside [`docs/lightmix_lab.html`](docs/lightmix_lab.html).
- **Tests**: adds 6 CPU + `node --check` tests (`tests/test_g32_temporal_lightmix_coherence.py`) for **346 passed** total (`0` warnings).

## 0.9.0 — Architectural film planning, harmonic motion and EBU R128 metering · 2026-12-27

- Added `archlux plan-walkthrough` and a [16-shot tropical villa preset](docs/walkthrough.md). The CPU planner exports Blender camera keys, a vector shot sheet, an overlap-aware 24 fps edit list and FFmpeg arguments for a two-stem bed.
- G30 checks camera and target splines, speed and curvature, optical shift, lens and edit rhythm, shutter, parallax and rack focus. G31 checks rotor sampling, pinned fabrics and foliage, stem loudness and true peak.
- Added the sixth [offline browser lab](docs/walkthrough_lab.html) with shot selection, film-rate shutter sampling, live motion controls, fault injection and JSON export.
- Verified camera projection in headless Blender, edit timing and loudness with synthetic FFmpeg inputs, and the browser-to-CLI round trip.

## 0.8.3 — European wainscoting pier culling (`G28`), 2-way switch loops & 48V magnetic track load physics (`G29`) & zero-CDN interactive lab · 2026-12-27

- **Parametric European Wainscoting & Narrow-Pier Culling (`archlux.wainscoting_trim`, CLI `archlux lint-wainscoting`, Gate `G28_WAINSCOTING_PIER_CLEARANCE`)**:
  - Partitions wall elevations into classical upper & lower moulding tiers around the golden ratio (`phi = 1.618`) chair-rail elevation (`compute_golden_chair_rail_top_mm`).
  - Automatically culls illogical ultra-narrow faux sliver moulding frames on narrow piers/jambs (`pier_width < min_pier_width_mm` or clear inner cavity `< 160 mm`) while preserving continuous mitered chair-rail and baseboard skirting.
  - Audits internal corner (inside miter), external corner (arris corner-bead), door/window casing setbacks, baseboard skirting breathing margin (`>= 80 mm`), chair-rail projection relief over skirting thickness, and upper/lower vertical axis continuity, plus Swiss-minimalist SVG elevation export (`--out-svg`).
- **Residential Two-Way Switch Loop Auditor & 48V Magnetic Track Physics (`archlux.lighting_loops`, CLI `archlux lint-lighting-loops`, Gate `G29_SWITCH_LOOP_AND_48V_TRACK_LOAD`)**:
  - Audits residential 1-way, 2-way, and intermediate (3+) switching loop parity, blocks orphaned fixtures/dead switches, enforces minimalist `<= 4`-gang plates, `>= 1,000 mm` multi-way switch separation, and zero mid-span schematic loop crossings.
  - Computes exact two-part 48V DC round-trip voltage drop (remote driver-to-track feeder + discrete per-head copper busbar drop across `single_end`, `center_feed`, and `dual_end` topologies at 50 °C ceiling resistivity `0.0193 ohm*mm2/m`), enforcing `>= 20%` driver current/power headroom, `<= 3.0%` worst-case voltage drop (`<= 1.44 V`), `<= 10 A` busbar current ceiling, and `>= 150 mm` driver maintenance hatch clearance, with `--fix-48v` auto-sizing and Swiss-minimalist SVG export.
- **Zero-CDN Interactive Browser Lab ([`docs/wainscoting_lab.html`](docs/wainscoting_lab.html))**:
  - Wired into `docs/index.html` and `docs/mep_lab.html` navigation with accessible dual-tabbed workbenches for live `G28` wainscoting elevation partitioning/culling and `G29` 2-way switch loop & 48V track headroom/voltage-drop simulation, 3-fault stress injection, Auto-Fix, local JSON import, and clean SVG/JSON export.
- **Tests**: adds 8 CPU + `node --check` suites (`tests/test_g28_g29_wainscoting_lighting_and_lab.py`) for **299 passed** total (`0` warnings).

## 0.8.2 — Perpendicular MEP symbol geometry, ST Malaysia wet-zone checks (`G27`) & zero-CDN MEP Lab · 2026-12-26

- **Perpendicular Architectural MEP Symbol Engine (`archlux.electrical_layout`, CLI `archlux lint-mep`)**:
  - Generates 90° outward-normal snapped electrical symbols (`─∩(N)┼─`) along host structural walls and cabinet panels with strictly `0°` upright quantity and typed labels (`13A`, `T`=Cat6, `W`=IP54+, `AC`/`WH` 20A, `SP`, `SW`, `BL`), Existing/New/Relocate multi-color channel isolation, non-crossing local circuit verification, `>= 120 mm` symbol collision guard, ST Malaysia `>= 300 mm` wet-zone clearance (`>= 600 mm` or `W` around shower/bath), and Swiss-minimalist vector SVG export (`--out-svg`).
- **New Gate `G27_PERPENDICULAR_MEP_SYMBOLS` (`archlux.lint_gate`)**:
  - Deterministic CPU audit returning JSON and exiting `1` on any tilted normal (`> 2°`), rotated label (`> 0.5°`), Existing/New layer mismatch, `< 120 mm` symbol overlap, mid-span circuit crossing, or ST Malaysia wet-zone clearance breach.
- **Zero-CDN Interactive MEP Lab ([`docs/mep_lab.html`](docs/mep_lab.html))**:
  - Tablet & desktop interactive drafting auditor wired into `docs/index.html` with one-click Existing/New/Cat6/20A/Wet filters, live normal-vector & collision inspection, one-click 3-fault stress test & Auto-Snap G27 repair, local JSON import, and clean SVG/JSON export.
- **Tests**: adds 5 CPU + `node --check` suites (`tests/test_g27_electrical_layout_and_mep_lab.py`) for **291 passed** total (`0` warnings).

## 0.8.1 — Mobile dual-touch 360° VR joystick, 6-profile Swatch Lab glare removal & `G22` optics studio benchmark · 2026-12-26

- **Mobile & Tablet 360° Dual-Touch VR Walkthrough (`archlux.vr_exporter`, [`docs/viewer_demo.html`](docs/viewer_demo.html))**:
  - Automatically renders a bottom-left 360° virtual thumbstick (`#joystick`) and non-blocking bottom-right look hint (`pointer-events: none`) on coarse-pointer touchscreens (`@media (pointer: coarse), (any-pointer: coarse)`).
  - Isolates left-thumb walk (`joyPointerId`) and right-side look (`lookPointerId`) so users can walk and rotate camera simultaneously, supports quick directional tap nudges (`0.42 m` smooth glide) plus `1.82 m/s` sustained walking with `0 fps` release sleep, prevents Android/iOS long-press text-selection `pointercancel` drops (`touch-action: none`, `-webkit-touch-callout: none`), and blurs `<select>` after changes so WASD/arrow keys stay responsive.
- **6-Profile Browser Swatch PBR Lab & Flash Glare Suppression ([`docs/swatch_lab.html`](docs/swatch_lab.html))**:
  - Brings the zero-CDN WebGL2 Swatch Darkroom into full parity with `archlux.swatch_pbr`: adds `fluted_wood_slats` and `glazed_ceramic_tile` built-in specimens, physics synthesizers, `?profile=fluted` / `?profile=glazed` query presets, extended live `G18` checks, and an interactive **Flash Glare Suppression** toggle (`#glareBtn`).
- **Pre-Exposure Optics + `G22` Multi-Scene Studio Benchmark (`archlux.studio_benchmark`, CLI `archlux benchmark-studio --with-optics`)**:
  - Runs `archlux.optics.finish_linear_frame` + `G22_OPTICAL_SENSOR_REALISM` directly over the 4-room linear Studio Post-Stack benchmark (`G21` `4/4 PASS`, `G22` `4/4 PASS`, `G5–G12` `4/4 PASS`).
- **Tests**: adds 4 verification suites (`tests/test_v081_vr_mobile_swatch_optics_bench.py`, incl. `node --check` JS validation across all 3 zero-CDN browser labs) for **286 passed** total.

## 0.8.0 — Interior finishes, tropical GI and measured junctions (`G23–G26`) · 2026-12-26

- Added NumPy swatch modifiers and reusable Blender groups for grazing-angle wipes, two-scale plaster, tile joints and HPL edge wear.
- Added a tropical sky and Cycles guiding profile, scene receipts and a diffuse cavity solver with a power balance and CIE u′v′ color shift. `archlux lint-gi` checks G23.
- Added `archlux lint-malaysia` for G24 room and trade screening. The report distinguishes model by-law references from ArchLux project limits and records measured values for every check.
- Added measured mesh builders for gypsum, cabinetry, skirting, wet thresholds and tiled stove bases. `archlux export-junctions-dxf --out details.dxf` runs G25 and G26 and exports six details with native DXF dimensions plus a matching SVG.
- Added [worked JSON examples and a measurement guide](docs/interior-details.md). The 282-test suite covers CPU calculations, command-line round trips and headless Blender 5.2 scene and mesh checks without raytracing.

## 0.7.0 — Pre-Exposure Camera Optics, World-Space Craft Weathering, Clay Silhouette Contract & Tropical Turf Presets (`G22`) · 2026-12-26

- **Pre-Exposure Scene-Linear Camera Optics & CMOS Sensor Pipeline (`archlux.optics`, CLI `archlux optics`)**:
  - Clean-room pure-NumPy scene-linear (`float32 >= 0.0`, pre-tonemap) physical camera pipeline eliminating sterile CG plastic gradients:
    1. Energy-conserving dual-radius diffraction bloom (`r_tight ~ 9 px`, `r_mid ~ 36 px`) + wide lens veiling glare (`r_veil ~ 260 px` scaled to image diagonal) lifting interior wall air adjacent to bright window portals without clipping.
    2. Radial lens MTF corner roll-off (`~ r^2`), sub-pixel cubic lateral chromatic aberration (`~ r^3`), and physical `cos^4(theta)` peripheral vignette.
    3. Luminance-proportional photon shot noise (`sigma ~ sqrt(L)`) + full-frame CMOS readout noise floor for natural shadow gradient breath.
    4. Asymptotic highlight desaturation shoulder + AgX-safe / extended-Reinhard tone compression with asymptotic white ceiling.
    5. Post-tone `1.3 px` Rec.709 luma micro-sharpen + Triangular PDF (`TPDF`) dither before `uint8` / `uint16` quantization.
- **UV-Free 3D World-Space Craft Weathering (`archlux.craft_weathering`)**:
  - Reusable headless Blender 5.2+ `ShaderNodeTree` builders operating strictly in 3D Object/World coordinates (zero UV unwrapping required): `apply_panel_variation`, `apply_gravity_grime` (world-Z plinth + downward-normal contact dirt + optional vertical runoff streaks), `apply_damp_porosity` (`~35–45%` wet diffuse darkening & `0.08–0.15` specular roughness), and `apply_ceramic_glaze_undulation` (`Coat Normal` / `Normal` micro-bump).
- **Pre-Render Clay Silhouette & Physical Contact Contract Checker (`archlux.clay_contract`)**:
  - `audit_clay_contracts(scene_or_metrics)` detects floating furniture/planters (`> 3 mm` above floor slab without wall-mount tag), interpenetrating solid joinery AABBs, unsealed perimeter ceiling/wall daylight leak gaps, and ungrounded exterior downpipes, plus optional clay buffer silhouette checks.
  - `apply_clay_override(bpy_scene)` prepares a neutral matte `0.55` albedo clay override with guaranteed automatic restore via `.restore()` or context-manager protocol.
- **MIT + CC0 Tropical Residential Turf Scatter (`archlux.forest_lawn`)**:
  - Parametric Blender 5.2+ Geometry Nodes / instanced tuft scatter with **`carpet_grass`** default (`blade_width_mm=2.2`, `height_mm=28..38`, `~86%` emerald velvet + `~14%` micro-dryness, `>98.5%` soil occlusion) and **`cow_grass`** (*Axonopus compressus*, `blade_width_mm=7.5`, `height_mm=42..58`), plus **`edge_inward_lean=True`** shortening tufts `20%` and tilting normals `18–28°` inward across the `0..90 mm` hardscape boundary band for zero curb or stepping-stone clipping.
- **New Gate `G22_OPTICAL_SENSOR_REALISM` (`archlux.lint_gate`, CLI `archlux lint-optics`)**:
  - Audits pre-exposure optical finish receipts, blocks blown unrolled `[255, 255, 255]` highlight regions, and rejects sterile posterized zero-variance plastic shadow patches lacking CMOS sensor / TPDF dither micro-variance.
- **Research Acknowledgment**: Clean-room MIT mathematical and Blender/NumPy implementations inspired in part by procedural look-dev and optical finishing concepts studied in upstream Apache-2.0 [`NVlabs/nanolize`](https://github.com/NVlabs/nanolize) (no upstream code copied).
- **Tests**: adds 12 deterministic CPU + headless Blender 5.2 tests (`tests/test_v070_optics_craft_clay_lawn.py`) for **188 passed** total.

## 0.6.4 — Single-Swatch Phone-Flash Glare Suppression + Fluted Timber & Glazed Ceramic PBR Profiles (`G18`) · 2026-12-23

- **Phone-Flash / Showroom Spotlight Specular Glare Suppression (`archlux.swatch_pbr.suppress_specular_flash_glare`)**:
  - Pure-NumPy chromaticity-drop + luminance-excess glare detector removes localized white specular flash veils from handheld showroom swatch photos while preserving fine wood/stone micro-texture residuals and leaving glare-free scans bit-exact untouched. Enabled by default (`--no-remove-glare` opt-out on `archlux swatch-to-pbr`).
- **Two New Architectural `MaterialProfile` Presets (4 → 6 profiles)**:
  - `fluted_wood_slats`: preserves periodic cross-axis rib elevation and deep inter-flute valley AO (`0.26–1.0`) layered with longitudinal open wood pores and satin crest vs. matte trough roughness (`0.30–0.76`).
  - `glazed_ceramic_tile`: isolates recessed matte mortar grout joints (beveled height drop, cavity AO, `0.78–0.90` mortar roughness) from glossy kiln-fired zellige tile faces (`0.06–0.18` roughness, `coat_weight=0.78`).
- **Extended Gate `G18` (`archlux.lint_gate`)**:
  - Enforces cross-axis rib height relief & valley AO on `fluted_wood_slats` and glossy face roughness ceiling (`p10 <= 0.24`) on `glazed_ceramic_tile` (blocking chalky matte washout).
- **Tests**: expands single-swatch PBR coverage (+8 CPU cases across `tests/test_swatch_pbr.py` & `tests/test_swatch_v064.py`) for **176 passed** total.

## 0.6.3 — Zero-CDN Interactive LightMix Lab, Kelvin Tint Shifting, Batch Exposure Solver & 5-Channel `LG_Downlight` Wiring · 2026-12-20

- **Zero-CDN Interactive LightMix & Studio Post-Stack Lab (`archlux.lightmix_lab`, CLI `archlux lightmix-lab`, live [`docs/lightmix_lab.html`](docs/lightmix_lab.html))**:
  - Exports any Blender 5.2+ Multi-Layer `.exr` (`--exr` / `--exr-dir`) or the 4 clean-room benchmark rooms into a single `146 KiB` zero-CDN offline HTML5 darkroom (event-driven `0 fps` idle sleep, zero external scripts/fonts).
  - Live browser sliders for all 5 linear LightMix channels (`LG_Sky`, `LG_Sun`, `LG_CoveLED`, `LG_Pendant`, `LG_Downlight`), `LG_CoveLED` Kelvin tint shifting, `LG_Sun` hot-spot soft cap, `200mm AO`, `Cryptomatte` dark-wood recovery (`+EV`), `Reflect` pop, `Trans` glow, `Depth` aerial veil, ACES 2.0 darkroom, Before/After drag split, 9-pass inspector, live `G5/G6/G12` optical HUD badges, and `StudioStackConfig` JSON export.
- **Corona-Style Linear Kelvin Tint Shifting & Multi-Room Batch Solver (`archlux.studio_stack`)**:
  - Added `kelvin_shift_multiplier(from_k, to_k)` and `StudioStackConfig.lightmix_tints` to shift individual LightGroup color temperatures (e.g., `2700K -> 3100K` champagne) in linear HDR space without re-rendering.
  - Added `solve_multi_room_batch()` to align median exposure (`exposure_ev_offset`) and neutral wall balance consistently across multi-room project deliverables.
- **End-to-End 5-Channel `LG_Downlight` & Custom `LG_*` Wiring (`archlux.lighting`, `archlux.multipass`)**:
  - Updated `classify_lightgroup()`, `assign_scene_lightgroups()`, and `build_irradiance_separated_compositor()` so `4000K` ceiling downlights/recessed spots route to `LG_Downlight` (and any extra custom `Combined_LG_*` lightgroup sockets attach automatically in the Blender 5.2+ compositor).
- **Tests**: adds 4 CPU test suites (`tests/test_lightmix_lab_and_batch.py`) for **168 passed** total.

## 0.6.2 — Per-room LightMix solver, Multi-Layer Studio EXR integrity gate (`G21`) & 4-room benchmark · 2026-12-19

- **Per-Room Dynamic LightMix & 6-Pass Linear Post-Stack (`archlux.studio_stack`)**:
  - Upgraded `solve_adaptive_lightmix` with explicit room-archetype classification (`daylit_window_hero`, `semi_daylit_deep_room`, `windowless_boutique_zone`), `LG_Downlight` (`4000K`) vs. `LG_CoveLED` (`3000K`) neutral balancing, closed-form neutral-wall `DiffCol` warm-cast guarding, and arbitrary custom `LG_*` preservation.
  - Added `soft_compress_sun_hotspot` for asymptotic roll-off of clipped direct-sun wall patches without darkening interior rooms, `write_multilayer_exr` for 32-bit float32 OpenEXR round-trips, `compose_studio_stack_ablation` for 7-stage linear pass ablation, and 2-stage coordinate refinement in `evolve_studio_multilayer_exr`.
- **New Gate `G21_MULTIPASS_LIGHTMIX_INTEGRITY` (`archlux lint-studio-exr`)**:
  - CPU-only pre-evolution audit of Blender 5.2+ Multi-Layer Studio EXRs verifying finite float32 radiance, `Beauty` vs. `sum(LG_*)` energy decomposition (`<= 35%` residual), non-degenerate `AO` passes, physical `DiffCol` ceiling (`<= 0.85`), and IEEE-754 float32 Cryptomatte manifest-to-ID integrity (catching 16-bit half-float EXR exports that silently zero out Cryptomatte masks).
- **Multi-Scene Studio Benchmark Engine (`archlux.studio_benchmark`, CLI `archlux benchmark-studio`)**:
  - Deterministic 4-room clean-room HDR suite (`S01_Daylit_Master_Suite`, `S02_Deep_Dining_DryKitchen`, `S03_Windowless_WalkIn_Closet`, `S04_Travertine_Living_Loft`) plus `--exr-dir` runner for real Blender 5.2+ Multi-Layer EXRs, exporting JSON, Markdown summary tables, and side-by-side PNG comparisons (`65.66 -> 87.16 / 100`, `+21.50` pts, `G21` `4/4` PASS, `G5–G12` `0/4 (8 fail) -> 4/4 (0 fail)` in `~3.6 s` CPU). See [studio benchmark guide](docs/studio-benchmark.md).
- **Tests**: adds 10 CPU tests (`tests/test_studio_benchmark_and_g21.py`) for **164 passed** total.

## 0.6.1 — Lightmap isolation, shape-key export checks and monocular drift · 2026-12-14

- `archlux lint-lightmap-atlas` (G19) checks dual-UV glTF and GLB primitives for collapsed or out-of-range coordinates, cross-atlas bindings and leftover shadow backplates.
- `archlux lint-shapekey-guard` (G20) checks export manifests for lost shape weights, changed dimensions and modifier visibility mismatches. Both commands run on CPU and return JSON. See the [export guide](docs/export-guards.md).
- [VGGT-1B walkthrough field note](docs/vggt-monocular-drift.md) documents roughly 20% median unanchored multi-room drift and why a measured anchor and independent checks matter.
- The two WebGL2 demos now open directly from the README and Pages hero. The suite adds 47 CPU cases for 154 total.

## 0.6.0 — Single-Swatch PBR (`G18`), Walkthrough Video-to-Layout (`VGGT` + `SpatialLM` + Laser + X-Ray) & Dual WebGL2 Live Demos
- **`archlux.swatch_pbr`:** one flat material photo in, six energy-conserved PBR maps (`albedo`, `normal_gl`, `roughness`, `metallic`, `ao`, `height`) plus a Blender 5.2 Principled BSDF recipe out, pure Python + NumPy + Pillow on CPU (`<0.2 s` at 512px). Four physics profiles (`matte_wood_laminate`, `honed_stone_porcelain`, `woven_fabric_boucle`, `brushed_metal_anodized`). Dark marble veins and wood knots no longer get carved into fake normal-map craters.
- **Gate `G18`:** albedo `mean <= 0.76`, `p99 <= 0.82`, unit-length OpenGL `+Y` normals, vein-flatness `>= 92%`, and seamless boundary continuity.
- **`docs/swatch_lab.html`:** zero-CDN WebGL2 darkroom lab for inspecting local swatch JPEGs/PNGs under 3000K/4000K/6500K grazing light, checking live `G18` metrics, and exporting all 6 PNG maps without uploading anything.
- **`archlux.video_to_layout`:** three-stage indoor walkthrough `.mp4` / `.ply` to millimeter CAD layout pipeline:
  - **Stage A:** sharp Laplacian + parallax keyframing (`24–40` frames sized for a single 24 GB NVIDIA L4) -> `facebook/VGGT-1B-Commercial` depth unprojection -> dual layout extractor (`manycore-research/SpatialLM1.1-Qwen-0.5B` or zero-weight pure-NumPy Manhattan horizontal-slice RANSAC).
  - **Stage B (`LaserScaleSolver`):** closed-form weighted isotropic global scale `s*` from 1..N handheld laser distance anchors plus optional bounded orthogonal `(sx*, sy*)` refinement (`--allow-piecewise-axis`), outputting millimeter residual reports, calibrated `LayoutTopology` JSON, layered AutoCAD R2000 `.dxf`, and point-cloud/vector overlay PNG.
  - **Stage C (`ReprojectionAlignmentVerifier`):** clean-room same-camera 3D wireframe projection with analytical wall Z-buffer, photometric + depth/normal crease alignment scoring, red/amber/green `reprojection_xray.png` anomaly overlay, and closed-loop 1D wall-tangent opening pose refinement.
- **`docs/index.html`:** upgraded showcase landing page with dual zero-CDN live interactive WebGL2 hero cards (`viewer_demo.html` & `swatch_lab.html`), all 17 modules, and `G1–G18` gate table.
- **Fix:** `G11` / fabric detection no longer misreads plaster, stone, tile, or HPL laminate names as textiles.
- **CLI:** added `archlux swatch-to-pbr` and `archlux video-to-layout`.
- **Tests:** `107 passed` across `tests/` (including `tests/test_swatch_pbr.py` and `tests/test_video_to_layout.py`).

## 0.5.0 — Full-Stack Autonomous Architecture, Offline Baked-GI VR, 5-Layer MEP (`G16`), DXF/BQ (`G17`) & Agent `SKILL.md`
- **Canonical ArchitecturalPlan SSOT (`archlux.plan_schema`):** Unified SI-meter right-handed Z-up schema (`RoomSpec`, `WallSpec`, `DoorSpec`, `WindowSpec`, `FurnitureSpec`, `WetZoneSpec`, `CalibrationRef`, `DimensionChainSpec`, JSON save/load) with two clean-room showcase plans (`demo01` Milanese Master Suite & Ensuite, `demo02` Roman Travertine Living Loft & Open Galley Kitchen).
- **Real High-Poly Cycles Dual-State GI Baker & Zero-CDN WebGL2 VR Walkthrough (`archlux.bake_vr_glb`, `archlux.vr_exporter`, `docs/viewer_demo.html`, `docs/media/demo01_baked_gi.glb`):** Bakes real sculpted high-poly Blender 5.2+ interiors (`153,980` tris preserving sculpted bed creases, Cloth-Physics billowing sheer voile, cashmere throw, cognac armchair, terracotta urn, and 1,967 realized botanical Ficus leaves) with uniform ACES 2.0 tone-mapped Daylight (`128 spp`) + Night `3000K` (`96 spp`) 2K WebP GI atlases (`7.82 MiB` `.glb`). Native zero-CDN WebGL2 viewer supports both `--glb-url` streaming and `--embed-glb` offline `file://` single-file HTML, Split 2D/3D CAD minimap + FOV teleport, real dual-lightmap Day/Night `3000K` crossfade, 5-layer 3D tubular MEP X-Ray with translucent wall cutaway, BQ drawer, and automatic `0fps` idle sleep.
- **5-Layer 3D MEP Auto-Router & Gate `G16` (`archlux.mep_router` + `archlux.lint_gate`):** Automatically generates orthogonal 3D conduit/pipe paths for `lighting`, `power`, `data_elv`, `water_supply`, and `drainage`, places switches on door latch/handle sides at `1,300mm`, separates parallel power/data runs along dedicated EMI corridors, and enforces `G16_MEP_CONSTRUCTION_RULES` (no switches behind door swings, wet-zone `IP44+`/`>=600mm` splash clearances, `>=1.0%` gravity drainage slope, `>=100mm` power/data separation).
- **Pure-Python AutoCAD R2000 DXF, Swiss Bilingual SVG, BQ & Gate `G17` (`archlux.cad_bq` + `archlux.lint_gate`):** Exports millimeter `AC1015` layered `.dxf` (`01_SHELL`, `02_FURNITURE`, `03_LIGHTING_RCP`, `04_ELECTRICAL_MEP` + 5 MEP sub-layers, `05_DIMENSIONS`), Swiss-minimalist bilingual SVG dimension-chain floorplans, and a Bill of Quantities (`JSON`, `Markdown`, `HTML`), enforced by `G17_PLAN_CALIBRATION_AND_CLEARANCE` (scale error `<=1.5%`, dimension-chain closure `<=5mm`, primary walkways `>=850mm`, zero hinged-door swing collisions).
- **Two-Stage Editorial Architectural Photography Prompt Compiler (`archlux.prompt_compiler`):** Encodes `Stage-1` physical camera (`1.35m` eye-level two-point tilt-shift `35–50mm` `f/2.4`, `45°` oblique sun, strict `3000K` cove / `4000K` downlight / `albedo <= 0.76`) and `Stage-2` 100% geometry-locked AI refinement prompts with optional `1/15s` tripod slow-shutter `Motion-Blurred Occupants`, VLM QA audit rubric, and 6 curated luxury style presets (`milanese-quiet-luxury`, `roman-travertine-wabi-sabi`, `swiss-minimalist`, `nordic-warm-oak`, `tokyo-japandi`, `tropical-modern`).
- **Agent-First `SKILL.md` (`SKILL.md` + `skills/archlux/SKILL.md`):** Drop-in 6-phase autonomous workflow skill for Claude Code, Antigravity, Cursor, and Codex.
- **CLI (`archlux.cli`):** Added `archlux prompt`, `archlux mep`, `archlux cad-bq`, `archlux vr-export`, and `archlux lint-plan`.

## 0.4.0 — Studio Masterclass (9 Pillars, Cloth Breeze, Micro-Realism & G13–G15)
- **Pillar 1 (`archlux.lighting` + `archlux.studio_stack`):** Cycles native `view_layer.lightgroups` (`LG_Sky`, `LG_Sun`, `LG_CoveLED`, `LG_Pendant`) with zero-rerender per-room adaptive `LightMix` solver (`solve_adaptive_lightmix`) for deep/windowless rooms, plus automatic wall-grazing area-light hot-spot softening (`soften_wall_grazing_area_lights`).
- **Pillar 2 (`archlux.studio_stack`):** Short-range (`200mm`) Ambient Occlusion contact-crevice multiply (`~10%`) with smooth highlight protection so LED coves and sunlit windows stay pure.
- **Pillar 3 (`archlux.studio_stack`):** Sub-pixel `Cryptomatte` material manifest decoding + selective dark-timber/leather shadow recovery (`apply_cryptomatte_dark_wood_recovery`) without washing out white walls or floor contact shadows.
- **Pillar 4 & 6 (`archlux.studio_stack`):** Grazing reflection pop (`Reflect` screen blend) and foliage/sheer/shade `Translucency` backlight glow.
- **Pillar 5 (`archlux.materials`):** Dual-scale surface imperfection (`inject_dual_scale_surface_imperfection`) combining high-frequency micro-roughness smudge variation with low-frequency `~0.2°` macro surface waviness.
- **Pillar 7 (`archlux.vfb`):** Tilt-shift optical lens character (`apply_lens_optics`: `0.4px` corner radial lateral chromatic aberration with `0px` center shift, shadow-guarded `5.5%` cosine-4th vignette, and 35mm optical grain).
- **Pillar 8 (`archlux.studio_stack`):** `Z-Depth / Mist` subtle aerial perspective (`1.5–2.5%` cool veil beyond `5.5m`).
- **Pillar 9 & Gate `G13` (`archlux.materials` + `archlux.lint_gate`):** `WoodVarnishPBRSpec` & `upgrade_open_pore_wood_material` (2K/4K open-pore roughness `0.22–0.55`, `Specular=0.50`, matte wax-oil `Coat=0.28 / Coat Roughness=0.18`, `Anisotropic=0.22`), enforced by `G13_HERO_WOOD_DUAL_COAT_AND_RES`.
- **Cloth Physics Breeze Curtains (`archlux.curtain_wind`):** Native Blender 5.2 `CLOTH` + `WIND` + `TURBULENCE` + `COLLISION` solver baking 2.1× S-fold sheer voile billowing `28–42 cm` inward through cracked-open terrace doors and softly floor-puddled Belgian linen drapes (zero sine-wave fakes).
- **Micro-Realism Compiler (`archlux.micro_realism`):** Sunlit Cloth-Physics cashmere throws, velvet towels & hotel-folded linen napkins (`Sheen=0.85`), `1.8 mm` hard-surface micro-chamfers + `ShaderNodeBevel`, `10–15%` grazing smudge roughness overlays, deterministic human prop jitter, and post-rain outdoor puddle wetness.
- **New Pre-Render Hard Gates `G14` & `G15` (`archlux.lint_gate`):** `G14_NO_PROCEDURAL_SOFT_FURNITURE` blocks low-poly procedural furniture proxies and floating sub-parts (`>15 mm` air gap); `G15_NO_RAZOR_EDGES_AND_FLAT_ROUGHNESS` blocks razor `90°` hard-surface edges, unlinked flat scalar roughness, and refractive plastic-glass sheer shaders.
- **Blender 5.2 Multi-Layer Studio Exporter (`archlux.multipass`):** Single-pass 32-bit ZIP `OPEN_EXR_MULTILAYER` export (`Beauty`, OIDN-denoised `LG_*`, `AO`, `DiffCol`, `Reflect`, `Trans`, `Mist`, `Depth`, `CryptoMaterial00/01`) + headless CPU compositor guard.
- CLI: added `archlux studio-evolve`.

## 0.3.1 — shadow-detail lift + G12
- **Fix (black crush):** the display pipeline stacked ACES' own toe, a multiplicative `filmic_toe`, a pivoted contrast S-curve and an S-curve LUT, which collapsed dark walnut / bronze / leather (scene-linear 0.008–0.06) into RGB(0,0,0) ink.
- `vfb.lift_shadow_detail`: luminance-keyed, chroma-preserving log-domain *Architectural Shadow Detail Lift* + a tiny black pedestal. Crevices stay deep, dark timber opens ~2.5–3x. `filmic_toe` is deprecated (default 0), contrast and LUT S-curves no longer darken shadows.
- **New gate `G12_NO_SHADOW_BLACK_CRUSH`** (`pct_luma_below_002 <= 1.2 %`, `dead_black_tile_pct <= 1.0 %`) and the albedo-aware `lint_black_crush_vs_albedo`. The evolver scores and penalises black crush.
- `lint_gate`: default `scope_name_tokens` is now `None` (lint every object, no project-specific name filter). Default sun light name is now `L_Sun_Daylight`.
- Public demo scenes: two original CC0 interiors, vanilla Cycles vs. ArchLux.

## 0.3.0 — cross-room generalisation
- `lighting.portal_spec_from_bounds`: snap a Skylight Portal to any window from its glass bounding box.
- `lighting.auto_accent_overrides`: derive the champagne accent table from the authored light rig.
- Cross-room proof on an unseen living room: score 57.66 → 92.94, all post-render gates pass.
- Dining view reported honestly as an open issue (66.42, fails G6/G9) — tracked for v0.4 (per-room accent energy solver).
- Showcase page `docs/index.html` (self-contained before/after slider) and bilingual README.

## 0.2.0
- Champagne CRI LEDs, waffle-knit throw relief, sheer fold modulation, EXR HDRI, gates G9–G11.

## 0.1.0
- Initial clean-room release: lighting, materials, multipass denoiser, VFB, evolver, code-gate.
