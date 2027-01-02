# Multi-Scene Studio Post-Stack Benchmark & Gate `G21`

ArchLux `v0.6.2` adds deterministic CPU verification for multi-layer Blender 5.2+ Studio EXR pipelines and a reproducible 4-room lighting benchmark (`archlux.studio_benchmark`).

## Gate `G21` · Multi-Layer Studio EXR Integrity

Run `archlux lint-studio-exr scene_layers.exr` before burning post-processing or evolution loops. It prints JSON and exits `1` on any violation:

- **Finite float32 radiance**: rejects `NaN`/`Inf` values across `Beauty`, `LG_*`, `Reflect`, `Trans`, `AO`, and `DiffCol`.
- **LightGroup energy conservation**: sums all `LG_*` layers and flags empty LightGroups or `>35%` missing/ungrouped light energy relative to `Beauty`.
- **Non-degenerate AO pass**: catches unplugged constant-black (`0.0`) or constant-white (`1.0`) ambient occlusion passes.
- **Physical `DiffCol` ceiling**: blocks whitewashed diffuse albedo passes (`mean > 0.85`).
- **Cryptomatte IEEE-754 float32 check**: decodes the `cryptomatte/*/manifest` header hashes against `CryptoMaterial00..02`. Exporting a Multi-Layer EXR at 16-bit half-float silently truncates Cryptomatte IDs so every mask returns `0%` coverage; `G21` catches this immediately on CPU.

## Per-Room Dynamic LightMix Solver & 6-Pass Linear Post-Stack

`archlux.studio_stack` solves lighting room-by-room in linear HDR space without re-rendering:

1. **Room archetype classification**: separates `daylit_window_hero`, `semi_daylit_deep_room` (attenuated ambient skylight `LG_Sky < 0.11`, even when a localized direct sun patch hits a wall), `twilight_blue_hour` (zero direct sun + cool indigo interior sky `B/R >= 1.25` + layered warm evening accents), and `windowless_boutique_zone`.
2. **4000K downlight vs. 3000K accent balance (`LG_Downlight`)**: in windowless walk-in closets and deep rooms, boosts neutral `4000K` ceiling downlights while trimming overpowering `3000K` shelf/cove strips.
3. **Closed-form neutral-wall warm-cast guard**: uses raw `DiffCol` to locate bright neutral plaster walls (`albedo >= 0.45`, low chroma) and attenuates warm accents whenever their `R - B` wall bias exceeds the neutral ceiling (`G6` / `G9b`).
4. **Localized sun-patch soft shoulder (`soft_compress_sun_hotspot`)**: asymptotically rolls off clipped direct-sun patches (`LG_Sun > 1.65` linear) while leaving interior sunlight below the knee 1:1 linear.
5. **Linear post-stack (`AO` + `Cryptomatte` + Albedo-Aware `Reflect` + `Trans` + `Depth`)**: highlight-masked 200 mm crevice AO multiply, IEEE-754 Cryptomatte selective dark-walnut/leather shadow recovery, albedo-protected grazing specular `Reflect` pop (`reflect_matte_wall_suppress` attenuates stray reflection haze on bright matte lime/plaster walls while preserving full specular contrast on dark timber, wet porcelain, and honed stone), backlit sheer/foliage `Trans` glow, and `>5.5 m` `Depth`/`Mist` aerial perspective.
6. **Per-pass marginal ablation attribution (`summarize_ablation_attribution`)**: breaks down each linear pass (`1_lightmix` → `6_atmospheric_depth`) into marginal perceptual score delta and gate-violation delta in both JSON and Markdown reports.

## Reproducible 4-Room CPU Benchmark (`archlux benchmark-studio`)

Run on CPU (`~3.6 s` with 7-stage ablation, `<2.0 s` with `--no-ablation`):

```bash
archlux benchmark-studio --out-json out/bench.json --out-md out/bench.md --out-dir out/compare_pngs
# Run the extended 6-room suite + optics (G22) + sequence coherence (G32) + all 6 discipline suites (G35–G57):
archlux benchmark-studio --extended-scenes --all-suites --out-json out/full.json --out-md out/full.md
# Or benchmark your own directory of real Blender 5.2+ Multi-Layer .exr renders:
archlux benchmark-studio --exr-dir /path/to/studio_exrs --out-md out/real_bench.md
```

### Extended 6-Room & All-Suites Clean-Room Results (`--extended-scenes --all-suites`, `256×144`, CPU)

| Scene | Archetype | Before | After | Delta | Gates (`G5–G12`) | Solved LightMix Gains | Wood Lift |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- | :---: |
| `S01_Daylit_Master_Suite` | `daylit_window_hero` | `70.48` | **`89.43`** | `+18.95` | `1 fail` → **`0 fail`** | `Sky:1.00, Sun:1.00, CoveLED:1.00, Pendant:1.00, Downlight:1.00` | `1.20×` |
| `S02_Deep_Dining_DryKitchen` | `semi_daylit_deep_room` | `49.95` | **`83.45`** | `+33.50` | `5 fail` → **`0 fail`** | `Sky:2.60, Sun:1.00, CoveLED:0.28, Pendant:0.28, Downlight:1.00` | `1.35×` |
| `S03_Windowless_WalkIn_Closet` | `windowless_boutique_zone` | `72.81` | **`87.29`** | `+14.48` | `1 fail` → **`0 fail`** | `Sky:2.60, Sun:1.00, CoveLED:0.30, Pendant:0.35, Downlight:1.67` | `1.29×` |
| `S04_Travertine_Living_Loft` | `daylit_window_hero` | `69.39` | **`88.46`** | `+19.07` | `1 fail` → **`0 fail`** | `Sky:1.00, Sun:1.00, CoveLED:1.00, Pendant:1.00, Downlight:1.00` | `1.14×` |
| `S05_Tropical_Wet_Ensuite` | `semi_daylit_deep_room` | `50.31` | **`87.28`** | `+36.97` | `3 fail` → **`0 fail`** | `Sky:2.60, Sun:1.00, CoveLED:0.28, Pendant:0.29, Downlight:1.00` | `1.29×` |
| `S06_Evening_BlueHour_Lounge` | `twilight_blue_hour` | `60.53` | **`91.65`** | `+31.12` | `2 fail` → **`0 fail`** | `Sky:1.35, Sun:1.00, CoveLED:0.35, Pendant:0.41, Downlight:1.00` | `1.32×` |

- **4-Room Default Aggregate**: Mean perceptual score **`65.66 → 87.16 (+21.50 pts)`**, **`G21` `4/4 PASS`**, **`G5–G12` `0/4 (8 violations) → 4/4 (0 violations)`**, and **`DiffCol` Albedo-aware `G12` `4/4 PASS`**.
- **6-Room Extended + `--all-suites` Aggregate**: Mean perceptual score **`62.25 → 87.93 (+25.68 pts)`**, **`G21` `6/6 PASS`**, **`G22` `6/6 PASS`**, **`G32` `PASS`** (`0.00 EV` spread, `0.0233` CIE `u'v'` drift), **`G5–G12` `0/6 (13 violations) → 6/6 (0 violations)`**, and all six discipline suites (`G35–G57`, 20/20 gates) **`PASS`**.

## Construction benchmark (`G35–G38`)

Add `--with-craft-suite` to `archlux benchmark-studio` to run the [four construction fixtures](craft-suite.md) once alongside all scenes. The Markdown summary includes each gate, its result and its finding count. The JSON `craft_suite.checks` object keeps each full measurement report. A failing fixture changes `aggregate.all_passed` and the command exit status. To exercise a measured fixture in Python, pass `craft_specs={"wardrobe": measurements}` to `run_multi_scene_benchmark` or call `run_craft_suite_benchmark` directly.

## Landed site benchmark (`G39–G42`)

Run `archlux benchmark-studio --with-landed-suite --out-json out/site.json --out-md out/site.md` to include four [site checks](landed-site.md). The `landed_suite.checks` field contains the full reports, and `aggregate.g39_g42_passed` counts passing fixtures. A failed site gate changes the combined verdict and exit status. The independent `--with-craft-suite` switch still covers G35–G38. Enable both switches to run all eight.

In Python, use `run_landed_site_benchmark()` from `archlux.studio_benchmark`. Pass a dictionary keyed by `wetworks`, `facade_stair`, `cctv_poe` or `entrance_gate` to replace selected synthetic fixtures. The same overrides are available through `run_multi_scene_benchmark(landed_specs=measurements)`.

## Construction and project timing

Run `archlux benchmark-studio --with-design-suite --with-physical-suite` to include the G46–G48 drafting, board and daylight examples and G49–G51 [plumbing, sheet nesting and physical quantities](plumbing-nesting-takeoff.md). A failed discipline makes the aggregate fail. Add `--with-safety-suite` for the three [roof, fire and structural screens](roof-fire-structure.md). Individual results appear under `design_suite`, `physical_suite` and `safety_suite`.

Enable `--with-handover-suite` for [accessibility, stair fabrication and physical closeout](accessibility-stairs-handover.md). The JSON includes `handover_suite.checks` and `aggregate.g55_g57_passed`. In Python, pass a mapping keyed by `accessibility`, `staircase` or `handover_punchlist` to `run_handover_suite_benchmark`, or use `run_multi_scene_benchmark(handover_specs=measurements)`.

Run `python -m scripts.benchmark_cockpit` from a checkout to test the three complete [project manifests](building-physics.md). It loads the JSON once, warms each preset, rotates their order over twenty measured runs and compares every report with its reference. All 25 gates must run. The command exits 1 if any median is at least 120 ms. The intentional homestay hold remains in the comparison.
