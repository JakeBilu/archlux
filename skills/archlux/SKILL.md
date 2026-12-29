---
name: archlux
description: Plan and verify architectural layouts, print keyed MSLA or FDM scale models, check kitchens, wet-area drainage, HPL wardrobes and ceiling coves, measure wet works, check stairs, glazing, cameras, gates and driveway clearances, size tropical cooling, estimate room decay and speech privacy, audit multi-room projects, compile AC1027 plans, balance DB and EV circuits, trace daylight through lightwells, screen sanitary drainage and booster duty, nest grain-locked sheets, reconcile physical quantities, check roof drainage and PV, trace fire escape routes, screen structural changes, check wheelchair access, verify finished steps and snag closures, compile four-view shop sheets, and prepare Blender renders, film, CAD, MEP and offline VR. Use for floorplan reconstruction from video or point clouds, calibrated architectural details, fabrication review, Malaysian room screening, single-swatch PBR, lighting, camera and audio checks, AutoCAD DXF and quantities, editorial prompts or interactive browser delivery.
license: MIT
compatibility: Claude Code, Antigravity, Cursor, Codex, OpenClaw
metadata:
  version: "1.6.0"
  repository: "https://github.com/JakeBilu/archlux"
---

# ArchLux v1.6.0 — Architectural Design, Interior Construction, Shop Drawings, Visualisation, CAD and MEP

ArchLux is a **single-source-of-truth (SSOT)** clean-room engineering toolkit that takes an indoor walkthrough video, point cloud, architectural brief, material swatch, or floorplan and drives it end-to-end through deterministic code gates (`G1–G57`) to the following deliverables.

1. **Laser-Calibrated Site Layout DXF & Same-Camera 3D X-Ray Overlay from Walkthrough Video / `.ply`** (`archlux.video_to_layout`)
2. **Calibrated ArchitecturalPlan JSON & 5-Layer 3D MEP Network** (`archlux.plan_schema`, `archlux.mep_router`, `G16` + `G17`)
3. **AutoCAD R2000 Layered `.dxf` + Swiss Bilingual SVG + Bill of Quantities** (`archlux.cad_bq`)
4. **Physics-Banded Single-Swatch 6-Map PBR Pack, Blender 5.2 Recipe & Zero-CDN WebGL2 Swatch Lab** (`archlux.swatch_pbr`, `docs/swatch_lab.html`, `G18`)
5. **Corona-Grade Blender 5.2+ Cycles Single-Source Master & Multi-Layer EXR** (`archlux.lighting`, `archlux.materials`, `archlux.curtain_wind`, `archlux.micro_realism`, `archlux.multipass`, `G1–G15`)
6. **ACES 2.0 Studio Darkroom + Two-Stage Architectural Photography Prompts** (`archlux.vfb`, `archlux.studio_stack`, `archlux.prompt_compiler`)
7. **100% Offline, Zero-CDN, Single-File WebGL2 Baked-GI VR Walkthrough `.html`** (`archlux.vr_exporter`)
8. **Measured interior finish, transport and trade checks with six 1:1 mm construction sections** (`G23–G26`)
9. **A 24 fps camera rig, shot sheet and FFmpeg video and audio commands** (`G30–G31`)
10. **Watertight, indexed model tiles and an assembly manifest** (`G33`)
11. **A kitchen joinery, services and stone cutout review** (`G34`)
12. **Screed geometry, a ponding record and a tile order estimate** (`G35`)
13. **Flat sheet divisions, bend radii and continuous wardrobe lift contacts** (`G36`)
14. **Cove visibility, wash, plenum and recessed track checks** (`G37`)
15. **A dimensioned four-view A3 SVG with an annotation audit** (`G38`)
16. **Wet-works quantities with exterior callouts and paired elevations** (`G39`)
17. **Continuous stair headroom, glass guard and exposed mullion checks** (`G40`)
18. **Paired camera visibility, privacy and PoE equipment review** (`G41`)
19. **Finished gate, driveway and entrance leaf checks** (`G42`)
20. **Tropical design-hour cooling, throw, charge and condensate checks** (`G43`)
21. **Six octave-band decay targets, treatment areas and speech privacy** (`G44`)
22. **Room-by-room readiness, coordination and printable project reports** (`G45`)
23. **1:1 mm CAD plan, bilingual annotations and dimension audit** (`G46`)
24. **Phase-balanced distribution board and cable schedule** (`G47`)
25. **Solar patches, workplane daylight and glare witnesses** (`G48`)
26. **Tropical sanitary branches, grease interception and booster head** (`G49`)
27. **Grain-locked HPL and plywood cutting layouts and cutlists** (`G50`)
28. **Physical drawing-to-schedule reconciliation** (`G51`)
29. **Roof stormwater, emergency overflow and solar layout** (`G52`)
30. **Fire escape paths, windows and life safety** (`G53`)
31. **Structural changes, lintel seats and local floor loads** (`G54`)
32. **Barrier-free circulation and seated shower support** (`G55`)
33. **Finished staircase dimensions, handrails and guard openings** (`G56`)
34. **Numbered defect locations, retests and handover status** (`G57`)

---

## End-to-End Autonomous Execution Workflow

Follow these phases in strict order. **Never bypass a failing `G1–G57` hard gate** — fix the underlying plan, MEP route, material swatch, or lighting parameter and re-run until `violation_count == 0`.

### Phase 0 (Optional) — Reconstruct Site Floorplan from Walkthrough Video or `.ply` (`video-to-layout`)
When starting from a real-world site walkthrough `.mp4` or Z-up `.ply` point cloud plus handheld laser measurements:
1. **Stage A (Keyframing + 3D + Layout)**: Sharp Laplacian + parallax keyframing (`24–40` frames for single 24 GB NVIDIA L4) -> `facebook/VGGT-1B-Commercial` depth unprojection -> `manycore-research/SpatialLM1.1-Qwen-0.5B` or zero-weight pure-NumPy Manhattan RANSAC (`--backend manhattan_ransac | spatiallm | dual`).
2. **Stage B (`LaserScaleSolver`)**: Solves closed-form weighted isotropic scale `s*` (plus optional bounded orthogonal `(sx*, sy*)` refinement via `--allow-piecewise-axis`) from 1..N laser anchors and exports millimeter AutoCAD R2000 `.dxf`, `LayoutTopology` JSON, residual report, and top-down overlay PNG.
3. **Stage C (`ReprojectionAlignmentVerifier`)**: When VGGT `--cameras-json` and `--keyframe-dir` are supplied, projects calibrated 3D walls, doors, and windows back into original keyframes with an analytical wall Z-buffer, writes red/amber/green `reprojection_xray.png`, and refines shifted openings along their parent wall tangent only when multi-view alignment strictly improves.
```bash
# Pure CPU point-cloud + laser-anchor calibration (zero extra LLM weights):
archlux video-to-layout \
  --point-cloud site_scan.ply \
  --backend manhattan_ransac \
  --laser-anchors '[{"wall_id_or_pair":"wall_0","measured_mm":4200.0}]' \
  --out-dir out/site_layout

# Full Stage A/B/C GPU video run (VGGT + SpatialLM + Laser + 3D X-Ray):
archlux video-to-layout \
  --video walkthrough.mp4 \
  --backend dual \
  --laser-anchors anchors.json \
  --out-dir out/site_layout
```

### Phase 1 — Define & Calibrate Single-Source Plan (`G17`)
1. Model rooms, structural walls, hinged doors (with explicit `hinge_at` & `swing_side`), glazing, furniture/joinery footprints, wet zones, `CalibrationRef` anchors, and `DimensionChainSpec` totals in SI meters right-handed Z-up (`+X` East, `+Y` North, `+Z` Up) using `archlux.plan_schema.ArchitecturalPlan`.
2. Run deterministic calibration, dimension-chain closure, `>= 850mm` walkway clearance, and zero door-swing collision verification:
   ```bash
   archlux lint-plan my_plan.json
   # Built-in reference plans: archlux lint-plan demo01 | demo02
   ```
   *Exit code `1` blocks delivery if scale drift `> 1.5%`, dimension chain mismatch `> 5mm`, walkway `< 850mm`, or a hinged door leaf collides with furniture.*

For Malaysian residential work, run `archlux lint-malaysia spec.json`. Inspect `summary.checks` for measured values, thresholds, references and advisory warnings. Check the state gazette before approval. The ArchLux profile uses the original 255 mm stair going. The 2021 model amendment uses 275 mm.

### Phase 2 — Route 5-Layer 3D MEP Network (`G16`)
1. Generate orthogonal 3D conduit & plumbing paths across 5 segregated systems (`lighting`, `power`, `data_elv`, `water_supply`, `drainage`), placing lighting switches automatically on the **door latch/handle side at `1,300mm` height** and routing data/fiber cables with `>= 300mm` EMI separation from parallel power trunks:
   ```bash
   archlux mep --plan my_plan.json --out-json out/mep_5layer.json
   ```
2. Verify `G16_MEP_CONSTRUCTION_RULES`:
   - Zero switches hidden behind hinged door swing arcs.
   - Zero unprotected low outlets inside wet-zone splash envelopes (`>= 1,400mm` height or `IP44+` & `>= 600mm` from shower/basin).
   - Gravity drainage runs strictly `>= 1.0%` downward slope toward the stack.
   - Zero parallel `< 100mm` power/data EMI clashes.

### Phase 3 — Export AutoCAD DXF, Swiss Bilingual SVG & Bill of Quantities
Export millimeter AutoCAD R2000 (`AC1015`, `$INSUNITS = 4`) layered CAD (`01_SHELL`, `02_FURNITURE`, `03_LIGHTING_RCP`, `04_ELECTRICAL_MEP` + 5 MEP sub-layers, `05_DIMENSIONS`), Swiss-minimalist bilingual SVG dimension-chain plans, and a physical quantity schedule from the same plan. Use each item’s quantity with its unit (m², m or pcs).
```bash
archlux cad-bq --plan my_plan.json \
  --out-dxf out/floorplan_mep.dxf \
  --out-svg out/floorplan_bilingual.svg \
  --out-bq-md out/bq_report.md \
  --out-bq-html out/bq_report.html \
  --out-bq-json out/bq_report.json
```

Use `archlux export-junctions-dxf --out out/details.dxf` for standard sections and matching SVG. Run `lint_architectural_junction_detailing(scene)` and `lint_wet_area_drop_and_plinth(scene)` on the project assemblies. Check actual skirting height and depth before sizing a cabinet notch. Paths use metres and section dimensions use millimetres.

### Access, fabrication and closeout (`G55–G57`)

Use the [site measurement guide](https://github.com/JakeBilu/archlux/blob/main/docs/accessibility-stairs-handover.md) and editable inputs from the [access](https://jakebilu.github.io/archlux/accessibility_lab.html), [stair](https://jakebilu.github.io/archlux/staircase_lab.html) and [handover](https://jakebilu.github.io/archlux/handover_punchlist_lab.html) labs.

```sh
archlux accessibility --input access.json --out-svg out/access.svg --out-csv out/rooms.csv
archlux staircase --input flight.json --out-svg out/flight.svg --out-csv out/treads.csv
archlux handover-punchlist --input defects.json --out-svg out/defects.svg --out-csv out/retests.csv
archlux benchmark-studio --with-handover-suite
```

- For G55 measure the finished room, selected turn centre, fixture rectangles, doorway, threshold, ramp, shower seat and grips. Verify the installed wet finish and barefoot suitability separately.
- For G56 enter the actual structural floor height, every raw rise and both end finishes. Verify winder arcs, gaps and hand support. Reconcile with the G40 flight and headroom.
- For G57 provide only room codes, numeric pin IDs, surveyed coordinates, fixed categories and measured inspection records. Require independent verification after rectification for major and critical items. Obtain RCD records from a competent electrical person.

Use `--demo` for a synthetic check. Inspect the complete gate result and every warning. A drawing can accompany a hold. Confirm all field measurements and signed evidence before issue.

### Roof, fire and structural checks (`G52–G54`)

Use the [measurement guide](https://jakebilu.github.io/archlux/roof-fire-structure.md) and physical inputs from the [roof](https://jakebilu.github.io/archlux/roof_stormwater_pv_lab.html), [escape](https://jakebilu.github.io/archlux/fire_egress_lab.html) and [structural](https://jakebilu.github.io/archlux/structural_screening_lab.html) workbenches. These are early design screens. Obtain endorsement by a Professional Engineer (PE), Principal Submitting Person (PSP) and Bomba as applicable. A passing screen grants no approval.

```sh
archlux roof-stormwater-pv --input docs/examples/roof-stormwater-pv.json --out-svg out/roof.svg --out-csv out/runoff.csv
archlux fire-egress --input docs/examples/fire-egress.json --out-svg out/escape.svg --out-json out/fire.json
archlux structural-screening --input docs/examples/structural-screening.json --out-csv out/loads.csv --out-json out/walls.json
archlux benchmark-studio --with-safety-suite
```

- For G52 use local design intensities, exposed wall projections, the shallowest gutter section and independent emergency discharge. Check each PV module against access strips, valleys and skylights. Verify real outlet charts and supporting members.
- For G53 classify occupancy with the PSP. Trace actual walking centrelines through each bend to clear, independent exits. Identify shared discharges. Check bedroom rescue access, interconnected smoke and heat detection, KELUAR signs, luminaires and ABC reach. Use `--preset office` for a 20-person Level 3 example.
- For G54 measure each baseline, existing void, pier face, removal interval and proposed opening. Verify retained masonry behind both seats. Check both removal ratios and overlapping wet loads. Refer structural or party-wall changes, major removals and cuts close to piers for PE and PBT review before demolition.

### Plumbing, sheet layouts and physical takeoff (`G49–G51`)

Use the [measurement guide](https://jakebilu.github.io/archlux/plumbing-nesting-takeoff.md) and the three synthetic input templates. The [plumbing](https://jakebilu.github.io/archlux/sanitary_plumbing_lab.html), [nesting](https://jakebilu.github.io/archlux/sheet_nesting_lab.html) and [takeoff](https://jakebilu.github.io/archlux/quantity_takeoff_lab.html) labs export offline JSON inputs, SVG drawings and CSV registers.

```sh
archlux sanitary-plumbing --input docs/examples/sanitary-plumbing.json --out-svg out/riser.svg --out-json out/water.json
archlux sheet-nesting --input docs/examples/sheet-nesting.json --out-csv out/cutlist.csv --out-svg out/layout.svg
archlux quantity-takeoff --input docs/examples/quantity-takeoff.json --out-csv out/trades.csv --out-json out/drift.json
archlux benchmark-studio --with-physical-suite
```

- For G49 measure every run and fall, outside diameter, cover, recess, water seal, cleanout and first vent. Check peak kitchen discharge, retention and removal height. Check storage and booster head at flow plus upper-floor gravity service. Obtain structural approval before any slab chase. A licensed plumber and submitting person must verify the design.
- For G50 separate stock by material, finish and thickness. Keep visible grain along the specified length. Use the outside arc and both tails on bends. Review every seam, check kerf and retain the offcut register. Issue fabrication files only from a passing audit.
- For G51 use surveyed polygons, verified apertures, cabinet contacts and exposed ends. Measure shower and dry perimeter separately. Review deviations above 2% and resolve holds above 5% at default settings. Record quantities only in physical units.

### Drawing, electrical and daylight review (`G46–G48`)

Use the [measurement guide](https://jakebilu.github.io/archlux/cad-db-daylight.md) and remove private context from all public examples. The [DXF lab](https://jakebilu.github.io/archlux/dxf_cad_lab.html), [board lab](https://jakebilu.github.io/archlux/db_panel_lab.html) and [daylight lab](https://jakebilu.github.io/archlux/daylight_glare_lab.html) export compatible measurement inputs. Keep measured projects outside the public tree.

```sh
archlux dxf-cad --input docs/examples/dxf-cad.json --out-dxf out/plan.dxf
archlux dxf-cad --check out/plan.dxf --json
archlux db-panel --input docs/examples/db-panel.json --out-json out/board.json --out-svg out/board.svg --out-csv out/board.csv
archlux daylight-glare --input docs/examples/daylight-glare.json --out-json out/grid.json
archlux benchmark-studio --with-design-suite --out-md out/design.md
```

- Use `dxf-cad` for the tagged AC1027 drawing. Verify dimension drift, wall and tick intersections, overhead outlines and front markers. Preserve the drawing’s native XDATA for readback.
- Enter the actual supply and device ratings, one-way runs, ambient and grouping. Keep existing phase locks. Confirm EV protection, residual trip ratings, spare positions and applicable cable data with a competent electrical designer.
- Set the solar or civil clock explicitly. Check multiple seasons and hours, the clear shaft dimensions and the orientation of each screen. Treat sDA and ASE as representative-day proxies. Reconcile room dimensions with G43 and G44.

### Building physics and project readiness (`G43–G45`)

Use the [measurement guide](https://jakebilu.github.io/archlux/building-physics.md) and synthetic templates in `docs/examples/`. Keep measured inputs outside the public repository. For `G43` supply the design day, local solar hour, glazing orientation, SHGC, measured occupation and outside air. Check the riskiest hours, rated equipment data, throw targets, charge length, each drain station and permitted discharge. For `G44` use six tested coefficients per material where available. Apply feasible treatment areas to free surfaces and rerun all six bands, flutter pairs, speech and leakage checks. These estimates require professional verification.

```sh
archlux tropical-hvac --input docs/examples/tropical-hvac.json --out-json out/cooling.json
archlux acoustics --input docs/examples/acoustics.json --out-json out/acoustics.json
archlux audit-project --preset semi-d --out-manifest out/project.json
archlux audit-project --input out/project.json --out-json out/readiness.json --out-html out/readiness.html
```

In the manifest, group measured `G33–G44` and `G46–G57` specifications by room for the 25-gate cockpit. Share one XYZ origin in millimetres and place ducts and beams in the kitchen's `coordination` object. `G45` is derived. Check the full matrix for omissions, review each warning and resolve every hold. A score alone cannot authorize release. The [Studio Cockpit](https://jakebilu.github.io/archlux/studio_cockpit.html), [tropical cooling lab](https://jakebilu.github.io/archlux/tropical_hvac_lab.html) and [acoustics lab](https://jakebilu.github.io/archlux/acoustics_lab.html) export compatible inputs offline.

### Landed site coordination and takeoff (`G39–G42`)

Use the relevant measurement object in `docs/examples/` or export one from `docs/wetworks_lab.html`, `docs/facade_stair_lab.html`, `docs/cctv_poe_lab.html` or `docs/entrance_gate_lab.html`. Keep private measurements outside the public repository. Pass only numeric dimensions and approved trade fields into wet-works sheets.

```sh
archlux wetworks --input docs/examples/wetworks.json --out-svg out/site.svg --out-html out/site.html
archlux wetworks --check out/site.svg --json
archlux facade-stair-qa --input docs/examples/facade-stair.json --out-json out/stair.json
archlux cctv-poe --input docs/examples/cctv-poe.json --out-json out/coverage.json
archlux entrance-gate-qa --input docs/examples/entrance-gate.json --out-json out/entrance.json
archlux benchmark-studio --with-landed-suite --out-md out/landed.md
```

For masonry and infill, verify the paired elevation, surveyed height and sill level. State counter tiling workmanship and tile supply separately. Check the stair’s tightest point and any Malaysian model by-law differences against the applicable state gazette. Test both directions of camera coverage and exclude private spaces before considering the score. Use finished pier faces and actual vehicle and hardware data. Confirm ratings, wind design, detailing, control safety and site conditions with the responsible professionals. See `docs/landed-site.md`.

### Interior construction and fabrication review (`G35–G38`)

Start from the relevant measured JSON in `docs/examples/` or export the inputs from `docs/wet_area_lab.html`, `docs/wardrobe_lab.html` or `docs/ceiling_cove_lab.html`. Replace synthetic dimensions with verified measurements. Use millimetres and retain explicit units on areas, slopes, loads and durations.

```sh
archlux wet-area-qa --input docs/examples/wet-area.json --out-checklist out/ponding.json
archlux wardrobe-qa --input docs/examples/wardrobe.json --out-json out/lift.json
archlux ceiling-cove-qa --input docs/examples/ceiling-cove.json --out-json out/sightlines.json
archlux shop-sheet --input docs/examples/shop-sheet.json --out-svg out/sheet.svg --out-html out/sheet.html
archlux shop-sheet --check out/sheet.svg --json
archlux benchmark-studio --with-craft-suite --out-md out/benchmark.md
```

Record the failing target, measured value and required clearance. Check intermediate screed stations, lift contacts and both eye heights even when the displayed view looks clear. For the shop sheet, verify that the bay widths close and the drawing passes readback. Keep the screen results separate from the site water test, structural approval and manufacturer installation details. See `docs/craft-suite.md` for coordinates and limits.

### Phase 4 — Convert Custom Material Swatches to Physics-Banded PBR (`G18`)
Convert any flat architectural swatch photo into 6 energy-conserved PBR maps (`albedo.png`, `normal_gl.png`, `roughness.png`, `metallic.png`, `ao.png`, `height.png`) plus `blender_material.json` & `apply_blender_material.py` across **6 profiles** (`matte_wood_laminate`, `honed_stone_porcelain`, `woven_fabric_boucle`, `brushed_metal_anodized`, `fluted_wood_slats`, `glazed_ceramic_tile`) with automatic phone-flash glare suppression, and inspect live in `docs/swatch_lab.html`:
```bash
archlux swatch-to-pbr swatch.jpg \
  --profile honed_stone_porcelain \
  --make-seamless \
  --out-dir out/pbr_swatch
```
- Enforces **`G18_SWATCH_PBR_ENERGY_AND_FLATNESS`**: albedo `mean <= 0.76` & `p99 <= 0.82`, unit-length OpenGL `+Y` normals, and vein-flatness `>= 92%` (preventing dark marble veins or wood knots from becoming fake normal-map craters).

For close-ups, pass a swatch result or a Blender material to `archlux.surface_imperfections`. Set the physical map span. Use a live shader for view-dependent wipes. Keep HPL seams off post-formed surfaces.

### Phase 5 — Compile Two-Stage Editorial Photography Prompts & Style Recipe
Select one of 6 curated luxury architectural style presets (`milanese-quiet-luxury`, `roman-travertine-wabi-sabi`, `swiss-minimalist`, `nordic-warm-oak`, `tokyo-japandi`, `tropical-modern`):
```bash
archlux prompt --list-styles
archlux prompt \
  --room living \
  --style milanese-quiet-luxury \
  --time-of-day afternoon_sun \
  --stage2-occupants \
  --format markdown
```
- **Stage 1**: Enforces `1.35m` eye-level two-point tilt-shift perspective (`35–50mm`, `f/2.2–2.8`), `45°` oblique natural sun, `3000K` localized cove/under-cabinet LEDs + `4000K` neutral ceiling downlights + `6500K+` north sky, and `albedo <= 0.76`.
- **Stage 2**: Produces a **100% geometry-locked** image-to-image photography refinement prompt (zero wall/joinery distortion) with optional **`1/15s` tripod slow-shutter `Motion-Blurred Occupants`** plus a structured `G1–G15` VLM QA audit prompt.

### Phase 6 — Blender 5.2+ Cycles Corona-Grade Render & Studio Darkroom (`G1–G15`)
Before rendering, call `solve_tropical_gi_profile(wfr, scene=scene, portal_specs=openings)` from `archlux.gi_transport` and save the returned JSON. Run `archlux lint-gi gi.json` on this measured receipt. Check `unsupported_settings` and `unmeasured`. Cycles path guiding requires CPU support. The profile preserves the selected compute device.

When Blender 5.2+ is available on a GPU worker:
1. Apply `archlux.lighting.apply_dual_temp_daylight`, `archlux.materials.compile_scene_materials`, `archlux.craft_weathering` (UV-free 3D panel variation, gravity grime, damp porosity, ceramic glaze undulation), `archlux.forest_lawn` (`carpet_grass` / `cow_grass` with `edge_inward_lean=True`), `archlux.curtain_wind.simulate_breeze_curtain`, `archlux.micro_realism.apply_micro_realism_pass`, and `archlux.multipass.build_irradiance_separated_compositor`.
2. Run pre-render clay physical contact checks (`archlux.clay_contract.audit_clay_contracts` / `apply_clay_override`) and enforce pre-render scene gates `G1–G4`, `G7`, `G8`, `G11`, `G13–G15`:
   ```bash
   archlux lint-blend scene_master.blend
   ```
3. Run Gate `G21` multipass EXR verification (`archlux lint-studio-exr`), pre-exposure scene-linear camera optics (`archlux optics`), unattended Studio Masterclass Multi-Layer EXR optimization (`LightMix + AO + Cryptomatte + ACES 2.0 VFB`), and enforce post-render optical gates `G5`, `G6`, `G9`, `G10`, `G12`, `G22`:
   ```bash
   archlux lint-studio-exr renders/master_multilayer.exr
   archlux optics --input renders/master_linear.exr --out renders/master_optics.png --receipt renders/optics_receipt.json
   archlux lint-optics renders/master_optics.png --receipt renders/optics_receipt.json
   archlux studio-evolve \
     --exr renders/master_multilayer.exr \
     --out-png renders/master_final.png \
     --report renders/studio_telemetry.json
   archlux lint-image renders/master_final.png
   archlux benchmark-studio --out-md out/studio_benchmark.md
   archlux lightmix-lab --exr renders/master_multilayer.exr --out-html out/client_lightmix.html
   ```

### Phase 7 — Bake Dual-State Cycles GI & Export Zero-CDN WebGL2 VR Walkthrough
Bake the high-poly Blender 5.2+ `.blend` into a compact (`< 8 MiB`) dual-state Daylight (`128 spp`) + Night `3000K` (`96 spp`) WebP Baked-GI `.glb` via `archlux/bake_vr_glb.py`, then package the plan, 5-layer 3D tubular MEP X-Ray network, BQ takeoff, and `.glb` into a zero-CDN interactive WebGL2 walkthrough `.html` (either streaming a sibling `.glb` for web hosting OR base64-embedded for 100% offline `file://` double-click):
```bash
# Streaming web/GitHub Pages mode (fast <90 KB HTML + sibling baked-GI .glb):
archlux vr-export --plan my_plan.json --glb-url media/demo01_baked_gi.glb --out-html docs/viewer_demo.html

# 100% zero-CDN single-file offline double-click HTML (--embed-glb):
archlux vr-export --plan my_plan.json --glb out/scene_baked_gi.glb --embed-glb --out-html out/walkthrough_offline.html
```

---

Before rendering keyed meshes, run `archlux lint-shapekey-guard export.json` with intended and evaluated weights or dimensions. After a dual-UV bake, run `archlux lint-lightmap-atlas scene.glb`. Inspect the lightmapped primitive count. The compact single-UV viewer uses a different layout. See [export manifest and UV2 conventions](https://github.com/JakeBilu/archlux/blob/main/docs/export-guards.md).

### Plan an architectural film

Run `archlux plan-walkthrough --preset tropical-villa-16shot --out-json out/rig.json --out-svg out/film.svg --lint`. After editing in `docs/walkthrough_lab.html`, run `archlux plan-walkthrough --input archlux-villa-rig.json --lint`. Follow [the camera guide](https://github.com/JakeBilu/archlux/blob/main/docs/walkthrough.md) for Blender keyframes and user-supplied audio stems. Check the measured output before delivering sound.

### Print a scale model or check kitchen fabrication

Run `archlux maquette --input docs/examples/maquette.json --out-dir out/model --printer msla_compact_6in --scale 75 --auto-tile --json`. Check the assembly manifest, safe XYZ dimensions, resin relief and plate batches. Keep through-bores clear of supports. Use `msla_mid_10in` or `fdm_256` for a larger plate. [Inspect the maquette](https://jakebilu.github.io/archlux/maquette_lab.html).

Run `archlux kitchen-qa --input docs/examples/kitchen.json --json` or use measurements exported from the [kitchen lab](https://jakebilu.github.io/archlux/kitchen_qa_lab.html). Respect `HOLD_TEMPLATE_REQUIRED` until the exact model, cutout dimensions and corner radius are confirmed. Check hardware and appliance instructions and applicable rules with the fabricator. See the [measurement guide](https://github.com/JakeBilu/archlux/blob/main/docs/fabrication.md).

## Deterministic Code-Gate Reference (`G1–G57`)

| Gate | Scope | Mechanical Invariant Enforced |
|---|---|---|
| `G1–G4` | Pre-render `.blend` | Zero stripped 4K PBR textures, dual-temp sun/sky balance, Cycles Skylight Portals attached, irradiance-separated multipass compositor active |
| `G5–G6`, `G9–G10`, `G12` | Post-render image | Zero clipped flat-white sheer curtains, zero global yellow tungsten soup or coral LED wash, zero dead-black crushed walnut/leather shadows |
| `G7–G8`, `G11`, `G13–G15` | Pre-render geometry/mats | Zero floating soft furniture/planters, zero low-poly proxy soft goods, non-repeating bespoke relief/art UVs, open-pore clearcoat wood roughness, `1.0–2.5mm` micro-bevels |
| `G16` | 5-Layer 3D MEP | Door latch-side `1,300mm` switches, wet-zone `IP44+` & `>=600mm` splash clearance, `>=1.0%` gravity drainage slope, `>=100mm` power/data EMI separation |
| `G17` | Plan & CAD Geometry | Scale calibration drift `<=1.5%`, dimension-chain closure `<=5mm`, primary walkways `>=850mm`, zero hinged-door swing collisions |
| `G18` | Single-Swatch PBR | Albedo energy conservation (`mean <= 0.76`, `p99 <= 0.82`), unit-length OpenGL normals, vein-flatness `>= 92%`, seamless tile continuity |
| `G19` | Lightmapped glTF | Bounded finite UV2, isolated atlas bindings, no ShadowBack geometry |
| `G20` | Object export manifest | Verify active shape weights, dimensions and modifier visibility parity |
| `G21` | Multi-Layer Studio EXR | Finite float32 radiance, LightGroup energy sum conservation (`<=35%` residual), non-degenerate AO, physical `DiffCol` ceiling, and IEEE-754 float32 Cryptomatte manifest match |
| `G22` | Optical & CMOS Realism | Pre-exposure scene-linear optical finish receipt, blown `[255, 255, 255]` white ceiling (`<=0.8%`), and zero posterized zero-variance plastic shadow patches |
| `G23` | Tropical GI | Zero direct clamp, at least 12 diffuse bounces, active portals, dielectric albedo and IOR limits, warm coves. |
| `G24` | Malaysian screening | Measured residential dimensions, ventilation, stairs, guards, joinery, glazing and AC service space. |
| `G25` | Construction junctions | Open shadow reveals, protected wiring voids, skirting relief and upward cove lips. |
| `G26` | Wet areas | At least 20 mm drop, fall of at least 1:100, tiled plinth and drip edge. |
| `G27` | Perpendicular MEP (`lint-mep`) | 90° outward-normal `─∩(N)┼─` symbol snap, `0°` upright quantity/code labels, Existing vs. New channel isolation, `>= 120 mm` spacing, zero mid-span circuit crossings & ST Malaysia `>= 300 mm` wet-zone clearance. |
| `G28` | European wainscoting (`lint-wainscoting`) | Golden-ratio chair-rail proportion (`phi = 1.618`), automatic narrow-pier faux sliver frame culling, internal/external corner setbacks, baseboard skirting breathing margin & vertical column alignment. |
| `G29` | 2-way loops & 48V track (`lint-lighting-loops`) | Residential 1/2/3-way switch parity & zero orphans, `<= 4` gangs/plate, `0` diagram crossings, `>= 20%` 48V magnetic track driver current/power headroom, `<= 3.0%` worst-case round-trip DC voltage drop & `>= 150 mm` driver hatch access. |
| `G30` | Walkthrough camera and edit | Verify pitch, roll, shutter, speed, curvature, parallax, focus and wide/detail alternation against the frame bake. |
| `G31` | Harmonic micro-motion and two-stem audio | Check fan sampling, anchors, fabric and foliage sway, instrumental and ambient LUFS targets and the true-peak ceiling. |
| `G32` | Temporal LightMix & sequence coherence (`lint-lightmix-sequence`) | Verify C2 Day→Evening exposure & CIE `u'v'` smoothness, safe `CryptomatteGroupGrade` bounds, matched cross-room exposure/white-balance spread, and zero per-frame `G5–G12` optical regressions. |
| `G33` | Printability (`maquette`) | Verify each keyed STL against the safe envelope, manifold topology, wall and mullion widths and resin cup relief. |
| `G34` | Kitchen joinery (`kitchen-qa`) | Check modules, template lock, stone webs, grip, appliance and drawer gaps, ventilation, wet zone and rear services. |
| `G35` | Wet area (`wet-area-qa`) | Check local falls, flood coverage and freeboard, upturns, seat support and tile cuts. |
| `G36` | Wardrobe (`wardrobe-qa`) | Check stock and bends, lift sweep, top-hung doors, rear service space, notches and aisle. |
| `G37` | Ceiling (`ceiling-cove-qa`) | Trace sightlines, check wash clearance, drain fall, access hatch, track and pelmet. |
| `G38` | Shop sheet (`shop-sheet`) | Check four views, annotation bounds and all label and leader intersections in the SVG. |
| `G39` | Wet works (`wetworks`) | Require exterior callouts, paired wall elevations, counter scope and verified SVG content. |
| `G40` | Stairs and façades (`facade-stair-qa`) | Check the developed pitch, laminated guards, mullion deflection and weather sill. |
| `G41` | Camera layout (`cctv-poe`) | Check optical interlock, doorway faces, animal and private zones, glass, fans, cooling and power. |
| `G42` | Entrance (`entrance-gate-qa`) | Check finished opening, gate reach, apron clearance, leaf gravity moment and swing. |
| `G43` | Cooling (`tropical-hvac`) | Check kW, BTU/h, nominal HP, moisture, drafts, refrigerant run and gravity drainage. |
| `G44` | Acoustics (`acoustics`) | Check six decay bands, flutter, treatment quantities, speech clarity and door leakage. |
| `G45` | Project (`audit-project`) | Aggregate the declared scope, test shared clearances and export JSON and printable HTML. |
| `G46` | Architectural CAD (`dxf-cad`) | Verify 1:1 units, chain closure, text clearance, arcs, upper cabinets and seat bearings. |
| `G47` | Distribution board (`db-panel`) | Review demand, phase spread, DIN ways, residual protection, EV circuits and cable losses. |
| `G48` | Solar access (`daylight-glare`) | Check illuminance, reflectance, direct glare, well efficiency and sampled exposure. |
| `G49` | Sanitary plumbing (`sanitary-plumbing`) | Check grades, trap seals, venting, grease retention, reserve and pump duty. |
| `G50` | Sheet cutting (`sheet-nesting`) | Check locked orientation, seams, cold bends, blade loss and offcuts. |
| `G51` | Physical quantities (`quantity-takeoff`) | Compare eight declared quantities with measured drawings. |
| `G52` | Roof and PV (`roof-stormwater-pv`) | Check peak flow, blocked outlets, overflow, roof covering, PV clearance and mass. |
| `G53` | Life safety (`fire-egress`) | Check occupants, doors, routes, bedroom windows and fire equipment. |
| `G54` | Structural screening (`structural-screening`) | Review demolition, lintels, overlapping loads and mandatory referral triggers. |
| `G55` | Access (`accessibility`) | Check wheelchair turning, rescue opening, seated support, wet surface and ramp. |
| `G56` | Stair fabrication (`staircase`) | Check finished steps, stride, radial going, guard gaps and rails. |
| `G57` | Closeout (`handover-punchlist`) | Check each snag, test result and verification status. |

## Hard Agent Guardrails
- **Zero External CDN in Browser Labs**: Never inject `<script src="https://...">` or remote Google Fonts into exported offline `.html` walkthroughs or `docs/swatch_lab.html`; they must open with zero console errors via local `file://` double-click.
- **Protect measurements and identities.** Keep private information outside public examples. G50–G57 accept only physical engineering quantities and the fixed measurement fields.
- **Always Verify with Exit Codes**: Treat `archlux lint-plan`, `archlux swatch-to-pbr`, `archlux lint-blend`, and `archlux lint-image` returning exit code `0` as the mandatory definition of done.
