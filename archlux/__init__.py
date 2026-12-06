"""
ArchLux — Open-Source Architectural Path-Tracing & A/B Evolution Engine
========================================================================

Clean-room MIT-licensed toolkit elevating Blender 5.2+ Cycles interiors to
editorial architectural photography through five composable stages:

1. ``archlux.lighting``  — Dual-temperature atmospheric daylight solver (6400K sky
   + 5500K sun + 2750K architectural accents) & true Cycles Skylight Portals.
2. ``archlux.materials`` — Non-destructive 4K architectural PBR compiler with
   grazing-angle microfiber sheen, safe NormalMap+Bevel chaining, and subtle
   surface roughness micro-imperfection.
3. ``archlux.multipass`` — Irradiance-separated multipass denoiser preserving
   1px wood pores and textile weave by denoising indirect/direct lighting passes
   independently from untouched albedo passes.
4. ``archlux.vfb``       — ACES 2.0 optical darkroom with natural daytime window
   halation, parametric highlight compression, trilinear `.cube` 3D LUTs,
   micro-sharpen, and luminance-weighted optical CMOS grain.
5. ``archlux.evolver``   — Closed-loop unattended A/B parameter optimizer with
   quantitative physical photographic scoring.
"""

from __future__ import annotations

__version__ = "0.4.0"
__all__ = [
    "__version__",
    "lighting",
    "materials",
    "multipass",
    "vfb",
    "studio_stack",
    "curtain_wind",
    "micro_realism",
    "evolver",
    "lint_gate",
]
