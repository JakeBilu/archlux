# Interior finish, GI and construction checks

Run these examples at the repository root. All three commands work without Blender. They write JSON to standard output, returning 0 for `PASS` or `WARN` and 1 for `FAIL`.

```sh
archlux lint-gi docs/examples/gi-receipt.json
archlux lint-malaysia docs/examples/malaysia.json
archlux export-junctions-dxf --out out/details.dxf
```

The export checks the standard assemblies with G25 and G26 and writes `out/details.dxf` and `out/details.svg`. Use the Python gates on a project scene to check its actual dimensions.

## Finish maps and shader groups

Each function in `archlux.surface_imperfections` accepts a `SwatchPBRResult`, its `to_map_dict()` output or a Blender material with a Principled BSDF. Arrays are normalized float32. The functions return fresh map dictionaries. A Blender call inserts a named world-space group and returns its parameters. Reapplying a group replaces its internal graph while preserving upstream connections.

```python
import numpy as np
from archlux.surface_imperfections import (
    apply_cleaning_wipe_microtraces,
    apply_rectified_tile_lay_variance,
)

maps = {"roughness": np.full((512, 1024), 0.35, np.float32)}
tiles = apply_rectified_tile_lay_variance(maps, size_m=(2.4, 1.2))
preview = apply_cleaning_wipe_microtraces(tiles, size_m=(2.4, 1.2), view_angle_deg=80)
```

| Effect | Parameters and interpretation |
| --- | --- |
| `apply_cleaning_wipe_microtraces` | Cloth arcs or `pattern="finger_smudge"` cover 14% by default. Dielectric Fresnel gates the roughness change over 60–85°. Map previews use a scalar or per-pixel angle, default 75°. Blender uses the incoming ray. |
| `apply_skimmed_plaster_and_roller_stipple` | A 620 mm skim wave with 0.09 mm amplitude plus 2.8 mm roller grain modifies existing normals. The albedo cap is 0.76. |
| `apply_rectified_tile_lay_variance` | The 600 × 1,200 mm pitch includes the 2 mm joint. Per-tile slopes are bounded at 0.18°. A 0.5 mm bevel precedes the 0.8 mm recessed cement strip. AO attenuation depends on recess divided by width. |
| `apply_hpl_phenolic_seam_and_edge_wear` | Specify `panel_size_mm` and fractional `handle_uv`. A flat panel has a 0.75 mm kraft line. `post_formed=True` or `radius_mm >= 65` removes the line while retaining local handle polish. |

World-space projections assume one Blender unit per metre. A map's `size_m` is its full physical width and height. Its row zero is the upper edge. Use 0.25 mm texels or finer to resolve the tile chamfer. Coarser previews preserve at least one joint sample and filter the roller grain. For changes of view, use the material group so the wipe response tracks the camera.

## G23 · Tropical GI

`solve_tropical_gi_profile(wfr)` returns the proposed `cycles` and `sky` settings. Pass a Blender scene to apply them and return a measurement receipt. Supply opening transforms through `PortalSpec`, or mark existing window area lights with `is_window`. Names containing `Window`, `Portal` or `Skylight` are also recognized. An unplaced profile provides no evidence of a portal, so G23 rejects it for a daylit room.

```python
import bpy
import json
from pathlib import Path
from archlux.gi_transport import solve_tropical_gi_profile
from archlux.lighting import portal_spec_from_bounds
from archlux.lint_gate import lint_path_guiding_gi_transport

portal = portal_spec_from_bounds("Window", (1, 0, 0.8), (3, 0, 2.3), outward="-Y")
scene = bpy.context.scene
receipt = solve_tropical_gi_profile(0.15, scene=scene, portal_specs=[portal])
Path("gi.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
report = lint_path_guiding_gi_transport(scene, strict=False)
```

The reference sky uses the equinox at 10:00 apparent solar time at 1.49° N. The humid-air settings and effective disc width are design presets. Replace them with site weather and solar data for a specific exposure study. Blender 5.2 names the Nishita sky [Single Scattering](https://docs.blender.org/manual/en/5.2/render/shader_nodes/textures/sky.html). The builder guards version-specific fields and disables the extra sky disc when an active sun already exists. It leaves the compute device unchanged. [Cycles path guiding](https://docs.blender.org/manual/en/5.2/render/cycles/render_settings/sampling.html) requires CPU support. Enabling a property alone cannot demonstrate convergence or GPU guiding.

[G23 input example](examples/gi-receipt.json) includes the following evidence.

- `cycles.sample_clamp_direct` must be zero and `cycles.diffuse_bounces` at least 12. Explicitly disabled guiding or light tree fails the check.
- Each declared daylight opening needs an active area light with `is_portal: true`. Set `window_count` to audit multiple openings. A serialized receipt may supply `portal_count` when individual lights are unavailable.
- Diffuse albedo channels must be at most 0.78. Dielectric IOR must be at least 1.33. Supply a measured `max_diffuse_albedo` for a textured material. The receipt lists unevaluated sockets under `unmeasured`.
- Specify the `kelvin` light property and a `Cove` or `Downlight` role. General lights must have a color temperature at least as high as the coves.

The CPU estimator solves `B = E + diag(rho) F B` per linear RGB channel. A scalar describes a neutral patch. Use an RGB tuple per patch to model color bleed. For N equal patches the off-diagonal view factor is `1 / (N - 1 + WFR)`. A one-patch cavity permits diffuse self-view. The aperture carries the remaining energy out of the model.

```python
from archlux.gi_transport import estimate_multibounce_radiosity_equilibrium

result = estimate_multibounce_radiosity_equilibrium(
    {"ceiling": 0.72, "walls": (0.72, 0.38, 0.21), "floor": 0.32},
    aperture_wfr=0.15, cove_3000k_watts=30, downlight_4000k_watts=60,
)
assert abs(result["energy_residual_watts"]) < 1e-9
```

`bounce_amplification` counts repeated reflections. `absorbed_watts + escaped_watts` should equal the injected optical power. `delta_uv` is the CIE 1976 u′v′ displacement of the equilibrium color from the source mixture. Compare `cove_to_downlight_ratio` at the sources with `equilibrium_cove_to_downlight_ratio` after interreflection. Both ratios are null when downlight power is zero. The equal-patch estimate omits geometric occlusion and luminaire efficiency.

## G24 · Malaysian residential screening

Use the [complete JSON example](examples/malaysia.json), pass an `ArchitecturalPlan` to `audit_malaysia_standards`, or tag measured Blender volumes with `archlux_type` set to `room`, `window`, `stair`, `balustrade`, `joinery`, `glazing` or `ac`. Supply the same measurement fields as custom properties. Room cuboids provide width, depth and clear height. Windows without endpoints need `room_id`. A scene-level `archlux_malaysia` JSON string can supply a whole specification.

Each row in `summary.checks` contains a target, rule, observed value, operator, threshold, unit, verdict and citation. `summary.counts` includes advisory findings. `strict=True` raises `ArchLuxGateError` on failure. Checks apply to the supplied elements. Confirm missing design information with the project team.

**Scope matters.** The [federal model by-laws](https://jkt.kpkt.gov.my/wp-content/d/sites/default/files/2022-10/UKBS%201984%201C.pdf) are a reference. [State gazettes and amendments](https://jkt.kpkt.gov.my/uniform-building-by-law-1984-ubbl-1984-amendments-which-is-gazzetted-according-to-the-state-authority) control local requirements. A passing screen cannot establish statutory approval.

| Topic | Screening rule and basis |
| --- | --- |
| Room area | UBBL 42 allocates 11, 9.3 and 6.5 m² by habitable-room order. The profile assumes living space first, then the first bedroom, then other bedrooms. Use `is_first_bedroom` to control bedroom order. Clear width is at least 2,000 mm. Kitchens use 4.5 m² and 1,500 mm. |
| Headroom | UBBL 44(1)(a) uses 2,500 mm for living rooms and bedrooms. ArchLux warns below 2,600 mm and applies 2,500 mm to kitchens and 2,200 mm to service spaces. These are stricter design targets than the model’s 2,250 mm kitchen and 2,000 mm bath heights. Stair headroom uses 2,000 mm per 110(2). |
| Openings | UBBL 39(1) uses 10% daylight and 5% operable area. Set `min_ventilation_pct` up to 10 for a higher project target. Plan windows are clipped to the room wall. Fixed panes contribute no free opening. ArchLux also checks a naturally ventilated bath against the 0.2 m² opening in 39(4). |
| Mechanical exhaust | Windowless baths and stores require declared ducting and at least 10 ACH in this profile. UBBL 41 and Third Schedule items 9–10 distinguish types of enclosed space and alternative rates. |
| Stairs and guards | The [original 106(1) wording](https://jkt.kpkt.gov.my/wp-content/d/sites/default/files/2019-06/1a.%20Uniform%20Building%20By-Laws%201984-M.P.U.%2016_1985.pdf) supplies the 180 mm rise and 255 mm tread. **The 2021 model amendment uses 275 mm.** Check local adoption. UBBL 116 addresses accessible edges at a drop of at least 1.8 m. ArchLux screens all supplied guards at 1,000 mm height, a maximum 100 mm opening and no ladder rails. The 3 mm rise tolerance and child-safety checks are project criteria. |

Trade references prefixed `ArchLux tropical detail` record the selected specification. Verify dimensions against product data and consultant drawings.

- J1–J5 check 65 mm HPL cold bends, 55 mm recessed plinths, single-sheet width at most 1,220 mm or an expressed split, and substrate selection. Specify `substrate` separately from `finish`. Use aluminium honeycomb, SS304 or tiled concrete for heavy wet bases. Dry joinery accepts HMR or ENF multilayer plywood.
- G1–G3 within the trade profile check exterior-rated aluminium, multipoint locking, stepped tracks and weep drainage. A declared safety glass field refers to MS 1498:2017. This does not test glass performance or certify the frame.
- M1–M5 check 280 mm clear cassette space, wall-split access, beam cuts, [gravity drain fall of 1:100](https://my.daikin.eu/content/dam/document-library/installation-manuals/ac/vrv/fxzq-m/FXZQ20-50MVE_Installation%20manuals_English.pdf#page=12) and 180–220 mm at a double S-fold pelmet. Use `pumped_drain` for a pumped section and check the downstream gravity section separately.

[CIDB CIS 7:2021](https://www.cidb.gov.my/wp-content/uploads/2023/08/PREVIEW-CIS7_2021.pdf#page=6) covers workmanship assessment. [MS 1525:2019](https://www.seda.gov.my/ms/pdfdownload/malaysian-standards-ms-1525-2019-energy-efficiency-and-use-of-renewable-energy-for-non-residential-buildings/) covers non-residential energy efficiency. Neither supplies the residential craft dimensions above.

## G25 and G26 · Measured junctions

[Open the 1:1 SVG sheet](junction-details.svg). Each path uses SI metre pairs in plan and an elevation in metres. Positive offsets are to the left of travel. Repeat the first point to close a perimeter. The builders reject returning, intersecting and too-short paths. Cabinet and stove assemblies use +X along the wall and +Y into the room. All parameters ending in `_mm` use millimetres.

```python
from archlux import architectural_junctions as details
from archlux.lint_gate import (
    lint_architectural_junction_detailing, lint_wet_area_drop_and_plinth,
)

cabinet = details.build_cabinet_with_service_void_and_scribes(door_count=3)
skirting = details.build_wall_skirting_junction([(0, 0), (1.2, 0)])
wet = details.build_wet_area_drop_curb([(0, 3), (1, 3)], dry_z=0)
lint_architectural_junction_detailing([cabinet, skirting])
lint_wet_area_drop_and_plinth(wet)
```

In Blender, each call links a tagged collection of closed meshes. Pass `create_blender=False` to build only the numerical geometry. `Junction.parts` provides `profile_mm`, SI vertices, faces, bounds and signed volumes. `Junction.to_dict()` yields a JSON receipt. Pass the scene to a gate to remeasure evaluated meshes. Keep the original assembly axes and profile topology when editing. The cabinet collision test divides the notched end panel into two occupied boxes. The skirting test uses one box per run. AABB checks on skewed assemblies are conservative. Geometry that changes the vertex count needs a fresh section measurement.

| Detail | Builder and critical witness dimensions |
| --- | --- |
| DTL-01 | `build_gypsum_shadow_gap` • folded black return with a 12 × 15 mm clear channel |
| DTL-02 | `build_anti_darkband_cove` • 120 mm shelf, 22 mm upstand and 75 mm LED setback. A geometric sightline checks occlusion at the upper wash. |
| DTL-03 | `build_curtain_pelmet_pocket` • 200 × 160 mm pocket, two slotted tracks and 18 mm backing |
| DTL-04 | `build_cabinet_with_service_void_and_scribes` • 35 mm rear void, 18 mm filler, 10 mm shadow, 1.8 mm reveals, 60 × 45 mm toe kick and stepped gable relief |
| DTL-05 | `build_wet_area_drop_curb` • 35 mm drop, 8 mm chamfer, 12.5 mm fall over 1,000 mm |
| DTL-06 | `build_wall_skirting_junction` • `tile_jolly_miter` or `flush_plaster_reveal` with a 10 × 10 mm gap |

`build_concrete_stove_plinth_and_drip_edge` adds an 85 mm tiled plinth and an open 4 × 4 mm groove under the overhang. G25 rejects a closed reveal, a cabinet collision, less than 25 mm behind electrified cabinets, or an obstructing cove lip. G26 requires a drop of at least 20 mm and a fall of at least 1:100. The standard curb builder uses 25–50 mm. Coordinate accessible routes, waterproofing and trap details separately.

The DXF is ASCII R2000 (`AC1015`) with `$INSUNITS=4` and native aligned dimensions. The SVG uses the same plotted witness lines and model-space measurements. Print at actual size and verify the 1,000 mm witness before measuring a paper plot.
