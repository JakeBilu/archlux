"""Deterministic tests for ArchLux v0.7.0:
  1. archlux.optics (pre-exposure scene-linear camera optics & CMOS sensor pipeline)
  2. archlux.craft_weathering (UV-free 3D world-space shader node builders)
  3. archlux.clay_contract (pre-render clay silhouette & physical contact contracts)
  4. archlux.forest_lawn (tropical residential turf presets & edge_inward_lean)
  5. G22_OPTICAL_SENSOR_REALISM lint gate & CLI subcommands
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from archlux import __version__, cli
from archlux.clay_contract import ClayContractThresholds, audit_clay_contracts
from archlux.forest_lawn import (
    DEFAULT_TURF_PRESET,
    TURF_PRESETS,
    compute_edge_inward_lean,
    estimate_soil_occlusion,
    get_turf_preset,
    validate_edge_clipping_clearance,
)
from archlux.lint_gate import ArchLuxGateError, lint_optical_sensor_realism
from archlux.optics import (
    OpticsConfig,
    apply_cmos_sensor_noise,
    apply_dual_bloom_and_veiling_glare,
    apply_highlight_desat_and_tonemap,
    apply_lens_mtf_ca_vignette,
    finish_linear_frame,
    quantize_with_tpdf_dither,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
BLENDER_BIN = shutil.which("blender")


def _run_blender_python(py_code: str, timeout: int = 180) -> dict:
    """Run deterministic headless Blender geometry/shader-node assertions (zero Cycles render)."""
    assert BLENDER_BIN is not None, "Headless Blender binary is required for bpy tests"
    wrapped = (
        f"import json, sys; sys.path.insert(0, {str(REPO_ROOT)!r});\n"
        + py_code
        + "\nprint('__V070_JSON__' + json.dumps(RESULT))\n"
    )
    proc = subprocess.run(
        [BLENDER_BIN, "-b", "--factory-startup", "-t", "2", "--python-expr", wrapped],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    assert proc.returncode == 0, f"Blender subprocess failed:\nSTDOUT:\n{proc.stdout[-800:]}\nSTDERR:\n{proc.stderr[-800:]}"
    marker = "__V070_JSON__"
    for line in proc.stdout.splitlines():
        if marker in line:
            return json.loads(line.split(marker, 1)[1].strip())
    raise AssertionError(f"Missing JSON payload in Blender stdout:\n{proc.stdout[-800:]}")


@pytest.fixture(scope="module")
def blender_v070_bundle() -> dict:
    """Single headless Blender 5.2+ session verifying craft_weathering, clay_contract & forest_lawn."""
    if BLENDER_BIN is None:
        pytest.skip("Headless Blender not installed")
    code = """
import bpy
from archlux.craft_weathering import (
    apply_panel_variation,
    apply_gravity_grime,
    apply_damp_porosity,
    apply_ceramic_glaze_undulation,
    inspect_weathering_nodes,
)
from archlux.clay_contract import apply_clay_override, audit_clay_contracts
from archlux.forest_lawn import create_tropical_lawn

# --- A. Craft Weathering (UV-free 3D world/object space) ---
m_wood = bpy.data.materials.new("Joinery_Oak")
m_wood.use_nodes = True
bsdf_w = m_wood.node_tree.nodes["Principled BSDF"]
tex_w = m_wood.node_tree.nodes.new("ShaderNodeTexNoise")
m_wood.node_tree.links.new(tex_w.outputs["Color"], bsdf_w.inputs["Base Color"])
m_wood.node_tree.links.new(tex_w.outputs["Fac"], bsdf_w.inputs["Roughness"])
r_panel = apply_panel_variation(m_wood, hue_jitter=0.015, roughness_jitter=0.05)
ins_wood = inspect_weathering_nodes(m_wood)

m_ext = bpy.data.materials.new("Exterior_Plinth")
m_ext.use_nodes = True
r_grime = apply_gravity_grime(m_ext, strength=0.22, streaks=True)
r_damp = apply_damp_porosity(m_ext, wetness=0.30)
ins_ext = inspect_weathering_nodes(m_ext)

m_tile = bpy.data.materials.new("Glazed_Tile")
m_tile.use_nodes = True
r_glaze = apply_ceramic_glaze_undulation(m_tile, scale=20.0, bump_mm=0.18)
ins_tile = inspect_weathering_nodes(m_tile)
bsdf_t = m_tile.node_tree.nodes["Principled BSDF"]

craft_res = {
    "r_panel": r_panel,
    "ins_wood": ins_wood,
    "wood_base_linked": bsdf_w.inputs["Base Color"].is_linked,
    "wood_rough_linked": bsdf_w.inputs["Roughness"].is_linked,
    "r_grime": r_grime,
    "r_damp": r_damp,
    "ins_ext": ins_ext,
    "r_glaze": r_glaze,
    "ins_tile": ins_tile,
    "tile_coat_weight": float(bsdf_t.inputs["Coat Weight"].default_value),
    "tile_target_linked": bsdf_t.inputs[r_glaze["target_socket"]].is_linked,
}

# --- B. Clay Contract Audit + Matte 0.55 Override Auto-Restore ---
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

def add_box(name, x0, x1, y0, y1, z0, z1):
    mesh = bpy.data.meshes.new(name + "_M")
    verts = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    faces = [(0,1,2,3),(4,5,6,7),(0,1,5,4),(2,3,7,6),(1,2,6,5),(3,0,4,7)]
    mesh.from_pydata(verts, [], faces)
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj

flr = add_box("Floor_Slab", 0, 5, 0, 5, -0.1, 0.0)
ceil = add_box("Ceiling_Slab", 0, 5, 0, 5, 3.0, 3.1)
wall = add_box("Perimeter_Wall_N", 0, 5, 4.85, 5.0, 0.0, 3.0)
pot = add_box("Planter_Float", 2.0, 2.4, 2.0, 2.4, 0.015, 0.50)

orig_mat = bpy.data.materials.new("Original_Stone")
flr.data.materials.append(orig_mat)
rep = audit_clay_contracts(scene)

with apply_clay_override(scene) as handle:
    vl_mat = scene.view_layers[0].material_override
    bsdf = next(n for n in vl_mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    active_albedo = list(bsdf.inputs["Base Color"].default_value[:3])
    active_name = vl_mat.name

clay_res = {
    "audit_passed": rep.passed,
    "violation_codes": [v.code for v in rep.violations],
    "active_albedo": [round(c, 3) for c in active_albedo],
    "restored_is_none": scene.view_layers[0].material_override is None,
    "clay_still_exists": active_name in bpy.data.materials,
    "flr_orig_mat_intact": flr.data.materials[0].name == "Original_Stone",
}

# --- C. Forest Lawn Geometry Nodes Builder (carpet_grass + cow_grass) ---
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

def add_plane(name, x0, x1, y0, y1, z=0.0):
    mesh = bpy.data.meshes.new(name + "_M")
    mesh.from_pydata([(x0,y0,z),(x1,y0,z),(x1,y1,z),(x0,y1,z)], [], [(0,1,2,3)])
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj

lawn = add_plane("Garden_Lawn", 0.0, 4.0, 0.0, 3.0, 0.0)
step_stone = add_plane("Stepping_Slab_01", 1.2, 1.8, 1.0, 1.6, 0.02)
r_carpet = create_tropical_lawn(lawn, hardscape_objects=[step_stone], edge_inward_lean=True, seed=42)
mod = lawn.modifiers[r_carpet["modifier_name"]]
gn_nodes = [n.name for n in mod.node_group.nodes]
tuft_obj = bpy.data.objects[r_carpet["tuft_object"]]

lawn2 = add_plane("Side_Turf", 5.0, 7.0, 0.0, 2.0, 0.0)
r_cow = create_tropical_lawn(lawn2, preset="cow_grass", edge_inward_lean=False, seed=99)

lawn_res = {
    "carpet": r_carpet,
    "cow": r_cow,
    "has_proximity": "ArchLux_HardscapeProximity" in gn_nodes,
    "has_shorten": "ArchLux_EdgeShorten" in gn_nodes,
    "has_tilt": "ArchLux_EdgeInwardTilt" in gn_nodes,
    "tuft_verts": len(tuft_obj.data.vertices),
    "tuft_faces": len(tuft_obj.data.polygons),
    "lawn_has_soil_mat": len(lawn.data.materials) >= 1,
}

RESULT = {"craft": craft_res, "clay": clay_res, "lawn": lawn_res}
"""
    return _run_blender_python(code)


def _make_synthetic_linear_interior(h: int = 160, w: int = 240) -> np.ndarray:
    """Create a synthetic linear HDR interior with dark timber shadows, plaster wall, and sunlit window."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u = xx / max(w - 1, 1)
    v = yy / max(h - 1, 1)

    # Smooth plaster midtone gradient with dark lower joinery band (0.015..0.04 linear)
    base = np.zeros((h, w, 3), dtype=np.float32)
    base[..., 0] = 0.03 + 0.22 * (1.0 - v) + 0.04 * u
    base[..., 1] = 0.028 + 0.21 * (1.0 - v) + 0.03 * u
    base[..., 2] = 0.024 + 0.19 * (1.0 - v) + 0.02 * u

    # Dark walnut joinery block in lower-left quadrant
    base[int(h * 0.58) :, : int(w * 0.45), 0] = 0.024
    base[int(h * 0.58) :, : int(w * 0.45), 1] = 0.016
    base[int(h * 0.58) :, : int(w * 0.45), 2] = 0.011

    # Bright linear HDR window portal in upper-right quadrant (radiance ~ 8.0 linear)
    base[int(h * 0.15) : int(h * 0.55), int(w * 0.65) : int(w * 0.88), :] = np.array([7.5, 7.8, 8.2], dtype=np.float32)

    # Warm saturated accent lamp strip (high linear radiance -> tests asymptotic desaturation)
    base[int(h * 0.10) : int(h * 0.14), int(w * 0.20) : int(w * 0.50), :] = np.array([6.0, 2.2, 0.4], dtype=np.float32)
    return base


# ===========================================================================
# 1. Pre-Exposure Camera Optics & CMOS Sensor Pipeline (archlux.optics)
# ===========================================================================


def test_optics_dual_bloom_and_veil_lifts_adjacent_wall_without_clipping() -> None:
    h, w = 128, 192
    lin = np.full((h, w, 3), 0.05, dtype=np.float32)
    lin[32:96, 120:168, :] = 10.0  # Bright linear window portal

    out, tele = apply_dual_bloom_and_veiling_glare(lin)
    assert out.dtype == np.float32
    assert np.isfinite(out).all()
    assert float(out.min()) >= 0.0

    # Wall pixels adjacent to window portal (x=108..116) must lift gently above 0.05
    adj_before = float(np.mean(lin[48:80, 106:116]))
    adj_after = float(np.mean(out[48:80, 106:116]))
    assert adj_after > adj_before + 0.02
    # Far corner lifts subtly via wide veiling glare but stays well below adjacent bloom
    far_after = float(np.mean(out[10:25, 10:25]))
    assert adj_after > far_after > adj_before
    # Energy conservation ratio stays near 1.0 (not exploding radiance)
    assert 0.85 <= tele["energy_ratio"] <= 1.15


def test_optics_mtf_ca_and_cos4_vignette_physical_radial_behavior() -> None:
    h, w = 128, 128
    # Sharp high-frequency checkerboard in center and corner to verify MTF roll-off
    yy, xx = np.mgrid[0:h, 0:w]
    checker = (((yy // 2) + (xx // 2)) % 2).astype(np.float32) * 0.6 + 0.2
    lin = np.stack([checker, checker, checker], axis=-1)

    out, tele = apply_lens_mtf_ca_vignette(
        lin,
        mtf_corner_sigma_px=1.2,
        mtf_corner_strength=0.60,
        lateral_ca_corner_px=0.85,
        vignette_half_fov_deg=26.0,
        vignette_strength=0.80,
    )

    # Center stays tack-sharp & un-vignetted (~1.0); corner softens & falls off via cos^4(theta)
    assert tele["center_vignette_gain"] > 0.995
    assert 0.60 < tele["corner_vignette_gain"] < 0.94

    # High-frequency contrast at optical center remains higher than extreme corner
    c_patch = out[54:74, 54:74, 1]
    k_patch = out[4:24, 4:24, 1]
    c_grad = float(np.mean(np.abs(np.diff(c_patch, axis=1))))
    k_grad = float(np.mean(np.abs(np.diff(k_patch, axis=1))))
    assert c_grad > k_grad * 1.25

    # Cubic lateral CA produces R-B dispersion at corner edges while center R-B stays ~0
    center_rb = float(np.mean(np.abs(out[58:70, 58:70, 0] - out[58:70, 58:70, 2])))
    corner_rb = float(np.mean(np.abs(out[4:24, 4:24, 0] - out[4:24, 4:24, 2])))
    assert corner_rb > center_rb + 0.005


def test_optics_cmos_shot_noise_scales_with_sqrt_luminance_and_is_deterministic() -> None:
    h, w = 120, 160
    lin = np.zeros((h, w, 3), dtype=np.float32)
    lin[:, :80, :] = 0.02  # Dark shadow half
    lin[:, 80:, :] = 0.80  # Bright sunlit half

    out_a, tele_a = apply_cmos_sensor_noise(lin, seed=123)
    out_b, _ = apply_cmos_sensor_noise(lin, seed=123)
    out_c, _ = apply_cmos_sensor_noise(lin, seed=456)

    assert np.array_equal(out_a, out_b)
    assert not np.array_equal(out_a, out_c)
    assert tele_a["linear_noise_std_bright"] > tele_a["linear_noise_std_dark"] * 2.5
    assert tele_a["linear_noise_std_dark"] > 0.0005


def test_optics_highlight_desaturation_and_tpdf_dither() -> None:
    # Bright saturated orange highlight (12.0, 2.5, 0.2) should desaturate cleanly without clipping 255
    lin = np.zeros((32, 64, 3), dtype=np.float32)
    lin[:, :32, :] = np.array([0.8, 0.25, 0.05], dtype=np.float32)
    lin[:, 32:, :] = np.array([12.0, 2.5, 0.2], dtype=np.float32)

    tm = apply_highlight_desat_and_tonemap(lin, tonemap="agx_safe")
    sat_mid = float(np.max(tm[:, :32]) - np.min(tm[:, :32])) / max(float(np.max(tm[:, :32])), 1e-5)
    sat_hi = float(np.max(tm[:, 32:]) - np.min(tm[:, 32:])) / max(float(np.max(tm[:, 32:])), 1e-5)
    assert sat_hi < sat_mid
    assert float(np.max(tm)) < 0.996

    # TPDF dither on constant fractional value breaks hard banding while remaining unbiased
    const = np.full((64, 64, 3), 40.5 / 255.0, dtype=np.float32)
    _, q_nodith = quantize_with_tpdf_dither(const, bit_depth=8, enable_dither=False, seed=7)
    _, q_dith = quantize_with_tpdf_dither(const, bit_depth=8, enable_dither=True, seed=7)
    _, q_u16 = quantize_with_tpdf_dither(const, bit_depth=16, enable_dither=True, seed=7)
    assert len(np.unique(q_nodith)) == 1
    assert len(np.unique(q_dith)) >= 2
    assert abs(float(np.mean(q_dith)) - 40.5) < 0.15
    assert q_u16.dtype == np.uint16


def test_finish_linear_frame_full_pipeline_and_g22_pass_and_cli(tmp_path: Path) -> None:
    lin = _make_synthetic_linear_interior()
    res = finish_linear_frame(lin, preset="architectural_fullframe", seed=42)

    assert res.srgb_float.shape == lin.shape
    assert res.srgb_u8.dtype == np.uint8
    assert res.receipt["pre_exposure_linear"] is True
    assert len(res.receipt["stages_applied"]) == 5
    assert res.receipt["clipped_white_pct"] <= 0.80

    # Gate G22 passes cleanly on OpticalFinishResult
    rep = lint_optical_sensor_realism(res, strict=True)
    assert rep.passed
    assert rep.checks_run == ["G22_OPTICAL_SENSOR_REALISM"]

    # CLI `archlux optics` + `archlux lint-optics` round-trip
    in_npy = tmp_path / "linear_scene.npy"
    out_png = tmp_path / "finished.png"
    out_rcpt = tmp_path / "receipt.json"
    np.save(str(in_npy), lin)

    rc_opt = cli.main(
        [
            "optics",
            "--input",
            str(in_npy),
            "--out",
            str(out_png),
            "--preset",
            "architectural_fullframe",
            "--seed",
            "42",
            "--receipt",
            str(out_rcpt),
        ]
    )
    assert rc_opt == 0
    assert out_png.is_file() and out_rcpt.is_file()

    rc_lint = cli.main(["lint-optics", str(out_png), "--receipt", str(out_rcpt)])
    assert rc_lint == 0


def test_g22_blocks_posterized_plastic_shadows_blown_white_and_bad_receipt() -> None:
    # 1. Sterile zero-variance posterized plastic shadow gradient (no sensor breath / dither)
    plastic = np.full((128, 128, 3), 0.10, dtype=np.float32)
    plastic[:32, :, :] = 0.55
    rep_plastic = lint_optical_sensor_realism(plastic, strict=False)
    assert not rep_plastic.passed
    assert any(v.code == "G22_OPTICAL_SENSOR_REALISM" and "ShadowRealism" in v.target for v in rep_plastic.violations)

    # 2. Blown unrolled [255, 255, 255] window block (> 0.8%)
    rng = np.random.default_rng(1)
    blown = np.clip(0.15 + rng.normal(0.0, 0.015, (128, 128, 3)), 0.0, 1.0).astype(np.float32)
    blown[10:40, 10:40, :] = 1.0  # ~5.5% clipped [255, 255, 255]
    with pytest.raises(ArchLuxGateError):
        lint_optical_sensor_realism(blown, strict=True)

    # 3. Incomplete optical receipt (missing stages or non-linear flag)
    lin = _make_synthetic_linear_interior()
    res = finish_linear_frame(lin, preset="architectural_fullframe", seed=42)
    bad_rcpt = {"pre_exposure_linear": False, "stages_applied": ["dual_bloom_veil"]}
    rep_bad = lint_optical_sensor_realism(res.srgb_u8, optics_receipt=bad_rcpt, strict=False)
    assert not rep_bad.passed
    assert any("OpticsReceipt" in v.target for v in rep_bad.violations)


# ===========================================================================
# 2. UV-Free 3D World-Space Craft Weathering (archlux.craft_weathering)
# ===========================================================================


def test_craft_weathering_all_four_uv_free_builders_in_blender(blender_v070_bundle: dict) -> None:
    res = blender_v070_bundle["craft"]
    assert res["ins_wood"]["uv_free"] is True
    assert "panel_variation" in res["ins_wood"]["effects"]
    assert res["wood_base_linked"] is True and res["wood_rough_linked"] is True

    assert res["ins_ext"]["uv_free"] is True
    assert set(res["ins_ext"]["effects"]) >= {"gravity_grime", "damp_porosity"}
    assert 0.35 <= res["r_damp"]["porosity_darkening"] <= 0.45
    assert 0.08 <= res["r_damp"]["wet_roughness"] <= 0.15

    assert res["ins_tile"]["uv_free"] is True
    assert "ceramic_glaze_undulation" in res["ins_tile"]["effects"]
    assert res["tile_coat_weight"] >= 0.5
    assert res["tile_target_linked"] is True
    assert abs(res["r_glaze"]["bump_distance_m"] - 0.00018) < 1e-7


# ===========================================================================
# 3. Pre-Render Clay Silhouette & Physical Contact Contracts (archlux.clay_contract)
# ===========================================================================


def _clean_clay_metrics() -> dict:
    return {
        "scene_name": "Clean_Suite",
        "objects": [
            {"name": "Floor_Slab", "category": "floor", "min_xyz": [0.0, 0.0, -0.15], "max_xyz": [6.0, 5.0, 0.0]},
            {"name": "Ceiling_Slab", "category": "ceiling", "min_xyz": [0.0, 0.0, 3.00], "max_xyz": [6.0, 5.0, 3.15]},
            {"name": "Perimeter_Wall_North", "category": "wall", "is_perimeter": True, "min_xyz": [0.0, 4.85, 0.0], "max_xyz": [6.0, 5.0, 3.00]},
            {"name": "Sofa_Main", "category": "furniture", "min_xyz": [1.0, 1.0, 0.001], "max_xyz": [3.2, 2.0, 0.85]},
            {"name": "Wall_Mount_Planter", "category": "planter", "wall_mounted": True, "min_xyz": [0.05, 2.0, 1.40], "max_xyz": [0.35, 2.4, 1.75]},
            {"name": "Kitchen_Cabinet_A", "category": "joinery", "min_xyz": [3.5, 0.0, 0.0], "max_xyz": [4.5, 0.6, 0.90]},
            {"name": "Kitchen_Cabinet_B", "category": "joinery", "min_xyz": [4.5, 0.0, 0.0], "max_xyz": [5.5, 0.6, 0.90]},
            {"name": "Exterior_Downpipe_01", "category": "downpipe", "min_xyz": [6.05, 0.1, 0.002], "max_xyz": [6.15, 0.2, 3.00]},
        ],
    }


def test_clay_contract_audits_all_four_physical_defects_and_buffer() -> None:
    clean = _clean_clay_metrics()
    # Provide a valid clay silhouette buffer with healthy tonal range
    grad = np.linspace(0.18, 0.72, 64, dtype=np.float32)[None, :]
    clay_img = np.repeat(np.repeat(grad, 64, axis=0)[..., None], 3, axis=-1)
    rep_ok = audit_clay_contracts(clean, clay_buffer=clay_img)
    assert rep_ok.passed, f"Unexpected clay violations: {rep_ok.violations}"

    # Inject all 4 physical contract defects
    broken = _clean_clay_metrics()
    broken["objects"].extend(
        [
            # 1. Floating planter 12mm above floor without wall-mount tag
            {"name": "Terracotta_Planter_Float", "category": "planter", "min_xyz": [2.0, 3.0, 0.012], "max_xyz": [2.4, 3.4, 0.55]},
            # 2. Joinery interpenetrating Kitchen_Cabinet_A by 40mm in X
            {"name": "Kitchen_Island_Clash", "category": "joinery", "min_xyz": [4.46, 0.05, 0.0], "max_xyz": [5.0, 0.55, 0.88]},
            # 3. Perimeter wall stops 25mm short of ceiling slab (daylight leak!)
            {"name": "Perimeter_Wall_South", "category": "wall", "is_perimeter": True, "min_xyz": [0.0, 0.0, 0.0], "max_xyz": [6.0, 0.15, 2.975]},
            # 4. Exterior downpipe floating 80mm above ground
            {"name": "Exterior_Downpipe_Float", "category": "downpipe", "min_xyz": [6.05, 4.5, 0.080], "max_xyz": [6.15, 4.6, 3.00]},
        ]
    )
    rep_fail = audit_clay_contracts(broken)
    assert not rep_fail.passed
    codes = {v.code for v in rep_fail.violations}
    assert codes == {
        "CLAY_FLOATING_OBJECT",
        "CLAY_JOINERY_INTERPENETRATION",
        "CLAY_PERIMETER_DAYLIGHT_LEAK",
        "CLAY_UNGROUNDED_DOWNPIPE",
    }


def test_clay_override_055_and_live_scene_audit_with_auto_restore(blender_v070_bundle: dict) -> None:
    res = blender_v070_bundle["clay"]
    assert res["audit_passed"] is False
    assert "CLAY_FLOATING_OBJECT" in res["violation_codes"]
    assert res["active_albedo"] == [0.55, 0.55, 0.55]
    assert res["restored_is_none"] is True
    assert res["clay_still_exists"] is False
    assert res["flr_orig_mat_intact"] is True


# ===========================================================================
# 4. Tropical Residential Turf Scatter (archlux.forest_lawn)
# ===========================================================================


def test_forest_lawn_presets_occlusion_and_edge_inward_lean_zero_clip() -> None:
    assert DEFAULT_TURF_PRESET == "carpet_grass"
    carpet = get_turf_preset("carpet_grass")
    cow = get_turf_preset("cow_grass")

    assert abs(carpet.blade_width_mm - 2.2) < 1e-6
    assert carpet.height_min_mm == 28.0 and carpet.height_max_mm == 38.0
    assert abs(carpet.velvet_base_ratio - 0.86) < 1e-6
    assert abs(carpet.dryness_ratio - 0.14) < 1e-6
    assert estimate_soil_occlusion(carpet) > 0.985

    assert abs(cow.blade_width_mm - 7.5) < 1e-6
    assert cow.height_min_mm == 42.0 and cow.height_max_mm == 58.0
    assert "Axonopus compressus" in cow.botanical_name

    # Edge inward lean math across 0..90 mm band
    at_curb = compute_edge_inward_lean(0.0)
    mid_band = compute_edge_inward_lean(45.0)
    outside = compute_edge_inward_lean(95.0)

    assert at_curb["height_scale"] == pytest.approx(0.80, abs=1e-4)
    assert 18.0 <= at_curb["inward_tilt_deg"] <= 28.0
    assert 0.80 < mid_band["height_scale"] < 1.0
    assert 18.0 <= mid_band["inward_tilt_deg"] <= 28.0
    assert outside["height_scale"] == 1.0 and outside["inward_tilt_deg"] == 0.0

    # Stepping slab obstacle (1.0..1.6 x 1.0..1.6): tufts 15mm away clip without lean, 0 clip with lean!
    hardscape = [(1.0, 1.0, 1.6, 1.6)]
    tufts = [
        (0.985, 1.30),  # 15mm from left edge of stepping stone
        (1.615, 1.30),  # 15mm from right edge
        (1.30, 0.985),  # 15mm from bottom edge
        (0.50, 0.50),   # interior lawn
    ]
    res_no_lean = validate_edge_clipping_clearance(tufts, hardscape, preset="carpet_grass", edge_inward_lean=False)
    res_lean = validate_edge_clipping_clearance(tufts, hardscape, preset="carpet_grass", edge_inward_lean=True)
    assert res_no_lean["clipped_tufts"] == 3
    assert res_lean["clipped_tufts"] == 0
    assert res_lean["zero_clip_passed"] is True
    assert res_lean["edge_tufts_adjusted"] == 3


def test_forest_lawn_geometry_nodes_builder_in_blender(blender_v070_bundle: dict) -> None:
    res = blender_v070_bundle["lawn"]
    assert res["carpet"]["preset"] == "carpet_grass"
    assert res["carpet"]["hardscape_linked"] is True
    assert res["carpet"]["estimated_soil_occlusion"] > 0.985
    assert res["has_proximity"] is True
    assert res["has_shorten"] is True
    assert res["has_tilt"] is True
    assert res["tuft_verts"] > 100 and res["tuft_faces"] > 40
    assert res["lawn_has_soil_mat"] is True
    assert res["cow"]["preset"] == "cow_grass"
    assert res["cow"]["blade_width_mm"] == 7.5


def test_version_is_082() -> None:
    assert __version__ == "0.8.2"
