"""
ArchLux Multi-Scene Studio Benchmark Engine (v0.6.2)
====================================================

Deterministic, zero-GPU, clean-room architectural benchmark harness for
quantitatively evaluating and regression-testing the full ArchLux linear
Studio Post-Stack across four canonical interior lighting regimes:

  1. ``S01_Daylit_Master_Suite``      — Window-hero bedroom with pleated sheer,
     smoked walnut slats (Cryptomatte), oak floor reflections, and 200mm AO.
  2. ``S02_Deep_Dining_DryKitchen``   — Attenuated skylight + overpowering warm
     coral cove/pendant + localized blown sun patch + dark walnut bar front.
  3. ``S03_Windowless_WalkIn_Closet`` — Deep boutique closet (0 direct sun,
     trace sky bounce, 3000K shelf LEDs vs 4000K neutral downlights, dark timber).
  4. ``S04_Travertine_Living_Loft``   — 14m deep sightline loft with travertine
     grazing reflections, backlit foliage translucency, and aerial depth.

Supports both the built-in clean-room 4-room synthetic HDR suite (fast CPU CI
verification) and any user-supplied directory of real Blender 5.2+ Multi-Layer
EXR renders (``--exr-dir``).
"""

from __future__ import annotations

import hashlib
import struct
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from PIL import Image, ImageDraw

from archlux import __version__
from archlux.evolver import evaluate_srgb_array
from archlux.lint_gate import (
    lint_black_crush_vs_albedo,
    lint_srgb_array,
    lint_studio_layers,
)
from archlux.studio_stack import (
    StudioLayers,
    StudioStackConfig,
    compose_studio_stack,
    compose_studio_stack_ablation,
    load_multilayer_exr,
    summarize_ablation_attribution,
)
from archlux.vfb import VFBConfig, process_vfb_array


@dataclass(frozen=True)
class BenchmarkSceneSpec:
    """Metadata describing one clean-room synthetic studio benchmark scene."""

    scene_id: str
    title: str
    expected_archetype: str
    stress_profile: str


BENCHMARK_SCENE_SPECS: tuple[BenchmarkSceneSpec, ...] = (
    BenchmarkSceneSpec(
        scene_id="S01_Daylit_Master_Suite",
        title="Milanese Daylit Master Suite",
        expected_archetype="daylit_window_hero",
        stress_profile="Backlit pleated sheer + dark smoked walnut slats + oak floor grazing specular",
    ),
    BenchmarkSceneSpec(
        scene_id="S02_Deep_Dining_DryKitchen",
        title="Deep Dining & Dry Kitchen",
        expected_archetype="semi_daylit_deep_room",
        stress_profile="Attenuated skylight + coral 3000K cove/pendant wash + blown wall sun patch",
    ),
    BenchmarkSceneSpec(
        scene_id="S03_Windowless_WalkIn_Closet",
        title="Windowless Boutique Walk-In Closet",
        expected_archetype="windowless_boutique_zone",
        stress_profile="Zero direct sun + dark walnut shelving crush + 3000K shelf vs 4000K downlight",
    ),
    BenchmarkSceneSpec(
        scene_id="S04_Travertine_Living_Loft",
        title="Roman Travertine 14m Living Loft",
        expected_archetype="daylit_window_hero",
        stress_profile="14m deep sightline aerial depth + travertine grazing Reflect + backlit foliage Trans",
    ),
)

EXTENDED_BENCHMARK_SCENE_SPECS: tuple[BenchmarkSceneSpec, ...] = BENCHMARK_SCENE_SPECS + (
    BenchmarkSceneSpec(
        scene_id="S05_Tropical_Wet_Ensuite",
        title="Tropical Frosted-Skylight Wet Ensuite",
        expected_archetype="semi_daylit_deep_room",
        stress_profile="Wet honed slate grazing Reflect + matte lime-plaster wall haze suppression + 3000K mirror niche vs 4000K wet downlight",
    ),
    BenchmarkSceneSpec(
        scene_id="S06_Evening_BlueHour_Lounge",
        title="Evening Blue-Hour Double-Volume Lounge",
        expected_archetype="twilight_blue_hour",
        stress_profile="Deep indigo twilight sky (0 direct sun) + layered 3000K hospitality cove/pendant + smoked walnut cabinetry",
    ),
)


def _crypto_hash_hex(name: str) -> str:
    """Deterministic 32-bit hex ID hash for synthetic clean-room Cryptomatte layers."""
    digest = hashlib.sha1(name.encode("utf-8")).digest()
    u32 = struct.unpack("<I", digest[:4])[0]
    # Avoid NaN/Inf bit patterns in IEEE-754 float32 (exponent 0xFF) or denormal zero
    exp = (u32 >> 23) & 0xFF
    if exp in (0x00, 0xFF):
        u32 = (u32 & 0x807FFFFF) | (0x3F << 23)
    return f"{u32:08x}"


def _hex_to_f32(hex_str: str) -> float:
    return struct.unpack("<f", struct.pack("<I", int(hex_str, 16) & 0xFFFFFFFF))[0]


def _make_textures(h: int, w: int, seed: int) -> dict[str, np.ndarray]:
    """Deterministic procedural fine-grain textures (plaster, walnut pores, oak planks, sheer pleats)."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xn = xx / max(float(w - 1), 1.0)
    yn = yy / max(float(h - 1), 1.0)

    # Multi-frequency architectural texture so Laplacian micro-detail metrics see realistic surfaces
    fine_noise = rng.normal(0.0, 1.0, (h, w)).astype(np.float32)
    # 3x3 smoothed fine grain (real surface pore vs raw salt-and-pepper speckle)
    p = np.pad(fine_noise, 1, mode="reflect")
    grain_smooth = (
        p[:-2, :-2] + 2.0 * p[:-2, 1:-1] + p[:-2, 2:]
        + 2.0 * p[1:-1, :-2] + 4.0 * p[1:-1, 1:-1] + 2.0 * p[1:-1, 2:]
        + p[2:, :-2] + 2.0 * p[2:, 1:-1] + p[2:, 2:]
    ) / 16.0

    # Vertical fluted walnut slats + fine wood grain pores
    slats = 0.5 + 0.5 * np.sin(xx * (2.0 * np.pi / max(w / 42.0, 4.0)))
    wood_pore = 0.5 + 0.5 * np.sin(yy * 0.9 + 1.8 * np.sin(xx * 0.12))
    walnut_tex = np.clip(0.68 + 0.22 * slats + 0.12 * wood_pore + 0.06 * grain_smooth, 0.35, 1.25)

    # Floorboard / travertine slab seam cadence
    plank_seam_x = (np.abs(np.sin(xx * (np.pi / max(w / 14.0, 8.0)))) < 0.06).astype(np.float32)
    plank_seam_y = (np.abs(np.sin(yy * (np.pi / max(h / 9.0, 6.0)))) < 0.06).astype(np.float32)
    floor_tex = np.clip(
        0.92 + 0.07 * np.sin(xx * 0.35 + yy * 0.15) + 0.05 * grain_smooth - 0.16 * np.maximum(plank_seam_x, plank_seam_y),
        0.55,
        1.15,
    )

    # Lime plaster / wall micro-trowel relief
    plaster_tex = np.clip(
        0.96 + 0.045 * np.sin(xx * 0.22 + yy * 0.18) + 0.04 * grain_smooth,
        0.82,
        1.12,
    )

    # Vertical pleated sheer curtain folds (strong horizontal gradient gx!)
    sheer_folds = np.clip(
        0.84 + 0.16 * np.sin(xx * (2.0 * np.pi / max(w / 32.0, 5.0))) + 0.03 * grain_smooth,
        0.58,
        1.04,
    )

    return {
        "xn": xn,
        "yn": yn,
        "walnut_tex": walnut_tex.astype(np.float32),
        "floor_tex": floor_tex.astype(np.float32),
        "plaster_tex": plaster_tex.astype(np.float32),
        "sheer_folds": sheer_folds.astype(np.float32),
    }


def build_synthetic_studio_scene(
    scene_id: str,
    *,
    width: int = 256,
    height: int = 144,
) -> StudioLayers:
    """
    Synthesize one clean-room, physically consistent 16:9 multi-layer HDR
    architectural interior (`Beauty`, `LG_*`, `AO`, `DiffCol`, `Reflect`,
    `Trans`, `Depth`, `CryptoMaterial00` + IEEE-754 manifest).
    """
    valid_ids = {s.scene_id for s in EXTENDED_BENCHMARK_SCENE_SPECS}
    if scene_id not in valid_ids:
        raise ValueError(f"Unknown benchmark scene_id '{scene_id}'; valid: {sorted(valid_ids)}")

    seed_map = {
        "S01_Daylit_Master_Suite": 101,
        "S02_Deep_Dining_DryKitchen": 202,
        "S03_Windowless_WalkIn_Closet": 303,
        "S04_Travertine_Living_Loft": 404,
        "S05_Tropical_Wet_Ensuite": 505,
        "S06_Evening_BlueHour_Lounge": 606,
    }
    tx = _make_textures(height, width, seed=seed_map[scene_id])
    xn, yn = tx["xn"], tx["yn"]

    # Semantic architectural geometry masks (ceiling, back wall, window sheer, walnut cabinetry, floor, foliage)
    ceiling = yn < 0.24
    floor = yn >= 0.72
    back_wall = (~ceiling) & (~floor)

    has_window = scene_id != "S03_Windowless_WalkIn_Closet"
    if has_window:
        if scene_id == "S02_Deep_Dining_DryKitchen":
            win_x0, win_x1 = 0.02, 0.11
        elif scene_id == "S05_Tropical_Wet_Ensuite":
            win_x0, win_x1 = 0.04, 0.15
        elif scene_id == "S06_Evening_BlueHour_Lounge":
            win_x0, win_x1 = 0.04, 0.25
        else:
            win_x0, win_x1 = 0.04, 0.24
        window_sheer = (yn >= 0.22) & (yn < 0.72) & (xn >= win_x0) & (xn <= win_x1)
    else:
        window_sheer = np.zeros((height, width), dtype=bool)

    if scene_id == "S03_Windowless_WalkIn_Closet":
        # Extensive dark smoked walnut shelving & leather island across the closet
        dark_wood = ((yn >= 0.26) & (yn < 0.72) & (xn >= 0.10) & (xn <= 0.42)) | (
            (yn >= 0.32) & (yn < 0.72) & (xn >= 0.62) & (xn <= 0.92)
        )
    else:
        dark_wood = (yn >= 0.32) & (yn < 0.72) & (xn >= 0.58) & (xn <= 0.90)

    # Recessed ceiling LED downlight lenses (realistic physical highlight emitters for windowless rooms)
    downlight_emitters = (
        ((yn >= 0.05) & (yn <= 0.13) & (xn >= 0.24) & (xn <= 0.35))
        | ((yn >= 0.05) & (yn <= 0.13) & (xn >= 0.66) & (xn <= 0.77))
        if scene_id == "S03_Windowless_WalkIn_Closet"
        else np.zeros((height, width), dtype=bool)
    )

    foliage = (
        (yn >= 0.42) & (yn < 0.72) & (xn >= 0.26) & (xn <= 0.37)
        if scene_id in ("S01_Daylit_Master_Suite", "S04_Travertine_Living_Loft", "S06_Evening_BlueHour_Lounge")
        else np.zeros((height, width), dtype=bool)
    )

    # Raw Diffuse Albedo (DiffCol) adhering to physical energy conservation (<= 0.76)
    diff_col = np.zeros((height, width, 3), dtype=np.float32)
    diff_col[ceiling] = np.array([0.70, 0.70, 0.69], dtype=np.float32)
    diff_col[back_wall] = (
        np.array([0.65, 0.63, 0.60], dtype=np.float32)
        if scene_id == "S05_Tropical_Wet_Ensuite"
        else np.array([0.62, 0.60, 0.57], dtype=np.float32)
    )
    if scene_id == "S04_Travertine_Living_Loft":
        floor_base = np.array([0.52, 0.48, 0.43], dtype=np.float32)
    elif scene_id == "S05_Tropical_Wet_Ensuite":
        floor_base = np.array([0.24, 0.25, 0.26], dtype=np.float32)
    else:
        floor_base = np.array([0.38, 0.31, 0.24], dtype=np.float32)
    diff_col[floor] = floor_base
    diff_col[dark_wood] = np.array([0.078, 0.054, 0.038], dtype=np.float32)
    if np.any(window_sheer):
        diff_col[window_sheer] = np.array([0.72, 0.73, 0.74], dtype=np.float32)
    if np.any(foliage):
        diff_col[foliage] = np.array([0.14, 0.24, 0.11], dtype=np.float32)

    tex_field = tx["plaster_tex"].copy()
    tex_field[floor] = tx["floor_tex"][floor]
    tex_field[dark_wood] = tx["walnut_tex"][dark_wood]
    if np.any(window_sheer):
        tex_field[window_sheer] = tx["sheer_folds"][window_sheer]
    diff_col = np.clip(diff_col * tex_field[:, :, None], 0.015, 0.78).astype(np.float32)

    # Short-range 200mm AO pass (crevices at ceiling-wall cove, wall-floor skirting, cabinet plinth)
    ao = np.ones((height, width), dtype=np.float32)
    for seam_y, width_y, depth_drop in ((0.24, 0.032, 0.46), (0.72, 0.042, 0.68)):
        dist = np.abs(yn - seam_y)
        ao -= depth_drop * np.exp(-((dist / width_y) ** 2))
    cab_bottom = np.exp(-(((yn - 0.73) / 0.025) ** 2)) * ((xn >= 0.56) & (xn <= 0.92))
    ao -= 0.60 * cab_bottom
    # Recessed skirting floor shadow strip for realistic grounded contact floor (G7)
    floor_recess = np.exp(-(((yn - 0.97) / 0.035) ** 2))
    ao -= 0.45 * floor_recess
    ao = np.clip(ao, 0.06, 1.0).astype(np.float32)

    # Depth pass (meters: foreground 2.0m -> far open sightline up to 14.2m)
    if scene_id == "S04_Travertine_Living_Loft":
        max_depth = 14.2
    elif scene_id == "S06_Evening_BlueHour_Lounge":
        max_depth = 12.6
    else:
        max_depth = 7.8
    depth = np.clip(2.0 + (1.0 - np.abs(xn - 0.45) * 1.1) * (max_depth - 2.0) * (1.0 - 0.35 * yn), 1.5, max_depth).astype(
        np.float32
    )
    if np.any(window_sheer):
        depth[window_sheer] = 120.0

    day_falloff = np.clip(1.25 - 0.85 * xn, 0.25, 1.25).astype(np.float32)
    cove_band = np.exp(-(((yn - 0.25) / 0.14) ** 2)).astype(np.float32)
    pendant_glow = np.exp(-(((xn - 0.52) / 0.24) ** 2 + ((yn - 0.48) / 0.22) ** 2)).astype(np.float32)
    downlight_cones = (
        np.exp(-(((xn - 0.30) / 0.18) ** 2 + ((yn - 0.45) / 0.35) ** 2))
        + np.exp(-(((xn - 0.72) / 0.18) ** 2 + ((yn - 0.45) / 0.35) ** 2))
    ).astype(np.float32)

    sky_cool = np.array([0.92, 0.97, 1.06], dtype=np.float32)
    sun_warm = np.array([1.05, 0.98, 0.88], dtype=np.float32)
    cove_3000k = np.array([1.22, 0.88, 0.46], dtype=np.float32)
    pend_3000k = np.array([1.18, 0.90, 0.52], dtype=np.float32)
    down_4000k = np.array([1.00, 0.99, 0.96], dtype=np.float32)

    if scene_id == "S01_Daylit_Master_Suite":
        sky_e = 0.62 * day_falloff
        sun_patch = 0.58 * np.exp(-(((xn - 0.42) / 0.16) ** 2 + ((yn - 0.76) / 0.12) ** 2))
        cove_e = 0.24 * cove_band
        pend_e = 0.14 * pendant_glow
        down_e = 0.10 * downlight_cones
    elif scene_id == "S02_Deep_Dining_DryKitchen":
        # Deep dining room: attenuated skylight (semi_daylit_deep_room), coral 3000K cove/pendant + blown sun wall patch!
        sky_e = 0.045 * day_falloff
        sun_patch = 5.40 * np.exp(-(((xn - 0.38) / 0.085) ** 2 + ((yn - 0.48) / 0.105) ** 2))
        cove_e = 0.92 * (0.40 + 0.85 * cove_band)
        pend_e = 0.62 * (0.28 + 0.85 * pendant_glow)
        down_e = 0.08 * downlight_cones
        cove_3000k = np.array([1.35, 0.76, 0.30], dtype=np.float32)
    elif scene_id == "S03_Windowless_WalkIn_Closet":
        # Deep windowless boutique closet: 0 sun, trace corridor sky, strong warm shelf strips vs 4000K spots
        sky_e = 0.008 * day_falloff
        sun_patch = np.zeros((height, width), dtype=np.float32)
        cove_e = 0.65 * (0.35 + 0.75 * cove_band)
        pend_e = 0.20 * pendant_glow
        down_e = 0.36 * (0.38 + 0.82 * downlight_cones)
        cove_3000k = np.array([1.28, 0.84, 0.40], dtype=np.float32)
    elif scene_id == "S05_Tropical_Wet_Ensuite":
        # Tropical frosted-skylight ensuite: attenuated daylight, overpowering warm mirror-niche strip vs 4000K wet spots
        sky_e = 0.095 * day_falloff
        sun_patch = 0.30 * np.exp(-(((xn - 0.36) / 0.15) ** 2 + ((yn - 0.76) / 0.12) ** 2))
        cove_e = 0.82 * (0.38 + 0.80 * cove_band)
        pend_e = 0.26 * (0.25 + 0.75 * pendant_glow)
        down_e = 0.26 * (0.35 + 0.78 * downlight_cones)
        cove_3000k = np.array([1.32, 0.79, 0.33], dtype=np.float32)
    elif scene_id == "S06_Evening_BlueHour_Lounge":
        # Blue-hour double-volume lounge: zero sun, deep indigo twilight sky, layered 3000K cove/pendant hospitality glow
        sky_cool = np.array([0.56, 0.82, 1.58], dtype=np.float32)
        sky_e = 0.16 * day_falloff
        sun_patch = np.zeros((height, width), dtype=np.float32)
        cove_e = 0.82 * (0.36 + 0.82 * cove_band)
        pend_e = 0.52 * (0.26 + 0.82 * pendant_glow)
        down_e = 0.14 * downlight_cones
        cove_3000k = np.array([1.32, 0.78, 0.32], dtype=np.float32)
    else:  # S04_Travertine_Living_Loft
        sky_e = 0.56 * day_falloff
        sun_patch = 0.62 * np.exp(-(((xn - 0.46) / 0.18) ** 2 + ((yn - 0.78) / 0.12) ** 2))
        cove_e = 0.26 * cove_band
        pend_e = 0.18 * pendant_glow
        down_e = 0.14 * downlight_cones

    wood_shadow = np.where(dark_wood, 0.28, 1.0).astype(np.float32)

    lg_sky = diff_col * (sky_e * ao * wood_shadow)[:, :, None] * sky_cool[None, None, :]
    if np.any(window_sheer):
        # Luminous sunlit pleated sheer window: strong linear radiance (3.8-4.5) with crisp fold modulation (G5 + G10!)
        if scene_id == "S02_Deep_Dining_DryKitchen":
            sheer_gain = 1.15
            sheer_tint = np.array([0.97, 0.99, 1.03], dtype=np.float32)
        elif scene_id == "S05_Tropical_Wet_Ensuite":
            sheer_gain = 4.60
            sheer_tint = np.array([0.96, 0.99, 1.04], dtype=np.float32)
        elif scene_id == "S06_Evening_BlueHour_Lounge":
            sheer_gain = 3.10
            sheer_tint = np.array([0.84, 0.93, 1.15], dtype=np.float32)
        else:
            sheer_gain = 4.20
            sheer_tint = np.array([0.97, 0.99, 1.03], dtype=np.float32)
        sheer_luma = sheer_gain * (0.45 + 0.55 * tx["sheer_folds"])
        lg_sky[window_sheer] = (sheer_luma[window_sheer, None]) * sheer_tint

    lg_sun = diff_col * (sun_patch * ao)[:, :, None] * sun_warm[None, None, :]
    lg_cove = diff_col * (cove_e * ao * wood_shadow)[:, :, None] * cove_3000k[None, None, :]
    lg_pend = diff_col * (pend_e * ao * wood_shadow)[:, :, None] * pend_3000k[None, None, :]
    lg_down = diff_col * (down_e * ao * wood_shadow)[:, :, None] * down_4000k[None, None, :]
    if np.any(downlight_emitters):
        # Soft-diffused 4000K architectural recessed ceiling trims (realistic peak highlight latitude)
        lg_down[downlight_emitters] = np.array([3.8, 3.76, 3.65], dtype=np.float32)

    reflect = np.zeros((height, width, 3), dtype=np.float32)
    floor_refl_gain = 0.24 if scene_id == "S05_Tropical_Wet_Ensuite" else 0.14
    wood_refl_gain = 0.055 if scene_id == "S05_Tropical_Wet_Ensuite" else 0.035
    floor_grazing = np.where(floor, floor_refl_gain * tx["floor_tex"] * (0.45 + 0.55 * (1.0 - xn)), 0.0).astype(np.float32)
    wood_coat = np.where(dark_wood, wood_refl_gain * tx["walnut_tex"], 0.0).astype(np.float32)
    wall_haze = (
        np.where(back_wall & (~dark_wood) & (~window_sheer), 0.085 * tx["plaster_tex"], 0.0).astype(np.float32)
        if scene_id == "S05_Tropical_Wet_Ensuite"
        else np.zeros((height, width), dtype=np.float32)
    )
    reflect = (floor_grazing + wood_coat + wall_haze)[:, :, None] * np.array([0.96, 0.98, 1.02], dtype=np.float32)

    trans = np.zeros((height, width, 3), dtype=np.float32)
    if np.any(window_sheer):
        trans[window_sheer] = (0.45 * tx["sheer_folds"][window_sheer])[:, None] * np.array(
            [0.98, 0.99, 1.02], dtype=np.float32
        )
    if np.any(foliage):
        trans[foliage] = np.array([0.16, 0.30, 0.10], dtype=np.float32)

    beauty = np.maximum(lg_sky + lg_sun + lg_cove + lg_pend + lg_down, 0.0).astype(np.float32)

    # IEEE-754 float32 Cryptomatte material layer + manifest
    manifest = {
        "Plaster_Ceiling_Matte": _crypto_hash_hex("Plaster_Ceiling_Matte"),
        "Plaster_Wall_Matte": _crypto_hash_hex("Plaster_Wall_Matte"),
        "Smoked_Walnut_Cabinetry": _crypto_hash_hex("Smoked_Walnut_Cabinetry"),
        "Floor_Stone_Timber": _crypto_hash_hex("Floor_Stone_Timber"),
        "Window_Sheer_Voile": _crypto_hash_hex("Window_Sheer_Voile"),
        "Indoor_Foliage_Leaf": _crypto_hash_hex("Indoor_Foliage_Leaf"),
    }
    crypto00 = np.zeros((height, width, 4), dtype=np.float32)
    crypto00[:, :, 0] = _hex_to_f32(manifest["Plaster_Wall_Matte"])
    crypto00[:, :, 1] = 1.0
    crypto00[ceiling, 0] = _hex_to_f32(manifest["Plaster_Ceiling_Matte"])
    crypto00[floor, 0] = _hex_to_f32(manifest["Floor_Stone_Timber"])
    crypto00[dark_wood, 0] = _hex_to_f32(manifest["Smoked_Walnut_Cabinetry"])
    if np.any(window_sheer):
        crypto00[window_sheer, 0] = _hex_to_f32(manifest["Window_Sheer_Voile"])
    if np.any(foliage):
        crypto00[foliage, 0] = _hex_to_f32(manifest["Indoor_Foliage_Leaf"])

    lightgroups = {
        "LG_Sky": lg_sky.astype(np.float32),
        "LG_Sun": lg_sun.astype(np.float32),
        "LG_CoveLED": lg_cove.astype(np.float32),
        "LG_Pendant": lg_pend.astype(np.float32),
        "LG_Downlight": lg_down.astype(np.float32),
    }

    return StudioLayers(
        beauty=beauty,
        lightgroups=lightgroups,
        ao=ao,
        diff_col=diff_col,
        reflect=reflect,
        trans=trans,
        mist=np.clip((depth - 5.5) / 10.0, 0.0, 1.0).astype(np.float32),
        depth=depth,
        crypto_layers=[crypto00],
        crypto_manifest=manifest,
    )


def _save_side_by_side_png(
    before_srgb: np.ndarray,
    after_srgb: np.ndarray,
    out_path: Path,
    *,
    title: str,
    before_label: str,
    after_label: str,
) -> Path:
    """Save a crisp clean-room before/after comparison PNG with minimal Swiss labels."""
    b_u8 = np.clip(np.rint(before_srgb * 255.0), 0, 255).astype(np.uint8)
    a_u8 = np.clip(np.rint(after_srgb * 255.0), 0, 255).astype(np.uint8)
    h, w = b_u8.shape[:2]
    pad = 8
    header_h = 28
    canvas = Image.new("RGB", (w * 2 + pad * 3, h + header_h + pad * 2), (245, 245, 243))
    canvas.paste(Image.fromarray(b_u8, "RGB"), (pad, header_h + pad))
    canvas.paste(Image.fromarray(a_u8, "RGB"), (w + pad * 2, header_h + pad))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 8), f"{title}  |  LEFT: {before_label}", fill=(30, 30, 30))
    draw.text((w + pad * 2, 8), f"RIGHT: {after_label}", fill=(20, 90, 45))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", compress_level=4)
    return out_path


def evaluate_studio_scene(
    scene_id: str,
    layers: StudioLayers,
    *,
    title: str = "",
    studio_config: StudioStackConfig | None = None,
    include_ablation: bool = True,
    with_optics: bool = False,
    optics_preset: str = "architectural_fullframe",
    out_compare_png: str | Path | None = None,
) -> dict[str, Any]:
    """
    Run an honest Before (Raw Beauty + basic ACES VFB without shadow lift) vs
    After (ArchLux Per-Room LightMix + AO/Cryptomatte/Reflect/Trans/Depth Stack
    + ArchLux ACES 2.0 VFB) A/B evaluation on one multi-layer scene.
    """
    t0 = time.perf_counter()
    cfg = studio_config or StudioStackConfig()
    gate_g21 = lint_studio_layers(layers, label=scene_id, strict=False)

    # Baseline: raw un-rebalanced Beauty with naive ACES (no LightMix, no AO/Crypto, no shadow lift)
    baseline_vfb = VFBConfig(
        auto_exposure=True,
        saturation=0.96,
        shadow_lift=0.0,
        shadow_pedestal=0.0,
        filmic_toe=0.18,
        halation_intensity=0.0,
        chromatic_aberration_px=0.0,
        vignette_strength=0.0,
        grain_amount=0.0,
        lut_preset=None,
    )
    before_srgb, _ = process_vfb_array(layers.beauty, baseline_vfb)
    before_score = evaluate_srgb_array(before_srgb)
    before_gate = lint_srgb_array(before_srgb, label=f"{scene_id}:before", strict=False)
    before_alb_g12 = (
        lint_black_crush_vs_albedo(before_srgb, layers.diff_col, label=f"{scene_id}:before", strict=False)
        if layers.diff_col is not None
        else None
    )

    # After: full ArchLux Studio Masterclass linear stack + ACES 2.0 VFB
    after_linear, studio_tele = compose_studio_stack(layers, cfg)
    after_vfb = VFBConfig(
        auto_exposure=True,
        saturation=0.86,
        shadow_lift=2.0,
        shadow_pedestal=0.0016,
    )
    after_srgb, _ = process_vfb_array(after_linear, after_vfb)
    after_score = evaluate_srgb_array(after_srgb)
    after_gate = lint_srgb_array(after_srgb, label=f"{scene_id}:after", strict=False)
    after_alb_g12 = (
        lint_black_crush_vs_albedo(after_srgb, layers.diff_col, label=f"{scene_id}:after", strict=False)
        if layers.diff_col is not None
        else None
    )

    gate_g22_dict: dict[str, Any] | None = None
    if with_optics:
        from archlux.lint_gate import lint_optical_sensor_realism
        from archlux.optics import finish_linear_frame

        lum_after = 0.2126 * after_linear[:, :, 0] + 0.7152 * after_linear[:, :, 1] + 0.0722 * after_linear[:, :, 2]
        valid_l = lum_after[(lum_after > 0.004) & (lum_after < 2.5)]
        med_l = float(np.median(valid_l)) if valid_l.size > 64 else float(np.median(lum_after))
        ev_norm = float(np.clip(np.log2(0.24 / max(med_l, 0.005)), -1.8, 2.2))
        opt_res = finish_linear_frame(after_linear, preset=optics_preset, exposure_ev=ev_norm)
        gate_g22_dict = lint_optical_sensor_realism(opt_res, label=f"{scene_id}:optics", strict=False).to_dict()

    ablation = compose_studio_stack_ablation(layers, cfg) if include_ablation else None
    ablation_attribution = summarize_ablation_attribution(ablation) if ablation is not None else None

    saved_png: str | None = None
    if out_compare_png is not None:
        p = _save_side_by_side_png(
            before_srgb,
            after_srgb,
            Path(out_compare_png),
            title=title or scene_id,
            before_label=f"Baseline {before_score.total_score:.1f} ({len(before_gate.violations)} fail)",
            after_label=f"ArchLux {after_score.total_score:.1f} ({len(after_gate.violations)} fail)",
        )
        saved_png = str(p)

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "scene_id": scene_id,
        "title": title or scene_id,
        "resolution": [int(layers.beauty.shape[1]), int(layers.beauty.shape[0])],
        "elapsed_ms": elapsed_ms,
        "gate_g21": gate_g21.to_dict(),
        "gate_g22_optics": gate_g22_dict,
        "before": {
            "total_score": round(float(before_score.total_score), 2),
            "axes": {
                "texture": round(float(before_score.texture_microdetail_score), 2),
                "color_balance": round(float(before_score.color_balance_airiness_score), 2),
                "contact_shadows": round(float(before_score.contact_shadow_depth_score), 2),
                "highlight_latitude": round(float(before_score.window_halation_realism_score), 2),
            },
            "gate_passed": before_gate.passed,
            "violation_count": len(before_gate.violations),
            "violation_codes": [v.code for v in before_gate.violations],
            "albedo_g12_passed": before_alb_g12.passed if before_alb_g12 is not None else None,
        },
        "after": {
            "total_score": round(float(after_score.total_score), 2),
            "axes": {
                "texture": round(float(after_score.texture_microdetail_score), 2),
                "color_balance": round(float(after_score.color_balance_airiness_score), 2),
                "contact_shadows": round(float(after_score.contact_shadow_depth_score), 2),
                "highlight_latitude": round(float(after_score.window_halation_realism_score), 2),
            },
            "gate_passed": after_gate.passed,
            "violation_count": len(after_gate.violations),
            "violation_codes": [v.code for v in after_gate.violations],
            "albedo_g12_passed": after_alb_g12.passed if after_alb_g12 is not None else None,
        },
        "score_delta": round(float(after_score.total_score - before_score.total_score), 2),
        "studio_telemetry": studio_tele,
        "ablation": ablation,
        "ablation_attribution": ablation_attribution,
        "compare_png": saved_png,
    }


def run_craft_suite_benchmark(specs: dict | None = None) -> dict[str, Any]:
    """Audit four construction fixtures, independently of EXR scene selection."""
    from archlux import (
        demo_ceiling_cove_spec, demo_shop_sheet_spec, demo_wardrobe_spec, demo_wet_area_spec,
        lint_ceiling_cove_qa, lint_shop_sheet, lint_wardrobe_joinery_qa, lint_wet_area_qa,
    )

    fixtures = {
        "wet_area": (demo_wet_area_spec, lint_wet_area_qa),
        "wardrobe": (demo_wardrobe_spec, lint_wardrobe_joinery_qa),
        "ceiling_cove": (demo_ceiling_cove_spec, lint_ceiling_cove_qa),
        "shop_sheet": (demo_shop_sheet_spec, lint_shop_sheet),
    }
    return _fixture_benchmark(fixtures, specs)


def run_landed_site_benchmark(specs: dict | None = None) -> dict[str, Any]:
    """Run G39–G42 on measured fixtures independently from image benchmarks."""
    from archlux import (
        demo_cctv_poe_spec, demo_entrance_gate_spec, demo_facade_stair_spec, demo_wetworks_spec,
        lint_cctv_poe_layout, lint_entrance_gate_qa, lint_facade_stair_ubbl_qa, lint_wetworks_takeoff,
    )

    fixtures = {
        "wetworks": (demo_wetworks_spec, lint_wetworks_takeoff),
        "facade_stair": (demo_facade_stair_spec, lint_facade_stair_ubbl_qa),
        "cctv_poe": (demo_cctv_poe_spec, lint_cctv_poe_layout),
        "entrance_gate": (demo_entrance_gate_spec, lint_entrance_gate_qa),
    }
    return _fixture_benchmark(fixtures, specs)


def run_design_suite_benchmark(specs: dict | None = None) -> dict[str, Any]:
    """Run the G46–G48 CAD readback, board schedule and daylight fixtures."""
    from archlux import (
        demo_dxf_spec, demo_electrical_db_spec, demo_daylight_spec,
        lint_architectural_dxf, lint_electrical_db, lint_equatorial_daylight,
    )

    return _fixture_benchmark({
        "dxf_cad": (demo_dxf_spec, lint_architectural_dxf),
        "db_panel": (demo_electrical_db_spec, lint_electrical_db),
        "daylight_glare": (demo_daylight_spec, lint_equatorial_daylight),
    }, specs)


def run_physical_suite_benchmark(specs: dict | None = None) -> dict[str, Any]:
    """Run G49–G51 on measured inputs or their deterministic examples."""
    from archlux import (
        demo_sanitary_plumbing_spec, demo_sheet_nesting_spec, demo_quantity_takeoff_spec,
        lint_sanitary_plumbing_qa, lint_hpl_sheet_nesting, lint_quantity_reconciliation,
    )

    return _fixture_benchmark({
        "sanitary_plumbing": (demo_sanitary_plumbing_spec, lint_sanitary_plumbing_qa),
        "sheet_nesting": (demo_sheet_nesting_spec, lint_hpl_sheet_nesting),
        "quantity_takeoff": (demo_quantity_takeoff_spec, lint_quantity_reconciliation),
    }, specs)


def run_safety_suite_benchmark(specs: dict | None = None) -> dict[str, Any]:
    """Run the G52–G54 early design screens on measured or synthetic inputs."""
    from archlux import (
        demo_roof_stormwater_pv_spec, demo_fire_egress_spec, demo_structural_screening_spec,
        lint_roof_stormwater_pv_qa, lint_fire_egress_ubbl_qa, lint_structural_reno_screening,
    )

    return _fixture_benchmark({
        "roof_stormwater_pv": (demo_roof_stormwater_pv_spec, lint_roof_stormwater_pv_qa),
        "fire_egress": (demo_fire_egress_spec, lint_fire_egress_ubbl_qa),
        "structural_screening": (demo_structural_screening_spec, lint_structural_reno_screening),
    }, specs)


def run_handover_suite_benchmark(specs: dict | None = None) -> dict[str, Any]:
    """Run G55–G57 on the supplied measurements or the synthetic site examples."""
    from archlux import (
        demo_accessibility_spec, demo_staircase_spec, demo_handover_punchlist_spec,
        lint_accessibility_ms1184_qa, lint_staircase_ergonomics_qa, lint_handover_punchlist_qa,
    )

    return _fixture_benchmark({
        "accessibility": (demo_accessibility_spec, lint_accessibility_ms1184_qa),
        "staircase": (demo_staircase_spec, lint_staircase_ergonomics_qa),
        "handover_punchlist": (demo_handover_punchlist_spec, lint_handover_punchlist_qa),
    }, specs)


def _fixture_benchmark(fixtures, specs) -> dict[str, Any]:
    if specs is not None and (not isinstance(specs, dict) or specs.keys() - fixtures.keys()):
        raise ValueError("Unknown construction benchmark fixtures")
    checks = {}
    for name, (demo, gate) in fixtures.items():
        source = specs[name] if specs is not None and name in specs else demo()
        report = gate(source, strict=False).to_dict()
        checks[name] = report
    count = sum(r["passed"] for r in checks.values())
    return {"all_passed": count == len(checks), "passed_count": count, "checks": checks}


def run_multi_scene_benchmark(
    *,
    exr_dir: str | Path | None = None,
    scene_ids: Sequence[str] | None = None,
    extended_scenes: bool = False,
    all_suites: bool = False,
    width: int = 256,
    height: int = 144,
    studio_config: StudioStackConfig | None = None,
    include_ablation: bool = True,
    with_optics: bool = False,
    with_sequence_coherence: bool = False,
    with_craft_suite: bool = False,
    craft_specs: dict | None = None,
    with_landed_suite: bool = False,
    landed_specs: dict | None = None,
    with_design_suite: bool = False,
    design_specs: dict | None = None,
    with_physical_suite: bool = False,
    physical_specs: dict | None = None,
    with_safety_suite: bool = False,
    safety_specs: dict | None = None,
    with_handover_suite: bool = False,
    handover_specs: dict | None = None,
    optics_preset: str = "architectural_fullframe",
    out_dir: str | Path | None = None,
) -> dict[str, Any]:
    """
    Execute the ArchLux Multi-Scene Studio Benchmark across either:
      * the 4 clean-room synthetic architectural rooms (default), OR
      * the extended 6-room suite (`extended_scenes=True`, adding tropical wet
        ensuite & evening blue-hour lounge), OR
      * all `.exr` Multi-Layer files discovered in `exr_dir`.

    Pass `all_suites=True` to enable optics (`G22`), temporal coherence (`G32`),
    and all six construction/site/discipline fixture suites (`G35–G57`) in one pass.
    """
    t0 = time.perf_counter()
    if all_suites:
        with_optics = True
        with_sequence_coherence = True
        with_craft_suite = True
        with_landed_suite = True
        with_design_suite = True
        with_physical_suite = True
        with_safety_suite = True
        with_handover_suite = True
    results: list[dict[str, Any]] = []
    loaded_scenes: dict[str, StudioLayers] = {}
    out_base = Path(out_dir) if out_dir is not None else None

    if exr_dir is not None:
        d = Path(exr_dir)
        exr_files = sorted(d.glob("*.exr"))
        if not exr_files:
            raise FileNotFoundError(f"No .exr files found in {d}")
        source_mode = "exr_directory"
        for exr_p in exr_files:
            layers = load_multilayer_exr(exr_p)
            if with_sequence_coherence:
                loaded_scenes[exr_p.stem] = layers
            cmp_png = (out_base / f"{exr_p.stem}_compare.png") if out_base is not None else None
            results.append(
                evaluate_studio_scene(
                    exr_p.stem,
                    layers,
                    title=exr_p.name,
                    studio_config=studio_config,
                    include_ablation=include_ablation,
                    with_optics=with_optics,
                    optics_preset=optics_preset,
                    out_compare_png=cmp_png,
                )
            )
    else:
        pool = EXTENDED_BENCHMARK_SCENE_SPECS if (extended_scenes or scene_ids) else BENCHMARK_SCENE_SPECS
        source_mode = (
            "synthetic_6room_extended_cleanroom"
            if extended_scenes
            else "synthetic_4room_cleanroom"
        )
        specs = (
            [s for s in pool if s.scene_id in set(scene_ids)]
            if scene_ids
            else list(pool)
        )
        if not specs:
            raise ValueError("No benchmark scenes selected.")
        for spec in specs:
            layers = build_synthetic_studio_scene(spec.scene_id, width=width, height=height)
            if with_sequence_coherence:
                loaded_scenes[spec.scene_id] = layers
            cmp_png = (out_base / f"{spec.scene_id}_compare.png") if out_base is not None else None
            res = evaluate_studio_scene(
                spec.scene_id,
                layers,
                title=spec.title,
                studio_config=studio_config,
                include_ablation=include_ablation,
                with_optics=with_optics,
                optics_preset=optics_preset,
                out_compare_png=cmp_png,
            )
            res["expected_archetype"] = spec.expected_archetype
            res["stress_profile"] = spec.stress_profile
            results.append(res)

    n = len(results)
    mean_before = round(sum(r["before"]["total_score"] for r in results) / max(n, 1), 2)
    mean_after = round(sum(r["after"]["total_score"] for r in results) / max(n, 1), 2)
    g21_pass_count = sum(1 for r in results if r["gate_g21"]["passed"])
    g22_pass_count = sum(1 for r in results if r["gate_g22_optics"] and r["gate_g22_optics"]["passed"])
    before_pass_count = sum(1 for r in results if r["before"]["gate_passed"])
    after_pass_count = sum(1 for r in results if r["after"]["gate_passed"])
    total_before_violations = sum(r["before"]["violation_count"] for r in results)
    total_after_violations = sum(r["after"]["violation_count"] for r in results)

    coherence_payload: dict[str, Any] | None = None
    g32_passed = True
    if with_sequence_coherence and loaded_scenes:
        from archlux.lint_gate import lint_temporal_lightmix_coherence
        from archlux.studio_stack import render_lightmix_timeline, solve_sequence_coherence

        first_layers = next(iter(loaded_scenes.values()))
        tl = render_lightmix_timeline(first_layers, num_frames=5, base_config=studio_config)
        seq = solve_sequence_coherence(loaded_scenes, config=studio_config)
        g32_rep = lint_temporal_lightmix_coherence({"timeline": tl, "sequence": seq}, strict=False)
        g32_passed = g32_rep.passed
        coherence_payload = {
            "timeline": tl,
            "sequence": seq,
            "gate_g32": g32_rep.to_dict(),
        }

    landed = run_landed_site_benchmark(landed_specs) if with_landed_suite or landed_specs is not None else None
    design = run_design_suite_benchmark(design_specs) if with_design_suite or design_specs is not None else None
    handover = run_handover_suite_benchmark(handover_specs) if with_handover_suite or handover_specs is not None else None
    safety = run_safety_suite_benchmark(safety_specs) if with_safety_suite or safety_specs is not None else None
    physical = run_physical_suite_benchmark(physical_specs) if with_physical_suite or physical_specs is not None else None
    craft = run_craft_suite_benchmark(craft_specs) if with_craft_suite or craft_specs is not None else None
    all_ok = (
        g21_pass_count == n
        and after_pass_count == n
        and (not with_optics or g22_pass_count == n)
        and (not with_sequence_coherence or g32_passed)
        and (craft is None or craft["all_passed"])
        and (landed is None or landed["all_passed"])
        and (design is None or design["all_passed"])
        and (physical is None or physical["all_passed"])
        and (safety is None or safety["all_passed"])
        and (handover is None or handover["all_passed"])
    )
    ablation_summary: dict[str, Any] | None = None
    if include_ablation and results and all(r.get("ablation_attribution") for r in results):
        stage_order = [p["stage"] for p in results[0]["ablation_attribution"]["passes"]]
        pass_rows: list[dict[str, Any]] = []
        for idx, st in enumerate(stage_order):
            deltas = [float(r["ablation_attribution"]["passes"][idx]["delta_score"]) for r in results]
            v_deltas = [int(r["ablation_attribution"]["passes"][idx]["delta_violations"]) for r in results]
            pass_rows.append(
                {
                    "stage": st,
                    "mean_delta_score": round(sum(deltas) / max(n, 1), 2),
                    "total_delta_violations": sum(v_deltas),
                }
            )
        dom = max(pass_rows, key=lambda p: (p["mean_delta_score"], -p["total_delta_violations"]))
        ablation_summary = {
            "dominant_positive_pass": dom["stage"],
            "passes": pass_rows,
        }

    return {
        "benchmark_version": __version__,
        "with_craft_suite": craft is not None,
        "with_landed_suite": landed is not None,
        "with_design_suite": design is not None,
        "with_physical_suite": physical is not None,
        "with_safety_suite": safety is not None,
        "with_handover_suite": handover is not None,
        "source_mode": source_mode,
        "scene_count": n,
        "with_optics": bool(with_optics),
        "with_sequence_coherence": bool(with_sequence_coherence),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "aggregate": {
            "mean_score_before": mean_before,
            "mean_score_after": mean_after,
            "mean_score_delta": round(mean_after - mean_before, 2),
            "g21_multipass_passed": f"{g21_pass_count}/{n}",
            "g22_optics_passed": f"{g22_pass_count}/{n}" if with_optics else None,
            "g32_coherence_passed": bool(g32_passed) if with_sequence_coherence else None,
            "g35_g38_passed": f"{craft['passed_count']}/4" if craft else None,
            "g39_g42_passed": f"{landed['passed_count']}/4" if landed else None,
            "g46_g48_passed": f"{design['passed_count']}/3" if design else None,
            "g49_g51_passed": f"{physical['passed_count']}/3" if physical else None,
            "g52_g54_passed": f"{safety['passed_count']}/3" if safety else None,
            "g55_g57_passed": f"{handover['passed_count']}/3" if handover else None,
            "gates_passed_before": f"{before_pass_count}/{n}",
            "gates_passed_after": f"{after_pass_count}/{n}",
            "violations_before": total_before_violations,
            "violations_after": total_after_violations,
            "all_passed": all_ok,
        },
        "ablation_summary": ablation_summary,
        "sequence_coherence": coherence_payload,
        "craft_suite": craft,
        "landed_suite": landed,
        "design_suite": design,
        "physical_suite": physical,
        "safety_suite": safety,
        "handover_suite": handover,
        "scenes": results,
    }


def format_benchmark_markdown(report: dict[str, Any]) -> str:
    """Format a multi-scene benchmark report into a clean GitHub-ready Markdown table."""
    agg = report["aggregate"]
    lines = [
        "# ArchLux Multi-Scene Studio Benchmark Report",
        "",
        f"- **Source mode**: `{report['source_mode']}` ({report['scene_count']} scenes, `{report['elapsed_ms']} ms` CPU)",
        f"- **Mean perceptual score**: `{agg['mean_score_before']}` -> **`{agg['mean_score_after']}`** (`+{agg['mean_score_delta']}` pts)",
        f"- **Gate G21 (Multipass Integrity)**: `{agg['g21_multipass_passed']}` PASS",
        f"- **Post-Render Gates (`G5–G12`)**: `{agg['gates_passed_before']}` (`{agg['violations_before']}` violations) -> **`{agg['gates_passed_after']}`** (`{agg['violations_after']}` violations)",
    ]
    if agg.get("g22_optics_passed"):
        lines.append(f"- **Gate G22 (Optical & CMOS Realism)**: `{agg['g22_optics_passed']}`")
    if agg.get("g32_coherence_passed") is not None:
        lines.append(f"- **Gate G32 (Temporal LightMix & CIE u'v' Coherence)**: `{'PASS' if agg['g32_coherence_passed'] else 'FAIL'}`")
    lines.extend([
        "",
        "| Scene | Archetype | Before | After | Delta | Gates Before -> After | Solved LightMix Gains | Wood Lift |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :--- | :---: |",
    ])
    for s in report["scenes"]:
        lm = s["studio_telemetry"]["lightmix"]
        arch = lm.get("room_archetype", "-")
        gains = lm.get("solved_gains", {})
        g_str = ", ".join(
            f"{k.replace('LG_', '')}:{v:.2f}"
            for k, v in gains.items()
            if k in ("LG_Sky", "LG_Sun", "LG_CoveLED", "LG_Pendant", "LG_Downlight")
        )
        b_v = s["before"]["violation_count"]
        a_v = s["after"]["violation_count"]
        delta = s["score_delta"]
        sign = "+" if delta >= 0 else ""
        wood_lift = s["studio_telemetry"].get("dark_wood_lift_ratio", 1.0)
        lines.append(
            f"| `{s['scene_id']}` | `{arch}` | {s['before']['total_score']:.2f} | "
            f"**{s['after']['total_score']:.2f}** | `{sign}{delta:.2f}` | "
            f"`{b_v} fail` -> **`{a_v} fail`** | `{g_str}` | `{wood_lift:.2f}x` |"
        )
    if report.get("ablation_summary"):
        ab = report["ablation_summary"]
        lines.extend([
            "",
            "## Per-Pass Linear Post-Stack Ablation Attribution",
            "",
            f"- **Dominant positive pass**: `{ab['dominant_positive_pass']}`",
            "",
            "| Linear Pass Stage | Mean Marginal Score Delta | Total Violations Delta |",
            "| :--- | :---: | :---: |",
        ])
        for row in ab["passes"]:
            ds = row["mean_delta_score"]
            dv = row["total_delta_violations"]
            s_sign = "+" if ds >= 0 else ""
            v_sign = "+" if dv > 0 else ""
            lines.append(f"| `{row['stage']}` | `{s_sign}{ds:.2f}` | `{v_sign}{dv}` |")
    for key, title in (("craft_suite", "Construction checks"), ("landed_suite", "Landed site checks"),
                       ("design_suite", "Drafting, electrical and daylight checks"),
                       ("physical_suite", "Plumbing, sheet nesting and quantity checks"),
                       ("safety_suite", "Roof, fire and structural screening"),
                       ("handover_suite", "Accessibility, fabrication and closeout")):
        if not report.get(key):
            continue
        lines.extend(["", "## "+title, "", "| Gate | Result | Findings |", "| --- | --- | --- |"])
        for item in report[key]["checks"].values():
            status = "PASS" if item["passed"] else "FAIL"
            lines.append(f"| {item['checks_run'][0]} | {status} | {item['violation_count']} |")
    lines.append("")
    return "\n".join(lines)
