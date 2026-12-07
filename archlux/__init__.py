"""
ArchLux — Autonomous Full-Stack Architectural Design, Corona-Grade Raytracing,
Offline VR Walkthrough, CAD/DXF & 5-Layer MEP Engine (v0.5.0)
==============================================================================

Clean-room MIT-licensed toolkit elevating single-source architectural design and
Blender 5.2+ Cycles interiors to editorial architectural photography & offline
interactive delivery through ten composable modules and 17 hard code gates
(``G1–G17``):

1.  ``archlux.plan_schema``     — Unified SI-meter Z-up ArchitecturalPlan SSOT.
2.  ``archlux.mep_router``      — Automated 5-layer 3D MEP routing & ``G16`` gate.
3.  ``archlux.cad_bq``          — Pure-Python AutoCAD R2000 ``.dxf``, Swiss bilingual
    SVG dimension chains, generic indicative USD BQ & ``G17`` gate.
4.  ``archlux.lighting``        — Dual-temperature atmospheric daylight solver &
    true Cycles Skylight Portals.
5.  ``archlux.materials``       — Non-destructive 4K architectural PBR compiler.
6.  ``archlux.multipass``       — Irradiance-separated multipass denoiser.
7.  ``archlux.vfb`` & ``studio_stack`` — ACES 2.0 optical darkroom, LightMix & AO.
8.  ``archlux.curtain_wind`` & ``micro_realism`` — Cloth physics & micro-bevels.
9.  ``archlux.prompt_compiler`` — Two-Stage editorial photography prompt compiler
    with 6 luxury style presets & ``1/15s`` slow-shutter motion-blurred occupants.
10. ``archlux.vr_exporter``     — Single-file, zero-CDN offline WebGL2 Baked-GI VR
    walkthrough (Split 2D/3D CAD minimap, doors, circuits, Day/Night, MEP X-Ray,
    and 0fps idle sleep).
"""

from __future__ import annotations

__version__ = "0.5.0"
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
    "curtain_wind",
    "micro_realism",
    "evolver",
    "lint_gate",
    "swatch_pbr",
]
