"""
ArchLux Pre-Exposure Scene-Linear Camera Optics & Full-Frame CMOS Sensor Pipeline
=================================================================================

Clean-room MIT mathematical pipeline operating on **scene-linear `float32` RGB
buffers (`>= 0.0`, pre-tonemap)** in physical optical order prior to display
encoding, eliminating sterile "CG plastic gradient" rendering artifacts:

1. **Dual-Radius Diffraction Bloom + Wide Veiling Glare (Linear Light)**:
   Separable energy-conserving multi-scale Gaussian scatter scaled to image
   diagonal (`r_tight ~ 9 px`, `r_mid ~ 36 px`, `r_veil ~ 260 px` at 2560x1440)
   so bright window portals softly lift adjacent interior wall air without
   clipping.
2. **Radial Lens MTF Roll-off + Cubic Lateral Chromatic Aberration +
   :math:`\\cos^4\\theta` Natural Vignette (Linear Light)**:
   Optical center remains tack-sharp while extreme corners soften subtly in
   proportion to normalized radius :math:`r^2`, paired with sub-pixel cubic
   radial R/B dispersion (:math:`\\propto r^3`) and physical :math:`\\cos^4\\theta`
   peripheral illumination falloff.
3. **Luminance-Proportional Photon Shot Noise + Full-Frame CMOS Readout Floor**:
   Injects Poisson-like photon shot noise (:math:`\\sigma \\propto \\sqrt{L}`)
   plus a subtle full-frame CMOS readout noise floor in deep shadows so dark
   joinery and plaster gradients breathe organically instead of posterizing.
4. **Asymptotic Highlight Desaturation Shoulder + Reinhard/AgX-Safe Tone
   Compression**:
   Desaturates high-radiance highlights asymptotically toward achromatic white
   before applying an AgX-safe or extended-Reinhard tone curve with an
   asymptotic white ceiling (preventing unrolled ``[255, 255, 255]`` blocks).
5. **Post-Tone `1.3 px` Luma Micro-Sharpen + Triangular PDF Dither (`TPDF`)**:
   Rec.709 luminance-only unsharp finish (`sigma = 1.3 px`) followed by
   zero-mean triangular-PDF dithering prior to 8-bit or 16-bit quantization.

Inspired by physical camera-model optical research (including concepts studied
from Apache-2.0 ``NVlabs/nanolize`` optical finishing evaluations), implemented
100% clean-room in pure NumPy + Pillow.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from archlux.vfb import linear_to_srgb, load_linear_exr, srgb_to_linear

OPTICS_PIPELINE_VERSION = "0.7.0"
_REF_DIAGONAL_PX = math.hypot(2560.0, 1440.0)  # 2937.21 px reference 1440p frame

# Clean-room AgX-style inset & outset gamut matrices (Rec.709 linear working space)
# Gently rotates and insets primaries prior to sigmoid compression so bright
# colored light sources roll smoothly toward white without hue-twist clips.
_AGX_INSET_MAT = np.array(
    [
        [0.84247906, 0.07843360, 0.07922375],
        [0.04232824, 0.87846864, 0.07916613],
        [0.04237565, 0.07843360, 0.87914297],
    ],
    dtype=np.float32,
)
_AGX_OUTSET_MAT = np.linalg.inv(_AGX_INSET_MAT).astype(np.float32)


@dataclass(frozen=True)
class OpticsConfig:
    """Physical optical and CMOS sensor parameters for pre-exposure finishing."""

    preset_name: str = "architectural_fullframe"
    exposure_ev: float = 0.0

    # Stage 1: Dual-radius diffraction bloom + wide veiling glare (ref @ 2560x1440)
    bloom_tight_radius_px: float = 9.0
    bloom_mid_radius_px: float = 36.0
    veil_radius_px: float = 260.0
    bloom_threshold: float = 0.95
    bloom_tight_weight: float = 0.032
    bloom_mid_weight: float = 0.024
    veil_weight: float = 0.018
    bloom_radiance_cap: float = 18.0

    # Stage 2: Radial MTF roll-off + cubic lateral CA + cos^4(theta) vignette
    mtf_corner_sigma_px: float = 1.05
    mtf_corner_strength: float = 0.38
    lateral_ca_corner_px: float = 0.55
    vignette_half_fov_deg: float = 24.0  # ~35mm full-frame architectural lens
    vignette_strength: float = 0.65      # 0..1 blend toward full physical cos^4(theta)

    # Stage 3: Photon shot noise + full-frame CMOS readout noise floor (linear space)
    shot_noise_gain: float = 0.0055      # sigma_shot = shot_noise_gain * sqrt(L)
    readout_noise_floor: float = 0.00075 # linear RMS floor (~0.006 sRGB shadow breath)
    chroma_noise_ratio: float = 0.28     # residual Bayer demosaic chroma vs luma noise

    # Stage 4: Asymptotic highlight desaturation + tone compression
    highlight_desat_knee: float = 0.95
    highlight_desat_strength: float = 0.42
    tonemap: str = "agx_safe"            # "agx_safe" | "reinhard_extended"
    white_point_linear: float = 8.5
    asymptotic_white_ceiling: float = 0.992
    shadow_pedestal_linear: float = 0.0012

    # Stage 5: Post-tone 1.3px luma micro-sharpen + TPDF dither
    sharpen_sigma_px: float = 1.3
    sharpen_amount: float = 0.24
    sharpen_halo_clamp: float = 0.055
    tpdf_dither: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


OPTICS_PRESETS: dict[str, OpticsConfig] = {
    "architectural_fullframe": OpticsConfig(
        preset_name="architectural_fullframe",
    ),
    "editorial_35mm_soft": OpticsConfig(
        preset_name="editorial_35mm_soft",
        bloom_tight_weight=0.042,
        bloom_mid_weight=0.032,
        veil_weight=0.024,
        mtf_corner_sigma_px=1.20,
        mtf_corner_strength=0.45,
        lateral_ca_corner_px=0.65,
        vignette_half_fov_deg=26.5,
        vignette_strength=0.72,
        shot_noise_gain=0.0062,
        readout_noise_floor=0.00085,
        sharpen_amount=0.20,
    ),
    "neutral_studio_reference": OpticsConfig(
        preset_name="neutral_studio_reference",
        bloom_tight_weight=0.022,
        bloom_mid_weight=0.016,
        veil_weight=0.012,
        mtf_corner_sigma_px=0.80,
        mtf_corner_strength=0.22,
        lateral_ca_corner_px=0.30,
        vignette_half_fov_deg=18.0,
        vignette_strength=0.45,
        shot_noise_gain=0.0042,
        readout_noise_floor=0.00060,
        tonemap="reinhard_extended",
        sharpen_amount=0.22,
    ),
}


@dataclass
class OpticalFinishResult:
    """Result bundle produced by :func:`finish_linear_frame`."""

    srgb_float: np.ndarray
    srgb_u8: np.ndarray
    srgb_u16: np.ndarray | None
    linear_post_optics: np.ndarray
    preset: str
    seed: int
    bit_depth: int
    config: dict[str, Any]
    receipt: dict[str, Any]

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "preset": self.preset,
            "seed": self.seed,
            "bit_depth": self.bit_depth,
            "shape": list(self.srgb_float.shape),
            "config": self.config,
            "receipt": self.receipt,
        }


def resolve_optics_config(
    preset: str = "architectural_fullframe",
    config: OpticsConfig | None = None,
) -> OpticsConfig:
    """Return an explicit :class:`OpticsConfig` or look up a built-in preset."""
    if config is not None:
        return config
    key = preset.strip().lower()
    if key not in OPTICS_PRESETS:
        valid = ", ".join(sorted(OPTICS_PRESETS))
        raise ValueError(f"Unknown optics preset {preset!r}; expected one of: {valid}")
    return OPTICS_PRESETS[key]


def _luma_rec709(rgb: np.ndarray) -> np.ndarray:
    return (
        0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    ).astype(np.float32)


def _separable_gaussian_1d(arr: np.ndarray, sigma: float, axis: int) -> np.ndarray:
    """Exact separable 1D Gaussian convolution with reflect boundary padding."""
    if sigma <= 0.12:
        return arr.astype(np.float32, copy=False)
    n = arr.shape[axis]
    if n <= 1:
        return arr.astype(np.float32, copy=False)
    radius = max(1, min(int(math.ceil(3.0 * sigma)), max(1, n - 1)))
    x = np.arange(-radius, radius + 1, dtype=np.float32)
    kernel = np.exp(-0.5 * (x / float(sigma)) ** 2)
    kernel /= np.sum(kernel)

    pad_w = [(0, 0)] * arr.ndim
    pad_w[axis] = (radius, radius)
    padded = np.pad(arr.astype(np.float32, copy=False), pad_w, mode="reflect")

    out = np.zeros_like(arr, dtype=np.float32)
    for i, w in enumerate(kernel):
        sl = [slice(None)] * arr.ndim
        sl[axis] = slice(i, i + n)
        out += float(w) * padded[tuple(sl)]
    return out


def _bilinear_resize(arr: np.ndarray, out_h: int, out_w: int) -> np.ndarray:
    """Pure-NumPy vectorized bilinear resize supporting 2D or 3D float32 arrays."""
    in_h, in_w = arr.shape[:2]
    if in_h == out_h and in_w == out_w:
        return arr.astype(np.float32, copy=False)

    y_coords = np.linspace(0.0, max(in_h - 1, 0), out_h, dtype=np.float32)
    x_coords = np.linspace(0.0, max(in_w - 1, 0), out_w, dtype=np.float32)

    y0 = np.floor(y_coords).astype(np.int32)
    x0 = np.floor(x_coords).astype(np.int32)
    y1 = np.minimum(y0 + 1, in_h - 1)
    x1 = np.minimum(x0 + 1, in_w - 1)

    wy = (y_coords - y0).astype(np.float32)
    wx = (x_coords - x0).astype(np.float32)

    if arr.ndim == 3:
        wy = wy[:, None, None]
        wx = wx[None, :, None]
    else:
        wy = wy[:, None]
        wx = wx[None, :]

    top = arr[y0][:, x0] * (1.0 - wx) + arr[y0][:, x1] * wx
    bot = arr[y1][:, x0] * (1.0 - wx) + arr[y1][:, x1] * wx
    return (top * (1.0 - wy) + bot * wy).astype(np.float32)


def separable_gaussian_blur(arr: np.ndarray, sigma: float) -> np.ndarray:
    """
    Separable energy-conserving Gaussian blur in pure NumPy.

    For wide radii (``sigma > 10 px``), uses exact pyramid decimation +
    separable Gaussian + bilinear upsampling so wide veiling glare kernels
    (``r_veil ~ 240–300 px``) remain fast on CPU while preserving total energy.
    """
    sigma = float(sigma)
    if sigma <= 0.12:
        return arr.astype(np.float32, copy=False)

    h, w = arr.shape[:2]
    if sigma <= 10.0 or min(h, w) <= 32:
        tmp = _separable_gaussian_1d(arr, sigma, axis=0)
        return _separable_gaussian_1d(tmp, sigma, axis=1)

    # Downsample proportionally so effective sigma at reduced grid stays ~6 px
    ds = max(2, int(round(sigma / 6.0)))
    small_h = max(16, int(round(h / ds)))
    small_w = max(16, int(round(w / ds)))
    scale_y = small_h / float(h)
    scale_x = small_w / float(w)
    small = _bilinear_resize(arr, small_h, small_w)
    blurred_y = _separable_gaussian_1d(small, max(0.5, sigma * scale_y), axis=0)
    blurred_xy = _separable_gaussian_1d(blurred_y, max(0.5, sigma * scale_x), axis=1)
    return _bilinear_resize(blurred_xy, h, w)


def apply_dual_bloom_and_veiling_glare(
    rgb_linear: np.ndarray,
    *,
    tight_radius_px: float = 9.0,
    mid_radius_px: float = 36.0,
    veil_radius_px: float = 260.0,
    threshold: float = 0.95,
    tight_weight: float = 0.032,
    mid_weight: float = 0.024,
    veil_weight: float = 0.018,
    radiance_cap: float = 18.0,
) -> tuple[np.ndarray, dict[str, float]]:
    """
    Stage 1 — Energy-conserving dual-radius diffraction bloom + wide lens
    veiling glare in scene-linear radiance space.

    Radii scale proportionally with image diagonal relative to 2560x1440 so
    small preview buffers and 4K production renders exhibit matching optical
    halos around bright window portals.
    """
    rgb = np.maximum(np.asarray(rgb_linear, dtype=np.float32), 0.0)
    h, w = rgb.shape[:2]
    diag = math.hypot(float(w), float(h))
    diag_scale = max(diag / _REF_DIAGONAL_PX, 1e-3)

    r_tight = max(1.0, float(tight_radius_px) * diag_scale)
    r_mid = max(2.5, float(mid_radius_px) * diag_scale)
    r_veil = max(8.0, float(veil_radius_px) * diag_scale)

    # Energy-conserving wide veiling glare across full linear radiance
    w_v = float(np.clip(veil_weight, 0.0, 0.25))
    capped = np.minimum(rgb, float(radiance_cap))
    veil_blur = separable_gaussian_blur(capped, r_veil) if w_v > 1e-6 else rgb

    # Soft-knee thresholded highlight radiance for tight + mid diffraction bloom
    lum = _luma_rec709(capped)
    excess = np.maximum(lum - float(threshold), 0.0)
    # Smooth rational knee avoids harsh threshold edges
    knee = excess * excess / (excess + 0.35)
    scale_hi = knee / np.maximum(lum, 1e-5)
    hi_rgb = capped * scale_hi[..., None]

    w_t = float(np.clip(tight_weight, 0.0, 0.30))
    w_m = float(np.clip(mid_weight, 0.0, 0.30))
    tight_blur = separable_gaussian_blur(hi_rgb, r_tight) if w_t > 1e-6 else np.zeros_like(rgb)
    mid_blur = separable_gaussian_blur(hi_rgb, r_mid) if w_m > 1e-6 else np.zeros_like(rgb)

    # Energy-conserving linear combination: core + scattered veil + diffraction lobes
    # Subtract tiny matched core fraction from hi_rgb so bloom preserves mean highlight energy
    bloom_sum = w_t + w_m
    out = (
        (1.0 - w_v) * rgb
        + w_v * veil_blur
        - bloom_sum * hi_rgb
        + w_t * tight_blur
        + w_m * mid_blur
    )
    out = np.maximum(out, 0.0).astype(np.float32)

    in_energy = float(np.mean(_luma_rec709(rgb)))
    out_energy = float(np.mean(_luma_rec709(out)))
    telemetry = {
        "r_tight_px": round(r_tight, 3),
        "r_mid_px": round(r_mid, 3),
        "r_veil_px": round(r_veil, 3),
        "energy_ratio": round(out_energy / max(in_energy, 1e-6), 5),
    }
    return out, telemetry


def _sample_bilinear_2d(channel: np.ndarray, y_coords: np.ndarray, x_coords: np.ndarray) -> np.ndarray:
    """Vectorized bilinear interpolation on a 2D float32 array with edge clamping."""
    h, w = channel.shape
    yc = np.clip(y_coords, 0.0, float(h - 1))
    xc = np.clip(x_coords, 0.0, float(w - 1))

    y0 = np.floor(yc).astype(np.int32)
    x0 = np.floor(xc).astype(np.int32)
    y1 = np.minimum(y0 + 1, h - 1)
    x1 = np.minimum(x0 + 1, w - 1)

    wy = (yc - y0).astype(np.float32)
    wx = (xc - x0).astype(np.float32)

    v00 = channel[y0, x0]
    v01 = channel[y0, x1]
    v10 = channel[y1, x0]
    v11 = channel[y1, x1]
    return ((v00 * (1.0 - wx) + v01 * wx) * (1.0 - wy) + (v10 * (1.0 - wx) + v11 * wx) * wy).astype(np.float32)


def apply_lens_mtf_ca_vignette(
    rgb_linear: np.ndarray,
    *,
    mtf_corner_sigma_px: float = 1.05,
    mtf_corner_strength: float = 0.38,
    lateral_ca_corner_px: float = 0.55,
    vignette_half_fov_deg: float = 24.0,
    vignette_strength: float = 0.65,
) -> tuple[np.ndarray, dict[str, float]]:
    """
    Stage 2 — Physical lens MTF corner roll-off (:math:`\\propto r^2`), cubic
    lateral chromatic aberration (:math:`\\propto r^3`), and natural
    :math:`\\cos^4\\theta` peripheral vignette in scene-linear light.
    """
    rgb = np.maximum(np.asarray(rgb_linear, dtype=np.float32), 0.0)
    h, w = rgb.shape[:2]

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cy = 0.5 * (h - 1)
    cx = 0.5 * (w - 1)
    dy = yy - cy
    dx = xx - cx
    r_max = max(math.hypot(cx, cy), 1.0)
    r_norm = np.sqrt(dx * dx + dy * dy) / r_max  # 0 at optical center, 1 at corners
    r2 = r_norm * r_norm

    # 2a. Radial MTF roll-off: center w(0)=0 stays tack-sharp, corners soften ~ r^2
    out = rgb
    if mtf_corner_strength > 1e-5 and mtf_corner_sigma_px > 0.12:
        soft = separable_gaussian_blur(out, float(mtf_corner_sigma_px))
        w_mtf = np.clip(float(mtf_corner_strength) * r2, 0.0, 1.0)[..., None]
        out = ((1.0 - w_mtf) * out + w_mtf * soft).astype(np.float32)

    # 2b. Cubic lateral chromatic aberration: radial displacement proportional to r^3
    ca_px = float(lateral_ca_corner_px)
    if abs(ca_px) > 1e-5 and h >= 4 and w >= 4:
        # Unit radial direction * r^3 = (dx/r_max, dy/r_max) * r_norm^2
        # Magnitude at corner (r_norm=1) is exact `ca_px` pixels, 0 at center.
        disp_x = (dx / r_max) * r2 * ca_px
        disp_y = (dy / r_max) * r2 * ca_px
        r_ch = _sample_bilinear_2d(out[..., 0], yy - disp_y, xx - disp_x)
        b_ch = _sample_bilinear_2d(out[..., 2], yy + disp_y, xx + disp_x)
        out = np.stack([r_ch, out[..., 1], b_ch], axis=-1).astype(np.float32)

    # 2c. Physical cos^4(theta) natural vignette:
    # cos^4(atan(r * tan(theta_max))) = 1 / (1 + (r * tan(theta_max))^2)^2
    tan_theta = math.tan(math.radians(float(np.clip(vignette_half_fov_deg, 0.0, 60.0))))
    cos4 = 1.0 / np.square(1.0 + r2 * (tan_theta * tan_theta))
    v_str = float(np.clip(vignette_strength, 0.0, 1.0))
    vig_gain = (1.0 - v_str) + v_str * cos4
    out = np.maximum(out * vig_gain[..., None], 0.0).astype(np.float32)

    telemetry = {
        "center_vignette_gain": round(float(vig_gain[h // 2, w // 2]), 5),
        "corner_vignette_gain": round(float(vig_gain[0, 0]), 5),
        "lateral_ca_corner_px": round(ca_px, 4),
        "mtf_corner_strength": round(float(mtf_corner_strength), 4),
    }
    return out, telemetry


def apply_cmos_sensor_noise(
    rgb_linear: np.ndarray,
    *,
    shot_noise_gain: float = 0.0055,
    readout_noise_floor: float = 0.00075,
    chroma_noise_ratio: float = 0.28,
    seed: int = 42,
) -> tuple[np.ndarray, dict[str, float]]:
    """
    Stage 3 — Luminance-proportional photon shot noise (:math:`\\sigma \\propto \\sqrt{L}`)
    plus full-frame CMOS readout noise floor in scene-linear radiance.
    """
    rgb = np.maximum(np.asarray(rgb_linear, dtype=np.float32), 0.0)
    h, w = rgb.shape[:2]
    rng = np.random.default_rng(int(seed))

    lum = _luma_rec709(rgb)
    sigma_shot = float(shot_noise_gain) * np.sqrt(np.maximum(lum, 0.0))
    sigma_read = float(readout_noise_floor)
    sigma_total = np.sqrt(sigma_shot * sigma_shot + sigma_read * sigma_read).astype(np.float32)

    # Correlated luminance + subtle residual Bayer chroma component
    n_luma = rng.standard_normal((h, w), dtype=np.float32)
    n_rgb = rng.standard_normal((h, w, 3), dtype=np.float32)
    c_rat = float(np.clip(chroma_noise_ratio, 0.0, 1.0))
    # Preserve exact unit variance per channel: sqrt((1-c)^2 + c^2) normalization
    norm = math.sqrt((1.0 - c_rat) ** 2 + c_rat ** 2)
    noise_unit = ((1.0 - c_rat) * n_luma[..., None] + c_rat * n_rgb) / max(norm, 1e-6)

    delta = noise_unit * sigma_total[..., None]
    out = np.maximum(rgb + delta, 0.0).astype(np.float32)

    dark_mask = lum < 0.08
    bright_mask = lum > 0.60
    dark_std = float(np.std(delta[dark_mask])) if np.any(dark_mask) else float(np.std(delta))
    bright_std = float(np.std(delta[bright_mask])) if np.any(bright_mask) else float(np.std(delta))

    return out, {
        "linear_noise_rms_global": round(float(np.sqrt(np.mean(delta * delta))), 6),
        "linear_noise_std_dark": round(dark_std, 6),
        "linear_noise_std_bright": round(bright_std, 6),
    }


def apply_highlight_desat_and_tonemap(
    rgb_linear: np.ndarray,
    *,
    desat_knee: float = 0.95,
    desat_strength: float = 0.42,
    tonemap: str = "agx_safe",
    white_point_linear: float = 8.5,
    asymptotic_white_ceiling: float = 0.992,
    shadow_pedestal_linear: float = 0.0012,
) -> np.ndarray:
    """
    Stage 4 — Asymptotic highlight desaturation shoulder followed by
    AgX-safe or extended-Reinhard tone compression into display-linear ``[0, 1]``.
    """
    x = np.maximum(np.asarray(rgb_linear, dtype=np.float32), 0.0)

    # 4a. Asymptotic highlight desaturation toward achromatic luminance
    lum = _luma_rec709(x)
    excess = np.maximum(lum - float(desat_knee), 0.0)
    sat_keep = 1.0 / (1.0 + float(desat_strength) * excess)
    x = lum[..., None] + sat_keep[..., None] * (x - lum[..., None])
    x = np.maximum(x, 0.0).astype(np.float32)

    # 4b. Tone compression
    mode = tonemap.strip().lower()
    wp = max(float(white_point_linear), 1.5)
    if mode == "agx_safe":
        # Inset gamut -> smooth rational curve -> outset gamut
        v = np.maximum(np.tensordot(x, _AGX_INSET_MAT.T, axes=1), 0.0)
        # Extended rational filmic sigmoid with clean midtone slope
        num = v * (1.0 + v / (wp * wp))
        den = 1.0 + v
        tm_in = num / np.maximum(den, 1e-6)
        tm = np.tensordot(tm_in, _AGX_OUTSET_MAT.T, axes=1)
        tm = np.maximum(tm, 0.0)
    elif mode == "reinhard_extended":
        l_in = _luma_rec709(x)
        l_out = l_in * (1.0 + l_in / (wp * wp)) / (1.0 + l_in)
        scale = np.where(l_in > 1e-6, l_out / np.maximum(l_in, 1e-6), 1.0)
        tm = np.maximum(x * scale[..., None], 0.0)
    else:
        raise ValueError(f"Unsupported tonemap mode {tonemap!r}; use 'agx_safe' or 'reinhard_extended'")

    # 4c. Smooth asymptotic ceiling (< 1.0) so highlights never hard-clip to flat [255,255,255]
    ceil = float(np.clip(asymptotic_white_ceiling, 0.90, 0.998))
    knee = ceil - 0.075
    head = ceil - knee
    ex = np.maximum(tm - knee, 0.0)
    tm = np.where(tm > knee, knee + head * (ex / (ex + head * 0.85)), tm)

    # Subtle display-linear shadow pedestal prevents dead RGB(0,0,0) ink collapse
    ped = float(max(shadow_pedestal_linear, 0.0))
    if ped > 0.0:
        tm = ped + (1.0 - ped) * np.clip(tm, 0.0, 1.0)

    return np.clip(tm, 0.0, ceil).astype(np.float32)


def apply_post_tone_micro_sharpen(
    srgb: np.ndarray,
    *,
    sigma_px: float = 1.3,
    amount: float = 0.24,
    halo_clamp: float = 0.055,
) -> np.ndarray:
    """
    Stage 5a — Post-tone ``1.3 px`` Rec.709 luminance-only micro-sharpen with
    symmetric halo clamping so edge contrast tightens without white ringing.
    """
    img = np.clip(np.asarray(srgb, dtype=np.float32), 0.0, 1.0)
    if amount <= 1e-5 or sigma_px <= 0.12:
        return img
    y = _luma_rec709(img)
    y_blur = separable_gaussian_blur(y, float(sigma_px))
    detail = np.clip((y - y_blur) * float(amount), -float(halo_clamp), float(halo_clamp))
    out = np.clip(img + detail[..., None], 0.0, 1.0)
    return out.astype(np.float32)


def quantize_with_tpdf_dither(
    srgb: np.ndarray,
    *,
    bit_depth: int = 8,
    enable_dither: bool = True,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Stage 5b — Triangular Probability Density Function (``TPDF``) dither prior
    to ``uint8`` or ``uint16`` quantization.

    Adds zero-mean triangular noise :math:`(u_1 - u_2) / (2^b - 1)` where
    :math:`u_1, u_2 \\sim U(0, 1)` to eliminate 8-bit shadow/plaster banding.
    Returns ``(dithered_float32, quantized_int_array)``.
    """
    if bit_depth not in (8, 16):
        raise ValueError(f"bit_depth must be 8 or 16, got {bit_depth}")
    img = np.clip(np.asarray(srgb, dtype=np.float32), 0.0, 1.0)
    levels = float((1 << bit_depth) - 1)
    if enable_dither:
        rng = np.random.default_rng(int(seed) + 7919)
        u1 = rng.random(img.shape, dtype=np.float32)
        u2 = rng.random(img.shape, dtype=np.float32)
        tpdf = (u1 - u2) / levels
        dithered = np.clip(img + tpdf, 0.0, 1.0).astype(np.float32)
    else:
        dithered = img
    dtype = np.uint8 if bit_depth == 8 else np.uint16
    quantized = np.rint(dithered * levels).astype(dtype)
    return dithered, quantized


def finish_linear_frame(
    rgb_linear: np.ndarray,
    preset: str = "architectural_fullframe",
    seed: int = 42,
    *,
    config: OpticsConfig | None = None,
    exposure_ev: float | None = None,
    bit_depth: int = 8,
) -> OpticalFinishResult:
    """
    Execute the complete ArchLux pre-exposure camera optics & CMOS sensor
    finishing pipeline on a scene-linear ``float32`` RGB buffer (``>= 0.0``).

    Parameters
    ----------
    rgb_linear:
        Scene-linear ``(H, W, 3)`` radiance buffer (pre-tonemap).
    preset:
        Built-in optical profile (default ``"architectural_fullframe"``).
    seed:
        Deterministic RNG seed for photon shot noise, CMOS readout floor, and
        TPDF dither.
    config:
        Optional explicit :class:`OpticsConfig` overriding ``preset``.
    exposure_ev:
        Optional EV exposure trim applied in scene-linear space before Stage 1.
    bit_depth:
        Output quantization bit depth (``8`` or ``16``).
    """
    cfg = resolve_optics_config(preset=preset, config=config)
    arr = np.asarray(rgb_linear, dtype=np.float32)
    if arr.ndim != 3 or arr.shape[2] < 3:
        raise ValueError(f"Expected HxWx3 scene-linear RGB buffer, got shape {arr.shape}")
    arr = np.maximum(np.nan_to_num(arr[..., :3], nan=0.0, posinf=100.0, neginf=0.0), 0.0).astype(np.float32)

    ev = cfg.exposure_ev if exposure_ev is None else float(exposure_ev)
    if abs(ev) > 1e-6:
        arr = (arr * float(2.0 ** ev)).astype(np.float32)

    # Stage 1: Dual-radius diffraction bloom + wide veiling glare (linear)
    s1, t_bloom = apply_dual_bloom_and_veiling_glare(
        arr,
        tight_radius_px=cfg.bloom_tight_radius_px,
        mid_radius_px=cfg.bloom_mid_radius_px,
        veil_radius_px=cfg.veil_radius_px,
        threshold=cfg.bloom_threshold,
        tight_weight=cfg.bloom_tight_weight,
        mid_weight=cfg.bloom_mid_weight,
        veil_weight=cfg.veil_weight,
        radiance_cap=cfg.bloom_radiance_cap,
    )

    # Stage 2: Radial MTF roll-off + cubic lateral CA + cos^4(theta) vignette (linear)
    s2, t_lens = apply_lens_mtf_ca_vignette(
        s1,
        mtf_corner_sigma_px=cfg.mtf_corner_sigma_px,
        mtf_corner_strength=cfg.mtf_corner_strength,
        lateral_ca_corner_px=cfg.lateral_ca_corner_px,
        vignette_half_fov_deg=cfg.vignette_half_fov_deg,
        vignette_strength=cfg.vignette_strength,
    )

    # Stage 3: Photon shot noise + full-frame CMOS readout floor (linear)
    s3, t_noise = apply_cmos_sensor_noise(
        s2,
        shot_noise_gain=cfg.shot_noise_gain,
        readout_noise_floor=cfg.readout_noise_floor,
        chroma_noise_ratio=cfg.chroma_noise_ratio,
        seed=seed,
    )

    # Stage 4: Asymptotic highlight desaturation + Reinhard/AgX-safe tone compression
    disp_lin = apply_highlight_desat_and_tonemap(
        s3,
        desat_knee=cfg.highlight_desat_knee,
        desat_strength=cfg.highlight_desat_strength,
        tonemap=cfg.tonemap,
        white_point_linear=cfg.white_point_linear,
        asymptotic_white_ceiling=cfg.asymptotic_white_ceiling,
        shadow_pedestal_linear=cfg.shadow_pedestal_linear,
    )
    srgb = linear_to_srgb(disp_lin)

    # Stage 5a: Post-tone 1.3px luma micro-sharpen
    srgb_sharp = apply_post_tone_micro_sharpen(
        srgb,
        sigma_px=cfg.sharpen_sigma_px,
        amount=cfg.sharpen_amount,
        halo_clamp=cfg.sharpen_halo_clamp,
    )

    # Stage 5b: TPDF dither before uint8 / uint16 quantization
    dither_f, q_out = quantize_with_tpdf_dither(
        srgb_sharp,
        bit_depth=bit_depth,
        enable_dither=cfg.tpdf_dither,
        seed=seed,
    )
    if bit_depth == 8:
        srgb_u8 = q_out
        srgb_u16 = None
    else:
        srgb_u16 = q_out
        _, srgb_u8 = quantize_with_tpdf_dither(
            srgb_sharp,
            bit_depth=8,
            enable_dither=cfg.tpdf_dither,
            seed=seed,
        )

    clipped_white_pct = float(np.mean(np.all(srgb_u8 >= 255, axis=-1)) * 100.0)
    receipt = {
        "pipeline_version": OPTICS_PIPELINE_VERSION,
        "preset": cfg.preset_name,
        "seed": int(seed),
        "exposure_ev": round(ev, 4),
        "bit_depth": int(bit_depth),
        "pre_exposure_linear": True,
        "stages_applied": [
            "dual_bloom_veil",
            "lens_mtf_ca_vignette",
            "cmos_shot_readout_noise",
            "highlight_desat_tonemap",
            "post_sharpen_tpdf_dither",
        ],
        "bloom": t_bloom,
        "lens": t_lens,
        "sensor_noise": t_noise,
        "clipped_white_pct": round(clipped_white_pct, 4),
        "tpdf_dither_enabled": bool(cfg.tpdf_dither),
        "sharpen_sigma_px": float(cfg.sharpen_sigma_px),
    }

    return OpticalFinishResult(
        srgb_float=dither_f,
        srgb_u8=srgb_u8,
        srgb_u16=srgb_u16,
        linear_post_optics=s3,
        preset=cfg.preset_name,
        seed=int(seed),
        bit_depth=int(bit_depth),
        config=cfg.to_dict(),
        receipt=receipt,
    )


def process_optics_file(
    input_path: str | Path,
    output_path: str | Path,
    *,
    preset: str = "architectural_fullframe",
    seed: int = 42,
    exposure_ev: float | None = None,
    bit_depth: int = 8,
    receipt_path: str | Path | None = None,
) -> dict[str, Any]:
    """
    Load a scene-linear ``.exr`` / ``.npy`` (or fallback SDR image converted
    via inverse sRGB), apply :func:`finish_linear_frame`, save the output PNG
    (and optional JSON receipt), and return the summary dictionary.
    """
    in_p = Path(input_path)
    if not in_p.is_file():
        raise FileNotFoundError(f"Input frame not found: {in_p}")

    if in_p.suffix.lower() in {".exr", ".npy"}:
        rgb_lin = load_linear_exr(in_p)
    else:
        sdr = np.asarray(Image.open(in_p).convert("RGB"), dtype=np.float32) / 255.0
        rgb_lin = srgb_to_linear(sdr)

    res = finish_linear_frame(
        rgb_lin,
        preset=preset,
        seed=seed,
        exposure_ev=exposure_ev,
        bit_depth=bit_depth,
    )

    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    if bit_depth == 16 and res.srgb_u16 is not None and out_p.suffix.lower() == ".npy":
        np.save(str(out_p), res.srgb_u16)
    else:
        Image.fromarray(res.srgb_u8, mode="RGB").save(str(out_p))

    summary = res.to_summary_dict()
    summary["input_path"] = str(in_p)
    summary["output_path"] = str(out_p)
    if receipt_path is not None:
        rp = Path(receipt_path)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        summary["receipt_path"] = str(rp)
    return summary
