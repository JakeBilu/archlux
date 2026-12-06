"""
ArchLux Unattended Closed-Loop A/B Evolution Lab & Quantitative Judge
=====================================================================

Evaluates architectural interior renders across four orthogonal, physically
interpretable photographic quality axes (each normalized to 0–100):

1. **Texture Micro-Detail Retention (`texture_microdetail_score`)**:
   Measures midtone high-frequency material pore & weave preservation via
   Laplacian variance and signal-to-noise ratio (penalizing both waxy OIDN
   smearing and un-denoised Monte Carlo salt-and-pepper noise).
2. **Dual-Temperature Airiness & Zero Yellow-Soup Cast (`color_balance_airiness_score`)**:
   Evaluates neutral-cool daylight purity in bright white surfaces (ceilings,
   pillows, window sheer) alongside healthy localized warm-accent chroma
   separation (warm wood & 2700K LED strips), heavily penalizing global amber
   wash across the frame.
3. **Contact Shadow Depth & Grounding (`contact_shadow_depth_score`)**:
   Quantifies dynamic range anchoring (`p02`–`p05` dark contact floor vs `p50`
   midtones) and lower-frame shadow contrast so furniture reads heavy and
   grounded rather than floating in flat fill light.
4. **Daytime Window Halation & Highlight Latitude (`window_halation_realism_score`)**:
   Rewards realistic daytime highlight latitude where bright window/lamp
   highlights reach `0.97–1.00` with smooth optical shoulder gradients while
   interior wall midtones stay in the comfortable `0.42–0.58` editorial zone
   (penalizing artificially grey-capped windows `p99 < 0.90`).

Supports rapid multi-generation evolutionary parameter sweeps over downloaded
linear HDR EXR frames on CPU (20–40+ candidates in seconds).
"""

from __future__ import annotations

import itertools
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from PIL import Image

from archlux.vfb import VFBConfig, load_linear_exr, process_vfb_array


@dataclass
class RenderScorecard:
    """Four-axis quantitative architectural photography quality scorecard."""

    texture_microdetail_score: float
    color_balance_airiness_score: float
    contact_shadow_depth_score: float
    window_halation_realism_score: float
    total_score: float
    metrics: dict[str, float]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _laplacian_3x3(gray: np.ndarray) -> np.ndarray:
    """Fast vectorized 3x3 discrete Laplacian (pure NumPy, zero external deps)."""
    p = np.pad(gray, 1, mode="reflect")
    return (
        -4.0 * p[1:-1, 1:-1]
        + p[:-2, 1:-1]
        + p[2:, 1:-1]
        + p[1:-1, :-2]
        + p[1:-1, 2:]
    )


def _box_blur_3x3(gray: np.ndarray) -> np.ndarray:
    p = np.pad(gray, 1, mode="reflect")
    return (
        p[:-2, :-2] + p[:-2, 1:-1] + p[:-2, 2:]
        + p[1:-1, :-2] + p[1:-1, 1:-1] + p[1:-1, 2:]
        + p[2:, :-2] + p[2:, 1:-1] + p[2:, 2:]
    ) / 9.0


def _median_3x3(gray: np.ndarray) -> np.ndarray:
    """Fast vectorized 3x3 median filter for true salt-and-pepper speckle detection."""
    p = np.pad(gray, 1, mode="reflect")
    stack = np.stack(
        [
            p[:-2, :-2], p[:-2, 1:-1], p[:-2, 2:],
            p[1:-1, :-2], p[1:-1, 1:-1], p[1:-1, 2:],
            p[2:, :-2], p[2:, 1:-1], p[2:, 2:],
        ],
        axis=0,
    )
    return np.median(stack, axis=0)


def _resize_canonical(img: np.ndarray, target_width: int = 1280) -> np.ndarray:
    """Scale image to canonical width for resolution-invariant frequency metrics."""
    h, w = img.shape[:2]
    if w == target_width or w <= 256:
        return img
    new_h = max(16, int(round(h * (target_width / float(w)))))
    u8 = np.clip(np.rint(img * 255.0), 0, 255).astype(np.uint8)
    resized = Image.fromarray(u8, mode="RGB").resize(
        (target_width, new_h), Image.Resampling.LANCZOS
    )
    return np.asarray(resized, dtype=np.float32) / 255.0


def evaluate_srgb_array(srgb: np.ndarray) -> RenderScorecard:
    """
    Score a display sRGB image (float32 in [0, 1], shape HxWx3) across the four
    ArchLux architectural photography metrics (resolution-normalized at 1280px).
    """
    img_raw = np.clip(srgb, 0.0, 1.0).astype(np.float32)
    img = _resize_canonical(img_raw, target_width=1280)
    h, w = img.shape[:2]
    r, g, b = img[:, :, 0], img[:, :, 1], img[:, :, 2]
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b

    # ------------------------------------------------------------------
    # 1. High-Frequency Texture Pore Retention (Laplacian + Fine Gradient)
    # ------------------------------------------------------------------
    # Focus on well-exposed architectural surfaces (midtones 0.12..0.88)
    mid_mask = (luma >= 0.12) & (luma <= 0.88)
    lap = _laplacian_3x3(luma)
    smooth = _box_blur_3x3(luma)
    hf_energy = float(np.sqrt(np.mean(lap[mid_mask] ** 2))) if np.any(mid_mask) else 0.0
    grad_x = np.abs(np.diff(smooth, axis=1))
    grad_y = np.abs(np.diff(smooth, axis=0))
    struct_grad = float(0.5 * (np.mean(grad_x) + np.mean(grad_y)))

    # True un-denoised Monte Carlo firefly/speckle check via 3x3 median residual:
    # Real wood/linen textures follow local lines/patterns (low median residual),
    # whereas raw path-tracing noise spikes diverge sharply from their 8 neighbors.
    med = _median_3x3(luma)
    speckle_rms = float(np.sqrt(np.mean((luma[mid_mask] - med[mid_mask]) ** 2))) if np.any(mid_mask) else 0.0
    speckle_ratio = speckle_rms / max(struct_grad, 1e-4)

    # Calibrated against human editorial benchmarks (hf_energy ~0.065..0.095, struct_grad ~0.008..0.014)
    # vs waxy beauty-denoised renders (hf_energy ~0.020..0.032, struct_grad ~0.003..0.004)
    tex_raw = 100.0 * (1.0 - math.exp(-hf_energy / 0.042))
    struct_bonus = 100.0 * (1.0 - math.exp(-struct_grad / 0.0052))
    noise_penalty = max(0.0, (speckle_ratio - 2.6) * 18.0) if speckle_rms > 0.018 else 0.0
    texture_score = float(np.clip(0.55 * tex_raw + 0.45 * struct_bonus - noise_penalty, 0.0, 100.0))

    # ------------------------------------------------------------------
    # 2. Dual-Temperature Cold-Warm Airiness & Zero Yellow-Soup Cast
    # ------------------------------------------------------------------
    # Inspect bright daylight surfaces (top 25% luminance): pure white ceilings,
    # hotel pillows, and sunlit sheer should be near-neutral (low R-B yellow bias!).
    p75 = float(np.percentile(luma, 75))
    hi_mask = luma >= max(p75, 0.55)
    if np.any(hi_mask):
        hi_rb = float(np.mean(r[hi_mask] - b[hi_mask]))
        hi_gb = float(np.mean(g[hi_mask] - b[hi_mask]))
    else:
        hi_rb, hi_gb = 0.0, 0.0

    # Global yellow cast metric across the upper half (ceiling + upper wall)
    top_half_rb = float(np.mean(r[: h // 2, :] - b[: h // 2, :]))
    # Ideal bright highlight R-B bias: -0.015 .. +0.055 (crisp airy white).
    # A yellow-soup render has hi_rb ~ +0.16..+0.24!
    yellow_excess = max(0.0, hi_rb - 0.045) + 0.5 * max(0.0, hi_gb - 0.035)
    blue_excess = max(0.0, -hi_rb - 0.045)
    neutrality_score = 100.0 * math.exp(-((yellow_excess / 0.095) ** 1.6) - ((blue_excess / 0.08) ** 2))

    # Dual-temperature dynamic separation: std(R - B) across frame indicates
    # coexistence of cool-neutral daylight zones AND rich warm wood/2700K LED zones!
    rb_map = r - b
    rb_spread = float(np.percentile(rb_map, 92) - np.percentile(rb_map, 12))
    # Healthy architectural cold-warm contrast spread: 0.14..0.34
    contrast_temp_score = 100.0 * math.exp(-((max(0.0, 0.18 - rb_spread) / 0.10) ** 2))
    if rb_spread > 0.45:
        contrast_temp_score *= math.exp(-((rb_spread - 0.45) / 0.25) ** 2)

    color_balance_score = float(np.clip(0.72 * neutrality_score + 0.28 * contrast_temp_score, 0.0, 100.0))

    # ------------------------------------------------------------------
    # 3. Contact Shadow Depth & Furniture Grounding
    # ------------------------------------------------------------------
    p02 = float(np.percentile(luma, 2))
    p05 = float(np.percentile(luma, 5))
    p50 = float(np.percentile(luma, 50))
    p95 = float(np.percentile(luma, 95))

    # Lower 40% of frame contains floor, bed bases, crib legs & skirting contact shadows
    lower_luma = luma[int(h * 0.55) :, :]
    lower_p03 = float(np.percentile(lower_luma, 3))
    lower_p50 = float(np.percentile(lower_luma, 50))
    lower_contrast = lower_p50 - lower_p03

    # Ideal anchored dark floor p02 in [0.015, 0.090]; milky lifted shadows (>0.16) or crushed black (<0.004) lose points
    if p02 < 0.012:
        toe_score = 100.0 * (p02 / 0.012) ** 0.5
    elif p02 <= 0.085:
        toe_score = 100.0
    else:
        toe_score = 100.0 * math.exp(-((p02 - 0.085) / 0.09) ** 1.5)

    # Dynamic span (p95 - p05) should be rich (~0.62..0.88)
    dr_span = p95 - p05
    dr_score = 100.0 * math.exp(-((max(0.0, 0.68 - dr_span) / 0.22) ** 2))
    # Lower-frame grounding contrast should be healthy (~0.30..0.55)
    ground_score = 100.0 * math.exp(-((max(0.0, 0.34 - lower_contrast) / 0.16) ** 2))
    contact_shadow_score = float(np.clip(0.40 * toe_score + 0.35 * dr_score + 0.25 * ground_score, 0.0, 100.0))

    # ------------------------------------------------------------------
    # 4. Daytime Window Halation Realism & Midtone Comfort
    # ------------------------------------------------------------------
    luma_mean = float(np.mean(luma))
    p99 = float(np.percentile(luma, 99))
    p995 = float(np.percentile(luma, 99.5))
    pct_clipped = float(np.mean(luma >= 0.996) * 100.0)
    pct_luminous = float(np.mean(luma >= 0.94) * 100.0)

    # Peak highlight should breathe cleanly into [0.95, 0.996] (penalize dim capped p99 < 0.88)
    if p995 >= 0.960:
        peak_score = 100.0
    else:
        peak_score = 100.0 * math.exp(-((0.960 - p995) / 0.10) ** 2)

    # Dead-flat 1.000 white sheer core detector: reward subtle vertical fold modulation!
    gx_luma = np.abs(np.diff(luma, axis=1, append=luma[:, -1:]))
    lum_zone = luma >= 0.94
    dead_flat_white = (luma >= 0.996) & (gx_luma < 0.001)
    dead_flat_pct = float(np.mean(dead_flat_white) * 100.0)
    lum_zone_pct = float(np.mean(lum_zone) * 100.0)
    dead_flat_share = (dead_flat_pct / max(lum_zone_pct, 1e-4)) * 100.0 if lum_zone_pct >= 0.5 else 0.0
    lum_zone_horiz_grad = float(np.mean(gx_luma[lum_zone])) if np.any(lum_zone) else 0.0

    # Penalize dead-flat white blobs inside large daytime windows (>3.5% dead-flat frame area)
    clip_penalty = max(0.0, (dead_flat_pct - 2.5) * 6.5)

    # Interior midtone comfort zone: mean luma ideally around 0.46..0.58 (p50 around 0.44..0.56)
    mid_err = max(0.0, abs(luma_mean - 0.52) - 0.06)
    midtone_score = 100.0 * math.exp(-((mid_err / 0.14) ** 2))

    # Smoothness of highlight shoulder (soft optical halation produces continuous pixels in 0.86..0.995)
    halo_band = float(np.mean((luma >= 0.86) & (luma < 0.995)) * 100.0)
    halo_score = 100.0 * (1.0 - math.exp(-halo_band / 2.2))

    window_halation_score = float(
        np.clip(
            0.38 * peak_score + 0.37 * midtone_score + 0.25 * halo_score - clip_penalty,
            0.0,
            100.0,
        )
    )

    # Coral / salmon hyper-saturated warm LED wash telemetry (for G9 champagne chroma audit)
    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    cdelta = cmax - cmin
    hsv_sat = np.where(cmax > 1e-5, cdelta / np.maximum(cmax, 1e-5), 0.0)
    hsv_hue = np.zeros_like(cmax)
    m_r = (cdelta > 1e-5) & (cmax == r)
    m_g = (cdelta > 1e-5) & (cmax == g) & (~m_r)
    m_b = (cdelta > 1e-5) & (cmax == b) & (~m_r) & (~m_g)
    hsv_hue[m_r] = 60.0 * (((g[m_r] - b[m_r]) / cdelta[m_r]) % 6.0)
    hsv_hue[m_g] = 60.0 * (((b[m_g] - r[m_g]) / cdelta[m_g]) + 2.0)
    hsv_hue[m_b] = 60.0 * (((r[m_b] - g[m_b]) / cdelta[m_b]) + 4.0)
    coral_mask = (hsv_hue >= 2.0) & (hsv_hue <= 28.0) & (hsv_sat > 0.50) & (luma >= 0.35) & (luma <= 0.88)
    warm_wall_mask = (hsv_hue >= 2.0) & (hsv_hue <= 36.0) & (hsv_sat > 0.25) & (luma >= 0.35) & (luma <= 0.88)
    coral_wash_pct = float(np.mean(coral_mask) * 100.0)
    warm_wall_p95_sat = float(np.percentile(hsv_sat[warm_wall_mask], 95)) if np.any(warm_wall_mask) else 0.0
    # Penalize hyper-saturated nightclub coral/orange wall wash inside color_balance_score
    coral_penalty = max(0.0, (coral_wash_pct - 0.50) * 10.0) + max(0.0, (warm_wall_p95_sat - 0.52) * 55.0)
    color_balance_score = float(np.clip(color_balance_score - coral_penalty, 0.0, 100.0))

    # G12 telemetry: shadow black-crush (dark walnut / bar / leather collapsing into dead black ink)
    luma_native = 0.2126 * img_raw[:, :, 0] + 0.7152 * img_raw[:, :, 1] + 0.0722 * img_raw[:, :, 2]
    pct_below_002 = float(np.mean(luma_native < 0.02) * 100.0)
    tile = 8
    th_, tw_ = h // tile, w // tile
    if th_ >= 4 and tw_ >= 4:
        blk = luma[: th_ * tile, : tw_ * tile].reshape(th_, tile, tw_, tile).transpose(0, 2, 1, 3).reshape(th_, tw_, -1)
        blk_max = blk.max(axis=-1)
        blk_rng = blk_max - blk.min(axis=-1)
        dead_black_tile_pct = float(np.mean((blk_max < 0.05) & (blk_rng < 0.012)) * 100.0)
    else:
        dead_black_tile_pct = 0.0
    crush_penalty = max(0.0, pct_below_002 - 1.0) * 3.0 + max(0.0, dead_black_tile_pct - 0.8) * 4.0
    contact_shadow_score = float(np.clip(contact_shadow_score - crush_penalty, 0.0, 100.0))

    total = (
        0.28 * texture_score
        + 0.32 * color_balance_score
        + 0.20 * contact_shadow_score
        + 0.20 * window_halation_score
    )

    return RenderScorecard(
        texture_microdetail_score=round(texture_score, 2),
        color_balance_airiness_score=round(color_balance_score, 2),
        contact_shadow_depth_score=round(contact_shadow_score, 2),
        window_halation_realism_score=round(window_halation_score, 2),
        total_score=round(float(total), 2),
        metrics={
            "hf_laplacian_rms": round(hf_energy, 5),
            "struct_gradient": round(struct_grad, 5),
            "speckle_rms": round(speckle_rms, 5),
            "speckle_ratio": round(speckle_ratio, 3),
            "highlight_rb_bias": round(hi_rb, 4),
            "top_half_rb_bias": round(top_half_rb, 4),
            "cold_warm_rb_spread": round(rb_spread, 4),
            "coral_wash_pct": round(coral_wash_pct, 3),
            "warm_wall_p95_sat": round(warm_wall_p95_sat, 4),
            "luma_mean": round(luma_mean, 4),
            "luma_p02": round(p02, 4),
            "luma_p50": round(p50, 4),
            "luma_p95": round(p95, 4),
            "luma_p99": round(p99, 4),
            "luma_p995": round(p995, 4),
            "lower_contact_contrast": round(lower_contrast, 4),
            "pct_luminous_94": round(pct_luminous, 3),
            "pct_clipped_996": round(pct_clipped, 3),
            "dead_flat_white_pct": round(dead_flat_pct, 3),
            "dead_flat_white_share": round(dead_flat_share, 2),
            "lum_zone_horiz_grad": round(lum_zone_horiz_grad, 5),
            "halo_transition_pct": round(halo_band, 3),
            "pct_luma_below_002": round(pct_below_002, 3),
            "dead_black_tile_pct": round(dead_black_tile_pct, 3),
        },
    )


def evaluate_image_file(image_path: str | Path) -> RenderScorecard:
    """Load an sRGB PNG/WebP/JPG image from disk and compute its ArchLux scorecard."""
    im = Image.open(image_path).convert("RGB")
    arr = np.asarray(im, dtype=np.float32) / 255.0
    return evaluate_srgb_array(arr)


@dataclass
class EvolutionCandidate:
    """Single evaluated candidate inside an ArchLux VFB evolutionary sweep."""

    candidate_id: int
    generation: int
    config: dict[str, Any]
    scorecard: dict[str, Any]
    vfb_stats: dict[str, Any]


def _gate_repair(linear_eval: np.ndarray, base_cfg: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """
    Greedy coordinate descent over display parameters. Objective: fewest post-render gate violations
    (G5-G12), then highest judge score. Only ever accepts a change that does not worsen that objective.
    """
    from archlux.lint_gate import lint_srgb_array

    def soft_distance(m: dict[str, Any]) -> float:
        """Normalised distance past each post-render threshold (lets descent see progress before a gate flips)."""
        d = max(0.0, m["coral_wash_pct"] - 0.65) / 0.65 + max(0.0, m["warm_wall_p95_sat"] - 0.52) / 0.52
        if m["pct_luminous_94"] >= 4.0:
            d += max(0.0, 0.0024 - m["lum_zone_horiz_grad"]) / 0.0024 + max(0.0, m["dead_flat_white_pct"] - 3.5) / 3.5
        d += max(0.0, m["pct_luma_below_002"] - 1.2) / 1.2 + max(0.0, m["dead_black_tile_pct"] - 1.0)
        d += max(0.0, 0.945 - m["luma_p995"]) / 0.945 + max(0.0, m["highlight_rb_bias"] - 0.14) / 0.14
        d += max(0.0, 0.25 - m["lower_contact_contrast"]) / 0.25 + max(0.0, m["luma_p02"] - 0.155) / 0.155
        return float(d)

    def objective(cfg: dict[str, Any]) -> tuple[int, float, float, list[str]]:
        srgb, _ = process_vfb_array(linear_eval, VFBConfig(**cfg))
        rep = lint_srgb_array(srgb, strict=False)
        sc = evaluate_srgb_array(srgb)
        return len(rep.violations), round(soft_distance(sc.metrics), 4), -float(sc.total_score), [v.code.split("_")[0] for v in rep.violations]

    cur = dict(base_cfg)
    cur_obj = objective(cur)
    log = [{"step": "start", "violations": cur_obj[3], "score": -cur_obj[2]}]
    axes = [
        ("saturation", [1.02, 0.92, 0.84, 0.76, 0.68]),
        ("exposure_ev", [-0.9, -0.7, -0.5, -0.35, -0.2, -0.1, 0.0, 0.15, 0.3]),
        ("contrast", [1.06, 1.12, 1.18, 1.24]),
        ("shadow_lift", [2.4, 2.0, 1.5]),
        ("shadow_pedestal", [0.0013, 0.0020, 0.0028]),
        ("white_ceiling", [0.992, 0.985, 0.975]),
        ("highlight_compress", [0.25, 0.45, 0.65]),
    ]
    for _ in range(2):
        improved = False
        for key, values in axes:
            for v in values:
                if abs(float(cur.get(key, 0.0)) - v) < 1e-9:
                    continue
                trial = dict(cur)
                trial[key] = float(v)
                obj = objective(trial)
                if obj[:3] < cur_obj[:3]:
                    cur, cur_obj, improved = trial, obj, True
                    log.append({"step": f"{key}={v}", "violations": obj[3], "score": -obj[2]})
        if not improved or cur_obj[0] == 0:
            break
    return cur, log


def evolve_vfb_on_exr(
    exr_path: str | Path,
    *,
    eval_scale_width: int = 960,
    ev_candidates: Sequence[float] | None = None,
    hc_candidates: Sequence[float] = (0.10, 0.25, 0.45),
    halation_candidates: Sequence[float] = (0.045, 0.075, 0.110),
    contrast_candidates: Sequence[float] = (1.06, 1.12),
    shadow_lift_candidates: Sequence[float] = (2.0, 2.6, 1.5),
    lut_presets: Sequence[str] = ("arch_editorial_clean", "arch_nordic_daylight"),
    lut_strength: float = 0.22,
    tonemap: str = "aces2",
    top_k_refine: int = 4,
    gate_repair: bool = True,
) -> dict[str, Any]:
    """
    Run a fast two-stage closed-loop evolutionary search (24–40+ rounds on CPU)
    over a downloaded linear HDR EXR frame:

      * **Stage 1 (Broad Grid Search)**: Evaluates coarse grid over Exposure EV,
        Highlight Compression, Optical Halation, Contrast, and LUT Preset on a
        downsampled linear proxy (`eval_scale_width` wide) so 24+ rounds finish
        in a few seconds on CPU.
      * **Stage 2 (Local Micro-Refinement)**: Mutates the top-K Stage-1 winners
        with fine EV (`±0.12`), Filmic Toe, Clarity, and Sharpen perturbations
        to lock in the global photographic optimum.

    Returns a dictionary with the winning `VFBConfig`, full sorted leaderboard,
    and per-candidate telemetry.
    """
    linear_full = load_linear_exr(exr_path)
    h, w = linear_full.shape[:2]

    # Fast bilinear area-downsample in linear HDR space for rapid evolutionary search
    if w > eval_scale_width:
        step = max(1, w // eval_scale_width)
        linear_eval = linear_full[::step, ::step, :].copy()
    else:
        linear_eval = linear_full

    # Auto-center EV search range around the scene's true linear median
    lum_raw = 0.2126 * linear_eval[:, :, 0] + 0.7152 * linear_eval[:, :, 1] + 0.0722 * linear_eval[:, :, 2]
    valid = lum_raw[(lum_raw > 1e-4) & (lum_raw < 25.0)]
    med = float(np.median(valid)) if valid.size > 100 else 0.22
    base_ev = float(np.clip(math.log2(0.28 / max(med, 1e-4)), -4.0, 4.0))

    if ev_candidates is None:
        ev_grid = [round(base_ev + d, 3) for d in (-0.35, -0.10, +0.15, +0.40)]
    else:
        ev_grid = [float(x) for x in ev_candidates]

    history: list[EvolutionCandidate] = []
    cid = 0

    # Stage 1: Broad architectural parameter sweep
    # Use a balanced factorial design (~24 candidates)
    stage1_combos = list(
        itertools.product(ev_grid, hc_candidates, halation_candidates[:2], lut_presets)
    )
    # Keep stage 1 focused and comprehensive (24–36 candidates)
    for ev, hc, halo, preset in stage1_combos:
        cid += 1
        cfg = VFBConfig(
            exposure_ev=ev,
            auto_exposure=False,
            white_balance_k=None,
            halation_intensity=halo,
            halation_threshold=1.05,
            tonemap=tonemap,
            highlight_compress=hc,
            aces_white_boost=1.04,
            filmic_toe=0.0,
            contrast=contrast_candidates[0],
            shadow_lift=shadow_lift_candidates[0],
            clarity=0.10,
            saturation=1.02,
            lut_preset=preset,
            lut_strength=lut_strength,
            sharpen_amount=0.55,
            grain_amount=0.0025,
        )
        srgb, vstats = process_vfb_array(linear_eval, cfg)
        sc = evaluate_srgb_array(srgb)
        history.append(
            EvolutionCandidate(
                candidate_id=cid,
                generation=1,
                config=cfg.to_dict(),
                scorecard=sc.to_dict(),
                vfb_stats=vstats,
            )
        )

    # Sort Stage 1 winners
    history.sort(key=lambda c: c.scorecard["total_score"], reverse=True)
    seeds = history[:top_k_refine]

    # Stage 2: Fine local evolutionary mutations around top Stage 1 champions
    mutations = [
        {"ev_d": -0.12, "lift": shadow_lift_candidates[0], "contrast": 1.10, "halo_d": +0.02, "clarity": 0.12},
        {"ev_d": +0.12, "lift": shadow_lift_candidates[1], "contrast": 1.08, "halo_d": +0.02, "clarity": 0.10},
        {"ev_d": 0.00, "lift": shadow_lift_candidates[2], "contrast": 1.10, "halo_d": 0.00, "clarity": 0.14},
    ]
    for seed in seeds:
        base_cfg = seed.config
        for mut in mutations:
            cid += 1
            cfg = VFBConfig(
                exposure_ev=round(base_cfg["exposure_ev"] + mut["ev_d"], 3),
                auto_exposure=False,
                white_balance_k=None,
                halation_intensity=round(max(0.01, base_cfg["halation_intensity"] + mut["halo_d"]), 4),
                halation_threshold=1.02,
                tonemap=tonemap,
                highlight_compress=base_cfg["highlight_compress"],
                aces_white_boost=1.045,
                filmic_toe=0.0,
                shadow_lift=mut["lift"],
                contrast=mut["contrast"],
                clarity=mut["clarity"],
                saturation=1.02,
                lut_preset=base_cfg["lut_preset"],
                lut_strength=lut_strength,
                sharpen_amount=0.58,
                grain_amount=0.0025,
            )
            srgb, vstats = process_vfb_array(linear_eval, cfg)
            sc = evaluate_srgb_array(srgb)
            history.append(
                EvolutionCandidate(
                    candidate_id=cid,
                    generation=2,
                    config=cfg.to_dict(),
                    scorecard=sc.to_dict(),
                    vfb_stats=vstats,
                )
            )

    history.sort(key=lambda c: c.scorecard["total_score"], reverse=True)
    champion = history[0]

    # Stage 3: gate-aware repair (coordinate descent on (violations, -score) against G5-G12)
    repair_log: list[dict[str, Any]] = []
    if gate_repair:
        champion_cfg_dict, repair_log = _gate_repair(linear_eval, champion.config)
        champion = EvolutionCandidate(
            candidate_id=cid + 1,
            generation=3,
            config=champion_cfg_dict,
            scorecard=evaluate_srgb_array(process_vfb_array(linear_eval, VFBConfig(**champion_cfg_dict))[0]).to_dict(),
            vfb_stats={},
        )

    # Re-evaluate champion at FULL native resolution for exact final telemetry!
    champ_cfg = VFBConfig(**champion.config)
    full_srgb, full_vstats = process_vfb_array(linear_full, champ_cfg)
    full_score = evaluate_srgb_array(full_srgb)

    return {
        "exr_path": str(exr_path),
        "base_auto_ev": round(base_ev, 4),
        "total_candidates_evaluated": len(history),
        "champion_config": champion.config,
        "gate_repair_log": repair_log,
        "champion_fullres_scorecard": full_score.to_dict(),
        "champion_fullres_vfb_stats": full_vstats,
        "top_5": [asdict(c) for c in history[:5]],
        "worst_candidate_score": history[-1].scorecard["total_score"],
    }


def save_evolution_report(report: dict[str, Any], out_json: str | Path) -> Path:
    p = Path(out_json)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return p
