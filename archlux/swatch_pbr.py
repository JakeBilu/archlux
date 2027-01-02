"""
ArchLux Clean-Room Physics-Banded Single-Swatch to PBR Engine (`archlux.swatch_pbr`)
====================================================================================

Converts a single flat architectural material swatch photograph (JPG/PNG/WebP —
wood laminate, honed sintered stone / marble / porcelain tile, woven linen /
boucle upholstery fabric, or brushed anodized metal) into a complete, energy-
conserved, optionally seamlessly tileable 6-map PBR texture set plus a one-click
Blender 5.2+ ``Principled BSDF`` material recipe, using pure Python + NumPy +
Pillow on CPU (`< 0.2 s` at 512px, zero PyTorch / GPU / external CDN dependencies).

Why Physics-Banded Synthesis Beats Naive ``Luma -> Sobel`` Converters
---------------------------------------------------------------------
Naive single-image PBR plugins treat raw pixel luminance as surface height and
flatten lighting with aggressive box blurs. On architectural materials this
causes two severe artifacts:

1. **Macro-grain / vein washout** — aggressive high-pass lighting removal washes
   out walnut cathedral contrast and natural stone veining.
2. **Dark-vein / dark-knot fake craters** — dark marble veins and dark wood
   knots are carved into deep canyons in the normal map, breaking grazing
   specular highlights.

``archlux.swatch_pbr`` solves both with four dedicated physical profiles
(``MaterialProfile``):

* ``matte_wood_laminate`` — Ultra-low-frequency homomorphic illumination
  flattening preserves macro cathedral grain while an orientation-aware pore
  bandpass filter drives micro-normals, open-pore roughness lift, and vessel
  cavity AO (zero dark-knot craters).
* ``honed_stone_porcelain`` — Explicit **Vein-Depth Suppression** keeps macro
  normals planar (``flatness >= 92%``) across bold dark veins while synthesizing
  dual-scale micro-crystalline roughness (``0.18–0.42``) and micro-grain normal.
* ``woven_fabric_boucle`` — Multi-scale yarn/crossover height extraction, strong
  isotropic inter-yarn cavity AO, and ultra-matte fiber roughness
  (``0.85–0.98``, aligned with ArchLux ``G11``).
* ``brushed_metal_anodized`` — Orientation-detected directional anisotropic
  micro-brush normals, calibrated metallic map (``0.88–0.99``), and fine
  micro-scratch roughness variation.

Every profile enforces physical dielectric/architectural albedo energy
conservation (``mean <= 0.76``, ``p99 <= 0.82``), exact unit-length OpenGL
tangent-space normals (``+Y`` up), and optional two-band minimum-error seam
quilting for seamless tiling across all 6 maps.
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


class MaterialProfile(str, Enum):
    """Supported architectural material physics profiles."""

    MATTE_WOOD_LAMINATE = "matte_wood_laminate"
    HONED_STONE_PORCELAIN = "honed_stone_porcelain"
    WOVEN_FABRIC_BOUCLE = "woven_fabric_boucle"
    BRUSHED_METAL_ANODIZED = "brushed_metal_anodized"
    FLUTED_WOOD_SLATS = "fluted_wood_slats"
    GLAZED_CERAMIC_TILE = "glazed_ceramic_tile"
    LIME_PLASTER_MICROCEMENT = "lime_plaster_microcement"
    TERRAZZO_PEBBLE_AGGREGATE = "terrazzo_pebble_aggregate"


@dataclass(frozen=True)
class ProfilePhysicsSpec:
    """Physical synthesis & Blender Principled BSDF defaults per profile."""

    profile: MaterialProfile
    label: str
    label_zh: str
    illum_sigma_frac: float
    illum_strength: float
    normal_strength: float
    roughness_base: float
    roughness_range: tuple[float, float]
    metallic_base: float
    ao_strength: float
    coat_weight: float
    coat_roughness: float
    specular_ior_level: float
    anisotropic: float
    sheen_weight: float
    sheen_roughness: float
    bevel_radius_mm: float
    max_albedo_mean: float = 0.74
    max_albedo_p99: float = 0.80


PROFILE_SPECS: dict[MaterialProfile, ProfilePhysicsSpec] = {
    MaterialProfile.MATTE_WOOD_LAMINATE: ProfilePhysicsSpec(
        profile=MaterialProfile.MATTE_WOOD_LAMINATE,
        label="Matte Wood Laminate / Veneer",
        label_zh="哑光木纹防火板 / 实木木皮",
        illum_sigma_frac=0.25,
        illum_strength=0.85,
        normal_strength=1.85,
        roughness_base=0.44,
        roughness_range=(0.32, 0.78),
        metallic_base=0.0,
        ao_strength=0.38,
        coat_weight=0.16,
        coat_roughness=0.26,
        specular_ior_level=0.48,
        anisotropic=0.18,
        sheen_weight=0.0,
        sheen_roughness=0.5,
        bevel_radius_mm=1.6,
    ),
    MaterialProfile.HONED_STONE_PORCELAIN: ProfilePhysicsSpec(
        profile=MaterialProfile.HONED_STONE_PORCELAIN,
        label="Honed Sintered Stone / Porcelain",
        label_zh="柔光岩板 / 大理石 / 瓷砖",
        illum_sigma_frac=0.28,
        illum_strength=0.80,
        normal_strength=0.75,
        roughness_base=0.28,
        roughness_range=(0.18, 0.42),
        metallic_base=0.0,
        ao_strength=0.08,
        coat_weight=0.12,
        coat_roughness=0.22,
        specular_ior_level=0.52,
        anisotropic=0.0,
        sheen_weight=0.0,
        sheen_roughness=0.5,
        bevel_radius_mm=1.4,
    ),
    MaterialProfile.WOVEN_FABRIC_BOUCLE: ProfilePhysicsSpec(
        profile=MaterialProfile.WOVEN_FABRIC_BOUCLE,
        label="Woven Linen / Boucle Upholstery",
        label_zh="亚麻 / 羊羔绒软装布料",
        illum_sigma_frac=0.24,
        illum_strength=0.85,
        normal_strength=2.50,
        roughness_base=0.91,
        roughness_range=(0.85, 0.98),
        metallic_base=0.0,
        ao_strength=0.56,
        coat_weight=0.0,
        coat_roughness=0.5,
        specular_ior_level=0.10,
        anisotropic=0.0,
        sheen_weight=0.72,
        sheen_roughness=0.48,
        bevel_radius_mm=0.0,
    ),
    MaterialProfile.BRUSHED_METAL_ANODIZED: ProfilePhysicsSpec(
        profile=MaterialProfile.BRUSHED_METAL_ANODIZED,
        label="Brushed Champagne / Anodized Metal",
        label_zh="拉丝香槟铜 / 极窄阳极氧化金属",
        illum_sigma_frac=0.30,
        illum_strength=0.75,
        normal_strength=1.15,
        roughness_base=0.28,
        roughness_range=(0.16, 0.46),
        metallic_base=0.95,
        ao_strength=0.16,
        coat_weight=0.0,
        coat_roughness=0.2,
        specular_ior_level=0.50,
        anisotropic=0.58,
        sheen_weight=0.0,
        sheen_roughness=0.5,
        bevel_radius_mm=1.2,
    ),
    MaterialProfile.FLUTED_WOOD_SLATS: ProfilePhysicsSpec(
        profile=MaterialProfile.FLUTED_WOOD_SLATS,
        label="Fluted / Ribbed Timber Wall Panel",
        label_zh="实木长城板 / 格栅木饰面",
        illum_sigma_frac=0.28,
        illum_strength=0.80,
        normal_strength=2.80,
        roughness_base=0.42,
        roughness_range=(0.30, 0.76),
        metallic_base=0.0,
        ao_strength=0.62,
        coat_weight=0.18,
        coat_roughness=0.24,
        specular_ior_level=0.50,
        anisotropic=0.22,
        sheen_weight=0.0,
        sheen_roughness=0.5,
        bevel_radius_mm=1.2,
    ),
    MaterialProfile.GLAZED_CERAMIC_TILE: ProfilePhysicsSpec(
        profile=MaterialProfile.GLAZED_CERAMIC_TILE,
        label="Glossy Glazed Ceramic / Zellige Tile",
        label_zh="亮面釉面砖 / 手工窑变瓷砖",
        illum_sigma_frac=0.26,
        illum_strength=0.82,
        normal_strength=1.35,
        roughness_base=0.12,
        roughness_range=(0.06, 0.90),
        metallic_base=0.0,
        ao_strength=0.42,
        coat_weight=0.78,
        coat_roughness=0.05,
        specular_ior_level=0.56,
        anisotropic=0.0,
        sheen_weight=0.0,
        sheen_roughness=0.5,
        bevel_radius_mm=0.8,
    ),
    MaterialProfile.LIME_PLASTER_MICROCEMENT: ProfilePhysicsSpec(
        profile=MaterialProfile.LIME_PLASTER_MICROCEMENT,
        label="Limewash Plaster / Microcement",
        label_zh="艺术微水泥 / 罗马灰泥涂料",
        illum_sigma_frac=0.30,
        illum_strength=0.72,
        normal_strength=0.85,
        roughness_base=0.82,
        roughness_range=(0.70, 0.94),
        metallic_base=0.0,
        ao_strength=0.16,
        coat_weight=0.0,
        coat_roughness=0.5,
        specular_ior_level=0.32,
        anisotropic=0.0,
        sheen_weight=0.08,
        sheen_roughness=0.65,
        bevel_radius_mm=0.8,
    ),
    MaterialProfile.TERRAZZO_PEBBLE_AGGREGATE: ProfilePhysicsSpec(
        profile=MaterialProfile.TERRAZZO_PEBBLE_AGGREGATE,
        label="Honed Terrazzo / Pebble Aggregate",
        label_zh="柔光水磨石 / 矿石骨料板",
        illum_sigma_frac=0.28,
        illum_strength=0.80,
        normal_strength=0.80,
        roughness_base=0.58,
        roughness_range=(0.18, 0.78),
        metallic_base=0.0,
        ao_strength=0.22,
        coat_weight=0.14,
        coat_roughness=0.22,
        specular_ior_level=0.50,
        anisotropic=0.0,
        sheen_weight=0.0,
        sheen_roughness=0.5,
        bevel_radius_mm=1.2,
    ),
}


@dataclass
class SwatchPBRResult:
    """In-memory PBR texture pack and synthesis telemetry."""

    profile: MaterialProfile
    seamless: bool
    width: int
    height_px: int
    albedo: np.ndarray  # (H, W, 3) float32 sRGB [0, 1]
    normal_xyz: np.ndarray  # (H, W, 3) float32 unit vectors [-1, 1], OpenGL +Y up
    normal_gl: np.ndarray  # (H, W, 3) float32 encoded [0, 1]
    roughness: np.ndarray  # (H, W) float32 linear [0, 1]
    metallic: np.ndarray  # (H, W) float32 linear [0, 1]
    ao: np.ndarray  # (H, W) float32 linear [0, 1]
    height: np.ndarray  # (H, W) float32 linear [0, 1]
    dominant_angle_deg: float
    elapsed_ms: float
    metrics: dict[str, Any]

    def to_map_dict(self) -> dict[str, np.ndarray]:
        return {
            "albedo": self.albedo,
            "normal_xyz": self.normal_xyz,
            "normal_gl": self.normal_gl,
            "roughness": self.roughness,
            "metallic": self.metallic,
            "ao": self.ao,
            "height": self.height,
        }


def resolve_profile(profile: str | MaterialProfile) -> MaterialProfile:
    """Parse a string slug or enum value into a validated ``MaterialProfile``."""
    if isinstance(profile, MaterialProfile):
        return profile
    key = str(profile).strip().lower().replace("-", "_")
    aliases = {
        "wood": MaterialProfile.MATTE_WOOD_LAMINATE,
        "laminate": MaterialProfile.MATTE_WOOD_LAMINATE,
        "matte_wood": MaterialProfile.MATTE_WOOD_LAMINATE,
        "stone": MaterialProfile.HONED_STONE_PORCELAIN,
        "marble": MaterialProfile.HONED_STONE_PORCELAIN,
        "porcelain": MaterialProfile.HONED_STONE_PORCELAIN,
        "tile": MaterialProfile.HONED_STONE_PORCELAIN,
        "fabric": MaterialProfile.WOVEN_FABRIC_BOUCLE,
        "boucle": MaterialProfile.WOVEN_FABRIC_BOUCLE,
        "linen": MaterialProfile.WOVEN_FABRIC_BOUCLE,
        "metal": MaterialProfile.BRUSHED_METAL_ANODIZED,
        "anodized": MaterialProfile.BRUSHED_METAL_ANODIZED,
        "brushed_metal": MaterialProfile.BRUSHED_METAL_ANODIZED,
        "fluted": MaterialProfile.FLUTED_WOOD_SLATS,
        "slats": MaterialProfile.FLUTED_WOOD_SLATS,
        "ribbed_wood": MaterialProfile.FLUTED_WOOD_SLATS,
        "fluted_wood": MaterialProfile.FLUTED_WOOD_SLATS,
        "glazed": MaterialProfile.GLAZED_CERAMIC_TILE,
        "ceramic": MaterialProfile.GLAZED_CERAMIC_TILE,
        "zellige": MaterialProfile.GLAZED_CERAMIC_TILE,
        "glossy_tile": MaterialProfile.GLAZED_CERAMIC_TILE,
        "plaster": MaterialProfile.LIME_PLASTER_MICROCEMENT,
        "limewash": MaterialProfile.LIME_PLASTER_MICROCEMENT,
        "microcement": MaterialProfile.LIME_PLASTER_MICROCEMENT,
        "roman_clay": MaterialProfile.LIME_PLASTER_MICROCEMENT,
        "lime_plaster": MaterialProfile.LIME_PLASTER_MICROCEMENT,
        "terrazzo": MaterialProfile.TERRAZZO_PEBBLE_AGGREGATE,
        "aggregate": MaterialProfile.TERRAZZO_PEBBLE_AGGREGATE,
        "pebble_wash": MaterialProfile.TERRAZZO_PEBBLE_AGGREGATE,
        "cast_terrazzo": MaterialProfile.TERRAZZO_PEBBLE_AGGREGATE,
    }
    if key in aliases:
        return aliases[key]
    return MaterialProfile(key)


# ---------------------------------------------------------------------------
# Color-Space & Pure-NumPy Fast Signal Processing Primitives
# ---------------------------------------------------------------------------


_LUT_SIZE = 4096
_LUT_X = np.linspace(0.0, 1.0, _LUT_SIZE, dtype=np.float32)
_SRGB_TO_LIN_LUT = np.where(
    _LUT_X <= 0.04045, _LUT_X / 12.92, np.power((_LUT_X + 0.055) / 1.055, 2.4)
).astype(np.float32)
_LIN_TO_SRGB_LUT = np.where(
    _LUT_X <= 0.0031308,
    _LUT_X * 12.92,
    1.055 * np.power(np.maximum(_LUT_X, 1e-8), 1.0 / 2.4) - 0.055,
).astype(np.float32)


def srgb_to_linear(srgb: np.ndarray) -> np.ndarray:
    """Fast LUT-accelerated IEC 61966-2-1 sRGB -> linear float32 transfer."""
    idx = np.clip(srgb, 0.0, 1.0) * (_LUT_SIZE - 1)
    lo = idx.astype(np.int32)
    hi = np.minimum(lo + 1, _LUT_SIZE - 1)
    frac = idx - lo
    return (_SRGB_TO_LIN_LUT[lo] * (1.0 - frac) + _SRGB_TO_LIN_LUT[hi] * frac).astype(np.float32)


def linear_to_srgb(linear: np.ndarray) -> np.ndarray:
    """Fast LUT-accelerated IEC 61966-2-1 linear -> sRGB float32 transfer."""
    idx = np.clip(linear, 0.0, 1.0) * (_LUT_SIZE - 1)
    lo = idx.astype(np.int32)
    hi = np.minimum(lo + 1, _LUT_SIZE - 1)
    frac = idx - lo
    return (_LIN_TO_SRGB_LUT[lo] * (1.0 - frac) + _LIN_TO_SRGB_LUT[hi] * frac).astype(np.float32)


def _luma(rgb: np.ndarray) -> np.ndarray:
    return (0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]).astype(np.float32)


def _gaussian_kernel_1d(sigma: float, radius: int | None = None) -> np.ndarray:
    if sigma <= 0.0:
        return np.array([1.0], dtype=np.float32)
    r = int(radius if radius is not None else max(1, math.ceil(3.0 * sigma)))
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    k /= np.sum(k)
    return k.astype(np.float32)


def _convolve_1d_reflect(arr: np.ndarray, kernel: np.ndarray, axis: int) -> np.ndarray:
    """Vectorized reflect-padded 1D convolution along axis 0 or 1."""
    r = (len(kernel) - 1) // 2
    if r == 0:
        return arr.astype(np.float32, copy=True)
    pad_spec = [(r, r), (0, 0)] if axis == 0 else [(0, 0), (r, r)]
    if arr.ndim == 3:
        pad_spec.append((0, 0))
    padded = np.pad(arr, pad_spec, mode="reflect")
    out = np.zeros_like(arr, dtype=np.float32)
    n = arr.shape[axis]
    if axis == 0:
        for i, w in enumerate(kernel):
            out += float(w) * padded[i : i + n]
    else:
        for i, w in enumerate(kernel):
            out += float(w) * padded[:, i : i + n]
    return out


def _fft_gaussian_2d(
    arr: np.ndarray,
    sigma_y: float,
    sigma_x: float,
    *,
    angle_rad: float = 0.0,
) -> np.ndarray:
    """Exact periodic 2D isotropic or rotated anisotropic Gaussian filter via batched rfft2."""
    h, w = arr.shape[:2]
    fy = np.fft.fftfreq(h).astype(np.float32)[:, None]
    fx = np.fft.rfftfreq(w).astype(np.float32)[None, :]
    if abs(angle_rad) < 1e-6:
        exponent = -2.0 * (np.pi**2) * ((sigma_x**2) * (fx**2) + (sigma_y**2) * (fy**2))
    else:
        c = float(math.cos(angle_rad))
        s = float(math.sin(angle_rad))
        u = fx * c + fy * s
        v = -fx * s + fy * c
        exponent = -2.0 * (np.pi**2) * ((sigma_x**2) * (u**2) + (sigma_y**2) * (v**2))
    filt = np.exp(exponent).astype(np.float32)
    if arr.ndim == 2:
        spec = np.fft.rfft2(arr.astype(np.float32, copy=False))
        return np.fft.irfft2(spec * filt, s=(h, w)).astype(np.float32)
    spec = np.fft.rfft2(arr.astype(np.float32, copy=False), axes=(0, 1))
    return np.fft.irfft2(spec * filt[..., None], s=(h, w), axes=(0, 1)).astype(np.float32)


def _deterministic_periodic_noise(
    h: int,
    w: int,
    seed: int,
    sigma_y: float,
    sigma_x: float,
    angle_rad: float = 0.0,
) -> np.ndarray:
    """Zero-mean unit-std deterministic periodic Gaussian noise field (multires accelerated for large sigma)."""
    rng = np.random.default_rng(seed)
    if min(sigma_y, sigma_x) >= 6.0 and min(h, w) >= 128:
        sh, sw = max(32, h // 4), max(32, w // 4)
        white = rng.standard_normal((sh, sw)).astype(np.float32)
        small = _fft_gaussian_2d(white, sigma_y * 0.25, sigma_x * 0.25, angle_rad=angle_rad)
        field = np.asarray(
            Image.fromarray(small, mode="F").resize((w, h), Image.Resampling.BICUBIC),
            dtype=np.float32,
        )
    else:
        white = rng.standard_normal((h, w)).astype(np.float32)
        field = _fft_gaussian_2d(white, sigma_y, sigma_x, angle_rad=angle_rad)
    std = float(np.std(field))
    if std > 1e-7:
        field = (field - float(np.mean(field))) / std
    return field.astype(np.float32)


def gaussian_blur(arr: np.ndarray, sigma: float, *, periodic: bool = False) -> np.ndarray:
    """Fast pure-NumPy 2D Gaussian blur supporting periodic and reflect boundaries."""
    if sigma <= 0.15:
        return arr.astype(np.float32, copy=True)
    if periodic:
        return _fft_gaussian_2d(arr, sigma, sigma)

    h, w = arr.shape[:2]
    # Multi-resolution reflect pyramid keeps large-sigma blur < 3 ms with zero wrap bleed
    if sigma > 2.6 and min(h, w) >= 64:
        factor = min(max(2, int(round(sigma / 1.8))), min(h, w) // 16)
        if factor >= 2:
            sh = max(8, h // factor)
            sw = max(8, w // factor)
            scale = 0.5 * (sh / float(h) + sw / float(w))
            if arr.ndim == 2:
                small = np.asarray(
                    Image.fromarray(arr.astype(np.float32), mode="F").resize((sw, sh), Image.Resampling.BILINEAR),
                    dtype=np.float32,
                )
                sb = gaussian_blur(small, sigma * scale, periodic=False)
                return np.asarray(
                    Image.fromarray(sb, mode="F").resize((w, h), Image.Resampling.BICUBIC), dtype=np.float32
                )
            # Pack RGB float [0, 1] -> fast channel pyramid
            out = np.empty_like(arr, dtype=np.float32)
            for ch in range(arr.shape[2]):
                out[..., ch] = gaussian_blur(arr[..., ch], sigma, periodic=False)
            return out

    k = _gaussian_kernel_1d(sigma)
    tmp = _convolve_1d_reflect(arr.astype(np.float32, copy=False), k, axis=0)
    return _convolve_1d_reflect(tmp, k, axis=1)


def anisotropic_gaussian_blur(
    arr: np.ndarray,
    sigma_along: float,
    sigma_across: float,
    angle_rad: float,
    *,
    periodic: bool = False,
) -> np.ndarray:
    """Directional 2D Gaussian smoothing oriented along ``angle_rad``."""
    if periodic:
        return _fft_gaussian_2d(arr, sigma_across, sigma_along, angle_rad=angle_rad)
    pad = int(min(max(arr.shape[:2]) // 3, max(4, math.ceil(2.5 * max(sigma_along, sigma_across)))))
    pad_spec = [(pad, pad), (pad, pad)] + ([(0, 0)] if arr.ndim == 3 else [])
    padded = np.pad(arr.astype(np.float32, copy=False), pad_spec, mode="reflect")
    blurred = _fft_gaussian_2d(padded, sigma_across, sigma_along, angle_rad=angle_rad)
    return blurred[pad : pad + arr.shape[0], pad : pad + arr.shape[1]].copy()


def _scharr_gradients(field: np.ndarray, *, periodic: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Rotationally isotropic 3x3 Scharr derivatives (dx right, dy down)."""
    mode = "wrap" if periodic else "reflect"
    p = np.pad(field.astype(np.float32, copy=False), ((1, 1), (1, 1)), mode=mode)
    dx = (
        -3.0 * p[:-2, :-2]
        + 3.0 * p[:-2, 2:]
        - 10.0 * p[1:-1, :-2]
        + 10.0 * p[1:-1, 2:]
        - 3.0 * p[2:, :-2]
        + 3.0 * p[2:, 2:]
    ) * (1.0 / 32.0)
    dy = (
        -3.0 * p[:-2, :-2]
        - 10.0 * p[:-2, 1:-1]
        - 3.0 * p[:-2, 2:]
        + 3.0 * p[2:, :-2]
        + 10.0 * p[2:, 1:-1]
        + 3.0 * p[2:, 2:]
    ) * (1.0 / 32.0)
    return dx.astype(np.float32), dy.astype(np.float32)


def detect_dominant_orientation_rad(luma: np.ndarray, *, periodic: bool = False) -> float:
    """
    Estimate dominant texture grain / brush orientation in radians ``[-pi/2, pi/2]``
    using the 2D gradient structure tensor.

    For horizontal grain/brush stripes, gradients point vertically (``dy`` large),
    so the fiber tangent runs perpendicular to the dominant gradient direction.
    """
    smooth = gaussian_blur(luma, 1.2, periodic=periodic)
    gx, gy = _scharr_gradients(smooth, periodic=periodic)
    jxx = float(np.mean(gx * gx))
    jyy = float(np.mean(gy * gy))
    jxy = float(np.mean(gx * gy))
    coherence = math.hypot(jxx - jyy, 2.0 * jxy) / max(jxx + jyy, 1e-8)
    if coherence < 0.08:
        return 0.0
    grad_angle = 0.5 * math.atan2(2.0 * jxy, jxx - jyy)
    # Fiber direction is orthogonal to dominant gradient normal
    tangent_angle = grad_angle + 0.5 * math.pi
    while tangent_angle > 0.5 * math.pi:
        tangent_angle -= math.pi
    while tangent_angle < -0.5 * math.pi:
        tangent_angle += math.pi
    return float(tangent_angle)


# ---------------------------------------------------------------------------
# Homomorphic Illumination Flattening & Physical Albedo Conservation
# ---------------------------------------------------------------------------


def suppress_specular_flash_glare(
    srgb: np.ndarray,
    *,
    strength: float = 0.85,
    luma_excess_threshold: float = 0.14,
) -> tuple[np.ndarray, dict[str, float]]:
    """
    Remove localized phone-flash or showroom overhead spotlight specular glare
    blobs from flat swatch photographs without washing out real material albedo.

    Physical signature of dielectric specular flash glare:
      1. Linear luminance spikes strongly above the surrounding broad diffuse
         estimate (``luma - broad_luma > luma_excess_threshold``).
      2. Relative color saturation drops (white light adds an achromatic veil
         ``R ≈ G ≈ B`` on top of pigmented wood/stone/tile).

    On clean, glare-free scans the glare mask is identically zero so the image
    passes through untouched.
    """
    img = np.clip(np.asarray(srgb, dtype=np.float32), 0.0, 1.0)
    if strength <= 1e-4:
        return img, {"glare_area_pct": 0.0, "glare_peak_reduction": 0.0}

    lin = srgb_to_linear(img)
    h, w = lin.shape[:2]
    luma = _luma(lin)

    broad_sigma = max(14.0, float(min(h, w)) * 0.20)
    luma_broad = gaussian_blur(luma, broad_sigma, periodic=False)
    lin_broad = gaussian_blur(lin, broad_sigma, periodic=False)

    c_max = np.max(lin, axis=2)
    c_min = np.min(lin, axis=2)
    sat = (c_max - c_min) / np.maximum(c_max, 1e-4)
    sat_broad = gaussian_blur(sat, broad_sigma, periodic=False)

    excess = np.maximum(luma - luma_broad - float(luma_excess_threshold), 0.0)
    sat_drop = np.clip((sat_broad - sat) / np.maximum(sat_broad + 0.04, 0.08), 0.0, 1.0)
    bright_gate = np.clip(excess / 0.22, 0.0, 1.0)
    chroma_or_extreme = np.maximum(sat_drop, np.clip((luma - luma_broad - 0.30) / 0.20, 0.0, 1.0))
    raw_mask = np.clip(bright_gate * chroma_or_extreme, 0.0, 1.0)
    glare_mask = np.clip(gaussian_blur(raw_mask, max(2.0, min(h, w) * 0.015), periodic=False), 0.0, 1.0)

    glare_area_pct = float(np.mean(glare_mask > 0.08) * 100.0)
    if glare_area_pct < 0.05:
        return img, {"glare_area_pct": 0.0, "glare_peak_reduction": 0.0}

    hf = lin - gaussian_blur(lin, max(2.5, min(h, w) * 0.012), periodic=False)
    ref_luma = float(np.percentile(luma, 55))
    target_luma = np.minimum(luma_broad, max(ref_luma * 1.15, 0.08))
    broad_scale = target_luma / np.maximum(luma_broad, 1e-4)
    reconstructed = np.clip(lin_broad * broad_scale[..., None] + hf, 0.0, 1.0)

    blend = (float(strength) * glare_mask)[..., None]
    out_lin = np.clip(lin * (1.0 - blend) + reconstructed * blend, 0.0, 1.0).astype(np.float32)
    peak_before = float(np.percentile(luma[glare_mask > 0.15], 95)) if np.any(glare_mask > 0.15) else 0.0
    peak_after = float(np.percentile(_luma(out_lin)[glare_mask > 0.15], 95)) if np.any(glare_mask > 0.15) else 0.0
    return linear_to_srgb(out_lin), {
        "glare_area_pct": round(glare_area_pct, 2),
        "glare_peak_reduction": round(max(0.0, peak_before - peak_after), 4),
    }


def homomorphic_flatten_lighting(
    srgb: np.ndarray,
    *,
    sigma_frac: float = 0.26,
    strength: float = 0.85,
) -> np.ndarray:
    """
    Remove ONLY ultra-low-frequency camera vignetting and oblique phone-flash
    lighting gradients in log-luminance space while 100% preserving macro wood
    cathedral grain, marble veining contrast, and chromaticity.
    """
    lin = srgb_to_linear(srgb)
    h, w = lin.shape[:2]
    luma_lin = np.maximum(_luma(lin), 1e-4)
    log_l = np.log(luma_lin).astype(np.float32)
    sigma = max(12.0, float(max(h, w)) * float(sigma_frac))
    illum_low = gaussian_blur(log_l, sigma, periodic=False)
    ref_mean = float(np.mean(illum_low))
    gain = np.exp(float(strength) * (ref_mean - illum_low)).astype(np.float32)
    gain = np.clip(gain, 0.65, 1.55)
    corrected_lin = np.clip(lin * gain[..., None], 0.0, 1.0)
    return linear_to_srgb(corrected_lin)


def _fast_percentile(arr: np.ndarray, q: float) -> float:
    """Exact percentile using O(N) np.partition instead of full O(N log N) sort."""
    flat = np.ravel(arr)
    n = flat.size
    if n == 0:
        return 0.0
    k = int(min(n - 1, max(0, round((q / 100.0) * (n - 1)))))
    return float(np.partition(flat, k)[k])


def calibrate_physical_albedo(
    srgb: np.ndarray,
    *,
    max_mean: float = 0.74,
    max_p99: float = 0.80,
    hard_cap: float = 0.82,
    min_floor: float = 0.025,
) -> np.ndarray:
    """
    Enforce architectural physical reflectance energy conservation (``mean <= 0.76``,
    ``p99 <= 0.82``) via chroma-preserving smooth highlight shoulder compression
    and shadow-floor protection (preventing dead-black crush).
    """
    img = np.clip(srgb.astype(np.float32, copy=True), 0.0, 1.0)

    # 1. Gentle chroma-preserving luminance scale if global swatch is overexposed
    cur_mean = float(np.mean(img))
    if cur_mean > max_mean:
        scale = max_mean / max(cur_mean, 1e-6)
        img = img * scale

    # 2. Smooth rational soft-shoulder on peak values above knee so p99 <= max_p99
    # without flat-clipping delicate highlight grain.
    p99 = _fast_percentile(img, 99.0)
    if p99 > max_p99:
        v = np.max(img, axis=2)
        knee = max_p99 * 0.82
        over = np.maximum(v - knee, 0.0)
        headroom = max(hard_cap - knee, 1e-4)
        v_compressed = np.where(
            v > knee,
            knee + headroom * (over / (over + headroom)),
            v,
        )
        ratio = np.where(v > 1e-6, v_compressed / np.maximum(v, 1e-6), 1.0)
        img = img * ratio[..., None]

    # 3. Guarantee strict safety margins under G18 thresholds even for extreme synthetic inputs
    p99_after = _fast_percentile(img, 99.0)
    if p99_after > max_p99:
        img = img * (max_p99 / p99_after)
    mean_after = float(np.mean(img))
    if mean_after > max_mean:
        img = img * (max_mean / mean_after)

    # 4. Prevent dead-black shadow collapse on non-empty dark swatches
    if float(np.max(img)) > 0.03:
        img = np.maximum(img, min_floor * np.clip(img / 0.06, 0.25, 1.0))

    return np.clip(img, 0.0, hard_cap).astype(np.float32)


# ---------------------------------------------------------------------------
# Clean-Room Two-Band Minimum-Error Seam Quilting (Seamless Tile Synthesis)
# ---------------------------------------------------------------------------


def _min_error_vertical_path(err: np.ndarray) -> np.ndarray:
    """Fast multi-scale DP minimum-cost connected vertical path through ``err (H, B)``."""
    h, b = err.shape
    # Downsample tall error strips by 2x for 4x faster DP, then linearly interpolate path
    if h >= 192 and b >= 16:
        sh = h // 2
        sb = b // 2
        e_small = err[: sh * 2, : sb * 2].reshape(sh, 2, sb, 2).mean(axis=(1, 3))
        p_small = _min_error_vertical_path(e_small)
        ys_hi = np.linspace(0.0, float(sh - 1), h, dtype=np.float32)
        ys_lo = np.arange(sh, dtype=np.float32)
        path_f = np.interp(ys_hi, ys_lo, p_small.astype(np.float32) * 2.0 + 0.5)
        return np.clip(np.rint(path_f), 0, b - 1).astype(np.int32)

    cost = np.empty((h, b), dtype=np.float32)
    back = np.zeros((h, b), dtype=np.int16)
    cost[0] = err[0]
    arange_b = np.arange(b)
    for y in range(1, h):
        prev = cost[y - 1]
        left = np.empty(b, dtype=np.float32)
        left[0] = np.inf
        left[1:] = prev[:-1]
        right = np.empty(b, dtype=np.float32)
        right[-1] = np.inf
        right[:-1] = prev[1:]
        stacked = np.stack([left, prev, right], axis=0)
        choice = np.argmin(stacked, axis=0)
        cost[y] = err[y] + stacked[choice, arange_b]
        back[y] = (choice - 1).astype(np.int16)
    path = np.empty(h, dtype=np.int32)
    path[-1] = int(np.argmin(cost[-1]))
    for y in range(h - 2, -1, -1):
        path[y] = int(np.clip(path[y + 1] + int(back[y + 1, path[y + 1]]), 0, b - 1))
    return path


def _blur_x_periodic_y_reflect(arr: np.ndarray, sigma: float) -> np.ndarray:
    """Fast separable Gaussian blur: periodic (wrap) along X, reflect along Y."""
    if sigma <= 0.15:
        return arr.astype(np.float32, copy=True)
    h, w = arr.shape[:2]
    if sigma > 2.6 and min(h, w) >= 64:
        factor = min(max(2, int(round(sigma / 1.8))), min(h, w) // 16)
        sh, sw = max(8, h // factor), max(8, w // factor)
        if arr.ndim == 2:
            small = np.asarray(
                Image.fromarray(arr.astype(np.float32), mode="F").resize((sw, sh), Image.Resampling.BILINEAR),
                dtype=np.float32,
            )
            sb = _blur_x_periodic_y_reflect(small, sigma * 0.5 * (sh / h + sw / w))
            return np.asarray(
                Image.fromarray(sb, mode="F").resize((w, h), Image.Resampling.BICUBIC), dtype=np.float32
            )
        out = np.empty_like(arr, dtype=np.float32)
        for ch in range(arr.shape[2]):
            out[..., ch] = _blur_x_periodic_y_reflect(arr[..., ch], sigma)
        return out

    k = _gaussian_kernel_1d(sigma)
    tmp = _convolve_1d_reflect(arr.astype(np.float32, copy=False), k, axis=0)
    r = (len(k) - 1) // 2
    if r == 0:
        return tmp
    pad_spec = [(0, 0), (r, r)] + ([(0, 0)] if tmp.ndim == 3 else [])
    padded = np.pad(tmp, pad_spec, mode="wrap")
    out = np.zeros_like(tmp, dtype=np.float32)
    for i, wt in enumerate(k):
        out += float(wt) * padded[:, i : i + w]
    return out


def _blend_two_band(
    base: np.ndarray,
    patch: np.ndarray,
    mask: np.ndarray,
    *,
    periodic_x: bool = False,
    low_sigma: float = 9.0,
    high_sigma: float = 2.2,
) -> np.ndarray:
    """
    Two-band Laplacian seam blend: low frequencies transition smoothly across a
    broad feather while high-frequency grain switches tightly along the minimum-
    error path to prevent double-exposure ghosting.
    """
    blur_fn = (
        (lambda a, s: _blur_x_periodic_y_reflect(a, s))
        if periodic_x
        else (lambda a, s: gaussian_blur(a, s, periodic=False))
    )
    base_lo = blur_fn(base, low_sigma)
    patch_lo = blur_fn(patch, low_sigma)
    w_lo = np.clip(blur_fn(mask, low_sigma), 0.0, 1.0)[..., None]
    w_hi = np.clip(blur_fn(mask, high_sigma), 0.0, 1.0)[..., None]

    base_hi = base - base_lo
    patch_hi = patch - patch_lo
    blended = (base_lo * (1.0 - w_lo) + patch_lo * w_lo) + (base_hi * (1.0 - w_hi) + patch_hi * w_hi)
    return np.clip(blended, 0.0, 1.0).astype(np.float32)


def _best_quiet_split_index(img: np.ndarray, axis: int) -> int:
    """Pick the lowest-gradient split offset near center so outer borders avoid sharp transitions."""
    n = img.shape[axis]
    center = n // 2
    span = min(16, max(2, n // 16))
    best_idx = center
    best_cost = float("inf")
    for idx in range(center - span, center + span + 1):
        if axis == 1:
            c = float(np.mean(np.abs(img[:, idx] - img[:, idx - 1])))
        else:
            c = float(np.mean(np.abs(img[idx] - img[idx - 1])))
        if c < best_cost:
            best_cost = c
            best_idx = idx
    return best_idx


def make_tileable_swatch(srgb: np.ndarray) -> np.ndarray:
    """
    Clean-room two-axis offset + minimum-error seam quilting synthesis.

    1. Rolls along X by the quietest offset near ``W//2`` (making left/right
       outer borders adjacent low-gradient source pixels) and heals the interior
       vertical seam along two minimum-error DP paths with two-band blending.
    2. Rolls the X-periodic result along Y by the quietest offset near ``H//2``
       and heals the interior horizontal seam with periodic-X two-band blending.
    """
    img = np.clip(srgb.astype(np.float32, copy=False), 0.0, 1.0)
    h, w = img.shape[:2]
    if h < 16 or w < 16:
        return img.copy()

    # ---- Stage A: Make X periodic ----
    split_x = _best_quiet_split_index(img, axis=1)
    shift_x = w - split_x
    roll_x = np.roll(img, shift_x, axis=1)
    err_x = np.sum((img - roll_x) ** 2, axis=2)
    half_band_x = max(6, min(w // 6, int(round(w * 0.18))))
    inner_x = max(2, half_band_x // 3)
    cx = shift_x  # exact position of the rolled vertical seam in roll_x
    x_l0, x_l1 = max(2, cx - half_band_x), max(4, cx - inner_x)
    x_r0, x_r1 = min(w - 4, cx + inner_x), min(w - 2, cx + half_band_x)

    path_left = x_l0 + _min_error_vertical_path(err_x[:, x_l0:x_l1])
    path_right = x_r0 + _min_error_vertical_path(err_x[:, x_r0:x_r1])
    xs = np.arange(w, dtype=np.int32)[None, :]
    mask_x = ((xs >= path_left[:, None]) & (xs <= path_right[:, None])).astype(np.float32)
    guard_x = max(2, int(round(w * 0.08)))
    mask_x[:, :guard_x] = 0.0
    mask_x[:, -guard_x:] = 0.0
    x_tiled = _blend_two_band(
        roll_x,
        img,
        mask_x,
        periodic_x=False,
        low_sigma=max(3.0, min(11.0, w * 0.022)),
        high_sigma=max(1.2, min(3.0, w * 0.005)),
    )

    # ---- Stage B: Make Y periodic on the X-periodic image ----
    split_y = _best_quiet_split_index(x_tiled, axis=0)
    shift_y = h - split_y
    roll_y = np.roll(x_tiled, shift_y, axis=0)
    err_y = np.sum((x_tiled - roll_y) ** 2, axis=2)
    half_band_y = max(6, min(h // 6, int(round(h * 0.18))))
    inner_y = max(2, half_band_y // 3)
    cy = shift_y  # exact position of the rolled horizontal seam in roll_y
    y_t0, y_t1 = max(2, cy - half_band_y), max(4, cy - inner_y)
    y_b0, y_b1 = min(h - 4, cy + inner_y), min(h - 2, cy + half_band_y)

    path_top = y_t0 + _min_error_vertical_path(err_y[y_t0:y_t1, :].T)
    path_bot = y_b0 + _min_error_vertical_path(err_y[y_b0:y_b1, :].T)
    ys = np.arange(h, dtype=np.int32)[:, None]
    mask_y = ((ys >= path_top[None, :]) & (ys <= path_bot[None, :])).astype(np.float32)
    guard_y = max(2, int(round(h * 0.08)))
    mask_y[:guard_y, :] = 0.0
    mask_y[-guard_y:, :] = 0.0
    xy_tiled = _blend_two_band(
        roll_y,
        x_tiled,
        mask_y,
        periodic_x=True,
        low_sigma=max(3.0, min(11.0, h * 0.022)),
        high_sigma=max(1.2, min(3.0, h * 0.005)),
    )
    return xy_tiled


# ---------------------------------------------------------------------------
# Deterministic Micro-Imperfection Fields & Normal Conversion
# ---------------------------------------------------------------------------


def _robust_normalize(field: np.ndarray, *, clip_sigma: float = 3.0) -> np.ndarray:
    """Normalize zero-centered signal into ``[-1, 1]`` using robust MAD/std."""
    med = float(np.median(field))
    centered = field - med
    scale = float(np.std(centered))
    if scale < 1e-6:
        return np.zeros_like(field, dtype=np.float32)
    return np.clip(centered / (clip_sigma * scale), -1.0, 1.0).astype(np.float32)


def _height_to_normal_gl(
    height_01: np.ndarray,
    strength: float,
    *,
    periodic: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Convert scalar height field ``[0, 1]`` to exact unit-length OpenGL tangent
    normals (``+X`` right, ``+Y`` up, ``+Z`` out).

    Returns ``(normal_xyz [-1, 1], normal_gl [0, 1])``.
    """
    dx, dy = _scharr_gradients(height_01, periodic=periodic)
    nx = -dx * float(strength)
    ny = dy * float(strength)
    nz = np.ones_like(nx, dtype=np.float32)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    n_xyz = np.stack([nx * inv_len, ny * inv_len, nz * inv_len], axis=2).astype(np.float32)
    n_gl = np.clip(n_xyz * 0.5 + 0.5, 0.0, 1.0).astype(np.float32)
    return n_xyz, n_gl


# ---------------------------------------------------------------------------
# Profile-Specific Physics Solvers
# ---------------------------------------------------------------------------


def _synthesize_matte_wood_laminate(
    albedo: np.ndarray,
    spec: ProfilePhysicsSpec,
    *,
    periodic: bool,
    angle_rad: float,
    normal_strength: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Matte wood laminate / veneer physics:
    - Macro cathedral grain & dark knots stay purely in Albedo (zero craters).
    - Bandpass pore filter isolates fine wood vessels (1–6 px) aligned with the
      detected grain orientation to drive Normal, open-pore Roughness lift, and
      vessel Cavity AO.
    """
    h, w = albedo.shape[:2]
    luma = _luma(albedo)

    # Fine & medium open-pore bandpass (completely cancels macro dark knots!)
    blur_fine = gaussian_blur(luma, 0.65, periodic=periodic)
    blur_pore = gaussian_blur(luma, 3.2, periodic=periodic)
    blur_med = gaussian_blur(luma, 6.0, periodic=periodic)
    pore_band = blur_fine - blur_pore
    fiber_band = blur_pore - blur_med

    # Directional smoothing along grain axis gives elongated wood vessels
    pore_oriented = anisotropic_gaussian_blur(pore_band, 2.8, 0.65, angle_rad, periodic=periodic)
    pore_norm = _robust_normalize(0.75 * pore_oriented + 0.25 * fiber_band, clip_sigma=2.8)

    # Recessed pore valley indicator in [0, 1] (only negative excursions = real vessels)
    pore_valley = np.clip(-pore_norm, 0.0, 1.0)
    ridge_smooth = np.clip(pore_norm, 0.0, 1.0)

    height = np.clip(0.55 + 0.24 * pore_norm, 0.0, 1.0).astype(np.float32)
    normal_xyz, normal_gl = _height_to_normal_gl(height, normal_strength, periodic=periodic)

    # Open-pore roughness: pores rougher (+0.24), smooth earlywood slightly satin (-0.06),
    # plus subtle micro-wipe variation so laminate is never a flat constant scalar.
    wipe_var = _deterministic_periodic_noise(h, w, seed=101, sigma_y=18.0, sigma_x=18.0) * 0.025
    roughness = (
        spec.roughness_base
        + 0.24 * np.power(pore_valley, 0.85)
        - 0.06 * ridge_smooth
        + wipe_var
    )
    roughness = np.clip(roughness, spec.roughness_range[0], spec.roughness_range[1]).astype(np.float32)

    ao = np.clip(1.0 - spec.ao_strength * np.power(pore_valley, 0.9), 0.55, 1.0).astype(np.float32)
    metallic = np.zeros((h, w), dtype=np.float32)
    return normal_xyz, normal_gl, roughness, metallic, ao, height


def _synthesize_honed_stone_porcelain(
    albedo: np.ndarray,
    spec: ProfilePhysicsSpec,
    *,
    periodic: bool,
    normal_strength: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Honed sintered stone / marble / porcelain physics:
    - Explicit Vein-Depth Suppression prevents dark mineral veins from becoming
      fake deep canyons in height/normal maps (macro flatness >= 92%).
    - Injects dual-scale micro-crystalline grain & subtle wipe/honing roughness
      variation strictly within ``[0.18, 0.42]``.
    """
    h, w = albedo.shape[:2]
    luma = _luma(albedo)

    # Identify bold dark veins & vein-edge gradients so we suppress their depth
    luma_macro = gaussian_blur(luma, 3.0, periodic=periodic)
    luma_broad = gaussian_blur(luma, 14.0, periodic=periodic)
    gx_m, gy_m = _scharr_gradients(luma_macro, periodic=periodic)
    vein_grad = np.sqrt(gx_m * gx_m + gy_m * gy_m)
    dark_vein = np.clip(luma_broad - luma, 0.0, 1.0)

    # Explicit suppression weight approaches 0 right on dark veins & high-contrast edges
    vein_suppress = 1.0 / (1.0 + (26.0 * vein_grad) ** 2 + (18.0 * dark_vein) ** 2)

    # Ultra-high-frequency mineral crystal texture (suppressed on veins)
    micro_source = (luma - gaussian_blur(luma, 1.15, periodic=periodic)) * vein_suppress
    micro_norm = _robust_normalize(micro_source, clip_sigma=3.2)

    # Dual-scale physical honed crystal microstructure (strictly flat macro plane)
    crystal_fine = _deterministic_periodic_noise(h, w, seed=202, sigma_y=0.9, sigma_x=0.9)
    crystal_med = _deterministic_periodic_noise(h, w, seed=203, sigma_y=4.5, sigma_x=4.5)
    # Keep height excursion tightly bounded around 0.50 so slab stays planar (>=95% flat)
    height_delta = 0.032 * micro_norm + 0.016 * np.clip(crystal_fine / 3.0, -1.0, 1.0) + 0.008 * np.clip(
        crystal_med / 3.0, -1.0, 1.0
    )
    height = np.clip(0.50 + height_delta, 0.38, 0.62).astype(np.float32)
    normal_xyz, normal_gl = _height_to_normal_gl(height, normal_strength, periodic=periodic)

    # Honed porcelain roughness in [0.18, 0.42]: dual-scale crystal + subtle wipe marks
    # + tiny mineral calcite gloss difference along veins (physical, zero pit!)
    wipe_broad = _deterministic_periodic_noise(h, w, seed=204, sigma_y=22.0, sigma_x=14.0, angle_rad=0.4) * 0.032
    roughness = (
        spec.roughness_base
        + 0.038 * np.clip(crystal_fine / 2.5, -1.0, 1.0)
        + 0.025 * np.clip(crystal_med / 2.5, -1.0, 1.0)
        + wipe_broad
        + 0.030 * np.clip(dark_vein * 3.0, 0.0, 1.0)
        - 0.020 * micro_norm
    )
    roughness = np.clip(roughness, spec.roughness_range[0], spec.roughness_range[1]).astype(np.float32)

    # Clean mineral AO (no black halos along dark veins!)
    micro_pit = np.clip(-micro_norm, 0.0, 1.0)
    ao = np.clip(1.0 - spec.ao_strength * micro_pit, 0.92, 1.0).astype(np.float32)
    metallic = np.zeros((h, w), dtype=np.float32)
    return normal_xyz, normal_gl, roughness, metallic, ao, height


def _synthesize_woven_fabric_boucle(
    albedo: np.ndarray,
    spec: ProfilePhysicsSpec,
    *,
    periodic: bool,
    normal_strength: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Woven linen / boucle upholstery physics:
    - Multi-scale yarn + weave crossover height extraction.
    - Strong isotropic inter-yarn Cavity AO.
    - Ultra-matte microfiber roughness strictly within ``[0.85, 0.98]`` (G11).
    """
    h, w = albedo.shape[:2]
    luma = _luma(albedo)

    # Multi-scale yarn threads (fine) + boucle / warp-weft crossover tufts (medium)
    b0 = gaussian_blur(luma, 0.5, periodic=periodic)
    b1 = gaussian_blur(luma, 2.1, periodic=periodic)
    b2 = gaussian_blur(luma, 6.8, periodic=periodic)
    yarn_fine = _robust_normalize(b0 - b1, clip_sigma=2.4)
    weave_med = _robust_normalize(b1 - b2, clip_sigma=2.4)

    weave_signal = np.clip(0.58 * yarn_fine + 0.42 * weave_med, -1.0, 1.0)
    height = np.clip(0.50 + 0.42 * weave_signal, 0.04, 0.96).astype(np.float32)
    normal_xyz, normal_gl = _height_to_normal_gl(height, normal_strength, periodic=periodic)

    # Deep inter-yarn crevices produce strong tactile Cavity AO
    crevice_fine = np.clip(-yarn_fine, 0.0, 1.0)
    crevice_med = np.clip(-weave_med, 0.0, 1.0)
    crevice = np.clip(0.60 * crevice_fine + 0.55 * crevice_med, 0.0, 1.0)
    # Soft local occlusion halo around weave valleys
    crevice_ao = 0.65 * crevice + 0.35 * gaussian_blur(crevice, 1.8, periodic=periodic)
    ao = np.clip(1.0 - spec.ao_strength * crevice_ao, 0.38, 1.0).astype(np.float32)

    # Ultra-matte roughness strictly in [0.85, 0.98] (G11 compliant)
    fiber_fuzz = _deterministic_periodic_noise(h, w, seed=303, sigma_y=3.0, sigma_x=3.0) * 0.014
    roughness = spec.roughness_base + 0.065 * crevice - 0.045 * np.clip(weave_signal, 0.0, 1.0) + fiber_fuzz
    roughness = np.clip(roughness, spec.roughness_range[0], spec.roughness_range[1]).astype(np.float32)

    metallic = np.zeros((h, w), dtype=np.float32)
    return normal_xyz, normal_gl, roughness, metallic, ao, height


def _synthesize_brushed_metal_anodized(
    albedo: np.ndarray,
    spec: ProfilePhysicsSpec,
    *,
    periodic: bool,
    angle_rad: float,
    normal_strength: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Brushed champagne bronze / slim anodized aluminum physics:
    - Directional anisotropic brushed micro-striae along detected brush axis.
    - High metallic conductance (``0.88–0.99``) with subtle micro-scratch attenuation.
    - Fine directional scratch + handling smudge roughness modulation.
    """
    h, w = albedo.shape[:2]
    luma = _luma(albedo)

    # Extract high-frequency cross-grain brush variation smoothed along brush axis
    fine_hp = luma - gaussian_blur(luma, 3.0, periodic=periodic)
    source_brush = anisotropic_gaussian_blur(fine_hp, 11.0, 0.70, angle_rad, periodic=periodic)
    source_norm = _robust_normalize(source_brush, clip_sigma=2.6)

    # Blend with deterministic anisotropic hairline brush striae so clean anodized plates
    # still carry realistic physical directional micro-scratches.
    synth_fine = _deterministic_periodic_noise(h, w, seed=404, sigma_y=0.65, sigma_x=14.0, angle_rad=angle_rad)
    synth_hair = _deterministic_periodic_noise(h, w, seed=405, sigma_y=1.4, sigma_x=28.0, angle_rad=angle_rad)
    brush_signal = np.clip(
        0.55 * source_norm + 0.30 * np.clip(synth_fine / 2.6, -1.0, 1.0) + 0.15 * np.clip(synth_hair / 2.6, -1.0, 1.0),
        -1.0,
        1.0,
    )

    height = np.clip(0.50 + 0.18 * brush_signal, 0.25, 0.75).astype(np.float32)
    normal_xyz, normal_gl = _height_to_normal_gl(height, normal_strength, periodic=periodic)

    groove = np.clip(-brush_signal, 0.0, 1.0)
    smudge = _deterministic_periodic_noise(h, w, seed=406, sigma_y=20.0, sigma_x=20.0) * 0.014
    roughness = spec.roughness_base + 0.095 * groove - 0.035 * np.clip(brush_signal, 0.0, 1.0) + smudge
    roughness = np.clip(roughness, spec.roughness_range[0], spec.roughness_range[1]).astype(np.float32)

    # High metallic conductance with faint oxide/scratch attenuation in deep micro-grooves
    metallic = np.clip(spec.metallic_base - 0.06 * groove + 0.02 * np.clip(brush_signal, 0.0, 1.0), 0.86, 0.99).astype(
        np.float32
    )
    ao = np.clip(1.0 - spec.ao_strength * groove, 0.82, 1.0).astype(np.float32)
    return normal_xyz, normal_gl, roughness, metallic, ao, height


def _synthesize_fluted_wood_slats(
    albedo: np.ndarray,
    spec: ProfilePhysicsSpec,
    *,
    periodic: bool,
    angle_rad: float,
    normal_strength: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Fluted / ribbed architectural timber panel physics:
    - Unlike flat wood laminate, preserves true macro periodic cross-axis flute
      elevation (convex slat crests + recessed shadow troughs) into ``height``
      and ``normal_gl``.
    - Layers fine open-pore grain along the detected slat axis without carving
      dark wood knots into false craters.
    - Carves deep inter-flute valley ``ao`` and lifts roughness inside recessed
      troughs while keeping slat crests satin-smooth.
    """
    h, w = albedo.shape[:2]
    luma = _luma(albedo)

    slat_profile = anisotropic_gaussian_blur(luma, 10.0, 1.2, angle_rad, periodic=periodic)
    macro_base = gaussian_blur(slat_profile, max(10.0, min(h, w) * 0.08), periodic=periodic)
    flute_band = _robust_normalize(slat_profile - macro_base, clip_sigma=2.4)

    fine_hp = luma - gaussian_blur(luma, 2.2, periodic=periodic)
    pores = _robust_normalize(
        anisotropic_gaussian_blur(fine_hp, 4.5, 0.65, angle_rad, periodic=periodic),
        clip_sigma=2.8,
    )
    height = np.clip(0.50 + 0.36 * flute_band + 0.08 * pores, 0.04, 0.96).astype(np.float32)
    normal_xyz, normal_gl = _height_to_normal_gl(height, normal_strength, periodic=periodic)

    trough = np.clip(-flute_band, 0.0, 1.0)
    pore_pit = np.clip(-pores, 0.0, 1.0)
    trough_ao = 0.72 * trough + 0.28 * gaussian_blur(trough, 2.2, periodic=periodic)
    ao = np.clip(1.0 - spec.ao_strength * (0.82 * trough_ao + 0.18 * pore_pit), 0.26, 1.0).astype(np.float32)

    smudge = _deterministic_periodic_noise(h, w, seed=505, sigma_y=18.0, sigma_x=18.0) * 0.018
    roughness = spec.roughness_base + 0.24 * trough + 0.10 * pore_pit - 0.07 * np.clip(flute_band, 0.0, 1.0) + smudge
    roughness = np.clip(roughness, spec.roughness_range[0], spec.roughness_range[1]).astype(np.float32)

    metallic = np.zeros((h, w), dtype=np.float32)
    return normal_xyz, normal_gl, roughness, metallic, ao, height


def _synthesize_glazed_ceramic_tile(
    albedo: np.ndarray,
    spec: ProfilePhysicsSpec,
    *,
    periodic: bool,
    normal_strength: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Glossy glazed ceramic / handmade zellige tile physics:
    - Isolates recessed matte grout joints (sharp narrow low-luminance/low-chroma
      grid lines) from glossy glazed tile faces.
    - Tile faces stay ultra-smooth glossy (``roughness 0.06–0.20``) with gentle
      kiln-fired glaze undulation; grout joints step down sharply in height,
      carry deep cavity AO, and jump to matte mortar roughness (``0.76–0.90``).
    """
    h, w = albedo.shape[:2]
    luma = _luma(albedo)

    local_ref = gaussian_blur(luma, max(5.0, min(h, w) * 0.025), periodic=periodic)
    dark_dip = np.clip((local_ref - luma) / np.maximum(local_ref + 0.05, 0.12), 0.0, 1.0)
    grout_raw = np.clip((dark_dip - 0.16) / 0.28, 0.0, 1.0)
    grout_mask = np.clip(gaussian_blur(grout_raw, 1.6, periodic=periodic), 0.0, 1.0)

    glaze_wave = _deterministic_periodic_noise(h, w, seed=606, sigma_y=12.0, sigma_x=12.0) * 0.028
    micro_glaze = _deterministic_periodic_noise(h, w, seed=607, sigma_y=2.2, sigma_x=2.2) * 0.008

    face_height = 0.64 + glaze_wave + micro_glaze
    height = np.clip(face_height * (1.0 - grout_mask) + 0.28 * grout_mask, 0.12, 0.90).astype(np.float32)
    normal_xyz, normal_gl = _height_to_normal_gl(height, normal_strength, periodic=periodic)

    face_rough = spec.roughness_base + 0.035 * np.abs(glaze_wave / 0.032) + micro_glaze * 1.5
    grout_rough = 0.84 + _deterministic_periodic_noise(h, w, seed=608, sigma_y=1.4, sigma_x=1.4) * 0.04
    roughness = face_rough * (1.0 - grout_mask) + grout_rough * grout_mask
    roughness = np.clip(roughness, spec.roughness_range[0], spec.roughness_range[1]).astype(np.float32)

    grout_ao = 0.65 * grout_mask + 0.35 * gaussian_blur(grout_mask, 2.0, periodic=periodic)
    ao = np.clip(1.0 - spec.ao_strength * grout_ao, 0.45, 1.0).astype(np.float32)

    metallic = np.zeros((h, w), dtype=np.float32)
    return normal_xyz, normal_gl, roughness, metallic, ao, height


def _synthesize_lime_plaster_microcement(
    albedo: np.ndarray,
    spec: ProfilePhysicsSpec,
    *,
    periodic: bool,
    normal_strength: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Limewash plaster / Roman clay / architectural microcement:
      * Preserves two-scale tonal cloudiness in albedo without turning clouds into holes
      * Synthesizes gentle hand-trowel lap ridges and fine mineral chalk micro-texture
      * Enforces matte mineral roughness (0.70–0.94) with slight burnish on trowel passes.
    """
    h, w = albedo.shape[:2]
    luma = _luma(albedo)

    trowel_broad = _deterministic_periodic_noise(h, w, seed=701, sigma_y=18.0, sigma_x=28.0) * 0.028
    mineral_fine = _deterministic_periodic_noise(h, w, seed=702, sigma_y=1.6, sigma_x=1.6) * 0.011
    local_smooth = gaussian_blur(luma, max(4.0, min(h, w) * 0.02), periodic=periodic)
    subtle_lap = np.clip(luma - local_smooth, -0.07, 0.07) * 0.22

    height = np.clip(0.50 + trowel_broad + mineral_fine + subtle_lap, 0.30, 0.72).astype(np.float32)
    normal_xyz, normal_gl = _height_to_normal_gl(height, normal_strength, periodic=periodic)

    trowel_burnish = np.clip(trowel_broad / 0.032, -1.0, 1.0)
    chalk_grain = np.clip(mineral_fine / 0.014, -1.0, 1.0)
    roughness = (
        spec.roughness_base
        - 0.055 * trowel_burnish
        + 0.032 * chalk_grain
        - 0.045 * np.clip(luma - float(np.median(luma)), -0.25, 0.25)
    )
    roughness = np.clip(roughness, spec.roughness_range[0], spec.roughness_range[1]).astype(np.float32)

    ao = np.clip(1.0 - spec.ao_strength * np.clip(-trowel_burnish, 0.0, 1.0), 0.80, 1.0).astype(np.float32)
    metallic = np.zeros((h, w), dtype=np.float32)
    return normal_xyz, normal_gl, roughness, metallic, ao, height


def _synthesize_terrazzo_pebble_aggregate(
    albedo: np.ndarray,
    spec: ProfilePhysicsSpec,
    *,
    periodic: bool,
    normal_strength: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Honed cast terrazzo / mineral aggregate slab:
      * Explicit Chip-Depth Suppression keeps contrasting dark & bright stone chips
        co-planar with the cement binder (flatness >= 85%, zero fake craters)
      * Dual-phase roughness separates semi-polished aggregate chips (0.22–0.34)
        from matte mineral cement matrix (0.58–0.74).
    """
    h, w = albedo.shape[:2]
    luma = _luma(albedo)

    local_mat = gaussian_blur(luma, max(12.0, min(h, w) * 0.06), periodic=periodic)
    chroma = np.max(albedo, axis=2) - np.min(albedo, axis=2)
    dev = np.abs(luma - local_mat) + 0.45 * np.clip(chroma - float(np.median(chroma)), 0.0, 1.0)
    dev_p68 = max(0.035, _fast_percentile(dev, 68.0))
    chip_raw = np.clip((dev - 0.65 * dev_p68) / max(0.55 * dev_p68, 0.03), 0.0, 1.0)
    chip_mask = np.clip(gaussian_blur(chip_raw, 1.1, periodic=periodic), 0.0, 1.0)

    micro_bind = _deterministic_periodic_noise(h, w, seed=711, sigma_y=1.5, sigma_x=1.5) * 0.014
    micro_chip = _deterministic_periodic_noise(h, w, seed=712, sigma_y=2.5, sigma_x=2.5) * 0.005

    # Honed co-planar chips sit barely proud of cement binder (+0.020) without deep pits
    height = np.clip(
        0.50 + 0.020 * chip_mask + micro_chip * chip_mask + micro_bind * (1.0 - chip_mask),
        0.35,
        0.68,
    ).astype(np.float32)
    normal_xyz, normal_gl = _height_to_normal_gl(height, normal_strength, periodic=periodic)

    chip_rough = 0.24 + 0.04 * np.abs(micro_chip / 0.006)
    binder_rough = 0.64 + 0.045 * np.clip(micro_bind / 0.016, -1.0, 1.0)
    roughness = binder_rough * (1.0 - chip_mask) + chip_rough * chip_mask
    roughness = np.clip(roughness, spec.roughness_range[0], spec.roughness_range[1]).astype(np.float32)

    seam = np.clip(4.0 * chip_mask * (1.0 - chip_mask), 0.0, 1.0)
    ao = np.clip(1.0 - spec.ao_strength * seam, 0.74, 1.0).astype(np.float32)
    metallic = np.zeros((h, w), dtype=np.float32)
    return normal_xyz, normal_gl, roughness, metallic, ao, height


# ---------------------------------------------------------------------------
# Quantitative Self-Audit Metrics (Used by G18 & Telemetry)
# ---------------------------------------------------------------------------


def compute_swatch_pbr_metrics(
    albedo: np.ndarray,
    normal_xyz: np.ndarray,
    roughness: np.ndarray,
    metallic: np.ndarray,
    ao: np.ndarray,
    height: np.ndarray,
) -> dict[str, Any]:
    """Compute deterministic physical telemetry for a generated PBR texture set."""
    alb = np.asarray(albedo, dtype=np.float32)
    nxyz = np.asarray(normal_xyz, dtype=np.float32)
    rgh = np.asarray(roughness, dtype=np.float32)
    met = np.asarray(metallic, dtype=np.float32)
    ao_a = np.asarray(ao, dtype=np.float32)
    hgt = np.asarray(height, dtype=np.float32)

    norms = np.sqrt(np.sum(nxyz * nxyz, axis=2))
    unit_err_max = float(np.max(np.abs(norms - 1.0)))
    unit_err_mean = float(np.mean(np.abs(norms - 1.0)))
    nz = nxyz[..., 2]
    flatness_pct = float(np.mean(nz >= 0.985) * 100.0)

    # Dark-vein vs matrix pit check
    luma_alb = _luma(alb)
    med_l = _fast_percentile(luma_alb, 50.0)
    std_l = float(np.std(luma_alb))
    vein_mask = luma_alb < (med_l - max(0.08, 1.0 * std_l))
    vein_frac = float(np.mean(vein_mask))
    if vein_frac >= 0.01 and vein_frac <= 0.60:
        matrix_mask = ~vein_mask
        vein_height_drop = float(np.mean(hgt[matrix_mask]) - np.mean(hgt[vein_mask]))
        # 1-pixel dilated edge around dark veins to catch Sobel cliff artifacts
        p_vm = np.pad(vein_mask, ((1, 1), (1, 1)), mode="edge")
        dilated = (
            p_vm[:-2, 1:-1] | p_vm[2:, 1:-1] | p_vm[1:-1, :-2] | p_vm[1:-1, 2:] | vein_mask
        )
        vein_edge_nz_mean = float(np.mean(nz[dilated]))
    else:
        vein_height_drop = 0.0
        vein_edge_nz_mean = float(np.mean(nz))

    # Seamless boundary continuity (wrapped opposite-edge mean abs diff vs interior step)
    def _edge_jump(arr: np.ndarray) -> dict[str, float]:
        tb = float(np.mean(np.abs(arr[0] - arr[-1])))
        lr = float(np.mean(np.abs(arr[:, 0] - arr[:, -1])))
        int_y = float(np.mean(np.abs(arr[1:] - arr[:-1])))
        int_x = float(np.mean(np.abs(arr[:, 1:] - arr[:, :-1])))
        return {
            "top_bottom": round(tb, 5),
            "left_right": round(lr, 5),
            "max_edge": round(max(tb, lr), 5),
            "interior_step": round(max(int_y, int_x), 5),
        }

    return {
        "albedo_mean": round(float(np.mean(alb)), 5),
        "albedo_p99": round(_fast_percentile(alb, 99.0), 5),
        "albedo_luma_mean": round(float(np.mean(luma_alb)), 5),
        "normal_unit_error_max": round(unit_err_max, 7),
        "normal_unit_error_mean": round(unit_err_mean, 7),
        "normal_nz_mean": round(float(np.mean(nz)), 5),
        "normal_flatness_pct": round(flatness_pct, 3),
        "vein_area_pct": round(vein_frac * 100.0, 3),
        "vein_height_drop": round(vein_height_drop, 5),
        "vein_edge_nz_mean": round(vein_edge_nz_mean, 5),
        "roughness_min": round(float(np.min(rgh)), 4),
        "roughness_p05": round(_fast_percentile(rgh, 5.0), 4),
        "roughness_mean": round(float(np.mean(rgh)), 4),
        "roughness_p95": round(_fast_percentile(rgh, 95.0), 4),
        "roughness_max": round(float(np.max(rgh)), 4),
        "metallic_mean": round(float(np.mean(met)), 4),
        "ao_min": round(float(np.min(ao_a)), 4),
        "ao_mean": round(float(np.mean(ao_a)), 4),
        "seamless_edge": {
            "albedo": _edge_jump(alb),
            "normal_gl": _edge_jump(np.clip(nxyz * 0.5 + 0.5, 0.0, 1.0)),
            "height": _edge_jump(hgt),
        },
    }


# ---------------------------------------------------------------------------
# Public Synthesis API, Disk Export & Blender 5.2+ One-Click Node Recipe
# ---------------------------------------------------------------------------


def synthesize_swatch_pbr(
    srgb_array: np.ndarray,
    profile: str | MaterialProfile = MaterialProfile.MATTE_WOOD_LAMINATE,
    *,
    make_seamless: bool = False,
    normal_strength: float | None = None,
    remove_glare: bool = True,
) -> SwatchPBRResult:
    """
    Synthesize a complete physics-banded 6-map PBR texture set from an sRGB
    float32 ``[0, 1]`` or uint8 ``[0, 255]`` swatch image array ``(H, W, 3)``.
    """
    t0 = time.perf_counter()
    prof = resolve_profile(profile)
    spec = PROFILE_SPECS[prof]

    arr = np.asarray(srgb_array)
    if arr.ndim == 2:
        arr = np.stack([arr, arr, arr], axis=2)
    if arr.ndim != 3 or arr.shape[2] < 3:
        raise ValueError(f"Expected (H, W, 3+) RGB image array, got shape {arr.shape}")
    arr = arr[..., :3]
    if arr.dtype == np.uint8 or float(np.max(arr)) > 1.5:
        srgb = np.clip(arr.astype(np.float32) / 255.0, 0.0, 1.0)
    else:
        srgb = np.clip(arr.astype(np.float32), 0.0, 1.0)

    # 0. Localized phone-flash / showroom spotlight specular glare suppression
    glare_info = {"glare_area_pct": 0.0, "glare_peak_reduction": 0.0}
    if remove_glare:
        srgb, glare_info = suppress_specular_flash_glare(srgb)

    # 1. Ultra-low-frequency homomorphic lighting flattening (preserves macro contrast!)
    flat = homomorphic_flatten_lighting(
        srgb,
        sigma_frac=spec.illum_sigma_frac,
        strength=spec.illum_strength,
    )

    # 2. Optional two-band minimum-error seamless tileable synthesis
    if make_seamless:
        flat = make_tileable_swatch(flat)

    # 3. Physical albedo energy conservation calibration (mean <= 0.76, p99 <= 0.82)
    albedo = calibrate_physical_albedo(
        flat,
        max_mean=spec.max_albedo_mean,
        max_p99=spec.max_albedo_p99,
        hard_cap=0.82,
    )

    # 4. Dominant fiber / brush orientation estimation
    angle_rad = detect_dominant_orientation_rad(_luma(albedo), periodic=make_seamless)
    n_str = float(normal_strength) if normal_strength is not None else spec.normal_strength

    # 5. Profile-specific physics decomposition
    if prof == MaterialProfile.MATTE_WOOD_LAMINATE:
        normal_xyz, normal_gl, roughness, metallic, ao, height = _synthesize_matte_wood_laminate(
            albedo, spec, periodic=make_seamless, angle_rad=angle_rad, normal_strength=n_str
        )
    elif prof == MaterialProfile.HONED_STONE_PORCELAIN:
        normal_xyz, normal_gl, roughness, metallic, ao, height = _synthesize_honed_stone_porcelain(
            albedo, spec, periodic=make_seamless, normal_strength=n_str
        )
    elif prof == MaterialProfile.WOVEN_FABRIC_BOUCLE:
        normal_xyz, normal_gl, roughness, metallic, ao, height = _synthesize_woven_fabric_boucle(
            albedo, spec, periodic=make_seamless, normal_strength=n_str
        )
    elif prof == MaterialProfile.BRUSHED_METAL_ANODIZED:
        normal_xyz, normal_gl, roughness, metallic, ao, height = _synthesize_brushed_metal_anodized(
            albedo, spec, periodic=make_seamless, angle_rad=angle_rad, normal_strength=n_str
        )
    elif prof == MaterialProfile.FLUTED_WOOD_SLATS:
        normal_xyz, normal_gl, roughness, metallic, ao, height = _synthesize_fluted_wood_slats(
            albedo, spec, periodic=make_seamless, angle_rad=angle_rad, normal_strength=n_str
        )
    elif prof == MaterialProfile.GLAZED_CERAMIC_TILE:
        normal_xyz, normal_gl, roughness, metallic, ao, height = _synthesize_glazed_ceramic_tile(
            albedo, spec, periodic=make_seamless, normal_strength=n_str
        )
    elif prof == MaterialProfile.LIME_PLASTER_MICROCEMENT:
        normal_xyz, normal_gl, roughness, metallic, ao, height = _synthesize_lime_plaster_microcement(
            albedo, spec, periodic=make_seamless, normal_strength=n_str
        )
    elif prof == MaterialProfile.TERRAZZO_PEBBLE_AGGREGATE:
        normal_xyz, normal_gl, roughness, metallic, ao, height = _synthesize_terrazzo_pebble_aggregate(
            albedo, spec, periodic=make_seamless, normal_strength=n_str
        )
    else:
        raise ValueError(f"Unsupported profile: {prof}")

    metrics = compute_swatch_pbr_metrics(albedo, normal_xyz, roughness, metallic, ao, height)
    metrics["glare_suppression"] = glare_info
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    h_px, w_px = albedo.shape[:2]
    return SwatchPBRResult(
        profile=prof,
        seamless=bool(make_seamless),
        width=w_px,
        height_px=h_px,
        albedo=albedo,
        normal_xyz=normal_xyz,
        normal_gl=normal_gl,
        roughness=roughness,
        metallic=metallic,
        ao=ao,
        height=height,
        dominant_angle_deg=round(math.degrees(angle_rad), 2),
        elapsed_ms=round(elapsed_ms, 2),
        metrics=metrics,
    )


def build_blender_material_recipe(
    result: SwatchPBRResult,
    *,
    material_name: str | None = None,
    uv_scale: float = 1.0,
) -> dict[str, Any]:
    """Build a structured JSON node-graph recipe for Blender 5.2+ Principled BSDF."""
    spec = PROFILE_SPECS[result.profile]
    mname = material_name or f"ArchLux_Swatch_{result.profile.value}"
    return {
        "schema": "archlux.swatch_pbr.blender_material/v1",
        "material_name": mname,
        "profile": result.profile.value,
        "label": spec.label,
        "label_zh": spec.label_zh,
        "seamless": result.seamless,
        "resolution": [result.width, result.height_px],
        "dominant_angle_deg": result.dominant_angle_deg,
        "uv_scale": float(uv_scale),
        "textures": {
            "albedo": {"file": "albedo.png", "colorspace": "sRGB"},
            "normal_gl": {"file": "normal_gl.png", "colorspace": "Non-Color", "convention": "OpenGL"},
            "roughness": {"file": "roughness.png", "colorspace": "Non-Color"},
            "metallic": {"file": "metallic.png", "colorspace": "Non-Color"},
            "ao": {"file": "ao.png", "colorspace": "Non-Color"},
            "height": {"file": "height.png", "colorspace": "Non-Color"},
        },
        "principled_bsdf": {
            "ao_multiply_factor": 0.45 if result.profile == MaterialProfile.WOVEN_FABRIC_BOUCLE else 0.25,
            "specular_ior_level": spec.specular_ior_level,
            "coat_weight": spec.coat_weight,
            "coat_roughness": spec.coat_roughness,
            "anisotropic": spec.anisotropic,
            "anisotropic_rotation": round((result.dominant_angle_deg % 180.0) / 180.0, 4),
            "sheen_weight": spec.sheen_weight,
            "sheen_roughness": spec.sheen_roughness,
            "normal_map_strength": 1.0,
            "bevel_radius_mm": spec.bevel_radius_mm,
        },
        "metrics": result.metrics,
    }


def render_blender_material_script(recipe: dict[str, Any]) -> str:
    """Render a self-contained one-click Blender 5.2+ ``bpy`` material builder snippet."""
    bsdf = recipe["principled_bsdf"]
    mname = recipe["material_name"]
    uv_scale = float(recipe.get("uv_scale", 1.0))
    ao_fac = float(bsdf["ao_multiply_factor"])
    bevel_m = float(bsdf["bevel_radius_mm"]) / 1000.0
    return f'''"""Auto-generated ArchLux Swatch-to-PBR Blender 5.2+ Material Builder."""
from pathlib import Path
import bpy


def build_swatch_material(
    tex_dir: str | Path | None = None,
    name: str = {mname!r},
    uv_scale: float = {uv_scale!r},
):
    base = Path(tex_dir) if tex_dir else Path(__file__).resolve().parent
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (760, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (420, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    # UV mapping chain
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-860, 0)
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.location = (-640, 0)
    mp.inputs["Scale"].default_value = (uv_scale, uv_scale, uv_scale)
    nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])

    def _load(filename: str, colorspace: str, loc: tuple[int, int]):
        node = nt.nodes.new("ShaderNodeTexImage")
        node.location = loc
        img = bpy.data.images.load(str(base / filename), check_existing=True)
        img.colorspace_settings.name = colorspace
        node.image = img
        nt.links.new(mp.outputs["Vector"], node.inputs["Vector"])
        return node

    t_alb = _load("albedo.png", "sRGB", (-360, 320))
    t_ao = _load("ao.png", "Non-Color", (-360, 60))
    t_rgh = _load("roughness.png", "Non-Color", (-360, -200))
    t_met = _load("metallic.png", "Non-Color", (-360, -460))
    t_nrm = _load("normal_gl.png", "Non-Color", (-360, -720))

    # Base Color = Albedo * AO (subtle cavity darkening)
    mix_ao = nt.nodes.new("ShaderNodeMix")
    mix_ao.data_type = "RGBA"
    mix_ao.blend_type = "MULTIPLY"
    mix_ao.location = (40, 240)
    mix_ao.inputs["Factor"].default_value = {ao_fac!r}
    nt.links.new(t_alb.outputs["Color"], mix_ao.inputs[6])
    nt.links.new(t_ao.outputs["Color"], mix_ao.inputs[7])
    nt.links.new(mix_ao.outputs[2], bsdf.inputs["Base Color"])

    nt.links.new(t_rgh.outputs["Color"], bsdf.inputs["Roughness"])
    nt.links.new(t_met.outputs["Color"], bsdf.inputs["Metallic"])

    # OpenGL tangent-space NormalMap -> optional ShaderNodeBevel -> BSDF Normal
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.location = (40, -560)
    nmap.inputs["Strength"].default_value = {float(bsdf["normal_map_strength"])!r}
    nt.links.new(t_nrm.outputs["Color"], nmap.inputs["Color"])

    if {bevel_m!r} > 0.0:
        bev = nt.nodes.new("ShaderNodeBevel")
        bev.samples = 4
        bev.location = (220, -560)
        bev.inputs["Radius"].default_value = {bevel_m!r}
        nt.links.new(nmap.outputs["Normal"], bev.inputs["Normal"])
        nt.links.new(bev.outputs["Normal"], bsdf.inputs["Normal"])
    else:
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    # Profile physical Principled BSDF settings
    for sock_name, val in [
        ("Specular IOR Level", {float(bsdf["specular_ior_level"])!r}),
        ("Coat Weight", {float(bsdf["coat_weight"])!r}),
        ("Coat Roughness", {float(bsdf["coat_roughness"])!r}),
        ("Anisotropic", {float(bsdf["anisotropic"])!r}),
        ("Anisotropic Rotation", {float(bsdf["anisotropic_rotation"])!r}),
        ("Sheen Weight", {float(bsdf["sheen_weight"])!r}),
        ("Sheen Roughness", {float(bsdf["sheen_roughness"])!r}),
    ]:
        if sock_name in bsdf.inputs:
            bsdf.inputs[sock_name].default_value = val

    return mat


if __name__ == "__main__":
    build_swatch_material()
'''


def _save_rgb_png(arr01: np.ndarray, path: Path) -> Path:
    u8 = np.clip(np.rint(arr01 * 255.0), 0, 255).astype(np.uint8)
    Image.fromarray(u8, mode="RGB").save(path, format="PNG")
    return path


def _save_gray_png(arr01: np.ndarray, path: Path) -> Path:
    u8 = np.clip(np.rint(arr01 * 255.0), 0, 255).astype(np.uint8)
    Image.fromarray(u8, mode="L").save(path, format="PNG")
    return path


def swatch_file_to_pbr(
    input_path: str | Path,
    out_dir: str | Path,
    *,
    profile: str | MaterialProfile = MaterialProfile.MATTE_WOOD_LAMINATE,
    make_seamless: bool = False,
    max_size: int = 1024,
    normal_strength: float | None = None,
    material_name: str | None = None,
    remove_glare: bool = True,
) -> tuple[SwatchPBRResult, dict[str, Path]]:
    """
    Load a swatch image file from disk, synthesize the full 6-map PBR pack +
    Blender JSON & ``bpy`` script, and write all deliverables into ``out_dir``.
    """
    src = Path(input_path)
    if not src.is_file():
        raise FileNotFoundError(f"Swatch image not found: {src}")

    im = Image.open(src).convert("RGB")
    if max_size > 0 and max(im.size) > max_size:
        im.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
    arr = np.asarray(im, dtype=np.float32) / 255.0

    result = synthesize_swatch_pbr(
        arr,
        profile=profile,
        make_seamless=make_seamless,
        normal_strength=normal_strength,
        remove_glare=remove_glare,
    )

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files: dict[str, Path] = {
        "albedo": _save_rgb_png(result.albedo, out / "albedo.png"),
        "normal_gl": _save_rgb_png(result.normal_gl, out / "normal_gl.png"),
        "roughness": _save_gray_png(result.roughness, out / "roughness.png"),
        "metallic": _save_gray_png(result.metallic, out / "metallic.png"),
        "ao": _save_gray_png(result.ao, out / "ao.png"),
        "height": _save_gray_png(result.height, out / "height.png"),
    }

    mat_name = material_name or f"ArchLux_{src.stem}_{result.profile.value}"
    recipe = build_blender_material_recipe(result, material_name=mat_name)
    json_path = out / "blender_material.json"
    json_path.write_text(json.dumps(recipe, indent=2, ensure_ascii=False), encoding="utf-8")
    py_path = out / "apply_blender_material.py"
    py_path.write_text(render_blender_material_script(recipe), encoding="utf-8")
    files["blender_material_json"] = json_path
    files["blender_material_py"] = py_path
    return result, files


# ---------------------------------------------------------------------------
# Clean-Room Architectural Sample Swatch Generators (For Tests & Offline Demos)
# ---------------------------------------------------------------------------


def generate_demo_swatch(
    profile: str | MaterialProfile,
    *,
    size: int = 512,
    seed: int = 42,
    add_camera_vignette: bool = True,
) -> np.ndarray:
    """
    Generate a realistic clean-room architectural sample swatch ``(size, size, 3)``
    in float32 sRGB ``[0, 1]`` for deterministic testing and showcase demos.
    """
    prof = resolve_profile(profile)
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)

    if prof == MaterialProfile.MATTE_WOOD_LAMINATE:
        # Architectural straight quarter-cut + subtle elongated cathedral walnut veneer
        # (clean linear wood fibers, refined tonal banding, dark mineral knot, crisp open pores)
        fiber_drift = _deterministic_periodic_noise(size, size, seed + 1, sigma_y=26.0, sigma_x=96.0) * 0.018
        band_broad = _deterministic_periodic_noise(size, size, seed + 3, sigma_y=7.5, sigma_x=110.0)
        band_fine = _deterministic_periodic_noise(size, size, seed + 4, sigma_y=1.8, sigma_x=72.0)
        # Gentle straight grain + one subtle elongated cathedral crown (zero wavy S-curves)
        y_coord = yy + fiber_drift
        cathedral_arc = np.exp(-(((xx - 0.45) / 0.36) ** 2)) * 0.065 * np.cos(np.pi * (yy - 0.5))
        grain = 0.5 + 0.24 * np.sin(2.0 * np.pi * (y_coord * 9.0 + cathedral_arc))
        grain = np.clip(grain + 0.14 * band_broad + 0.09 * band_fine, 0.05, 0.96)
        # Localized dark walnut heartwood knot (macro contrast — must NOT become a pit!)
        knot_d2 = ((xx - 0.68) / 0.095) ** 2 + ((yy - 0.44) / 0.042) ** 2
        knot = np.exp(-knot_d2 * 1.9)
        # Crisp linear open wood pores along X
        pores = _deterministic_periodic_noise(size, size, seed + 2, sigma_y=0.65, sigma_x=7.5)
        pore_pits = np.clip((pores - 1.05) * 0.92, 0.0, 1.0)
        base_light = np.array([0.55, 0.41, 0.29], dtype=np.float32)
        base_dark = np.array([0.30, 0.20, 0.13], dtype=np.float32)
        col = base_dark + (base_light - base_dark) * grain[..., None]
        col = col * (1.0 - 0.38 * knot[..., None]) * (1.0 - 0.34 * pore_pits[..., None])

    elif prof == MaterialProfile.HONED_STONE_PORCELAIN:
        # Warm Calacatta honed sintered marble slab with bold dark mineral veins
        n1 = _deterministic_periodic_noise(size, size, seed + 11, sigma_y=28.0, sigma_x=28.0)
        n2 = _deterministic_periodic_noise(size, size, seed + 12, sigma_y=9.0, sigma_x=9.0)
        n3 = _deterministic_periodic_noise(size, size, seed + 13, sigma_y=1.2, sigma_x=1.2)
        # Primary bold dark grey-gold vein running diagonally across the slab
        coord = xx * 1.35 + yy * 0.95 + 0.16 * n1 + 0.05 * n2
        vein_primary = np.exp(-((np.sin(np.pi * coord * 2.2)) / 0.11) ** 2)
        vein_secondary = np.exp(-((np.sin(np.pi * (xx * 0.8 - yy * 1.4 + 0.14 * n1) * 2.0)) / 0.07) ** 2) * 0.65
        vein = np.clip(vein_primary + vein_secondary, 0.0, 1.0)
        matrix_col = np.array([0.84, 0.82, 0.79], dtype=np.float32) + 0.025 * n1[..., None] + 0.012 * n3[..., None]
        vein_col = np.array([0.34, 0.32, 0.30], dtype=np.float32)
        col = matrix_col * (1.0 - 0.78 * vein[..., None]) + vein_col * (0.78 * vein[..., None])

    elif prof == MaterialProfile.WOVEN_FABRIC_BOUCLE:
        # Warm oatmeal Belgian linen / boucle basketweave upholstery
        freq = 36.0
        warp = 0.5 + 0.5 * np.sin(2.0 * np.pi * xx * freq)
        weft = 0.5 + 0.5 * np.sin(2.0 * np.pi * yy * freq)
        checker = ((np.floor(xx * freq) + np.floor(yy * freq)) % 2.0)
        weave = checker * warp + (1.0 - checker) * weft
        boucle_nubs = _deterministic_periodic_noise(size, size, seed + 21, sigma_y=2.6, sigma_x=2.6)
        fine_yarn = _deterministic_periodic_noise(size, size, seed + 22, sigma_y=0.9, sigma_x=0.9)
        relief = np.clip(0.52 + 0.24 * (weave - 0.5) + 0.10 * boucle_nubs + 0.05 * fine_yarn, 0.18, 0.92)
        tint = np.array([0.79, 0.75, 0.69], dtype=np.float32)
        col = tint * relief[..., None]

    elif prof == MaterialProfile.BRUSHED_METAL_ANODIZED:
        # Brushed architectural champagne bronze aluminum
        striae = _deterministic_periodic_noise(size, size, seed + 31, sigma_y=0.8, sigma_x=24.0)
        macro_sheen = _deterministic_periodic_noise(size, size, seed + 32, sigma_y=26.0, sigma_x=64.0)
        base = np.array([0.68, 0.59, 0.46], dtype=np.float32)
        col = base * (1.0 + 0.075 * striae[..., None] + 0.04 * macro_sheen[..., None])

    elif prof == MaterialProfile.FLUTED_WOOD_SLATS:
        # Vertical architectural fluted smoked oak slats with shadow grooves & wood pores
        n_flutes = 14.0
        rib = 0.5 + 0.5 * np.cos(2.0 * np.pi * xx * n_flutes)
        slat_shade = np.clip(0.32 + 0.68 * np.power(rib, 0.65), 0.18, 1.0)
        pores = _deterministic_periodic_noise(size, size, seed + 41, sigma_y=10.0, sigma_x=0.7)
        grain = _deterministic_periodic_noise(size, size, seed + 42, sigma_y=48.0, sigma_x=2.4)
        base = np.array([0.48, 0.35, 0.24], dtype=np.float32)
        col = base * slat_shade[..., None] * np.clip(
            1.0 + 0.08 * grain[..., None] - 0.14 * np.clip(pores - 0.9, 0.0, 1.0)[..., None],
            0.65,
            1.2,
        )

    elif prof == MaterialProfile.GLAZED_CERAMIC_TILE:
        # Handmade sage-ivory zellige glazed ceramic tiles with recessed matte mortar grout grid
        n_cols, n_rows = 6.0, 6.0
        gx = np.abs(((xx * n_cols) % 1.0) - 0.5) > 0.465
        gy = np.abs(((yy * n_rows) % 1.0) - 0.5) > 0.465
        grout = gx | gy
        cell_id = (np.floor(xx * n_cols) * 13 + np.floor(yy * n_rows) * 7).astype(np.int32)
        cell_var = ((cell_id * 37 % 19) / 19.0 - 0.5).astype(np.float32) * 0.06
        kiln_mottle = _deterministic_periodic_noise(size, size, seed + 51, sigma_y=16.0, sigma_x=16.0) * 0.035
        tile_col = np.array([0.66, 0.70, 0.65], dtype=np.float32) + cell_var[..., None] + kiln_mottle[..., None]
        grout_col = np.array([0.34, 0.33, 0.31], dtype=np.float32)
        col = np.where(grout[..., None], grout_col, tile_col)

    elif prof == MaterialProfile.LIME_PLASTER_MICROCEMENT:
        # Warm travertine-taupe limewash microcement with soft broad trowel clouds
        cloud1 = _deterministic_periodic_noise(size, size, seed + 61, sigma_y=34.0, sigma_x=52.0)
        cloud2 = _deterministic_periodic_noise(size, size, seed + 62, sigma_y=12.0, sigma_x=18.0)
        fine = _deterministic_periodic_noise(size, size, seed + 63, sigma_y=1.6, sigma_x=1.6)
        base = np.array([0.74, 0.71, 0.66], dtype=np.float32)
        col = base * (1.0 + 0.065 * cloud1[..., None] + 0.035 * cloud2[..., None] + 0.014 * fine[..., None])

    elif prof == MaterialProfile.TERRAZZO_PEBBLE_AGGREGATE:
        # Warm cream honed cement matrix embedded with dark basalt, terracotta & ochre marble chips
        binder = np.array([0.78, 0.76, 0.72], dtype=np.float32)
        bind_n = _deterministic_periodic_noise(size, size, seed + 71, sigma_y=3.0, sigma_x=3.0) * 0.02
        col = np.broadcast_to(binder, (size, size, 3)).copy() + bind_n[..., None]
        chip_palette = [
            np.array([0.28, 0.27, 0.26], dtype=np.float32),  # dark basalt
            np.array([0.58, 0.42, 0.33], dtype=np.float32),  # muted terracotta
            np.array([0.66, 0.59, 0.46], dtype=np.float32),  # warm travertine ochre
            np.array([0.42, 0.44, 0.43], dtype=np.float32),  # slate grey
        ]
        chip_rng = np.random.default_rng(seed + 72)
        yy_px, xx_px = np.mgrid[0:size, 0:size].astype(np.float32)
        for _ in range(110):
            cx = float(chip_rng.uniform(0.0, size))
            cy = float(chip_rng.uniform(0.0, size))
            rx = float(chip_rng.uniform(size * 0.016, size * 0.044))
            ry = float(chip_rng.uniform(size * 0.012, size * 0.034))
            ang = float(chip_rng.uniform(0.0, math.pi))
            ca, sa = math.cos(ang), math.sin(ang)
            # Periodic distance wrap so chips tile smoothly when seamless=True
            dx = ((xx_px - cx + size * 0.5) % size) - size * 0.5
            dy = ((yy_px - cy + size * 0.5) % size) - size * 0.5
            u = dx * ca + dy * sa
            v = -dx * sa + dy * ca
            # Faceted superellipse mineral chip silhouette
            inside = ((np.abs(u) / rx) ** 2.6 + (np.abs(v) / ry) ** 2.6) <= 1.0
            c_col = chip_palette[int(chip_rng.integers(0, len(chip_palette)))]
            col[inside] = c_col
    else:
        col = rng.uniform(0.3, 0.6, size=(size, size, 3)).astype(np.float32)

    if add_camera_vignette:
        # Simulate realistic phone-camera corner darkening + oblique lamp gradient
        r2 = (xx - 0.46) ** 2 + (yy - 0.48) ** 2
        vignette = 1.0 - 0.36 * r2 + 0.14 * (xx - 0.5) - 0.10 * (yy - 0.5)
        col = col * np.clip(vignette, 0.62, 1.25)[..., None]

    return np.clip(col, 0.0, 1.0).astype(np.float32)


def list_material_profiles() -> list[dict[str, Any]]:
    """Return serializable metadata for all 8 architectural material profiles."""
    items = []
    for prof, spec in PROFILE_SPECS.items():
        d = asdict(spec)
        d["profile"] = prof.value
        items.append(d)
    return items
