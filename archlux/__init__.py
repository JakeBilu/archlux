"""
ArchLux — Autonomous Full-Stack Architectural Design, Pre-Exposure Camera Optics,
World-Space Craft Weathering, Single-Swatch PBR Engine, Corona-Grade Raytracing,
Offline VR Walkthrough, CAD/DXF & 5-Layer MEP (v0.9.2)
=================================================================================

Clean-room MIT-licensed toolkit elevating single-source architectural design and
Blender 5.2+ Cycles interiors to editorial architectural photography & offline
interactive delivery through composable modules and 34 hard code gates
(``G1–G34``):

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
14. ``archlux.optics``          — Pre-exposure scene-linear camera lens & full-frame
    CMOS sensor pipeline (dual-radius diffraction bloom, wide veiling glare, radial
    MTF, cubic lateral CA, cos^4 vignette, photon shot + readout noise, asymptotic
    highlight desaturation, 1.3px micro-sharpen, TPDF dither) & ``G22`` gate.
15. ``archlux.craft_weathering``— UV-free 3D object/world-space Blender shader node
    builders (panel variation, gravity grime, damp porosity, ceramic glaze undulation).
16. ``archlux.clay_contract``   — Pre-render clay silhouette & physical contact audit
    (floating furniture/planters >3mm, joinery interpenetration, perimeter daylight
    leaks, ungrounded downpipes) + matte ``0.55`` clay override with automatic restore.
17. ``archlux.forest_lawn``     — MIT+CC0 tropical residential turf scatter presets
    (``carpet_grass`` default + ``cow_grass``) with ``edge_inward_lean`` curb clearance.
18.  ``archlux.surface_imperfections`` — Measured macro finishes for maps and Blender.
19.  ``archlux.gi_transport`` — Tropical sky, path guiding and cavity transport (G23).
20.  ``archlux.malaysia_standards`` — Residential and tropical detail screening (G24).
21.  ``archlux.architectural_junctions`` — Measured mesh, DXF and SVG details (G25–G26).
22.  ``archlux.electrical_layout`` — 90 deg outward-normal MEP symbols & ST Malaysia wet gate (G27).
23.  ``archlux.wainscoting_trim`` — Golden-ratio European wainscoting partitioner & narrow-pier culling (G28).
24.  ``archlux.lighting_loops`` — Minimalist residential 2-way switch loops & 48V magnetic track physics (G29).
25.  ``archlux.walkthrough_director`` — Camera choreography, micro-motion and stem mastering (G30–G31).
26.  ``archlux.maquette_stl`` — Keyed MSLA/FDM tiles and binary STL verification (G33).
27.  ``archlux.kitchen_joinery_qa`` — Hardware, service and cutout checks (G34).
"""

from __future__ import annotations

from .kitchen_joinery_qa import audit_kitchen_joinery, demo_kitchen_spec
from .lint_gate import lint_kitchen_joinery_qa, lint_maquette_printability
from .maquette_stl import (
    PRINTER_PROFILES,
    PrinterProfile,
    tile_storey_maquette,
    check_maquette_printability,
    compile_maquette_stl,
    verify_watertight_stl,
)

__version__ = "0.9.2"
__all__ = [
    "__version__",
    "maquette_stl",
    "PRINTER_PROFILES",
    "PrinterProfile",
    "tile_storey_maquette",
    "lint_maquette_printability",
    "kitchen_joinery_qa",
    "audit_kitchen_joinery",
    "demo_kitchen_spec",
    "lint_kitchen_joinery_qa",
    "check_maquette_printability",
    "compile_maquette_stl",
    "verify_watertight_stl",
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
    "optics",
    "craft_weathering",
    "surface_imperfections",
    "gi_transport",
    "malaysia_standards",
    "architectural_junctions",
    "electrical_layout",
    "wainscoting_trim",
    "lighting_loops",
    "walkthrough_director",
    "clay_contract",
    "forest_lawn",
    "studio_stack",
    "studio_benchmark",
    "lightmix_lab",
    "curtain_wind",
    "micro_realism",
    "evolver",
    "lint_gate",
    "swatch_pbr",
    "video_to_layout",
    "multiview_metrology",
]
