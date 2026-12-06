# Changelog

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
