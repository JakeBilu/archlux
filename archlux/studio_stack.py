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

EXTENDED_LIGHTGROUPS: tuple[str, ...] = (
    "LG_Sky",
    "LG_Sun",
    "LG_CoveLED",
    "LG_Pendant",
    "LG_Downlight",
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


@dataclass(frozen=True)
class CryptomatteGroupGrade:
    """Per-material Cryptomatte linear post-grade (strictly energy-bounded)."""

    name: str
    tokens: tuple[str, ...]
    exclude_tokens: tuple[str, ...] = DARK_WOOD_EXCLUDE_TOKENS
    exposure_ev: float = 0.0
    tint_rgb: tuple[float, float, float] = (1.0, 1.0, 1.0)
    shadow_pivot: float = 0.0  # 0.0 = full tonal range; >0 = shadow-tapered dodge
    highlight_protect: float = 1.6

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> CryptomatteGroupGrade:
        tint = raw.get("tint_rgb", (1.0, 1.0, 1.0))
        return cls(
            name=str(raw["name"]),
            tokens=tuple(str(t) for t in raw.get("tokens", ())),
            exclude_tokens=tuple(str(t) for t in raw.get("exclude_tokens", DARK_WOOD_EXCLUDE_TOKENS)),
            exposure_ev=float(raw.get("exposure_ev", 0.0)),
            tint_rgb=(float(tint[0]), float(tint[1]), float(tint[2])),
            shadow_pivot=float(raw.get("shadow_pivot", 0.0)),
            highlight_protect=float(raw.get("highlight_protect", 1.6)),
        )


@dataclass
class StudioStackConfig:
    """Parameters for the ArchLux v0.4.0+ 6-pass linear Studio Masterclass stack."""

    # Pillar 1: Per-room LightMix natural-vs-artificial daylight balance
    auto_lightmix: bool = True
    lightmix_gains: dict[str, float] = field(
        default_factory=lambda: {
            "LG_Sky": 1.0,
            "LG_Sun": 1.0,
            "LG_CoveLED": 1.0,
            "LG_Pendant": 1.0,
            "LG_Downlight": 1.0,
        }
    )
    lightmix_tints: dict[str, tuple[float, float, float]] = field(default_factory=dict)
    max_artificial_to_daylight_ratio: float = 0.44
    deep_room_sky_boost_cap: float = 2.60
    min_accent_gain: float = 0.28
    max_accent_gain: float = 1.15
    wall_warm_rb_limit: float = 0.055
    sun_hotspot_p99_cap: float = 1.65
    sun_hotspot_knee: float = 0.65

    # Pillar 2: Short-range (200mm) AO contact-shadow crevice multiply
    ao_strength: float = 0.10
    ao_highlight_protect_lo: float = 0.55
    ao_highlight_protect_hi: float = 1.35

    # Pillar 3: Cryptomatte material-selective dark-timber / leather shadow recovery & custom group grades
    dark_wood_recovery_ev: float = 0.55
    dark_wood_albedo_min: float = 0.008
    dark_wood_albedo_max: float = 0.18
    dark_wood_shadow_pivot: float = 0.14
    dark_wood_tokens: tuple[str, ...] = DARK_WOOD_MATERIAL_TOKENS
    cryptomatte_group_grades: tuple[CryptomatteGroupGrade, ...] = ()

    # Pillar 4: Grazing specular reflection pop (Reflect Screen blend)
    reflect_pop: float = 0.16
    reflect_peak_rolloff: float = 1.8
    reflect_matte_wall_suppress: float = 0.65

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
    for lg_name in EXTENDED_LIGHTGROUPS:
        for cand in (lg_name, f"Combined_{lg_name}"):
            if cand in layers_map:
                lightgroups[lg_name] = np.maximum(
                    np.nan_to_num(_to_rgb3(layers_map[cand]), nan=0.0, posinf=100.0, neginf=0.0),
                    0.0,
                )
                break
    # Also preserve any additional custom LG_* layers authored in the scene
    for ch_key, ch_arr in layers_map.items():
        norm_key = ch_key[len("Combined_") :] if ch_key.startswith("Combined_LG_") else ch_key
        if norm_key.startswith("LG_") and norm_key not in lightgroups:
            lightgroups[norm_key] = np.maximum(
                np.nan_to_num(_to_rgb3(ch_arr), nan=0.0, posinf=100.0, neginf=0.0),
                0.0,
            )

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


def write_multilayer_exr(
    layers: StudioLayers,
    path: str | Path,
) -> Path:
    """
    Write a `StudioLayers` bundle as a 32-bit float32 ZIP multi-part OpenEXR
    preserving `Beauty`, all `LG_*` lightgroups, `AO`, `DiffCol`, `Reflect`,
    `Trans`, `Mist`, `Depth`, `CryptoMaterial00..02`, and Cryptomatte manifest
    header metadata (IEEE-754 float32 exact, never half-float truncated).
    """
    if OpenEXR is None:
        raise RuntimeError("OpenEXR Python package is required to write multilayer EXRs.")
    out_p = Path(path)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    beauty_header: dict[str, Any] = {
        "name": "Beauty",
        "compression": OpenEXR.ZIP_COMPRESSION,
    }
    if layers.crypto_manifest:
        beauty_header["cryptomatte/archlux/manifest"] = json.dumps(
            layers.crypto_manifest, sort_keys=True
        )

    parts: list[Any] = [
        OpenEXR.Part(
            beauty_header,
            {"Beauty": np.ascontiguousarray(layers.beauty, dtype=np.float32)},
        )
    ]

    for lg_name, lg_arr in layers.lightgroups.items():
        parts.append(
            OpenEXR.Part(
                {"name": lg_name, "compression": OpenEXR.ZIP_COMPRESSION},
                {lg_name: np.ascontiguousarray(lg_arr, dtype=np.float32)},
            )
        )

    optional_passes: list[tuple[str, np.ndarray | None]] = [
        ("AO", layers.ao),
        ("DiffCol", layers.diff_col),
        ("Reflect", layers.reflect),
        ("Trans", layers.trans),
        ("Mist", layers.mist),
        ("Depth", layers.depth),
    ]
    for pname, parr in optional_passes:
        if parr is not None:
            parts.append(
                OpenEXR.Part(
                    {"name": pname, "compression": OpenEXR.ZIP_COMPRESSION},
                    {pname: np.ascontiguousarray(parr, dtype=np.float32)},
                )
            )

    for idx, clayer in enumerate(layers.crypto_layers):
        cname = f"CryptoMaterial{idx:02d}"
        parts.append(
            OpenEXR.Part(
                {"name": cname, "compression": OpenEXR.ZIP_COMPRESSION},
                {cname: np.ascontiguousarray(clayer, dtype=np.float32)},
            )
        )

    with OpenEXR.File(parts) as f:
        f.write(str(out_p))
    return out_p


def soft_compress_sun_hotspot(
    sun_rgb: np.ndarray,
    *,
    cap: float = 1.65,
    knee: float = 0.65,
) -> tuple[np.ndarray, dict[str, float]]:
    """
    Luminance-preserving asymptotic shoulder for localized direct-sun wall hot
    spots (`LG_Sun`) in linear HDR space. Leaves interior sunlight below `cap`
    completely linear (1:1 identity) while smoothly rolling off extreme wall
    sun patches so white plaster does not clip into flat blown-out blocks.
    """
    arr = np.maximum(np.asarray(sun_rgb, dtype=np.float32), 0.0)
    lum = _luma(arr)
    p99_before = float(np.percentile(lum, 99)) if lum.size else 0.0
    max_before = float(np.max(lum)) if lum.size else 0.0
    if cap <= 0.0 or max_before <= cap:
        return arr, {
            "clamped": 0.0,
            "p99_before": round(p99_before, 4),
            "p99_after": round(p99_before, 4),
            "max_before": round(max_before, 4),
            "max_after": round(max_before, 4),
        }

    excess = np.maximum(lum - float(cap), 0.0)
    k = max(float(knee), 0.15)
    new_lum = np.where(
        lum > cap,
        cap + (excess * k) / (excess + k),
        lum,
    ).astype(np.float32)
    scale = np.where(lum > 1e-6, new_lum / np.maximum(lum, 1e-6), 1.0).astype(np.float32)
    out = np.maximum(arr * scale[:, :, None], 0.0).astype(np.float32)
    out_lum = _luma(out)
    return out, {
        "clamped": 1.0,
        "p99_before": round(p99_before, 4),
        "p99_after": round(float(np.percentile(out_lum, 99)), 4),
        "max_before": round(max_before, 4),
        "max_after": round(float(np.max(out_lum)), 4),
    }


def solve_adaptive_lightmix(
    layers: StudioLayers,
    config: StudioStackConfig | None = None,
) -> tuple[dict[str, float], dict[str, Any]]:
    """
    Pillar 1 — Per-Room Dynamic LightMix Solver (v0.6.2).

    Computes room-adaptive gains for `LG_Sky`, `LG_Sun`, `LG_CoveLED`,
    `LG_Pendant`, and `LG_Downlight` (plus preserving any extra custom `LG_*`
    channels) in linear HDR space:
      * Classifies the room lighting regime (`daylit_window_hero`,
        `semi_daylit_deep_room`, `windowless_boutique_zone`, or `passthrough`).
      * Measures interior diffuse radiance of each lightgroup (excluding direct
        emitters > 3.5 linear) and balances warm 3000K accents against natural
        6500K skylight + 4000K neutral ceiling downlights.
      * When `DiffCol` is present, measures actual warm `R - B` cast landed on
        bright neutral walls (`albedo >= 0.45`, low chroma) and solves a
        closed-form trim on `LG_CoveLED` / `LG_Pendant` so walls remain neutral
        white/cream instead of coral/orange (`G6` / `G9b`).
      * Detects localized `LG_Sun` wall hot-spots (`p99 > sun_hotspot_p99_cap`)
        for soft highlight compression without darkening the sunlit room.
    """
    cfg = config or StudioStackConfig()
    all_keys = list(STANDARD_LIGHTGROUPS)
    if "LG_Downlight" in layers.lightgroups or "LG_Downlight" in cfg.lightmix_gains:
        all_keys.append("LG_Downlight")
    for k in layers.lightgroups:
        if k not in all_keys:
            all_keys.append(k)
    gains = {lg: float(cfg.lightmix_gains.get(lg, 1.0)) for lg in all_keys}
    if not layers.lightgroups:
        return gains, {"mode": "no_lightgroups", "room_archetype": "none"}

    def _interior_mean(arr: np.ndarray | None) -> float:
        if arr is None:
            return 0.0
        l = _luma(arr)
        interior = l[l < 3.5]
        return float(np.mean(interior)) if interior.size > 100 else float(np.mean(l))

    lg_sky = layers.lightgroups.get("LG_Sky")
    lg_sun = layers.lightgroups.get("LG_Sun")
    lg_cove = layers.lightgroups.get("LG_CoveLED")
    lg_pend = layers.lightgroups.get("LG_Pendant")
    lg_down = layers.lightgroups.get("LG_Downlight")

    e_sky = _interior_mean(lg_sky)
    e_sun = _interior_mean(lg_sun)
    e_cove = _interior_mean(lg_cove)
    e_pend = _interior_mean(lg_pend)
    e_down = _interior_mean(lg_down)

    e_day = e_sky + e_sun
    e_warm_art = e_cove + e_pend
    e_cool_anchor = e_day + 0.85 * e_down

    # Measure interior sky blue-to-red chromaticity ratio and interior diffuse
    # skylight radiance (using < 1.2 linear interior pixels and preferring neutral
    # DiffCol walls so glowing window glass and warm wood floors do not bias
    # twilight blue-hour detection).
    sky_b_over_r = 1.0
    e_sky_int = 0.0
    if lg_sky is not None:
        sky_l = _luma(lg_sky)
        sky_int = (sky_l > 1e-4) & (sky_l < 1.2)
        if int(np.count_nonzero(sky_int)) > 64:
            e_sky_int = float(np.mean(sky_l[sky_int]))
        sky_sample = sky_int
        if layers.diff_col is not None:
            dc_l_tmp = _luma(layers.diff_col)
            dc_c_tmp = np.max(layers.diff_col, axis=2) - np.min(layers.diff_col, axis=2)
            neutral_sky = sky_int & (dc_l_tmp >= 0.45) & (dc_c_tmp <= 0.10)
            if int(np.count_nonzero(neutral_sky)) > 64:
                sky_sample = neutral_sky
        if int(np.count_nonzero(sky_sample)) > 64:
            r_sky = float(np.mean(lg_sky[:, :, 0][sky_sample]))
            b_sky = float(np.mean(lg_sky[:, :, 2][sky_sample]))
            sky_b_over_r = b_sky / max(r_sky, 1e-5)

    sun_p99 = float(np.percentile(_luma(lg_sun), 99)) if lg_sun is not None else 0.0
    diag: dict[str, Any] = {
        "raw_means": {
            "LG_Sky": round(e_sky, 5),
            "LG_Sun": round(e_sun, 5),
            "LG_CoveLED": round(e_cove, 5),
            "LG_Pendant": round(e_pend, 5),
            "LG_Downlight": round(e_down, 5),
        },
        "raw_art_to_day_ratio": round(e_warm_art / max(e_day, 1e-5), 3),
        "sky_blue_to_red_ratio": round(sky_b_over_r, 3),
        "sky_interior_diffuse_mean": round(e_sky_int, 5),
        "sun_p99_linear": round(sun_p99, 4),
        "sun_hotspot_detected": bool(sun_p99 > cfg.sun_hotspot_p99_cap),
    }

    if not cfg.auto_lightmix:
        diag["mode"] = "manual"
        diag["room_archetype"] = "manual"
        diag["solved_gains"] = dict(gains)
        return gains, diag

    # Classify room lighting archetype & solve baseline linear gains
    is_twilight = (
        e_sun <= 0.005
        and 0.008 <= e_sky_int <= 0.16
        and sky_b_over_r >= 1.25
        and e_warm_art > 1e-4
    )
    if is_twilight:
        archetype = "twilight_blue_hour"
        # Preserve moody cobalt twilight glazing without washing interior plaster cyan-blue
        sky_boost = float(np.clip(0.085 / max(e_sky_int, 0.02), 1.0, 1.35))
        gains["LG_Sky"] = round(sky_boost, 3)
        gains["LG_Sun"] = 1.0

        twilight_anchor = e_sky_int * gains["LG_Sky"] + 0.85 * e_down * gains.get("LG_Downlight", 1.0)
        max_art = twilight_anchor * max(float(cfg.max_artificial_to_daylight_ratio) * 3.0, 1.35)
        if e_warm_art > max_art and e_warm_art > 1e-4:
            art_scale = float(np.clip(max_art / e_warm_art, cfg.min_accent_gain, cfg.max_accent_gain))
            gains["LG_CoveLED"] = round(
                float(np.clip(art_scale * 0.92, cfg.min_accent_gain, cfg.max_accent_gain)), 3
            )
            gains["LG_Pendant"] = round(
                float(np.clip(art_scale * 1.08, cfg.min_accent_gain, cfg.max_accent_gain)), 3
            )
        diag["mode"] = "twilight_blue_hour"
        diag["room_archetype"] = archetype
    elif e_sky >= 0.008 and (e_warm_art > 1e-4 or e_down > 1e-4):
        if e_sky >= 0.11 and e_day >= 0.14:
            archetype = "daylit_window_hero"
            sky_boost = 1.0
        else:
            archetype = "semi_daylit_deep_room"
            sky_boost = float(np.clip(0.16 / max(e_sky, 0.015), 1.0, cfg.deep_room_sky_boost_cap))
        gains["LG_Sky"] = round(sky_boost, 3)

        # Keep sun crisp without blowing out wall patches
        if e_sun > 0.16:
            gains["LG_Sun"] = round(float(np.clip(0.14 / e_sun, 0.55, 1.0)), 3)
        else:
            gains["LG_Sun"] = 1.0

        day_after = e_sky * gains["LG_Sky"] + e_sun * gains["LG_Sun"]
        neutral_after = day_after + 0.85 * e_down * gains.get("LG_Downlight", 1.0)
        max_art = neutral_after * float(cfg.max_artificial_to_daylight_ratio)
        if e_warm_art > max_art and e_warm_art > 1e-4:
            art_scale = float(np.clip(max_art / e_warm_art, cfg.min_accent_gain, cfg.max_accent_gain))
            # Cove LEDs wash walls more directly than pendants -> trim slightly deeper
            gains["LG_CoveLED"] = round(
                float(np.clip(art_scale * 0.90, cfg.min_accent_gain, cfg.max_accent_gain)), 3
            )
            gains["LG_Pendant"] = round(
                float(np.clip(art_scale * 1.05, cfg.min_accent_gain, cfg.max_accent_gain)), 3
            )
        diag["mode"] = "daylit_or_semi_daylit"
        diag["room_archetype"] = archetype
    elif e_warm_art > 1e-4 or e_down > 1e-4:
        # Case B: Deep windowless closet / boutique interior zone
        archetype = "windowless_boutique_zone"
        if e_sky > 1e-4:
            gains["LG_Sky"] = round(float(cfg.deep_room_sky_boost_cap), 3)
        # Boost 4000K neutral ceiling downlight if warm coves overpower neutral task lighting
        if e_down > 1e-4 and e_warm_art > e_down * 1.15:
            dl_boost = float(np.clip((e_warm_art * 0.95) / max(e_down, 0.02), 1.0, 1.85))
            gains["LG_Downlight"] = round(dl_boost, 3)
        # Trim over-hot 3000K shelf/cove strips so timber & walls do not turn coral/yellow
        neutral_anchor = e_sky * gains["LG_Sky"] + e_down * gains.get("LG_Downlight", 1.0)
        if neutral_anchor > 0.02 and e_warm_art > neutral_anchor * 0.78:
            art_scale = float(np.clip((neutral_anchor * 0.72) / e_warm_art, 0.35, 0.90))
            gains["LG_CoveLED"] = round(float(np.clip(art_scale * 0.92, 0.32, 0.90)), 3)
            gains["LG_Pendant"] = round(float(np.clip(art_scale * 1.04, 0.38, 0.95)), 3)
        else:
            if e_cove > 0.25:
                gains["LG_CoveLED"] = round(float(np.clip(0.22 / e_cove, 0.45, 0.85)), 3)
            if e_pend > 0.25:
                gains["LG_Pendant"] = round(float(np.clip(0.24 / e_pend, 0.50, 0.90)), 3)
        diag["mode"] = "deep_windowless_zone"
        diag["room_archetype"] = archetype
    else:
        diag["mode"] = "passthrough"
        diag["room_archetype"] = "passthrough"

    # Closed-form Wall-Chroma Warm-Cast Guard using raw DiffCol neutral-wall mask
    wall_rb_before: float | None = None
    wall_rb_after: float | None = None
    if layers.diff_col is not None and e_warm_art > 1e-4:
        dc = layers.diff_col
        dc_l = _luma(dc)
        dc_chroma = np.max(dc, axis=2) - np.min(dc, axis=2)
        neutral_wall = (dc_l >= 0.45) & (dc_chroma <= 0.10)
        if float(np.mean(neutral_wall)) >= 0.04:
            # Compute current neutral-wall R-B from all solved lightgroups
            def _wall_rb(g_map: dict[str, float]) -> tuple[float, float, float]:
                warm_rb = 0.0
                cool_rb = 0.0
                tot_g = 0.0
                for k, arr in layers.lightgroups.items():
                    gk = float(g_map.get(k, 1.0))
                    rb = float(np.mean((arr[:, :, 0] - arr[:, :, 2])[neutral_wall])) * gk
                    tot_g += float(np.mean(arr[:, :, 1][neutral_wall])) * gk
                    if k in ("LG_CoveLED", "LG_Pendant"):
                        warm_rb += rb
                    else:
                        cool_rb += rb
                return (warm_rb + cool_rb) / max(tot_g, 1e-4), warm_rb / max(tot_g, 1e-4), cool_rb / max(tot_g, 1e-4)

            raw_gains_one = {k: 1.0 for k in all_keys}
            wall_rb_before, _, _ = _wall_rb(raw_gains_one)
            cur_rb, warm_part, cool_part = _wall_rb(gains)
            if cur_rb > cfg.wall_warm_rb_limit and warm_part > 0.01:
                allowed_warm = max(0.015, cfg.wall_warm_rb_limit - cool_part)
                trim = float(np.clip(allowed_warm / warm_part, 0.45, 1.0))
                if lg_cove is not None:
                    gains["LG_CoveLED"] = round(
                        float(np.clip(gains["LG_CoveLED"] * trim, cfg.min_accent_gain, cfg.max_accent_gain)), 3
                    )
                if lg_pend is not None:
                    gains["LG_Pendant"] = round(
                        float(np.clip(gains["LG_Pendant"] * min(1.0, trim * 1.06), cfg.min_accent_gain, cfg.max_accent_gain)), 3
                    )
                cur_rb, _, _ = _wall_rb(gains)
            wall_rb_after = cur_rb

    if wall_rb_before is not None:
        diag["wall_neutral_rb_before"] = round(wall_rb_before, 4)
        diag["wall_neutral_rb_after"] = round(wall_rb_after if wall_rb_after is not None else wall_rb_before, 4)

    e_day_after = e_sky * gains["LG_Sky"] + e_sun * gains["LG_Sun"]
    e_art_after = e_cove * gains["LG_CoveLED"] + e_pend * gains["LG_Pendant"]
    diag["solved_art_to_day_ratio"] = round(e_art_after / max(e_day_after, 1e-5), 3)
    diag["solved_gains"] = dict(gains)
    return gains, diag


def kelvin_shift_multiplier(from_k: float, to_k: float) -> tuple[float, float, float]:
    """
    Compute a luminance-preserving linear RGB multiplier shifting a LightGroup's
    correlated color temperature from `from_k` to `to_k` (e.g. `2700K -> 3100K`
    to turn overly coral cove LEDs into creamy champagne without re-rendering).
    """
    from archlux.lighting import kelvin_to_linear_rgb

    src = np.array(kelvin_to_linear_rgb(float(from_k), normalize="max"), dtype=np.float64)
    dst = np.array(kelvin_to_linear_rgb(float(to_k), normalize="max"), dtype=np.float64)
    ratio = dst / np.maximum(src, 1e-4)
    luma = float(0.2126 * ratio[0] + 0.7152 * ratio[1] + 0.0722 * ratio[2])
    norm = ratio / max(luma, 1e-4)
    return (round(float(norm[0]), 4), round(float(norm[1]), 4), round(float(norm[2]), 4))


def apply_lightmix(
    beauty: np.ndarray,
    lightgroups: dict[str, np.ndarray],
    gains: dict[str, float],
    *,
    tints: dict[str, Sequence[float]] | None = None,
    sun_hotspot_cap: float | None = None,
    sun_hotspot_knee: float = 0.65,
) -> np.ndarray:
    """
    Apply linear LightMix gains & optional per-channel RGB/Kelvin tints to the
    irradiance-separated sharp `beauty` pass:
      `out = max(beauty + sum(gain_k * tint_k * LG_k - LG_k), 0.0)`
    Exact identity when all gains == 1.0 and tints == (1, 1, 1) (and no sun
    hotspot clamp); preserves 100% of raw un-denoised 1px albedo detail.
    """
    out = np.maximum(beauty, 0.0).astype(np.float32, copy=True)
    tint_map = tints or {}
    for name, lg in lightgroups.items():
        g = float(gains.get(name, 1.0))
        t_raw = tint_map.get(name)
        if t_raw is not None and len(t_raw) >= 3:
            t_vec = np.array([float(t_raw[0]), float(t_raw[1]), float(t_raw[2])], dtype=np.float32)
            has_tint = bool(np.max(np.abs(t_vec - 1.0)) > 1e-4)
        else:
            t_vec = np.ones(3, dtype=np.float32)
            has_tint = False

        if name == "LG_Sun" and sun_hotspot_cap is not None and sun_hotspot_cap > 0.0:
            scaled_sun = g * lg * t_vec[None, None, :]
            clamped_sun, info = soft_compress_sun_hotspot(
                scaled_sun, cap=sun_hotspot_cap, knee=sun_hotspot_knee
            )
            if info["clamped"] > 0.5 or abs(g - 1.0) > 1e-4 or has_tint:
                out = out + (clamped_sun - lg)
        elif abs(g - 1.0) > 1e-4 or has_tint:
            out = out + (g * lg * t_vec[None, None, :] - lg)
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
    diff_col: np.ndarray | None = None,
    matte_wall_suppress: float = 0.0,
) -> np.ndarray:
    """
    Pillar 4 — Subtle `CESSENTIAL_Reflect` grazing reflection boost.

    Softly adds luminance-rolled reflection energy (`reflect / (1 + reflect/rolloff)`)
    so oak flooring, honed stone, wet porcelain, walnut tabletops, and brushed brass
    pop without blowing out specular highlights. When ``diff_col`` and
    ``matte_wall_suppress > 0`` are provided, reflection haze on bright low-chroma
    matte plaster walls/ceilings is attenuated while preserving full grazing specular
    pop on dark timber, stone, and glossy/wet surfaces.
    """
    if reflect is None or strength <= 1e-5:
        return linear_rgb.astype(np.float32, copy=False)
    r = np.maximum(reflect, 0.0).astype(np.float32)
    rl = _luma(r)
    roll = 1.0 / (1.0 + rl / max(float(peak_rolloff), 0.2))
    # Screen-like high-luma protection: never push already-bright window pixels
    base_l = _luma(linear_rgb)
    protect = 1.0 / (1.0 + (base_l / 1.4) ** 2.0)
    weight = roll * protect
    if diff_col is not None and matte_wall_suppress > 1e-5:
        dc_l = _luma(diff_col)
        dc_chroma = np.max(diff_col, axis=2) - np.min(diff_col, axis=2)
        l_ramp = np.clip((dc_l - 0.54) / 0.08, 0.0, 1.0)
        c_ramp = 1.0 - np.clip((dc_chroma - 0.06) / 0.05, 0.0, 1.0)
        matte_mask = l_ramp * c_ramp
        weight = weight * (1.0 - float(np.clip(matte_wall_suppress, 0.0, 1.0)) * matte_mask)
    return np.maximum(linear_rgb + float(strength) * r * weight[:, :, None], 0.0).astype(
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
    Run the full 6-pass linear ArchLux Studio Masterclass post-stack:
      1. Adaptive Per-Room LightMix (`LG_Sky / LG_Sun / LG_CoveLED / LG_Pendant / LG_Downlight`)
         + localized `LG_Sun` wall hot-spot soft shoulder
      2. Short-range `AO` contact crevice multiply (`~10%`, highlight-masked)
      3. `Cryptomatte` material-selective dark-wood / leather shadow recovery
      4. `Reflect` grazing specular pop
      5. `Trans` foliage / sheer / shade backlight glow
      6. `Z-Depth / Mist` subtle aerial perspective (>5.5m)

    Returns `(composited_linear_rgb, telemetry_dict)`.
    """
    cfg = config or StudioStackConfig()
    gains, lm_diag = solve_adaptive_lightmix(layers, cfg)

    sun_cap = cfg.sun_hotspot_p99_cap if cfg.sun_hotspot_p99_cap > 0.0 else None
    rgb = apply_lightmix(
        layers.beauty,
        layers.lightgroups,
        gains,
        tints=cfg.lightmix_tints,
        sun_hotspot_cap=sun_cap,
        sun_hotspot_knee=cfg.sun_hotspot_knee,
    )
    rgb = apply_ao_contact_multiply(
        rgb,
        layers.ao,
        strength=cfg.ao_strength,
        highlight_protect_lo=cfg.ao_highlight_protect_lo,
        highlight_protect_hi=cfg.ao_highlight_protect_hi,
    )

    dw_mask, dw_mats = select_dark_wood_mask(layers, cfg)
    dw_luma_before = float(np.mean(_luma(rgb)[dw_mask > 0.5])) if (dw_mask is not None and np.any(dw_mask > 0.5)) else 0.0
    rgb = apply_cryptomatte_dark_wood_recovery(
        rgb,
        dw_mask,
        recovery_ev=cfg.dark_wood_recovery_ev,
        shadow_pivot=cfg.dark_wood_shadow_pivot,
    )
    dw_luma_after = float(np.mean(_luma(rgb)[dw_mask > 0.5])) if (dw_mask is not None and np.any(dw_mask > 0.5)) else 0.0

    group_grade_tele: list[dict[str, Any]] = []
    if cfg.cryptomatte_group_grades:
        rgb, group_grade_tele = apply_cryptomatte_group_grades(rgb, layers, cfg.cryptomatte_group_grades)

    rgb = apply_reflection_pop(
        rgb,
        layers.reflect,
        strength=cfg.reflect_pop,
        peak_rolloff=cfg.reflect_peak_rolloff,
        diff_col=layers.diff_col,
        matte_wall_suppress=cfg.reflect_matte_wall_suppress,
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
        "sun_hotspot_cap": cfg.sun_hotspot_p99_cap,
        "ao_applied": layers.ao is not None and cfg.ao_strength > 1e-5,
        "ao_strength": cfg.ao_strength,
        "dark_wood_materials_selected": dw_mats,
        "dark_wood_mask_coverage_pct": round(float(np.mean(dw_mask > 0.1) * 100.0), 2)
        if dw_mask is not None
        else 0.0,
        "dark_wood_recovery_ev": cfg.dark_wood_recovery_ev,
        "dark_wood_lift_ratio": round(dw_luma_after / max(dw_luma_before, 1e-5), 3)
        if dw_luma_before > 1e-5
        else 1.0,
        "cryptomatte_group_grades": group_grade_tele,
        "reflect_pop_applied": layers.reflect is not None and cfg.reflect_pop > 1e-5,
        "reflect_matte_wall_suppress": cfg.reflect_matte_wall_suppress,
        "translucency_applied": layers.trans is not None and cfg.translucency_glow > 1e-5,
        "atmospheric_depth_applied": (layers.mist is not None or layers.depth is not None)
        and cfg.atmospheric_depth_strength > 1e-5,
    }
    return rgb, telemetry


def compose_studio_stack_ablation(
    layers: StudioLayers,
    config: StudioStackConfig | None = None,
) -> dict[str, dict[str, Any]]:
    """
    Run progressive stage-by-stage ablation across the 6 linear Studio Stack
    passes and measure exact linear + sRGB VFB metrics after each stage:
      `0_raw_beauty` -> `1_lightmix` -> `2_ao` -> `3_cryptomatte_wood`
      -> `4_reflect` -> `5_translucency` -> `6_atmospheric_depth`.
    """
    from archlux.evolver import evaluate_srgb_array
    from archlux.lint_gate import lint_srgb_array
    from archlux.vfb import VFBConfig, process_vfb_array

    cfg = config or StudioStackConfig()
    gains, _ = solve_adaptive_lightmix(layers, cfg)
    dw_mask, _ = select_dark_wood_mask(layers, cfg)

    stages: list[tuple[str, np.ndarray]] = []
    cur = np.maximum(layers.beauty, 0.0).astype(np.float32, copy=True)
    stages.append(("0_raw_beauty", cur))

    sun_cap = cfg.sun_hotspot_p99_cap if cfg.sun_hotspot_p99_cap > 0.0 else None
    cur = apply_lightmix(
        cur,
        layers.lightgroups,
        gains,
        tints=cfg.lightmix_tints,
        sun_hotspot_cap=sun_cap,
        sun_hotspot_knee=cfg.sun_hotspot_knee,
    )
    stages.append(("1_lightmix", cur))

    cur = apply_ao_contact_multiply(
        cur,
        layers.ao,
        strength=cfg.ao_strength,
        highlight_protect_lo=cfg.ao_highlight_protect_lo,
        highlight_protect_hi=cfg.ao_highlight_protect_hi,
    )
    stages.append(("2_ao", cur))

    cur = apply_cryptomatte_dark_wood_recovery(
        cur,
        dw_mask,
        recovery_ev=cfg.dark_wood_recovery_ev,
        shadow_pivot=cfg.dark_wood_shadow_pivot,
    )
    stages.append(("3_cryptomatte_wood", cur))

    cur = apply_reflection_pop(
        cur,
        layers.reflect,
        strength=cfg.reflect_pop,
        peak_rolloff=cfg.reflect_peak_rolloff,
        diff_col=layers.diff_col,
        matte_wall_suppress=cfg.reflect_matte_wall_suppress,
    )
    stages.append(("4_reflect", cur))

    cur = apply_translucency_glow(
        cur,
        layers.trans,
        strength=cfg.translucency_glow,
        peak_rolloff=cfg.translucency_peak_rolloff,
    )
    stages.append(("5_translucency", cur))

    cur = apply_atmospheric_depth(
        cur,
        mist=layers.mist,
        depth=layers.depth,
        strength=cfg.atmospheric_depth_strength,
        start_m=cfg.atmospheric_depth_start_m,
        end_m=cfg.atmospheric_depth_end_m,
        tint=cfg.atmospheric_tint,
    )
    stages.append(("6_atmospheric_depth", cur))

    out: dict[str, dict[str, Any]] = {}
    vfb_cfg = VFBConfig(auto_exposure=True, saturation=0.86)
    for name, lin in stages:
        lum = _luma(lin)
        srgb, _ = process_vfb_array(lin, vfb_cfg)
        sc = evaluate_srgb_array(srgb)
        rep = lint_srgb_array(srgb, label=name, strict=False)
        out[name] = {
            "linear_mean_luma": round(float(np.mean(lum)), 5),
            "linear_p99_luma": round(float(np.percentile(lum, 99)), 4),
            "srgb_score": round(float(sc.total_score), 2),
            "gate_violations": len(rep.violations),
            "gate_codes": [v.code for v in rep.violations],
        }
    return out


def summarize_ablation_attribution(
    ablation: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """
    Compute per-pass marginal score & gate-violation attribution across the
    progressive linear Studio Stack ablation stages (`0_raw_beauty` ->
    `6_atmospheric_depth`).
    """
    names = list(ablation.keys())
    if len(names) < 2:
        raise ValueError("ablation must contain at least 2 stages")

    passes: list[dict[str, Any]] = []
    for prev_name, cur_name in zip(names[:-1], names[1:]):
        prev = ablation[prev_name]
        cur = ablation[cur_name]
        s_prev = float(prev["srgb_score"])
        s_cur = float(cur["srgb_score"])
        v_prev = int(prev["gate_violations"])
        v_cur = int(cur["gate_violations"])
        l_prev = float(prev.get("linear_mean_luma", 0.0))
        l_cur = float(cur.get("linear_mean_luma", 0.0))
        passes.append(
            {
                "stage": cur_name,
                "from_stage": prev_name,
                "srgb_score_before": round(s_prev, 2),
                "srgb_score_after": round(s_cur, 2),
                "delta_score": round(s_cur - s_prev, 2),
                "violations_before": v_prev,
                "violations_after": v_cur,
                "delta_violations": v_cur - v_prev,
                "luma_ratio": round(l_cur / max(l_prev, 1e-6), 4) if l_prev > 1e-6 else 1.0,
            }
        )

    best_pass = max(passes, key=lambda p: (p["delta_score"], -p["delta_violations"]))
    base_score = float(ablation[names[0]]["srgb_score"])
    final_score = float(ablation[names[-1]]["srgb_score"])
    base_v = int(ablation[names[0]]["gate_violations"])
    final_v = int(ablation[names[-1]]["gate_violations"])
    return {
        "baseline_stage": names[0],
        "final_stage": names[-1],
        "baseline_score": round(base_score, 2),
        "final_score": round(final_score, 2),
        "total_delta_score": round(final_score - base_score, 2),
        "total_delta_violations": final_v - base_v,
        "dominant_positive_pass": best_pass["stage"],
        "passes": passes,
    }


def evolve_studio_multilayer_exr(
    exr_path: str | Path,
    out_png_path: str | Path,
    *,
    report_path: str | Path | None = None,
    base_studio_config: StudioStackConfig | None = None,
    eval_scale_width: int = 960,
) -> dict[str, Any]:
    """
    Closed-loop Studio Masterclass optimizer on a Multi-Layer EXR:
      * Runs adaptive LightMix + 2-stage coordinate search over LightMix gains,
        dark-wood Cryptomatte recovery EV, AO strength, Reflect pop, and
        Translucency glow in linear HDR space
      * Feeds best studio-composed linear HDR into `evolve_vfb_on_exr` (incl. G5–G12 gate repair)
      * Verifies final full-res deliverable with `lint_srgb_array` (G5–G12),
        albedo-aware `lint_black_crush_vs_albedo` (`DiffCol`), and `G21` multipass audit.
    """
    from PIL import Image
    from archlux.evolver import evaluate_srgb_array, evolve_vfb_on_exr
    from archlux.lint_gate import lint_black_crush_vs_albedo, lint_srgb_array, lint_studio_layers
    from archlux.vfb import VFBConfig, process_vfb_array

    layers = load_multilayer_exr(exr_path)
    gate_g21 = lint_studio_layers(layers, label=Path(exr_path).name, strict=False)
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

    def _score_cfg(cfg_try: StudioStackConfig) -> tuple[int, float, StudioStackConfig, dict[str, Any]]:
        lin_sm, tele_sm = compose_studio_stack(small, cfg_try)
        srgb_sm, _ = process_vfb_array(lin_sm, VFBConfig(auto_exposure=True, saturation=0.86))
        rep_sm = lint_srgb_array(srgb_sm, strict=False)
        sc_sm = evaluate_srgb_array(srgb_sm).total_score
        return (len(rep_sm.violations), -float(sc_sm), cfg_try, tele_sm)

    # Stage 1: LightMix + dark-wood recovery sweep around physics-solved anchor
    candidates: list[tuple[int, float, StudioStackConfig, dict[str, Any]]] = []
    sky_base = solved_gains.get("LG_Sky", 1.0)
    cove_base = solved_gains.get("LG_CoveLED", 1.0)
    pend_base = solved_gains.get("LG_Pendant", 1.0)
    sun_base = solved_gains.get("LG_Sun", 1.0)
    down_base = solved_gains.get("LG_Downlight", 1.0)

    for sky_mul, art_mul, dw_ev in [
        (1.0, 1.0, scfg.dark_wood_recovery_ev),
        (1.35, 0.72, scfg.dark_wood_recovery_ev + 0.15),
        (1.75, 0.50, scfg.dark_wood_recovery_ev + 0.20),
        (0.85, 1.15, scfg.dark_wood_recovery_ev),
        (1.50, 0.38, scfg.dark_wood_recovery_ev + 0.25),
        (1.15, 0.85, scfg.dark_wood_recovery_ev + 0.10),
    ]:
        gains_try = dict(solved_gains)
        gains_try["LG_Sky"] = round(min(3.5, sky_base * sky_mul), 3)
        gains_try["LG_Sun"] = round(sun_base, 3)
        gains_try["LG_CoveLED"] = round(max(0.20, cove_base * art_mul), 3)
        gains_try["LG_Pendant"] = round(max(0.25, pend_base * art_mul), 3)
        if "LG_Downlight" in gains_try:
            gains_try["LG_Downlight"] = round(down_base, 3)

        trial_cfg = StudioStackConfig(
            auto_lightmix=False,
            lightmix_gains=gains_try,
            ao_strength=scfg.ao_strength,
            dark_wood_recovery_ev=round(dw_ev, 3),
            reflect_pop=scfg.reflect_pop,
            translucency_glow=scfg.translucency_glow,
            atmospheric_depth_strength=scfg.atmospheric_depth_strength,
            sun_hotspot_p99_cap=scfg.sun_hotspot_p99_cap,
            sun_hotspot_knee=scfg.sun_hotspot_knee,
        )
        candidates.append(_score_cfg(trial_cfg))

    candidates.sort(key=lambda x: (x[0], x[1]))
    best_tuple = candidates[0]
    best_studio_cfg = best_tuple[2]

    # Stage 2: Post-stack coordinate refinement on AO / Reflect / Translucency
    for ao_s, refl_s, trans_s in [
        (0.08, 0.12, 0.14),
        (0.12, 0.20, 0.20),
        (0.14, 0.16, 0.22),
    ]:
        refine_cfg = StudioStackConfig(
            auto_lightmix=False,
            lightmix_gains=dict(best_studio_cfg.lightmix_gains),
            ao_strength=ao_s,
            dark_wood_recovery_ev=best_studio_cfg.dark_wood_recovery_ev,
            reflect_pop=refl_s,
            translucency_glow=trans_s,
            atmospheric_depth_strength=best_studio_cfg.atmospheric_depth_strength,
            sun_hotspot_p99_cap=best_studio_cfg.sun_hotspot_p99_cap,
            sun_hotspot_knee=best_studio_cfg.sun_hotspot_knee,
        )
        scored = _score_cfg(refine_cfg)
        if (scored[0], scored[1]) < (best_tuple[0], best_tuple[1]):
            best_tuple = scored
            best_studio_cfg = scored[2]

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
        "gate_g21_multipass": gate_g21.to_dict(),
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


def solve_multi_room_batch(
    scenes: dict[str, StudioLayers],
    config: StudioStackConfig | None = None,
    *,
    target_midtone_clamp: tuple[float, float] = (0.16, 0.28),
    max_ev_correction: float = 1.25,
) -> dict[str, Any]:
    """
    Cross-room batch consistency solver for multi-room architectural deliverables
    (e.g., an 8-room residence proposal book).

    Solves per-room LightMix independently, measures each room's interior median
    linear radiance before and after LightMix, and derives a shared project-wide
    target exposure anchor (`shared_target_midtone_linear`) plus bounded per-room
    `exposure_ev_offset` values so consecutive proposal pages share consistent
    brightness and neutral ceiling/wall balance across daylit, semi-daylit, and
    windowless rooms.
    """
    if not scenes:
        raise ValueError("scenes must contain at least one room")
    cfg = config or StudioStackConfig()

    def _interior_median(rgb: np.ndarray) -> float:
        l = _luma(rgb)
        valid = l[(l > 0.004) & (l < 2.5)]
        return float(np.median(valid)) if valid.size > 64 else float(np.median(l))

    raw_medians: dict[str, float] = {}
    post_medians: dict[str, float] = {}
    per_room: dict[str, dict[str, Any]] = {}

    for room_id, layers in scenes.items():
        raw_med = _interior_median(layers.beauty)
        raw_medians[room_id] = raw_med

        gains, lm_diag = solve_adaptive_lightmix(layers, cfg)
        room_cfg = StudioStackConfig(
            auto_lightmix=False,
            lightmix_gains=dict(gains),
            lightmix_tints=dict(cfg.lightmix_tints),
            ao_strength=cfg.ao_strength,
            dark_wood_recovery_ev=cfg.dark_wood_recovery_ev,
            reflect_pop=cfg.reflect_pop,
            reflect_matte_wall_suppress=cfg.reflect_matte_wall_suppress,
            translucency_glow=cfg.translucency_glow,
            atmospheric_depth_strength=cfg.atmospheric_depth_strength,
            sun_hotspot_p99_cap=cfg.sun_hotspot_p99_cap,
            sun_hotspot_knee=cfg.sun_hotspot_knee,
        )
        comp_lin, tele = compose_studio_stack(layers, room_cfg)
        post_med = _interior_median(comp_lin)
        post_medians[room_id] = post_med
        per_room[room_id] = {
            "room_archetype": lm_diag.get("room_archetype", "unknown"),
            "raw_median_linear": round(raw_med, 5),
            "post_stack_median_linear": round(post_med, 5),
            "solved_gains": dict(gains),
            "wall_neutral_rb_before": lm_diag.get("wall_neutral_rb_before"),
            "wall_neutral_rb_after": lm_diag.get("wall_neutral_rb_after"),
            "dark_wood_lift_ratio": tele.get("dark_wood_lift_ratio", 1.0),
            "studio_config": room_cfg.to_dict(),
        }

    lo_t, hi_t = float(target_midtone_clamp[0]), float(target_midtone_clamp[1])
    shared_target = float(np.clip(np.median(list(post_medians.values())), lo_t, hi_t))

    aligned_medians: list[float] = []
    for room_id, info in per_room.items():
        med = post_medians[room_id]
        ev = float(np.clip(math.log2(shared_target / max(med, 1e-4)), -max_ev_correction, max_ev_correction))
        aligned_med = med * (2.0 ** ev)
        aligned_medians.append(aligned_med)
        info["exposure_ev_offset"] = round(ev, 3)
        info["aligned_median_linear"] = round(aligned_med, 5)

    def _ev_spread(vals: Sequence[float]) -> float:
        safe = [max(float(v), 1e-4) for v in vals]
        return round(float(math.log2(max(safe) / min(safe))), 3) if len(safe) >= 2 else 0.0

    return {
        "room_count": len(scenes),
        "shared_target_midtone_linear": round(shared_target, 5),
        "exposure_spread_ev_before": _ev_spread(list(raw_medians.values())),
        "exposure_spread_ev_post_stack": _ev_spread(list(post_medians.values())),
        "exposure_spread_ev_after_batch": _ev_spread(aligned_medians),
        "rooms": per_room,
    }


def apply_cryptomatte_group_grades(
    linear_rgb: np.ndarray,
    layers: StudioLayers,
    grades: Sequence[CryptomatteGroupGrade],
) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """
    Apply per-material Cryptomatte linear grades (e.g., separate timber shadow
    lift, brushed brass highlight sheen, or plaster white-balance lock) with
    highlight protection so glossy peaks never blow out.
    """
    out = np.maximum(linear_rgb, 0.0).astype(np.float32, copy=True)
    report: list[dict[str, Any]] = []
    if not grades or not layers.crypto_layers or not layers.crypto_manifest:
        return out, report

    for g in grades:
        matched: list[str] = []
        for mat_name in sorted(layers.crypto_manifest.keys()):
            low = mat_name.lower()
            if any(ex.lower() in low for ex in g.exclude_tokens):
                continue
            if any(tok.lower() in low for tok in g.tokens):
                matched.append(mat_name)
        if not matched:
            report.append({"name": g.name, "matched_materials": [], "coverage_pct": 0.0, "applied": False})
            continue

        mask = extract_cryptomatte_mask(layers.crypto_layers, layers.crypto_manifest, matched)
        if mask is None or float(np.max(mask)) <= 1e-4:
            report.append({"name": g.name, "matched_materials": matched, "coverage_pct": 0.0, "applied": False})
            continue

        lum = _luma(out)
        weight = np.clip(mask, 0.0, 1.0).astype(np.float32)
        if g.shadow_pivot > 1e-4:
            shadow_w = 1.0 / (1.0 + (lum / float(g.shadow_pivot)) ** 2)
            weight = weight * shadow_w.astype(np.float32)
        if g.highlight_protect > 1e-4:
            hi_w = 1.0 / (1.0 + (lum / float(g.highlight_protect)) ** 3)
            weight = weight * hi_w.astype(np.float32)

        gain = float(2.0 ** float(g.exposure_ev))
        t_vec = np.array(g.tint_rgb, dtype=np.float32)
        t_lum = max(0.2126 * float(t_vec[0]) + 0.7152 * float(t_vec[1]) + 0.0722 * float(t_vec[2]), 1e-4)
        t_norm = t_vec / t_lum
        mul = 1.0 + weight[:, :, None] * (gain * t_norm[None, None, :] - 1.0)
        out = np.maximum(out * mul, 0.0).astype(np.float32)
        report.append(
            {
                "name": g.name,
                "matched_materials": matched,
                "coverage_pct": round(float(np.mean(mask > 0.1) * 100.0), 2),
                "exposure_ev": round(float(g.exposure_ev), 3),
                "applied": True,
            }
        )
    return out, report


def _linear_rgb_to_cie_uv(rgb_mean: Sequence[float]) -> tuple[float, float]:
    """Convert Rec.709 linear RGB triplet to CIE 1976 ``(u', v')`` chromaticity."""
    r = max(float(rgb_mean[0]), 0.0)
    g = max(float(rgb_mean[1]), 0.0)
    b = max(float(rgb_mean[2]), 0.0)
    x = 0.4124564 * r + 0.3575761 * g + 0.1804375 * b
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = 0.0193339 * r + 0.1191920 * g + 0.9503041 * b
    denom = max(x + 15.0 * y + 3.0 * z, 1e-8)
    return (4.0 * x / denom, 9.0 * y / denom)


def _measure_neutral_wall_uv(
    linear_rgb: np.ndarray,
    diff_col: np.ndarray | None = None,
) -> tuple[float, float]:
    """Estimate neutral interior surface CIE 1976 ``(u', v')`` chromaticity."""
    lum = _luma(linear_rgb)
    if diff_col is not None:
        d_max = np.max(diff_col, axis=-1)
        d_min = np.min(diff_col, axis=-1)
        d_sat = (d_max - d_min) / np.maximum(d_max, 1e-4)
        d_lum = _luma(diff_col)
        mask = (d_lum > 0.35) & (d_sat < 0.18) & (lum > 0.01) & (lum < 3.0)
    else:
        c_max = np.max(linear_rgb, axis=-1)
        c_min = np.min(linear_rgb, axis=-1)
        sat = (c_max - c_min) / np.maximum(c_max, 1e-4)
        mask = (lum > 0.02) & (lum < 1.8) & (sat < 0.35)

    if int(np.sum(mask)) >= 32:
        med_rgb = [float(np.median(linear_rgb[:, :, c][mask])) for c in range(3)]
    else:
        med_rgb = [float(np.median(linear_rgb[:, :, c])) for c in range(3)]
    return _linear_rgb_to_cie_uv(med_rgb)


@dataclass(frozen=True)
class LightMixKeyframe:
    """Single time-of-day anchor in a temporal LightMix progression."""

    time_label: str
    t_norm: float  # normalized timeline position in [0.0, 1.0]
    gains: dict[str, float]
    cove_kelvin: float = 3050.0
    sun_kelvin: float = 5500.0
    exposure_ev: float = 0.0
    ao_strength: float = 0.10
    dark_wood_recovery_ev: float = 0.55

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> LightMixKeyframe:
        return cls(
            time_label=str(raw.get("time_label", "T")),
            t_norm=float(raw["t_norm"]),
            gains={str(k): float(v) for k, v in dict(raw.get("gains", {})).items()},
            cove_kelvin=float(raw.get("cove_kelvin", 3050.0)),
            sun_kelvin=float(raw.get("sun_kelvin", 5500.0)),
            exposure_ev=float(raw.get("exposure_ev", 0.0)),
            ao_strength=float(raw.get("ao_strength", 0.10)),
            dark_wood_recovery_ev=float(raw.get("dark_wood_recovery_ev", 0.55)),
        )


def build_day_to_evening_lightmix_keyframes(
    anchor_gains: dict[str, float] | None = None,
) -> list[LightMixKeyframe]:
    """
    4-keyframe architectural Day -> Golden Hour -> Blue-Hour Dusk -> Warm Evening
    LightMix progression scaled cleanly around a room's physics-solved gains.
    """
    base = dict(anchor_gains or {"LG_Sky": 1.0, "LG_Sun": 1.0, "LG_CoveLED": 0.65, "LG_Pendant": 0.70, "LG_Downlight": 0.85})
    sky0 = float(base.get("LG_Sky", 1.0))
    sun0 = float(base.get("LG_Sun", 1.0))
    cove0 = float(base.get("LG_CoveLED", 0.65))
    pend0 = float(base.get("LG_Pendant", 0.70))
    down0 = float(base.get("LG_Downlight", 0.85))
    return [
        LightMixKeyframe(
            time_label="10:00 Morning Airy",
            t_norm=0.0,
            gains={
                "LG_Sky": round(sky0 * 1.10, 3),
                "LG_Sun": round(sun0 * 0.95, 3),
                "LG_CoveLED": round(cove0 * 0.75, 3),
                "LG_Pendant": round(pend0 * 0.75, 3),
                "LG_Downlight": round(down0 * 0.85, 3),
            },
            cove_kelvin=3100.0,
            sun_kelvin=5600.0,
            ao_strength=0.10,
            dark_wood_recovery_ev=0.55,
        ),
        LightMixKeyframe(
            time_label="16:45 Golden Oblique",
            t_norm=0.35,
            gains={
                "LG_Sky": round(sky0 * 0.95, 3),
                "LG_Sun": round(sun0 * 1.08, 3),
                "LG_CoveLED": round(cove0 * 0.90, 3),
                "LG_Pendant": round(pend0 * 0.92, 3),
                "LG_Downlight": round(down0 * 0.90, 3),
            },
            cove_kelvin=3050.0,
            sun_kelvin=5200.0,
            ao_strength=0.10,
            dark_wood_recovery_ev=0.58,
        ),
        LightMixKeyframe(
            time_label="19:05 Blue-Hour Dusk",
            t_norm=0.70,
            gains={
                "LG_Sky": round(sky0 * 0.78, 3),
                "LG_Sun": round(sun0 * 0.55, 3),
                "LG_CoveLED": round(cove0 * 1.02, 3),
                "LG_Pendant": round(pend0 * 1.05, 3),
                "LG_Downlight": round(down0 * 0.95, 3),
            },
            cove_kelvin=3000.0,
            sun_kelvin=4800.0,
            ao_strength=0.11,
            dark_wood_recovery_ev=0.60,
        ),
        LightMixKeyframe(
            time_label="21:15 Champagne Evening",
            t_norm=1.0,
            gains={
                "LG_Sky": round(sky0 * 0.65, 3),
                "LG_Sun": round(sun0 * 0.30, 3),
                "LG_CoveLED": round(cove0 * 1.08, 3),
                "LG_Pendant": round(pend0 * 1.12, 3),
                "LG_Downlight": round(down0 * 1.00, 3),
            },
            cove_kelvin=2950.0,
            sun_kelvin=4600.0,
            ao_strength=0.11,
            dark_wood_recovery_ev=0.62,
        ),
    ]


def _ease_weight(u: float, easing: str) -> float:
    uc = max(0.0, min(1.0, float(u)))
    if easing == "linear":
        return uc
    # C2 minimum-jerk polynomial (zero 1st & 2nd derivative at keyframe anchors)
    return uc * uc * uc * (10.0 + uc * (-15.0 + 6.0 * uc))


def interpolate_lightmix_timeline(
    keyframes: Sequence[LightMixKeyframe],
    num_frames: int = 9,
    *,
    easing: str = "minimum_jerk",
) -> list[LightMixKeyframe]:
    """Interpolate a sorted sequence of ``LightMixKeyframe`` anchors into ``num_frames`` frames."""
    if len(keyframes) < 2:
        raise ValueError("keyframes must contain at least 2 anchors")
    if num_frames < 2:
        raise ValueError("num_frames must be >= 2")
    ordered = sorted(keyframes, key=lambda k: k.t_norm)
    all_keys = sorted({k for kf in ordered for k in kf.gains.keys()})

    out: list[LightMixKeyframe] = []
    for idx in range(num_frames):
        t = idx / float(num_frames - 1)
        seg_a = ordered[0]
        seg_b = ordered[-1]
        for a, b in zip(ordered, ordered[1:]):
            if a.t_norm <= t <= b.t_norm + 1e-9:
                seg_a, seg_b = a, b
                break
        span = max(seg_b.t_norm - seg_a.t_norm, 1e-6)
        w = _ease_weight((t - seg_a.t_norm) / span, easing)
        gains = {
            k: round((1.0 - w) * float(seg_a.gains.get(k, 1.0)) + w * float(seg_b.gains.get(k, 1.0)), 4)
            for k in all_keys
        }
        out.append(
            LightMixKeyframe(
                time_label=f"F{idx:02d} ({t:.2f})",
                t_norm=round(t, 4),
                gains=gains,
                cove_kelvin=round((1.0 - w) * seg_a.cove_kelvin + w * seg_b.cove_kelvin, 1),
                sun_kelvin=round((1.0 - w) * seg_a.sun_kelvin + w * seg_b.sun_kelvin, 1),
                exposure_ev=round((1.0 - w) * seg_a.exposure_ev + w * seg_b.exposure_ev, 4),
                ao_strength=round((1.0 - w) * seg_a.ao_strength + w * seg_b.ao_strength, 4),
                dark_wood_recovery_ev=round((1.0 - w) * seg_a.dark_wood_recovery_ev + w * seg_b.dark_wood_recovery_ev, 4),
            )
        )
    return out


def render_lightmix_timeline(
    layers: StudioLayers,
    keyframes: Sequence[LightMixKeyframe] | None = None,
    *,
    num_frames: int = 5,
    base_config: StudioStackConfig | None = None,
    vfb_config: Any = None,
    easing: str = "minimum_jerk",
    audit_optical_gates: bool = True,
) -> dict[str, Any]:
    """
    Evaluate a temporal LightMix progression in float32 linear HDR + ACES 2.0 VFB,
    measuring frame-to-frame exposure continuity (``max_frame_ev_step``), CIE 1976
    ``(u', v')`` white-balance smoothness (``max_frame_uv_step``), and per-frame
    ``G5–G12`` optical gate compliance.
    """
    from archlux.lint_gate import lint_srgb_array
    from archlux.vfb import VFBConfig, process_vfb_array

    bcfg = base_config or StudioStackConfig()
    if keyframes is None:
        solved_gains, _ = solve_adaptive_lightmix(layers, bcfg)
        keyframes = build_day_to_evening_lightmix_keyframes(solved_gains)

    frames = interpolate_lightmix_timeline(keyframes, num_frames=num_frames, easing=easing)
    vcfg_base = vfb_config or VFBConfig(auto_exposure=True, saturation=0.86)

    frame_records: list[dict[str, Any]] = []
    prev_med: float | None = None
    prev_uv: tuple[float, float] | None = None
    max_ev_step = 0.0
    max_uv_step = 0.0
    total_opt_violations = 0
    all_finite = True

    for idx, kf in enumerate(frames):
        tints = dict(bcfg.lightmix_tints)
        if abs(kf.cove_kelvin - 3000.0) > 1.0:
            tints["LG_CoveLED"] = kelvin_shift_multiplier(3000.0, kf.cove_kelvin)
        if abs(kf.sun_kelvin - 5500.0) > 1.0:
            tints["LG_Sun"] = kelvin_shift_multiplier(5500.0, kf.sun_kelvin)

        fcfg = StudioStackConfig(
            auto_lightmix=False,
            lightmix_gains=dict(kf.gains),
            lightmix_tints=tints,
            ao_strength=kf.ao_strength,
            dark_wood_recovery_ev=kf.dark_wood_recovery_ev,
            cryptomatte_group_grades=bcfg.cryptomatte_group_grades,
            reflect_pop=bcfg.reflect_pop,
            reflect_matte_wall_suppress=bcfg.reflect_matte_wall_suppress,
            translucency_glow=bcfg.translucency_glow,
            atmospheric_depth_strength=bcfg.atmospheric_depth_strength,
            sun_hotspot_p99_cap=bcfg.sun_hotspot_p99_cap,
            sun_hotspot_knee=bcfg.sun_hotspot_knee,
        )
        lin, _ = compose_studio_stack(layers, fcfg)
        if not bool(np.all(np.isfinite(lin))):
            all_finite = False
        lum = _luma(lin)
        valid = lum[(lum > 0.004) & (lum < 2.5)]
        med = float(np.median(valid)) if valid.size > 64 else max(float(np.median(lum)), 1e-4)
        uv = _measure_neutral_wall_uv(lin, layers.diff_col)

        step_ev = 0.0 if prev_med is None else abs(math.log2(max(med, 1e-4) / max(prev_med, 1e-4)))
        step_uv = 0.0 if prev_uv is None else math.hypot(uv[0] - prev_uv[0], uv[1] - prev_uv[1])
        max_ev_step = max(max_ev_step, step_ev)
        max_uv_step = max(max_uv_step, step_uv)
        prev_med = med
        prev_uv = uv

        v_codes: list[str] = []
        if audit_optical_gates:
            fvfb = VFBConfig(
                exposure_ev=vcfg_base.exposure_ev + kf.exposure_ev,
                auto_exposure=vcfg_base.auto_exposure,
                saturation=vcfg_base.saturation,
            )
            srgb, _ = process_vfb_array(lin, fvfb)
            rep = lint_srgb_array(srgb, label=kf.time_label, strict=False)
            v_codes = [v.code for v in rep.violations]
            total_opt_violations += len(v_codes)

        frame_records.append(
            {
                "frame_index": idx,
                "time_label": kf.time_label,
                "t_norm": kf.t_norm,
                "cove_kelvin": kf.cove_kelvin,
                "sun_kelvin": kf.sun_kelvin,
                "median_linear": round(med, 5),
                "neutral_uv": [round(uv[0], 5), round(uv[1], 5)],
                "delta_ev_from_prev": round(step_ev, 4),
                "delta_uv_from_prev": round(step_uv, 5),
                "optical_violation_count": len(v_codes),
                "optical_violation_codes": v_codes,
            }
        )

    return {
        "frame_count": len(frame_records),
        "easing": easing,
        "all_frames_finite": all_finite,
        "max_frame_ev_step": round(max_ev_step, 4),
        "max_frame_uv_step": round(max_uv_step, 5),
        "total_optical_violations": total_opt_violations,
        "cryptomatte_group_grades": [g.to_dict() for g in bcfg.cryptomatte_group_grades],
        "frames": frame_records,
    }


def solve_sequence_coherence(
    scenes: dict[str, StudioLayers],
    *,
    config: StudioStackConfig | None = None,
    max_ev_correction: float = 1.25,
    wb_alignment_strength: float = 0.65,
) -> dict[str, Any]:
    """
    Cross-room / cross-shot exposure & CIE 1976 ``(u', v')`` white-balance
    coherence solver.

    Computes shared project midtone exposure and neutral-surface chromaticity
    anchors across a multi-room sequence so editorial cuts between rooms share
    consistent brightness (``<= 0.35 EV`` spread) and neutral plaster balance
    (``<= 0.025`` CIE ``u'v'`` drift).
    """
    batch = solve_multi_room_batch(scenes, config=config, max_ev_correction=max_ev_correction)
    cfg = config or StudioStackConfig()

    uv_before: dict[str, tuple[float, float]] = {}
    post_imgs: dict[str, np.ndarray] = {}
    for room_id, layers in scenes.items():
        r_info = batch["rooms"][room_id]
        r_cfg = StudioStackConfig(
            auto_lightmix=False,
            lightmix_gains=dict(r_info["solved_gains"]),
            lightmix_tints=dict(cfg.lightmix_tints),
            ao_strength=cfg.ao_strength,
            dark_wood_recovery_ev=cfg.dark_wood_recovery_ev,
            cryptomatte_group_grades=cfg.cryptomatte_group_grades,
            reflect_pop=cfg.reflect_pop,
            reflect_matte_wall_suppress=cfg.reflect_matte_wall_suppress,
            translucency_glow=cfg.translucency_glow,
            atmospheric_depth_strength=cfg.atmospheric_depth_strength,
            sun_hotspot_p99_cap=cfg.sun_hotspot_p99_cap,
            sun_hotspot_knee=cfg.sun_hotspot_knee,
        )
        comp_lin, _ = compose_studio_stack(layers, r_cfg)
        post_imgs[room_id] = comp_lin
        uv_before[room_id] = _measure_neutral_wall_uv(comp_lin, layers.diff_col)

    anchor_u = float(np.median([v[0] for v in uv_before.values()]))
    anchor_v = float(np.median([v[1] for v in uv_before.values()]))

    def _max_pairwise_uv(pts: Sequence[tuple[float, float]]) -> float:
        best = 0.0
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                best = max(best, math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1]))
        return round(best, 5)

    uv_after_list: list[tuple[float, float]] = []
    for room_id, layers in scenes.items():
        u0, v0 = uv_before[room_id]
        du = anchor_u - u0
        dv = anchor_v - v0
        # Subtle Rec.709 linear R/B trim proportional to CIE (u', v') delta, luminance-normalized
        r_trim = float(np.clip(1.0 + wb_alignment_strength * (du * 3.8), 0.85, 1.18))
        b_trim = float(np.clip(1.0 - wb_alignment_strength * (du * 2.4 + dv * 3.2), 0.85, 1.18))
        raw_trim = np.array([r_trim, 1.0, b_trim], dtype=np.float32)
        t_lum = float(0.2126 * raw_trim[0] + 0.7152 * raw_trim[1] + 0.0722 * raw_trim[2])
        trim = raw_trim / max(t_lum, 1e-4)

        ev = float(batch["rooms"][room_id]["exposure_ev_offset"])
        aligned = np.maximum(post_imgs[room_id] * (2.0 ** ev) * trim[None, None, :], 0.0)
        uv_after = _measure_neutral_wall_uv(aligned, layers.diff_col)
        uv_after_list.append(uv_after)
        batch["rooms"][room_id]["neutral_uv_before"] = [round(u0, 5), round(v0, 5)]
        batch["rooms"][room_id]["neutral_uv_after"] = [round(uv_after[0], 5), round(uv_after[1], 5)]
        batch["rooms"][room_id]["wb_rgb_trim"] = [round(float(c), 4) for c in trim]

    batch["shared_neutral_uv_anchor"] = [round(anchor_u, 5), round(anchor_v, 5)]
    batch["neutral_uv_drift_before"] = _max_pairwise_uv(list(uv_before.values()))
    batch["neutral_uv_drift_after"] = _max_pairwise_uv(uv_after_list)
    return batch
