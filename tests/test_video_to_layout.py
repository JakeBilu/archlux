"""Deterministic CPU unit & integration tests for ArchLux `archlux.video_to_layout`."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from archlux import cli
from archlux.video_to_layout import (
    L4_24GB_PRESET,
    OFFICIAL_AHA3D_LICENSE,
    OFFICIAL_AHA3D_REPO,
    OFFICIAL_SPATIALLM_HF_LLAMA_1_0,
    OFFICIAL_SPATIALLM_HF_LLAMA_1_1,
    OFFICIAL_SPATIALLM_HF_QWEN_1_1,
    OFFICIAL_VGGT_HF_COMMERCIAL,
    OFFICIAL_VGGT_HF_RESEARCH,
    CameraFrameSpec,
    DetectedOpening,
    DetectedWall,
    LaserAnchor,
    LaserScaleSolver,
    LayoutTopology,
    ReprojectionAlignmentVerifier,
    compute_frame_parallax_score,
    compute_laplacian_variance,
    export_layout_to_dxf,
    extract_manhattan_ransac_layout,
    extract_sharp_keyframes,
    extract_topology_3d_edges,
    load_point_cloud_ply,
    parse_spatiallm_script,
    pre_scale_point_cloud_for_spatiallm,
    project_3d_segment_to_camera,
    render_analytical_shell_buffers,
    render_pointcloud_layout_overlay,
    save_point_cloud_ply,
    select_sharp_parallax_keyframes,
)


def _build_synthetic_room_point_cloud(
    *,
    width_m: float = 4.88,
    depth_m: float = 3.66,
    height_m: float = 2.80,
    yaw_deg: float = 16.5,
    monocular_scale: float = 0.275,
    noise_sigma_m: float = 0.006,
    seed: int = 2026,
) -> np.ndarray:
    """
    Generate a clean-room synthetic 3D indoor point cloud (with floor, ceiling,
    4 walls, 1 south-wall door void, and 1 east-wall window void) rotated by
    `yaw_deg` and shrunk by `monocular_scale` to mimic raw VGGT output.
    """
    rng = np.random.default_rng(seed)
    pts_list: list[np.ndarray] = []

    def _sample_wall(
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        n_pts: int,
        void_box: tuple[float, float, float, float] | None = None,
    ) -> np.ndarray:
        u = rng.uniform(0.0, 1.0, size=n_pts)
        z = rng.uniform(0.0, height_m, size=n_pts)
        length = math.hypot(x1 - x0, y1 - y0)
        dist_u = u * length
        if void_box is not None:
            u_lo, u_hi, z_lo, z_hi = void_box
            keep = ~((dist_u >= u_lo) & (dist_u <= u_hi) & (z >= z_lo) & (z <= z_hi))
            u, z = u[keep], z[keep]
        xs = x0 + u * (x1 - x0) + rng.normal(0.0, noise_sigma_m, size=len(u))
        ys = y0 + u * (y1 - y0) + rng.normal(0.0, noise_sigma_m, size=len(u))
        zs = z + rng.normal(0.0, noise_sigma_m, size=len(u))
        return np.column_stack([xs, ys, zs])

    # South wall (y=0, length=4.88m) with a 0.96m wide x 2.10m tall door at u=[1.40, 2.36]
    pts_list.append(_sample_wall(0.0, 0.0, width_m, 0.0, 4500, void_box=(1.40, 2.36, 0.0, 2.10)))
    # North wall (y=depth_m, solid)
    pts_list.append(_sample_wall(0.0, depth_m, width_m, depth_m, 4200))
    # West wall (x=0, solid)
    pts_list.append(_sample_wall(0.0, 0.0, 0.0, depth_m, 3600))
    # East wall (x=width_m, length=3.66m) with a 1.32m wide window at u=[1.15, 2.47], z=[0.92, 2.08]
    pts_list.append(_sample_wall(width_m, 0.0, width_m, depth_m, 4200, void_box=(1.15, 2.47, 0.92, 2.08)))

    # Sparse floor & ceiling points
    fx = rng.uniform(0.0, width_m, size=1200)
    fy = rng.uniform(0.0, depth_m, size=1200)
    pts_list.append(np.column_stack([fx, fy, rng.normal(0.0, noise_sigma_m, size=1200)]))
    pts_list.append(np.column_stack([fx, fy, rng.normal(height_m, noise_sigma_m, size=1200)]))

    pts = np.vstack(pts_list)

    # Rotate in XY by yaw_deg and apply unknown monocular scale
    rad = math.radians(yaw_deg)
    c, s = math.cos(rad), math.sin(rad)
    rot = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    return ((pts @ rot.T) * monocular_scale).astype(np.float32)


def test_official_model_identifiers_and_l4_24gb_preset() -> None:
    assert OFFICIAL_VGGT_HF_COMMERCIAL == "facebook/VGGT-1B-Commercial"
    assert OFFICIAL_VGGT_HF_RESEARCH == "facebook/VGGT-1B"
    assert OFFICIAL_SPATIALLM_HF_QWEN_1_1 == "manycore-research/SpatialLM1.1-Qwen-0.5B"
    assert OFFICIAL_SPATIALLM_HF_LLAMA_1_1 == "manycore-research/SpatialLM1.1-Llama-1B"
    assert OFFICIAL_SPATIALLM_HF_LLAMA_1_0 == "manycore-research/SpatialLM-Llama-1B"
    assert L4_24GB_PRESET.amp_dtype == "bfloat16"
    assert 20 <= L4_24GB_PRESET.max_keyframes_single_pass <= 48
    assert L4_24GB_PRESET.sequential_vram_offload is True


def test_anti_drift_laplacian_blur_and_parallax_keyframe_selector(tmp_path: Path) -> None:
    frames: list[np.ndarray] = []
    blurred_indices: set[int] = set()

    # Synthesize 18 walkthrough frames across a white-wall corner with vertical architectural seams
    for idx in range(18):
        img = Image.new("RGB", (192, 144), color=(236, 235, 232))
        dr = ImageDraw.Draw(img)
        # Camera pans horizontally for frames 0..5, dwells stationary on 6..10, pans again on 11..17
        pan = idx * 14 if idx <= 5 else (5 * 14 if idx <= 10 else (5 + idx - 10) * 14)
        for seam in (30, 95, 165, 240, 310):
            x = seam - (pan // 2)
            dr.line([(x, 12), (x, 132)], fill=(70, 68, 65), width=2)
        dr.rectangle([40 - pan // 3, 40, 82 - pan // 3, 118], outline=(55, 52, 48), width=2)

        # Inject severe motion blur on every 3rd moving frame
        if idx in {2, 4, 13, 15}:
            img = img.filter(ImageFilter.GaussianBlur(radius=4.5))
            blurred_indices.add(idx)

        frames.append(np.asarray(img, dtype=np.uint8))

    assert compute_laplacian_variance(frames[0]) > 8.0 * compute_laplacian_variance(frames[2])
    assert compute_frame_parallax_score(frames[6], frames[8]) < 0.01
    assert compute_frame_parallax_score(frames[0], frames[3]) > 0.08

    picked = select_sharp_parallax_keyframes(
        frames,
        max_keyframes=8,
        min_laplacian_var=50.0,
        min_parallax_score=0.05,
        sharpness_window=2,
    )
    picked_idx = [p[0] for p in picked]
    assert len(picked_idx) >= 3
    # Zero motion-blurred frames admitted
    assert blurred_indices.isdisjoint(picked_idx)
    # Stationary white-wall dwell frames (6..10) collapsed to at most 1 keyframe
    assert sum(1 for i in picked_idx if 6 <= i <= 10) <= 1

    # Also test directory-based extraction end-to-end
    in_dir = tmp_path / "raw_frames"
    in_dir.mkdir()
    for i, fr in enumerate(frames):
        Image.fromarray(fr).save(in_dir / f"f_{i:03d}.png")
    cands = extract_sharp_keyframes(in_dir, tmp_path / "kf_out", max_keyframes=6, min_laplacian_var=50.0)
    assert 3 <= len(cands) <= 6
    assert all(Path(c.saved_path).is_file() for c in cands)


def test_spatiallm_script_parser_continuous_and_discretized_roundtrip() -> None:
    sample_script = """
    wall_0=Wall(0.0,0.0,0.0,1.22,0.0,0.0,0.85,0.045)
    wall_1=Wall(1.22,0.0,0.0,1.22,0.915,0.0,0.85,0.045)
    wall_2=Wall(1.22,0.915,0.0,0.0,0.915,0.0,0.85,0.045)
    wall_3=Wall(0.0,0.915,0.0,0.0,0.0,0.0,0.85,0.045)
    door_0=Door(wall_0,0.45,0.0,0.32,0.27,0.64)
    window_0=Window(wall_1,1.22,0.46,0.45,0.38,0.36)
    bbox_0=Bbox(sofa,0.6,0.5,0.15,0.0,0.6,0.25,0.25)
    """
    topo = parse_spatiallm_script(sample_script)
    assert topo.backend == "spatiallm"
    assert len(topo.walls) == 4
    assert len(topo.doors) == 1
    assert len(topo.windows) == 1
    assert topo.doors[0].wall_id == "wall_0"
    assert math.isclose(topo.walls[0].length_m, 1.22, rel_tol=1e-6)
    assert math.isclose(topo.windows[0].width, 0.38, rel_tol=1e-6)

    # Round-trip serialization back to official SceneScript
    re_parsed = parse_spatiallm_script(topo.to_spatiallm_script())
    assert len(re_parsed.walls) == 4
    assert len(re_parsed.doors) == 1
    assert len(re_parsed.windows) == 1

    # Discretized integer bin format (num_bins=1280 over [0, 32m] world & [0, 25.6m] height/width)
    bin_script = "wall_0=Wall(0,0,0,160,0,0,140,8)\ndoor_0=Door(wall_0,80,0,50,45,105)"
    bin_topo = parse_spatiallm_script(bin_script, discretized_num_bins=1280)
    assert math.isclose(bin_topo.walls[0].length_m, 4.0, abs_tol=1e-4)
    assert math.isclose(bin_topo.walls[0].height, 2.8, abs_tol=1e-4)
    assert math.isclose(bin_topo.doors[0].width, 0.9, abs_tol=1e-4)


def test_manhattan_ransac_extractor_and_laser_scale_solver_recovery(tmp_path: Path) -> None:
    true_w_mm = 4880.0
    true_d_mm = 3660.0
    mono_scale = 0.275
    pts = _build_synthetic_room_point_cloud(
        width_m=true_w_mm / 1000.0,
        depth_m=true_d_mm / 1000.0,
        height_m=2.80,
        yaw_deg=16.5,
        monocular_scale=mono_scale,
    )

    # Test PLY round-trip
    ply_p = save_point_cloud_ply(tmp_path / "synthetic_vggt.ply", pts)
    loaded_pts, loaded_cols = load_point_cloud_ply(ply_p)
    assert loaded_pts.shape == pts.shape
    assert loaded_cols.shape == (len(pts), 3)

    # Pre-scale helper for SpatialLM metric expectation
    prescaled, pre_factor = pre_scale_point_cloud_for_spatiallm(loaded_pts, assumed_ceiling_h_m=2.80)
    assert math.isclose(pre_factor, 1.0 / mono_scale, rel_tol=0.03)
    assert 2.70 <= float(np.percentile(prescaled[:, 2], 98.0)) <= 2.90

    # Run zero-weight Manhattan horizontal-slice RANSAC directly on unscaled monocular point cloud!
    raw_topo = extract_manhattan_ransac_layout(loaded_pts)
    assert len(raw_topo.walls) == 4
    assert len(raw_topo.doors) == 1
    assert len(raw_topo.windows) == 1
    assert abs(math.degrees(raw_topo.manhattan_yaw_rad) - 16.5) < 2.0

    # Identify longest walls (4880mm) and shorter walls (3660mm)
    walls_by_len = sorted(raw_topo.walls, key=lambda w: w.length_m, reverse=True)
    long_w0, long_w1 = walls_by_len[0], walls_by_len[1]
    short_w0, short_w1 = walls_by_len[2], walls_by_len[3]

    # Calibrate with LaserScaleSolver using 1 wall length + 1 parallel wall-pair span
    solver = LaserScaleSolver()
    cal_topo, report, cal_pts = solver.calibrate(
        raw_topo,
        anchors=[
            {"wall_id_or_pair": long_w0.id, "measured_mm": true_w_mm, "label": "South_Wall_Laser"},
            {"wall_id_or_pair": [long_w0.id, long_w1.id], "measured_mm": true_d_mm, "span_mode": "centerline"},
            {"wall_id_or_pair": short_w0.id, "measured_mm": true_d_mm},
        ],
        points_xyz=loaded_pts,
    )

    expected_s_star = 1.0 / mono_scale
    assert math.isclose(report.isotropic_scale_s_star, expected_s_star, rel_tol=0.01)
    assert report.pre_mae_mm > 2800.0
    assert report.post_mae_mm < 12.0  # sub-centimeter residual across noisy point cloud!
    assert cal_pts is not None and cal_pts.shape == loaded_pts.shape

    cal_lengths = sorted([w.length_mm for w in cal_topo.walls])
    assert abs(cal_lengths[0] - true_d_mm) < 20.0
    assert abs(cal_lengths[1] - true_d_mm) < 20.0
    assert abs(cal_lengths[2] - true_w_mm) < 20.0
    assert abs(cal_lengths[3] - true_w_mm) < 20.0

    # Door (~960mm) & Window (~1320mm) apertures also land at realistic metric widths
    assert 820.0 <= cal_topo.doors[0].width * 1000.0 <= 1120.0
    assert 1150.0 <= cal_topo.windows[0].width * 1000.0 <= 1500.0


def test_laser_scale_solver_piecewise_axis_and_clear_span_mode() -> None:
    # Simulate an indoor corridor SpatialLM reconstruction with 5% X/Y aspect drift + 0.5x scale
    # True room: 5000 mm (X) x 3200 mm (Y), wall thickness 200 mm (so clear Y span = 3000 mm)
    # Distorted model: X scaled by 0.50 (2.50m), Y scaled by 0.475 (1.52m), thickness 0.10m
    script = "\n".join(
        [
            "wall_0=Wall(0.0,0.0,0.0,2.50,0.0,0.0,1.40,0.10)",
            "wall_1=Wall(2.50,0.0,0.0,2.50,1.52,0.0,1.40,0.10)",
            "wall_2=Wall(2.50,1.52,0.0,0.0,1.52,0.0,1.40,0.10)",
            "wall_3=Wall(0.0,1.52,0.0,0.0,0.0,0.0,1.40,0.10)",
        ]
    )
    topo = parse_spatiallm_script(script)
    anchors = [
        LaserAnchor(wall_id_or_pair="wall_0", measured_mm=5000.0),
        LaserAnchor(wall_id_or_pair=["wall_0", "wall_2"], measured_mm=3000.0, span_mode="clear"),
    ]

    # 1. Pure isotropic solver leaves ~5% corridor drift (~90 mm MAE)
    iso_topo, iso_rep, _ = LaserScaleSolver(allow_piecewise_axis=False).calibrate(topo, anchors)
    assert iso_rep.mode_used == "isotropic"
    assert iso_rep.post_mae_mm > 40.0

    # 2. Piecewise axis solver absorbs both X (2.0x) and Y (~2.105x) drift cleanly!
    pw_topo, pw_rep, _ = LaserScaleSolver(allow_piecewise_axis=True).calibrate(topo, anchors)
    assert pw_rep.mode_used == "piecewise_axis_xy"
    assert math.isclose(pw_topo.walls[0].length_mm, 5000.0, abs_tol=0.05)
    # Clear span between wall_0 and wall_2 after calibration == 3000.0 mm within < 5 mm
    assert pw_rep.post_max_abs_error_mm < 5.0


def test_cli_video_to_layout_dxf_and_overlay_end_to_end(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pts = _build_synthetic_room_point_cloud(
        width_m=4.20,
        depth_m=3.40,
        height_m=2.75,
        yaw_deg=0.0,
        monocular_scale=0.40,
    )
    ply_path = save_point_cloud_ply(tmp_path / "room_scan.ply", pts)
    out_dir = tmp_path / "v2l_deliverables"

    # First run once uncalibrated via Python API or inspect wall_0 to feed laser JSON
    preview = extract_manhattan_ransac_layout(pts)
    x_wall = max(preview.walls, key=lambda w: w.length_m)
    anchors_file = tmp_path / "laser.json"
    anchors_file.write_text(
        json.dumps([{"wall_id_or_pair": x_wall.id, "measured_mm": 4200.0}]),
        encoding="utf-8",
    )

    rc = cli.main(
        [
            "video-to-layout",
            "--point-cloud",
            str(ply_path),
            "--backend",
            "manhattan_ransac",
            "--laser-anchors",
            str(anchors_file),
            "--out-dir",
            str(out_dir),
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["walls"] == 4
    assert payload["doors"] >= 1
    assert payload["windows"] >= 1
    assert payload["calibration"]["post_mae_mm"] < 1e-3  # exact 0.000mm residual on single anchor!

    dxf_path = Path(payload["artifacts"]["dxf"])
    png_path = Path(payload["artifacts"]["overlay_png"])
    topo_path = Path(payload["artifacts"]["layout_json"])
    assert dxf_path.is_file() and png_path.is_file() and topo_path.is_file()

    dxf_text = dxf_path.read_text(encoding="utf-8")
    for token in ("AC1015", "$INSUNITS", "01_SHELL", "05_DIMENSIONS", "LWPOLYLINE", "4200", "ARCHLUX VIDEO-TO-LAYOUT"):
        assert token in dxf_text

    overlay = Image.open(png_path)
    assert overlay.size == (1024, 1024)
    arr = np.asarray(overlay)
    assert float(np.std(arr)) > 15.0  # non-blank point cloud + vector overlay


def _synthesize_pinhole_keyframe_from_truth_topology(
    truth_topo: LayoutTopology,
    eye_xyz: tuple[float, float, float],
    target_xyz: tuple[float, float, float],
    frame_id: str,
    *,
    width: int = 384,
    height: int = 288,
    fov_x_deg: float = 72.0,
) -> CameraFrameSpec:
    """
    Render a synthetic pinhole RGB keyframe + metric Z-depth map for `truth_topo`
    so Stage-C `ReprojectionAlignmentVerifier` can be tested deterministically on CPU.
    """
    cam_geom = CameraFrameSpec.from_look_at(
        frame_id=frame_id,
        eye_xyz=eye_xyz,
        target_xyz=target_xyz,
        width=width,
        height=height,
        fov_x_deg=fov_x_deg,
    )
    depth_buf, id_buf = render_analytical_shell_buffers(truth_topo, cam_geom, cutout_openings=True)
    # Recessed background depth behind open doors / window glass (e.g. +0.95m reveal / exterior)
    solid_depth, _ = render_analytical_shell_buffers(truth_topo, cam_geom, cutout_openings=False)
    obs_depth = np.where(
        (id_buf == -3) & np.isfinite(solid_depth),
        solid_depth + 0.95,
        depth_buf,
    )
    obs_depth = np.where(np.isfinite(obs_depth), obs_depth, 8.0).astype(np.float32)

    # Distinct architectural shading per surface (floor, ceiling, walls, window/door openings)
    rgb = np.zeros((height, width, 3), dtype=np.uint8)
    palette = [
        (216, 212, 204),
        (194, 190, 182),
        (206, 200, 191),
        (184, 180, 174),
        (170, 166, 158),
        (158, 154, 148),
    ]
    for w_i in range(len(truth_topo.walls)):
        rgb[id_buf == w_i] = palette[w_i % len(palette)]
    rgb[id_buf == -1] = (132, 112, 92)   # oak floor
    rgb[id_buf == -2] = (238, 238, 236)  # matte ceiling
    rgb[id_buf == -3] = (88, 116, 142)   # recessed doorway / window exterior

    # Draw crisp architectural trim / shadow lines along true visible 3D edges
    pil_img = Image.fromarray(rgb, mode="RGB")
    dr = ImageDraw.Draw(pil_img)
    for e3 in extract_topology_3d_edges(truth_topo):
        proj = project_3d_segment_to_camera(e3.p0, e3.p1, cam_geom)
        if proj is None:
            continue
        (u0, v0), (u1, v1), z0, z1 = proj
        u_mid = int(np.clip(round(0.5 * (u0 + u1)), 0, width - 1))
        v_mid = int(np.clip(round(0.5 * (v0 + v1)), 0, height - 1))
        z_mid = 2.0 / ((1.0 / z0) + (1.0 / z1))
        if z_mid <= float(solid_depth[v_mid, u_mid]) + 0.15:
            dr.line([(u0, v0), (u1, v1)], fill=(48, 46, 44), width=2)

    return CameraFrameSpec(
        frame_id=frame_id,
        cam_to_world_zup=cam_geom.cam_to_world_zup,
        intrinsic=cam_geom.intrinsic,
        image_rgb=np.asarray(pil_img, dtype=np.uint8),
        depth_map=obs_depth,
        width=width,
        height=height,
    )


def test_stage_c_aha3d_license_metadata_and_exact_reprojection_alignment() -> None:
    assert OFFICIAL_AHA3D_REPO == "https://github.com/KevinXu02/aha-3d"
    assert OFFICIAL_AHA3D_LICENSE == "Apache-2.0"

    truth = LayoutTopology(
        walls=[
            DetectedWall("wall_0", 0.0, 0.0, 0.0, 5.0, 0.0, 0.0, height=2.8, thickness=0.15),
            DetectedWall("wall_1", 5.0, 0.0, 0.0, 5.0, 4.0, 0.0, height=2.8, thickness=0.15),
            DetectedWall("wall_2", 5.0, 4.0, 0.0, 0.0, 4.0, 0.0, height=2.8, thickness=0.15),
            DetectedWall("wall_3", 0.0, 4.0, 0.0, 0.0, 0.0, 0.0, height=2.8, thickness=0.15),
        ],
        doors=[
            DetectedOpening("door_0", "door", "wall_2", 1.65, 4.0, 1.05, width=0.92, height=2.10, sill_z=0.0),
        ],
        windows=[
            DetectedOpening("window_0", "window", "wall_1", 5.0, 2.10, 1.50, width=1.30, height=1.20, sill_z=0.90),
        ],
    )

    cams = [
        _synthesize_pinhole_keyframe_from_truth_topology(truth, (1.2, 0.9, 1.45), (3.8, 3.6, 1.40), "kf_000"),
        _synthesize_pinhole_keyframe_from_truth_topology(truth, (3.8, 3.1, 1.45), (1.1, 0.6, 1.35), "kf_001"),
    ]
    # Verify world_to_cam <-> cam_to_world round-trip
    R_wc, t_wc = cams[0].world_to_cam
    cam_rt = CameraFrameSpec.from_world_to_cam("rt", np.column_stack([R_wc, t_wc]), cams[0].intrinsic)
    assert np.allclose(cam_rt.cam_to_world_zup, cams[0].cam_to_world_zup, atol=1e-7)

    verifier = ReprojectionAlignmentVerifier()
    _, rep = verifier.verify(truth, cams, auto_refine_openings=False)

    assert rep.overall_edge_score >= 0.85
    assert all(w.status == "aligned" and w.reprojection_edge_score >= 0.82 for w in rep.wall_scores)
    assert all(o.status == "aligned" and o.reprojection_edge_score >= 0.82 for o in rep.opening_scores)
    assert all(w.mean_edge_dist_px <= 1.5 for w in rep.wall_scores)
    assert len(rep.alerts) == 0


def test_stage_c_detects_missing_fold_wall_missing_window_and_refines_shifted_door(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Ground-truth physical room has:
    #   - Outer 5.0m x 4.0m shell (wall_0..wall_3)
    #   - A step-out structural fold-wall partition jutting out from North-West corner (x=3.55, y=[2.55, 4.0])
    #   - door_0 on North wall_2 at x = 1.45 m
    #   - window_0 on East wall_1 at y = 1.65 m
    truth = LayoutTopology(
        walls=[
            DetectedWall("wall_0", 0.0, 0.0, 0.0, 5.0, 0.0, 0.0, height=2.8, thickness=0.15),
            DetectedWall("wall_1", 5.0, 0.0, 0.0, 5.0, 4.0, 0.0, height=2.8, thickness=0.15),
            DetectedWall("wall_2", 5.0, 4.0, 0.0, 0.0, 4.0, 0.0, height=2.8, thickness=0.15),
            DetectedWall("wall_3", 0.0, 4.0, 0.0, 0.0, 0.0, 0.0, height=2.8, thickness=0.15),
            DetectedWall("wall_fold_a", 3.45, 2.55, 0.0, 5.0, 2.55, 0.0, height=2.8, thickness=0.15),
            DetectedWall("wall_fold_b", 3.45, 2.55, 0.0, 3.45, 4.0, 0.0, height=2.8, thickness=0.15),
        ],
        doors=[
            DetectedOpening("door_0", "door", "wall_2", 1.45, 4.0, 1.05, width=0.90, height=2.10, sill_z=0.0),
        ],
        windows=[
            DetectedOpening("window_0", "window", "wall_1", 5.0, 1.35, 1.50, width=1.20, height=1.20, sill_z=0.90),
        ],
    )

    # View 0 looks toward North wall_2 & the jutting fold-wall; View 1 looks toward East wall_1 window
    cam0 = _synthesize_pinhole_keyframe_from_truth_topology(truth, (2.1, 0.85, 1.45), (2.4, 3.9, 1.40), "kf_000")
    cam1 = _synthesize_pinhole_keyframe_from_truth_topology(truth, (1.4, 1.40, 1.45), (5.0, 1.45, 1.45), "kf_001")
    cams = [cam0, cam1]

    # Imperfect draft layout:
    #   1) omits wall_fold_a & wall_fold_b (missing fold-wall!)
    #   2) omits window_0 on wall_1 (missing opening!)
    #   3) shifts door_0 by +0.52m along wall_2 (x = 1.97m instead of 1.45m!)
    flawed_draft = LayoutTopology(
        walls=truth.walls[:4],
        doors=[
            DetectedOpening("door_0", "door", "wall_2", 1.97, 4.0, 1.05, width=0.90, height=2.10, sill_z=0.0),
        ],
        windows=[],
    )

    verifier = ReprojectionAlignmentVerifier()
    xray_before = tmp_path / "xray_before.png"
    _, rep_before = verifier.verify(
        flawed_draft,
        cams,
        out_xray_png=xray_before,
        auto_refine_openings=False,
    )

    alert_kinds = {a.kind for a in rep_before.alerts}
    assert "misaligned_opening" in alert_kinds
    assert "missing_fold_wall" in alert_kinds
    assert "missing_opening" in alert_kinds
    assert any(a.kind == "missing_opening" and a.entity_id == "wall_1" for a in rep_before.alerts)
    assert rep_before.opening_scores[0].status == "misaligned"
    assert rep_before.opening_scores[0].reprojection_edge_score < 0.45

    # Check Red-Green-Amber X-Ray PNG pixels
    assert xray_before.is_file()
    xray_arr = np.asarray(Image.open(xray_before).convert("RGB"), dtype=np.int32)
    has_green = np.any(
        (np.abs(xray_arr[..., 0] - 34) <= 15)
        & (np.abs(xray_arr[..., 1] - 197) <= 15)
        & (np.abs(xray_arr[..., 2] - 94) <= 15)
    )
    has_red = np.any(
        (np.abs(xray_arr[..., 0] - 239) <= 15)
        & (np.abs(xray_arr[..., 1] - 68) <= 15)
        & (np.abs(xray_arr[..., 2] - 68) <= 15)
    )
    has_amber = np.any(
        (np.abs(xray_arr[..., 0] - 245) <= 15)
        & (np.abs(xray_arr[..., 1] - 158) <= 15)
        & (np.abs(xray_arr[..., 2] - 11) <= 15)
    )
    assert has_green and has_red and has_amber

    # Now enable closed-loop 1D opening refinement (`auto_refine_openings=True`):
    # door_0 must slide back from x=1.97m to x~=1.45m and flip from RED misaligned to GREEN aligned!
    refined_topo, rep_after = verifier.verify(
        flawed_draft,
        cams,
        out_xray_png=tmp_path / "xray_after.png",
        auto_refine_openings=True,
    )
    assert len(rep_after.refinements_applied) == 1
    assert rep_after.overall_edge_score > rep_after.before_refinement_score + 0.08
    assert rep_after.opening_scores[0].status == "aligned"
    assert rep_after.opening_scores[0].reprojection_edge_score >= 0.80
    assert abs(refined_topo.doors[0].position_x - 1.45) <= 0.05  # within <=50mm of true 3D doorway!

    # Also test end-to-end CLI Stage-C hook via --spatiallm-script + --cameras-json + --keyframe-dir
    kf_dir = tmp_path / "kf_imgs"
    kf_dir.mkdir()
    for idx, c in enumerate(cams):
        assert c.image_rgb is not None
        Image.fromarray(c.image_rgb).save(kf_dir / f"kf_{idx:03d}.png")
    cams_json = tmp_path / "vggt.cameras.json"
    cams_json.write_text(
        json.dumps(
            {
                "cam_to_world_zup": [c.cam_to_world_zup.tolist() for c in cams],
                "intrinsics": [c.intrinsic.tolist() for c in cams],
            }
        ),
        encoding="utf-8",
    )
    script_file = tmp_path / "draft_script.txt"
    script_file.write_text(flawed_draft.to_spatiallm_script(), encoding="utf-8")

    cli_out = tmp_path / "cli_stage_c_out"
    rc = cli.main(
        [
            "video-to-layout",
            "--spatiallm-script",
            str(script_file),
            "--cameras-json",
            str(cams_json),
            "--keyframe-dir",
            str(kf_dir),
            "--out-dir",
            str(cli_out),
        ]
    )
    assert rc == 0
    cli_payload = json.loads(capsys.readouterr().out)
    assert cli_payload["reprojection_verification"] is not None
    assert Path(cli_payload["artifacts"]["reprojection_xray_png"]).is_file()
    assert Path(cli_payload["artifacts"]["reprojection_report_json"]).is_file()
    assert len(cli_payload["reprojection_verification"]["refinements_applied"]) == 1

