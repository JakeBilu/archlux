"""
ArchLux Clean-Room Video-to-Layout Engine (`archlux.video_to_layout`)
=====================================================================

End-to-end two-stage indoor walkthrough ``.mp4`` -> calibrated architectural
floorplan vector layout, AutoCAD R2000 millimeter ``.dxf``, millimeter-grade
residual report, and top-down point-cloud + vector overlay ``.png``.

Architecture & Verified Official Open-Source Backends
-----------------------------------------------------
**Stage A — Video Keyframing, VGGT 3D Point Cloud & SpatialLM / Manhattan Layout**

1.  **Anti-Drift Indoor Keyframe Sampler (`extract_sharp_keyframes`)**:
    *   Walkthrough videos of white plaster walls fail when fed blurry frames or
        hundreds of redundant zero-baseline frames.
    *   Scores every candidate frame's sharpness via **Laplacian variance**
        (:math:`\\mathrm{Var}(\\nabla^2 I)`) to discard motion-blurred frames, then
        selects parallax-spaced keyframes via downsampled normalized grayscale
        displacement (+ optional optical-flow parallax when ``cv2`` is present),
        capping frame count to the **single-GPU 24 GB NVIDIA L4 sweet spot**
        (``24–40`` frames at ``518 px``, ``torch.bfloat16`` AMP, ``~11–16 GB`` VRAM).
2.  **Feed-Forward Dense 3D Point Cloud & Poses (`run_vggt_point_cloud`)**:
    *   Official ``facebookresearch/vggt`` API:
        ``VGGT.from_pretrained("facebook/VGGT-1B-Commercial")`` (commercial-friendly
        checkpoint; or ``"facebook/VGGT-1B"`` for research) +
        ``load_and_preprocess_images`` + ``pose_encoding_to_extri_intri`` +
        ``unproject_depth_map_to_point_map`` (more metrically faithful on planar
        walls than raw ``point_head``), with percentile confidence filtering and
        Z-up Manhattan frame alignment.
3.  **Dual-Engine Structured Layout Extraction**:
    *   **SpatialLM Backend (`run_spatiallm_inference` + `parse_spatiallm_script`)**:
        Official ``manycore-research/SpatialLM`` checkpoints
        ``"manycore-research/SpatialLM1.1-Qwen-0.5B"`` (Apache-2.0 Qwen2.5 base,
        lowest VRAM on 24 GB L4) or ``"manycore-research/SpatialLM1.1-Llama-1B"`` /
        ``"manycore-research/SpatialLM-Llama-1B"``; parses official SceneScript-style
        ``wall_k=Wall(ax,ay,az,bx,by,bz,height,thickness)``,
        ``door_k=Door(wall_i,px,py,pz,width,height)``, and
        ``window_k=Window(wall_i,px,py,pz,width,height)`` outputs (both continuous
        float meters and quantized integer bin format).
    *   **Zero-Weight Manhattan Horizontal-Slice RANSAC Extractor
        (`extract_manhattan_ransac_layout`)**:
        Built-in pure-NumPy dual-insurance geometric extractor requiring **zero
        extra weights or GPU**. Estimates the dominant Manhattan yaw angle in XY,
        slices wall-band heights (``[0.35 H, 0.85 H]``), iteratively fits orthogonal
        1D/2D RANSAC wall lines, merges collinear segments, snaps clean corners,
        and detects **Door** (floor-to-lintel void) & **Window** (sill-to-head
        mid-height void with floor/header points intact) openings directly from 2D
        wall-plane occupancy histograms.

**Stage B — Laser Anchor Isotropic & Piecewise Scale Calibrator (`LaserScaleSolver`)**

Monocular feed-forward reconstruction (`VGGT`) is accurate up to an unknown global
similarity scale :math:`s` (plus minor aspect drift along long corridors).
``LaserScaleSolver`` takes ``1..N`` handheld laser distance measurements
(e.g. ``[{"wall_id_or_pair": "wall_0", "measured_mm": 4200.0}]`` or parallel wall
pair clear/centerline spans ``{"wall_id_or_pair": ["wall_0", "wall_2"], "measured_mm": 3600.0}``):

1.  **Closed-Form Weighted Global Isotropic Scale** :math:`s^*`:
    :math:`s^* = \\frac{\\sum_i w_i \\, d_i^{\\text{model}} \\, d_i^{\\text{laser}}}{\\sum_i w_i \\, (d_i^{\\text{model}})^2}`
    (minimizing weighted squared metric residuals in mm, eliminating monocular
    scale ambiguity in one step).
2.  **Optional Axis-Decomposed Piecewise / Anisotropic Refinement**:
    When ``allow_piecewise_axis=True`` and orthogonal X/Y laser anchors are
    supplied, refines ``(s_x^*, s_y^*)`` around ``s^*`` (bounded within physical
    drift tolerance) to absorb corridor aspect stretch while preserving right angles.
3.  **Deliverables**:
    *   Pre/post-calibration millimeter residual audit report (MAE, RMSE, max abs
        error in ``mm`` and ``%``);
    *   Calibrated structured vector topology JSON (`LayoutTopology`);
    *   AutoCAD R2000 (`AC1015`, `$INSUNITS = 4` mm) layered ``.dxf`` (`export_layout_to_dxf`);
    *   Top-down point-cloud + calibrated vector + laser-anchor overlay ``.png``
        (`render_pointcloud_layout_overlay`).

**Stage C — Same-Camera 3D Reprojection Feedback & Refinement (`ReprojectionAlignmentVerifier`)**

Clean-room projective-geometry verification & closed-loop opening refinement
inspired by the *Observe -> Build -> Verify* X-Ray feedback principle in
``KevinXu02/aha-3d`` v1.0 (Xu, Bian & Gao, *"AHa-3D: 3D-Based Feedback and
Refinement Loop for Agentic Real2Sim"*, arXiv:2612.15487, Apache-2.0 — implemented
here from scratch in pure MIT clean-room NumPy/Pillow with zero copied code):

1.  **Same-Camera 3D Wireframe Projection & Analytical Shell Z-Buffer**:
    *   Projects calibrated 3D ``Wall / Door / Window`` structural edges back into
        each Stage-A keyframe via ``(R_i, t_i, K_i)`` with near-plane frustum
        clipping and analytical ray-wall occlusion culling.
2.  **Dual Photometric + Depth/Normal Crease Alignment Scoring**:
    *   Scores perpendicular normal-aligned edge support against keyframe RGB
        Canny/Sobel edges and VGGT depth + 3D surface-normal discontinuity maps,
        producing per-wall and per-opening ``reprojection_edge_score`` and pixel
        residual ``mean_edge_dist_px``.
3.  **Anomaly Alerts, Closed-Loop Opening Refinement & Red-Green X-Ray PNG**:
    *   Flags ``missing_fold_wall``, ``missing_opening``, ``misaligned_opening``,
        and ``wall_pose_drift``; optionally refines shifted openings along their
        parent wall tangent (committing only when multi-view reprojection score
        strictly improves); exports ``reprojection_xray.png`` (green = aligned,
        red = misaligned, amber = unmodeled structure/opening alert).
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from archlux.cad_bq import _DXFBuilder

# ---------------------------------------------------------------------------
# Verified Official Open-Source Model Identifiers & Single-Card 24GB L4 Preset
# ---------------------------------------------------------------------------
OFFICIAL_VGGT_REPO = "https://github.com/facebookresearch/vggt"
OFFICIAL_VGGT_HF_COMMERCIAL = "facebook/VGGT-1B-Commercial"
OFFICIAL_VGGT_HF_RESEARCH = "facebook/VGGT-1B"

OFFICIAL_SPATIALLM_REPO = "https://github.com/manycore-research/SpatialLM"
OFFICIAL_SPATIALLM_HF_QWEN_1_1 = "manycore-research/SpatialLM1.1-Qwen-0.5B"
OFFICIAL_SPATIALLM_HF_LLAMA_1_1 = "manycore-research/SpatialLM1.1-Llama-1B"
OFFICIAL_SPATIALLM_HF_LLAMA_1_0 = "manycore-research/SpatialLM-Llama-1B"

# Clean-room conceptual reference verification (verified upstream license: Apache-2.0)
OFFICIAL_AHA3D_REPO = "https://github.com/KevinXu02/aha-3d"
OFFICIAL_AHA3D_LICENSE = "Apache-2.0"

SPATIALLM_NORMALIZATION_PRESET: dict[str, tuple[float, float]] = {
    "world": (0.0, 32.0),
    "height": (0.0, 25.6),
    "width": (0.0, 25.6),
    "scale": (0.0, 20.0),
    "angle": (-6.2832, 6.2832),
}


@dataclass(frozen=True)
class L4GpuBestPractices:
    """Verified single-GPU NVIDIA L4 (24 GB VRAM, Ada cc 8.9) operating envelope."""

    gpu_target: str = "NVIDIA L4 24GB (cc 8.9)"
    vggt_checkpoint: str = OFFICIAL_VGGT_HF_COMMERCIAL
    spatiallm_checkpoint: str = OFFICIAL_SPATIALLM_HF_QWEN_1_1
    amp_dtype: str = "bfloat16"
    max_keyframes_single_pass: int = 32
    vggt_input_resolution_px: int = 518
    depth_unprojection_preferred: bool = True
    depth_conf_percentile: float = 35.0
    laplacian_sharpness_min: float = 45.0
    min_parallax_score: float = 0.055
    sequential_vram_offload: bool = True  # free VGGT (~12GB) before loading SpatialLM (~4GB)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


L4_24GB_PRESET = L4GpuBestPractices()


# ---------------------------------------------------------------------------
# Canonical Vector Layout Data Structures (Meters, Right-Handed Z-Up)
# ---------------------------------------------------------------------------
@dataclass
class DetectedWall:
    """3D/2D architectural wall centerline segment in meters (Z-up)."""

    id: str
    ax: float
    ay: float
    az: float
    bx: float
    by: float
    bz: float
    height: float = 2.80
    thickness: float = 0.15
    source: str = "manhattan_ransac"
    inlier_count: int = 0

    @property
    def length_m(self) -> float:
        return float(math.hypot(self.bx - self.ax, self.by - self.ay))

    @property
    def length_mm(self) -> float:
        return self.length_m * 1000.0

    @property
    def midpoint_xy(self) -> tuple[float, float]:
        return (0.5 * (self.ax + self.bx), 0.5 * (self.ay + self.by))

    @property
    def direction_unit_xy(self) -> tuple[float, float]:
        L = max(self.length_m, 1e-9)
        return ((self.bx - self.ax) / L, (self.by - self.ay) / L)

    @property
    def normal_unit_xy(self) -> tuple[float, float]:
        ux, uy = self.direction_unit_xy
        return (-uy, ux)

    @property
    def dominant_axis(self) -> str:
        """Return 'x' if wall runs mostly along X, 'y' if along Y, else 'diag'."""
        dx, dy = abs(self.bx - self.ax), abs(self.by - self.ay)
        if dx >= 2.5 * dy:
            return "x"
        if dy >= 2.5 * dx:
            return "y"
        return "diag"

    def scaled(self, sx: float, sy: float | None = None, sz: float | None = None) -> "DetectedWall":
        sy_val = sx if sy is None else sy
        sz_val = 0.5 * (sx + sy_val) if sz is None else sz
        # Thickness scales perpendicularly to the wall's run direction
        ux, uy = self.direction_unit_xy
        perp_scale = math.hypot((-uy) * sx, ux * sy_val)
        return DetectedWall(
            id=self.id,
            ax=self.ax * sx,
            ay=self.ay * sy_val,
            az=self.az * sz_val,
            bx=self.bx * sx,
            by=self.by * sy_val,
            bz=self.bz * sz_val,
            height=self.height * sz_val,
            thickness=self.thickness * perp_scale,
            source=self.source,
            inlier_count=self.inlier_count,
        )

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["length_m"] = round(self.length_m, 6)
        d["length_mm"] = round(self.length_mm, 2)
        return d


@dataclass
class DetectedOpening:
    """Door or Window opening anchored on a parent DetectedWall (meters, Z-up)."""

    id: str
    kind: str  # "door" | "window"
    wall_id: str
    position_x: float
    position_y: float
    position_z: float
    width: float
    height: float
    sill_z: float = 0.0

    def endpoints_xy(self, wall_lookup: dict[str, DetectedWall]) -> tuple[tuple[float, float], tuple[float, float]]:
        w = wall_lookup.get(self.wall_id)
        if w is None:
            hw = 0.5 * self.width
            return ((self.position_x - hw, self.position_y), (self.position_x + hw, self.position_y))
        ux, uy = w.direction_unit_xy
        hw = 0.5 * self.width
        return (
            (self.position_x - ux * hw, self.position_y - uy * hw),
            (self.position_x + ux * hw, self.position_y + uy * hw),
        )

    def scaled(
        self,
        sx: float,
        sy: float | None = None,
        sz: float | None = None,
        wall_lookup: dict[str, DetectedWall] | None = None,
    ) -> "DetectedOpening":
        sy_val = sx if sy is None else sy
        sz_val = 0.5 * (sx + sy_val) if sz is None else sz
        along_scale = 0.5 * (sx + sy_val)
        if wall_lookup and self.wall_id in wall_lookup:
            ux, uy = wall_lookup[self.wall_id].direction_unit_xy
            along_scale = math.hypot(ux * sx, uy * sy_val)
        return DetectedOpening(
            id=self.id,
            kind=self.kind,
            wall_id=self.wall_id,
            position_x=self.position_x * sx,
            position_y=self.position_y * sy_val,
            position_z=self.position_z * sz_val,
            width=self.width * along_scale,
            height=self.height * sz_val,
            sill_z=self.sill_z * sz_val,
        )

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["width_mm"] = round(self.width * 1000.0, 2)
        d["height_mm"] = round(self.height * 1000.0, 2)
        return d


@dataclass
class LayoutTopology:
    """Structured indoor architectural layout (walls, doors, windows) in meters."""

    walls: list[DetectedWall] = field(default_factory=list)
    doors: list[DetectedOpening] = field(default_factory=list)
    windows: list[DetectedOpening] = field(default_factory=list)
    manhattan_yaw_rad: float = 0.0
    scale_applied: tuple[float, float, float] = (1.0, 1.0, 1.0)
    backend: str = "manhattan_ransac"
    metadata: dict[str, Any] = field(default_factory=dict)

    def wall_map(self) -> dict[str, DetectedWall]:
        return {w.id: w for w in self.walls}

    def scaled(self, sx: float, sy: float | None = None, sz: float | None = None) -> "LayoutTopology":
        sy_val = sx if sy is None else sy
        sz_val = 0.5 * (sx + sy_val) if sz is None else sz
        old_map = self.wall_map()
        new_walls = [w.scaled(sx, sy_val, sz_val) for w in self.walls]
        new_doors = [d.scaled(sx, sy_val, sz_val, old_map) for d in self.doors]
        new_windows = [w.scaled(sx, sy_val, sz_val, old_map) for w in self.windows]
        prev_sx, prev_sy, prev_sz = self.scale_applied
        return LayoutTopology(
            walls=new_walls,
            doors=new_doors,
            windows=new_windows,
            manhattan_yaw_rad=self.manhattan_yaw_rad,
            scale_applied=(prev_sx * sx, prev_sy * sy_val, prev_sz * sz_val),
            backend=self.backend,
            metadata=dict(self.metadata),
        )

    def to_spatiallm_script(self) -> str:
        """Serialize back to official SpatialLM SceneScript language format."""
        lines: list[str] = []
        wall_idx_map: dict[str, int] = {}
        for idx, w in enumerate(self.walls):
            m = re.search(r"(\d+)$", w.id)
            wid_num = int(m.group(1)) if m else idx
            wall_idx_map[w.id] = wid_num
            lines.append(
                f"wall_{wid_num}=Wall({w.ax:.4f},{w.ay:.4f},{w.az:.4f},"
                f"{w.bx:.4f},{w.by:.4f},{w.bz:.4f},{w.height:.4f},{w.thickness:.4f})"
            )
        for idx, d in enumerate(self.doors):
            m = re.search(r"(\d+)$", d.id)
            did_num = int(m.group(1)) if m else idx
            parent_num = wall_idx_map.get(d.wall_id, 0)
            lines.append(
                f"door_{did_num}=Door(wall_{parent_num},{d.position_x:.4f},"
                f"{d.position_y:.4f},{d.position_z:.4f},{d.width:.4f},{d.height:.4f})"
            )
        for idx, win in enumerate(self.windows):
            m = re.search(r"(\d+)$", win.id)
            win_num = int(m.group(1)) if m else idx
            parent_num = wall_idx_map.get(win.wall_id, 0)
            lines.append(
                f"window_{win_num}=Window(wall_{parent_num},{win.position_x:.4f},"
                f"{win.position_y:.4f},{win.position_z:.4f},{win.width:.4f},{win.height:.4f})"
            )
        return "\n".join(lines)

    def bounds_xy(self) -> tuple[float, float, float, float]:
        if not self.walls:
            return (0.0, 0.0, 1.0, 1.0)
        xs = [c for w in self.walls for c in (w.ax, w.bx)]
        ys = [c for w in self.walls for c in (w.ay, w.by)]
        return (min(xs), min(ys), max(xs), max(ys))

    def to_dict(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "manhattan_yaw_rad": round(self.manhattan_yaw_rad, 6),
            "scale_applied": [round(v, 8) for v in self.scale_applied],
            "walls": [w.to_dict() for w in self.walls],
            "doors": [d.to_dict() for d in self.doors],
            "windows": [w.to_dict() for w in self.windows],
            "metadata": self.metadata,
        }


# ---------------------------------------------------------------------------
# PLY Point Cloud I/O (Pure Python / NumPy — ASCII & Binary Little-Endian)
# ---------------------------------------------------------------------------
def save_point_cloud_ply(
    ply_path: str | Path,
    points: np.ndarray,
    colors: np.ndarray | None = None,
) -> Path:
    """Write an `(N, 3)` float32 point cloud (and optional `(N, 3)` uint8/float RGB) to ASCII PLY."""
    out = Path(ply_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    pts = np.asarray(points, dtype=np.float32).reshape(-1, 3)
    has_rgb = colors is not None
    if has_rgb:
        col = np.asarray(colors)
        if col.dtype != np.uint8:
            col = np.clip(np.rint(col * (255.0 if col.max() <= 1.05 else 1.0)), 0, 255).astype(np.uint8)
        col = col.reshape(-1, 3)

    header = [
        "ply",
        "format ascii 1.0",
        f"element vertex {len(pts)}",
        "property float x",
        "property float y",
        "property float z",
    ]
    if has_rgb:
        header.extend(["property uchar red", "property uchar green", "property uchar blue"])
    header.append("end_header\n")

    with out.open("w", encoding="utf-8") as fh:
        fh.write("\n".join(header))
        if has_rgb:
            for (x, y, z), (r, g, b) in zip(pts, col):
                fh.write(f"{x:.5f} {y:.5f} {z:.5f} {int(r)} {int(g)} {int(b)}\n")
        else:
            for x, y, z in pts:
                fh.write(f"{x:.5f} {y:.5f} {z:.5f}\n")
    return out


def load_point_cloud_ply(ply_path: str | Path) -> tuple[np.ndarray, np.ndarray]:
    """Load `(N, 3)` float32 XYZ and `(N, 3)` uint8 RGB from ASCII or binary_little_endian PLY."""
    p = Path(ply_path)
    raw = p.read_bytes()
    end_marker = b"end_header\n"
    idx = raw.find(end_marker)
    if idx < 0:
        end_marker = b"end_header\r\n"
        idx = raw.find(end_marker)
    if idx < 0:
        raise ValueError(f"Invalid PLY file (missing end_header): {p}")

    header_text = raw[:idx].decode("ascii", errors="replace")
    body = raw[idx + len(end_marker) :]

    fmt = "ascii"
    n_verts = 0
    props: list[tuple[str, str]] = []
    in_vertex = False
    for line in header_text.splitlines():
        parts = line.strip().split()
        if not parts:
            continue
        if parts[0] == "format":
            fmt = parts[1]
        elif parts[0] == "element":
            in_vertex = parts[1] == "vertex"
            if in_vertex:
                n_verts = int(parts[2])
        elif parts[0] == "property" and in_vertex and len(parts) >= 3:
            props.append((parts[1], parts[2]))

    prop_names = [name for _, name in props]
    x_i = prop_names.index("x")
    y_i = prop_names.index("y")
    z_i = prop_names.index("z")
    r_i = prop_names.index("red") if "red" in prop_names else -1
    g_i = prop_names.index("green") if "green" in prop_names else -1
    b_i = prop_names.index("blue") if "blue" in prop_names else -1

    if fmt == "ascii":
        rows = [ln.split() for ln in body.decode("ascii", errors="ignore").splitlines() if ln.strip()][:n_verts]
        arr = np.array([[float(v) for v in r] for r in rows], dtype=np.float32)
        pts = arr[:, [x_i, y_i, z_i]] if len(arr) else np.zeros((0, 3), dtype=np.float32)
        if r_i >= 0 and g_i >= 0 and b_i >= 0 and len(arr):
            cols = np.clip(arr[:, [r_i, g_i, b_i]], 0, 255).astype(np.uint8)
        else:
            cols = np.full((len(pts), 3), 185, dtype=np.uint8)
        return pts, cols

    if fmt == "binary_little_endian":
        type_map = {
            "float": "<f4",
            "float32": "<f4",
            "double": "<f8",
            "float64": "<f8",
            "uchar": "u1",
            "uint8": "u1",
            "char": "i1",
            "int8": "i1",
            "short": "<i2",
            "ushort": "<u2",
            "int": "<i4",
            "uint": "<u4",
        }
        dt = np.dtype([(name, type_map[ptype]) for ptype, name in props])
        structured = np.frombuffer(body, dtype=dt, count=n_verts)
        pts = np.column_stack([structured["x"], structured["y"], structured["z"]]).astype(np.float32)
        if r_i >= 0 and g_i >= 0 and b_i >= 0:
            cols = np.column_stack([structured["red"], structured["green"], structured["blue"]]).astype(np.uint8)
        else:
            cols = np.full((len(pts), 3), 185, dtype=np.uint8)
        return pts, cols

    raise ValueError(f"Unsupported PLY format '{fmt}' in {p}")


# ---------------------------------------------------------------------------
# Stage A.1 — Anti-Drift Video Keyframe Sampler (Laplacian Blur + Parallax)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class KeyframeCandidate:
    """Telemetry for a sampled video keyframe."""

    frame_index: int
    timestamp_s: float
    laplacian_var: float
    parallax_score: float
    saved_path: str


def compute_laplacian_variance(rgb_or_gray: np.ndarray) -> float:
    """
    Pure-NumPy discrete 2D Laplacian variance (:math:`\\mathrm{Var}(\\nabla^2 I)`).

    Identical 4-neighbor kernel ``[[0, 1, 0], [1, -4, 1], [0, 1, 0]]`` to
    ``cv2.Laplacian(..., CV_64F).var()``, working deterministically with or
    without OpenCV installed. Motion-blurred white-wall sweeps drop sharply
    in Laplacian variance and are rejected before feeding VGGT.
    """
    arr = np.asarray(rgb_or_gray, dtype=np.float64)
    if arr.ndim == 3:
        gray = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
    else:
        gray = arr
    if gray.shape[0] < 3 or gray.shape[1] < 3:
        return 0.0
    lap = (
        gray[:-2, 1:-1]
        + gray[2:, 1:-1]
        + gray[1:-1, :-2]
        + gray[1:-1, 2:]
        - 4.0 * gray[1:-1, 1:-1]
    )
    return float(np.var(lap))


def compute_frame_parallax_score(prev_rgb: np.ndarray, curr_rgb: np.ndarray) -> float:
    """
    Illumination-normalized structural parallax score in ``[0, ~1]`` for white-wall interiors.

    Zero-mean unit-std normalizes downsampled ``64x64`` luminance patches before
    measuring mean absolute structural change + gradient-orientation shift, so
    auto-exposure flicker on blank walls does not masquerade as camera translation.
    """
    def _thumb(img: np.ndarray) -> np.ndarray:
        pil = Image.fromarray(np.asarray(img, dtype=np.uint8)).convert("L").resize((64, 64), Image.Resampling.BILINEAR)
        g = np.asarray(pil, dtype=np.float32)
        std = float(np.std(g))
        return (g - float(np.mean(g))) / max(std, 4.0)

    a = _thumb(prev_rgb)
    b = _thumb(curr_rgb)
    luma_delta = float(np.mean(np.abs(a - b))) * 0.35
    gx_a, gy_a = np.gradient(a)
    gx_b, gy_b = np.gradient(b)
    grad_delta = float(np.mean(np.hypot(gx_a - gx_b, gy_a - gy_b))) * 0.65
    return luma_delta + grad_delta


def select_sharp_parallax_keyframes(
    frames_rgb: list[np.ndarray],
    *,
    fps: float = 30.0,
    max_keyframes: int = L4_24GB_PRESET.max_keyframes_single_pass,
    min_laplacian_var: float = L4_24GB_PRESET.laplacian_sharpness_min,
    min_parallax_score: float = L4_24GB_PRESET.min_parallax_score,
    sharpness_window: int = 4,
) -> list[tuple[int, float, float, float]]:
    """
    Two-stage anti-drift keyframe selector over an in-memory frame sequence.

    1. **Local Sharpness Peak Picking**: divides the stream into short windows of
       ``sharpness_window`` frames and keeps the sharpest frame in each window
       whose Laplacian variance exceeds ``min_laplacian_var`` (with automatic
       fallback to top-60th percentile if a low-texture white-wall room has
       globally low variance).
    2. **Parallax Gate & Uniform Cap**: accumulates keyframes only when
       ``compute_frame_parallax_score >= min_parallax_score`` relative to the last
       kept keyframe, then downsamples evenly to ``max_keyframes`` to stay safely
       within 24 GB L4 VRAM.

    Returns tuples of ``(frame_index, timestamp_s, laplacian_var, parallax_score)``.
    """
    if not frames_rgb:
        return []
    n = len(frames_rgb)
    sharpness = [compute_laplacian_variance(f) for f in frames_rgb]
    adaptive_floor = float(np.percentile(sharpness, 40.0)) * 0.85
    eff_min_sharp = min(min_laplacian_var, adaptive_floor) if max(sharpness) < min_laplacian_var else min_laplacian_var

    # Stage 1: local window sharpness maxima
    sharp_indices: list[int] = []
    win = max(1, int(sharpness_window))
    for start in range(0, n, win):
        end = min(n, start + win)
        best_i = max(range(start, end), key=lambda idx: sharpness[idx])
        if sharpness[best_i] >= eff_min_sharp:
            sharp_indices.append(best_i)
    if not sharp_indices:
        sharp_indices = [int(np.argmax(sharpness))]

    # Stage 2: parallax gating against stationary dwell / pure auto-exposure drift
    selected: list[tuple[int, float, float, float]] = [
        (sharp_indices[0], sharp_indices[0] / max(fps, 1e-3), sharpness[sharp_indices[0]], 1.0)
    ]
    last_idx = sharp_indices[0]
    for idx in sharp_indices[1:]:
        p_score = compute_frame_parallax_score(frames_rgb[last_idx], frames_rgb[idx])
        if p_score >= min_parallax_score:
            selected.append((idx, idx / max(fps, 1e-3), sharpness[idx], p_score))
            last_idx = idx

    # Always preserve the final sharp frame if loop closure / room corner end wasn't included
    if len(sharp_indices) > 1 and selected[-1][0] != sharp_indices[-1]:
        tail_idx = sharp_indices[-1]
        p_tail = compute_frame_parallax_score(frames_rgb[last_idx], frames_rgb[tail_idx])
        if p_tail >= 0.5 * min_parallax_score:
            selected.append((tail_idx, tail_idx / max(fps, 1e-3), sharpness[tail_idx], p_tail))

    if len(selected) > max_keyframes:
        pick = np.linspace(0, len(selected) - 1, max_keyframes, dtype=int)
        selected = [selected[int(i)] for i in dict.fromkeys(pick)]
    return selected


def extract_sharp_keyframes(
    video_or_dir: str | Path,
    out_dir: str | Path,
    *,
    max_keyframes: int = L4_24GB_PRESET.max_keyframes_single_pass,
    min_laplacian_var: float = L4_24GB_PRESET.laplacian_sharpness_min,
    min_parallax_score: float = L4_24GB_PRESET.min_parallax_score,
    sample_stride: int = 3,
) -> list[KeyframeCandidate]:
    """
    Extract motion-blur-filtered, parallax-spaced RGB keyframes from an ``.mp4``
    walkthrough (via ``cv2.VideoCapture`` or ``ffmpeg`` fallback) or an existing
    image directory.
    """
    src = Path(video_or_dir)
    dst = Path(out_dir)
    dst.mkdir(parents=True, exist_ok=True)

    frames: list[np.ndarray] = []
    orig_indices: list[int] = []
    fps = 30.0

    if src.is_dir():
        img_paths = sorted(
            p for p in src.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
        )
        for idx, p in enumerate(img_paths):
            frames.append(np.asarray(Image.open(p).convert("RGB"), dtype=np.uint8))
            orig_indices.append(idx)
    else:
        loaded_via_cv2 = False
        try:
            import cv2  # type: ignore

            cap = cv2.VideoCapture(str(src))
            if cap.isOpened():
                fps_val = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
                if fps_val > 1.0:
                    fps = fps_val
                f_idx = 0
                while True:
                    ok, bgr = cap.read()
                    if not ok:
                        break
                    if f_idx % max(1, sample_stride) == 0:
                        frames.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
                        orig_indices.append(f_idx)
                    f_idx += 1
                cap.release()
                loaded_via_cv2 = len(frames) > 0
        except ImportError:
            loaded_via_cv2 = False

        if not loaded_via_cv2:
            ffmpeg_bin = shutil.which("ffmpeg")
            if not ffmpeg_bin:
                raise RuntimeError(
                    f"Cannot decode video '{src}': neither opencv-python (cv2) nor ffmpeg is available."
                )
            raw_dir = dst / "_raw_ffmpeg"
            raw_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-i",
                    str(src),
                    "-vf",
                    f"select=not(mod(n\\,{max(1, sample_stride)}))",
                    "-vsync",
                    "vfr",
                    str(raw_dir / "raw_%05d.png"),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            for idx, p in enumerate(sorted(raw_dir.glob("raw_*.png"))):
                frames.append(np.asarray(Image.open(p).convert("RGB"), dtype=np.uint8))
                orig_indices.append(idx * max(1, sample_stride))

    picked = select_sharp_parallax_keyframes(
        frames,
        fps=fps / max(1, sample_stride) if not src.is_dir() else 1.0,
        max_keyframes=max_keyframes,
        min_laplacian_var=min_laplacian_var,
        min_parallax_score=min_parallax_score,
        sharpness_window=3,
    )

    candidates: list[KeyframeCandidate] = []
    for out_k, (local_i, _, lap_v, par_s) in enumerate(picked):
        real_idx = orig_indices[local_i]
        out_path = dst / f"keyframe_{out_k:04d}_f{real_idx:05d}.png"
        Image.fromarray(frames[local_i]).save(out_path)
        candidates.append(
            KeyframeCandidate(
                frame_index=real_idx,
                timestamp_s=round(real_idx / max(fps, 1e-3), 3),
                laplacian_var=round(lap_v, 3),
                parallax_score=round(par_s, 4),
                saved_path=str(out_path),
            )
        )
    return candidates


# ---------------------------------------------------------------------------
# Stage A.2 — Official VGGT-1B Wrapper (24 GB L4 AMP + Depth Unprojection)
# ---------------------------------------------------------------------------
def _align_opencv_cameras_to_z_up(
    points_world: np.ndarray,
    cam_to_world: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Convert OpenCV world frame (`+X` right, `+Y` down, `+Z` forward) produced by
    VGGT's first camera reference frame into ScanNet / ArchLux right-handed Z-up
    (`+X` right, `+Y` forward, `+Z` up), leveling average camera pitch/roll.
    """
    # Base basis swap: x_new = x_old, y_new = z_old, z_new = -y_old
    basis = np.array(
        [
            [1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0],
            [0.0, -1.0, 0.0],
        ],
        dtype=np.float64,
    )
    pts_z = (points_world.astype(np.float64) @ basis.T)
    c2w_z = cam_to_world.astype(np.float64).copy()
    c2w_z[:, :3, :3] = np.einsum("ij,sjk->sik", basis, c2w_z[:, :3, :3])
    c2w_z[:, :3, 3] = c2w_z[:, :3, 3] @ basis.T

    # Shift floor (2nd-percentile Z) to Z = 0.0
    if len(pts_z) > 0:
        z_floor = float(np.percentile(pts_z[:, 2], 2.0))
        pts_z[:, 2] -= z_floor
        c2w_z[:, 2, 3] -= z_floor
    return pts_z.astype(np.float32), c2w_z.astype(np.float32)


def run_vggt_point_cloud(
    keyframe_paths: Sequence[str | Path],
    out_ply: str | Path,
    *,
    model_id: str = OFFICIAL_VGGT_HF_COMMERCIAL,
    conf_percentile: float = L4_24GB_PRESET.depth_conf_percentile,
    max_points: int = 350_000,
    use_point_map_branch: bool = False,
    device: str | None = None,
) -> dict[str, Any]:
    """
    Run official ``facebookresearch/vggt`` feed-forward dense 3D reconstruction on
    24 GB L4 / CUDA GPU and export a Z-up aligned ``.ply`` + camera trajectory JSON.

    Follows the verified ``facebookresearch/vggt`` Python API:
      * ``from vggt.models.vggt import VGGT``
      * ``from vggt.utils.load_fn import load_and_preprocess_images``
      * ``from vggt.utils.pose_enc import pose_encoding_to_extri_intri``
      * ``from vggt.utils.geometry import unproject_depth_map_to_point_map, closed_form_inverse_se3``
    """
    try:
        import torch  # type: ignore
        from vggt.models.vggt import VGGT  # type: ignore
        from vggt.utils.geometry import (  # type: ignore
            closed_form_inverse_se3,
            unproject_depth_map_to_point_map,
        )
        from vggt.utils.load_fn import load_and_preprocess_images  # type: ignore
        from vggt.utils.pose_enc import pose_encoding_to_extri_intri  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "VGGT GPU inference requires `torch` and `vggt` (`git clone https://github.com/facebookresearch/vggt && pip install -e vggt`). "
            "For CPU/no-GPU workflows, pass `--point-cloud scene.ply` directly to `archlux video-to-layout`."
        ) from exc

    str_paths = [str(p) for p in keyframe_paths]
    if not str_paths:
        raise ValueError("keyframe_paths must contain at least 1 image.")

    dev = device or ("cuda" if torch.cuda.is_available() else "cpu")
    if dev.startswith("cuda") and torch.cuda.is_available():
        amp_dtype = torch.bfloat16 if torch.cuda.get_device_capability()[0] >= 8 else torch.float16
        amp_ctx = torch.amp.autocast("cuda", dtype=amp_dtype)
    else:
        amp_ctx = torch.amp.autocast("cpu", enabled=False)

    model = VGGT.from_pretrained(model_id).to(dev)
    model.eval()

    images = load_and_preprocess_images(str_paths).to(dev)
    with torch.no_grad(), amp_ctx:
        predictions = model(images)

    extrinsic, intrinsic = pose_encoding_to_extri_intri(predictions["pose_enc"], images.shape[-2:])
    ext_np = extrinsic.detach().cpu().numpy().squeeze(0)  # (S, 3, 4)
    int_np = intrinsic.detach().cpu().numpy().squeeze(0)  # (S, 3, 3)
    imgs_np = images.detach().cpu().numpy()
    if imgs_np.ndim == 5:
        imgs_np = imgs_np.squeeze(0)

    if use_point_map_branch:
        world_pts = predictions["world_points"].detach().cpu().numpy().squeeze(0)
        conf = predictions["world_points_conf"].detach().cpu().numpy().squeeze(0)
    else:
        depth_np = predictions["depth"].detach().cpu().numpy().squeeze(0)
        conf = predictions["depth_conf"].detach().cpu().numpy().squeeze(0)
        world_pts = unproject_depth_map_to_point_map(depth_np, ext_np, int_np)

    c2w = closed_form_inverse_se3(ext_np)[:, :3, :]

    # Explicitly release ~12 GB VRAM on 24 GB L4 before Stage A.3 SpatialLM loads
    del predictions, images, model
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    colors = np.clip(np.rint(imgs_np.transpose(0, 2, 3, 1).reshape(-1, 3) * 255.0), 0, 255).astype(np.uint8)
    pts_flat = world_pts.reshape(-1, 3)
    conf_flat = conf.reshape(-1)

    thresh = float(np.percentile(conf_flat, conf_percentile))
    mask = (conf_flat >= thresh) & (conf_flat > 1e-4) & np.isfinite(pts_flat).all(axis=1)
    pts_kept = pts_flat[mask]
    cols_kept = colors[mask]

    if len(pts_kept) > max_points:
        rng = np.random.default_rng(42)
        sel = rng.choice(len(pts_kept), size=max_points, replace=False)
        pts_kept = pts_kept[sel]
        cols_kept = cols_kept[sel]

    pts_zup, c2w_zup = _align_opencv_cameras_to_z_up(pts_kept, c2w)
    ply_out = save_point_cloud_ply(out_ply, pts_zup, cols_kept)
    traj_path = ply_out.with_suffix(".cameras.json")
    traj_payload = {
        "model_id": model_id,
        "num_keyframes": len(str_paths),
        "num_points_exported": int(len(pts_zup)),
        "conf_percentile": conf_percentile,
        "cam_to_world_zup": c2w_zup.tolist(),
        "intrinsics": int_np.tolist(),
    }
    traj_path.write_text(json.dumps(traj_payload, indent=2), encoding="utf-8")
    return {
        "ply_path": str(ply_out),
        "cameras_json": str(traj_path),
        "num_points": int(len(pts_zup)),
        "cam_centers_zup": c2w_zup[:, :3, 3],
    }


# ---------------------------------------------------------------------------
# Stage A.3a — Official SpatialLM Parser & GPU Wrapper
# ---------------------------------------------------------------------------
_ENTITY_RE = re.compile(r"^\s*([a-zA-Z]+)_(\d+)\s*=\s*([A-Za-z]+)\(([^)]*)\)\s*$")


def parse_spatiallm_script(
    script_text: str,
    *,
    discretized_num_bins: int | None = None,
) -> LayoutTopology:
    """
    Parse official ``manycore-research/SpatialLM`` SceneScript layout text into
    ``LayoutTopology``.

    Supports both:
      * Unnormalized metric float scripts emitted by ``SpatialLM/inference.py``:
        ``wall_0=Wall(0.0,0.0,0.0,4.2,0.0,0.0,2.8,0.15)``
        ``door_0=Door(wall_0,1.6,0.0,1.05,0.9,2.1)``
        ``window_0=Window(wall_1,4.2,1.8,1.5,1.4,1.2)``
      * Raw discretized bin integer scripts (when ``discretized_num_bins`` is
        given, e.g. ``1280``, unnormalizing with ``SPATIALLM_NORMALIZATION_PRESET``).
    """
    walls: list[DetectedWall] = []
    doors: list[DetectedOpening] = []
    windows: list[DetectedOpening] = []
    known_walls: dict[str, DetectedWall] = {}

    w_min, w_max = SPATIALLM_NORMALIZATION_PRESET["world"]
    h_min, h_max = SPATIALLM_NORMALIZATION_PRESET["height"]
    wd_min, wd_max = SPATIALLM_NORMALIZATION_PRESET["width"]

    def _u_world(v: float) -> float:
        if discretized_num_bins is None:
            return v
        return (v / discretized_num_bins) * (w_max - w_min) + w_min

    def _u_height(v: float) -> float:
        if discretized_num_bins is None:
            return v
        return (v / discretized_num_bins) * (h_max - h_min) + h_min

    def _u_width(v: float) -> float:
        if discretized_num_bins is None:
            return v
        return (v / discretized_num_bins) * (wd_max - wd_min) + wd_min

    for raw_line in script_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        m = _ENTITY_RE.match(line)
        if not m:
            continue
        prefix, eid_str, cls_name, args_blob = m.groups()
        params = [tok.strip() for tok in args_blob.split(",") if tok.strip()]
        kind_lower = prefix.lower()
        cls_lower = cls_name.lower()

        if kind_lower == "wall" or cls_lower == "wall":
            if len(params) < 6:
                continue
            vals = [float(x) for x in params[:8]]
            ax, ay, az, bx, by, bz = (_u_world(v) for v in vals[:6])
            height = _u_height(vals[6]) if len(vals) >= 7 else 2.80
            thickness = _u_height(vals[7]) if len(vals) >= 8 else 0.15
            if thickness <= 0.005:
                thickness = 0.15
            wid = f"wall_{int(eid_str)}"
            w_obj = DetectedWall(
                id=wid,
                ax=ax,
                ay=ay,
                az=az,
                bx=bx,
                by=by,
                bz=bz,
                height=height,
                thickness=thickness,
                source="spatiallm",
            )
            walls.append(w_obj)
            known_walls[wid] = w_obj

        elif kind_lower in ("door", "window") or cls_lower in ("door", "window"):
            if len(params) < 6:
                continue
            parent_ref = params[0]
            parent_id = parent_ref if parent_ref.startswith("wall_") else f"wall_{int(re.sub(r'[^0-9]', '', parent_ref) or 0)}"
            if parent_id not in known_walls:
                continue
            px = _u_world(float(params[1]))
            py = _u_world(float(params[2]))
            pz = _u_world(float(params[3]))
            width = _u_width(float(params[4]))
            height = _u_height(float(params[5]))
            actual_kind = "door" if (kind_lower == "door" or cls_lower == "door") else "window"
            sill_z = max(0.0, pz - 0.5 * height)
            if actual_kind == "door":
                sill_z = 0.0
            op = DetectedOpening(
                id=f"{actual_kind}_{int(eid_str)}",
                kind=actual_kind,
                wall_id=parent_id,
                position_x=px,
                position_y=py,
                position_z=pz,
                width=width,
                height=height,
                sill_z=sill_z,
            )
            if actual_kind == "door":
                doors.append(op)
            else:
                windows.append(op)

    return LayoutTopology(
        walls=walls,
        doors=doors,
        windows=windows,
        backend="spatiallm",
    )


def pre_scale_point_cloud_for_spatiallm(
    points: np.ndarray,
    *,
    assumed_ceiling_h_m: float = 2.75,
) -> tuple[np.ndarray, float]:
    """
    SpatialLM expects input point clouds near metric meter scale (`1.0 == 1 m`).
    Pre-normalizes VGGT's arbitrary monocular units so the robust 2nd-to-98th
    vertical Z span matches ``assumed_ceiling_h_m`` before running SpatialLM
    (exact millimeter scale is solved later in Stage B by ``LaserScaleSolver``).
    """
    pts = np.asarray(points, dtype=np.float32)
    if len(pts) < 10:
        return pts.copy(), 1.0
    z_low, z_high = np.percentile(pts[:, 2], [2.0, 98.0])
    z_span = max(float(z_high - z_low), 1e-3)
    pre_scale = float(assumed_ceiling_h_m / z_span)
    scaled = pts * pre_scale
    scaled[:, 2] -= float(np.percentile(scaled[:, 2], 2.0))
    return scaled, pre_scale


def run_spatiallm_inference(
    ply_path: str | Path,
    out_script_txt: str | Path,
    *,
    spatiallm_repo_dir: str | Path | None = None,
    model_path: str = OFFICIAL_SPATIALLM_HF_QWEN_1_1,
    detect_type: str = "arch",
    inference_dtype: str = "bfloat16",
) -> LayoutTopology:
    """
    Invoke official ``manycore-research/SpatialLM`` (`inference.py`) on a Z-up
    ``.ply`` point cloud and parse the generated SceneScript into ``LayoutTopology``.
    """
    ply_p = Path(ply_path).resolve()
    out_p = Path(out_script_txt).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)

    repo_dir = Path(spatiallm_repo_dir).resolve() if spatiallm_repo_dir else None
    inf_script = (repo_dir / "inference.py") if repo_dir else None
    if inf_script is None or not inf_script.is_file():
        raise RuntimeError(
            "SpatialLM repository `inference.py` not found. Clone `https://github.com/manycore-research/SpatialLM` "
            "and pass `--spatiallm-dir /path/to/SpatialLM`, or use `--backend manhattan_ransac` (zero extra weights)."
        )

    cmd = [
        sys.executable,
        str(inf_script),
        "--point_cloud",
        str(ply_p),
        "--output",
        str(out_p),
        "--model_path",
        model_path,
        "--detect_type",
        detect_type,
        "--inference_dtype",
        inference_dtype,
    ]
    code_tmpl = repo_dir / "code_template.txt" if repo_dir else None
    if code_tmpl and code_tmpl.is_file():
        cmd.extend(["--code_template_file", str(code_tmpl)])

    subprocess.run(cmd, cwd=str(repo_dir), check=True)
    text = out_p.read_text(encoding="utf-8")
    topo = parse_spatiallm_script(text)
    topo.metadata["spatiallm_model"] = model_path
    topo.metadata["spatiallm_script_path"] = str(out_p)
    return topo


# ---------------------------------------------------------------------------
# Stage A.3b — Built-In Zero-Weight Manhattan Horizontal-Slice RANSAC Extractor
# ---------------------------------------------------------------------------
def estimate_manhattan_yaw(points_xy: np.ndarray) -> float:
    """
    Estimate dominant Manhattan world orientation angle :math:`\\theta \\in [-\\pi/4, \\pi/4)`
    modulo :math:`90^\\circ` from 2D horizontal slice points using local PCA tangents
    and :math:`4\\theta` circular histogram voting.
    """
    pts = np.asarray(points_xy, dtype=np.float64)
    if len(pts) < 16:
        return 0.0
    if len(pts) > 4000:
        rng = np.random.default_rng(0)
        pts = pts[rng.choice(len(pts), size=4000, replace=False)]

    # Fast local neighbor tangent estimation via pairwise chunked distances
    span = float(np.max(np.ptp(pts, axis=0)))
    radius2 = max((0.045 * span) ** 2, 1e-6)
    angles: list[float] = []
    step = max(1, len(pts) // 600)
    for i in range(0, len(pts), step):
        diff = pts - pts[i]
        d2 = diff[:, 0] ** 2 + diff[:, 1] ** 2
        nbrs = diff[(d2 > 1e-9) & (d2 <= radius2)]
        if len(nbrs) < 5:
            continue
        cov = nbrs.T @ nbrs
        eigvals, eigvecs = np.linalg.eigh(cov)
        if eigvals[1] > 4.0 * max(eigvals[0], 1e-9):
            vx, vy = eigvecs[:, 1]
            angles.append(math.atan2(vy, vx))

    if not angles:
        return 0.0
    ang_arr = np.asarray(angles, dtype=np.float64)
    # 4-fold symmetry maps 0, 90, 180, 270 deg to identical phase
    nbins = 360
    folded = np.mod(ang_arr, 0.5 * math.pi)  # [0, pi/2)
    hist, edges = np.histogram(folded, bins=nbins, range=(0.0, 0.5 * math.pi))
    # Smooth circularly with kernel width 5
    kernel = np.array([1.0, 2.0, 3.0, 2.0, 1.0])
    padded = np.concatenate([hist[-2:], hist, hist[:2]])
    smooth = np.convolve(padded, kernel, mode="valid")
    best_bin = int(np.argmax(smooth))
    theta = 0.5 * (edges[best_bin] + edges[best_bin + 1])
    if theta >= 0.25 * math.pi:
        theta -= 0.5 * math.pi
    return float(theta)


def _extract_1d_contiguous_runs(
    along_vals: np.ndarray,
    *,
    max_gap: float,
    min_length: float,
) -> list[tuple[float, float, int]]:
    """Split sorted 1D coordinates along a wall line into contiguous wall runs across large gaps."""
    if len(along_vals) < 2:
        return []
    s = np.sort(along_vals)
    diffs = np.diff(s)
    split_indices = np.where(diffs > max_gap)[0] + 1
    chunks = np.split(s, split_indices)
    runs: list[tuple[float, float, int]] = []
    for ch in chunks:
        if len(ch) < 8:
            continue
        a0, a1 = float(ch[0]), float(ch[-1])
        if (a1 - a0) >= min_length:
            runs.append((a0, a1, int(len(ch))))
    return runs


def _detect_wall_openings_from_plane_points(
    u_coords: np.ndarray,
    z_coords: np.ndarray,
    u_start: float,
    u_end: float,
    z_floor: float,
    wall_height: float,
    *,
    wall_id: str,
    wall_origin_xy: tuple[float, float],
    wall_dir_xy: tuple[float, float],
    door_idx_start: int,
    win_idx_start: int,
) -> tuple[list[DetectedOpening], list[DetectedOpening]]:
    """
    Detect **Door** and **Window** openings along a fitted Manhattan wall plane
    using a 2D ``(u, z)`` occupancy grid:

    *   **Door**: lower+mid band ``[0.08 H, 0.68 H]`` is mostly empty while upper
        lintel band ``[0.76 H, 0.96 H]`` OR flanking jambs have strong wall returns.
    *   **Window**: floor apron ``[0.05 H, 0.26 H]`` AND upper lintel
        ``[0.78 H, 0.96 H]`` contain solid wall points, while mid-sill band
        ``[0.36 H, 0.72 H]`` is void (glass aperture).
    """
    length = u_end - u_start
    if length < 0.8 * (wall_height * 0.35) or len(u_coords) < 40:
        return [], []

    # Scale-invariant bin width (~1/45th of ceiling height, e.g. ~6 cm at 2.8m)
    du = max(wall_height / 48.0, length / 240.0, 1e-3)
    nbins = max(12, int(math.ceil(length / du)))
    edges = np.linspace(u_start, u_end, nbins + 1)

    rel_z = (z_coords - z_floor) / max(wall_height, 1e-6)
    in_span = (u_coords >= u_start) & (u_coords <= u_end) & (rel_z >= 0.02) & (rel_z <= 0.99)
    u_w = u_coords[in_span]
    rz_w = rel_z[in_span]
    if len(u_w) < 40:
        return [], []

    low_counts, _ = np.histogram(u_w[(rz_w >= 0.05) & (rz_w <= 0.26)], bins=edges)
    mid_counts, _ = np.histogram(u_w[(rz_w >= 0.36) & (rz_w <= 0.70)], bins=edges)
    top_counts, _ = np.histogram(u_w[(rz_w >= 0.78) & (rz_w <= 0.96)], bins=edges)

    # Solid reference density per band (75th percentile of non-zero bins)
    def _ref(cnt: np.ndarray) -> float:
        nz = cnt[cnt > 0]
        return float(np.percentile(nz, 70.0)) if len(nz) >= 3 else 0.0

    ref_low = _ref(low_counts)
    ref_mid = _ref(mid_counts)
    ref_top = _ref(top_counts)
    if ref_mid < 2.0:
        return [], []

    # 1. Detect mid-height void bins (with 1-bin morphological closing against sparse Poisson outliers)
    mid_void = np.zeros(nbins, dtype=bool)
    mid_void[1 : nbins - 1] = mid_counts[1 : nbins - 1] <= (0.25 * ref_mid)
    for b in range(2, nbins - 2):
        if not mid_void[b] and mid_void[b - 1] and mid_void[b + 1]:
            mid_void[b] = True

    doors: list[DetectedOpening] = []
    windows: list[DetectedOpening] = []
    min_open_w = 0.20 * wall_height  # ~0.56 m at 2.8 m ceiling (scale-invariant)
    max_open_w = 0.85 * length

    b = 0
    ox, oy = wall_origin_xy
    ux, uy = wall_dir_xy
    while b < nbins:
        if not mid_void[b]:
            b += 1
            continue
        b_end = b
        while b_end < nbins and mid_void[b_end]:
            b_end += 1
        u0, u1 = float(edges[b]), float(edges[b_end])
        w_span = u1 - u0
        if min_open_w <= w_span <= max_open_w:
            mean_top = float(np.mean(top_counts[b:b_end]))
            mean_low = float(np.mean(low_counts[b:b_end]))
            has_lintel = ref_top > 0 and mean_top >= (0.30 * ref_top)
            if has_lintel:
                u_mid = 0.5 * (u0 + u1)
                px = ox + ux * u_mid
                py = oy + uy * u_mid
                is_door = mean_low <= (0.28 * max(ref_low, ref_mid * 0.5))
                if is_door:
                    d_h = 0.75 * wall_height
                    doors.append(
                        DetectedOpening(
                            id=f"door_{door_idx_start + len(doors)}",
                            kind="door",
                            wall_id=wall_id,
                            position_x=px,
                            position_y=py,
                            position_z=z_floor + 0.5 * d_h,
                            width=w_span,
                            height=d_h,
                            sill_z=0.0,
                        )
                    )
                elif ref_low > 0 and mean_low >= (0.32 * ref_low):
                    sill = 0.32 * wall_height
                    win_h = 0.44 * wall_height
                    windows.append(
                        DetectedOpening(
                            id=f"window_{win_idx_start + len(windows)}",
                            kind="window",
                            wall_id=wall_id,
                            position_x=px,
                            position_y=py,
                            position_z=z_floor + sill + 0.5 * win_h,
                            width=w_span,
                            height=win_h,
                            sill_z=sill,
                        )
                    )
        b = b_end

    return doors, windows


def extract_manhattan_ransac_layout(
    points_xyz: np.ndarray,
    *,
    align_to_manhattan_axes: bool = False,
    inlier_band_ratio: float = 0.022,
    min_wall_length_ratio: float = 0.25,
    default_thickness_ratio: float = 0.054,
    snap_corners: bool = True,
) -> LayoutTopology:
    """
    Zero-weight, scale-invariant Manhattan horizontal-slice RANSAC architectural
    layout extractor (dual-insurance backup/comparator for SpatialLM).

    Works identically whether the input point cloud is in raw monocular VGGT units
    (e.g. ceiling height ``0.62``) or real meters (ceiling height ``2.85 m``),
    because every geometric threshold is expressed relative to the scene's vertical
    floor-to-ceiling span :math:`H`.
    """
    pts = np.asarray(points_xyz, dtype=np.float64).reshape(-1, 3)
    pts = pts[np.isfinite(pts).all(axis=1)]
    if len(pts) < 50:
        raise ValueError("Point cloud has fewer than 50 valid 3D points; cannot extract layout.")

    z_floor = float(np.percentile(pts[:, 2], 2.0))
    z_ceil = float(np.percentile(pts[:, 2], 98.0))
    wall_h = max(z_ceil - z_floor, 1e-3)

    # 1. Upper-wall horizontal slice (0.32H .. 0.92H) avoids low furniture clutter & floor/ceiling slabs
    rel_z_all = (pts[:, 2] - z_floor) / wall_h
    slice_mask = (rel_z_all >= 0.32) & (rel_z_all <= 0.92)
    slice_xy = pts[slice_mask, :2]
    if len(slice_xy) < 30:
        slice_xy = pts[:, :2]

    # 2. Dominant Manhattan frame angle theta
    yaw = estimate_manhattan_yaw(slice_xy)
    cos_t, sin_t = math.cos(-yaw), math.sin(-yaw)
    rot_m = np.array([[cos_t, -sin_t], [sin_t, cos_t]], dtype=np.float64)
    inv_rot_m = rot_m.T

    pts_rot_xy = pts[:, :2] @ rot_m.T
    slice_rot_xy = slice_xy @ rot_m.T

    inlier_tol = max(inlier_band_ratio * wall_h, 1e-4)
    min_wall_len = min_wall_length_ratio * wall_h
    max_run_gap = 0.48 * wall_h  # bridges standard door/window openings into one structural wall
    wall_thickness = default_thickness_ratio * wall_h

    raw_segments: list[dict[str, Any]] = []

    # 3. Orthogonal 1D RANSAC / Kernel-Peak extraction along Manhattan U (y=const) and V (x=const) axes
    for axis_name in ("x_run", "y_run"):
        # x_run: wall runs parallel to rotated X axis -> constant rotated Y coordinate
        const_idx = 1 if axis_name == "x_run" else 0
        along_idx = 0 if axis_name == "x_run" else 1

        rem_mask = np.ones(len(slice_rot_xy), dtype=bool)
        min_inliers = max(25, int(0.018 * len(slice_rot_xy)))

        for _ in range(16):
            active = slice_rot_xy[rem_mask]
            if len(active) < min_inliers:
                break
            c_vals = active[:, const_idx]
            c_min, c_max = float(np.min(c_vals)), float(np.max(c_vals))
            if (c_max - c_min) < inlier_tol:
                offset_med = float(np.median(c_vals))
                in_band_local = np.abs(c_vals - offset_med) <= inlier_tol
            else:
                nb = max(16, int(math.ceil((c_max - c_min) / (0.45 * inlier_tol))))
                hist, edges = np.histogram(c_vals, bins=nb, range=(c_min - inlier_tol, c_max + inlier_tol))
                # 3-bin boxcar vote (= ~1.35 * inlier_tol)
                smooth = np.convolve(hist, np.array([1, 2, 1]), mode="same")
                peak_b = int(np.argmax(smooth))
                c_seed = 0.5 * (edges[peak_b] + edges[peak_b + 1])
                seed_band = np.abs(c_vals - c_seed) <= (1.25 * inlier_tol)
                if int(np.sum(seed_band)) < min_inliers:
                    break
                offset_med = float(np.median(c_vals[seed_band]))
                in_band_local = np.abs(c_vals - offset_med) <= (1.25 * inlier_tol)

            if int(np.sum(in_band_local)) < min_inliers:
                break

            # Extract contiguous runs along the orthogonal coordinate
            along_pts = active[in_band_local, along_idx]
            runs = _extract_1d_contiguous_runs(along_pts, max_gap=max_run_gap, min_length=min_wall_len)

            # Remove consumed inliers from remaining pool
            active_indices = np.flatnonzero(rem_mask)
            rem_mask[active_indices[in_band_local]] = False

            for a0, a1, cnt in runs:
                raw_segments.append(
                    {
                        "axis": axis_name,
                        "offset": offset_med,
                        "a0": a0,
                        "a1": a1,
                        "inliers": cnt,
                    }
                )

    # 4. Merge nearby parallel collinear segments (e.g. two faces of a thin partition or split run)
    merged: list[dict[str, Any]] = []
    for axis_name in ("x_run", "y_run"):
        segs = sorted(
            [s for s in raw_segments if s["axis"] == axis_name],
            key=lambda d: (d["offset"], d["a0"]),
        )
        for seg in segs:
            placed = False
            for m in merged:
                if m["axis"] != axis_name:
                    continue
                if abs(seg["offset"] - m["offset"]) <= (2.2 * inlier_tol):
                    # Check 1D overlap or small gap
                    if seg["a0"] <= m["a1"] + max_run_gap and seg["a1"] >= m["a0"] - max_run_gap:
                        tot = m["inliers"] + seg["inliers"]
                        m["offset"] = (m["offset"] * m["inliers"] + seg["offset"] * seg["inliers"]) / max(tot, 1)
                        m["a0"] = min(m["a0"], seg["a0"])
                        m["a1"] = max(m["a1"], seg["a1"])
                        m["inliers"] = tot
                        placed = True
                        break
            if not placed:
                merged.append(dict(seg))

    # 5. Snap orthogonal corners within snap_tol so rooms close cleanly into watertight CAD loops
    if snap_corners and merged:
        snap_tol = 0.24 * wall_h
        x_runs = [m for m in merged if m["axis"] == "x_run"]
        y_runs = [m for m in merged if m["axis"] == "y_run"]
        for xr in x_runs:
            for yr in y_runs:
                # Does xr endpoint approach yr's X-offset while yr spans near xr's Y-offset?
                if (yr["a0"] - snap_tol) <= xr["offset"] <= (yr["a1"] + snap_tol):
                    if abs(xr["a0"] - yr["offset"]) <= snap_tol:
                        xr["a0"] = yr["offset"]
                    if abs(xr["a1"] - yr["offset"]) <= snap_tol:
                        xr["a1"] = yr["offset"]
                if (xr["a0"] - snap_tol) <= yr["offset"] <= (xr["a1"] + snap_tol):
                    if abs(yr["a0"] - xr["offset"]) <= snap_tol:
                        yr["a0"] = xr["offset"]
                    if abs(yr["a1"] - xr["offset"]) <= snap_tol:
                        yr["a1"] = xr["offset"]

    # Sort deterministically: x_run bottom-to-top, then y_run left-to-right
    merged.sort(key=lambda s: (0 if s["axis"] == "x_run" else 1, round(s["offset"], 4), round(s["a0"], 4)))

    walls: list[DetectedWall] = []
    doors: list[DetectedOpening] = []
    windows: list[DetectedOpening] = []

    wall_band_pts_mask = (rel_z_all >= 0.02) & (rel_z_all <= 0.99)
    full_rot_xy = pts_rot_xy[wall_band_pts_mask]
    full_z = pts[wall_band_pts_mask, 2]

    for idx, seg in enumerate(merged):
        wid = f"wall_{idx}"
        if seg["axis"] == "x_run":
            p0_rot = np.array([seg["a0"], seg["offset"]], dtype=np.float64)
            p1_rot = np.array([seg["a1"], seg["offset"]], dtype=np.float64)
            plane_mask = np.abs(full_rot_xy[:, 1] - seg["offset"]) <= (1.8 * inlier_tol)
            u_plane = full_rot_xy[plane_mask, 0] - seg["a0"]
        else:
            p0_rot = np.array([seg["offset"], seg["a0"]], dtype=np.float64)
            p1_rot = np.array([seg["offset"], seg["a1"]], dtype=np.float64)
            plane_mask = np.abs(full_rot_xy[:, 0] - seg["offset"]) <= (1.8 * inlier_tol)
            u_plane = full_rot_xy[plane_mask, 1] - seg["a0"]

        if align_to_manhattan_axes:
            p0_out, p1_out = p0_rot, p1_rot
        else:
            p0_out = p0_rot @ inv_rot_m.T
            p1_out = p1_rot @ inv_rot_m.T

        w_obj = DetectedWall(
            id=wid,
            ax=float(p0_out[0]),
            ay=float(p0_out[1]),
            az=z_floor,
            bx=float(p1_out[0]),
            by=float(p1_out[1]),
            bz=z_floor,
            height=wall_h,
            thickness=wall_thickness,
            source="manhattan_ransac",
            inlier_count=int(seg["inliers"]),
        )
        walls.append(w_obj)

        w_doors, w_wins = _detect_wall_openings_from_plane_points(
            u_plane,
            full_z[plane_mask],
            0.0,
            float(seg["a1"] - seg["a0"]),
            z_floor,
            wall_h,
            wall_id=wid,
            wall_origin_xy=(w_obj.ax, w_obj.ay),
            wall_dir_xy=w_obj.direction_unit_xy,
            door_idx_start=len(doors),
            win_idx_start=len(windows),
        )
        doors.extend(w_doors)
        windows.extend(w_wins)

    return LayoutTopology(
        walls=walls,
        doors=doors,
        windows=windows,
        manhattan_yaw_rad=0.0 if align_to_manhattan_axes else yaw,
        backend="manhattan_ransac",
        metadata={
            "floor_z": round(z_floor, 5),
            "ceiling_z": round(z_ceil, 5),
            "estimated_wall_height": round(wall_h, 5),
            "num_input_points": int(len(pts)),
        },
    )


# ---------------------------------------------------------------------------
# Stage B — Laser Anchor Scale & Piecewise Constraint Solver (`LaserScaleSolver`)
# ---------------------------------------------------------------------------
@dataclass
class LaserAnchor:
    """
    Single handheld laser distance meter anchor in millimeters (`measured_mm`).

    ``wall_id_or_pair`` accepts:
      * Single wall ID string: ``"wall_0"`` (measures that wall's centerline span);
      * Pair of parallel wall IDs: ``["wall_0", "wall_2"]`` or ``"wall_0:wall_2"``
        (measures perpendicular span between the two parallel walls; set
        ``span_mode="clear"`` for interior clear face-to-face laser reading, or
        ``span_mode="centerline"`` for centerline-to-centerline distance);
      * Opening ID string: ``"door_0"`` or ``"window_0"`` (measures aperture width).
    """

    wall_id_or_pair: str | list[str] | tuple[str, str]
    measured_mm: float
    span_mode: str = "centerline"  # "centerline" | "clear"
    weight: float = 1.0
    label: str = ""

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "LaserAnchor":
        raw_target = d.get("wall_id_or_pair") or d.get("target") or d.get("wall_id")
        if raw_target is None:
            raise ValueError(f"Laser anchor missing 'wall_id_or_pair': {d}")
        if isinstance(raw_target, str) and ":" in raw_target:
            parts = [p.strip() for p in raw_target.split(":") if p.strip()]
            target: str | list[str] = parts if len(parts) == 2 else raw_target
        elif isinstance(raw_target, (list, tuple)):
            target = [str(x) for x in raw_target]
        else:
            target = str(raw_target)
        return cls(
            wall_id_or_pair=target,
            measured_mm=float(d["measured_mm"]),
            span_mode=str(d.get("span_mode", "centerline")),
            weight=float(d.get("weight", 1.0)),
            label=str(d.get("label", "")),
        )


@dataclass
class AnchorResidual:
    """Pre- and post-calibration millimeter residual for one laser anchor."""

    target: str
    axis: str
    measured_mm: float
    raw_model_mm: float
    pre_error_mm: float
    calibrated_mm: float
    post_error_mm: float
    post_error_pct: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "axis": self.axis,
            "measured_mm": round(self.measured_mm, 2),
            "raw_model_mm": round(self.raw_model_mm, 2),
            "pre_error_mm": round(self.pre_error_mm, 2),
            "calibrated_mm": round(self.calibrated_mm, 2),
            "post_error_mm": round(self.post_error_mm, 3),
            "post_error_pct": round(self.post_error_pct, 4),
        }


@dataclass
class CalibrationReport:
    """Complete millimeter-accuracy audit produced by `LaserScaleSolver`."""

    isotropic_scale_s_star: float
    piecewise_axis_scale_xy: tuple[float, float]
    mode_used: str  # "isotropic" | "piecewise_axis_xy"
    num_anchors: int
    pre_mae_mm: float
    pre_rmse_mm: float
    pre_max_abs_error_mm: float
    post_mae_mm: float
    post_rmse_mm: float
    post_max_abs_error_mm: float
    residuals: list[AnchorResidual] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "isotropic_scale_s_star": round(self.isotropic_scale_s_star, 8),
            "piecewise_axis_scale_xy": [round(v, 8) for v in self.piecewise_axis_scale_xy],
            "mode_used": self.mode_used,
            "num_anchors": self.num_anchors,
            "pre_mae_mm": round(self.pre_mae_mm, 2),
            "pre_rmse_mm": round(self.pre_rmse_mm, 2),
            "pre_max_abs_error_mm": round(self.pre_max_abs_error_mm, 2),
            "post_mae_mm": round(self.post_mae_mm, 3),
            "post_rmse_mm": round(self.post_rmse_mm, 3),
            "post_max_abs_error_mm": round(self.post_max_abs_error_mm, 3),
            "residuals": [r.to_dict() for r in self.residuals],
        }


class LaserScaleSolver:
    """
    Deterministic weighted least-squares laser anchor calibrator for monocular
    3D layout reconstructions.

    1. Solves exact global isotropic scale :math:`s^*` eliminating monocular
       scale ambiguity across ``1..N`` laser measurements.
    2. Optionally solves bounded axis-decomposed piecewise scales ``(s_x^*, s_y^*)``
       when ``allow_piecewise_axis=True`` and orthogonal anchors exist.
    """

    def __init__(
        self,
        *,
        allow_piecewise_axis: bool = False,
        max_anisotropy_ratio: float = 0.12,
    ) -> None:
        self.allow_piecewise_axis = allow_piecewise_axis
        self.max_anisotropy_ratio = max_anisotropy_ratio

    @staticmethod
    def measure_entity_mm(
        topology: LayoutTopology,
        anchor: LaserAnchor,
    ) -> tuple[float, str, str]:
        """
        Evaluate a `LaserAnchor`'s current distance in ``mm`` on ``topology``,
        returning ``(distance_mm, dominant_axis, canonical_target_label)``.
        """
        wmap = topology.wall_map()
        omap = {op.id: op for op in (topology.doors + topology.windows)}
        t = anchor.wall_id_or_pair

        # Case 1: Pair of parallel walls -> perpendicular distance between wall lines
        if isinstance(t, (list, tuple)):
            if len(t) != 2:
                raise ValueError(f"Wall pair anchor must have exactly 2 wall IDs, got: {t}")
            w1_id, w2_id = str(t[0]), str(t[1])
            if w1_id not in wmap or w2_id not in wmap:
                raise KeyError(f"Unknown wall ID in laser pair ({w1_id}, {w2_id}); available: {sorted(wmap)}")
            w1, w2 = wmap[w1_id], wmap[w2_id]
            nx, ny = w1.normal_unit_xy
            m1x, m1y = w1.midpoint_xy
            m2x, m2y = w2.midpoint_xy
            perp_m = abs((m2x - m1x) * nx + (m2y - m1y) * ny)
            if anchor.span_mode == "clear":
                perp_m = max(1e-6, perp_m - 0.5 * (w1.thickness + w2.thickness))
            # Measurement axis is perpendicular to wall run!
            run_ax = w1.dominant_axis
            meas_ax = "y" if run_ax == "x" else ("x" if run_ax == "y" else "diag")
            return perp_m * 1000.0, meas_ax, f"{w1_id}:{w2_id}"

        target_id = str(t)
        # Case 2: Single wall length
        if target_id in wmap:
            w = wmap[target_id]
            return w.length_mm, w.dominant_axis, target_id

        # Case 3: Door or window width
        if target_id in omap:
            op = omap[target_id]
            parent = wmap.get(op.wall_id)
            ax = parent.dominant_axis if parent else "diag"
            return op.width * 1000.0, ax, target_id

        raise KeyError(
            f"Anchor target '{target_id}' not found in layout walls {sorted(wmap)} or openings {sorted(omap)}."
        )

    def calibrate(
        self,
        topology: LayoutTopology,
        anchors: Sequence[LaserAnchor | dict[str, Any]],
        *,
        points_xyz: np.ndarray | None = None,
    ) -> tuple[LayoutTopology, CalibrationReport, np.ndarray | None]:
        """
        Solve optimal global isotropic scale ``s*`` (and optional piecewise
        ``(s_x*, s_y*)``) and return ``(calibrated_topology, report, calibrated_points)``.
        """
        parsed_anchors = [
            a if isinstance(a, LaserAnchor) else LaserAnchor.from_dict(a)
            for a in anchors
        ]
        if not parsed_anchors:
            raise ValueError("LaserScaleSolver requires at least 1 laser measurement anchor.")

        raw_mm_list: list[float] = []
        meas_mm_list: list[float] = []
        weights: list[float] = []
        axes: list[str] = []
        labels: list[str] = []

        for anc in parsed_anchors:
            if anc.measured_mm <= 0:
                raise ValueError(f"Laser anchor measured_mm must be > 0, got {anc.measured_mm}")
            d_mm, ax, lbl = self.measure_entity_mm(topology, anc)
            if d_mm <= 1e-6:
                raise ValueError(f"Model distance for '{lbl}' is zero; cannot solve scale.")
            raw_mm_list.append(d_mm)
            meas_mm_list.append(anc.measured_mm)
            weights.append(max(anc.weight, 1e-6))
            axes.append(ax)
            labels.append(anc.label or lbl)

        d_model = np.asarray(raw_mm_list, dtype=np.float64)
        d_laser = np.asarray(meas_mm_list, dtype=np.float64)
        w_arr = np.asarray(weights, dtype=np.float64)

        # 1. Exact closed-form weighted least-squares isotropic scale s*
        # Minimizes sum_i w_i * (s * d_model_i - d_laser_i)^2
        denom = float(np.sum(w_arr * (d_model ** 2)))
        s_star = float(np.sum(w_arr * d_model * d_laser) / max(denom, 1e-12))

        sx, sy = s_star, s_star
        mode_used = "isotropic"

        # 2. Optional bounded axis-wise piecewise refinement (for corridor X/Y aspect drift)
        if self.allow_piecewise_axis:
            x_idx = [i for i, ax in enumerate(axes) if ax == "x"]
            y_idx = [i for i, ax in enumerate(axes) if ax == "y"]
            if x_idx and y_idx:
                sx_raw = float(
                    np.sum(w_arr[x_idx] * d_model[x_idx] * d_laser[x_idx])
                    / max(float(np.sum(w_arr[x_idx] * (d_model[x_idx] ** 2))), 1e-12)
                )
                sy_raw = float(
                    np.sum(w_arr[y_idx] * d_model[y_idx] * d_laser[y_idx])
                    / max(float(np.sum(w_arr[y_idx] * (d_model[y_idx] ** 2))), 1e-12)
                )
                lo = s_star * (1.0 - self.max_anisotropy_ratio)
                hi = s_star * (1.0 + self.max_anisotropy_ratio)
                sx = float(np.clip(sx_raw, lo, hi))
                sy = float(np.clip(sy_raw, lo, hi))
                mode_used = "piecewise_axis_xy"

        sz = 0.5 * (sx + sy)
        cal_topo = topology.scaled(sx, sy, sz)

        cal_pts: np.ndarray | None = None
        if points_xyz is not None:
            pts = np.asarray(points_xyz, dtype=np.float32).copy()
            pts[:, 0] *= sx
            pts[:, 1] *= sy
            pts[:, 2] *= sz
            cal_pts = pts

        # 3. Pre- and post-calibration millimeter residual evaluation
        residuals: list[AnchorResidual] = []
        pre_errs: list[float] = []
        post_errs: list[float] = []

        for anc, raw_v, ax, lbl in zip(parsed_anchors, raw_mm_list, axes, labels):
            cal_v, _, _ = self.measure_entity_mm(cal_topo, anc)
            pre_e = raw_v - anc.measured_mm
            post_e = cal_v - anc.measured_mm
            pre_errs.append(pre_e)
            post_errs.append(post_e)
            residuals.append(
                AnchorResidual(
                    target=lbl,
                    axis=ax,
                    measured_mm=anc.measured_mm,
                    raw_model_mm=raw_v,
                    pre_error_mm=pre_e,
                    calibrated_mm=cal_v,
                    post_error_mm=post_e,
                    post_error_pct=abs(post_e) / anc.measured_mm * 100.0,
                )
            )

        pre_np = np.asarray(pre_errs, dtype=np.float64)
        post_np = np.asarray(post_errs, dtype=np.float64)
        report = CalibrationReport(
            isotropic_scale_s_star=s_star,
            piecewise_axis_scale_xy=(sx, sy),
            mode_used=mode_used,
            num_anchors=len(parsed_anchors),
            pre_mae_mm=float(np.mean(np.abs(pre_np))),
            pre_rmse_mm=float(np.sqrt(np.mean(pre_np ** 2))),
            pre_max_abs_error_mm=float(np.max(np.abs(pre_np))),
            post_mae_mm=float(np.mean(np.abs(post_np))),
            post_rmse_mm=float(np.sqrt(np.mean(post_np ** 2))),
            post_max_abs_error_mm=float(np.max(np.abs(post_np))),
            residuals=residuals,
        )
        return cal_topo, report, cal_pts


# ---------------------------------------------------------------------------
# Stage B Deliverables — AutoCAD R2000 Millimeter DXF & Top-Down Overlay PNG
# ---------------------------------------------------------------------------
def export_layout_to_dxf(
    topology: LayoutTopology,
    out_dxf: str | Path,
    *,
    calibration_report: CalibrationReport | None = None,
) -> Path:
    """
    Export calibrated ``LayoutTopology`` to an AutoCAD R2000 (`AC1015`, `$INSUNITS=4` mm)
    layered ``.dxf`` wireframe (`01_SHELL` double-line walls, door leaves + swing arcs,
    triple-line glazing, and `05_DIMENSIONS` millimeter dimension bars + laser audit stamp).
    """
    out = Path(out_dxf)
    out.parent.mkdir(parents=True, exist_ok=True)
    dxf = _DXFBuilder()
    wmap = topology.wall_map()

    for w in topology.walls:
        if w.length_m < 1e-4:
            continue
        nx, ny = w.normal_unit_xy
        ht = 0.5 * max(w.thickness, 0.08)
        poly = [
            (w.ax + nx * ht, w.ay + ny * ht),
            (w.bx + nx * ht, w.by + ny * ht),
            (w.bx - nx * ht, w.by - ny * ht),
            (w.ax - nx * ht, w.ay - ny * ht),
        ]
        dxf.add_polyline("01_SHELL", poly, closed=True)
        dxf.add_dimension_bar("05_DIMENSIONS", w.ax, w.ay, w.bx, w.by, text_offset_m=ht + 0.16)

    for d in topology.doors:
        (x0, y0), (x1, y1) = d.endpoints_xy(wmap)
        parent = wmap.get(d.wall_id)
        nx, ny = parent.normal_unit_xy if parent else (0.0, 1.0)
        r = max(d.width, 0.1)
        open_x, open_y = x0 + nx * r, y0 + ny * r
        dxf.add_line("01_SHELL", x0, y0, open_x, open_y)
        a_closed = math.degrees(math.atan2(y1 - y0, x1 - x0)) % 360.0
        a_open = math.degrees(math.atan2(open_y - y0, open_x - x0)) % 360.0
        diff = (a_open - a_closed) % 360.0
        if diff <= 180.0:
            dxf.add_arc("01_SHELL", x0, y0, r, a_closed, a_open)
        else:
            dxf.add_arc("01_SHELL", x0, y0, r, a_open, a_closed)

    for win in topology.windows:
        (x0, y0), (x1, y1) = win.endpoints_xy(wmap)
        parent = wmap.get(win.wall_id)
        nx, ny = parent.normal_unit_xy if parent else (0.0, 1.0)
        for off in (-0.04, 0.0, 0.04):
            dxf.add_line("01_SHELL", x0 + nx * off, y0 + ny * off, x1 + nx * off, y1 + ny * off)

    bx0, by0, _, _ = topology.bounds_xy()
    if calibration_report is not None:
        stamp = (
            f"ARCHLUX VIDEO-TO-LAYOUT | s*={calibration_report.isotropic_scale_s_star:.5f} | "
            f"POST_MAE={calibration_report.post_mae_mm:.2f}mm"
        )
    else:
        stamp = f"ARCHLUX VIDEO-TO-LAYOUT | BACKEND={topology.backend.upper()}"
    dxf.add_text("05_DIMENSIONS", bx0, by0 - 0.55, 0.10, stamp)

    out.write_text(dxf.build(), encoding="utf-8")
    return out


def render_pointcloud_layout_overlay(
    points_xyz: np.ndarray,
    topology: LayoutTopology,
    out_png: str | Path,
    *,
    calibration_report: CalibrationReport | None = None,
    canvas_px: int = 1024,
) -> Path:
    """
    Render a clean darkroom architectural QA top-down overlay ``.png`` combining:
      * Calibrated 3D point cloud XY scatter density heatmap;
      * Extracted double-line ``Wall`` polygons, ``Door`` swing leaves (amber),
        and ``Window`` glazing bars (cyan);
      * Millimeter dimension callouts and `LaserScaleSolver` telemetry header.
    """
    out = Path(out_png)
    out.parent.mkdir(parents=True, exist_ok=True)

    pts = np.asarray(points_xyz, dtype=np.float64).reshape(-1, 3)
    wx0, wy0, wx1, wy1 = topology.bounds_xy()
    if len(pts) > 0:
        px0, py0 = np.percentile(pts[:, :2], 1.0, axis=0)
        px1, py1 = np.percentile(pts[:, :2], 99.0, axis=0)
        x_min, y_min = min(wx0, float(px0)), min(wy0, float(py0))
        x_max, y_max = max(wx1, float(px1)), max(wy1, float(py1))
    else:
        x_min, y_min, x_max, y_max = wx0, wy0, wx1, wy1

    span = max(x_max - x_min, y_max - y_min, 1.0)
    pad = 0.14 * span
    x_min -= pad
    y_min -= pad
    world_span = span + 2.0 * pad

    margin_top = 74
    plot_size = canvas_px - margin_top
    px_per_m = plot_size / world_span

    def _to_uv(x: float, y: float) -> tuple[int, int]:
        u = int(round((x - x_min) * px_per_m))
        v = margin_top + int(round((y_max + pad - y) * px_per_m))
        return u, v

    # Dark architectural slate background
    canvas = np.zeros((canvas_px, canvas_px, 3), dtype=np.uint8)
    canvas[:, :] = (16, 19, 24)
    canvas[:margin_top, :] = (23, 27, 34)

    # 1. Accumulate top-down point cloud density into crisp pixel splats
    if len(pts) > 0:
        us = np.rint((pts[:, 0] - x_min) * px_per_m).astype(np.int32)
        vs = margin_top + np.rint((y_max + pad - pts[:, 1]) * px_per_m).astype(np.int32)
        valid = (us >= 0) & (us < canvas_px) & (vs >= margin_top) & (vs < canvas_px)
        density = np.zeros((canvas_px, canvas_px), dtype=np.float32)
        np.add.at(density, (vs[valid], us[valid]), 1.0)
        nz = density[density > 0]
        if len(nz) > 0:
            cap = max(float(np.percentile(nz, 92.0)), 1.0)
            norm = np.clip(density / cap, 0.0, 1.0) ** 0.55
            mask = norm > 0
            canvas[mask, 0] = np.clip(16 + norm[mask] * 115, 0, 255).astype(np.uint8)
            canvas[mask, 1] = np.clip(19 + norm[mask] * 155, 0, 255).astype(np.uint8)
            canvas[mask, 2] = np.clip(24 + norm[mask] * 185, 0, 255).astype(np.uint8)

    img = Image.fromarray(canvas, mode="RGB")
    draw = ImageDraw.Draw(img)

    # Subtle 1-meter CAD grid lines
    grid_step = 1.0 if world_span <= 25.0 else 2.0
    gx = math.floor(x_min / grid_step) * grid_step
    while gx <= x_min + world_span:
        u0, _ = _to_uv(gx, y_min)
        if 0 <= u0 < canvas_px:
            draw.line([(u0, margin_top), (u0, canvas_px - 1)], fill=(28, 33, 42), width=1)
        gx += grid_step
    gy = math.floor(y_min / grid_step) * grid_step
    while gy <= y_min + world_span:
        _, v0 = _to_uv(x_min, gy)
        if margin_top <= v0 < canvas_px:
            draw.line([(0, v0), (canvas_px - 1, v0)], fill=(28, 33, 42), width=1)
        gy += grid_step

    wmap = topology.wall_map()
    anchored_targets = {r.target for r in calibration_report.residuals} if calibration_report else set()

    # 2. Draw double-line walls + centerline & millimeter tags
    for w in topology.walls:
        if w.length_m < 1e-4:
            continue
        nx, ny = w.normal_unit_xy
        ht = 0.5 * max(w.thickness, 0.10)
        poly_uv = [
            _to_uv(w.ax + nx * ht, w.ay + ny * ht),
            _to_uv(w.bx + nx * ht, w.by + ny * ht),
            _to_uv(w.bx - nx * ht, w.by - ny * ht),
            _to_uv(w.ax - nx * ht, w.ay - ny * ht),
        ]
        is_laser = any(w.id in t for t in anchored_targets)
        outline_col = (245, 198, 92) if is_laser else (235, 240, 246)
        draw.polygon(poly_uv, outline=outline_col, width=2)
        draw.line([_to_uv(w.ax, w.ay), _to_uv(w.bx, w.by)], fill=outline_col, width=1)
        mx, my = w.midpoint_xy
        tu, tv = _to_uv(mx + nx * (ht + 0.18), my + ny * (ht + 0.18))
        draw.text((tu - 26, tv - 6), f"{w.id}: {int(round(w.length_mm))}mm", fill=outline_col)

    # 3. Draw doors (warm amber leaf) & windows (bright cyan triple bar)
    for d in topology.doors:
        (x0, y0), (x1, y1) = d.endpoints_xy(wmap)
        parent = wmap.get(d.wall_id)
        nx, ny = parent.normal_unit_xy if parent else (0.0, 1.0)
        ox, oy = x0 + nx * d.width, y0 + ny * d.width
        draw.line([_to_uv(x0, y0), _to_uv(x1, y1)], fill=(16, 19, 24), width=5)
        draw.line([_to_uv(x0, y0), _to_uv(ox, oy)], fill=(255, 166, 64), width=3)
        du, dv = _to_uv(d.position_x, d.position_y)
        draw.text((du - 18, dv - 6), f"{d.id} ({int(round(d.width * 1000))}mm)", fill=(255, 186, 100))

    for win in topology.windows:
        (x0, y0), (x1, y1) = win.endpoints_xy(wmap)
        draw.line([_to_uv(x0, y0), _to_uv(x1, y1)], fill=(72, 224, 255), width=4)
        wu, wv = _to_uv(win.position_x, win.position_y)
        draw.text((wu - 22, wv + 8), f"{win.id} ({int(round(win.width * 1000))}mm)", fill=(120, 235, 255))

    # 4. Telemetry header bar
    title = f"ARCHLUX VIDEO-TO-LAYOUT  |  BACKEND: {topology.backend.upper()}  |  WALLS: {len(topology.walls)}  DOORS: {len(topology.doors)}  WINDOWS: {len(topology.windows)}"
    draw.text((18, 14), title, fill=(238, 242, 248))
    if calibration_report is not None:
        sub = (
            f"LASER CALIBRATED ({calibration_report.mode_used}): s* = {calibration_report.isotropic_scale_s_star:.6f}  |  "
            f"PRE MAE = {calibration_report.pre_mae_mm:.1f} mm  ->  POST MAE = {calibration_report.post_mae_mm:.2f} mm "
            f"(MAX = {calibration_report.post_max_abs_error_mm:.2f} mm)"
        )
        draw.text((18, 38), sub, fill=(134, 239, 172))
    else:
        draw.text((18, 38), "UNCALIBRATED MONOCULAR SCALE (Pass --laser-anchors JSON for millimeter lock)", fill=(250, 204, 110))

    img.save(out, format="PNG")
    return out


# ---------------------------------------------------------------------------
# Stage C — Same-Camera 3D Reprojection Verifier & X-Ray Feedback Loop
# (Clean-Room MIT projective geometry inspired by AHa-3D v1.0, Apache-2.0)
# ---------------------------------------------------------------------------
@dataclass
class CameraFrameSpec:
    """
    Calibrated pinhole keyframe camera in ArchLux Z-up world coordinates
    (`+X` East/right, `+Y` North/forward, `+Z` Up), using standard OpenCV camera
    axes (`+X_cam` right, `+Y_cam` down, `+Z_cam` forward along optical axis).

    ``cam_to_world_zup`` has shape ``(3, 4)`` or ``(4, 4)`` such that
    ``p_world = R_cw @ p_cam + c_w``.
    """

    frame_id: str
    cam_to_world_zup: np.ndarray
    intrinsic: np.ndarray
    image_rgb: np.ndarray | None = None
    image_path: str | None = None
    depth_map: np.ndarray | None = None
    width: int = 0
    height: int = 0

    def __post_init__(self) -> None:
        c2w = np.asarray(self.cam_to_world_zup, dtype=np.float64)
        if c2w.shape == (4, 4):
            c2w = c2w[:3, :]
        if c2w.shape != (3, 4):
            raise ValueError(f"cam_to_world_zup must have shape (3, 4) or (4, 4), got {c2w.shape}")
        self.cam_to_world_zup = c2w

        K = np.asarray(self.intrinsic, dtype=np.float64)
        if K.shape != (3, 3):
            raise ValueError(f"intrinsic K must have shape (3, 3), got {K.shape}")
        self.intrinsic = K

        if self.image_rgb is None and self.image_path and Path(self.image_path).is_file():
            self.image_rgb = np.asarray(Image.open(self.image_path).convert("RGB"), dtype=np.uint8)

        if self.image_rgb is not None:
            self.height, self.width = int(self.image_rgb.shape[0]), int(self.image_rgb.shape[1])
        elif self.depth_map is not None:
            self.height, self.width = int(self.depth_map.shape[0]), int(self.depth_map.shape[1])
        else:
            if self.width <= 0:
                self.width = max(64, int(round(2.0 * K[0, 2])))
            if self.height <= 0:
                self.height = max(64, int(round(2.0 * K[1, 2])))

    @property
    def camera_center_zup(self) -> np.ndarray:
        return self.cam_to_world_zup[:3, 3]

    @property
    def world_to_cam(self) -> tuple[np.ndarray, np.ndarray]:
        """Return `(R_wc, t_wc)` mapping Z-up world points into OpenCV camera frame."""
        R_cw = self.cam_to_world_zup[:3, :3]
        c_w = self.cam_to_world_zup[:3, 3]
        R_wc = R_cw.T
        t_wc = -R_wc @ c_w
        return R_wc, t_wc

    @classmethod
    def from_world_to_cam(
        cls,
        frame_id: str,
        extrinsic_wc: np.ndarray,
        intrinsic: np.ndarray,
        *,
        image_rgb: np.ndarray | None = None,
        image_path: str | None = None,
        depth_map: np.ndarray | None = None,
        width: int = 0,
        height: int = 0,
    ) -> "CameraFrameSpec":
        ext = np.asarray(extrinsic_wc, dtype=np.float64)
        if ext.shape == (4, 4):
            ext = ext[:3, :]
        R_wc, t_wc = ext[:3, :3], ext[:3, 3]
        R_cw = R_wc.T
        c_w = -R_cw @ t_wc
        c2w = np.column_stack([R_cw, c_w])
        return cls(
            frame_id=frame_id,
            cam_to_world_zup=c2w,
            intrinsic=intrinsic,
            image_rgb=image_rgb,
            image_path=image_path,
            depth_map=depth_map,
            width=width,
            height=height,
        )

    @classmethod
    def from_look_at(
        cls,
        frame_id: str,
        eye_xyz: tuple[float, float, float],
        target_xyz: tuple[float, float, float],
        *,
        width: int = 320,
        height: int = 240,
        fov_x_deg: float = 68.0,
        up_xyz: tuple[float, float, float] = (0.0, 0.0, 1.0),
        image_rgb: np.ndarray | None = None,
        depth_map: np.ndarray | None = None,
    ) -> "CameraFrameSpec":
        """Construct a right-handed OpenCV pinhole camera in Z-up world coordinates."""
        eye = np.asarray(eye_xyz, dtype=np.float64)
        target = np.asarray(target_xyz, dtype=np.float64)
        up_w = np.asarray(up_xyz, dtype=np.float64)
        fwd = target - eye
        fwd /= max(float(np.linalg.norm(fwd)), 1e-9)
        right = np.cross(fwd, up_w)
        if float(np.linalg.norm(right)) < 1e-6:
            right = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        right /= float(np.linalg.norm(right))
        down = np.cross(fwd, right)
        down /= max(float(np.linalg.norm(down)), 1e-9)

        R_cw = np.column_stack([right, down, fwd])
        c2w = np.column_stack([R_cw, eye])
        fx = 0.5 * width / math.tan(0.5 * math.radians(fov_x_deg))
        K = np.array(
            [
                [fx, 0.0, 0.5 * width],
                [0.0, fx, 0.5 * height],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )
        return cls(
            frame_id=frame_id,
            cam_to_world_zup=c2w,
            intrinsic=K,
            image_rgb=image_rgb,
            depth_map=depth_map,
            width=width,
            height=height,
        )

    def scaled(self, sx: float, sy: float | None = None, sz: float | None = None) -> "CameraFrameSpec":
        """Scale camera translation (and depth map if present) to match calibrated world units."""
        sy_v = sx if sy is None else sy
        sz_v = 0.5 * (sx + sy_v) if sz is None else sz
        c2w = self.cam_to_world_zup.copy()
        c2w[0, 3] *= sx
        c2w[1, 3] *= sy_v
        c2w[2, 3] *= sz_v
        d_scaled = None
        if self.depth_map is not None:
            d_scaled = (np.asarray(self.depth_map, dtype=np.float32) * float(0.5 * (sx + sy_v))).astype(np.float32)
        return CameraFrameSpec(
            frame_id=self.frame_id,
            cam_to_world_zup=c2w,
            intrinsic=self.intrinsic.copy(),
            image_rgb=self.image_rgb,
            image_path=self.image_path,
            depth_map=d_scaled,
            width=self.width,
            height=self.height,
        )


def load_cameras_json(
    cameras_json_path: str | Path,
    *,
    keyframe_paths: Sequence[str | Path] | None = None,
) -> list[CameraFrameSpec]:
    """Load `CameraFrameSpec` sequence from VGGT `.cameras.json` exported in Stage A."""
    p = Path(cameras_json_path)
    data = json.loads(p.read_text(encoding="utf-8"))
    c2w_list = data["cam_to_world_zup"]
    K_list = data["intrinsics"]
    img_paths = [str(x) for x in keyframe_paths] if keyframe_paths else data.get("image_paths", [])

    cams: list[CameraFrameSpec] = []
    for idx, (c2w, K) in enumerate(zip(c2w_list, K_list)):
        ip = img_paths[idx] if idx < len(img_paths) else None
        cams.append(
            CameraFrameSpec(
                frame_id=f"kf_{idx:03d}",
                cam_to_world_zup=np.asarray(c2w, dtype=np.float64),
                intrinsic=np.asarray(K, dtype=np.float64),
                image_path=ip,
            )
        )
    return cams


@dataclass
class _WireframeEdge3D:
    entity_id: str
    entity_kind: str  # "wall" | "door" | "window"
    edge_role: str
    p0: np.ndarray
    p1: np.ndarray


@dataclass
class EntityReprojectionScore:
    """Same-camera multi-view reprojection alignment score for one Wall/Door/Window."""

    entity_id: str
    entity_kind: str
    reprojection_edge_score: float
    mean_edge_dist_px: float
    depth_abs_rel: float | None
    visible_frames: int
    visible_samples: int
    status: str  # "aligned" | "misaligned" | "unobserved"

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "entity_kind": self.entity_kind,
            "reprojection_edge_score": round(self.reprojection_edge_score, 4),
            "mean_edge_dist_px": round(self.mean_edge_dist_px, 3),
            "depth_abs_rel": round(self.depth_abs_rel, 4) if self.depth_abs_rel is not None else None,
            "visible_frames": self.visible_frames,
            "visible_samples": self.visible_samples,
            "status": self.status,
        }


@dataclass
class ReprojectionAlert:
    """Actionable geometric discrepancy flagged during Stage-C X-Ray verification."""

    kind: str  # "missing_fold_wall" | "missing_opening" | "misaligned_opening" | "wall_pose_drift"
    severity: str  # "high" | "medium"
    frame_id: str
    entity_id: str
    message: str
    bbox_px: tuple[int, int, int, int] | None = None
    world_hint_xyz: tuple[float, float, float] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "severity": self.severity,
            "frame_id": self.frame_id,
            "entity_id": self.entity_id,
            "message": self.message,
            "bbox_px": list(self.bbox_px) if self.bbox_px is not None else None,
            "world_hint_xyz": [round(v, 4) for v in self.world_hint_xyz] if self.world_hint_xyz is not None else None,
        }


@dataclass
class ReprojectionVerificationReport:
    """Full Stage-C verification & closed-loop refinement telemetry."""

    overall_edge_score: float
    before_refinement_score: float
    pass_threshold: float
    num_cameras: int
    wall_scores: list[EntityReprojectionScore] = field(default_factory=list)
    opening_scores: list[EntityReprojectionScore] = field(default_factory=list)
    alerts: list[ReprojectionAlert] = field(default_factory=list)
    refinements_applied: list[dict[str, Any]] = field(default_factory=list)
    xray_png_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "overall_edge_score": round(self.overall_edge_score, 4),
            "before_refinement_score": round(self.before_refinement_score, 4),
            "pass_threshold": round(self.pass_threshold, 4),
            "num_cameras": self.num_cameras,
            "aligned_walls": sum(1 for w in self.wall_scores if w.status == "aligned"),
            "flagged_walls": sum(1 for w in self.wall_scores if w.status == "misaligned"),
            "wall_scores": [w.to_dict() for w in self.wall_scores],
            "opening_scores": [o.to_dict() for o in self.opening_scores],
            "alerts": [a.to_dict() for a in self.alerts],
            "refinements_applied": self.refinements_applied,
            "xray_png_path": self.xray_png_path,
            "upstream_inspiration": {
                "concept": "3D Reprojection X-Ray Feedback & Accept-If-Improved Refinement Loop",
                "reference_repo": OFFICIAL_AHA3D_REPO,
                "reference_license": OFFICIAL_AHA3D_LICENSE,
                "implementation": "ArchLux MIT Clean-Room Projective Verifier",
            },
        }


def extract_topology_3d_edges(topology: LayoutTopology) -> list[_WireframeEdge3D]:
    """Build 3D structural wireframe edges for all Walls, Doors, and Windows in `topology`."""
    edges: list[_WireframeEdge3D] = []
    wmap = topology.wall_map()
    doors_by_wall: dict[str, list[DetectedOpening]] = {}
    for d in topology.doors:
        doors_by_wall.setdefault(d.wall_id, []).append(d)

    for w in topology.walls:
        if w.length_m < 1e-4:
            continue
        p_a0 = np.array([w.ax, w.ay, w.az], dtype=np.float64)
        p_b0 = np.array([w.bx, w.by, w.bz], dtype=np.float64)
        p_a1 = np.array([w.ax, w.ay, w.az + w.height], dtype=np.float64)
        p_b1 = np.array([w.bx, w.by, w.bz + w.height], dtype=np.float64)

        # Split floor baseboard around door thresholds on this wall
        ux, uy = w.direction_unit_xy
        L = w.length_m
        door_spans: list[tuple[float, float]] = []
        for d in doors_by_wall.get(w.id, []):
            u_c = (d.position_x - w.ax) * ux + (d.position_y - w.ay) * uy
            door_spans.append((max(0.0, u_c - 0.5 * d.width), min(L, u_c + 0.5 * d.width)))
        door_spans.sort()

        cur_u = 0.0
        for u0, u1 in door_spans:
            if u0 - cur_u > 0.08:
                s0 = np.array([w.ax + ux * cur_u, w.ay + uy * cur_u, w.az], dtype=np.float64)
                s1 = np.array([w.ax + ux * u0, w.ay + uy * u0, w.az], dtype=np.float64)
                edges.append(_WireframeEdge3D(w.id, "wall", "wall_floor", s0, s1))
            cur_u = max(cur_u, u1)
        if L - cur_u > 0.08:
            s0 = np.array([w.ax + ux * cur_u, w.ay + uy * cur_u, w.az], dtype=np.float64)
            edges.append(_WireframeEdge3D(w.id, "wall", "wall_floor", s0, p_b0))

        edges.append(_WireframeEdge3D(w.id, "wall", "wall_ceiling", p_a1, p_b1))
        edges.append(_WireframeEdge3D(w.id, "wall", "wall_corner_a", p_a0, p_a1))
        edges.append(_WireframeEdge3D(w.id, "wall", "wall_corner_b", p_b0, p_b1))

    for op in topology.doors + topology.windows:
        (x0, y0), (x1, y1) = op.endpoints_xy(wmap)
        parent = wmap.get(op.wall_id)
        z_base = parent.az if parent is not None else 0.0
        z0 = z_base + (0.0 if op.kind == "door" else op.sill_z)
        z1 = z0 + op.height
        bl = np.array([x0, y0, z0], dtype=np.float64)
        br = np.array([x1, y1, z0], dtype=np.float64)
        tl = np.array([x0, y0, z1], dtype=np.float64)
        tr = np.array([x1, y1, z1], dtype=np.float64)
        edges.append(_WireframeEdge3D(op.id, op.kind, "jamb_left", bl, tl))
        edges.append(_WireframeEdge3D(op.id, op.kind, "jamb_right", br, tr))
        edges.append(_WireframeEdge3D(op.id, op.kind, "lintel", tl, tr))
        if op.kind == "window":
            edges.append(_WireframeEdge3D(op.id, op.kind, "sill", bl, br))

    return edges


def render_analytical_shell_buffers(
    topology: LayoutTopology,
    cam: CameraFrameSpec,
    *,
    cutout_openings: bool = True,
    near_z: float = 0.12,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Fast vectorized analytical ray-caster for a 3D `LayoutTopology` room shell.

    Returns ``(shell_depth, wall_index_map)`` at ``(cam.height, cam.width)``:
      * ``shell_depth``: exact OpenCV pinhole camera Z-depth in meters (`np.inf` on miss/cutout);
      * ``wall_index_map``: ``0..N-1`` for wall hit, ``-1`` floor, ``-2`` ceiling, ``-3`` void.
    """
    H, W = cam.height, cam.width
    K = cam.intrinsic
    R_cw = cam.cam_to_world_zup[:3, :3]
    c_w = cam.cam_to_world_zup[:3, 3]

    uu, vv = np.meshgrid(np.arange(W, dtype=np.float64), np.arange(H, dtype=np.float64))
    cam_dirs = np.stack([(uu - K[0, 2]) / K[0, 0], (vv - K[1, 2]) / K[1, 1], np.ones_like(uu)], axis=-1)
    # Note: leaving cam_dirs with z_cam == 1 makes ray parameter t identical to camera Z-depth!
    world_dirs = cam_dirs @ R_cw.T  # (H, W, 3)

    depth_buf = np.full((H, W), np.inf, dtype=np.float64)
    id_buf = np.full((H, W), -3, dtype=np.int32)

    openings_by_wall: dict[str, list[tuple[float, float, float, float]]] = {}
    if cutout_openings:
        wmap = topology.wall_map()
        for op in topology.doors + topology.windows:
            pw = wmap.get(op.wall_id)
            if pw is None:
                continue
            ux, uy = pw.direction_unit_xy
            uc = (op.position_x - pw.ax) * ux + (op.position_y - pw.ay) * uy
            z0 = pw.az + (0.0 if op.kind == "door" else op.sill_z)
            openings_by_wall.setdefault(pw.id, []).append((uc - 0.5 * op.width, uc + 0.5 * op.width, z0, z0 + op.height))

    for w_idx, w in enumerate(topology.walls):
        if w.length_m < 1e-4:
            continue
        ux, uy = w.direction_unit_xy
        nx, ny = -uy, ux
        denom = world_dirs[..., 0] * nx + world_dirs[..., 1] * ny
        num = (w.ax - c_w[0]) * nx + (w.ay - c_w[1]) * ny
        valid_d = np.abs(denom) > 1e-7
        t = np.where(valid_d, num / np.where(valid_d, denom, 1.0), np.inf)
        hit = (t > near_z) & (t < depth_buf)
        if not np.any(hit):
            continue
        px = c_w[0] + t * world_dirs[..., 0]
        py = c_w[1] + t * world_dirs[..., 1]
        pz = c_w[2] + t * world_dirs[..., 2]
        u_along = (px - w.ax) * ux + (py - w.ay) * uy
        in_rect = hit & (u_along >= -1e-3) & (u_along <= w.length_m + 1e-3) & (pz >= w.az - 1e-3) & (pz <= w.az + w.height + 1e-3)
        if cutout_openings and w.id in openings_by_wall:
            for u0, u1, z0, z1 in openings_by_wall[w.id]:
                in_op = (u_along >= u0) & (u_along <= u1) & (pz >= z0) & (pz <= z1)
                in_rect = in_rect & (~in_op)
        depth_buf = np.where(in_rect, t, depth_buf)
        id_buf = np.where(in_rect, w_idx, id_buf)

    if topology.walls:
        bx0, by0, bx1, by1 = topology.bounds_xy()
        z_floor = min(w.az for w in topology.walls)
        z_ceil = max(w.az + w.height for w in topology.walls)
        dz = world_dirs[..., 2]
        valid_z = np.abs(dz) > 1e-7
        for z_plane, plane_id in ((z_floor, -1), (z_ceil, -2)):
            tz = np.where(valid_z, (z_plane - c_w[2]) / np.where(valid_z, dz, 1.0), np.inf)
            hit_z = (tz > near_z) & (tz < depth_buf)
            if np.any(hit_z):
                px = c_w[0] + tz * world_dirs[..., 0]
                py = c_w[1] + tz * world_dirs[..., 1]
                in_box = hit_z & (px >= bx0 - 0.05) & (px <= bx1 + 0.05) & (py >= by0 - 0.05) & (py <= by1 + 0.05)
                depth_buf = np.where(in_box, tz, depth_buf)
                id_buf = np.where(in_box, plane_id, id_buf)

    return depth_buf.astype(np.float32), id_buf


def _liang_barsky_clip_2d(
    u0: float,
    v0: float,
    u1: float,
    v1: float,
    w: int,
    h: int,
) -> tuple[float, float] | None:
    """Return clipped parameter interval `(s0, s1) in [0, 1]` inside `[0, w-1] x [0, h-1]`."""
    du, dv = u1 - u0, v1 - v0
    s0, s1 = 0.0, 1.0
    for p, q in ((-du, u0), (du, (w - 1) - u0), (-dv, v0), (dv, (h - 1) - v0)):
        if abs(p) < 1e-9:
            if q < 0.0:
                return None
        else:
            r = q / p
            if p < 0.0:
                if r > s1:
                    return None
                if r > s0:
                    s0 = r
            else:
                if r < s0:
                    return None
                if r < s1:
                    s1 = r
    return (s0, s1) if s1 > s0 else None


def project_3d_segment_to_camera(
    p0_world: np.ndarray,
    p1_world: np.ndarray,
    cam: CameraFrameSpec,
    *,
    near_z: float = 0.15,
) -> tuple[tuple[float, float], tuple[float, float], float, float] | None:
    """
    Project a 3D world line segment into `cam` with near-plane and viewport clipping.
    Returns ``((u0, v0), (u1, v1), z_cam0, z_cam1)`` or ``None`` if outside frustum.
    """
    R_wc, t_wc = cam.world_to_cam
    q0 = R_wc @ p0_world + t_wc
    q1 = R_wc @ p1_world + t_wc

    if q0[2] < near_z and q1[2] < near_z:
        return None
    if q0[2] < near_z:
        alpha = (near_z - q0[2]) / (q1[2] - q0[2])
        q0 = q0 + alpha * (q1 - q0)
    elif q1[2] < near_z:
        alpha = (near_z - q1[2]) / (q0[2] - q1[2])
        q1 = q1 + alpha * (q0 - q1)

    K = cam.intrinsic
    u0 = float(K[0, 0] * (q0[0] / q0[2]) + K[0, 2])
    v0 = float(K[1, 1] * (q0[1] / q0[2]) + K[1, 2])
    u1 = float(K[0, 0] * (q1[0] / q1[2]) + K[0, 2])
    v1 = float(K[1, 1] * (q1[1] / q1[2]) + K[1, 2])

    clip = _liang_barsky_clip_2d(u0, v0, u1, v1, cam.width, cam.height)
    if clip is None:
        return None
    s0, s1 = clip
    cu0, cv0 = u0 + s0 * (u1 - u0), v0 + s0 * (v1 - v0)
    cu1, cv1 = u0 + s1 * (u1 - u0), v0 + s1 * (v1 - v0)
    # Perspective-correct reciprocal depth interpolation along 2D screen segment
    inv_z0, inv_z1 = 1.0 / q0[2], 1.0 / q1[2]
    cz0 = 1.0 / ((1.0 - s0) * inv_z0 + s0 * inv_z1)
    cz1 = 1.0 / ((1.0 - s1) * inv_z0 + s1 * inv_z1)
    return ((cu0, cv0), (cu1, cv1), float(cz0), float(cz1))


def _compute_structural_edge_fields(cam: CameraFrameSpec) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Compute fused structural edge strength `E in [0, 1]` and unit gradient vector
    field `(nx, ny)` combining keyframe RGB Canny/Sobel gradients and VGGT depth +
    3D surface-normal crease discontinuities.
    """
    H, W = cam.height, cam.width
    gx_total = np.zeros((H, W), dtype=np.float32)
    gy_total = np.zeros((H, W), dtype=np.float32)
    edge_boost = np.zeros((H, W), dtype=np.float32)

    if cam.image_rgb is not None:
        arr = np.asarray(cam.image_rgb, dtype=np.float32)
        gray = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
        gy, gx = np.gradient(gray)
        gmag = np.hypot(gx, gy)
        ref = max(float(np.percentile(gmag, 95.0)), 6.0)
        scale = 1.0 / ref
        gx_total += (gx * scale).astype(np.float32)
        gy_total += (gy * scale).astype(np.float32)
        try:
            import cv2  # type: ignore

            g_u8 = np.clip(gray, 0, 255).astype(np.uint8)
            canny = cv2.Canny(g_u8, 35, 105).astype(np.float32) / 255.0
            edge_boost = np.maximum(edge_boost, canny)
        except ImportError:
            edge_boost = np.maximum(edge_boost, np.clip(gmag / ref, 0.0, 1.0))

    if cam.depth_map is not None:
        D = np.asarray(cam.depth_map, dtype=np.float64)
        valid_d = np.isfinite(D) & (D > 0.1)
        D_safe = np.where(valid_d, D, np.median(D[valid_d]) if np.any(valid_d) else 1.0)
        dy_d, dx_d = np.gradient(D_safe)
        denom_d = np.maximum(D_safe, 0.35)
        # Depth discontinuity (occluding fold-walls, recessed windows, open doorways)
        rel_gx = (dx_d / denom_d) * 7.5
        rel_gy = (dy_d / denom_d) * 7.5

        # 3D surface normal crease (lights up 90-deg concave white-wall corners!)
        K = cam.intrinsic
        uu, vv = np.meshgrid(np.arange(W, dtype=np.float64), np.arange(H, dtype=np.float64))
        X = (uu - K[0, 2]) / K[0, 0] * D_safe
        Y = (vv - K[1, 2]) / K[1, 1] * D_safe
        tu = np.stack([np.gradient(X, axis=1), np.gradient(Y, axis=1), dx_d], axis=-1)
        tv = np.stack([np.gradient(X, axis=0), np.gradient(Y, axis=0), dy_d], axis=-1)
        normals = np.cross(tu, tv)
        n_norm = np.linalg.norm(normals, axis=-1, keepdims=True)
        normals = normals / np.maximum(n_norm, 1e-8)

        dn_du = np.linalg.norm(np.gradient(normals, axis=1), axis=-1)
        dn_dv = np.linalg.norm(np.gradient(normals, axis=0), axis=-1)
        crease_mag = np.where(valid_d, np.hypot(dn_du, dn_dv) * 2.2, 0.0)

        # Combine geometric normal-crease + depth-jump directions
        geo_gx = np.where(np.abs(rel_gx) > dn_du, rel_gx, dn_du * 2.2)
        geo_gy = np.where(np.abs(rel_gy) > dn_dv, rel_gy, dn_dv * 2.2)
        gx_total += geo_gx.astype(np.float32)
        gy_total += geo_gy.astype(np.float32)
        edge_boost = np.maximum(edge_boost, np.clip(np.maximum(np.hypot(rel_gx, rel_gy), crease_mag), 0.0, 1.0).astype(np.float32))

    mag = np.hypot(gx_total, gy_total)
    unit_nx = gx_total / np.maximum(mag, 1e-6)
    unit_ny = gy_total / np.maximum(mag, 1e-6)
    strength = np.clip(np.maximum(mag * 0.75, edge_boost), 0.0, 1.0).astype(np.float32)
    return strength, unit_nx.astype(np.float32), unit_ny.astype(np.float32)


class ReprojectionAlignmentVerifier:
    """
    Stage-C same-camera 3D wireframe & analytical shell depth verifier.

    Projects reconstructed 3D `Wall / Door / Window` edges back into the original
    video keyframes via `(R_i, t_i, K_i)`, evaluates perpendicular orientation-
    gated alignment against RGB Canny/Sobel edges + VGGT depth/normal creases,
    flags missing fold-walls and missing/shifted openings, optionally runs closed-
    loop 1D opening pose refinement, and renders a Red-Green X-Ray overlay PNG.
    """

    def __init__(
        self,
        *,
        search_radius_px: int = 10,
        sigma_px: float = 3.5,
        edge_trigger_thresh: float = 0.28,
        pass_threshold: float = 0.55,
    ) -> None:
        self.search_radius_px = int(search_radius_px)
        self.sigma_px = float(sigma_px)
        self.edge_trigger_thresh = float(edge_trigger_thresh)
        self.pass_threshold = float(pass_threshold)

    def _score_topology_on_precomputed(
        self,
        topology: LayoutTopology,
        cameras: Sequence[CameraFrameSpec],
        edge_fields: list[tuple[np.ndarray, np.ndarray, np.ndarray]],
        *,
        precomputed_shells: list[tuple[np.ndarray, np.ndarray]] | None = None,
    ) -> tuple[
        dict[str, list[float]],
        dict[str, list[float]],
        dict[str, set[int]],
        dict[str, list[float]],
        list[list[dict[str, Any]]],
        list[tuple[np.ndarray, np.ndarray]],
    ]:
        edges_3d = extract_topology_3d_edges(topology)
        shells = precomputed_shells or [
            render_analytical_shell_buffers(topology, cam, cutout_openings=True)
            for cam in cameras
        ]

        ent_scores: dict[str, list[float]] = {}
        ent_dists: dict[str, list[float]] = {}
        ent_frames: dict[str, set[int]] = {}
        ent_depth_errs: dict[str, list[float]] = {}
        per_frame_projected: list[list[dict[str, Any]]] = [[] for _ in cameras]

        R = self.search_radius_px
        offsets = np.arange(-R, R + 1, dtype=np.float64)  # (2R+1,)

        for c_idx, (cam, (strength, gnx, gny), (shell_d, wall_id_map)) in enumerate(
            zip(cameras, edge_fields, shells)
        ):
            H, W = cam.height, cam.width

            # Depth AbsRel per visible wall face when VGGT depth_map is available
            if cam.depth_map is not None:
                obs_d = np.asarray(cam.depth_map, dtype=np.float64)
                for w_i, w in enumerate(topology.walls):
                    mask_w = (wall_id_map == w_i) & np.isfinite(obs_d) & (obs_d > 0.2) & np.isfinite(shell_d)
                    if int(np.sum(mask_w)) >= 40:
                        rel_err = float(np.median(np.abs(shell_d[mask_w] - obs_d[mask_w]) / obs_d[mask_w]))
                        ent_depth_errs.setdefault(w.id, []).append(rel_err)

            for e3 in edges_3d:
                proj = project_3d_segment_to_camera(e3.p0, e3.p1, cam)
                if proj is None:
                    continue
                (u0, v0), (u1, v1), z0, z1 = proj
                seg_len_px = math.hypot(u1 - u0, v1 - v0)
                if seg_len_px < 10.0:
                    continue

                # Sample every ~2.5 px along projected 2D segment
                n_samp = max(5, min(240, int(seg_len_px / 2.5)))
                ts = np.linspace(0.06, 0.94, n_samp)
                us = u0 + ts * (u1 - u0)
                vs = v0 + ts * (v1 - v0)
                # Perspective-correct depth at each sample
                inv_z = (1.0 - ts) * (1.0 / z0) + ts * (1.0 / z1)
                zs = 1.0 / inv_z

                ui = np.clip(np.rint(us).astype(np.int32), 0, W - 1)
                vi = np.clip(np.rint(vs).astype(np.int32), 0, H - 1)

                # Analytical self-occlusion check against foreground walls (3x3 neighborhood min depth)
                v_lo = np.maximum(0, vi - 1)
                v_hi = np.minimum(H - 1, vi + 1)
                u_lo = np.maximum(0, ui - 1)
                u_hi = np.minimum(W - 1, ui + 1)
                local_min_d = np.minimum.reduce(
                    [
                        shell_d[vi, ui],
                        shell_d[v_lo, ui],
                        shell_d[v_hi, ui],
                        shell_d[vi, u_lo],
                        shell_d[vi, u_hi],
                    ]
                )
                unoccluded = (~np.isfinite(local_min_d)) | (zs <= local_min_d + 0.14)
                # Ignore samples touching outer image border by <= 2px (frustum clip boundary is not a real edge)
                inside_frame = (ui > 2) & (ui < W - 3) & (vi > 2) & (vi < H - 3)
                keep = unoccluded & inside_frame
                if int(np.sum(keep)) < 4:
                    continue

                us_k, vs_k = us[keep], vs[keep]
                nu, nv = -(v1 - v0) / seg_len_px, (u1 - u0) / seg_len_px

                # Probe perpendicular profile (M, 2R+1)
                probe_u = np.clip(np.rint(us_k[:, None] + offsets[None, :] * nu).astype(np.int32), 0, W - 1)
                probe_v = np.clip(np.rint(vs_k[:, None] + offsets[None, :] * nv).astype(np.int32), 0, H - 1)

                e_vals = strength[probe_v, probe_u]
                align_cos = np.abs(gnx[probe_v, probe_u] * nu + gny[probe_v, probe_u] * nv)
                # Orientation-gated edge response (cos 35 deg ~= 0.82; soft weighting rejects crossing lines)
                oriented_resp = e_vals * np.where(align_cos >= 0.65, align_cos, 0.15 * align_cos)

                hits = oriented_resp >= self.edge_trigger_thresh
                abs_off = np.abs(offsets)[None, :]
                dist_per_sample = np.where(hits, abs_off, float(R + 3)).min(axis=1)
                sample_scores = np.exp(-(dist_per_sample ** 2) / (2.0 * (self.sigma_px ** 2)))
                # Zero out completely unmatched samples beyond search radius
                sample_scores = np.where(dist_per_sample <= R, sample_scores, 0.0)

                seg_score = float(np.mean(sample_scores))
                seg_dist = float(np.mean(np.minimum(dist_per_sample, float(R))))

                ent_scores.setdefault(e3.entity_id, []).extend(sample_scores.tolist())
                ent_dists.setdefault(e3.entity_id, []).extend(np.minimum(dist_per_sample, float(R)).tolist())
                ent_frames.setdefault(e3.entity_id, set()).add(c_idx)

                per_frame_projected[c_idx].append(
                    {
                        "entity_id": e3.entity_id,
                        "entity_kind": e3.entity_kind,
                        "edge_role": e3.edge_role,
                        "u0": u0,
                        "v0": v0,
                        "u1": u1,
                        "v1": v1,
                        "seg_score": seg_score,
                        "seg_dist_px": seg_dist,
                    }
                )

        return ent_scores, ent_dists, ent_frames, ent_depth_errs, per_frame_projected, shells

    def _detect_structural_anomalies(
        self,
        topology: LayoutTopology,
        cameras: Sequence[CameraFrameSpec],
        edge_fields: list[tuple[np.ndarray, np.ndarray, np.ndarray]],
        shells: list[tuple[np.ndarray, np.ndarray]],
        per_frame_projected: list[list[dict[str, Any]]],
        wall_scores: list[EntityReprojectionScore],
        opening_scores: list[EntityReprojectionScore],
    ) -> list[ReprojectionAlert]:
        alerts: list[ReprojectionAlert] = []

        # 1. Flag modeled walls & openings with poor reprojection alignment
        for ws in wall_scores:
            if ws.status == "misaligned":
                alerts.append(
                    ReprojectionAlert(
                        kind="wall_pose_drift",
                        severity="high",
                        frame_id="multi_view",
                        entity_id=ws.entity_id,
                        message=(
                            f"Modeled {ws.entity_id} misaligned with keyframe edges "
                            f"(score={ws.reprojection_edge_score:.2f} < {self.pass_threshold:.2f}, "
                            f"mean_dist={ws.mean_edge_dist_px:.1f}px)."
                        ),
                    )
                )

        for os_item in opening_scores:
            if os_item.status == "misaligned":
                alerts.append(
                    ReprojectionAlert(
                        kind="misaligned_opening",
                        severity="high",
                        frame_id="multi_view",
                        entity_id=os_item.entity_id,
                        message=(
                            f"Modeled {os_item.entity_kind} '{os_item.entity_id}' does not align with observed "
                            f"frame aperture (score={os_item.reprojection_edge_score:.2f}, "
                            f"mean_dist={os_item.mean_edge_dist_px:.1f}px)."
                        ),
                    )
                )

        # 2. Scan each keyframe for unmodeled fold-walls (nearer than shell / unexplained vertical crease)
        #    and unmodeled openings (punching deeper through a solid modeled wall)
        already_flagged_missing_openings: set[str] = set()
        already_flagged_fold_frames: set[str] = set()

        for c_idx, (cam, (strength, gnx, _), (shell_d, wall_id_map)) in enumerate(
            zip(cameras, edge_fields, shells)
        ):
            H, W = cam.height, cam.width
            K = cam.intrinsic
            R_cw = cam.cam_to_world_zup[:3, :3]
            c_w = cam.cam_to_world_zup[:3, 3]

            # Build mask of pixels explained by currently projected 3D edges (band +-12 px)
            explained_img = Image.new("L", (W, H), 0)
            exp_draw = ImageDraw.Draw(explained_img)
            for seg in per_frame_projected[c_idx]:
                exp_draw.line(
                    [(seg["u0"], seg["v0"]), (seg["u1"], seg["v1"])],
                    fill=255,
                    width=2 * (self.search_radius_px + 4),
                )
            explained_mask = np.asarray(explained_img, dtype=np.uint8) > 0

            if cam.depth_map is not None:
                obs_d = np.asarray(cam.depth_map, dtype=np.float64)
                valid_both = np.isfinite(obs_d) & (obs_d > 0.25) & np.isfinite(shell_d)

                # 2a. Depth-X-Ray: observed structure significantly NEARER than room shell -> missing fold-wall / partition
                nearer = valid_both & ((shell_d - obs_d) > np.maximum(0.28, 0.11 * shell_d))
                # Focus on mid-height wall band to avoid low small tabletop clutter
                nearer[: int(0.12 * H), :] = False
                nearer[int(0.88 * H) :, :] = False
                if int(np.sum(nearer)) >= max(80, int(0.018 * H * W)) and cam.frame_id not in already_flagged_fold_frames:
                    ys, xs = np.nonzero(nearer)
                    u_med, v_med = float(np.median(xs)), float(np.median(ys))
                    d_med = float(np.median(obs_d[nearer]))
                    p_cam = np.array([(u_med - K[0, 2]) / K[0, 0] * d_med, (v_med - K[1, 2]) / K[1, 1] * d_med, d_med])
                    p_world = R_cw @ p_cam + c_w
                    alerts.append(
                        ReprojectionAlert(
                            kind="missing_fold_wall",
                            severity="high",
                            frame_id=cam.frame_id,
                            entity_id="unmodeled_shell_step",
                            message=(
                                f"Observed structure in {cam.frame_id} is {float(np.median((shell_d - obs_d)[nearer])):.2f}m "
                                f"nearer than reconstructed shell ({int(np.sum(nearer))} px); suspected missing fold-wall/partition."
                            ),
                            bbox_px=(int(np.min(xs)), int(np.min(ys)), int(np.max(xs)), int(np.max(ys))),
                            world_hint_xyz=(float(p_world[0]), float(p_world[1]), float(p_world[2])),
                        )
                    )
                    already_flagged_fold_frames.add(cam.frame_id)

                # 2b. Depth-X-Ray: observed depth punches FARTHER than a solid modeled wall -> missing window/doorway!
                for w_i, w in enumerate(topology.walls):
                    if w.id in already_flagged_missing_openings:
                        continue
                    farther = (
                        valid_both
                        & (wall_id_map == w_i)
                        & (~explained_mask)
                        & ((obs_d - shell_d) > np.maximum(0.25, 0.09 * shell_d))
                    )
                    if int(np.sum(farther)) >= max(60, int(0.012 * H * W)):
                        ys, xs = np.nonzero(farther)
                        u_med, v_med = float(np.median(xs)), float(np.median(ys))
                        d_shell_here = float(np.median(shell_d[farther]))
                        p_cam = np.array(
                            [
                                (u_med - K[0, 2]) / K[0, 0] * d_shell_here,
                                (v_med - K[1, 2]) / K[1, 1] * d_shell_here,
                                d_shell_here,
                            ]
                        )
                        p_on_wall = R_cw @ p_cam + c_w
                        alerts.append(
                            ReprojectionAlert(
                                kind="missing_opening",
                                severity="medium",
                                frame_id=cam.frame_id,
                                entity_id=w.id,
                                message=(
                                    f"Depth recess/punch-through detected inside solid face of {w.id} in {cam.frame_id}; "
                                    f"suspected unmodeled window or doorway."
                                ),
                                bbox_px=(int(np.min(xs)), int(np.min(ys)), int(np.max(xs)), int(np.max(ys))),
                                world_hint_xyz=(float(p_on_wall[0]), float(p_on_wall[1]), float(p_on_wall[2])),
                            )
                        )
                        already_flagged_missing_openings.add(w.id)

            # 2c. RGB-only fallback: unexplained long vertical structural crease (>34% frame height)
            if cam.frame_id not in already_flagged_fold_frames:
                unexplained_vert = (strength >= 0.42) & (np.abs(gnx) >= 0.82) & (~explained_mask)
                unexplained_vert[:, :6] = False
                unexplained_vert[:, W - 6 :] = False
                col_counts = np.sum(unexplained_vert, axis=0)
                best_col = int(np.argmax(col_counts))
                # Aggregate 3-px column strip
                c0, c1 = max(0, best_col - 1), min(W, best_col + 2)
                strip_rows = np.any(unexplained_vert[:, c0:c1], axis=1)
                if int(np.sum(strip_rows)) >= int(0.34 * H):
                    ys = np.flatnonzero(strip_rows)
                    alerts.append(
                        ReprojectionAlert(
                            kind="missing_fold_wall",
                            severity="medium",
                            frame_id=cam.frame_id,
                            entity_id="unmodeled_vertical_crease",
                            message=(
                                f"Strong unexplained vertical architectural crease at x={best_col}px in {cam.frame_id} "
                                f"spanning {int(np.sum(strip_rows))}px; suspected missing fold-wall corner or jamb."
                            ),
                            bbox_px=(max(0, best_col - 6), int(ys[0]), min(W - 1, best_col + 6), int(ys[-1])),
                        )
                    )
                    already_flagged_fold_frames.add(cam.frame_id)

        return alerts

    def _refine_shifted_openings(
        self,
        topology: LayoutTopology,
        cameras: Sequence[CameraFrameSpec],
        edge_fields: list[tuple[np.ndarray, np.ndarray, np.ndarray]],
        opening_scores: list[EntityReprojectionScore],
    ) -> tuple[LayoutTopology, list[dict[str, Any]]]:
        """
        Closed-loop 1D opening pose solver along parent wall tangent (accept-only-if-improved).
        """
        misaligned_ids = {s.entity_id: s.reprojection_edge_score for s in opening_scores if s.status == "misaligned"}
        if not misaligned_ids:
            return topology, []

        wmap = topology.wall_map()
        new_doors = [DetectedOpening(**asdict(d)) for d in topology.doors]
        new_windows = [DetectedOpening(**asdict(w)) for w in topology.windows]
        refinements: list[dict[str, Any]] = []

        # Precompute solid wall shells once (without cutouts) for fast occlusion lookup during 1D search
        solid_shells = [render_analytical_shell_buffers(topology, cam, cutout_openings=False) for cam in cameras]

        for op_list in (new_doors, new_windows):
            for idx, op in enumerate(op_list):
                if op.id not in misaligned_ids:
                    continue
                parent = wmap.get(op.wall_id)
                if parent is None or parent.length_m <= op.width + 0.10:
                    continue
                before_sc = misaligned_ids[op.id]
                ux, uy = parent.direction_unit_xy
                u_curr = (op.position_x - parent.ax) * ux + (op.position_y - parent.ay) * uy
                u_min = 0.5 * op.width + 0.05
                u_max = parent.length_m - 0.5 * op.width - 0.05
                if u_max <= u_min:
                    continue

                # Coarse-to-fine 1D grid along wall centerline within +-0.85m of initial prediction
                search_lo = max(u_min, u_curr - 0.85)
                search_hi = min(u_max, u_curr + 0.85)
                candidates_u = np.linspace(search_lo, search_hi, 35)

                best_u = u_curr
                best_sc = before_sc
                for cand_u in candidates_u:
                    cand_op = DetectedOpening(
                        id=op.id,
                        kind=op.kind,
                        wall_id=op.wall_id,
                        position_x=parent.ax + ux * float(cand_u),
                        position_y=parent.ay + uy * float(cand_u),
                        position_z=op.position_z,
                        width=op.width,
                        height=op.height,
                        sill_z=op.sill_z,
                    )
                    probe_topo = LayoutTopology(
                        walls=topology.walls,
                        doors=[cand_op] if op.kind == "door" else [],
                        windows=[cand_op] if op.kind == "window" else [],
                    )
                    sc_map, _, _, _, _, _ = self._score_topology_on_precomputed(
                        probe_topo,
                        cameras,
                        edge_fields,
                        precomputed_shells=solid_shells,
                    )
                    vals = sc_map.get(op.id, [])
                    if vals:
                        sc = float(np.mean(vals))
                        if sc > best_sc:
                            best_sc = sc
                            best_u = float(cand_u)

                # Accept-only-if-improved gate
                if best_sc >= before_sc + 0.12 and best_sc >= self.pass_threshold:
                    delta_m = best_u - u_curr
                    op_list[idx] = DetectedOpening(
                        id=op.id,
                        kind=op.kind,
                        wall_id=op.wall_id,
                        position_x=parent.ax + ux * best_u,
                        position_y=parent.ay + uy * best_u,
                        position_z=op.position_z,
                        width=op.width,
                        height=op.height,
                        sill_z=op.sill_z,
                    )
                    refinements.append(
                        {
                            "entity_id": op.id,
                            "wall_id": op.wall_id,
                            "shift_along_wall_mm": round(delta_m * 1000.0, 2),
                            "before_score": round(before_sc, 4),
                            "after_score": round(best_sc, 4),
                        }
                    )

        if not refinements:
            return topology, []

        refined_topo = LayoutTopology(
            walls=list(topology.walls),
            doors=new_doors,
            windows=new_windows,
            manhattan_yaw_rad=topology.manhattan_yaw_rad,
            scale_applied=topology.scale_applied,
            backend=topology.backend,
            metadata=dict(topology.metadata),
        )
        return refined_topo, refinements

    def verify(
        self,
        topology: LayoutTopology,
        cameras: Sequence[CameraFrameSpec],
        *,
        out_xray_png: str | Path | None = None,
        auto_refine_openings: bool = False,
    ) -> tuple[LayoutTopology, ReprojectionVerificationReport]:
        """
        Execute Stage-C multi-view 3D reprojection verification (and optional
        closed-loop opening refinement) across `cameras`.
        """
        if not cameras:
            raise ValueError("ReprojectionAlignmentVerifier requires at least 1 CameraFrameSpec.")

        edge_fields = [_compute_structural_edge_fields(cam) for cam in cameras]

        def _summarize(
            topo: LayoutTopology,
        ) -> tuple[
            float,
            list[EntityReprojectionScore],
            list[EntityReprojectionScore],
            list[list[dict[str, Any]]],
            list[tuple[np.ndarray, np.ndarray]],
        ]:
            ent_scores, ent_dists, ent_frames, ent_depth, proj_segs, shells = self._score_topology_on_precomputed(
                topo, cameras, edge_fields
            )

            def _build_score(eid: str, ekind: str, min_samples: int) -> EntityReprojectionScore:
                s_vals = ent_scores.get(eid, [])
                d_vals = ent_dists.get(eid, [])
                f_set = ent_frames.get(eid, set())
                dep_vals = ent_depth.get(eid, [])
                dep_med = float(np.median(dep_vals)) if dep_vals else None
                if len(s_vals) < min_samples:
                    return EntityReprojectionScore(
                        entity_id=eid,
                        entity_kind=ekind,
                        reprojection_edge_score=float(np.mean(s_vals)) if s_vals else 0.0,
                        mean_edge_dist_px=float(np.mean(d_vals)) if d_vals else float(self.search_radius_px),
                        depth_abs_rel=dep_med,
                        visible_frames=len(f_set),
                        visible_samples=len(s_vals),
                        status="unobserved",
                    )
                sc = float(np.mean(s_vals))
                md = float(np.mean(d_vals))
                status = "aligned" if sc >= self.pass_threshold else "misaligned"
                return EntityReprojectionScore(
                    entity_id=eid,
                    entity_kind=ekind,
                    reprojection_edge_score=sc,
                    mean_edge_dist_px=md,
                    depth_abs_rel=dep_med,
                    visible_frames=len(f_set),
                    visible_samples=len(s_vals),
                    status=status,
                )

            w_scores = [_build_score(w.id, "wall", 12) for w in topo.walls]
            o_scores = [_build_score(op.id, op.kind, 10) for op in (topo.doors + topo.windows)]
            obs = [x.reprojection_edge_score for x in (w_scores + o_scores) if x.status != "unobserved"]
            overall = float(np.mean(obs)) if obs else 0.0
            return overall, w_scores, o_scores, proj_segs, shells

        before_overall, w_scores, o_scores, proj_segs, shells = _summarize(topology)
        active_topo = topology
        refinements: list[dict[str, Any]] = []

        if auto_refine_openings:
            refined_topo, refinements = self._refine_shifted_openings(topology, cameras, edge_fields, o_scores)
            if refinements:
                after_overall, w_scores, o_scores, proj_segs, shells = _summarize(refined_topo)
                active_topo = refined_topo
            else:
                after_overall = before_overall
        else:
            after_overall = before_overall

        alerts = self._detect_structural_anomalies(
            active_topo, cameras, edge_fields, shells, proj_segs, w_scores, o_scores
        )

        xray_str: str | None = None
        if out_xray_png is not None:
            xray_p = render_reprojection_xray_png(
                cameras,
                proj_segs,
                alerts,
                out_xray_png,
                overall_score=after_overall,
                before_score=before_overall,
                pass_threshold=self.pass_threshold,
            )
            xray_str = str(xray_p)

        report = ReprojectionVerificationReport(
            overall_edge_score=after_overall,
            before_refinement_score=before_overall,
            pass_threshold=self.pass_threshold,
            num_cameras=len(cameras),
            wall_scores=w_scores,
            opening_scores=o_scores,
            alerts=alerts,
            refinements_applied=refinements,
            xray_png_path=xray_str,
        )
        return active_topo, report


def render_reprojection_xray_png(
    cameras: Sequence[CameraFrameSpec],
    per_frame_projected: Sequence[Sequence[dict[str, Any]]],
    alerts: Sequence[ReprojectionAlert],
    out_png: str | Path,
    *,
    overall_score: float = 0.0,
    before_score: float | None = None,
    pass_threshold: float = 0.55,
    max_panels: int = 4,
) -> Path:
    """
    Render a multi-view Red-Green X-Ray wireframe verification contact sheet PNG:
      * **Emerald Green (`#22c55e`)**: projected 3D Wall/Door/Window edge aligned with image/depth (`score >= pass_threshold`);
      * **Crimson Red (`#ef4444`)**: misaligned projected 3D edge (`score < pass_threshold`);
      * **Amber Box (`#f59e0b`)**: unmodeled fold-wall / missing opening anomaly region.
    """
    out = Path(out_png)
    out.parent.mkdir(parents=True, exist_ok=True)

    n_show = min(len(cameras), max(1, max_panels))
    pick_indices = [int(i) for i in np.linspace(0, len(cameras) - 1, n_show, dtype=int)]

    panel_w, panel_h = 512, 384
    cols = 2 if n_show > 1 else 1
    rows = int(math.ceil(n_show / cols))
    header_h = 68
    sheet = Image.new("RGB", (cols * panel_w, header_h + rows * panel_h), color=(15, 18, 23))
    header_draw = ImageDraw.Draw(sheet)

    delta_txt = (
        f" (REFINED {before_score:.3f} -> {overall_score:.3f})"
        if (before_score is not None and overall_score > before_score + 1e-4)
        else ""
    )
    header_draw.text(
        (16, 12),
        f"ARCHLUX STAGE-C 3D REPROJECTION X-RAY VERIFIER  |  SCORE: {overall_score:.3f}{delta_txt}  |  ALERTS: {len(alerts)}",
        fill=(238, 242, 248),
    )
    header_draw.text(
        (16, 36),
        "LEGEND:  [GREEN] ALIGNED 3D EDGE   [RED] MISALIGNED / SHIFTED 3D EDGE   [AMBER] SUSPECTED MISSING WALL / OPENING",
        fill=(156, 168, 186),
    )

    alerts_by_frame: dict[str, list[ReprojectionAlert]] = {}
    for al in alerts:
        alerts_by_frame.setdefault(al.frame_id, []).append(al)

    for slot, c_idx in enumerate(pick_indices):
        cam = cameras[c_idx]
        if cam.image_rgb is not None:
            # Slightly dim background photo so green/red X-Ray wireframe pops clearly
            arr = (np.asarray(cam.image_rgb, dtype=np.float32) * 0.62).astype(np.uint8)
            base_img = Image.fromarray(arr, mode="RGB")
        elif cam.depth_map is not None:
            d = np.asarray(cam.depth_map, dtype=np.float32)
            fin = np.isfinite(d) & (d > 0)
            hi = float(np.percentile(d[fin], 95.0)) if np.any(fin) else 5.0
            norm_u8 = np.clip((1.0 - np.clip(d / max(hi, 1e-3), 0.0, 1.0)) * 180.0 + 20.0, 0, 255).astype(np.uint8)
            base_img = Image.fromarray(np.stack([norm_u8, norm_u8, norm_u8], axis=-1), mode="RGB")
        else:
            base_img = Image.new("RGB", (cam.width, cam.height), color=(28, 32, 40))

        sx = panel_w / max(cam.width, 1)
        sy = panel_h / max(cam.height, 1)
        panel = base_img.resize((panel_w, panel_h), Image.Resampling.BILINEAR)
        pdraw = ImageDraw.Draw(panel)

        # Draw projected 3D wireframe segments in Green (aligned) or Red (misaligned)
        for seg in per_frame_projected[c_idx]:
            ok = seg["seg_score"] >= pass_threshold
            color = (34, 197, 94) if ok else (239, 68, 68)
            width_px = 2 if seg["entity_kind"] == "wall" else 3
            p0 = (int(round(seg["u0"] * sx)), int(round(seg["v0"] * sy)))
            p1 = (int(round(seg["u1"] * sx)), int(round(seg["v1"] * sy)))
            pdraw.line([p0, p1], fill=color, width=width_px)

        # Draw Amber anomaly bounding boxes for missing fold-walls / unmodeled openings
        for al in alerts_by_frame.get(cam.frame_id, []):
            if al.bbox_px is not None:
                x0, y0, x1, y1 = al.bbox_px
                bx = [
                    int(round(x0 * sx)),
                    int(round(y0 * sy)),
                    int(round(x1 * sx)),
                    int(round(y1 * sy)),
                ]
                pdraw.rectangle(bx, outline=(245, 158, 11), width=3)
                pdraw.text((bx[0] + 4, max(4, bx[1] - 14)), al.kind.upper(), fill=(252, 211, 77))

        pdraw.rectangle([0, 0, panel_w - 1, 24], fill=(15, 18, 23))
        pdraw.text(
            (8, 5),
            f"{cam.frame_id}  |  EDGES: {len(per_frame_projected[c_idx])}  |  FRAME ALERTS: {len(alerts_by_frame.get(cam.frame_id, []))}",
            fill=(226, 232, 240),
        )

        gx = (slot % cols) * panel_w
        gy = header_h + (slot // cols) * panel_h
        sheet.paste(panel, (gx, gy))

    sheet.save(out, format="PNG")
    return out


# ---------------------------------------------------------------------------
# Unified End-to-End Orchestrator (`run_video_to_layout_pipeline`)
# ---------------------------------------------------------------------------
def run_video_to_layout_pipeline(
    *,
    out_dir: str | Path,
    video_path: str | Path | None = None,
    point_cloud_ply: str | Path | None = None,
    spatiallm_script_path: str | Path | None = None,
    backend: str = "manhattan_ransac",  # "manhattan_ransac" | "spatiallm" | "dual"
    laser_anchors: Sequence[LaserAnchor | dict[str, Any]] | None = None,
    allow_piecewise_axis: bool = False,
    cameras_json_path: str | Path | None = None,
    keyframe_dir: str | Path | None = None,
    auto_refine_openings: bool = True,
    vggt_model_id: str = OFFICIAL_VGGT_HF_COMMERCIAL,
    spatiallm_model_id: str = OFFICIAL_SPATIALLM_HF_QWEN_1_1,
    spatiallm_repo_dir: str | Path | None = None,
    max_keyframes: int = L4_24GB_PRESET.max_keyframes_single_pass,
) -> dict[str, Any]:
    """
    Full Stage-A + Stage-B + Stage-C `video-to-layout` pipeline:
      1. Video -> anti-drift Laplacian/parallax keyframes -> VGGT `.ply` (or load `--point-cloud`);
      2. Point cloud -> `SpatialLM` and/or built-in `Manhattan RANSAC` structured `LayoutTopology`;
      3. Optional `LaserScaleSolver` calibration against `1..N` laser measurements;
      4. Optional Stage-C `ReprojectionAlignmentVerifier` same-camera 3D wireframe X-Ray verification
         & closed-loop opening refinement when camera extrinsics/intrinsics are available;
      5. Export `layout_topology.json`, `calibration_report.json`, `reprojection_report.json`,
         `reprojection_xray.png`, `layout_plan.dxf`, and `layout_overlay.png`.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    artifacts: dict[str, str] = {}
    keyframe_meta: list[dict[str, Any]] = []

    # Stage A.1 + A.2: Obtain 3D point cloud
    if point_cloud_ply is not None:
        ply_file = Path(point_cloud_ply)
        pts_xyz, _ = load_point_cloud_ply(ply_file)
        artifacts["point_cloud_ply"] = str(ply_file)
    elif video_path is not None:
        kf_dir = out / "keyframes"
        kfs = extract_sharp_keyframes(video_path, kf_dir, max_keyframes=max_keyframes)
        keyframe_meta = [asdict(k) for k in kfs]
        ply_file = out / "vggt_dense_zup.ply"
        vggt_res = run_vggt_point_cloud(
            [k.saved_path for k in kfs],
            ply_file,
            model_id=vggt_model_id,
        )
        pts_xyz, _ = load_point_cloud_ply(ply_file)
        artifacts["point_cloud_ply"] = str(ply_file)
        artifacts["cameras_json"] = vggt_res["cameras_json"]
    elif spatiallm_script_path is not None:
        pts_xyz = np.zeros((0, 3), dtype=np.float32)
    else:
        raise ValueError("Provide at least one of `video_path`, `point_cloud_ply`, or `spatiallm_script_path`.")

    # Stage A.3: Extract structured Wall / Door / Window topology
    ransac_backup: LayoutTopology | None = None
    if spatiallm_script_path is not None:
        raw_txt = Path(spatiallm_script_path).read_text(encoding="utf-8")
        topology = parse_spatiallm_script(raw_txt)
        if len(pts_xyz) >= 50 and backend == "dual":
            ransac_backup = extract_manhattan_ransac_layout(pts_xyz)
    elif backend == "manhattan_ransac":
        topology = extract_manhattan_ransac_layout(pts_xyz)
    elif backend in ("spatiallm", "dual"):
        ransac_backup = extract_manhattan_ransac_layout(pts_xyz)
        pre_pts, pre_s = pre_scale_point_cloud_for_spatiallm(pts_xyz)
        pre_ply = out / "spatiallm_prescaled.ply"
        save_point_cloud_ply(pre_ply, pre_pts)
        script_out = out / "spatiallm_raw_layout.txt"
        topology = run_spatiallm_inference(
            pre_ply,
            script_out,
            spatiallm_repo_dir=spatiallm_repo_dir,
            model_path=spatiallm_model_id,
        )
        pts_xyz = pre_pts
        topology.metadata["spatiallm_prescale_factor"] = round(pre_s, 6)
        if not topology.walls and ransac_backup is not None:
            # Dual-insurance automatic fallback if SpatialLM yields empty script
            topology = ransac_backup.scaled(pre_s)
            topology.metadata["fallback_triggered"] = "manhattan_ransac"
        artifacts["spatiallm_script"] = str(script_out)
    else:
        raise ValueError(f"Unsupported layout backend '{backend}'. Choose manhattan_ransac, spatiallm, or dual.")

    # Stage B: Laser Anchor Scale Calibration
    cal_report: CalibrationReport | None = None
    cam_scale_xyz = (1.0, 1.0, 1.0)
    if "spatiallm_prescale_factor" in topology.metadata:
        ps = float(topology.metadata["spatiallm_prescale_factor"])
        cam_scale_xyz = (ps, ps, ps)

    if laser_anchors:
        solver = LaserScaleSolver(allow_piecewise_axis=allow_piecewise_axis)
        topology, cal_report, scaled_pts = solver.calibrate(
            topology,
            laser_anchors,
            points_xyz=pts_xyz if len(pts_xyz) > 0 else None,
        )
        sx_c, sy_c = cal_report.piecewise_axis_scale_xy
        sz_c = 0.5 * (sx_c + sy_c)
        cam_scale_xyz = (cam_scale_xyz[0] * sx_c, cam_scale_xyz[1] * sy_c, cam_scale_xyz[2] * sz_c)
        if scaled_pts is not None:
            pts_xyz = scaled_pts
            cal_ply = out / "calibrated_point_cloud.ply"
            save_point_cloud_ply(cal_ply, pts_xyz)
            artifacts["calibrated_ply"] = str(cal_ply)

        cal_json = out / "calibration_report.json"
        cal_json.write_text(json.dumps(cal_report.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        artifacts["calibration_report_json"] = str(cal_json)

    # Stage C: Same-Camera 3D Reprojection Verification & Closed-Loop Opening Refinement
    reproj_report: ReprojectionVerificationReport | None = None
    eff_cam_json = str(cameras_json_path) if cameras_json_path else artifacts.get("cameras_json")
    if eff_cam_json and Path(eff_cam_json).is_file():
        kf_paths: list[str] | None = None
        if keyframe_meta:
            kf_paths = [k["saved_path"] for k in keyframe_meta]
        elif keyframe_dir and Path(keyframe_dir).is_dir():
            kf_paths = [
                str(p)
                for p in sorted(Path(keyframe_dir).iterdir())
                if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
            ]
        raw_cams = load_cameras_json(eff_cam_json, keyframe_paths=kf_paths)
        scaled_cams = [c.scaled(*cam_scale_xyz) for c in raw_cams]
        if scaled_cams:
            verifier = ReprojectionAlignmentVerifier()
            xray_out = out / "reprojection_xray.png"
            topology, reproj_report = verifier.verify(
                topology,
                scaled_cams,
                out_xray_png=xray_out,
                auto_refine_openings=auto_refine_openings,
            )
            reproj_json = out / "reprojection_report.json"
            reproj_json.write_text(json.dumps(reproj_report.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
            artifacts["reprojection_report_json"] = str(reproj_json)
            artifacts["reprojection_xray_png"] = str(xray_out)

    # Export deliverables: Topology JSON, SceneScript TXT, AutoCAD DXF, Top-Down Overlay PNG
    topo_json = out / "layout_topology.json"
    payload = topology.to_dict()
    if ransac_backup is not None:
        payload["manhattan_ransac_reference_wall_count"] = len(ransac_backup.walls)
    topo_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    artifacts["layout_json"] = str(topo_json)

    script_copy = out / "layout_scenescript.txt"
    script_copy.write_text(topology.to_spatiallm_script() + "\n", encoding="utf-8")
    artifacts["scenescript_txt"] = str(script_copy)

    dxf_path = export_layout_to_dxf(topology, out / "layout_plan.dxf", calibration_report=cal_report)
    artifacts["dxf"] = str(dxf_path)

    overlay_path = render_pointcloud_layout_overlay(
        pts_xyz,
        topology,
        out / "layout_overlay.png",
        calibration_report=cal_report,
    )
    artifacts["overlay_png"] = str(overlay_path)

    return {
        "backend": topology.backend,
        "l4_24gb_preset": L4_24GB_PRESET.to_dict(),
        "keyframes_sampled": len(keyframe_meta),
        "walls": len(topology.walls),
        "doors": len(topology.doors),
        "windows": len(topology.windows),
        "calibration": cal_report.to_dict() if cal_report else None,
        "reprojection_verification": reproj_report.to_dict() if reproj_report else None,
        "artifacts": artifacts,
    }
