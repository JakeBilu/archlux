"""
ArchLux v0.4.0 Studio Masterclass Post-Production Stack
=======================================================

Automates the high-end architectural visualization render-element workflow
(per-room LightMix, crevice AO multiply, Cryptomatte selective dark-timber
shadow recovery, grazing reflection pop, translucency backlight glow, and
Z-Depth/Mist atmospheric depth) in unclamped float32 linear HDR space directly
from a single Blender 5.2+ Multi-Layer EXR render.

All array operators are 100% pure NumPy (zero Blender `bpy` dependency at
post-processing time) and unit-testable.
"""

from __future__ import annotations

import json
import math
import struct
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from archlux.micro_realism import MicroRealismConfig, apply_studio_micro_realism, drape_cloth_accent  # noqa: F401

try:
    import OpenEXR  # type: ignore
except ImportError:
    OpenEXR = None


STANDARD_LIGHTGROUPS: tuple[str, ...] = (
    "LG_Sky",
    "LG_Sun",
    "LG_CoveLED",
    "LG_Pendant",
)

DARK_WOOD_MATERIAL_TOKENS: tuple[str, ...] = (
    "walnut",
    "wood",
    "timber",
    "veneer",
    "slat",
    "flute",
    "bar",
    "table",
    "chair",
    "cabinet",
    "cab",
    "wardrobe",
    "closet",
    "leather",
    "bronze",
    "oak",
    "laredo",
)

DARK_WOOD_EXCLUDE_TOKENS: tuple[str, ...] = (
    "wall",
    "ceiling",
    "plaster",
    "paint",
    "glass",
    "mirror",
    "sheer",
    "voile",
    "curtain",
    "screen",
    "oled",
    "tv_black",
    "led",
    "emissive",
    "bulb",
    "filament",
    "sky",
    "white",
)


@dataclass
class StudioStackConfig:
    """Parameters for the ArchLux v0.4.0 6-pass linear Studio Masterclass stack."""

    # Pillar 1: Per-room LightMix natural-vs-artificial daylight balance
    auto_lightmix: bool = True
    lightmix_gains: dict[str, float] = field(
        default_factory=lambda: {
            "LG_Sky": 1.0,
            "LG_Sun": 1.0,
            "LG_CoveLED": 1.0,
            "LG_Pendant": 1.0,
        }
    )
    max_artificial_to_daylight_ratio: float = 0.44
    deep_room_sky_boost_cap: float = 2.60
    min_accent_gain: float = 0.28
    max_accent_gain: float = 1.15

    # Pillar 2: Short-range (200mm) AO contact-shadow crevice multiply
    ao_strength: float = 0.10
    ao_highlight_protect_lo: float = 0.55
    ao_highlight_protect_hi: float = 1.35

    # Pillar 3: Cryptomatte material-selective dark-timber / leather shadow recovery
    dark_wood_recovery_ev: float = 0.55
    dark_wood_albedo_min: float = 0.008
    dark_wood_albedo_max: float = 0.18
    dark_wood_shadow_pivot: float = 0.14
    dark_wood_tokens: tuple[str, ...] = DARK_WOOD_MATERIAL_TOKENS

    # Pillar 4: Grazing specular reflection pop (Reflect Screen blend)
    reflect_pop: float = 0.16
    reflect_peak_rolloff: float = 1.8

    # Pillar 6: Foliage / sheer / shade translucency backlight glow
    translucency_glow: float = 0.18
    translucency_peak_rolloff: float = 2.0

    # Pillar 8: Z-Depth / Mist subtle atmospheric depth perspective (>5.5m)
    atmospheric_depth_strength: float = 0.020
    atmospheric_depth_start_m: float = 5.5
    atmospheric_depth_end_m: float = 15.0
    atmospheric_tint: tuple[float, float, float] = (0.95, 0.97, 1.00)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class StudioLayers:
    """Loaded linear float32 render elements from a Blender 5.2+ Multi-Layer EXR."""

    beauty: np.ndarray  # HxWx3 float32
    lightgroups: dict[str, np.ndarray] = field(default_factory=dict)  # name -> HxWx3
    ao: np.ndarray | None = None  # HxW float32 in [0, 1]
    diff_col: np.ndarray | None = None  # HxWx3 float32 raw albedo
    reflect: np.ndarray | None = None  # HxWx3 float32
    trans: np.ndarray | None = None  # HxWx3 float32
    mist: np.ndarray | None = None  # HxW float32 in [0, 1]
    depth: np.ndarray | None = None  # HxW float32 meters
    crypto_layers: list[np.ndarray] = field(default_factory=list)  # list of HxWx4 float32
    crypto_manifest: dict[str, str] = field(default_factory=dict)  # material_name -> hex_hash


def _luma(rgb: np.ndarray) -> np.ndarray:
    return (0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]).astype(
        np.float32
    )


def _to_rgb3(arr: np.ndarray) -> np.ndarray:
    a = np.asarray(arr, dtype=np.float32)
    if a.ndim == 2:
        return np.stack([a, a, a], axis=-1)
    if a.shape[2] >= 3:
        return a[:, :, :3].copy()
    return np.repeat(a[:, :, :1], 3, axis=2)


def _to_scalar(arr: np.ndarray) -> np.ndarray:
    a = np.asarray(arr, dtype=np.float32)
    if a.ndim == 2:
        return a.copy()
    if a.shape[2] >= 3:
        return _luma(a[:, :, :3])
    return a[:, :, 0].copy()


def parse_cryptomatte_manifest(headers: Sequence[dict[str, Any]]) -> dict[str, str]:
    """Extract `{material_name: hex_uint32_hash}` from EXR Cryptomatte header metadata."""
    for hdr in headers:
        for k, v in hdr.items():
            kl = str(k).lower()
            if "cryptomatte/" in kl and kl.endswith("/manifest"):
                raw = v.decode("utf-8", errors="replace") if isinstance(v, (bytes, bytearray)) else str(v)
                try:
                    data = json.loads(raw)
                    if isinstance(data, dict):
                        return {str(mk): str(mv).lower() for mk, mv in data.items()}
                except Exception:
                    continue
    return {}


def _hex_hash_to_float32(hex_str: str) -> float:
    """Convert a 32-bit hex Cryptomatte ID hash string into its exact IEEE-754 float32 representation."""
    u32 = int(hex_str.strip(), 16) & 0xFFFFFFFF
    return struct.unpack("<f", struct.pack("<I", u32))[0]


def extract_cryptomatte_mask(
    crypto_layers: Sequence[np.ndarray],
    manifest: dict[str, str],
    target_materials: Sequence[str],
) -> np.ndarray | None:
    """
    Decode an exact sub-pixel anti-aliased `[0, 1]` coverage mask for the given
    material names from Blender's float32 `CryptoMaterial00..02` RGBA passes.
    """
    if not crypto_layers or not manifest or not target_materials:
        return None
    target_u32: set[int] = set()
    for name in target_materials:
        hx = manifest.get(name)
        if hx:
            try:
                target_u32.add(int(hx, 16) & 0xFFFFFFFF)
            except ValueError:
                pass
    if not target_u32:
        return None

    h, w = crypto_layers[0].shape[:2]
    mask = np.zeros((h, w), dtype=np.float32)
    target_arr = np.array(sorted(target_u32), dtype=np.uint32)

    for layer in crypto_layers:
        arr = np.ascontiguousarray(layer, dtype=np.float32)
        if arr.ndim != 3 or arr.shape[2] < 4:
            continue
        # Each RGBA crypto layer encodes 2 (ID, coverage) pairs: (R, G) and (B, A)
        for id_ch, cov_ch in ((0, 1), (2, 3)):
            ids_u32 = np.ascontiguousarray(arr[:, :, id_ch]).view(np.uint32)
            hit = np.isin(ids_u32, target_arr)
            if np.any(hit):
                cov = np.clip(arr[:, :, cov_ch], 0.0, 1.0)
                mask = np.where(hit, mask + cov, mask)

    return np.clip(mask, 0.0, 1.0).astype(np.float32)


def load_multilayer_exr(path: str | Path) -> StudioLayers:
    """
    Load a Blender 5.2+ Multi-Layer EXR (multi-part OpenEXR 3.5) containing
    `Beauty`, `LG_*` lightgroups, `AO`, `DiffCol`, `Reflect`, `Trans`, `Mist`,
    `Depth`, and `CryptoMaterial*` layers.
    """
    if OpenEXR is None:
        raise RuntimeError("OpenEXR Python package is required to read multilayer EXRs.")
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Multilayer EXR not found: {p}")

    exr = OpenEXR.File(str(p))
    headers = [part.header for part in exr.parts]
    manifest = parse_cryptomatte_manifest(headers)

    layers_map: dict[str, np.ndarray] = {}
    for part in exr.parts:
        for ch_name, ch_obj in part.channels.items():
            # OpenEXR 3.5 multi-part channels are keyed by layer name (e.g. "Beauty", "LG_Sky")
            layers_map[ch_name] = np.asarray(ch_obj.pixels, dtype=np.float32)

    # Always assemble split `.r/.g/.b/.a` (or `.R/.G/.B/.A`) channels (e.g. OpenEXR Cryptomatte spec uses lowercase .r/.g/.b/.a)
    grouped: dict[str, dict[str, np.ndarray]] = {}
    for k, v in list(layers_map.items()):
        if "." in k:
            pref, comp = k.rsplit(".", 1)
            cl = comp.upper()
            if cl in ("R", "G", "B", "A"):
                grouped.setdefault(pref, {})[cl] = v
    for pref, comps in grouped.items():
        if pref not in layers_map and {"R", "G", "B"}.issubset(comps):
            if "A" in comps:
                layers_map[pref] = np.stack([comps["R"], comps["G"], comps["B"], comps["A"]], axis=-1)
            else:
                layers_map[pref] = np.stack([comps["R"], comps["G"], comps["B"]], axis=-1)

    if "Beauty" not in layers_map and "RGBA" in layers_map:
        layers_map["Beauty"] = layers_map["RGBA"]

    beauty_raw = layers_map.get("Beauty")
    if beauty_raw is None:
        # Pick first 3/4-channel image as beauty fallback
        for k, v in layers_map.items():
            if v.ndim == 3 and v.shape[2] >= 3 and not k.lower().startswith("crypto"):
                beauty_raw = v
                break
    if beauty_raw is None:
        raise RuntimeError(f"No Beauty layer found in multilayer EXR {p}; keys={sorted(layers_map.keys())}")

    beauty = np.nan_to_num(_to_rgb3(beauty_raw), nan=0.0, posinf=100.0, neginf=0.0)
    lightgroups: dict[str, np.ndarray] = {}
    for lg_name in STANDARD_LIGHTGROUPS:
        for cand in (lg_name, f"Combined_{lg_name}"):
            if cand in layers_map:
                lightgroups[lg_name] = np.maximum(
                    np.nan_to_num(_to_rgb3(layers_map[cand]), nan=0.0, posinf=100.0, neginf=0.0),
                    0.0,
                )
                break

    ao = np.clip(np.nan_to_num(_to_scalar(layers_map["AO"]), nan=1.0), 0.0, 1.0) if "AO" in layers_map else None
    diff_col = (
        np.clip(np.nan_to_num(_to_rgb3(layers_map["DiffCol"]), nan=0.0), 0.0, 1.0)
        if "DiffCol" in layers_map
        else None
    )
    reflect = (
        np.maximum(np.nan_to_num(_to_rgb3(layers_map["Reflect"]), nan=0.0, posinf=50.0), 0.0)
        if "Reflect" in layers_map
        else None
    )
    trans = (
        np.maximum(np.nan_to_num(_to_rgb3(layers_map["Trans"]), nan=0.0, posinf=50.0), 0.0)
        if "Trans" in layers_map
        else None
    )
    mist = (
        np.clip(np.nan_to_num(_to_scalar(layers_map["Mist"]), nan=0.0), 0.0, 1.0)
        if "Mist" in layers_map
        else None
    )
    depth = (
        np.maximum(np.nan_to_num(_to_scalar(layers_map["Depth"]), nan=0.0, posinf=1e4), 0.0)
        if "Depth" in layers_map
        else None
    )

    crypto_layers: list[np.ndarray] = []
    for ck in ("CryptoMaterial00", "CryptoMaterial01", "CryptoMaterial02"):
        if ck in layers_map and layers_map[ck].ndim == 3 and layers_map[ck].shape[2] >= 4:
            crypto_layers.append(np.ascontiguousarray(layers_map[ck][:, :, :4], dtype=np.float32))

    return StudioLayers(
        beauty=beauty,
        lightgroups=lightgroups,
        ao=ao,
        diff_col=diff_col,
        reflect=reflect,
        trans=trans,
        mist=mist,
        depth=depth,
        crypto_layers=crypto_layers,
        crypto_manifest=manifest,
    )


def solve_adaptive_lightmix(
    layers: StudioLayers,
    config: StudioStackConfig | None = None,
) -> tuple[dict[str, float], dict[str, Any]]:
    """
    Pillar 1 — RenderCamp Per-Room Dynamic LightMix Solver.

    Computes room-adaptive gains for `LG_Sky`, `LG_Sun`, `LG_CoveLED`, and
    `LG_Pendant` in linear HDR space:
      * Measures interior diffuse radiance of each lightgroup (excluding
        direct lamp/window emitters > 3.5 linear).
      * When natural sky/portal daylight is weak (deep dining room / walk-in
        closet) while artificial warm LEDs dominate, boosts `LG_Sky` (up to
        `deep_room_sky_boost_cap`) and trims over-hot `LG_CoveLED` / `LG_Pendant`
        so artificial warm light acts as refined accent warmth rather than
        hijacking the room into yellow/coral soup.
    """
    cfg = config or StudioStackConfig()
    gains = {lg: float(cfg.lightmix_gains.get(lg, 1.0)) for lg in STANDARD_LIGHTGROUPS}
    if not layers.lightgroups:
        return gains, {"mode": "no_lightgroups"}

    def _interior_mean(arr: np.ndarray | None) -> float:
        if arr is None:
            return 0.0
        l = _luma(arr)
        interior = l[l < 3.5]
        return float(np.mean(interior)) if interior.size > 100 else float(np.mean(l))

    e_sky = _interior_mean(layers.lightgroups.get("LG_Sky"))
    e_sun = _interior_mean(layers.lightgroups.get("LG_Sun"))
    e_cove = _interior_mean(layers.lightgroups.get("LG_CoveLED"))
    e_pend = _interior_mean(layers.lightgroups.get("LG_Pendant"))

    e_day = e_sky + e_sun
    e_art = e_cove + e_pend
    diag: dict[str, Any] = {
        "raw_means": {
            "LG_Sky": round(e_sky, 5),
            "LG_Sun": round(e_sun, 5),
            "LG_CoveLED": round(e_cove, 5),
            "LG_Pendant": round(e_pend, 5),
        },
        "raw_art_to_day_ratio": round(e_art / max(e_day, 1e-5), 3),
    }

    if not cfg.auto_lightmix:
        diag["mode"] = "manual"
        return gains, diag

    # Case A: Deep interior with real but attenuated skylight (e.g., Dining / Dry Kitchen)
    if e_sky >= 0.008 and e_art > 1e-4:
        # Target natural sky airiness >= 0.14 linear interior mean, capped by deep_room_sky_boost_cap
        if e_day < 0.14:
            sky_boost = float(np.clip(0.16 / max(e_sky, 0.015), 1.0, cfg.deep_room_sky_boost_cap))
        else:
            sky_boost = 1.0
        gains["LG_Sky"] = round(sky_boost, 3)

        # Keep sun crisp without blowing out wall patches
        if e_sun > 0.16:
            gains["LG_Sun"] = round(float(np.clip(0.14 / e_sun, 0.55, 1.0)), 3)
        else:
            gains["LG_Sun"] = 1.0

        day_after = e_sky * gains["LG_Sky"] + e_sun * gains["LG_Sun"]
        max_art = day_after * float(cfg.max_artificial_to_daylight_ratio)
        if e_art > max_art and e_art > 1e-4:
            art_scale = float(np.clip(max_art / e_art, cfg.min_accent_gain, cfg.max_accent_gain))
            # Cove LEDs tend to cause wall coral cast more strongly than pendants — trim slightly deeper
            gains["LG_CoveLED"] = round(float(np.clip(art_scale * 0.90, cfg.min_accent_gain, cfg.max_accent_gain)), 3)
            gains["LG_Pendant"] = round(float(np.clip(art_scale * 1.05, cfg.min_accent_gain, cfg.max_accent_gain)), 3)
        diag["mode"] = "daylit_or_semi_daylit"
    elif e_sky > 1e-4 and e_art > 1e-4:
        # Case B: Deep windowless closet / interior zone (tiny residual daylight bounce)
        gains["LG_Sky"] = round(float(cfg.deep_room_sky_boost_cap), 3)
        # Keep warm cove / pendant clean and balanced without blowing highlights
        if e_cove > 0.25:
            gains["LG_CoveLED"] = round(float(np.clip(0.22 / e_cove, 0.45, 0.85)), 3)
        if e_pend > 0.25:
            gains["LG_Pendant"] = round(float(np.clip(0.24 / e_pend, 0.50, 0.90)), 3)
        diag["mode"] = "deep_windowless_zone"
    else:
        diag["mode"] = "passthrough"

    diag["solved_gains"] = dict(gains)
    return gains, diag


def apply_lightmix(
    beauty: np.ndarray,
    lightgroups: dict[str, np.ndarray],
    gains: dict[str, float],
) -> np.ndarray:
    """
    Apply linear LightMix deltas to the irradiance-separated sharp `beauty` pass:
      `out = max(beauty + sum((gain_k - 1.0) * LG_k), 0.0)`
    Exact identity when all gains == 1.0; preserves 100% of raw un-denoised 1px albedo detail.
    """
    out = np.maximum(beauty, 0.0).astype(np.float32, copy=True)
    for name, lg in lightgroups.items():
        g = float(gains.get(name, 1.0))
        if abs(g - 1.0) > 1e-4:
            out = out + (g - 1.0) * lg
    return np.maximum(out, 0.0).astype(np.float32)


def apply_ao_contact_multiply(
    linear_rgb: np.ndarray,
    ao: np.ndarray | None,
    *,
    strength: float = 0.10,
    highlight_protect_lo: float = 0.55,
    highlight_protect_hi: float = 1.35,
) -> np.ndarray:
    """
    Pillar 2 — Multiply short-range (200mm) Ambient Occlusion into midtones &
    shadows (`~10%`) while masking out bright LED coves and sunlit windows so
    highlights stay luminous and clean.
    """
    if ao is None or strength <= 1e-5:
        return linear_rgb.astype(np.float32, copy=False)
    lum = _luma(linear_rgb)
    t = np.clip(
        (lum - float(highlight_protect_lo)) / max(float(highlight_protect_hi - highlight_protect_lo), 1e-4),
        0.0,
        1.0,
    )
    hi_mask = t * t * (3.0 - 2.0 * t)
    ao_clean = np.clip(ao, 0.0, 1.0)
    factor = 1.0 - float(strength) * (1.0 - ao_clean) * (1.0 - hi_mask)
    return np.maximum(linear_rgb * factor[:, :, None], 0.0).astype(np.float32)


def select_dark_wood_mask(
    layers: StudioLayers,
    config: StudioStackConfig | None = None,
) -> tuple[np.ndarray | None, list[str]]:
    """
    Pillar 3 — Build a smooth `[0, 1]` material mask covering ONLY dark timber,
    walnut slats, dark cabinetry, bronze, and leather (never white walls,
    ceilings, glass, or pure black OLED screens).

    Uses exact Cryptomatte sub-pixel masks when `crypto_layers` + `crypto_manifest`
    are present, automatically validating material albedo against `DiffCol` when
    available; falls back to `DiffCol` dark-albedo segmentation if Cryptomatte is absent.
    """
    cfg = config or StudioStackConfig()
    selected_names: list[str] = []

    if layers.crypto_layers and layers.crypto_manifest:
        for mat_name in sorted(layers.crypto_manifest.keys()):
            low = mat_name.lower()
            if any(ex in low for ex in DARK_WOOD_EXCLUDE_TOKENS):
                continue
            name_match = any(tok in low for tok in cfg.dark_wood_tokens)
            if name_match:
                selected_names.append(mat_name)
            elif layers.diff_col is not None and not low.startswith("default_"):
                # Auto-discover dark architectural materials by median DiffCol albedo
                m_single = extract_cryptomatte_mask(layers.crypto_layers, layers.crypto_manifest, [mat_name])
                if m_single is not None and float(np.mean(m_single > 0.5)) >= 0.004:
                    alb_l = _luma(layers.diff_col)
                    med_alb = float(np.median(alb_l[m_single > 0.5]))
                    if cfg.dark_wood_albedo_min <= med_alb <= cfg.dark_wood_albedo_max:
                        selected_names.append(mat_name)

        if selected_names:
            mask = extract_cryptomatte_mask(layers.crypto_layers, layers.crypto_manifest, selected_names)
            if mask is not None and float(np.max(mask)) > 1e-3:
                return mask, selected_names

    # Clean fallback via raw Diffuse Color albedo band (dark wood/leather, excludes white walls & pure black)
    if layers.diff_col is not None:
        alb_l = _luma(layers.diff_col)
        lo_ramp = np.clip((alb_l - cfg.dark_wood_albedo_min) / 0.008, 0.0, 1.0)
        hi_ramp = 1.0 - np.clip((alb_l - cfg.dark_wood_albedo_max) / 0.06, 0.0, 1.0)
        mask = (lo_ramp * hi_ramp).astype(np.float32)
        return mask, ["__diffcol_albedo_band__"]

    return None, []


def apply_cryptomatte_dark_wood_recovery(
    linear_rgb: np.ndarray,
    mask: np.ndarray | None,
    *,
    recovery_ev: float = 0.55,
    shadow_pivot: float = 0.14,
) -> np.ndarray:
    """
    Pillar 3 — Selective Dodge on dark wood / cabinetry / leather ONLY.

    Applies a chroma-preserving exposure lift (`+recovery_ev`) smoothly tapered
    by both the Cryptomatte material coverage mask AND shadow luminance so dark
    walnut slats & bar fronts open up with crisp wood grain while lit highlights
    and surrounding walls/floor contact shadows stay completely untouched.
    """
    if mask is None or recovery_ev <= 1e-4:
        return linear_rgb.astype(np.float32, copy=False)
    lum = _luma(linear_rgb)
    # Stronger recovery in deep timber shadows (< shadow_pivot), smoothly decaying on bright lit tops
    shadow_weight = 1.0 / (1.0 + (lum / max(float(shadow_pivot), 1e-3)) ** 1.6)
    # Protect sub-0.0005 absolute crevices slightly less aggressively than timber body
    crevice_taper = np.clip(lum / 0.0015, 0.25, 1.0)
    eff_ev = float(recovery_ev) * np.clip(mask, 0.0, 1.0) * shadow_weight * crevice_taper
    gain = np.power(2.0, eff_ev, dtype=np.float32)
    return np.maximum(linear_rgb * gain[:, :, None], 0.0).astype(np.float32)


def apply_reflection_pop(
    linear_rgb: np.ndarray,
    reflect: np.ndarray | None,
    *,
    strength: float = 0.16,
    peak_rolloff: float = 1.8,
) -> np.ndarray:
    """
    Pillar 4 — Subtle `CESSENTIAL_Reflect` grazing reflection boost.

    Softly adds luminance-rolled reflection energy (`reflect / (1 + reflect/rolloff)`)
    so oak flooring, stone islands, walnut tabletops, and brushed brass pop
    without blowing out specular highlights or washing matte plaster walls.
    """
    if reflect is None or strength <= 1e-5:
        return linear_rgb.astype(np.float32, copy=False)
    r = np.maximum(reflect, 0.0).astype(np.float32)
    rl = _luma(r)
    roll = 1.0 / (1.0 + rl / max(float(peak_rolloff), 0.2))
    # Screen-like high-luma protection: never push already-bright window pixels
    base_l = _luma(linear_rgb)
    protect = 1.0 / (1.0 + (base_l / 1.4) ** 2.0)
    return np.maximum(linear_rgb + float(strength) * r * (roll * protect)[:, :, None], 0.0).astype(
        np.float32
    )


def apply_translucency_glow(
    linear_rgb: np.ndarray,
    trans: np.ndarray | None,
    *,
    strength: float = 0.18,
    peak_rolloff: float = 2.0,
) -> np.ndarray:
    """
    Pillar 6 — Soft backlight transmission lift for sheer curtains, paper lamp
    globes, and indoor plant foliage.
    """
    if trans is None or strength <= 1e-5:
        return linear_rgb.astype(np.float32, copy=False)
    t = np.maximum(trans, 0.0).astype(np.float32)
    tl = _luma(t)
    roll = 1.0 / (1.0 + tl / max(float(peak_rolloff), 0.2))
    base_l = _luma(linear_rgb)
    protect = 1.0 / (1.0 + (base_l / 1.6) ** 2.0)
    return np.maximum(linear_rgb + float(strength) * t * (roll * protect)[:, :, None], 0.0).astype(
        np.float32
    )


def apply_atmospheric_depth(
    linear_rgb: np.ndarray,
    *,
    mist: np.ndarray | None = None,
    depth: np.ndarray | None = None,
    strength: float = 0.020,
    start_m: float = 5.5,
    end_m: float = 15.0,
    tint: tuple[float, float, float] = (0.95, 0.97, 1.00),
) -> np.ndarray:
    """
    Pillar 8 — Subtle atmospheric aerial perspective (`1.5%–2.5%`) for deep
    interior sightlines (>5.5m) using `Mist` or `Depth` Z-pass.
    """
    if strength <= 1e-5 or (mist is None and depth is None):
        return linear_rgb.astype(np.float32, copy=False)

    if depth is not None:
        # Exclude infinite sky background (>100m) so exterior sky isn't fogged
        valid_room = (depth > 0.1) & (depth < 80.0)
        d_norm = np.clip(
            (depth - float(start_m)) / max(float(end_m - start_m), 1.0), 0.0, 1.0
        )
        factor = np.where(valid_room, d_norm * d_norm * (3.0 - 2.0 * d_norm), 0.0).astype(np.float32)
    else:
        assert mist is not None
        factor = np.clip(mist, 0.0, 1.0).astype(np.float32)

    lum = _luma(linear_rgb)
    valid_l = lum[(lum > 1e-3) & (lum < 3.0)]
    veil_luma = float(np.clip(np.median(valid_l) * 1.15, 0.12, 0.45)) if valid_l.size > 100 else 0.22
    veil_rgb = np.array(tint, dtype=np.float32)[None, None, :] * veil_luma
    w = (float(strength) * factor)[:, :, None]
    return np.maximum(linear_rgb * (1.0 - w) + veil_rgb * w, 0.0).astype(np.float32)


def compose_studio_stack(
    layers: StudioLayers,
    config: StudioStackConfig | None = None,
) -> tuple[np.ndarray, dict[str, Any]]:
    """
    Run the full 6-pass linear ArchLux v0.4.0 Studio Masterclass post-stack:
      1. Adaptive Per-Room LightMix (`LG_Sky / LG_Sun / LG_CoveLED / LG_Pendant`)
      2. Short-range `AO` contact crevice multiply (`~10%`, highlight-masked)
      3. `Cryptomatte` material-selective dark-wood / leather shadow recovery
      4. `Reflect` grazing specular pop
      5. `Trans` foliage / sheer / shade backlight glow
      6. `Z-Depth / Mist` subtle aerial perspective (>5.5m)

    Returns `(composited_linear_rgb, telemetry_dict)`.
    """
    cfg = config or StudioStackConfig()
    gains, lm_diag = solve_adaptive_lightmix(layers, cfg)

    rgb = apply_lightmix(layers.beauty, layers.lightgroups, gains)
    rgb = apply_ao_contact_multiply(
        rgb,
        layers.ao,
        strength=cfg.ao_strength,
        highlight_protect_lo=cfg.ao_highlight_protect_lo,
        highlight_protect_hi=cfg.ao_highlight_protect_hi,
    )

    dw_mask, dw_mats = select_dark_wood_mask(layers, cfg)
    rgb = apply_cryptomatte_dark_wood_recovery(
        rgb,
        dw_mask,
        recovery_ev=cfg.dark_wood_recovery_ev,
        shadow_pivot=cfg.dark_wood_shadow_pivot,
    )
    rgb = apply_reflection_pop(
        rgb,
        layers.reflect,
        strength=cfg.reflect_pop,
        peak_rolloff=cfg.reflect_peak_rolloff,
    )
    rgb = apply_translucency_glow(
        rgb,
        layers.trans,
        strength=cfg.translucency_glow,
        peak_rolloff=cfg.translucency_peak_rolloff,
    )
    rgb = apply_atmospheric_depth(
        rgb,
        mist=layers.mist,
        depth=layers.depth,
        strength=cfg.atmospheric_depth_strength,
        start_m=cfg.atmospheric_depth_start_m,
        end_m=cfg.atmospheric_depth_end_m,
        tint=cfg.atmospheric_tint,
    )

    telemetry = {
        "lightmix": lm_diag,
        "ao_applied": layers.ao is not None and cfg.ao_strength > 1e-5,
        "ao_strength": cfg.ao_strength,
        "dark_wood_materials_selected": dw_mats,
        "dark_wood_mask_coverage_pct": round(float(np.mean(dw_mask > 0.1) * 100.0), 2)
        if dw_mask is not None
        else 0.0,
        "dark_wood_recovery_ev": cfg.dark_wood_recovery_ev,
        "reflect_pop_applied": layers.reflect is not None and cfg.reflect_pop > 1e-5,
        "translucency_applied": layers.trans is not None and cfg.translucency_glow > 1e-5,
        "atmospheric_depth_applied": (layers.mist is not None or layers.depth is not None)
        and cfg.atmospheric_depth_strength > 1e-5,
    }
    return rgb, telemetry


def evolve_studio_multilayer_exr(
    exr_path: str | Path,
    out_png_path: str | Path,
    *,
    report_path: str | Path | None = None,
    base_studio_config: StudioStackConfig | None = None,
    eval_scale_width: int = 960,
) -> dict[str, Any]:
    """
    Closed-loop v0.4.0 Studio Masterclass optimizer on a Multi-Layer EXR:
      * Runs adaptive LightMix + subtle LightMix & dark-wood EV sweep in linear space
      * Feeds best studio-composed linear HDR into `evolve_vfb_on_exr` (incl. G5–G12 gate repair)
      * Verifies final full-res deliverable with BOTH `lint_srgb_array` (G5–G12) and
        albedo-aware `lint_black_crush_vs_albedo` (using raw `DiffCol`!).
    """
    from PIL import Image
    from archlux.evolver import evaluate_srgb_array, evolve_vfb_on_exr
    from archlux.lint_gate import lint_black_crush_vs_albedo, lint_srgb_array
    from archlux.vfb import VFBConfig, process_vfb_array

    layers = load_multilayer_exr(exr_path)
    scfg = base_studio_config or StudioStackConfig()
    solved_gains, _ = solve_adaptive_lightmix(layers, scfg)

    # Downsample layers once for fast LightMix / StudioStack coordinate search
    h, w = layers.beauty.shape[:2]
    step = max(1, w // eval_scale_width)

    def _ds(a: np.ndarray | None) -> np.ndarray | None:
        return a[::step, ::step].copy() if a is not None else None

    small = StudioLayers(
        beauty=layers.beauty[::step, ::step].copy(),
        lightgroups={k: v[::step, ::step].copy() for k, v in layers.lightgroups.items()},
        ao=_ds(layers.ao),
        diff_col=_ds(layers.diff_col),
        reflect=_ds(layers.reflect),
        trans=_ds(layers.trans),
        mist=_ds(layers.mist),
        depth=_ds(layers.depth),
        crypto_layers=[c[::step, ::step].copy() for c in layers.crypto_layers],
        crypto_manifest=layers.crypto_manifest,
    )

    # Search around the physics-solved LightMix gains & dark-wood recovery EV
    candidates: list[tuple[int, float, StudioStackConfig, dict[str, Any]]] = []
    sky_base = solved_gains.get("LG_Sky", 1.0)
    cove_base = solved_gains.get("LG_CoveLED", 1.0)
    pend_base = solved_gains.get("LG_Pendant", 1.0)
    sun_base = solved_gains.get("LG_Sun", 1.0)

    for sky_mul, art_mul, dw_ev in [
        (1.0, 1.0, scfg.dark_wood_recovery_ev),
        (1.35, 0.72, scfg.dark_wood_recovery_ev + 0.15),
        (1.75, 0.50, scfg.dark_wood_recovery_ev + 0.20),
        (0.85, 1.15, scfg.dark_wood_recovery_ev),
        (1.50, 0.38, scfg.dark_wood_recovery_ev + 0.25),
    ]:
        trial_cfg = StudioStackConfig(
            auto_lightmix=False,
            lightmix_gains={
                "LG_Sky": round(min(3.5, sky_base * sky_mul), 3),
                "LG_Sun": round(sun_base, 3),
                "LG_CoveLED": round(max(0.20, cove_base * art_mul), 3),
                "LG_Pendant": round(max(0.25, pend_base * art_mul), 3),
            },
            ao_strength=scfg.ao_strength,
            dark_wood_recovery_ev=round(dw_ev, 3),
            reflect_pop=scfg.reflect_pop,
            translucency_glow=scfg.translucency_glow,
            atmospheric_depth_strength=scfg.atmospheric_depth_strength,
        )
        lin_sm, tele_sm = compose_studio_stack(small, trial_cfg)
        srgb_sm, _ = process_vfb_array(lin_sm, VFBConfig(auto_exposure=True, saturation=0.86))
        rep_sm = lint_srgb_array(srgb_sm, strict=False)
        sc_sm = evaluate_srgb_array(srgb_sm).total_score
        candidates.append((len(rep_sm.violations), -float(sc_sm), trial_cfg, tele_sm))

    candidates.sort(key=lambda x: (x[0], x[1]))
    best_studio_cfg = candidates[0][2]

    # Compose FULL-RES studio linear HDR & feed into ArchLux VFB evolver
    full_linear, studio_tele = compose_studio_stack(layers, best_studio_cfg)

    tmp_npy = Path(out_png_path).with_suffix(".studio_linear.npy")
    np.save(tmp_npy, full_linear.astype(np.float32))
    try:
        evo_report = evolve_vfb_on_exr(tmp_npy, eval_scale_width=eval_scale_width)
    finally:
        if tmp_npy.exists():
            tmp_npy.unlink()

    champ_vfb = VFBConfig(**evo_report["champion_config"])
    final_srgb, final_vfb_stats = process_vfb_array(full_linear, champ_vfb)
    u8 = np.clip(np.rint(final_srgb * 255.0), 0, 255).astype(np.uint8)
    out_p = Path(out_png_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(u8, mode="RGB").save(out_p, format="PNG", compress_level=4)

    gate_img = lint_srgb_array(final_srgb, label=out_p.name, strict=False)
    gate_alb = (
        lint_black_crush_vs_albedo(final_srgb, layers.diff_col, label=out_p.name, strict=False).to_dict()
        if layers.diff_col is not None
        else None
    )

    result = {
        "exr_path": str(exr_path),
        "out_png": str(out_p),
        "bytes": out_p.stat().st_size,
        "studio_config": best_studio_cfg.to_dict(),
        "studio_telemetry": studio_tele,
        "vfb_config": champ_vfb.to_dict(),
        "vfb_stats": final_vfb_stats,
        "scorecard": evo_report["champion_fullres_scorecard"],
        "gate_image": gate_img.to_dict(),
        "gate_albedo_g12": gate_alb,
        "gate_repair_log": evo_report.get("gate_repair_log", []),
    }
    if report_path is not None:
        rp = Path(report_path)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
