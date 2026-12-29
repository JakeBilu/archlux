"""
ArchLux — Autonomous Full-Stack Architectural Design, Pre-Exposure Camera Optics,
World-Space Craft Weathering, Single-Swatch PBR Engine, Corona-Grade Raytracing,
Offline VR Walkthrough, CAD/DXF & 5-Layer MEP (v1.6.0)
=================================================================================

Clean-room MIT-licensed toolkit elevating single-source architectural design and
Blender 5.2+ Cycles interiors to editorial architectural photography & offline
interactive delivery through composable modules and 57 code gates
(``G1–G57``):

1.  ``archlux.plan_schema``     — Unified SI-meter Z-up ArchitecturalPlan SSOT.
2.  ``archlux.mep_router``      — Automated 5-layer 3D MEP routing & ``G16`` gate.
3.  ``archlux.cad_bq``          — Pure-Python AutoCAD R2000 ``.dxf``, Swiss bilingual
    SVG dimension chains, quantity reports & ``G17`` gate.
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
28.  ``archlux.wet_area_qa`` — Screed gradients, water tests, seats and tile cuts (G35).
29.  ``archlux.wardrobe_joinery_qa`` — HPL layout and continuous lift sweep (G36).
30.  ``archlux.ceiling_cove_qa`` — Sightlines, plenum and recessed track fit (G37).
31.  ``archlux.subcon_fourview_svg`` — Four-view shop drawings and annotation checks (G38).
32.  ``archlux.wetworks_takeoff_svg`` — Margin callouts and paired elevations (G39).
33.  ``archlux.facade_stair_ubbl_qa`` — Stairs, glass barriers and wind deflection (G40).
34.  ``archlux.cctv_poe_layout`` — Camera visibility, privacy and PoE coordination (G41).
35.  ``archlux.entrance_gate_qa`` — Gates, aprons, vehicle clearance and entrance doors (G42).
36.  ``archlux.tropical_hvac_qa`` — Tropical load, throw and condensate design (G43).
37.  ``archlux.acoustics_rt60_qa`` — Six-band room decay and speech privacy (G44).
38.  ``archlux.project_cockpit`` — Multi-room pre-construction readiness (G45).
39.  ``archlux.dxf_architectural`` — Millimetre CAD and drawing readback (G46).
40.  ``archlux.electrical_db_schedule`` — Phase balance and circuit protection (G47).
41.  ``archlux.equatorial_daylight`` — Solar patches and workplane illuminance (G48).
42.  ``archlux.sanitary_plumbing_qa`` — Drainage, interceptor and pump review (G49).
43.  ``archlux.hpl_sheet_nesting`` — Grain-locked sheet cutting layouts (G50).
44.  ``archlux.quantity_reconciliation`` — Drawing and schedule quantities (G51).
45.  ``archlux.roof_stormwater_pv_qa`` — Roof drainage, overflow and solar arrays (G52).
46.  ``archlux.fire_egress_ubbl_qa`` — Occupants, escape paths and life safety (G53).
47.  ``archlux.structural_reno_screening`` — Wall changes, lintels and slab loads (G54).
48.  ``archlux.accessibility_ms1184_qa`` — Wheelchair turning and seated reach (G55).
49.  ``archlux.staircase_ergonomics_qa`` — Finished steps, winders and guard openings (G56).
50.  ``archlux.handover_punchlist_qa`` — Measured snag pins and closeout (G57).
"""

from __future__ import annotations

__version__ = "1.6.0"

from .accessibility_ms1184_qa import (
    audit_accessibility, compile_accessibility, demo_accessibility_spec, render_accessibility_csv, render_accessibility_svg,
)
from .staircase_ergonomics_qa import (
    audit_staircase, compile_staircase, demo_staircase_spec, render_staircase_csv, render_staircase_svg,
)
from .handover_punchlist_qa import (
    audit_handover_punchlist, compile_handover_punchlist, demo_handover_punchlist_spec,
    render_handover_punchlist_csv, render_handover_punchlist_svg,
)
from .roof_stormwater_pv_qa import (
    audit_roof_stormwater_pv, compile_roof_stormwater_pv, demo_roof_stormwater_pv_spec,
    gutter_capacity_l_s, render_roof_stormwater_pv_csv, render_roof_stormwater_pv_svg,
)
from .fire_egress_ubbl_qa import (
    audit_fire_egress, compile_fire_egress, demo_fire_egress_spec, render_fire_egress_csv, render_fire_egress_svg,
)
from .structural_reno_screening import (
    audit_structural_reno, compile_structural_screening, demo_structural_screening_spec,
    render_structural_screening_csv, render_structural_screening_svg,
)
from .sanitary_plumbing_qa import (
    audit_sanitary_plumbing, compile_sanitary_plumbing, demo_sanitary_plumbing_spec,
    hazen_williams_head_m, render_sanitary_csv, render_sanitary_svg,
)
from .hpl_sheet_nesting import (
    audit_hpl_sheet_nesting, compile_sheet_nesting, demo_sheet_nesting_spec,
    developed_arc_mm, render_cutlist_csv, render_sheet_nesting_svg,
)
from .quantity_reconciliation import (
    audit_quantity_reconciliation, compile_quantity_reconciliation, demo_quantity_takeoff_spec,
    render_quantity_csv, render_quantity_svg,
)
from .dxf_architectural import (
    audit_architectural_dxf, compile_architectural_dxf, demo_dxf_spec,
    parse_architectural_dxf, plan_to_dxf_spec, render_architectural_dxf,
)
from .electrical_db_schedule import (
    audit_electrical_db, compile_db_schedule, demo_electrical_db_spec, render_db_csv, render_db_svg,
    voltage_drop_pct,
)
from .equatorial_daylight import (
    audit_equatorial_daylight, demo_daylight_spec, lightwell_efficiency, solar_position,
)
from .tropical_hvac_qa import audit_tropical_hvac, demo_tropical_hvac_spec
from .acoustics_rt60_qa import audit_acoustics, demo_acoustics_spec, composite_partition
from .wetworks_takeoff_svg import (
    audit_wetworks_svg, audit_wetworks_takeoff, compile_wetworks_takeoff,
    demo_wetworks_spec, render_wetworks_html, render_wetworks_svg,
)
from .facade_stair_ubbl_qa import audit_facade_stair, demo_facade_stair_spec, mullion_deflection
from .cctv_poe_layout import audit_cctv_poe, demo_cctv_poe_spec
from .entrance_gate_qa import audit_entrance_gate, demo_entrance_gate_spec, vehicle_clearance
from .kitchen_joinery_qa import audit_kitchen_joinery, demo_kitchen_spec
from .ceiling_cove_qa import audit_ceiling_cove, demo_ceiling_cove_spec
from .wardrobe_joinery_qa import audit_wardrobe_joinery, demo_wardrobe_spec
from .wet_area_qa import audit_wet_area, demo_wet_area_spec, optimize_tile_grid
from .subcon_fourview_svg import (
    audit_shop_sheet, compile_shop_sheet, demo_shop_sheet_spec,
    render_shop_sheet_html, render_shop_sheet_svg,
)

# Keep stdlib-only drafting usable without importing the numerical render or
# mesh stack. Public convenience names still resolve to their original objects.
def __getattr__(name):
    from importlib import import_module

    if name not in __all__:
        raise AttributeError(name)
    if name.startswith("lint_") and name != "lint_gate":
        module = "lint_gate"
    elif name in {"PRINTER_PROFILES", "PrinterProfile", "tile_storey_maquette", "check_maquette_printability",
                  "compile_maquette_stl", "verify_watertight_stl"}:
        module = "maquette_stl"
    elif name in {"PROJECT_PRESETS", "audit_project", "compile_project_audit", "demo_project_manifest",
                  "render_readiness_html"}:
        module = "project_cockpit"
    elif name in {"project_cockpit", "lint_gate", "maquette_stl"}:
        return import_module("."+name, __name__)
    else:
        raise AttributeError(name)
    value = getattr(import_module("."+module, __name__), name)
    globals()[name] = value
    return value


__all__ = [
    "__version__",
    "accessibility_ms1184_qa", "audit_accessibility", "compile_accessibility", "demo_accessibility_spec",
    "render_accessibility_csv", "render_accessibility_svg", "lint_accessibility_ms1184_qa",
    "staircase_ergonomics_qa", "audit_staircase", "compile_staircase", "demo_staircase_spec",
    "render_staircase_csv", "render_staircase_svg", "lint_staircase_ergonomics_qa",
    "handover_punchlist_qa", "audit_handover_punchlist", "compile_handover_punchlist", "demo_handover_punchlist_spec",
    "render_handover_punchlist_csv", "render_handover_punchlist_svg", "lint_handover_punchlist_qa",
    "roof_stormwater_pv_qa", "audit_roof_stormwater_pv", "compile_roof_stormwater_pv", "demo_roof_stormwater_pv_spec",
    "gutter_capacity_l_s", "render_roof_stormwater_pv_csv", "render_roof_stormwater_pv_svg", "lint_roof_stormwater_pv_qa",
    "fire_egress_ubbl_qa", "audit_fire_egress", "compile_fire_egress", "demo_fire_egress_spec",
    "render_fire_egress_csv", "render_fire_egress_svg", "lint_fire_egress_ubbl_qa",
    "structural_reno_screening", "audit_structural_reno", "compile_structural_screening", "demo_structural_screening_spec",
    "render_structural_screening_csv", "render_structural_screening_svg", "lint_structural_reno_screening",
    "sanitary_plumbing_qa", "audit_sanitary_plumbing", "compile_sanitary_plumbing", "demo_sanitary_plumbing_spec",
    "hazen_williams_head_m", "render_sanitary_csv", "render_sanitary_svg", "lint_sanitary_plumbing_qa",
    "hpl_sheet_nesting", "audit_hpl_sheet_nesting", "compile_sheet_nesting", "demo_sheet_nesting_spec",
    "developed_arc_mm", "render_cutlist_csv", "render_sheet_nesting_svg", "lint_hpl_sheet_nesting",
    "quantity_reconciliation", "audit_quantity_reconciliation", "compile_quantity_reconciliation",
    "demo_quantity_takeoff_spec", "render_quantity_csv", "render_quantity_svg", "lint_quantity_reconciliation",
    "dxf_architectural", "audit_architectural_dxf", "compile_architectural_dxf", "demo_dxf_spec",
    "parse_architectural_dxf", "plan_to_dxf_spec", "render_architectural_dxf", "lint_architectural_dxf",
    "electrical_db_schedule", "audit_electrical_db", "compile_db_schedule", "demo_electrical_db_spec",
    "render_db_csv", "render_db_svg", "lint_electrical_db", "voltage_drop_pct",
    "equatorial_daylight", "audit_equatorial_daylight", "demo_daylight_spec", "lightwell_efficiency",
    "solar_position", "lint_equatorial_daylight",
    "tropical_hvac_qa",
    "audit_tropical_hvac",
    "demo_tropical_hvac_spec",
    "lint_tropical_hvac_qa",
    "acoustics_rt60_qa",
    "audit_acoustics",
    "demo_acoustics_spec",
    "composite_partition",
    "lint_acoustics_rt60_qa",
    "project_cockpit",
    "PROJECT_PRESETS",
    "audit_project",
    "compile_project_audit",
    "demo_project_manifest",
    "render_readiness_html",
    "lint_project_readiness",
    "wetworks_takeoff_svg",
    "audit_wetworks_svg",
    "audit_wetworks_takeoff",
    "compile_wetworks_takeoff",
    "demo_wetworks_spec",
    "render_wetworks_html",
    "render_wetworks_svg",
    "lint_wetworks_takeoff",
    "facade_stair_ubbl_qa",
    "audit_facade_stair",
    "demo_facade_stair_spec",
    "mullion_deflection",
    "lint_facade_stair_ubbl_qa",
    "cctv_poe_layout",
    "audit_cctv_poe",
    "demo_cctv_poe_spec",
    "lint_cctv_poe_layout",
    "entrance_gate_qa",
    "audit_entrance_gate",
    "demo_entrance_gate_spec",
    "vehicle_clearance",
    "lint_entrance_gate_qa",
    "wet_area_qa",
    "audit_wet_area",
    "demo_wet_area_spec",
    "optimize_tile_grid",
    "lint_wet_area_qa",
    "wardrobe_joinery_qa",
    "audit_wardrobe_joinery",
    "demo_wardrobe_spec",
    "lint_wardrobe_joinery_qa",
    "ceiling_cove_qa",
    "audit_ceiling_cove",
    "demo_ceiling_cove_spec",
    "lint_ceiling_cove_qa",
    "subcon_fourview_svg",
    "audit_shop_sheet",
    "compile_shop_sheet",
    "demo_shop_sheet_spec",
    "render_shop_sheet_svg",
    "render_shop_sheet_html",
    "lint_shop_sheet",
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
