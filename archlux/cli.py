"""Command-line interface for ArchLux v0.1.0."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from archlux import __version__
from archlux.evolver import evaluate_image_file, evolve_vfb_on_exr, save_evolution_report
from archlux.lint_gate import lint_blend_file_via_subprocess, lint_image_file
from archlux.studio_stack import evolve_studio_multilayer_exr
from archlux.vfb import VFBConfig, generate_editorial_cube_lut, process_vfb_file, save_cube_lut


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="archlux",
        description="ArchLux — Open-Source Architectural Path-Tracing & A/B Evolution Engine",
    )
    parser.add_argument("--version", action="version", version=f"archlux {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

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

    p_studio = sub.add_parser("studio-evolve", help="Run v0.4.0 Studio Masterclass LightMix/AO/Cryptomatte + VFB optimization on a Multi-Layer EXR")
    p_studio.add_argument("--exr", required=True, help="Input Blender 5.2+ Multi-Layer EXR path")
    p_studio.add_argument("--out-png", required=True, help="Champion output PNG path")
    p_studio.add_argument("--report", required=True, help="Output studio telemetry JSON path")

    p_lut = sub.add_parser("export-lut", help="Export a built-in clean-room architectural .cube 3D LUT")
    p_lut.add_argument("--preset", default="arch_editorial_clean")
    p_lut.add_argument("--size", type=int, default=17)
    p_lut.add_argument("--out", required=True)

    p_lint_img = sub.add_parser("lint-image", help="Hard-gate check an sRGB deliverable (exit 1 on violation)")
    p_lint_img.add_argument("image", help="Path to sRGB PNG/WebP/JPG render")

    p_lint_blend = sub.add_parser("lint-blend", help="Hard-gate check a .blend scene pre-render via headless Blender (exit 1 on violation)")
    p_lint_blend.add_argument("blend", help="Path to .blend file")
    p_lint_blend.add_argument("--blender", default="blender", help="Blender executable path")
    p_lint_blend.add_argument("--allow-no-multipass", action="store_true", help="Skip G4 compositor check on raw base blends")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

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

    if args.command == "lint-image":
        rep = lint_image_file(args.image, strict=False)
        print(json.dumps(rep.to_dict(), indent=2))
        return 0 if rep.passed else 1

    if args.command == "lint-blend":
        rc, payload = lint_blend_file_via_subprocess(
            args.blend,
            blender_bin=args.blender,
            require_multipass=not args.allow_no_multipass,
        )
        print(json.dumps(payload, indent=2))
        return rc

    return 1


if __name__ == "__main__":
    sys.exit(main())
