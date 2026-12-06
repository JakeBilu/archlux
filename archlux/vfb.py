"""
ArchLux ACES 2.0 Optical Darkroom & 3D `.cube` LUT Virtual Frame Buffer (VFB)
=============================================================================

Pure-Python/NumPy scene-linear HDR -> editorial architectural photography
post-processing pipeline:

1. Scene-linear float32 OpenEXR / NumPy loader with NaN/Inf sanitization.
2. Exposure (EV) & optional neutral-reference white-balance adjustment.
3. Multi-scale physical **Optical Halation** (tight mullion glow + medium sheer
   wrap + wide atmospheric lens veil) allowing daytime sunlit sheer curtains to
   breathe naturally to `0.985–1.00` pure white (abolishing artificial `p99<=0.96`
   grey highlight ceilings).
4. **ACES 2.0** gamut-mapped RRT+ODT tone mapping (plus optional Filmic/Reinhard
   blend for controlled highlight chroma preservation) maintaining `0.45–0.56`
   midtone comfort and grounded `0.015–0.030` contact shadow toe.
5. Adobe `.cube` 3D LUT parser, clean-room architectural LUT generator, and fast
   vectorized trilinear 3D LUT interpolator.
6. Edge-preserving unsharp micro-sharpen (`0.55`) & luminance-weighted `0.25%`
   monochromatic optical CMOS micro-grain.
"""

from __future__ import annotations

import math
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

# Enable OpenCV OpenEXR float32 decoding before importing cv2
os.environ.setdefault("OPENCV_IO_ENABLE_OPENEXR", "1")

import numpy as np

try:
    import OpenEXR  # type: ignore
except ImportError:
    OpenEXR = None

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None

from PIL import Image

from archlux.lighting import kelvin_to_linear_rgb


@dataclass
class VFBConfig:
    """Parameters governing the ArchLux ACES 2.0 optical darkroom pass."""

    exposure_ev: float = 0.0
    auto_exposure: bool = False
    target_midtone_linear: float = 0.24
    white_balance_k: float | None = None  # None or 6500K = pure neutral D65
    wb_strength: float = 0.18

    # Multi-scale linear optical halation around bright daytime windows & lamps
    halation_intensity: float = 0.065
    halation_threshold: float = 1.05
    halation_cap: float = 14.0

    # Tone-mapping: "aces2" (recommended), "aces_filmic", or "hybrid_aces_reinhard"
    tonemap: str = "aces2"
    highlight_compress: float = 0.25  # Gentle pre-shoulder protection [0.0..1.0]
    aces_white_boost: float = 1.035   # Smooth ACES 2.0 clean peak white reach
    soft_shoulder_start: float = 0.90 # Soft filmic highlight knee start (preserves sheer pleats!)
    soft_shoulder_ceiling: float = 0.996  # Asymptotic ceiling preventing dead-flat 1.000 blobs

    # Filmic shadow toe, midtone contrast, local micro-clarity & saturation
    # `filmic_toe` is DEPRECATED (default 0.0): ACES already carries a strong toe, stacking a second
    # multiplicative toe + a pivoted S-curve is what ink-blacked dark timber (G12 black-crush).
    filmic_toe: float = 0.0
    contrast: float = 1.06
    # Architectural Shadow Detail Lift (display-linear log-domain recovery window; 0 disables).
    shadow_lift: float = 2.0
    shadow_lift_center: float = 0.010   # display-linear luminance ~ sRGB 0.10 (dark walnut / bronze / leather)
    shadow_lift_lo_decades: float = 0.90  # slow fade toward black: crevices stay deep (~0.02-0.03 sRGB) but never ink
    shadow_lift_hi_decades: float = 0.50  # fade out before midtones
    # Soft white ceiling: monotonic tanh knee above `white_knee` so sheer cores never become dead-flat 1.000 (G10)
    white_ceiling: float = 0.995
    white_knee: float = 0.965
    shadow_pedestal: float = 0.0013     # display-linear black pedestal (~sRGB 0.017): no pixel is ever dead RGB(0,0,0)
    clarity: float = 0.10
    saturation: float = 1.02

    # 3D .cube LUT (either file path or built-in clean-room preset name)
    lut_path: str | None = None
    lut_preset: str | None = "arch_editorial_clean"
    lut_strength: float = 0.22

    # Final optical finish: micro-sharpen, subtle 35mm CMOS grain & tilt-shift lens optics (Pillar 7)
    sharpen_amount: float = 0.55
    sharpen_sigma: float = 1.0
    grain_amount: float = 0.0028
    grain_seed: int = 20261205
    chromatic_aberration_px: float = 0.40  # Corner lateral R/B shift in px (0 at optical center)
    vignette_strength: float = 0.055       # Gentle photographic cosine-4th corner falloff (~5.5%)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CubeLUT3D:
    """Standard Adobe `.cube` 3D Lookup Table."""

    title: str
    size: int
    domain_min: np.ndarray  # shape (3,)
    domain_max: np.ndarray  # shape (3,)
    table: np.ndarray       # shape (size, size, size, 3) indexed [r, g, b, ch]


def load_linear_exr(path: str | Path) -> np.ndarray:
    """
    Load a scene-linear float32 RGB image from `.exr` or cached `.npy`.
    Sanitizes NaN, Inf, and negative radiance values.
    """
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Linear HDR input not found: {p}")

    if p.suffix.lower() == ".npy":
        arr = np.load(str(p)).astype(np.float32, copy=False)
    else:
        arr = None
        if OpenEXR is not None and hasattr(OpenEXR, "File"):
            try:
                exr_file = OpenEXR.File(str(p))
                ch = exr_file.channels()
                if "RGB" in ch:
                    arr = np.asarray(ch["RGB"].pixels, dtype=np.float32)
                elif "RGBA" in ch:
                    arr = np.asarray(ch["RGBA"].pixels, dtype=np.float32)[:, :, :3]
                elif all(k in ch for k in ("R", "G", "B")):
                    arr = np.stack(
                        [
                            np.asarray(ch["R"].pixels, dtype=np.float32),
                            np.asarray(ch["G"].pixels, dtype=np.float32),
                            np.asarray(ch["B"].pixels, dtype=np.float32),
                        ],
                        axis=-1,
                    )
            except Exception:
                arr = None
        if arr is None and cv2 is not None:
            raw = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
            if raw is not None:
                if raw.ndim == 2:
                    raw = np.stack([raw, raw, raw], axis=-1)
                elif raw.shape[2] >= 3:
                    raw = raw[:, :, :3][:, :, ::-1]  # BGR -> RGB
                arr = raw.astype(np.float32, copy=False)
        if arr is None:
            npy_sidecar = p.with_suffix(".npy")
            if npy_sidecar.is_file():
                arr = np.load(str(npy_sidecar)).astype(np.float32, copy=False)
        if arr is None:
            raise RuntimeError(
                f"Unable to decode EXR '{p}'. Install OpenEXR (`pip install OpenEXR`) or opencv-python-headless."
            )

    if arr.ndim != 3 or arr.shape[2] < 3:
        raise ValueError(f"Expected HxWx3 RGB array, got shape {arr.shape}")
    arr = arr[:, :, :3]
    arr = np.nan_to_num(arr, nan=0.0, posinf=100.0, neginf=0.0)
    return np.maximum(arr, 0.0).astype(np.float32, copy=False)


def linear_to_srgb(rgb: np.ndarray) -> np.ndarray:
    """Exact IEC 61966-2-1 linear Rec.709 -> sRGB transfer curve."""
    c = np.clip(rgb, 0.0, 1.0).astype(np.float32)
    return np.where(
        c <= 0.0031308,
        c * 12.92,
        1.055 * np.power(np.maximum(c, 1e-12), 1.0 / 2.4) - 0.055,
    ).astype(np.float32)


def srgb_to_linear(srgb: np.ndarray) -> np.ndarray:
    """Exact inverse IEC 61966-2-1 sRGB -> linear Rec.709 transfer curve."""
    c = np.clip(srgb, 0.0, 1.0).astype(np.float32)
    return np.where(
        c <= 0.04045,
        c / 12.92,
        np.power((c + 0.055) / 1.055, 2.4),
    ).astype(np.float32)


def _gaussian_blur(img: np.ndarray, sigma: float) -> np.ndarray:
    if sigma <= 0.15:
        return img
    if cv2 is not None:
        return cv2.GaussianBlur(
            img, (0, 0), sigmaX=float(sigma), sigmaY=float(sigma), borderType=cv2.BORDER_REFLECT
        )
    # Pure NumPy separable Gaussian fallback
    radius = max(1, int(math.ceil(3.0 * sigma)))
    x = np.arange(-radius, radius + 1, dtype=np.float32)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    k /= k.sum()

    def _conv1d(arr: np.ndarray, axis: int) -> np.ndarray:
        pad_width = [(0, 0)] * arr.ndim
        pad_width[axis] = (radius, radius)
        padded = np.pad(arr, pad_width, mode="reflect")
        out = np.zeros_like(arr, dtype=np.float32)
        for i, w in enumerate(k):
            sl = [slice(None)] * arr.ndim
            sl[axis] = slice(i, i + arr.shape[axis])
            out += w * padded[tuple(sl)]
        return out

    return _conv1d(_conv1d(img, axis=0), axis=1)


def compute_white_balance_gains(
    kelvin: float | None, strength: float = 0.18
) -> np.ndarray:
    """
    Compute subtle luminance-preserving architectural white-balance multiplier
    referenced against D65 (6500K). `None` or `6500K` returns exact `[1, 1, 1]`.
    """
    if kelvin is None or abs(float(kelvin) - 6500.0) < 15.0:
        return np.array([1.0, 1.0, 1.0], dtype=np.float32)

    target = np.array(kelvin_to_linear_rgb(float(kelvin), normalize="luma"), dtype=np.float32)
    ref = np.array(kelvin_to_linear_rgb(6500.0, normalize="luma"), dtype=np.float32)
    ratio = target / np.maximum(ref, 1e-4)
    gains = 1.0 + float(strength) * (ratio - 1.0)
    luma = float(0.2126 * gains[0] + 0.7152 * gains[1] + 0.0722 * gains[2])
    return (gains / max(luma, 1e-6)).astype(np.float32)


def apply_optical_halation(
    rgb: np.ndarray,
    intensity: float = 0.065,
    threshold: float = 1.05,
    cap: float = 14.0,
) -> np.ndarray:
    """
    Multi-scale physical lens optical halation & daytime window veiling glare
    computed in untouched scene-linear HDR radiance space.
    """
    if intensity <= 1e-5:
        return rgb

    h, w = rgb.shape[:2]
    lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    # Smooth quadratic soft knee above threshold so sunlit sheer edges glow cleanly
    excess = np.maximum(lum - float(threshold), 0.0)
    weight = excess / (lum + 1e-5)
    bright = np.minimum(rgb * weight[:, :, None], float(cap))

    scale = max(w, h) / 2560.0
    b_tight = _gaussian_blur(bright, max(2.0, 6.0 * scale))
    b_med = _gaussian_blur(bright, max(6.0, 24.0 * scale))
    b_wide = _gaussian_blur(bright, max(16.0, 74.0 * scale))

    halo = 0.42 * b_tight + 0.36 * b_med + 0.22 * b_wide
    return (rgb + float(intensity) * halo).astype(np.float32)


# Public ACES RRT+ODT Rec.709 <-> AP1 color-space conversion matrices (Stephen Hill fit)
_ACES_INPUT_MAT = np.array(
    [
        [0.59719, 0.35458, 0.04823],
        [0.07600, 0.90834, 0.01566],
        [0.02840, 0.13383, 0.83777],
    ],
    dtype=np.float32,
)

_ACES_OUTPUT_MAT = np.array(
    [
        [1.60475, -0.53108, -0.07367],
        [-0.10208, 1.10813, -0.00605],
        [-0.00327, -0.07276, 1.07602],
    ],
    dtype=np.float32,
)


def tonemap_aces2(
    rgb: np.ndarray,
    highlight_compress: float = 0.25,
    white_boost: float = 1.035,
    mode: str = "aces2",
    soft_shoulder_start: float = 0.90,
    soft_shoulder_ceiling: float = 0.996,
) -> np.ndarray:
    """
    Apply ACES 2.0-style gamut-mapped RRT+ODT tone mapping to scene-linear RGB,
    returning display-linear Rec.709 RGB in [0, 1].

    Highlights smoothly transition along an asymptotic filmic soft shoulder
    toward `soft_shoulder_ceiling` (`~0.994`), preserving delicate 3–6% vertical
    pleat modulation inside sunlit sheer curtain cores while preventing dead
    `1.000` flat white clipping blocks.
    """
    x = np.maximum(rgb, 0.0).astype(np.float32)

    # Optional subtle luminance-preserving highlight shoulder protection before ACES
    if highlight_compress > 1e-4:
        lum = 0.2126 * x[:, :, 0] + 0.7152 * x[:, :, 1] + 0.0722 * x[:, :, 2]
        # Soft shoulder above 1.6 linear only — leaves midtones/shadows untouched!
        k = float(highlight_compress) * 0.22
        lum_c = np.where(
            lum > 1.6,
            1.6 + (lum - 1.6) / (1.0 + k * (lum - 1.6)),
            lum,
        )
        scale = np.where(lum > 1e-6, lum_c / np.maximum(lum, 1e-6), 1.0)
        x = x * scale[:, :, None]

    # Rec.709 -> ACES AP1 working space
    v = np.tensordot(x, _ACES_INPUT_MAT.T, axes=1)
    v = np.maximum(v, 0.0)

    # ACES RRT+ODT rational sigmoid
    a = v * (v + 0.0245786) - 0.000090537
    b = v * (0.983729 * v + 0.4329510) + 0.238081
    tm_ap1 = a / np.maximum(b, 1e-6)

    # ACES AP1 -> Rec.709 display linear
    tm = np.tensordot(tm_ap1, _ACES_OUTPUT_MAT.T, axes=1)
    tm = np.maximum(tm, 0.0)

    if mode == "aces2":
        # ACES 2.0 asymptotic photographic highlight soft-shoulder:
        # Preserves subtle 3-6% fold variation inside sunlit sheer cores up to 0.994!
        tm = tm * float(white_boost)
        s0 = max(0.75, min(0.94, float(soft_shoulder_start)))
        ceil = max(s0 + 0.03, min(0.999, float(soft_shoulder_ceiling)))
        head = ceil - s0
        excess = np.maximum(tm - s0, 0.0)
        # Rational asymptotic compression: never hits hard flat 1.000 wall!
        tm = np.where(tm > s0, s0 + head * (excess / (excess + head * 0.65)), tm)
    elif mode == "hybrid_aces_reinhard":
        # 75% ACES 2.0 + 25% luminance-preserving extended Reinhard
        lum_in = 0.2126 * x[:, :, 0] + 0.7152 * x[:, :, 1] + 0.0722 * x[:, :, 2]
        hc = 3.6
        lum_r = lum_in * (1.0 + lum_in / (hc * hc)) / (1.0 + lum_in)
        r_scale = np.where(lum_in > 1e-6, lum_r / np.maximum(lum_in, 1e-6), 1.0)
        reinhard_rgb = np.clip(x * r_scale[:, :, None], 0.0, 1.0)
        tm = 0.75 * np.clip(tm * float(white_boost), 0.0, 1.0) + 0.25 * reinhard_rgb

    return np.clip(tm, 0.0, 1.0).astype(np.float32)


def lift_shadow_detail(
    disp_lin: np.ndarray,
    lift: float = 2.0,
    center: float = 0.010,
    lo_decades: float = 0.90,
    hi_decades: float = 0.50,
    pedestal: float = 0.0,
) -> np.ndarray:
    """
    Architectural Shadow Detail Lift (shadow recovery) on display-linear Rec.709 RGB in [0, 1].

    ACES-style RRT curves already roll the toe hard; dark timber, bronze and leather
    with scene-linear reflectance 0.008-0.06 end up below sRGB 0.05 and merge into dead black.
    Instead of stacking more toe, apply a *luminance-keyed, chroma-preserving log-domain gain window*
    centred on ``center`` (default display-linear 0.010 = sRGB ~0.10): gain = 1 + lift * bump(log10 L)
    with an asymmetric gaussian (``lo_decades`` toward black, ``hi_decades`` toward midtones).
    Pixels one decade below the centre (true contact shadow) get only ~1.4x so crevices stay deep,
    while the dark-wood body opens up ~2.5x so grain, slats and bevels read. Midtones/highlights (>0.15) are untouched.
    """
    x = np.clip(disp_lin, 0.0, 1.0).astype(np.float32)
    if lift <= 1e-4:
        return x
    lum = 0.2126 * x[:, :, 0] + 0.7152 * x[:, :, 1] + 0.0722 * x[:, :, 2]
    z = (np.log10(np.maximum(lum, 1e-6)) - math.log10(max(center, 1e-5)))
    sigma = np.where(z < 0.0, float(lo_decades), float(hi_decades))
    bump = np.exp(-0.5 * (z / sigma) ** 2)
    gain = 1.0 + float(lift) * bump
    out = x * gain[:, :, None]
    if pedestal > 0.0:
        # smooth grey pedestal that decays within ~0.5 decade above itself (leaves everything >0.01 untouched)
        out = out + float(pedestal) * np.exp(-lum / (4.0 * float(pedestal)))[:, :, None]
    # never exceed the unit gamut; keep chroma ratios (gain is scalar per pixel)
    return np.clip(out, 0.0, 1.0).astype(np.float32)


def load_cube_lut(path: str | Path) -> CubeLUT3D:
    """Parse a standard Adobe `.cube` 3D LUT file."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"LUT file not found: {p}")

    title = p.stem
    size: int | None = None
    domain_min = np.array([0.0, 0.0, 0.0], dtype=np.float32)
    domain_max = np.array([1.0, 1.0, 1.0], dtype=np.float32)
    rows: list[tuple[float, float, float]] = []

    for raw_line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        upper = line.upper()
        if upper.startswith("TITLE"):
            title = line.split(None, 1)[1].strip().strip('"')
        elif upper.startswith("LUT_3D_SIZE"):
            size = int(line.split()[1])
        elif upper.startswith("DOMAIN_MIN"):
            vals = [float(x) for x in line.split()[1:4]]
            domain_min = np.array(vals, dtype=np.float32)
        elif upper.startswith("DOMAIN_MAX"):
            vals = [float(x) for x in line.split()[1:4]]
            domain_max = np.array(vals, dtype=np.float32)
        elif upper.startswith("LUT_1D_SIZE"):
            raise ValueError("1D .cube LUTs are not supported; expected LUT_3D_SIZE.")
        else:
            parts = line.split()
            if len(parts) >= 3:
                rows.append((float(parts[0]), float(parts[1]), float(parts[2])))

    if size is None or size < 2:
        raise ValueError(f"Invalid or missing LUT_3D_SIZE in {p}")
    expected = size ** 3
    if len(rows) != expected:
        raise ValueError(f"Expected {expected} LUT entries for size {size}, got {len(rows)}")

    # Adobe .cube spec: Red changes fastest, then Green, then Blue
    arr = np.array(rows, dtype=np.float32).reshape((size, size, size, 3))
    # Transpose from [b, g, r, 3] to [r, g, b, 3]
    table = np.transpose(arr, (2, 1, 0, 3)).copy()
    return CubeLUT3D(
        title=title,
        size=size,
        domain_min=domain_min,
        domain_max=domain_max,
        table=table,
    )


def save_cube_lut(lut: CubeLUT3D, path: str | Path) -> Path:
    """Write a `CubeLUT3D` to standard Adobe `.cube` format."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f'TITLE "{lut.title}"',
        f"LUT_3D_SIZE {lut.size}",
        f"DOMAIN_MIN {lut.domain_min[0]:.6f} {lut.domain_min[1]:.6f} {lut.domain_min[2]:.6f}",
        f"DOMAIN_MAX {lut.domain_max[0]:.6f} {lut.domain_max[1]:.6f} {lut.domain_max[2]:.6f}",
    ]
    # Adobe .cube order: b outer, g middle, r inner
    for b in range(lut.size):
        for g in range(lut.size):
            for r in range(lut.size):
                vr, vg, vb = lut.table[r, g, b]
                lines.append(f"{vr:.6f} {vg:.6f} {vb:.6f}")
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def _lut_shadow_taper(x: np.ndarray) -> np.ndarray:
    """Fade the S-curve's shadow-side darkening to zero below ~0.30 (G12: never crush dark timber)."""
    t = np.clip(x / 0.30, 0.0, 1.0)
    below = t * t * (3.0 - 2.0 * t)
    return np.where(x < 0.5, below, 1.0)


def generate_editorial_cube_lut(
    preset: str = "arch_editorial_clean", size: int = 17
) -> CubeLUT3D:
    """
    Generate clean-room procedural architectural photography 3D LUTs.

    Presets:
      * ``arch_editorial_clean``: Crisp architectural magazine grading — clean
        neutral-cool whites, rich grounded shadow toe, gentle timber warmth in
        mid-warm hues without tinting neutral plaster.
      * ``arch_nordic_daylight``: Airy high-key daylight aesthetic with clean
        cool highlight rolloff and crisp micro-contrast.
      * ``arch_warm_timber``: Balanced residential luxury grade accentuating
        walnut/oak midtones while keeping neutral whites pure.
    """
    grid = np.linspace(0.0, 1.0, size, dtype=np.float32)
    rr, gg, bb = np.meshgrid(grid, grid, grid, indexing="ij")
    rgb = np.stack([rr, gg, bb], axis=-1)

    lum = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    sat = np.max(rgb, axis=-1) - np.min(rgb, axis=-1)

    out = rgb.copy()
    if preset == "arch_editorial_clean":
        # Gentle architectural S-curve anchoring blacks and lifting crisp whites
        s_curve = out - 0.028 * np.sin(2.0 * math.pi * out) * _lut_shadow_taper(out)
        # Keep highlights clean neutral-cool (tiny blue lift only near high white)
        hi_mask = np.clip((lum - 0.72) / 0.28, 0.0, 1.0) * (1.0 - np.clip(sat * 3.0, 0.0, 1.0))
        s_curve[..., 2] += 0.012 * hi_mask
        s_curve[..., 0] -= 0.004 * hi_mask
        # (v0.3.1) no extra shadow darkening here: contact shadows are anchored by the render itself
        # Subtle timber richness ONLY on already-warm wood hues (never on neutral white!)
        warm_mask = np.clip((rgb[..., 0] - rgb[..., 2] - 0.08) * 3.5, 0.0, 1.0) * (
            1.0 - hi_mask
        )
        s_curve[..., 0] += 0.016 * warm_mask
        s_curve[..., 1] += 0.005 * warm_mask
        out = s_curve
    elif preset == "arch_nordic_daylight":
        s_curve = out - 0.022 * np.sin(2.0 * math.pi * out) * _lut_shadow_taper(out)
        hi_mask = np.clip((lum - 0.65) / 0.35, 0.0, 1.0)
        s_curve[..., 2] += 0.016 * hi_mask
        s_curve[..., 0] -= 0.008 * hi_mask
        out = s_curve
    elif preset == "arch_warm_timber":
        s_curve = out - 0.032 * np.sin(2.0 * math.pi * out) * _lut_shadow_taper(out)
        mid_mask = 4.0 * lum * (1.0 - lum)
        warm_mask = np.clip((rgb[..., 0] - rgb[..., 2] - 0.05) * 3.0, 0.0, 1.0) * mid_mask
        s_curve[..., 0] += 0.024 * warm_mask
        s_curve[..., 1] += 0.008 * warm_mask
        out = s_curve
    else:
        raise ValueError(f"Unknown ArchLux LUT preset: {preset}")

    return CubeLUT3D(
        title=f"ArchLux_{preset}",
        size=size,
        domain_min=np.array([0.0, 0.0, 0.0], dtype=np.float32),
        domain_max=np.array([1.0, 1.0, 1.0], dtype=np.float32),
        table=np.clip(out, 0.0, 1.0).astype(np.float32),
    )


def apply_lut_3d(srgb: np.ndarray, lut: CubeLUT3D, strength: float = 1.0) -> np.ndarray:
    """Fast vectorized trilinear 3D LUT interpolation on display sRGB in [0, 1]."""
    strength = float(np.clip(strength, 0.0, 1.0))
    if strength <= 1e-5:
        return srgb

    span = np.maximum(lut.domain_max - lut.domain_min, 1e-6)
    norm = np.clip((srgb - lut.domain_min) / span, 0.0, 1.0)
    coords = norm * float(lut.size - 1)

    i0 = np.floor(coords).astype(np.int32)
    i1 = np.minimum(i0 + 1, lut.size - 1)
    f = (coords - i0).astype(np.float32)

    r0, g0, b0 = i0[..., 0], i0[..., 1], i0[..., 2]
    r1, g1, b1 = i1[..., 0], i1[..., 1], i1[..., 2]
    fr, fg, fb = f[..., 0:1], f[..., 1:2], f[..., 2:3]

    t = lut.table
    c000 = t[r0, g0, b0]
    c100 = t[r1, g0, b0]
    c010 = t[r0, g1, b0]
    c110 = t[r1, g1, b0]
    c001 = t[r0, g0, b1]
    c101 = t[r1, g0, b1]
    c011 = t[r0, g1, b1]
    c111 = t[r1, g1, b1]

    c00 = c000 * (1.0 - fr) + c100 * fr
    c10 = c010 * (1.0 - fr) + c110 * fr
    c01 = c001 * (1.0 - fr) + c101 * fr
    c11 = c011 * (1.0 - fr) + c111 * fr

    c0 = c00 * (1.0 - fg) + c10 * fg
    c1 = c01 * (1.0 - fg) + c11 * fg
    mapped = c0 * (1.0 - fb) + c1 * fb

    if strength >= 0.999:
        return np.clip(mapped, 0.0, 1.0).astype(np.float32)
    return np.clip(srgb * (1.0 - strength) + mapped * strength, 0.0, 1.0).astype(np.float32)


def apply_lens_optics(
    srgb: np.ndarray,
    *,
    chromatic_aberration_px: float = 0.40,
    vignette_strength: float = 0.055,
) -> np.ndarray:
    """
    Pillar 7 — Subtle architectural tilt-shift lens micro-character:
      * Radial lateral Chromatic Aberration (`~0.4px` at corners, strictly `0.0px`
        at the optical center): shifts Red slightly outward and Blue slightly
        inward proportional to `r^2`, keeping central cabinetry razor-sharp.
      * Natural cosine-4th optical vignette (`~5%–6%` edge falloff), softly
        guarded in deep shadows so dark corners never black-crush (G12-safe).
    """
    out = np.clip(srgb, 0.0, 1.0).astype(np.float32, copy=True)
    h, w = out.shape[:2]
    if h < 16 or w < 16:
        return out

    ys = np.linspace(-1.0, 1.0, h, dtype=np.float32)[:, None]
    xs = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :]
    r2 = xs * xs + ys * ys  # 0 at center, 2 at extreme corners

    if chromatic_aberration_px > 1e-4:
        # Scale shift smoothly with image width relative to 2560px so 1280px/2560px stay consistent
        px_scale = float(chromatic_aberration_px) * (float(w) / 2560.0)
        # Displace R outward (+px_scale at corner r^2=2) and B inward (-px_scale)
        dx = xs * (r2 * 0.5) * px_scale
        dy = ys * (r2 * 0.5) * px_scale

        base_x = np.arange(w, dtype=np.float32)[None, :]
        base_y = np.arange(h, dtype=np.float32)[:, None]

        def _bilinear_sample(chan: np.ndarray, sx: np.ndarray, sy: np.ndarray) -> np.ndarray:
            sx_c = np.clip(sx, 0.0, w - 1.001)
            sy_c = np.clip(sy, 0.0, h - 1.001)
            x0 = np.floor(sx_c).astype(np.int32)
            y0 = np.floor(sy_c).astype(np.int32)
            x1 = np.minimum(x0 + 1, w - 1)
            y1 = np.minimum(y0 + 1, h - 1)
            fx = sx_c - x0
            fy = sy_c - y0
            v00 = chan[y0, x0]
            v10 = chan[y0, x1]
            v01 = chan[y1, x0]
            v11 = chan[y1, x1]
            return (
                v00 * (1.0 - fx) * (1.0 - fy)
                + v10 * fx * (1.0 - fy)
                + v01 * (1.0 - fx) * fy
                + v11 * fx * fy
            )

        out[:, :, 0] = _bilinear_sample(out[:, :, 0], base_x - dx, base_y - dy)
        out[:, :, 2] = _bilinear_sample(out[:, :, 2], base_x + dx, base_y + dy)

    if vignette_strength > 1e-5:
        # Smooth radial vignette (~5-6% max darkening at corners), tapered in deep shadows to preserve G12
        lum = 0.2126 * out[:, :, 0] + 0.7152 * out[:, :, 1] + 0.0722 * out[:, :, 2]
        shadow_guard = np.clip((lum - 0.04) / 0.14, 0.0, 1.0)
        vig = 1.0 - float(vignette_strength) * np.clip(r2 * 0.5, 0.0, 1.0) * shadow_guard
        out = np.clip(out * vig[:, :, None], 0.0, 1.0)

    return out.astype(np.float32)


def apply_optical_finish(
    srgb: np.ndarray,
    *,
    filmic_toe: float = 0.0,
    contrast: float = 1.06,
    clarity: float = 0.10,
    saturation: float = 1.02,
    sharpen_amount: float = 0.55,
    sharpen_sigma: float = 1.0,
    grain_amount: float = 0.0028,
    grain_seed: int = 20261205,
    chromatic_aberration_px: float = 0.40,
    vignette_strength: float = 0.055,
) -> np.ndarray:
    """
    Apply architectural filmic shadow toe, contrast, midtone clarity,
    edge-preserving micro-sharpen, and luminance-weighted optical CMOS grain.
    """
    out = np.clip(srgb, 0.0, 1.0).astype(np.float32)

    # 1. Filmic shadow toe (grounds under-bed & wall-corner contact shadows to ~0.015)
    if filmic_toe > 1e-4:
        lum = 0.2126 * out[:, :, 0] + 0.7152 * out[:, :, 1] + 0.0722 * out[:, :, 2]
        toe_mask = np.clip((0.30 - lum) / 0.30, 0.0, 1.0) ** 2.0
        out = out * (1.0 - float(filmic_toe) * 0.42 * toe_mask[:, :, None])

    # 2. Gentle photographic contrast centered on neutral architectural midtone 0.48
    if abs(contrast - 1.0) > 1e-4:
        pivot = 0.48
        # Smooth S-taper near 0 and 1 so highlights never harsh-clip
        delta = out - pivot
        taper = 1.0 - 0.35 * (np.abs(delta) / 0.52) ** 2
        # Shadow side: contrast gain fades to zero below sRGB ~0.35 (pivoted S-curves otherwise darken dark timber)
        sh = np.clip(out / 0.35, 0.0, 1.0)
        sh = sh * sh * (3.0 - 2.0 * sh)
        gain = np.where(delta < 0.0, (float(contrast) - 1.0) * taper * sh, (float(contrast) - 1.0) * taper)
        out = np.clip(pivot + delta * (1.0 + gain), 0.0, 1.0)

    # 3. Local midtone micro-clarity (brings out wainscot joints, linen creases & art impasto)
    if clarity > 1e-4:
        h, w = out.shape[:2]
        rad = max(4.0, 18.0 * (max(w, h) / 2560.0))
        low_freq = _gaussian_blur(out, rad)
        detail = out - low_freq
        lum = 0.2126 * out[:, :, 0] + 0.7152 * out[:, :, 1] + 0.0722 * out[:, :, 2]
        mid_weight = 4.0 * lum * (1.0 - lum)
        out = np.clip(out + float(clarity) * detail * mid_weight[:, :, None], 0.0, 1.0)

    # 4. Balanced chroma saturation
    if abs(saturation - 1.0) > 1e-4:
        lum = (0.2126 * out[:, :, 0] + 0.7152 * out[:, :, 1] + 0.0722 * out[:, :, 2])[:, :, None]
        out = np.clip(lum + (out - lum) * float(saturation), 0.0, 1.0)

    # 5. Edge-preserving unsharp micro-sharpen (0.55 recovers crisp 1px texture pores)
    if sharpen_amount > 1e-4:
        blurred = _gaussian_blur(out, float(sharpen_sigma))
        hp = out - blurred
        # Clamp per-pixel halo overshoot so bright window edges never get dark rings
        hp = np.clip(hp, -0.06, 0.06)
        lum = 0.2126 * out[:, :, 0] + 0.7152 * out[:, :, 1] + 0.0722 * out[:, :, 2]
        edge_guard = 1.0 - np.clip((lum - 0.92) / 0.08, 0.0, 1.0)
        out = np.clip(out + float(sharpen_amount) * hp * edge_guard[:, :, None], 0.0, 1.0)

    # 6. Subtle monochromatic optical CMOS micro-grain (0.25%)
    if grain_amount > 1e-6:
        rng = np.random.default_rng(int(grain_seed))
        h, w = out.shape[:2]
        noise = rng.normal(0.0, float(grain_amount), size=(h, w, 1)).astype(np.float32)
        lum = (0.2126 * out[:, :, 0] + 0.7152 * out[:, :, 1] + 0.0722 * out[:, :, 2])[:, :, None]
        # Sensor photon-shot weighting: gentle in midtones, vanishes cleanly at pure white/black
        weight = np.sqrt(np.clip(lum, 0.0, 1.0)) * (1.0 - np.clip(lum, 0.0, 1.0) ** 2)
        out = np.clip(out + noise * (1.45 * weight), 0.0, 1.0)

    # 7. Subtle tilt-shift lens optics (0.4px corner lateral CA + 5.5% gentle vignette)
    if chromatic_aberration_px > 1e-4 or vignette_strength > 1e-5:
        out = apply_lens_optics(
            out,
            chromatic_aberration_px=chromatic_aberration_px,
            vignette_strength=vignette_strength,
        )

    return out.astype(np.float32)


def soft_white_ceiling(srgb: np.ndarray, knee: float = 0.90, ceiling: float = 0.992) -> np.ndarray:
    """Monotonic tanh shoulder above ``knee`` toward ``ceiling`` (never hard-clips; preserves 3-6 % sheer pleat modulation)."""
    if ceiling >= 0.9995:
        return srgb
    k = float(knee)
    span = max(float(ceiling) - k, 1e-4)
    over = np.maximum(srgb - k, 0.0)
    comp = k + span * np.tanh(over / span)
    return np.where(srgb > k, comp, srgb).astype(np.float32)


def process_vfb_array(
    linear_rgb: np.ndarray, config: VFBConfig | None = None
) -> tuple[np.ndarray, dict[str, Any]]:
    """
    Execute the complete ArchLux VFB pipeline in memory and return
    `(srgb_float32, telemetry_dict)`.
    """
    cfg = config or VFBConfig()
    rgb = np.maximum(np.nan_to_num(linear_rgb, nan=0.0, posinf=100.0, neginf=0.0), 0.0).astype(
        np.float32, copy=False
    )

    auto_ev = 0.0
    if cfg.auto_exposure:
        lum_raw = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
        valid = lum_raw[(lum_raw > 1e-4) & (lum_raw < 20.0)]
        if valid.size > 100:
            med = float(np.median(valid))
            auto_ev = float(np.clip(math.log2(cfg.target_midtone_linear / max(med, 1e-4)), -4.0, 4.0))

    total_ev = float(cfg.exposure_ev) + auto_ev
    rgb = rgb * float(2.0 ** total_ev)

    # Subtle optional white balance (neutral D65 by default)
    wb = compute_white_balance_gains(cfg.white_balance_k, strength=cfg.wb_strength)
    rgb = rgb * wb[None, None, :]

    # Multi-scale linear optical halation around bright daytime windows & lamps
    rgb = apply_optical_halation(
        rgb,
        intensity=cfg.halation_intensity,
        threshold=cfg.halation_threshold,
        cap=cfg.halation_cap,
    )

    # ACES 2.0 gamut-mapped tone mapping with asymptotic soft highlight shoulder
    disp_lin = tonemap_aces2(
        rgb,
        highlight_compress=cfg.highlight_compress,
        white_boost=cfg.aces_white_boost,
        mode=cfg.tonemap,
        soft_shoulder_start=cfg.soft_shoulder_start,
        soft_shoulder_ceiling=cfg.soft_shoulder_ceiling,
    )

    # Architectural Shadow Detail Lift (replaces stacked toe): opens dark walnut / bronze / leather
    disp_lin = lift_shadow_detail(
        disp_lin,
        lift=cfg.shadow_lift,
        center=cfg.shadow_lift_center,
        lo_decades=cfg.shadow_lift_lo_decades,
        hi_decades=cfg.shadow_lift_hi_decades,
        pedestal=cfg.shadow_pedestal,
    )

    # Exact IEC sRGB transfer
    srgb = linear_to_srgb(disp_lin)

    # Optional 3D .cube LUT
    lut_used = None
    if cfg.lut_strength > 1e-4:
        if cfg.lut_path and Path(cfg.lut_path).is_file():
            lut = load_cube_lut(cfg.lut_path)
            srgb = apply_lut_3d(srgb, lut, strength=cfg.lut_strength)
            lut_used = lut.title
        elif cfg.lut_preset:
            lut = generate_editorial_cube_lut(cfg.lut_preset)
            srgb = apply_lut_3d(srgb, lut, strength=cfg.lut_strength)
            lut_used = lut.title

    # Final optical finish (contrast, micro-clarity, sharpen, CMOS grain, lens optics)
    srgb = apply_optical_finish(
        srgb,
        filmic_toe=cfg.filmic_toe,
        contrast=cfg.contrast,
        clarity=cfg.clarity,
        saturation=cfg.saturation,
        sharpen_amount=cfg.sharpen_amount,
        sharpen_sigma=cfg.sharpen_sigma,
        grain_amount=cfg.grain_amount,
        grain_seed=cfg.grain_seed,
        chromatic_aberration_px=cfg.chromatic_aberration_px,
        vignette_strength=cfg.vignette_strength,
    )

    srgb = soft_white_ceiling(srgb, knee=cfg.white_knee, ceiling=cfg.white_ceiling)

    lum_out = 0.2126 * srgb[:, :, 0] + 0.7152 * srgb[:, :, 1] + 0.0722 * srgb[:, :, 2]
    stats = {
        "total_ev": round(total_ev, 4),
        "auto_ev": round(auto_ev, 4),
        "tonemap": cfg.tonemap,
        "lut_used": lut_used,
        "luma_mean": round(float(np.mean(lum_out)), 4),
        "luma_p02": round(float(np.percentile(lum_out, 2)), 4),
        "pct_luma_below_002": round(float(np.mean(lum_out < 0.02) * 100.0), 3),
        "luma_p50": round(float(np.percentile(lum_out, 50)), 4),
        "luma_p95": round(float(np.percentile(lum_out, 95)), 4),
        "luma_p99": round(float(np.percentile(lum_out, 99)), 4),
        "luma_max": round(float(np.max(lum_out)), 4),
        "pct_pure_white": round(float(np.mean(lum_out >= 0.98) * 100.0), 3),
    }
    return srgb, stats


def process_vfb_file(
    exr_path: str | Path,
    out_png_path: str | Path,
    config: VFBConfig | None = None,
) -> dict[str, Any]:
    """Load an EXR/NPY HDR frame, run ArchLux VFB, and save lossless 8-bit sRGB PNG."""
    linear_rgb = load_linear_exr(exr_path)
    srgb, stats = process_vfb_array(linear_rgb, config=config)
    u8 = np.clip(np.rint(srgb * 255.0), 0, 255).astype(np.uint8)
    out_p = Path(out_png_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(u8, mode="RGB").save(out_p, format="PNG", compress_level=4)
    stats["out_path"] = str(out_p)
    stats["bytes"] = out_p.stat().st_size
    return stats
