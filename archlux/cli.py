"""Command-line interface for ArchLux v1.6.0."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from archlux import (
    PRINTER_PROFILES, __version__, audit_shop_sheet, compile_maquette_stl, compile_shop_sheet, demo_ceiling_cove_spec,
    demo_kitchen_spec, demo_shop_sheet_spec, demo_wardrobe_spec, demo_wet_area_spec,
    lint_ceiling_cove_qa, lint_wardrobe_joinery_qa, lint_wet_area_qa,
    demo_cctv_poe_spec, demo_entrance_gate_spec, demo_facade_stair_spec, demo_wetworks_spec,
    lint_cctv_poe_layout, lint_entrance_gate_qa, lint_facade_stair_ubbl_qa, lint_wetworks_takeoff,
    audit_wetworks_svg, compile_wetworks_takeoff, render_wetworks_html,
    PROJECT_PRESETS, demo_acoustics_spec, demo_tropical_hvac_spec, demo_project_manifest,
    lint_acoustics_rt60_qa, lint_tropical_hvac_qa, lint_project_readiness, render_readiness_html,
    compile_architectural_dxf, demo_dxf_spec, lint_architectural_dxf,
    demo_electrical_db_spec, lint_electrical_db, render_db_csv, render_db_svg,
    demo_daylight_spec, lint_equatorial_daylight,
    demo_roof_stormwater_pv_spec, lint_roof_stormwater_pv_qa, render_roof_stormwater_pv_csv, render_roof_stormwater_pv_svg,
    demo_fire_egress_spec, lint_fire_egress_ubbl_qa, render_fire_egress_csv, render_fire_egress_svg,
    demo_structural_screening_spec, lint_structural_reno_screening, render_structural_screening_csv,
    render_structural_screening_svg,
    demo_accessibility_spec, lint_accessibility_ms1184_qa, render_accessibility_csv, render_accessibility_svg,
    demo_staircase_spec, lint_staircase_ergonomics_qa, render_staircase_csv, render_staircase_svg,
    demo_handover_punchlist_spec, lint_handover_punchlist_qa, render_handover_punchlist_csv, render_handover_punchlist_svg,
    demo_sanitary_plumbing_spec, lint_sanitary_plumbing_qa, render_sanitary_csv, render_sanitary_svg,
    demo_sheet_nesting_spec, lint_hpl_sheet_nesting, render_cutlist_csv, render_sheet_nesting_svg,
    demo_quantity_takeoff_spec, lint_quantity_reconciliation, render_quantity_csv, render_quantity_svg,
)
from archlux.subcon_fourview_svg import KINDS
from archlux.cad_bq import (
    compute_bill_of_quantities,
    export_bq_html,
    export_bq_markdown,
    export_plan_to_dxf,
    render_plan_svg,
)
from archlux.evolver import (
    evaluate_image_file,
    evolve_vfb_on_exr,
    save_evolution_report,
)
from archlux.lightmix_lab import export_lightmix_lab_html
from archlux.lint_gate import (
    lint_architectural_junction_detailing,
    lint_architectural_plan,
    lint_blend_file_via_subprocess,
    lint_harmonic_micro_motion_and_audio_lufs,
    lint_image_file,
    lint_kitchen_joinery_qa,
    lint_lightmap_atlas,
    lint_malaysian_ubbl_tropical_compliance,
    lint_mep_layout,
    lint_optical_sensor_realism,
    lint_path_guiding_gi_transport,
    lint_perpendicular_mep_symbols,
    lint_shapekey_guard,
    lint_studio_exr,
    lint_swatch_pbr_maps,
    lint_switch_loop_and_48v_track_load,
    lint_temporal_lightmix_coherence,
    lint_wainscoting_pier_clearance,
    lint_walkthrough_parallax_and_2pt_verticals,
    lint_wet_area_drop_and_plinth,
)
from archlux.mep_router import route_mep_for_plan
from archlux.optics import OPTICS_PRESETS, process_optics_file
from archlux.plan_schema import (
    ArchitecturalPlan,
    build_demo_milan_suite_plan,
    build_demo_roman_loft_plan,
)
from archlux.prompt_compiler import (
    compile_architectural_prompts,
    format_prompt_pack,
    list_style_presets,
)
from archlux.studio_benchmark import (
    format_benchmark_markdown,
    run_multi_scene_benchmark,
)
from archlux.studio_stack import evolve_studio_multilayer_exr
from archlux.swatch_pbr import MaterialProfile, swatch_file_to_pbr
from archlux.vfb import (
    VFBConfig,
    generate_editorial_cube_lut,
    process_vfb_file,
    save_cube_lut,
)
from archlux.video_to_layout import (
    L4_24GB_PRESET,
    OFFICIAL_SPATIALLM_HF_QWEN_1_1,
    OFFICIAL_VGGT_HF_COMMERCIAL,
    run_video_to_layout_pipeline,
)
from archlux.vr_exporter import export_vr_html


def _load_plan_arg(spec: str) -> ArchitecturalPlan:
    key = spec.strip().lower()
    if key in {"demo01", "milan", "milan-suite"}:
        return build_demo_milan_suite_plan()
    if key in {"demo02", "roman", "roman-loft"}:
        return build_demo_roman_loft_plan()
    return ArchitecturalPlan.load_json(spec)


TABLE_EXPORTS = {
    "db-panel": (render_db_csv, render_db_svg),
    "sanitary-plumbing": (render_sanitary_csv, render_sanitary_svg),
    "sheet-nesting": (render_cutlist_csv, render_sheet_nesting_svg),
    "quantity-takeoff": (render_quantity_csv, render_quantity_svg),
    "roof-stormwater-pv": (render_roof_stormwater_pv_csv, render_roof_stormwater_pv_svg),
    "fire-egress": (render_fire_egress_csv, render_fire_egress_svg),
    "structural-screening": (render_structural_screening_csv, render_structural_screening_svg),
    "accessibility": (render_accessibility_csv, render_accessibility_svg),
    "staircase": (render_staircase_csv, render_staircase_svg),
    "handover-punchlist": (render_handover_punchlist_csv, render_handover_punchlist_svg),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="archlux",
        description=(
            f"ArchLux v{__version__} — Autonomous Full-Stack Architectural Design, Physics-Banded "
            "Single-Swatch PBR (G18), Corona-Grade Raytracing, Offline VR, CAD/DXF & 5-Layer MEP Engine"
        ),
    )
    parser.add_argument("--version", action="version", version=f"archlux {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    maquette = sub.add_parser("maquette", help="Compile stackable binary MSLA/FDM tiles and run G33")
    maquette.add_argument("--input", type=Path, required=True, help="Plan JSON")
    maquette.add_argument("--out-dir", type=Path, required=True)
    maquette.add_argument("--scale", type=int, choices=(50, 75, 100), default=75)
    maquette.add_argument("--nozzle-mm", type=float, default=0.4)
    maquette.add_argument("--layer-height-mm", type=float, help="Layer height, defaults to printer profile")
    maquette.add_argument("--min-wall-perimeters", type=int, default=2)
    maquette.add_argument("--printer", choices=tuple(PRINTER_PROFILES), help="Safe working envelope and process")
    maquette.add_argument("--bed", help="Custom X,Y,Z in mm, bounded by the selected printer")
    maquette.add_argument("--auto-tile", action="store_true", help="Partition and key oversized floors")
    maquette.add_argument("--seam-clearance-mm", type=float, help="Lateral fit per side in print mm")
    maquette.add_argument("--vent-diameter-mm", type=float, default=2.6, help="Clear MSLA bore, at least 2.5 mm")
    maquette.add_argument("--no-auto-vent", action="store_true", help="Reject cups instead of drilling them")
    maquette.add_argument("--max-bridge-print-mm", type=float, default=32.0)
    maquette.add_argument("--auto-thicken", action="store_true", help="Widen thin walls about their centrelines")
    maquette.add_argument("--auto-support", action="store_true", help="Add breakaway ribs under long lintels")
    maquette.add_argument("--xy-clearance-mm", type=float, default=0.22)
    maquette.add_argument("--z-clearance-mm", type=float, default=0.30)
    maquette.add_argument("--json", action="store_true", help="Print the complete measurement report")

    kitchen = sub.add_parser("kitchen-qa", help="Check joinery, worktop cuts and service clearances (G34)")
    source = kitchen.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path, help="Kitchen measurements in JSON")
    source.add_argument("--demo", action="store_true", help="Use a synthetic wet kitchen")
    kitchen.add_argument("--out-json", type=Path, help="Write the complete G34 audit")
    kitchen.add_argument("--json", action="store_true", help="Print measurements and all checks")

    for name, title, evaluate, demo in (
        ("wet-area-qa", "Check screed falls, ponding, membranes, seats and tile cuts (G35)",
         lint_wet_area_qa, demo_wet_area_spec),
        ("wardrobe-qa", "Check HPL, lift trajectory, drawers and dressing aisle (G36)",
         lint_wardrobe_joinery_qa, demo_wardrobe_spec),
        ("ceiling-cove-qa", "Trace cove sightlines and check plenum and track depth (G37)",
         lint_ceiling_cove_qa, demo_ceiling_cove_spec),
        ("wetworks", "Check takeoff quantities and compile a paired elevation sheet (G39)",
         lint_wetworks_takeoff, demo_wetworks_spec),
        ("facade-stair-qa", "Check stair pitch, guards and exposed mullion deflection (G40)",
         lint_facade_stair_ubbl_qa, demo_facade_stair_spec),
        ("cctv-poe", "Trace camera visibility, privacy and recorder requirements (G41)",
         lint_cctv_poe_layout, demo_cctv_poe_spec),
        ("entrance-gate-qa", "Check pier finishes, folding gate, driveway and door swing (G42)",
         lint_entrance_gate_qa, demo_entrance_gate_spec),
        ("tropical-hvac", "Calculate tropical cooling, air throw, charge and drain fall (G43)",
         lint_tropical_hvac_qa, demo_tropical_hvac_spec),
        ("acoustics", "Calculate room decay, treatment areas and speech privacy (G44)",
         lint_acoustics_rt60_qa, demo_acoustics_spec),
        ("audit-project", "Issue a multi-room project readiness scorecard (G33–G57)",
         lint_project_readiness, demo_project_manifest),
        ("dxf-cad", "Compile or audit a 1:1 mm architectural DXF (G46)",
         lint_architectural_dxf, demo_dxf_spec),
        ("db-panel", "Balance branch circuits and check distribution board capacity (G47)",
         lint_electrical_db, demo_electrical_db_spec),
        ("daylight-glare", "Project solar patches and measure the workplane grid (G48)",
         lint_equatorial_daylight, demo_daylight_spec),
        ("sanitary-plumbing", "Screen drain falls, seals, interceptors and water supply (G49)",
         lint_sanitary_plumbing_qa, demo_sanitary_plumbing_spec),
        ("sheet-nesting", "Nest grain-locked HPL and plywood blanks (G50)",
         lint_hpl_sheet_nesting, demo_sheet_nesting_spec),
        ("quantity-takeoff", "Reconcile physical drawing and schedule quantities (G51)",
         lint_quantity_reconciliation, demo_quantity_takeoff_spec),
        ("roof-stormwater-pv", "Screen gutters, blocked outlets, roof pitches and solar arrays (G52)",
         lint_roof_stormwater_pv_qa, demo_roof_stormwater_pv_spec),
        ("fire-egress", "Check walked escape paths, openings and fire equipment (G53)",
         lint_fire_egress_ubbl_qa, demo_fire_egress_spec),
        ("structural-screening", "Screen demolition, lintel bearing and suspended slab loads (G54)",
         lint_structural_reno_screening, demo_structural_screening_spec),
        ("accessibility", "Screen wheelchair circulation, ramps and seated reach (G55)",
         lint_accessibility_ms1184_qa, demo_accessibility_spec),
        ("staircase", "Check finished steps, walking lines, child gaps and handrails (G56)",
         lint_staircase_ergonomics_qa, demo_staircase_spec),
        ("handover-punchlist", "Check snag evidence and issue a numbered closeout plan (G57)",
         lint_handover_punchlist_qa, demo_handover_punchlist_spec),
    ):
        aliases = {"tropical-hvac": ["hvac-qa", "tropical-hvac-qa"], "acoustics": ["acoustics-qa"],
                   "dxf-cad": ["dxf-architectural"], "db-panel": ["electrical-db"],
                   "daylight-glare": ["daylight"], "sanitary-plumbing": ["sanitary-plumbing-qa"],
                   "sheet-nesting": ["hpl-sheet-nesting"], "quantity-takeoff": ["quantity-reconciliation"],
                   "roof-stormwater-pv": ["roof-pv"], "fire-egress": ["fire-egress-ubbl"],
                   "structural-screening": ["structural-reno"], "accessibility": ["accessibility-ms1184"],
                   "staircase": ["staircase-ergonomics"], "handover-punchlist": ["handover"]}
        command = sub.add_parser(name, help=title, aliases=aliases.get(name, []))
        command.set_defaults(craft_gate=evaluate, demo_spec=demo, craft_name=name)
        source = command.add_mutually_exclusive_group(required=True)
        source.add_argument("--input", type=Path, help="Measurement JSON")
        source.add_argument("--demo", action="store_true", help="Run a synthetic example")
        command.add_argument("--json", action="store_true", help="Print all measurements and findings")
        command.add_argument("--out-json", type=Path, help="Write the full report")
        if name == "dxf-cad":
            source.add_argument("--check", type=Path, help="Read back an issued G46 DXF")
            command.add_argument("--out-dxf", "--out", type=Path, help="Write a verified AC1027 DXF")
        if name in TABLE_EXPORTS:
            command.add_argument("--out-svg", type=Path, help="Save the checked diagram as SVG")
            command.add_argument("--out-csv", type=Path, help="Save the schedule as UTF-8 CSV")
        if name == "fire-egress":
            source.add_argument("--preset", choices=("landed", "homestay", "office"), help="Measured escape scenario")
        if name == "audit-project":
            source.add_argument("--preset", choices=PROJECT_PRESETS, help="Synthetic whole-project manifest")
            command.add_argument("--out-html", type=Path, help="Print-ready standalone readiness report")
            command.add_argument("--out-manifest", type=Path, help="Save the selected synthetic preset as JSON")
        if name == "wetworks":
            source.add_argument("--check", type=Path, help="Audit a compiled G39 SVG")
            command.add_argument("--out-svg", "--out", type=Path, help="Save a verified wet-works sheet")
            command.add_argument("--out-html", type=Path, help="Save a standalone A3 viewer")
        if name == "wet-area-qa":
            command.add_argument("--out-checklist", type=Path, help="Save a blank ponding-test record as JSON")

    sheet = sub.add_parser("shop-sheet", help="Compile a four-view A3 SVG or check an existing sheet (G38)")
    source = sheet.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path, help="Parametric joinery measurements")
    source.add_argument("--preset", choices=KINDS, help="Built-in measured assembly")
    source.add_argument("--demo", action="store_true", help="Use the cabinet preset")
    source.add_argument("--check", type=Path, help="Read back a previously generated SVG")
    sheet.add_argument("--out-svg", "--out", type=Path, help="Output SVG sheet")
    sheet.add_argument("--out-html", type=Path, help="Also save a self-contained print viewer")
    sheet.add_argument("--out-json", type=Path, help="Save the annotation audit")
    sheet.add_argument("--json", action="store_true", help="Print the annotation audit")

    p_gi = sub.add_parser("lint-gi", help="Audit a measured interior transport JSON receipt (G23)")
    p_gi.add_argument("spec", type=Path, help="GI or Blender scene receipt JSON")
    p_my = sub.add_parser("lint-malaysia", help="Screen residential room and trade measurements (G24)")
    p_my.add_argument("spec", type=Path, help="Measured JSON specification or ArchitecturalPlan")
    p_detail = sub.add_parser("export-junctions-dxf", help="Verify and draw six 1:1 mm DXF and SVG details (G25/G26)")
    p_detail.add_argument("--out", type=Path, required=True, help="Output .dxf path, with matching .svg beside it")

    p_lmep = sub.add_parser(
        "lint-mep",
        help="Audit 90 deg outward-normal MEP symbols, 0 deg labels, channel isolation & ST Malaysia wet clearance (G27)",
    )
    p_lmep.add_argument("layout", help="ElectricalLayoutPlan JSON path or built-in preset ('demo')")
    p_lmep.add_argument("--out-svg", type=Path, default=None, help="Optional Swiss-minimalist vector SVG export path")
    p_lmep.add_argument("--snap", action="store_true", help="Snap symbols perpendicular to host outward normals before auditing")

    p_lwain = sub.add_parser(
        "lint-wainscoting",
        help="Audit European wainscoting golden-ratio chair-rail, narrow-pier frame culling & corner/skirting junctions (G28)",
    )
    p_lwain.add_argument("elevation", help="WainscotingElevationPlan JSON path or built-in preset ('demo')")
    p_lwain.add_argument("--out-svg", type=Path, default=None, help="Optional Swiss-minimalist elevation SVG export path")
    p_lwain.add_argument("--auto-cull", action="store_true", help="Re-partition and auto-cull narrow pier sliver frames before auditing")
    p_lwain.add_argument("--golden-rail", action="store_true", help="Snap chair-rail top to exact phi (1.618) golden split before auditing")

    p_lloop = sub.add_parser(
        "lint-lighting-loops",
        help="Audit residential 2-way/intermediate switch loops and 48V magnetic track driver headroom & voltage drop (G29)",
    )
    p_lloop.add_argument("plan", help="LightingLoopPlan JSON path or built-in preset ('demo')")
    p_lloop.add_argument("--out-svg", type=Path, default=None, help="Optional Swiss-minimalist switch loop & 48V schedule SVG export path")
    p_lloop.add_argument("--fix-48v", action="store_true", help="Auto-size 48V drivers & feed topology before auditing")

    p_walk = sub.add_parser(
        "plan-walkthrough", help="Plan a 24 fps camera rig, EDL and two-stem audio bed (G30/G31)"
    )
    source = p_walk.add_mutually_exclusive_group()
    source.add_argument("--preset", choices=["tropical-villa-16shot"], default="tropical-villa-16shot")
    source.add_argument("--input", type=Path, help="Recheck an existing CLI or browser rig JSON")
    p_walk.add_argument("--out-json", type=Path, help="Write Blender camera keys and FFmpeg argument lists")
    p_walk.add_argument("--out-svg", type=Path, help="Write a shot sheet and overlapping edit strip")
    p_walk.add_argument("--lint", action="store_true", help="Run G30 and G31 and block invalid exports")

    p_score = sub.add_parser("score", help="Score an sRGB render PNG/WebP across 4 photographic metrics")
    p_score.add_argument("image", help="Path to sRGB PNG/WebP/JPG image")

    p_vfb = sub.add_parser("vfb", help="Process a linear HDR EXR through the ACES 2.0 optical darkroom")
    p_vfb.add_argument("--exr", required=True, help="Input linear float EXR or NPY file")
    p_vfb.add_argument("--out", required=True, help="Output PNG file")
    p_vfb.add_argument("--ev", type=float, default=0.0, help="Exposure EV offset")
    p_vfb.add_argument("--auto-ev", action="store_true", help="Auto-normalize exposure from linear median")
    p_vfb.add_argument("--halation", type=float, default=0.065, help="Optical halation intensity")
    p_vfb.add_argument("--lut", default=None, help="Optional path to .cube 3D LUT")
    p_vfb.add_argument("--preset", default="arch_editorial_clean", help="Built-in LUT preset")

    p_evolve = sub.add_parser("evolve", help="Run unattended 2-stage evolutionary VFB optimization on an EXR")
    p_evolve.add_argument("--exr", required=True, help="Input linear float EXR")
    p_evolve.add_argument("--out-png", required=True, help="Champion output PNG path")
    p_evolve.add_argument("--report", required=True, help="Output evolution telemetry JSON path")

    p_studio = sub.add_parser(
        "studio-evolve",
        help="Run Studio Masterclass LightMix/AO/Cryptomatte + VFB optimization on a Multi-Layer EXR",
    )
    p_studio.add_argument("--exr", required=True, help="Input Blender 5.2+ Multi-Layer EXR path")
    p_studio.add_argument("--out-png", required=True, help="Champion output PNG path")
    p_studio.add_argument("--report", required=True, help="Output studio telemetry JSON path")

    p_lut = sub.add_parser("export-lut", help="Export a built-in clean-room architectural .cube 3D LUT")
    p_lut.add_argument("--preset", default="arch_editorial_clean")
    p_lut.add_argument("--size", type=int, default=17)
    p_lut.add_argument("--out", required=True)

    p_lint_img = sub.add_parser("lint-image", help="Hard-gate check an sRGB deliverable (exit 1 on violation)")
    p_lint_img.add_argument("image", help="Path to sRGB PNG/WebP/JPG render")

    p_atlas = sub.add_parser("lint-lightmap-atlas", help="Check baked UV2 and atlas isolation (G19)")
    p_atlas.add_argument("scene", help="Path to a glTF 2.0 .glb or .gltf scene")

    p_keys = sub.add_parser("lint-shapekey-guard", help="Check shape keys and modifier visibility (G20)")
    p_keys.add_argument("manifest", help="Path to an object export manifest JSON")

    p_exr_gate = sub.add_parser(
        "lint-studio-exr",
        help="Check Multi-Layer Studio EXR LightGroup energy, AO, DiffCol & Cryptomatte float32 integrity (G21)",
    )
    p_exr_gate.add_argument("exr", help="Path to a Blender 5.2+ Multi-Layer Studio EXR")

    p_optics = sub.add_parser(
        "optics",
        help="Apply pre-exposure scene-linear camera optics & CMOS sensor pipeline (bloom/veil, MTF/CA/cos4, shot+readout noise, TPDF dither)",
    )
    p_optics.add_argument("--input", "--exr", dest="input", required=True, help="Input linear float32 .exr / .npy (or fallback SDR image)")
    p_optics.add_argument("--out", required=True, help="Output PNG (or .npy for 16-bit) path")
    p_optics.add_argument(
        "--preset",
        default="architectural_fullframe",
        choices=sorted(OPTICS_PRESETS.keys()),
        help="Camera optics & sensor preset",
    )
    p_optics.add_argument("--seed", type=int, default=42, help="Deterministic sensor noise & TPDF dither seed")
    p_optics.add_argument("--ev", type=float, default=None, help="Optional scene-linear exposure EV offset")
    p_optics.add_argument("--bit-depth", type=int, default=8, choices=[8, 16], help="Output quantization bit depth (8 or 16)")
    p_optics.add_argument("--receipt", default=None, help="Optional output JSON optical finish receipt path")

    p_lint_opt = sub.add_parser(
        "lint-optics",
        help="Check sRGB deliverable & optional optical receipt against G22 (Optical & CMOS Sensor Realism)",
    )
    p_lint_opt.add_argument("image", help="Path to sRGB PNG/WebP/JPG deliverable")
    p_lint_opt.add_argument("--receipt", default=None, help="Optional JSON optical finish receipt path")

    p_bench = sub.add_parser(
        "benchmark-studio",
        help="Run the multi-scene per-room LightMix + AO/Reflect/Cryptomatte post-stack A/B benchmark",
    )
    p_bench.add_argument("--exr-dir", default=None, help="Optional directory of real Multi-Layer .exr renders (defaults to 4-room clean-room suite)")
    p_bench.add_argument("--extended-scenes", action="store_true", help="Run extended 6-room synthetic suite (adds tropical wet ensuite & twilight blue-hour lounge)")
    p_bench.add_argument("--all-suites", action="store_true", help="Enable optics (G22), sequence coherence (G32), and all six discipline suites (G35–G57)")
    p_bench.add_argument("--width", type=int, default=256, help="Synthetic benchmark width in pixels (default 256)")
    p_bench.add_argument("--height", type=int, default=144, help="Synthetic benchmark height in pixels (default 144)")
    p_bench.add_argument("--no-ablation", action="store_true", help="Skip per-stage 6-pass ablation telemetry for faster runs")
    p_bench.add_argument("--with-optics", action="store_true", help="Also run pre-exposure camera optics (archlux.optics) & Gate G22 per scene")
    p_bench.add_argument("--with-landed-suite", action="store_true", help="Include G39–G42 site checks")
    p_bench.add_argument("--with-design-suite", action="store_true", help="Include G46–G48 drafting, DB and daylight checks")
    p_bench.add_argument("--with-handover-suite", action="store_true", help="Include G55–G57 accessibility, stairs and closeout")
    p_bench.add_argument("--with-safety-suite", action="store_true", help="Include G52–G54 roof, fire and structural checks")
    p_bench.add_argument("--with-physical-suite", action="store_true", help="Include G49–G51 plumbing, nesting and quantities")
    p_bench.add_argument("--with-craft-suite", action="store_true", help="Include G35–G38 construction checks")
    p_bench.add_argument("--with-sequence-coherence", action="store_true", help="Also run temporal LightMix timeline & cross-room CIE u'v' sequence coherence (Gate G32)")
    p_bench.add_argument("--out-json", default=None, help="Optional output JSON benchmark report path")
    p_bench.add_argument("--out-md", default=None, help="Optional output Markdown benchmark summary path")
    p_bench.add_argument("--out-dir", default=None, help="Optional output directory for side-by-side PNG comparisons")

    p_lmseq = sub.add_parser(
        "lint-lightmix-sequence",
        help="Audit temporal LightMix keyframe ramps, per-material Cryptomatte grades & cross-shot CIE u'v' coherence (G32)",
    )
    p_lmseq.add_argument("spec", help="LightMix timeline/sequence JSON path or built-in preset ('demo')")
    p_lmseq.add_argument("--frames", type=int, default=5, help="Interpolated frame count for timeline presets (default 5)")
    p_lmseq.add_argument("--out-json", type=Path, default=None, help="Optional output JSON audit report path")

    p_lmlab = sub.add_parser(
        "lightmix-lab",
        help="Export a zero-CDN, single-file interactive browser LightMix & Studio Post-Stack Lab HTML",
    )
    p_lmlab.add_argument("--exr", default=None, help="Optional single Multi-Layer .exr file to embed")
    p_lmlab.add_argument("--exr-dir", default=None, help="Optional directory of Multi-Layer .exr renders to embed")
    p_lmlab.add_argument("--max-width", type=int, default=256, help="Max encoded pass width in pixels (default 256)")
    p_lmlab.add_argument("--out-html", required=True, help="Output standalone .html file path")

    p_lint_blend = sub.add_parser(
        "lint-blend",
        help="Hard-gate check a .blend scene pre-render via headless Blender (exit 1 on violation)",
    )
    p_lint_blend.add_argument("blend", help="Path to .blend file")
    p_lint_blend.add_argument("--blender", default="blender", help="Blender executable path")
    p_lint_blend.add_argument(
        "--allow-no-multipass",
        action="store_true",
        help="Skip G4 compositor check on raw base blends",
    )

    # ---- v0.5.0 Full-Stack Architectural Commands ----
    p_prompt = sub.add_parser(
        "prompt",
        help="Compile Two-Stage Editorial Architectural Photography prompts & 6 luxury style presets",
    )
    p_prompt.add_argument("--room", default="living", help="Room type (living, bedroom, kitchen, bathroom, dining, study, entryway)")
    p_prompt.add_argument("--style", default="milanese-quiet-luxury", help="Style preset slug")
    p_prompt.add_argument("--stage2-occupants", action="store_true", help="Enable 1/15s tripod slow-shutter motion-blurred occupants in Stage-2")
    p_prompt.add_argument("--time-of-day", default="afternoon_sun", choices=["afternoon_sun", "morning_mist", "blue_hour_cove"])
    p_prompt.add_argument("--lens", type=int, default=None, help="Override lens focal length in mm")
    p_prompt.add_argument("--aperture", type=float, default=2.4, help="Optical aperture f-stop (default 2.4)")
    p_prompt.add_argument("--notes", default="", help="Optional custom architectural styling notes")
    p_prompt.add_argument("--format", dest="fmt", default="markdown", choices=["markdown", "json", "text"])
    p_prompt.add_argument("--list-styles", action="store_true", help="List all 6 luxury architectural style presets and exit")

    p_mep = sub.add_parser("mep", help="Auto-route 5-layer 3D MEP conduits/plumbing and enforce G16 code gate")
    p_mep.add_argument("--plan", default="demo01", help="Plan JSON path or built-in preset (demo01 | demo02)")
    p_mep.add_argument("--out-json", default=None, help="Optional output path to save full 5-layer MEP layout JSON")

    p_cad = sub.add_parser("cad-bq", help="Export layered AutoCAD R2000 .dxf, bilingual SVG floorplan, and physical quantity schedule (G16+G17)")
    p_cad.add_argument("--plan", default="demo01", help="Plan JSON path or built-in preset (demo01 | demo02)")
    p_cad.add_argument("--out-dxf", default=None, help="Output AutoCAD R2000 .dxf path")
    p_cad.add_argument("--out-svg", default=None, help="Output Swiss-minimalist bilingual .svg path")
    p_cad.add_argument("--out-bq-md", default=None, help="Output BQ Markdown report path")
    p_cad.add_argument("--out-bq-html", default=None, help="Output BQ clean editorial HTML report path")
    p_cad.add_argument("--out-bq-json", default=None, help="Output BQ JSON data path")

    p_vr = sub.add_parser("vr-export", help="Export a 100%% offline, zero-CDN, single-file WebGL2 Baked-GI VR walkthrough HTML")
    p_vr.add_argument("--plan", default="demo01", help="Plan JSON path or built-in preset (demo01 | demo02)")
    p_vr.add_argument("--out-html", required=True, help="Output standalone .html file path")
    p_vr.add_argument("--glb", default=None, help="Optional local Cycles Baked-GI .glb asset path")
    p_vr.add_argument("--glb-url", default=None, help="Optional relative/sibling URL for the .glb (e.g. media/demo01_baked_gi.glb for GitHub Pages)")
    p_vr.add_argument("--embed-glb", action="store_true", help="Embed --glb binary inline as base64 for 100%% offline file:// double-click single-file HTML")

    p_lint_plan = sub.add_parser("lint-plan", help="Hard-gate check an ArchitecturalPlan against G16 (MEP) & G17 (Scale/Clearance)")
    p_lint_plan.add_argument("plan", help="Plan JSON path or built-in preset (demo01 | demo02)")

    # ---- Physics-Banded Single-Swatch to PBR ----
    p_swatch = sub.add_parser(
        "swatch-to-pbr",
        help="Convert a single architectural swatch image into 6 physics-banded PBR maps + Blender bpy recipe (G18)",
    )
    p_swatch.add_argument("image", help="Input flat architectural swatch JPG/PNG/WebP image path")
    p_swatch.add_argument(
        "--profile",
        default=MaterialProfile.MATTE_WOOD_LAMINATE.value,
        choices=[p.value for p in MaterialProfile],
        help="Physical material profile preset",
    )
    p_swatch.add_argument(
        "--make-seamless",
        action="store_true",
        help="Apply two-band minimum-error seam quilting for seamless tiling across all 6 maps",
    )
    p_swatch.add_argument("--out-dir", required=True, help="Output directory for 6 PBR PNGs + Blender recipe")
    p_swatch.add_argument("--max-size", type=int, default=1024, help="Max texture dimension in pixels (0 keeps original)")
    p_swatch.add_argument("--normal-strength", type=float, default=None, help="Optional override for normal map strength")
    p_swatch.add_argument("--material-name", default=None, help="Optional Blender material name")
    p_swatch.add_argument(
        "--no-remove-glare",
        action="store_true",
        help="Disable localized phone-flash / showroom spotlight specular glare suppression",
    )

    for command, help_text in (
        ("solve-multiview", "Fit cameras and planes, then report spans and uncertainty in mm"),
        ("calibrate-albedo", "Compare matched matte patches in linear RGB"),
    ):
        metric = sub.add_parser(command, help=help_text)
        metric.add_argument("--config", required=True, type=Path, help="Input JSON configuration")
        metric.add_argument("--out", "--out-json", type=Path, help="Optional report path")

    # ---- Video-to-Layout: VGGT + SpatialLM / Manhattan RANSAC + Laser Scale Solver ----
    p_v2l = sub.add_parser(
        "video-to-layout",
        help="Reconstruct calibrated Wall/Door/Window layout, AutoCAD DXF & overlay PNG from walkthrough video or 3D point cloud",
    )
    p_v2l.add_argument("--video", default=None, help="Input indoor walkthrough .mp4 video or image directory (Stage A GPU VGGT)")
    p_v2l.add_argument("--point-cloud", default=None, help="Existing Z-up .ply point cloud path (skips VGGT GPU stage)")
    p_v2l.add_argument("--spatiallm-script", default=None, help="Existing SpatialLM SceneScript .txt path")
    p_v2l.add_argument(
        "--backend",
        default="manhattan_ransac",
        choices=["manhattan_ransac", "spatiallm", "dual"],
        help="Layout extraction engine (manhattan_ransac requires zero extra weights; dual runs SpatialLM + RANSAC backup)",
    )
    p_v2l.add_argument(
        "--laser-anchors",
        default=None,
        help="JSON array string or path to JSON file of laser measurements, e.g. '[{\"wall_id_or_pair\":\"wall_0\",\"measured_mm\":4200.0}]'",
    )
    p_v2l.add_argument(
        "--allow-piecewise-axis",
        action="store_true",
        help="Refine bounded orthogonal (sx*, sy*) axis scales in addition to global isotropic scale s*",
    )
    p_v2l.add_argument(
        "--cameras-json",
        default=None,
        help="Optional VGGT .cameras.json path to run Stage-C 3D reprojection X-Ray verification & opening refinement",
    )
    p_v2l.add_argument(
        "--keyframe-dir",
        default=None,
        help="Optional directory of keyframe RGB images paired with --cameras-json for Stage-C X-Ray overlay",
    )
    p_v2l.add_argument(
        "--no-auto-refine-openings",
        action="store_true",
        help="Disable Stage-C closed-loop 1D wall-tangent opening pose refinement",
    )
    p_v2l.add_argument("--vggt-model", default=OFFICIAL_VGGT_HF_COMMERCIAL, help="HuggingFace VGGT checkpoint ID")
    p_v2l.add_argument("--spatiallm-model", default=OFFICIAL_SPATIALLM_HF_QWEN_1_1, help="HuggingFace SpatialLM checkpoint ID")
    p_v2l.add_argument("--spatiallm-dir", default=None, help="Local directory of cloned manycore-research/SpatialLM repo")
    p_v2l.add_argument(
        "--max-keyframes",
        type=int,
        default=L4_24GB_PRESET.max_keyframes_single_pass,
        help="Max sharp parallax keyframes sampled for single-card 24GB L4 VRAM budget",
    )
    p_v2l.add_argument("--out-dir", required=True, help="Output directory for JSON, calibrated .dxf, and overlay .png")

    return parser


def _craft_command(args) -> int:
    def encode(value):
        return json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)

    def save(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(encode(value) + "\n", encoding="utf-8")

    try:
        paths = [getattr(args, name, None) for name in (
            "input", "check", "out_svg", "out_html", "out_json", "out_checklist", "out_manifest",
            "out_dxf", "out_csv")]
        files = [path.resolve() for path in paths if path is not None]
        if len(set(files)) != len(files):
            raise ValueError("Use distinct paths for the measurements and each output")
        spec = None
        if args.input:
            spec = json.loads(args.input.read_text(encoding="utf-8"))
            if not isinstance(spec, dict):
                raise ValueError("Expected a JSON measurement object")
        if args.command == "shop-sheet":
            from archlux.lint_gate import G38_FOURVIEW_SHOP_SHEET

            if args.check:
                if args.out_svg or args.out_html:
                    raise ValueError("Use --check by itself to audit an existing sheet")
                payload = audit_shop_sheet(args.check.read_text(encoding="utf-8"))
            else:
                if not args.out_svg:
                    raise ValueError("Set --out-svg for a new shop sheet")
                if spec is None:
                    spec = demo_shop_sheet_spec(args.preset or "cabinet")
                payload = compile_shop_sheet(spec, args.out_svg, out_html=args.out_html)
            payload["checks_run"] = [G38_FOURVIEW_SHOP_SHEET]
        elif args.command == "wetworks" and args.check:
            from archlux.lint_gate import G39_WETWORKS_TAKEOFF

            if args.out_svg or args.out_html:
                raise ValueError("Use --check by itself to audit an existing sheet")
            payload = audit_wetworks_svg(args.check.read_text(encoding="utf-8"))
            payload["checks_run"] = [G39_WETWORKS_TAKEOFF]
        else:
            if args.command == "audit-project":
                if args.input and args.out_manifest:
                    raise ValueError("--out-manifest is for synthetic presets only")
                if spec is None:
                    spec = demo_project_manifest(args.preset or "semi-d")
                    if args.out_manifest:
                        save(args.out_manifest, spec)
            elif args.craft_name == "dxf-cad" and args.check:
                if args.out_dxf or args.check.suffix.lower() != ".dxf":
                    raise ValueError("Use --check on an existing .dxf without --out-dxf")
                spec = args.check
            elif args.craft_name == "fire-egress" and args.preset:
                spec = args.demo_spec(args.preset)
            elif spec is None:
                spec = args.demo_spec()
            report = args.craft_gate(spec, strict=False)
            payload = {**report.summary, "checks_run": report.checks_run}
            if args.craft_name == "dxf-cad" and args.out_dxf and report.passed:
                if args.out_dxf.suffix.lower() != ".dxf":
                    raise ValueError("Select a .dxf output file")
                compile_architectural_dxf(spec, args.out_dxf)
            if (args.craft_name in TABLE_EXPORTS and payload.get("status") != "INVALID_SPEC"
                    and (args.craft_name != "sheet-nesting" or report.passed)):
                for path, render in zip((args.out_csv, args.out_svg), TABLE_EXPORTS[args.craft_name]):
                    if path:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(render(spec).encode("utf-8"))
            if args.command == "audit-project" and args.out_html and payload["matrix"]:
                html = render_readiness_html(payload)
                args.out_html.parent.mkdir(parents=True, exist_ok=True)
                args.out_html.write_text(html + "\n", encoding="utf-8")
            if args.command == "wetworks" and report.passed:
                if args.out_svg:
                    compile_wetworks_takeoff(spec, args.out_svg, out_html=args.out_html)
                elif args.out_html:
                    html = render_wetworks_html(spec)
                    args.out_html.parent.mkdir(parents=True, exist_ok=True)
                    args.out_html.write_text(html + "\n", encoding="utf-8")
            if getattr(args, "out_checklist", None) and "checklist" in payload:
                save(args.out_checklist, {**payload["checklist"], "status": payload["status"],
                                          "blocking_checks": [v["code"] for v in payload["violations"]]})
        if args.out_json:
            save(args.out_json, payload)
        if args.json:
            print(encode(payload))
        else:
            print(f"{payload['gate']} {payload['status']} · {payload['violation_count']} findings")
            if args.command == "audit-project" and payload["matrix"]:
                print(f'Readiness {payload["metrics"]["score_pct"]:.1f}% · {payload["metrics"]["room_count"]} spaces')
                for row in payload["matrix"]:
                    print(f'{row["gate"]} {row["status"]} · {row["title"]}')
            if "notice" in payload:
                print(payload["notice"])
            for item in payload["violations"]:
                print(f"{item['code']} · {item['target']} · {item['message']}")
            for message in payload["warnings"]:
                print(f"Review · {message}")
        return 0 if payload["passed"] else 1
    except (ValueError, OSError) as exc:
        error = encode({"passed": False, "errors": [str(exc)]}) if args.json else str(exc)
        print(error, file=sys.stderr)
        return 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if hasattr(args, "craft_gate") or args.command == "shop-sheet":
        return _craft_command(args)

    if args.command == "maquette":
        try:
            plan = json.loads(args.input.read_text(encoding="utf-8"))
            report = compile_maquette_stl(
                plan, args.out_dir, scale=args.scale, nozzle_mm=args.nozzle_mm,
                layer_height_mm=args.layer_height_mm, min_wall_perimeters=args.min_wall_perimeters,
                bed_size_mm=tuple(float(v) for v in args.bed.split(",")) if args.bed is not None else None,
                printer=args.printer, auto_tile=args.auto_tile, seam_clearance_mm=args.seam_clearance_mm,
                auto_vent=not args.no_auto_vent, vent_diameter_mm=args.vent_diameter_mm,
                max_bridge_print_mm=args.max_bridge_print_mm, auto_thicken=args.auto_thicken,
                auto_support=args.auto_support, xy_clearance_mm=args.xy_clearance_mm,
                z_clearance_mm=args.z_clearance_mm,
            )
        except (ValueError, OSError) as exc:
            error = json.dumps({"passed": False, "errors": [str(exc)]}) if args.json else str(exc)
            print(error, file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(report, indent=2, allow_nan=False))
        else:
            for part in report["parts"]:
                print(part["path"])
            if args.printer or args.auto_tile:
                print(f"G33 PASS · {report['tile_count']} parts · {report['batch_count']} batches")
                if report["profile"]["process"] == "MSLA":
                    print(f"{report['resin_ml']:.2f} mL · {report['mass_g']:.2f} g · {report['vent_count']} bores")
        return 0

    if args.command == "kitchen-qa":
        try:
            spec = demo_kitchen_spec() if args.demo else json.loads(args.input.read_text(encoding="utf-8"))
            if not isinstance(spec, dict):
                raise ValueError("Expected a kitchen specification object")
            gate = lint_kitchen_joinery_qa(spec, strict=False)
            audit = {**gate.summary, "checks_run": gate.checks_run}
            encoded = json.dumps(audit, indent=2, ensure_ascii=False, allow_nan=False)
            if args.out_json:
                if args.input and args.input.resolve() == args.out_json.resolve():
                    raise ValueError("Choose a report path distinct from the kitchen measurements")
                args.out_json.parent.mkdir(parents=True, exist_ok=True)
                args.out_json.write_text(encoded + "\n", encoding="utf-8")
            if args.json:
                print(encoded)
            else:
                print(f"G34 {audit['status']} · {audit['violation_count']} findings")
                for issue in audit["violations"]:
                    print(f"{issue['code']} · {issue['target']} · {issue['message']}")
            return 0 if gate.passed else 1
        except (ValueError, OSError) as exc:
            error = json.dumps({"passed": False, "errors": [str(exc)]}) if args.json else str(exc)
            print(error, file=sys.stderr)
            return 1

    if args.command in {"solve-multiview", "calibrate-albedo"}:
        from archlux.multiview_metrology import (
            MultiViewPlanarSolver,
            calibrate_surface_albedo,
        )

        try:
            config = json.loads(args.config.read_text(encoding="utf-8"))
            if args.command == "solve-multiview":
                result = MultiViewPlanarSolver(config).solve()
            else:
                result = calibrate_surface_albedo(config)
            encoded = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False)
            if args.out:
                if args.out.resolve() == args.config.resolve():
                    raise ValueError("Choose a report path distinct from the configuration")
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(encoded + "\n", encoding="utf-8")
            print(encoded)
            return 0
        except ImportError as exc:
            print(f"{exc}. Install archlux[metrology] for bundle adjustment", file=sys.stderr)
            return 1
        except (ValueError, KeyError, TypeError, OSError, ArithmeticError) as exc:
            print(json.dumps({"error": str(exc)}), file=sys.stderr)
            return 1

    if args.command == "plan-walkthrough":
        from archlux.walkthrough_director import (
            export_walkthrough_svg,
            plan_walkthrough,
        )

        try:
            if args.out_json and args.out_svg and args.out_json.resolve() == args.out_svg.resolve():
                raise ValueError("JSON and SVG need different output paths")
            rig = (
                json.loads(args.input.read_text(encoding="utf-8")) if args.input else plan_walkthrough(args.preset)
            )
            result = {}
            if args.lint or args.input:
                reports = [
                    gate(rig, strict=False)
                    for gate in (
                        lint_walkthrough_parallax_and_2pt_verticals,
                        lint_harmonic_micro_motion_and_audio_lufs,
                    )
                ]
                passed = all(report.passed for report in reports)
                result.update(
                    passed=passed,
                    verdict="PASS" if passed else "FAIL",
                    gates=[report.to_dict() for report in reports],
                )
                if not passed:
                    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
                    return 1
            result.update(
                shot_count=len(rig["shots"]),
                fps=rig["fps"],
                total_frames=rig["edl"]["total_frames"],
                duration_s=rig["edl"]["duration_s"],
            )
            if args.out_json:
                encoded = json.dumps(rig, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
                args.out_json.parent.mkdir(parents=True, exist_ok=True)
                args.out_json.write_text(encoded + "\n", encoding="utf-8")
                result["json"] = str(args.out_json)
            if args.out_svg:
                export_walkthrough_svg(rig, args.out_svg)
                result["svg"] = str(args.out_svg)
            if not (args.lint or args.input or args.out_json or args.out_svg):
                result = rig
            print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
            return 0
        except (OSError, ValueError, TypeError, KeyError) as exc:
            print(json.dumps({"passed": False, "verdict": "FAIL", "error": str(exc)}))
            return 1

    if args.command in {"lint-malaysia", "lint-gi", "export-junctions-dxf"}:
        try:
            if args.command == "export-junctions-dxf":
                from archlux.architectural_junctions import (
                    export_junction_details_dxf,
                    export_junction_details_svg,
                    standard_junctions,
                )

                if args.out.suffix.lower() != ".dxf":
                    raise ValueError("--out must name a .dxf file")
                details = standard_junctions()
                gates = [
                    check(details, strict=False)
                    for check in (lint_architectural_junction_detailing, lint_wet_area_drop_and_plinth)
                ]
                passed = all(gate.passed for gate in gates)
                result = {
                    "passed": passed,
                    "verdict": "PASS" if passed else "FAIL",
                    "gates": [gate.to_dict() for gate in gates],
                }
                if passed:
                    result["dxf"] = str(export_junction_details_dxf(args.out, details=details))
                    result["svg"] = str(export_junction_details_svg(args.out.with_suffix(".svg"), details=details))
                    result.update(detail_count=6, units="mm", scale="1:1")
            else:
                check = (
                    lint_malaysian_ubbl_tropical_compliance
                    if args.command == "lint-malaysia"
                    else lint_path_guiding_gi_transport
                )
                report = check(args.spec, strict=False)
                result = report.to_dict()
                result["verdict"] = report.summary["verdict"]
            print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
            return 0 if result["passed"] else 1
        except (OSError, ValueError, TypeError) as exc:
            print(json.dumps({"passed": False, "verdict": "FAIL", "error": str(exc)}))
            return 1

    if args.command == "lint-mep":
        from archlux.electrical_layout import (
            ElectricalLayoutPlan,
            build_demo_electrical_layout,
            export_electrical_layout_svg,
            snap_layout_perpendicular,
        )

        try:
            key = str(args.layout).strip()
            plan = build_demo_electrical_layout() if key.lower() in {"demo", "demo01"} else ElectricalLayoutPlan.load_json(key)
            if args.snap:
                plan = snap_layout_perpendicular(plan)
            rep = lint_perpendicular_mep_symbols(plan, strict=False)
            payload = rep.to_dict()
            payload["verdict"] = rep.summary.get("verdict", "FAIL")
            if args.out_svg is not None:
                export_electrical_layout_svg(plan, args.out_svg)
                payload["svg"] = str(args.out_svg)
            print(json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False))
            return 0 if rep.passed else 1
        except (OSError, ValueError, TypeError) as exc:
            print(json.dumps({"passed": False, "verdict": "FAIL", "error": str(exc)}))
            return 1

    if args.command == "lint-wainscoting":
        from archlux.wainscoting_trim import (
            WainscotingElevationPlan,
            build_demo_wainscoting_elevation,
            export_wainscoting_svg,
            partition_wainscoting_elevation,
        )

        try:
            key = str(args.elevation).strip()
            elev = (
                build_demo_wainscoting_elevation()
                if key.lower() in {"demo", "demo01"}
                else WainscotingElevationPlan.load_json(key)
            )
            if args.auto_cull or args.golden_rail:
                elev = partition_wainscoting_elevation(
                    elev,
                    auto_cull=bool(args.auto_cull),
                    align_golden_chair_rail=bool(args.golden_rail),
                )
            rep = lint_wainscoting_pier_clearance(elev, strict=False)
            payload = rep.to_dict()
            payload["verdict"] = rep.summary.get("verdict", "FAIL")
            if args.out_svg is not None:
                export_wainscoting_svg(elev, args.out_svg)
                payload["svg"] = str(args.out_svg)
            print(json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False))
            return 0 if rep.passed else 1
        except (OSError, ValueError, TypeError) as exc:
            print(json.dumps({"passed": False, "verdict": "FAIL", "error": str(exc)}))
            return 1

    if args.command == "lint-lighting-loops":
        from archlux.lighting_loops import (
            LightingLoopPlan,
            build_demo_lighting_loop_plan,
            export_lighting_loops_svg,
            recommend_48v_track_fix,
        )

        try:
            key = str(args.plan).strip()
            lplan = (
                build_demo_lighting_loop_plan()
                if key.lower() in {"demo", "demo01"}
                else LightingLoopPlan.load_json(key)
            )
            if args.fix_48v:
                lplan.magnetic_tracks = [recommend_48v_track_fix(t) for t in lplan.magnetic_tracks]
            rep = lint_switch_loop_and_48v_track_load(lplan, strict=False)
            payload = rep.to_dict()
            payload["verdict"] = rep.summary.get("verdict", "FAIL")
            if args.out_svg is not None:
                export_lighting_loops_svg(lplan, args.out_svg)
                payload["svg"] = str(args.out_svg)
            print(json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False))
            return 0 if rep.passed else 1
        except (OSError, ValueError, TypeError) as exc:
            print(json.dumps({"passed": False, "verdict": "FAIL", "error": str(exc)}))
            return 1

    if args.command == "score":
        sc = evaluate_image_file(args.image)
        print(json.dumps(sc.to_dict(), indent=2))
        return 0

    if args.command == "vfb":
        cfg = VFBConfig(
            exposure_ev=args.ev,
            auto_exposure=args.auto_ev,
            halation_intensity=args.halation,
            lut_path=args.lut,
            lut_preset=args.preset,
        )
        res = process_vfb_file(args.exr, args.out, config=cfg)
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "evolve":
        report = evolve_vfb_on_exr(args.exr)
        champ_cfg = VFBConfig(**report["champion_config"])
        vfb_out = process_vfb_file(args.exr, args.out_png, config=champ_cfg)
        report["champion_png"] = vfb_out
        save_evolution_report(report, args.report)
        print(json.dumps(report["champion_fullres_scorecard"], indent=2))
        return 0

    if args.command == "studio-evolve":
        res = evolve_studio_multilayer_exr(args.exr, args.out_png, report_path=args.report)
        print(json.dumps(res["scorecard"], indent=2))
        return 0 if res["gate_image"]["passed"] else 1

    if args.command == "export-lut":
        lut = generate_editorial_cube_lut(preset=args.preset, size=args.size)
        out = save_cube_lut(lut, args.out)
        print(json.dumps({"exported": str(out), "title": lut.title, "size": lut.size}, indent=2))
        return 0

    if args.command == "optics":
        res = process_optics_file(
            args.input,
            args.out,
            preset=args.preset,
            seed=int(args.seed),
            exposure_ev=args.ev,
            bit_depth=int(args.bit_depth),
            receipt_path=args.receipt,
        )
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "lint-optics":
        rep = lint_optical_sensor_realism(
            args.image,
            optics_receipt=args.receipt,
            strict=False,
        )
        print(json.dumps(rep.to_dict(), indent=2))
        return 0 if rep.passed else 1

    if args.command in ("lint-image", "lint-lightmap-atlas", "lint-shapekey-guard", "lint-studio-exr"):
        if args.command == "lint-lightmap-atlas":
            rep = lint_lightmap_atlas(args.scene, strict=False)
        elif args.command == "lint-shapekey-guard":
            rep = lint_shapekey_guard(args.manifest, strict=False)
        elif args.command == "lint-studio-exr":
            rep = lint_studio_exr(args.exr, strict=False)
        else:
            rep = lint_image_file(args.image, strict=False)
        print(json.dumps(rep.to_dict(), indent=2))
        return 0 if rep.passed else 1

    if args.command == "benchmark-studio":
        rep = run_multi_scene_benchmark(
            exr_dir=args.exr_dir,
            extended_scenes=bool(args.extended_scenes),
            all_suites=bool(args.all_suites),
            width=int(args.width),
            height=int(args.height),
            include_ablation=not bool(args.no_ablation),
            with_optics=bool(args.with_optics),
            with_sequence_coherence=bool(args.with_sequence_coherence),
            with_craft_suite=args.with_craft_suite,
            with_landed_suite=args.with_landed_suite,
            with_design_suite=args.with_design_suite,
            with_physical_suite=args.with_physical_suite,
            with_safety_suite=args.with_safety_suite,
            with_handover_suite=args.with_handover_suite,
            out_dir=args.out_dir,
        )
        if args.out_json:
            p_js = Path(args.out_json)
            p_js.parent.mkdir(parents=True, exist_ok=True)
            p_js.write_text(json.dumps(rep, indent=2), encoding="utf-8")
        if args.out_md:
            p_md = Path(args.out_md)
            p_md.parent.mkdir(parents=True, exist_ok=True)
            p_md.write_text(format_benchmark_markdown(rep), encoding="utf-8")
        print(json.dumps(rep["aggregate"], indent=2))
        return 0 if rep["aggregate"]["all_passed"] else 1

    if args.command == "lint-lightmix-sequence":
        rep = lint_temporal_lightmix_coherence(
            args.spec,
            num_frames=int(args.frames),
            strict=False,
        )
        payload = rep.to_dict()
        payload["verdict"] = rep.summary.get("verdict", "FAIL")
        if args.out_json is not None:
            args.out_json.parent.mkdir(parents=True, exist_ok=True)
            args.out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            payload["out_json"] = str(args.out_json)
        print(json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False))
        return 0 if rep.passed else 1

    if args.command == "lightmix-lab":
        res = export_lightmix_lab_html(
            args.out_html,
            exr_path=args.exr,
            exr_dir=args.exr_dir,
            max_width=int(args.max_width),
        )
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "lint-blend":
        rc, payload = lint_blend_file_via_subprocess(
            args.blend,
            blender_bin=args.blender,
            require_multipass=not args.allow_no_multipass,
        )
        print(json.dumps(payload, indent=2))
        return rc

    if args.command == "prompt":
        if args.list_styles:
            print(json.dumps(list_style_presets(), indent=2, ensure_ascii=False))
            return 0
        pack = compile_architectural_prompts(
            room=args.room,
            style=args.style,
            stage2_occupants=args.stage2_occupants,
            time_of_day=args.time_of_day,
            lens_mm=args.lens,
            aperture_f=args.aperture,
            custom_notes=args.notes,
        )
        print(format_prompt_pack(pack, fmt=args.fmt))
        return 0

    if args.command == "mep":
        plan = _load_plan_arg(args.plan)
        mep = route_mep_for_plan(plan)
        rep = lint_mep_layout(plan, mep, strict=False)
        if args.out_json:
            out_p = Path(args.out_json)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(json.dumps(mep.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        print(
            json.dumps(
                {
                    "project_id": plan.project_id,
                    "points": len(mep.points),
                    "runs": len(mep.runs),
                    "length_by_system_m": mep.length_by_system(),
                    "gate_g16": rep.to_dict(),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0 if rep.passed else 1

    if args.command == "cad-bq":
        plan = _load_plan_arg(args.plan)
        mep = route_mep_for_plan(plan)
        rep = lint_architectural_plan(plan, mep_layout=mep, strict=False)
        bq = compute_bill_of_quantities(plan, mep_layout=mep)
        exported: dict[str, str] = {}
        if args.out_dxf:
            exported["dxf"] = str(export_plan_to_dxf(plan, args.out_dxf, mep_layout=mep))
        if args.out_svg:
            p_svg = Path(args.out_svg)
            p_svg.parent.mkdir(parents=True, exist_ok=True)
            p_svg.write_text(render_plan_svg(plan, mep_layout=mep), encoding="utf-8")
            exported["svg"] = str(p_svg)
        if args.out_bq_md:
            p_md = Path(args.out_bq_md)
            p_md.parent.mkdir(parents=True, exist_ok=True)
            p_md.write_text(export_bq_markdown(bq), encoding="utf-8")
            exported["bq_markdown"] = str(p_md)
        if args.out_bq_html:
            p_html = Path(args.out_bq_html)
            p_html.parent.mkdir(parents=True, exist_ok=True)
            p_html.write_text(export_bq_html(bq), encoding="utf-8")
            exported["bq_html"] = str(p_html)
        if args.out_bq_json:
            p_js = Path(args.out_bq_json)
            p_js.parent.mkdir(parents=True, exist_ok=True)
            p_js.write_text(json.dumps(bq.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
            exported["bq_json"] = str(p_js)
        print(
            json.dumps(
                {
                    "project_id": plan.project_id,
                    "total_floor_area_m2": bq.total_floor_area_m2,
                    "bq_items": len(bq.items),
                    "exported": exported,
                    "gate_g16_g17": rep.to_dict(),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0 if rep.passed else 1

    if args.command == "vr-export":
        plan = _load_plan_arg(args.plan)
        mep = route_mep_for_plan(plan)
        bq = compute_bill_of_quantities(plan, mep_layout=mep)
        embed_flag = bool(args.embed_glb) or (args.glb is not None and not args.glb_url)
        out = export_vr_html(
            plan,
            args.out_html,
            mep_layout=mep,
            bq_report=bq,
            glb_path=args.glb,
            glb_url=args.glb_url,
            embed_glb=embed_flag,
        )
        print(
            json.dumps(
                {
                    "project_id": plan.project_id,
                    "exported_html": str(out),
                    "size_bytes": out.stat().st_size,
                    "glb_url": args.glb_url,
                    "embedded_glb": bool(embed_flag and args.glb),
                    "mep_runs": len(mep.runs),
                    "bq_items": len(bq.items),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    if args.command == "lint-plan":
        plan = _load_plan_arg(args.plan)
        rep = lint_architectural_plan(plan, strict=False)
        print(json.dumps(rep.to_dict(), indent=2, ensure_ascii=False))
        return 0 if rep.passed else 1

    if args.command == "swatch-to-pbr":
        result, files = swatch_file_to_pbr(
            args.image,
            args.out_dir,
            profile=args.profile,
            make_seamless=bool(args.make_seamless),
            max_size=int(args.max_size),
            normal_strength=args.normal_strength,
            material_name=args.material_name,
            remove_glare=not bool(args.no_remove_glare),
        )
        rep = lint_swatch_pbr_maps(result, strict=False)
        print(
            json.dumps(
                {
                    "profile": result.profile.value,
                    "seamless": result.seamless,
                    "resolution": [result.width, result.height_px],
                    "dominant_angle_deg": result.dominant_angle_deg,
                    "glare_suppression": result.metrics.get("glare_suppression"),
                    "elapsed_ms": result.elapsed_ms,
                    "files": {k: str(v) for k, v in files.items()},
                    "gate_g18": rep.to_dict(),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0 if rep.passed else 1

    if args.command == "video-to-layout":
        anchors = None
        if args.laser_anchors:
            raw_anc = args.laser_anchors.strip()
            if raw_anc.startswith("["):
                anchors = json.loads(raw_anc)
            else:
                anchors = json.loads(Path(raw_anc).read_text(encoding="utf-8"))
        res = run_video_to_layout_pipeline(
            out_dir=args.out_dir,
            video_path=args.video,
            point_cloud_ply=args.point_cloud,
            spatiallm_script_path=args.spatiallm_script,
            backend=args.backend,
            laser_anchors=anchors,
            allow_piecewise_axis=bool(args.allow_piecewise_axis),
            cameras_json_path=args.cameras_json,
            keyframe_dir=args.keyframe_dir,
            auto_refine_openings=not bool(args.no_auto_refine_openings),
            vggt_model_id=args.vggt_model,
            spatiallm_model_id=args.spatiallm_model,
            spatiallm_repo_dir=args.spatiallm_dir,
            max_keyframes=int(args.max_keyframes),
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
