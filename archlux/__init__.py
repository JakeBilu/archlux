"""
ArchLux — Autonomous Full-Stack Architectural Design, Single-Swatch PBR Engine,
Corona-Grade Raytracing, Offline VR Walkthrough, CAD/DXF & 5-Layer MEP (v0.6.3)
==============================================================================

Clean-room MIT-licensed toolkit elevating single-source architectural design and
Blender 5.2+ Cycles interiors to editorial architectural photography & offline
interactive delivery through composable modules and 21 hard code gates
(``G1–G21``):

1.  ``archlux.plan_schema``     — Unified SI-meter Z-up ArchitecturalPlan SSOT.
2.  ``archlux.mep_router``      — Automated 5-layer 3D MEP routing & ``G16`` gate.
3.  ``archlux.cad_bq``          — Pure-Python AutoCAD R2000 ``.dxf``, Swiss bilingual
    SVG dimension chains, generic indicative USD BQ & ``G17`` gate.
4.  ``archlux.swatch_pbr``      — Physics-banded single-swatch 6-map PBR synthesizer,
    Blender 5.2 Principled BSDF recipe & ``G18`` gate.
5.  ``archlux.video_to_layout`` — Walkthrough video / ``.ply`` -> VGGT / SpatialLM +
    Manhattan RANSAC -> ``LaserScaleSolver`` millimeter DXF + Stage-C 3D X-Ray loop.
6.  ``archlux.lighting``        — Dual-temperature atmospheric daylight solver &
    true Cycles Skylight Portals (5-channel LightGroups incl. ``LG_Downlight``).
7.  ``archlux.materials``       — Non-destructive 4K architectural PBR compiler.
8.  ``archlux.multipass``       — Irradiance-separated multipass denoiser.
9.  ``archlux.vfb`` & ``studio_stack`` — ACES 2.0 optical darkroom, per-room LightMix,
    Kelvin tint shifting, multi-room batch solver, sun-patch soft guard, AO, Reflect,
    Cryptomatte & ``G21`` multipass integrity.
10. ``archlux.studio_benchmark`` & ``lightmix_lab`` — 4-room multi-scene benchmark
    engine & zero-CDN single-file interactive browser LightMix + Post-Stack Lab.
11. ``archlux.curtain_wind`` & ``micro_realism`` — Cloth physics & micro-bevels.
12. ``archlux.prompt_compiler`` — Two-Stage editorial photography prompt compiler
    with 6 luxury style presets & ``1/15s`` slow-shutter motion-blurred occupants.
13. ``archlux.vr_exporter``     — Single-file, zero-CDN offline WebGL2 Baked-GI VR
    walkthrough (Split 2D/3D CAD minimap, doors, circuits, Day/Night, MEP X-Ray,
    and 0fps idle sleep).
"""

from __future__ import annotations

__version__ = "0.6.3"
__all__ = [
    "__version__",
    "plan_schema",
    "mep_router",
    "cad_bq",
    "prompt_compiler",
    "vr_exporter",
    "bake_vr_glb",
    "lighting",
    "materials",
    "multipass",
    "vfb",
    "studio_stack",
    "studio_benchmark",
    "lightmix_lab",
    "curtain_wind",
    "micro_realism",
    "evolver",
    "lint_gate",
    "swatch_pbr",
    "video_to_layout",
]
