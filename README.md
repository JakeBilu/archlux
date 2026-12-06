# ArchLux

**Autonomous Studio Multi-Pass LightMix · Real Cloth-Physics Breeze Curtains · Micro-Realism Compiler · Closed-Loop Perceptual A/B Evolver · 15 Code-Gate Scene-Physics Linter — for Blender 5.2 Cycles.**

**自主多通道 LightMix 工作室管线 · 真实物理微风飘纱与微瑕疵编译器 · 闭环感知 A/B 进化器 · 15 道场景物理代码硬门禁 —— 面向 Blender 5.2 Cycles 的建筑光追引擎。**

[![License: MIT](https://img.shields.io/badge/license-MIT-black.svg)](LICENSE)
![Blender](https://img.shields.io/badge/Blender-5.2%20LTS-black)
![Python](https://img.shields.io/badge/python-3.11%2B-black)
![Tests](https://img.shields.io/badge/tests-45%20passed-black)

> A render that breaks physics should never reach the GPU. A render that survives should be tuned by numbers, not by taste.
>
> 违反物理或混入低模假家具的场景不该花一分钟 GPU；能过门禁的画面，该由数字而不是口味来调。

**Live before/after slider & 60fps demo → <https://jakebilu.github.io/archlux/>** (source: [`docs/index.html`](docs/index.html), interactive before/after drag slider + embedded 60fps reel [`docs/media/archlux_v04_demo.mp4`](docs/media/archlux_v04_demo.mp4)).

<video src="docs/media/archlux_v04_demo.mp4" controls autoplay loop muted playsinline width="100%"></video>

---

## Demos — same scene, same camera, same GPU session

Two original interiors built with 100% real high-poly sculpted royalty-free furniture & CC0 [Poly Haven](https://polyhaven.com) PBR textures (no client data, enforced by `G14`: zero procedural soft furniture, zero floating parts), each rendered twice at 2560×1440 on one NVIDIA L4 GPU: plain artist-grade Cycles vs. identical geometry through ArchLux v0.4.0.

**Demo 01 — Milanese Quiet-Luxury Master Suite** — Cracked-open floor-to-ceiling terrace door with Cloth-Physics breeze-billowing sheer voile & puddled Belgian linen drape, 513k-vert sculpted upholstered bed, sunlit cashmere bench throw (Sheen 0.86), 122k-vert cognac leather lounge chair, Italian tapered travertine-terracotta urn planter with dark soil & river pebbles, and micro-chamfered walnut/micro-cement walls.

| Vanilla Cycles | ArchLux v0.4.0 |
| :---: | :---: |
| ![demo01 before](docs/img/demo01_before.webp) | ![demo01 after](docs/img/demo01_after.webp) |

**Demo 02 — Roman Travertine & Wabi-Sabi Living Loft** — Large-format micro-chamfered Roman travertine slabs with 8mm shadow reveals, recessed walnut float-framed wabi-sabi lime-plaster bas-relief, cracked-open East terrace door with Cloth-Physics billowing sheer voile, 178k-vert modular velvet sofa, sunlit cashmere throw on 122k-vert cognac chair, Italian tapered travertine-terracotta urn planter with river pebbles, and hotel-folded Belgian linen napkins with brushed-brass rings.

| Vanilla Cycles | ArchLux v0.4.0 |
| :---: | :---: |
| ![demo02 before](docs/img/demo02_before.webp) | ![demo02 after](docs/img/demo02_after.webp) |

## Results

| Scene | Before | After | Gates (after) |
| :--- | :--- | :--- | :--- |
| Demo 01 — Milanese Quiet-Luxury Master Suite | Vanilla Cycles (clamped, AgX, beauty-pass OIDN) — **69.78** / 100, fails `G5` `G9` `G12` | ArchLux v0.4.0 — **93.70** / 100 | all `G5–G12` pass (+ `G1–G4, G9a, G11, G13–G15` & Albedo `G12`) |
| Demo 02 — Roman Travertine & Wabi-Sabi Living Loft | Vanilla Cycles (clamped, AgX, beauty-pass OIDN) — **82.63** / 100, fails `G5` `G7` `G9` `G12` | ArchLux v0.4.0 — **96.52** / 100 | all `G5–G12` pass (+ `G1–G4, G9a, G11, G13–G15` & Albedo `G12`) |

Scores come from `archlux.evolver`, a four-axis resolution-normalised judge (texture micro-detail retention, cool/warm daylight airiness with zero coral or yellow wash, contact-shadow depth incl. black-crush penalty, daytime window halation with sheer-fold modulation). "Vanilla" = Nishita sky + sun lamp, 2700 K tungsten bulbs, glass window, beauty-pass OIDN, indirect clamp 10, AgX.

## What's New in v0.4.0 — Studio Masterclass Stack, Cloth Breeze & Micro-Realism (`G1–G15`)

ArchLux v0.4.0 adds a zero-GPU linear Multi-Layer Studio Post-Stack (`archlux.studio_stack`), native Blender 5.2 Cloth-Physics breeze curtains (`archlux.curtain_wind`), architectural micro-realism (`archlux.micro_realism`), and three new pre-render hard gates (`G13–G15`):

| Failure | ArchLux v0.4.0 answer | Gate |
| :--- | :--- | :---: |
| Yellow "soup" & deep-room warm blowout | 6650 K sky + 5500 K sun + **adaptive per-room LightMix (`LG_Sky/Sun/CoveLED/Pendant`)** + wall-grazer hot-spot softener | `G2`, `G6`, `G9` |
| Fake window fill, floating shadows | True Skylight Portals snapped to window meshes + **200mm AO contact-crevice multiply** | `G3`, `G7` |
| Wax-smeared fabric & flat sterile surfaces | Irradiance-only OIDN + **dual-scale surface imperfection** (micro roughness + macro 0.2° waviness) | `G4`, `G8`, `G1` |
| Dead-flat white windows, stiff cardboard curtains | ACES 2.0 soft shoulder + **real Cloth Physics + Wind + Turbulence billowing sheer voile (`28–42 cm`) & floor-puddled linen** | `G5`, `G10` |
| Dark walnut / bronze / leather crushed to RGB(0,0,0) | **IEEE-754 Cryptomatte material-selective dark-wood dodge** + log-domain shadow-detail lift verified against raw `DiffCol` | `G12` |
| Flat matte plastic wood on dining tables / consoles | **Dual-coat 2K open-pore wood compiler** (`Coat 0.28`, `Spec 0.50`, `Aniso 0.22`) | **`G13`** |
| Procedural cube beds / sausage sofas / floating pillows | **High-poly geometry & 0.0mm bbox grounding gate** (beds ≥80k, sofas ≥50k, curtains ≥15k, air gap ≤15 mm) | **`G14`** |
| Razor 90° edges, flat scalar roughness, plastic glass sheer | **1.8 mm micro-chamfers + `ShaderNodeBevel` + 13% grazing smudge roughness + sunlit Cloth-Physics throws (`Sheen 0.85`) + diffusive weave sheer** | **`G15`** |
| Sterile CG digital look | **Tilt-shift lens optics** (0.4 px radial corner CA, 0 px center shift, shadow-guarded cosine-4th vignette, 35mm grain) + human prop jitter | — |

## Architecture (9 Modules)

| Module | Responsibility |
| :--- | :--- |
| `archlux.lighting` | Dual-temperature daylight, automatic LightGroup assignment (`LG_Sky/Sun/CoveLED/Pendant`), auto-snapped Portals, pure-white diffusive sheer voile, and raycast wall-grazing area-light softening. |
| `archlux.materials` | Non-destructive PBR compiler: dual-scale surface imperfection, dual-coat 2K open-pore wood upgrades, sculpted fold-normal preservation, `Bevel` normal chaining, physical albedo ceiling. |
| `archlux.curtain_wind` | Native Blender 5.2 Cloth Physics + Wind + Turbulence solver: bakes 2.1× S-fold sheer voile billowing 28–42 cm inward through cracked-open terrace doors and softly floor-puddled Belgian linen drapes. |
| `archlux.micro_realism` | Editorial tactile imperfections: sunlit Cloth-Physics cashmere throws, velvet towels & hotel-folded linen napkins (`Sheen 0.85`), 1.8 mm micro-chamfers, 10–15% smudge roughness overlays, human prop jitter and post-rain outdoor wetness. |
| `archlux.multipass` | Blender 5.2 `CompositorNodeTree` + 4.x: irradiance-separated OIDN exporting a single 32-bit Multi-Layer Studio EXR (Beauty, 4 denoised LightGroups, 200mm AO, DiffCol, Reflect, Trans, Mist/Depth, Cryptomatte). |
| `archlux.studio_stack` | Zero-GPU linear Studio Post-Stack: adaptive per-room LightMix solver, 200mm AO multiply, Cryptomatte dark-wood recovery, Reflect/Trans pop, aerial depth, and closed-loop `evolve_studio_multilayer_exr`. |
| `archlux.vfb` | OpenEXR 3.5 loader, ACES 2.0 darkroom, asymptotic highlight shoulder, log-domain shadow-detail lift, optical halation, trilinear `.cube` 3D LUTs, radial CA, shadow-guarded vignette, 35mm grain. |
| `archlux.evolver` | Unattended two-stage A/B perceptual optimiser with gate-aware coordinate repair. |
| `archlux.lint_gate` | Fifteen deterministic pre- & post-render physics/geometry rules (`G1–G15`) plus raw-albedo `G12`; `exit 1` on any violation. |

## Code-Gate (`G1–G15`)

Pre-render (`archlux lint-blend`): `G1` fabric PBR preserved · `G2` no yellow-soup sky/sheer/sun · `G3` true portals + no fake fill · `G4` multipass-only denoise · `G9a` champagne CRI LEDs · `G11` ultra-matte textured throws · **`G13` dual-coat 2K hero wood** · **`G14` zero procedural soft furniture & zero floating parts** · **`G15` zero razor 90° edges, zero flat constant roughness & diffusive weave-pore sheer**.

Post-render (`archlux lint-image`): `G5` highlights not grey-capped · `G6` no yellow wash · `G7` grounded contact shadows · `G8` anti-wax detail · `G9b` zero coral wall wash · `G10` sheer core fold modulation · `G12` no shadow black-crush (`<= 1.2 %` below sRGB 0.02, zero dead-black tiles, albedo-aware `DiffCol` verification).

Rules that can be checked mechanically are code, not prose.

## Quick start

```bash
pip install -e ".[dev]"
pytest
```

```bash
archlux lint-blend scene.blend                                              # block broken physics or low-poly proxies before GPU
archlux studio-evolve --exr scene_layers.exr --out-png out.png --report r.json  # LightMix + AO + Cryptomatte + VFB closed loop
archlux vfb --exr render_linear.exr --out out.png --auto-ev                 # standalone linear EXR darkroom
archlux lint-image out.png                                                  # post-render deliverable gate (G5–G12)
```

## Roadmap — honest limits

- **v0.5** — interior doorway portals for windowless multi-room corridors and automatic direct-sun patch soft clipping.
- **v0.5** — optional Blender Add-on UI panel wrapping `lint-blend` and interactive `studio-evolve` LightMix previews.
- **v0.6** — multi-camera architectural tour solver sharing calibrated room exposure and white-balance anchors across views.

## Credits & licence

MIT. Original clean-room implementation; no third-party trademarks, no client data and no credentials are stored in this repository. Demo renders use CC0 textures from [Poly Haven](https://polyhaven.com) and royalty-free public high-poly models; external `.cube` LUTs, HDRIs and `.ies` profiles are supplied by the user at runtime and never committed.

## 中文简介

ArchLux v0.4.0 将高端建筑摄影级渲染管线彻底工程化为可执行闭环：**渲染前**用 9 道物理与几何硬门禁（`G1–G4, G9a, G11, G13–G15`）机械拦截黄汤天空、假窗补光、廉价塑料木纹、90° 剃刀尖角/塑料感平直粗糙度、代码手搓方块家具与悬空穿模；**渲染中**通过 Blender 5.2 辐照度分离多通道降噪一键输出单份 32-bit Multi-Layer Studio EXR（Beauty + 4 组 LightGroups + 200mm AO + DiffCol + Reflect + Trans + Mist/Depth + Cryptomatte）；**渲染后**由 `archlux.studio_stack` + `evolver` 零 GPU 闭环完成逐房间 LightMix 配平、200mm 接触阴影增强、Cryptomatte 深木保真提亮与移轴镜头微色散暗角，所有成品强制通过 `G5–G12` 与原生反照率死黑门禁验收。
