"""Unit & integration tests for ArchLux v0.5.0 Offline VR Exporter, SKILL.md & CLI subcommands."""

from __future__ import annotations

import json
import re
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

import pytest

from archlux import __version__, cli
from archlux.plan_schema import (
    CalibrationRef,
    build_demo_milan_suite_plan,
    build_demo_roman_loft_plan,
)
from archlux.vr_exporter import export_vr_html

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_minimal_valid_glb(path: Path) -> Path:
    """Create a minimal spec-valid GLB 2.0 single-triangle binary for clean-room tests."""
    # 3 vertices (VEC3 float32 = 36 bytes)
    bin_data = struct.pack("<9f", 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0)
    gltf = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_data)}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(bin_data)}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
    }
    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "
    while len(bin_data) % 4 != 0:
        bin_data += b"\x00"
    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_data)
    header = struct.pack("<4sII", b"glTF", 2, total_len)
    json_chunk = struct.pack("<I4s", len(json_bytes), b"JSON") + json_bytes
    bin_chunk = struct.pack("<I4s", len(bin_data), b"BIN\x00") + bin_data
    path.write_bytes(header + json_chunk + bin_chunk)
    return path


def test_export_vr_html_is_offline_zero_cdn_and_js_syntax_valid(tmp_path: Path) -> None:
    for builder, fname in (
        (build_demo_milan_suite_plan, "demo01_vr.html"),
        (build_demo_roman_loft_plan, "demo02_vr.html"),
    ):
        out = export_vr_html(builder(), tmp_path / fname)
        raw = out.read_text(encoding="utf-8")
        assert "<!doctype html>" in raw.lower()
        assert "window.__ARCHLUX_VR_DATA__" in raw
        assert "IDLE · 0 FPS SLEEP" in raw
        assert "MEP X-Ray" in raw
        assert "Day / Night 3000K" in raw

        # Strictly zero external CDN <script src="http..."> or <link href="http...">
        ext = re.findall(r'<(?:script|link)\b[^>]*(?:src|href)=["\']https?://', raw, flags=re.I)
        assert not ext, f"External CDN dependency leaked into offline VR export: {ext}"

        # Verify embedded JSON payload includes room width/depth/area_m2 + 5 MEP systems
        m = re.search(r"window\.__ARCHLUX_VR_DATA__\s*=\s*(\{.*?\});", raw, flags=re.S)
        assert m, "Missing inline __ARCHLUX_VR_DATA__ payload"
        payload = json.loads(m.group(1).replace("<\\/", "</"))
        assert len(payload["plan"]["rooms"]) >= 2
        for room in payload["plan"]["rooms"]:
            assert room["width"] > 0 and room["depth"] > 0 and room["area_m2"] > 0
        bq = payload["bq"]
        assert set(bq) == {"project_id", "title", "total_floor_area_m2", "mep_lengths_m", "items", "disclaimer"}
        assert all(set(it) == {"code", "category", "description", "description_zh", "quantity", "unit", "source_note"}
                   for it in bq["items"])
        assert {it["unit"] for it in bq["items"]} == {"m", "m²", "pcs"}
        assert len(payload["systems"]) == 5
        assert len(payload["styles"]) == 6

        # If Node.js is installed, verify zero JS syntax errors across inline scripts
        if shutil.which("node"):
            scripts = re.findall(r"<script(?:\s[^>]*)?>(.*?)</script>", raw, flags=re.S | re.I)
            assert scripts
            for sc in scripts:
                with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
                    tf.write(sc)
                    tf_path = Path(tf.name)
                proc = subprocess.run(["node", "--check", str(tf_path)], capture_output=True, text=True)
                tf_path.unlink(missing_ok=True)
                assert proc.returncode == 0, f"JS syntax error: {proc.stderr}"


def test_export_vr_html_embeds_valid_glb_and_rejects_bad_glb(tmp_path: Path) -> None:
    glb_ok = _make_minimal_valid_glb(tmp_path / "tri.glb")
    out = export_vr_html(build_demo_milan_suite_plan(), tmp_path / "with_glb.html", glb_path=glb_ok)
    raw = out.read_text(encoding="utf-8")
    assert '"embedded_glb_name":"tri.glb"' in raw
    assert '"embedded_glb_b64":"Z2xUR' in raw  # base64("glTF...")

    bad_glb = tmp_path / "corrupt.glb"
    bad_glb.write_bytes(b"NOT_A_GLB_FILE_12345")
    with pytest.raises(ValueError, match="Invalid GLB binary header"):
        export_vr_html(build_demo_milan_suite_plan(), tmp_path / "fail.html", glb_path=bad_glb)

    with pytest.raises(FileNotFoundError):
        export_vr_html(build_demo_milan_suite_plan(), tmp_path / "fail2.html", glb_path=tmp_path / "missing.glb")


def test_repo_viewer_demo_and_agent_skill_files_exist_and_stay_synced() -> None:
    viewer = REPO_ROOT / "docs" / "viewer_demo.html"
    skill_root = REPO_ROOT / "SKILL.md"
    skill_mirror = REPO_ROOT / "skills" / "archlux" / "SKILL.md"
    assert viewer.is_file() and viewer.stat().st_size > 25_000
    assert skill_root.is_file() and skill_mirror.is_file()
    assert skill_root.read_text(encoding="utf-8") == skill_mirror.read_text(encoding="utf-8")
    assert "name: archlux" in skill_root.read_text(encoding="utf-8")
    assert __version__ == "1.6.0"
    for filename in (
        "index.html", "viewer_demo.html", "swatch_lab.html", "lightmix_lab.html", "mep_lab.html",
        "wainscoting_lab.html", "walkthrough_lab.html", "maquette_lab.html", "kitchen_qa_lab.html",
        "tropical_hvac_lab.html", "acoustics_lab.html", "studio_cockpit.html",
        "dxf_cad_lab.html", "db_panel_lab.html", "daylight_glare_lab.html",
        "accessibility_lab.html", "staircase_lab.html", "handover_punchlist_lab.html",
        "roof_stormwater_pv_lab.html", "fire_egress_lab.html", "structural_screening_lab.html",
        "sanitary_plumbing_lab.html", "sheet_nesting_lab.html", "quantity_takeoff_lab.html",
        "wetworks_lab.html", "facade_stair_lab.html", "cctv_poe_lab.html", "entrance_gate_lab.html",
        "wet_area_lab.html", "wardrobe_lab.html", "ceiling_cove_lab.html", "shop_sheet.html",
    ):
        assert f"v{__version__}" in (viewer.parent / filename).read_text(encoding="utf-8")
    assert 'rel="preload" as="fetch" href="media/demo01_baked_gi.glb"' in viewer.read_text(encoding="utf-8")
    assert "swatch-to-pbr" in cli.build_parser().format_help()


def test_cli_prompt_mep_cad_bq_vr_export_and_lint_plan(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # 1. prompt
    assert cli.main(["prompt", "--room", "living", "--style", "milanese-quiet-luxury", "--stage2-occupants", "--format", "json"]) == 0
    out_prompt = json.loads(capsys.readouterr().out)
    assert out_prompt["style"] == "milanese-quiet-luxury"
    assert out_prompt["stage2_occupants"] is True

    # 2. mep
    mep_json = tmp_path / "mep.json"
    assert cli.main(["mep", "--plan", "demo01", "--out-json", str(mep_json)]) == 0
    out_mep = json.loads(capsys.readouterr().out)
    assert out_mep["gate_g16"]["passed"] is True
    assert mep_json.is_file()

    # 3. cad-bq
    dxf_p = tmp_path / "out.dxf"
    svg_p = tmp_path / "out.svg"
    md_p = tmp_path / "bq.md"
    html_p = tmp_path / "bq.html"
    assert (
        cli.main(
            [
                "cad-bq",
                "--plan",
                "demo02",
                "--out-dxf",
                str(dxf_p),
                "--out-svg",
                str(svg_p),
                "--out-bq-md",
                str(md_p),
                "--out-bq-html",
                str(html_p),
            ]
        )
        == 0
    )
    out_cad = json.loads(capsys.readouterr().out)
    assert set(out_cad) == {"project_id", "total_floor_area_m2", "bq_items", "exported", "gate_g16_g17"}
    assert out_cad["bq_items"] >= 10
    assert out_cad["gate_g16_g17"]["passed"] is True
    assert dxf_p.is_file() and svg_p.is_file() and md_p.is_file() and html_p.is_file()

    # 4. vr-export (sibling glb-url mode + embedded single-file mode)
    vr_p = tmp_path / "tour.html"
    assert cli.main(["vr-export", "--plan", "demo01", "--glb-url", "media/demo01_baked_gi.glb", "--out-html", str(vr_p)]) == 0
    out_vr = json.loads(capsys.readouterr().out)
    assert set(out_vr) == {"project_id", "exported_html", "size_bytes", "glb_url", "embedded_glb", "mep_runs", "bq_items"}
    assert out_vr["bq_items"] >= 10
    assert out_vr["size_bytes"] > 20_000 and vr_p.is_file()
    assert out_vr["glb_url"] == "media/demo01_baked_gi.glb"
    assert out_vr["embedded_glb"] is False
    assert '"glb_url":"media/demo01_baked_gi.glb"' in vr_p.read_text(encoding="utf-8")

    glb_ok = _make_minimal_valid_glb(tmp_path / "mini.glb")
    vr_emb = tmp_path / "tour_offline.html"
    assert cli.main(["vr-export", "--plan", "demo01", "--glb", str(glb_ok), "--embed-glb", "--out-html", str(vr_emb)]) == 0
    out_emb = json.loads(capsys.readouterr().out)
    assert out_emb["embedded_glb"] is True
    assert '"embedded_glb_b64":"Z2xUR' in vr_emb.read_text(encoding="utf-8")

    # 5. lint-plan pass & fail exit codes
    assert cli.main(["lint-plan", "demo01"]) == 0
    _ = capsys.readouterr()

    bad_plan = build_demo_milan_suite_plan()
    bad_plan.calibrations.append(CalibrationRef(label="Broken Scale", declared_m=5.0, measured_m=5.4))
    bad_json = tmp_path / "bad_plan.json"
    bad_plan.save_json(bad_json)
    assert cli.main(["lint-plan", str(bad_json)]) == 1
    out_bad = json.loads(capsys.readouterr().out)
    assert out_bad["passed"] is False
    assert out_bad["violation_count"] >= 1


def test_bake_vr_glb_classification_decimation_and_tonemap() -> None:
    import numpy as np
    from archlux import bake_vr_glb as bv

    assert bv.classify_object("Wall_N") == "Arch_Walls"
    assert bv.classify_object("Ceiling_Main") == "Arch_Ceiling"
    assert bv.classify_object("Floor") == "Arch_Floor_Joinery"
    assert bv.classify_object("Curtain_Sheer_N") == "Curtain_Sheer"
    assert bv.classify_object("Glass_Window") == "Arch_Glass"
    assert bv.classify_object("Bed_Linen") == "Hero_Bed_Textiles"
    assert bv.classify_object("Ficus_Plant_Leaves_Realized") == "Hero_Furniture_Decor"

    # Architecture stays untouched; FloorLamp MUST still be decimated (never matched by "floor"!)
    assert bv.target_tris_for_object("Floor", 12) is None
    assert bv.target_tris_for_object("Ficus_Plant_Leaves_Realized", 7868) is None
    assert bv.target_tris_for_object("FloorLamp_Lamp Shade", 91_360) == 2_400
    assert bv.target_tris_for_object("Bed_Linen", 597_407) == 28_000

    # Global EV + ACES shadow-detail lift preserves dark walnut & avoids clipping
    arr_mid = np.full((32, 32, 3), 0.18, dtype=np.float32)
    arr_dark = np.full((32, 32, 3), 0.02, dtype=np.float32)
    ev = bv._compute_global_ev([arr_mid], target_median=0.22)
    assert -1.0 < ev < 1.0
    u8_mid = bv._tonemap_linear_atlas_to_srgb_u8(arr_mid, exposure_ev=ev)
    u8_dark = bv._tonemap_linear_atlas_to_srgb_u8(arr_dark, exposure_ev=ev)
    assert u8_mid.dtype == np.uint8 and 100 <= int(u8_mid.mean()) <= 200
    assert int(u8_dark.mean()) >= 30  # dark walnut never crushed to dead RGB(0,0,0)!

