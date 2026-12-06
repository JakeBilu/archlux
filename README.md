# ArchLux

**Autonomous Closed-Loop Perceptual A/B Evolver · Irradiance-Separated Multipass Denoiser · Code-Gate Scene-Physics Linter — for Blender 5.2 Cycles.**

**自主闭环感知 A/B 进化器 · 辐照度分离多通道降噪 · 场景物理代码硬门禁 —— 面向 Blender 5.2 Cycles 的建筑光追引擎。**

[![License: MIT](https://img.shields.io/badge/license-MIT-black.svg)](LICENSE)
![Blender](https://img.shields.io/badge/Blender-5.2%20LTS-black)
![Python](https://img.shields.io/badge/python-3.11%2B-black)
![Tests](https://img.shields.io/badge/tests-pytest-black)

> A render that breaks physics should never reach the GPU. A render that survives should be tuned by numbers, not by taste.
>
> 违反物理的场景不该花一分钟 GPU；能过门禁的画面，该由数字而不是口味来调。

**Live before/after slider → <https://jakebilu.github.io/archlux/>** (source: [`docs/index.html`](docs/index.html), interactive before/after drag slider).

---

## Demos — same scene, same camera, same GPU session

Two original interiors (no client data; CC0 [Poly Haven](https://polyhaven.com) textures/models only), each rendered twice at 2560×1440 on one L4 GPU: a plain artist-grade Cycles setup, and the identical geometry through ArchLux.

**Demo 01 — Nordic Quiet-Luxury Bedroom Suite** — Fluted walnut wall, linen upholstered bed, brass pendants, floor-to-ceiling window with sheer voile.

| Vanilla Cycles | ArchLux v0.3.1 |
| :---: | :---: |
| ![demo01 before](docs/img/demo01_before.webp) | ![demo01 after](docs/img/demo01_after.webp) |

**Demo 02 — Sunlit Travertine Minimalist Living Loft** — Fluted travertine feature wall, curved lambswool sofa, oak floor, full-height glazing with sheer voile.

| Vanilla Cycles | ArchLux v0.3.1 |
| :---: | :---: |
| ![demo02 before](docs/img/demo02_before.webp) | ![demo02 after](docs/img/demo02_after.webp) |

## Results

| Scene | Before | After | Gates (after) |
| :--- | :--- | :--- | :--- |
| Demo 01 — Nordic Quiet-Luxury Bedroom Suite | Vanilla Cycles (clamped, AgX, beauty-pass OIDN) — **66.65** / 100, fails `G5` `G7` `G9` `G12` | ArchLux v0.3.1 — **96.56** / 100 | all `G5–G12` pass |
| Demo 02 — Sunlit Travertine Minimalist Living Loft | Vanilla Cycles (clamped, AgX, beauty-pass OIDN) — **82.41** / 100, fails `G7` `G9` `G12` | ArchLux v0.3.1 — **98.93** / 100 | all `G5–G12` pass |

Scores come from `archlux.evolver`, a four-axis resolution-normalised judge (texture pore retention, cool/warm airiness with zero coral or yellow wash, contact-shadow depth incl. black-crush penalty, daytime window halation with sheer-fold modulation). "Vanilla" = Nishita sky + sun lamp, 2700 K tungsten bulbs, Glass window, beauty-pass OIDN, indirect clamp 10, AgX.

## Why ArchLux

Default Cycles interiors fail in six predictable ways. ArchLux turns each into code:

| Failure | ArchLux answer | Gate |
| :--- | :--- | :---: |
| Yellow "soup" from warm sky / sheer / sun | 6650 K cool sky + 5500 K sun vs. localised 3050 K champagne LEDs | `G2`, `G6` |
| Fake window fill, floating shadows | True Skylight Portals snapped to the window mesh, fill lamps suppressed | `G3`, `G7` |
| Wax-smeared fabric & wood from beauty-pass OIDN | Denoise **irradiance only**, multiply by untouched colour passes | `G4`, `G8` |
| Dead-flat white windows, grey-capped highlights | ACES 2.0 soft shoulder, fold-preserving sheer shader | `G5`, `G10` |
| Coral wall wash, satin-leather throws, stripped PBR maps | Champagne CRI LED model, ultra-matte relief textiles, non-destructive material compiler | `G9`, `G11`, `G1` |
| **Dark walnut / bronze / leather crushed to RGB(0,0,0)** | Architectural shadow-detail lift (log-domain, chroma-preserving) instead of stacked toes | **`G12`** |

## Architecture

| Module | Responsibility |
| :--- | :--- |
| `archlux.lighting` | Dual-temperature daylight (CIE D-series sky or external `.exr` HDRI, 5500 K sun, 3050–3150 K champagne accents, `.ies`), Skylight Portals, pure-white thickness-modulated sheer. `portal_spec_from_bounds` and `auto_accent_overrides` generalise a room setup without hand-typed numbers. |
| `archlux.materials` | Non-destructive PBR compiler: keeps sculpted fold normals and scanned weave maps, chains `Bevel` onto `NormalMap`, grazing microfibre sheen, physical albedo ceiling. |
| `archlux.multipass` | Blender 5.2 `CompositorNodeTree` + 4.x. OIDN runs on combined direct+indirect irradiance, multiplied against **un-denoised** Diffuse/Glossy/Transmission colour. |
| `archlux.vfb` | OpenEXR 3.5 loader, ACES 2.0 darkroom, asymptotic highlight shoulder, **shadow-detail lift (v0.3.1)**, optical halation, trilinear `.cube` 3D LUTs, micro-sharpen, CMOS grain. |
| `archlux.evolver` | Unattended two-stage A/B optimiser, gate-aware: a frame only "improves" if every gate stays green; black crush is penalised. |
| `archlux.lint_gate` | Twelve deterministic rules, `exit 1` on violation. |

## Code-Gate (`G1–G12`)

Pre-render (`archlux lint-blend`): `G1` fabric PBR preserved · `G2` no yellow-soup sky/sheer/sun · `G3` true portals + no fake fill · `G4` multipass-only denoise · `G9a` champagne CRI LEDs · `G11` ultra-matte textured throws.

Post-render (`archlux lint-image`): `G5` highlights not grey-capped · `G6` no yellow wash · `G7` grounded contact shadows · `G8` anti-wax detail · `G9b` zero coral wall wash · `G10` sheer core fold modulation · **`G12` no shadow black-crush** (`<= 1.2 %` of pixels below sRGB 0.02, no flat dead-black 8 px tiles; albedo-aware variant `lint_black_crush_vs_albedo`).

Rules that can be checked mechanically are code, not prose.

## Quick start

```bash
pip install -e ".[dev]"
pytest
```

```bash
archlux lint-blend scene.blend                       # block a broken scene before GPU time
archlux vfb --exr render_linear.exr --out out.png --auto-ev
archlux evolve --exr render_linear.exr --out-png champion.png --report evo.json
archlux lint-image out.png                           # post-render deliverable gate
```

Inside headless Blender 5.2:

```python
import bpy
from mathutils import Vector
from archlux.lighting import (LightingConfig, apply_dual_temp_lighting,
                              auto_accent_overrides, portal_spec_from_bounds)
from archlux.materials import compile_scene_materials
from archlux.multipass import MultipassConfig, configure_multipass_denoiser

scene = bpy.context.scene
glass = bpy.data.objects["Window_Glass"]            # any window mesh
corners = [glass.matrix_world @ Vector(c) for c in glass.bound_box]
lo = [min(c[i] for c in corners) for i in range(3)]
hi = [max(c[i] for c in corners) for i in range(3)]

portal  = portal_spec_from_bounds("L_Window", lo, hi, outward="-Y")
lights  = [(o.name, o.data.type, o.data.energy) for o in bpy.data.objects if o.type == "LIGHT"]
accents = auto_accent_overrides(lights, kelvin=3050.0)

apply_dual_temp_lighting(scene, LightingConfig(portal_specs=[portal], accent_overrides=accents))
compile_scene_materials(max_albedo=0.78)
configure_multipass_denoiser(scene, MultipassConfig(samples=512))
bpy.ops.render.render(write_still=True)
```

## Roadmap — honest limits

- **v0.4** — per-room accent-energy solver and camera-aware warm budget (auto-derived accents currently keep their authored energies, which can read too warm for some views).
- **v0.4** — deep interior zones with no window (e.g. a dining area far from the glazing): interior portals and a bounce-fill budget so the back of the room does not fall off.
- **v0.5** — albedo-aware `G12` inside the compositor (raw Diffuse Color pass) and a sun-patch soft clip.

## Credits & licence

MIT. Original implementation; no third-party trademarks, no proprietary or purchased 3D assets and no credentials are stored in this repository. The demo images use CC0 textures and models from [Poly Haven](https://polyhaven.com) (CC0 1.0); the room layouts, bed and curved sofa are original. External `.cube` LUTs, HDRIs and `.ies` profiles are loaded from paths you supply and are never committed.

## 中文简介

ArchLux 把「建筑摄影级光追」拆成可执行的三件事：**渲染前**用物理硬门禁拦截错误场景（黄汤天空、假窗补光、被抹掉的面料贴图、滤镜式降噪…）；**渲染中**用辐照度分离多通道降噪保住木纹毛孔与亚麻织纹；**渲染后**用闭环 A/B 进化器按量化指标自动调校，且只接受仍然通过所有门禁的改进。v0.3.1 新增 `G12` 暗部死黑门禁与「建筑暗部开影」算法：深色胡桃木、古铜与皮革不再被多重压暗成黑墨团。仓库内两套演示场景均为原创布局 + CC0 素材，不含任何客户数据。已知局限（无窗深内区、逐房间暖光能量求解器）已如实写入路线图。
