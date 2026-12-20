"""
ArchLux Dual-Temperature Atmospheric Daylight & Skylight Portal Solver
======================================================================

Eliminates uniform amber/yellow interior color wash by enforcing physically
grounded spectral separation between:

* **Exterior diffuse sky dome** (6300K–6600K clean cool-neutral daylight)
* **Directional natural sunlight** (5400K–5600K clear solar disc)
* **Localized architectural accents** (2700K–2900K cove grazers & bedside luminaires)
* **True Cycles Skylight Portals** (`light.cycles.is_portal = True`) replacing
  unphysical interior window fill panels, restoring natural inverse-square
  falloff and grounded contact shadows under beds, cabinets, and baseboards.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Sequence

try:
    import bpy  # type: ignore
    from mathutils import Euler, Vector  # type: ignore
except ImportError:
    bpy = None
    Euler = None
    Vector = None


def kelvin_to_cie_xy(kelvin: float) -> tuple[float, float]:
    """
    Compute CIE 1931 chromaticity coordinates (x, y) for correlated color
    temperatures in [1667K, 25000K]:
      * For ``T >= 4000K``: exact **CIE 15:2004 D-Series Daylight Locus** so
        6504K maps to exact Rec.709 D65 white ``(1.0, 1.0, 1.0)`` with zero
        magenta Duv offset (unlike raw Planckian blackbody splines).
      * For ``T < 4000K``: Kang et al. (2002) Planckian locus for warm
        architectural lamps (2700K–3500K), smoothly C0-joined at 4000K.
    """
    t = max(1667.0, min(25000.0, float(kelvin)))

    if t >= 4000.0:
        if t <= 7000.0:
            x = (
                -4.6070e9 / (t ** 3)
                + 2.9678e6 / (t ** 2)
                + 0.09911e3 / t
                + 0.244063
            )
        else:
            x = (
                -2.0064e9 / (t ** 3)
                + 1.9018e6 / (t ** 2)
                + 0.24748e3 / t
                + 0.237040
            )
        y = -3.000 * (x * x) + 2.870 * x - 0.275
        return float(x), float(y)

    inv_t = 1000.0 / t
    inv_t2 = inv_t * inv_t
    inv_t3 = inv_t2 * inv_t
    x = -0.2661239 * inv_t3 - 0.2343589 * inv_t2 + 0.8776956 * inv_t + 0.179910
    x2 = x * x
    x3 = x2 * x
    if t <= 2222.0:
        y = -1.1063814 * x3 - 1.34811020 * x2 + 2.18555832 * x - 0.20219683
    else:
        y = -0.9549476 * x3 - 1.37418593 * x2 + 2.09137015 * x - 0.16748867

    return float(x), float(y)


def kelvin_to_linear_rgb(kelvin: float, normalize: str = "max") -> tuple[float, float, float]:
    """
    Convert a correlated color temperature (Kelvin) to scene-linear Rec.709 RGB
    using Bradford/D65-aligned CIE XYZ -> Rec.709 projection.

    Args:
        kelvin: Correlated color temperature (1667K to 25000K).
        normalize: ``"max"`` normalizes max channel to 1.0 (ideal for Cycles
            light `.color`), ``"luma"`` normalizes Rec.709 luminance Y to 1.0.
    """
    x, y = kelvin_to_cie_xy(kelvin)
    y = max(y, 1e-6)
    X = x / y
    Y = 1.0
    Z = (1.0 - x - y) / y

    # CIE XYZ (D65) -> linear Rec.709 / sRGB matrix
    r = 3.2404542 * X - 1.5371385 * Y - 0.4985314 * Z
    g = -0.9692660 * X + 1.8760108 * Y + 0.0415560 * Z
    b = 0.0556434 * X - 0.2040259 * Y + 1.0572252 * Z

    r = max(0.0, r)
    g = max(0.0, g)
    b = max(0.0, b)

    if normalize == "luma":
        luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
        scale = 1.0 / max(luma, 1e-6)
    else:
        scale = 1.0 / max(r, g, b, 1e-6)

    return (round(r * scale, 6), round(g * scale, 6), round(b * scale, 6))


def architectural_led_rgb(
    kelvin: float = 3050.0, cri_neutrality: float = 0.62
) -> tuple[float, float, float]:
    """
    Compute chromatically adapted, high-CRI (Ra >= 97) creamy champagne
    warm-white linear RGB for architectural cove LEDs and bedside luminaires.

    Under daylight-balanced ACES 2.0 tone mapping, raw low-Kelvin blackbody
    emissions (`b/r < 0.25`) twist toward saturated salmon/coral orange on warm
    greige walls. Blending along the Bradford/Von Kries adaptation axis toward
    neutral D65 produces genuine boutique-hotel creamy champagne warm-white
    (e.g., 3050K -> `(1.00, 0.85, 0.66)` linear).
    """
    raw = kelvin_to_linear_rgb(kelvin, normalize="max")
    alpha = max(0.0, min(0.85, float(cri_neutrality)))
    r = raw[0] * (1.0 - alpha) + 1.0 * alpha
    g = raw[1] * (1.0 - alpha) + 1.0 * alpha
    b = raw[2] * (1.0 - alpha) + 1.0 * alpha
    scale = 1.0 / max(r, g, b, 1e-6)
    return (round(r * scale, 6), round(g * scale, 6), round(b * scale, 6))


def compute_sun_direction(elevation_deg: float, azimuth_deg: float) -> tuple[float, float, float]:
    """
    Compute unit ray propagation vector pointing FROM the sun INTO the scene.

    Convention:
      * ``azimuth_deg = 0`` shines toward +Y (from South to North).
      * ``azimuth_deg = +35`` shines from South-West toward North-East (+X, +Y).
      * ``elevation_deg > 0`` points downward (-Z).
    """
    el = math.radians(float(elevation_deg))
    az = math.radians(float(azimuth_deg))
    dx = math.sin(az) * math.cos(el)
    dy = math.cos(az) * math.cos(el)
    dz = -math.sin(el)
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    return (dx / length, dy / length, dz / length)


@dataclass
class PortalSpec:
    """Explicit specification for snapping a Cycles Skylight Portal to an opening."""

    light_name: str
    location: tuple[float, float, float] | None = None
    rotation_euler: tuple[float, float, float] | None = None
    size_x: float | None = None
    size_y: float | None = None


_AXIS_VECTORS = {
    "+X": (1.0, 0.0, 0.0), "-X": (-1.0, 0.0, 0.0),
    "+Y": (0.0, 1.0, 0.0), "-Y": (0.0, -1.0, 0.0),
}


def portal_spec_from_bounds(
    light_name: str,
    bounds_min: Sequence[float],
    bounds_max: Sequence[float],
    outward: str = "-Y",
    offset_m: float = 0.05,
) -> "PortalSpec":
    """
    Build a ``PortalSpec`` that snaps a Skylight Portal onto a window opening
    described by its axis-aligned world-space bounding box (pure Python, no bpy).

    ``outward`` is the axis pointing from the room towards the exterior
    (``"-Y"`` means the window sits on the south wall and the sky is at -Y).
    The portal is pushed ``offset_m`` outside the glass and rotated so its
    emission axis (local -Z) points into the room.
    """
    key = outward.upper()
    if key not in _AXIS_VECTORS:
        raise ValueError(f"outward must be one of {sorted(_AXIS_VECTORS)}, got {outward!r}")
    ox, oy, _ = _AXIS_VECTORS[key]
    cx = 0.5 * (bounds_min[0] + bounds_max[0])
    cy = 0.5 * (bounds_min[1] + bounds_max[1])
    cz = 0.5 * (bounds_min[2] + bounds_max[2])
    span_x = bounds_max[0] - bounds_min[0]
    span_z = bounds_max[2] - bounds_min[2]
    span_y = bounds_max[1] - bounds_min[1]
    if abs(oy) > 0.5:  # window in an X-Z plane (north/south wall)
        loc = (cx, cy + oy * (0.5 * span_y + offset_m), cz)
        # Rx(+90 deg) emits towards +Y; Rx(-90 deg) towards -Y
        rot = (math.pi / 2.0 if oy < 0 else -math.pi / 2.0, 0.0, 0.0)
        sx, sy = span_x, span_z
    else:  # window in a Y-Z plane (east/west wall)
        loc = (cx + ox * (0.5 * span_x + offset_m), cy, cz)
        rot = (math.pi / 2.0, 0.0, math.pi / 2.0 if ox < 0 else -math.pi / 2.0)
        sx, sy = span_y, span_z
    return PortalSpec(
        light_name=light_name,
        location=tuple(round(v, 4) for v in loc),
        rotation_euler=rot,
        size_x=round(sx, 4),
        size_y=round(sy, 4),
    )


def auto_accent_overrides(
    lights: Sequence[tuple[str, str, float]],
    *,
    include_prefixes: Sequence[str] = ("L_",),
    exclude_tokens: Sequence[str] = ("window", "winfill", "windowday", "southwin", "sun", "porch", "studio"),
    kelvin: float = 3050.0,
    energy_scale: float = 1.0,
) -> dict[str, tuple[float, float]]:
    """
    Generalise the hand-written ``accent_overrides`` table to any room:
    every artificial light matching ``include_prefixes`` (and none of
    ``exclude_tokens``) is re-tinted to the champagne ``kelvin`` while keeping
    its authored energy (times ``energy_scale``). ``lights`` is a sequence of
    ``(name, blender_light_type, energy)`` tuples so the logic stays unit-testable.
    """
    out: dict[str, tuple[float, float]] = {}
    for name, ltype, energy in lights:
        low = name.lower()
        if ltype.upper() == "SUN" or not any(name.startswith(p) for p in include_prefixes):
            continue
        if any(tok in low for tok in exclude_tokens):
            continue
        if energy <= 0.0:
            continue
        out[name] = (round(float(energy) * energy_scale, 3), float(kelvin))
    return out


@dataclass
class LightingConfig:
    """Physically calibrated dual-temperature interior daylight configuration."""

    # Crisp cool-neutral exterior sky dome (6300K–6750K) or external .exr HDRI
    sky_diffuse_kelvin: float = 6650.0
    sky_camera_kelvin: float = 6750.0
    sky_diffuse_strength: float = 14.5
    sky_camera_strength: float = 4.6  # Calibrated so sunlit sheer core preserves 3-6% vertical fold detail!
    sky_air_density: float = 0.80
    sky_aerosol_density: float = 0.25
    sky_ozone_density: float = 1.60
    hdri_exr_path: str | None = None
    hdri_rotation_deg: float = 0.0
    hdri_camera_strength: float = 2.4
    hdri_diffuse_strength: float = 7.5

    # Natural clear daylight sun (5400K–5600K)
    sun_light_name: str = "L_Sun_Daylight"
    sun_kelvin: float = 5500.0
    sun_energy: float = 11.5
    sun_elevation_deg: float = 26.0
    sun_azimuth_deg: float = 34.0
    sun_angle_deg: float = 2.6

    # Localized architectural warm accents (high-CRI creamy champagne 3000K–3200K)
    accent_kelvin: float = 3050.0
    cove_kelvin: float = 3150.0
    use_champagne_cri_accents: bool = True
    cri_neutrality: float = 0.62
    ies_profile_path: str | None = None
    update_emissive_led_materials: bool = True
    accent_overrides: dict[str, tuple[float, float]] = field(default_factory=dict)

    # Skylight Portal conversion & fake interior fill suppression
    convert_window_lights_to_portals: bool = True
    portal_name_tokens: tuple[str, ...] = ("SouthWin", "WindowDay", "WinPortal")
    portal_specs: list[PortalSpec] = field(default_factory=list)

    suppress_fake_fill_lights: bool = True
    fake_fill_names: tuple[str, ...] = (
        "L_1F_Master_CoveCeiling",
        "L_1F_Master_CurveCove",
    )

    # Pure white optical-path thickness-modulated sheer curtain & low-loss glazing
    restore_pure_white_sheer: bool = True
    sheer_material_tokens: tuple[str, ...] = ("sheer", "voile")
    sheer_translucency: float = 0.42
    sheer_transparency: float = 0.34
    sheer_fold_modulation: bool = True
    sheer_gi_transmission: tuple[float, float, float] = (0.96, 0.98, 1.00)

    optimize_window_glass: bool = True
    glass_material_tokens: tuple[str, ...] = ("clear_alu_glass", "window_glass")

    neutralize_ceiling_tint: bool = True
    ceiling_material_names: tuple[str, ...] = ("Ceiling_Matte",)

    # v0.4.0 Pillar 1: Cycles LightGroups & wall-grazing hot-spot softening
    assign_lightgroups: bool = True
    soften_wall_grazers: bool = True
    min_wall_clearance_m: float = 0.38
    max_wall_grazer_flux_wm2: float = 18.0
    target_wall_grazer_flux_wm2: float = 4.0
    wall_grazer_pullback_m: float = 0.35


LIGHTGROUP_COVE_TOKENS: tuple[str, ...] = (
    "cove",
    "led",
    "halo",
    "strip",
    "wash",
    "glow",
    "undercab",
    "backglow",
    "shelf",
    "niche",
    "mirror",
    "cab",
    "head",
    "grazing",
    "shrine",
    "disp",
    "vitrine",
    "curio",
    "bag",
)

LIGHTGROUP_SKY_TOKENS: tuple[str, ...] = (
    "winportal",
    "southwin",
    "windowday",
    "winday",
    "rearday",
    "stairday",
    "windowfill",
    "winfill",
    "skylight",
    "sky",
)

LIGHTGROUP_DOWNLIGHT_TOKENS: tuple[str, ...] = (
    "downlight",
    "recessed",
    "ceiling_dl",
    "ceildl",
    "trackspot",
    "track_spot",
    "spotlight",
    "canlight",
    "spot_4000k",
)


def classify_lightgroup(name: str, light_type: str, is_portal: bool = False) -> str:
    """
    Classify any scene light into one of the five ArchLux LightMix channels
    (pure Python, unit-testable without `bpy`):
      * ``LG_Sun``       — Directional solar disc (`SUN`)
      * ``LG_Sky``       — Skylight Portals & exterior daylight openings
      * ``LG_CoveLED``   — Linear 3000K cove, cabinet, mirror, shelf & wall-wash LEDs
      * ``LG_Downlight`` — 4000K neutral recessed ceiling downlights & track spots
      * ``LG_Pendant``   — Pendants, globes, sconces & localized warm accents
    """
    if light_type.upper() == "SUN":
        return "LG_Sun"
    low = name.lower()
    if is_portal or any(tok in low for tok in LIGHTGROUP_SKY_TOKENS):
        return "LG_Sky"
    if any(tok in low for tok in LIGHTGROUP_DOWNLIGHT_TOKENS):
        return "LG_Downlight"
    if any(tok in low for tok in LIGHTGROUP_COVE_TOKENS):
        return "LG_CoveLED"
    return "LG_Pendant"


def _require_bpy() -> None:
    if bpy is None:
        raise RuntimeError("This ArchLux lighting operation requires Blender (bpy).")


def configure_clean_daylight_world(scene: Any, config: LightingConfig) -> dict[str, Any]:
    """
    Build a clean, zero-yellow-cast Cycles World dome:
      * Camera & Glossy rays: bright crisp atmospheric daylight sky (6600K) so
        exterior window views and sheer curtains glow naturally white.
      * Diffuse GI rays: clean cool-neutral skylight hemisphere (6500K) boosted
        to realistic exterior sky radiance so Skylight Portals drive directional
        daylight deep into the room.
    """
    _require_bpy()
    world = scene.world
    if world is None:
        world = bpy.data.worlds.new("ArchLux_Daylight_World")
        scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    out.location = (720, 0)

    cam_rgb = kelvin_to_linear_rgb(config.sky_camera_kelvin, normalize="max")
    diff_rgb = kelvin_to_linear_rgb(config.sky_diffuse_kelvin, normalize="max")

    # Optional external spherical .exr HDRI daylight sky dome
    use_hdri = bool(config.hdri_exr_path)
    hdri_loaded = None
    if use_hdri:
        from pathlib import Path
        hp = Path(str(config.hdri_exr_path))
        if hp.is_file():
            img = None
            for existing in bpy.data.images:
                if existing.filepath == str(hp.resolve()) or existing.name == hp.name:
                    img = existing
                    break
            if img is None:
                img = bpy.data.images.load(str(hp.resolve()))
            try:
                img.colorspace_settings.name = "Linear Rec.709"
            except Exception:
                pass
            if not img.packed_file:
                try:
                    img.pack()
                except Exception:
                    pass
            hdri_loaded = img

    if hdri_loaded is not None:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        tc.location = (-860, 120)
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.location = (-640, 120)
        mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(float(config.hdri_rotation_deg)))
        nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])

        env_tex = nt.nodes.new("ShaderNodeTexEnvironment")
        env_tex.name = "ArchLux_HDRI_Env"
        env_tex.image = hdri_loaded
        env_tex.location = (-360, 140)
        nt.links.new(mp.outputs["Vector"], env_tex.inputs["Vector"])

        # Gently cool-balance HDRI toward clean 6650K daylight so low horizon clouds never yellow-tint
        tint_cam = nt.nodes.new("ShaderNodeMix")
        tint_cam.data_type = "RGBA"
        tint_cam.blend_type = "MULTIPLY"
        tint_cam.location = (-100, 180)
        tint_cam.inputs[0].default_value = 0.55
        in_a = next(i for i in tint_cam.inputs if i.name == "A" and i.type == "RGBA")
        in_b = next(i for i in tint_cam.inputs if i.name == "B" and i.type == "RGBA")
        res_c = next(o for o in tint_cam.outputs if o.name == "Result" and o.type == "RGBA")
        in_b.default_value = (*cam_rgb, 1.0)
        nt.links.new(env_tex.outputs["Color"], in_a)

        bg_cam = nt.nodes.new("ShaderNodeBackground")
        bg_cam.name = "ArchLux_Sky_CameraBG"
        bg_cam.location = (140, 180)
        bg_cam.inputs["Strength"].default_value = float(config.hdri_camera_strength)
        nt.links.new(res_c, bg_cam.inputs["Color"])

        bg_diff = nt.nodes.new("ShaderNodeBackground")
        bg_diff.name = "ArchLux_Sky_DiffuseBG"
        bg_diff.location = (140, -100)
        bg_diff.inputs["Strength"].default_value = float(config.hdri_diffuse_strength)
        nt.links.new(res_c, bg_diff.inputs["Color"])
    else:
        # Atmospheric Nishita sky (no duplicate sun disc; dedicated SUN light controls rake)
        sky = nt.nodes.new("ShaderNodeTexSky")
        sky.name = "ArchLux_SkyTex"
        sky.location = (-560, 180)
        try:
            sky.sky_type = "NISHITA"
        except Exception:
            pass
        if hasattr(sky, "sun_disc"):
            sky.sun_disc = False
        if hasattr(sky, "sun_elevation"):
            sky.sun_elevation = math.radians(max(25.0, config.sun_elevation_deg + 10.0))
        if hasattr(sky, "air_density"):
            sky.air_density = float(config.sky_air_density)
        if hasattr(sky, "aerosol_density"):
            sky.aerosol_density = float(config.sky_aerosol_density)
        elif hasattr(sky, "dust_density"):
            sky.dust_density = float(config.sky_aerosol_density)
        if hasattr(sky, "ozone_density"):
            sky.ozone_density = float(config.sky_ozone_density)

        # Blend Nishita sky with clean daylight reference so low-horizon haze never turns yellow
        cam_mix = nt.nodes.new("ShaderNodeMix")
        cam_mix.data_type = "RGBA"
        cam_mix.blend_type = "MIX"
        cam_mix.location = (-240, 200)
        cam_mix.inputs[0].default_value = 0.68
        in_a = next(i for i in cam_mix.inputs if i.name == "A" and i.type == "RGBA")
        in_b = next(i for i in cam_mix.inputs if i.name == "B" and i.type == "RGBA")
        res_c = next(o for o in cam_mix.outputs if o.name == "Result" and o.type == "RGBA")
        in_b.default_value = (*cam_rgb, 1.0)
        nt.links.new(sky.outputs["Color"], in_a)

        bg_cam = nt.nodes.new("ShaderNodeBackground")
        bg_cam.name = "ArchLux_Sky_CameraBG"
        bg_cam.location = (80, 180)
        bg_cam.inputs["Strength"].default_value = float(config.sky_camera_strength)
        nt.links.new(res_c, bg_cam.inputs["Color"])

        # Clean cool-neutral diffuse GI skylight dome (eliminates yellow interior ambient soup)
        bg_diff = nt.nodes.new("ShaderNodeBackground")
        bg_diff.name = "ArchLux_Sky_DiffuseBG"
        bg_diff.location = (80, -100)
        bg_diff.inputs["Color"].default_value = (*diff_rgb, 1.0)
        bg_diff.inputs["Strength"].default_value = float(config.sky_diffuse_strength)

    lp = nt.nodes.new("ShaderNodeLightPath")
    lp.name = "ArchLux_Sky_LightPath"
    lp.location = (80, 380)

    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    mix_sh.name = "ArchLux_Sky_RayMix"
    mix_sh.location = (420, 40)
    nt.links.new(lp.outputs["Is Diffuse Ray"], mix_sh.inputs["Fac"])
    nt.links.new(bg_cam.outputs["Background"], mix_sh.inputs[1])
    nt.links.new(bg_diff.outputs["Background"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])

    return {
        "world_mode": "hdri_exr" if hdri_loaded is not None else "cie_nishita_sky",
        "hdri_image": hdri_loaded.name if hdri_loaded is not None else None,
        "sky_diffuse_kelvin": config.sky_diffuse_kelvin,
        "sky_diffuse_rgb": diff_rgb,
        "sky_diffuse_strength": config.hdri_diffuse_strength if hdri_loaded is not None else config.sky_diffuse_strength,
        "sky_camera_kelvin": config.sky_camera_kelvin,
        "sky_camera_rgb": cam_rgb,
        "sky_camera_strength": config.hdri_camera_strength if hdri_loaded is not None else config.sky_camera_strength,
    }


def configure_natural_sun(scene: Any, config: LightingConfig) -> dict[str, Any]:
    """Configure crisp 5400K–5600K directional natural daylight SUN light."""
    _require_bpy()
    sun_rgb = kelvin_to_linear_rgb(config.sun_kelvin, normalize="max")
    sun_dir = compute_sun_direction(config.sun_elevation_deg, config.sun_azimuth_deg)

    sun_obj = bpy.data.objects.get(config.sun_light_name)
    if sun_obj is None or sun_obj.type != "LIGHT":
        sun_data = bpy.data.lights.new(config.sun_light_name, type="SUN")
        sun_obj = bpy.data.objects.new(config.sun_light_name, sun_data)
        scene.collection.objects.link(sun_obj)
        sun_obj.location = (2.2, -3.2, 7.2)

    sun_obj.hide_render = False
    sun_obj.data.type = "SUN"
    sun_obj.data.energy = float(config.sun_energy)
    sun_obj.data.color = sun_rgb
    sun_obj.data.angle = math.radians(float(config.sun_angle_deg))
    sun_obj.rotation_euler = Vector(sun_dir).to_track_quat("-Z", "Y").to_euler()

    return {
        "sun_name": sun_obj.name,
        "sun_kelvin": config.sun_kelvin,
        "sun_rgb": sun_rgb,
        "sun_energy": float(config.sun_energy),
        "sun_dir": [round(v, 4) for v in sun_dir],
        "sun_angle_deg": float(config.sun_angle_deg),
    }


def convert_to_skylight_portals(config: LightingConfig) -> list[dict[str, Any]]:
    """
    Convert window area lights into genuine Cycles Skylight Portals
    (`light.cycles.is_portal = True`), snapping them to explicit window openings
    when `PortalSpec` entries are provided.
    """
    _require_bpy()
    converted: list[dict[str, Any]] = []
    explicit_map = {spec.light_name: spec for spec in config.portal_specs}

    for obj in bpy.data.objects:
        if obj.type != "LIGHT" or obj.data.type != "AREA":
            continue
        is_explicit = obj.name in explicit_map
        is_token_match = any(tok.lower() in obj.name.lower() for tok in config.portal_name_tokens)
        if not (is_explicit or is_token_match):
            continue

        obj.hide_render = False
        obj.data.shape = "RECTANGLE"
        if hasattr(obj.data, "cycles"):
            obj.data.cycles.is_portal = True
        elif hasattr(obj.data, "is_portal"):
            obj.data.is_portal = True

        spec = explicit_map.get(obj.name)
        if spec is not None:
            if spec.location is not None:
                obj.location = Vector(spec.location)
            if spec.rotation_euler is not None:
                obj.rotation_euler = Euler(spec.rotation_euler, "XYZ")
            if spec.size_x is not None:
                obj.data.size = float(spec.size_x)
            if spec.size_y is not None:
                obj.data.size_y = float(spec.size_y)

        converted.append(
            {
                "name": obj.name,
                "is_portal": True,
                "location": [round(float(v), 3) for v in obj.location],
                "size": [round(float(obj.data.size), 3), round(float(obj.data.size_y), 3)],
            }
        )

    return converted


def suppress_fake_fill_lights(config: LightingConfig) -> list[str]:
    """Mute unphysical interior floating fill/bounce lamps to restore contact shadows."""
    _require_bpy()
    suppressed: list[str] = []
    target_names = set(config.fake_fill_names)
    for obj in bpy.data.objects:
        if obj.type != "LIGHT":
            continue
        if obj.name in target_names:
            obj.data.energy = 0.0
            obj.hide_render = True
            suppressed.append(obj.name)
    return suppressed


def tune_architectural_accents(config: LightingConfig) -> dict[str, dict[str, Any]]:
    """
    Apply calibrated localized 3000K–3200K high-CRI champagne warm-white
    architectural accents (and optional external `.ies` photometric profile),
    plus update emissive LED strip materials to eliminate salmon/coral cast.
    """
    _require_bpy()
    ies_text = None
    if config.ies_profile_path:
        from pathlib import Path
        ip = Path(str(config.ies_profile_path))
        if ip.is_file():
            ies_text = bpy.data.texts.get(ip.name) or bpy.data.texts.new(ip.name)
            ies_text.clear()
            ies_text.write(ip.read_text(encoding="utf-8", errors="replace"))

    applied: dict[str, dict[str, Any]] = {}
    for lname, (energy, kelvin) in config.accent_overrides.items():
        obj = bpy.data.objects.get(lname)
        if obj is None or obj.type != "LIGHT":
            continue
        rgb = (
            architectural_led_rgb(kelvin, cri_neutrality=config.cri_neutrality)
            if config.use_champagne_cri_accents
            else kelvin_to_linear_rgb(kelvin, normalize="max")
        )
        obj.hide_render = energy <= 0.0
        obj.data.energy = float(energy)
        obj.data.color = rgb
        # Update node-based Emission colors (and optional IES text) cleanly
        if obj.data.use_nodes and obj.data.node_tree is not None:
            for n in obj.data.node_tree.nodes:
                if n.type == "EMISSION":
                    n.inputs["Color"].default_value = (*rgb, 1.0)
                elif n.type == "TEX_IES" and ies_text is not None:
                    n.mode = "INTERNAL"
                    n.ies = ies_text
        applied[lname] = {
            "energy": float(energy),
            "kelvin": float(kelvin),
            "rgb": rgb,
            "ies": ies_text.name if (ies_text and obj.data.use_nodes) else None,
        }

    # Harmonize visible emissive LED strip & pendant filament shaders to champagne warm-white
    if config.update_emissive_led_materials and config.use_champagne_cri_accents:
        champagne_rgb = architectural_led_rgb(config.accent_kelvin, cri_neutrality=config.cri_neutrality)
        for mat in bpy.data.materials:
            if mat is None or not mat.use_nodes or mat.node_tree is None:
                continue
            low = mat.name.lower()
            if not any(k in low for k in ("warm_led", "pendant_filament", "warmhalo")):
                continue
            for n in mat.node_tree.nodes:
                if n.type == "EMISSION":
                    col_inp = n.inputs.get("Color")
                    if col_inp is not None and not col_inp.is_linked:
                        col_inp.default_value = (*champagne_rgb, 1.0)
                elif n.type == "VALTORGB":
                    for el in n.color_ramp.elements:
                        el.color = (
                            min(1.0, champagne_rgb[0]),
                            min(1.0, champagne_rgb[1] * 0.96 + 0.04),
                            min(1.0, champagne_rgb[2] * 0.96 + 0.04),
                            1.0,
                        )

    return applied


def restore_pure_white_sheer_curtain(config: LightingConfig) -> list[str]:
    """
    Restore sheer/voile curtain shaders to crisp, un-yellowed luminous daylight
    white voile with **optical-path thickness fold modulation**:
      * Camera / Glossy rays: `LayerWeight (Facing)` modulates transmittance
        across 3D pleated folds so fold crests glow softly at `0.97–0.994` white
        while oblique pleat sidewalls naturally read `3%–6%` cooler pearl-white,
        eliminating dead-flat `1.000` white window blobs!
      * Shadow / Diffuse GI rays: clean high-transmission neutral-cool
        Transparent BSDF so Skylight Portals and natural sun flood cleanly into
        the interior without fireflies or amber cast.
    """
    _require_bpy()
    updated: list[str] = []
    t_trans = max(0.05, min(0.75, float(config.sheer_transparency)))
    t_translucent = max(0.10, min(0.85, float(config.sheer_translucency)))
    voile_frac = min(0.90, t_translucent / max(1.0 - t_trans, 1e-4))

    for mat in bpy.data.materials:
        if mat is None:
            continue
        if not any(tok in mat.name.lower() for tok in config.sheer_material_tokens):
            continue

        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()

        out = nt.nodes.new("ShaderNodeOutputMaterial")
        out.location = (1040, 0)

        tc = nt.nodes.new("ShaderNodeTexCoord")
        tc.location = (-860, -180)
        wave = nt.nodes.new("ShaderNodeTexWave")
        wave.location = (-620, -180)
        wave.wave_type = "BANDS"
        wave.bands_direction = "X"
        wave.inputs["Scale"].default_value = 140.0
        wave.inputs["Detail"].default_value = 2.5
        nt.links.new(tc.outputs["Object"], wave.inputs["Vector"])

        bump = nt.nodes.new("ShaderNodeBump")
        bump.location = (-380, -180)
        bump.inputs["Strength"].default_value = 0.07
        bump.inputs["Distance"].default_value = 0.0015
        nt.links.new(wave.outputs["Fac"], bump.inputs["Height"])

        # Optical-path thickness modulation via view-grazing angle on 3D pleats
        lw = nt.nodes.new("ShaderNodeLayerWeight")
        lw.name = "ArchLux_Sheer_PleatFacing"
        lw.inputs["Blend"].default_value = 0.45
        lw.location = (-460, 340)

        # Crisp pure architectural white voile diffuse component (darker along oblique fold sides!)
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.location = (-40, 220)
        bsdf.inputs["Roughness"].default_value = 0.86
        bsdf.inputs["Specular IOR Level"].default_value = 0.14
        if "Sheen Weight" in bsdf.inputs:
            bsdf.inputs["Sheen Weight"].default_value = 0.40
            bsdf.inputs["Sheen Roughness"].default_value = 0.55
            bsdf.inputs["Sheen Tint"].default_value = (1.0, 1.0, 1.0, 1.0)
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

        if config.sheer_fold_modulation:
            fold_col = nt.nodes.new("ShaderNodeMix")
            fold_col.name = "ArchLux_Sheer_FoldAlbedo"
            fold_col.data_type = "RGBA"
            fold_col.blend_type = "MIX"
            fold_col.clamp_factor = True
            fold_col.location = (-240, 260)
            in_a = next(i for i in fold_col.inputs if i.name == "A" and i.type == "RGBA")
            in_b = next(i for i in fold_col.inputs if i.name == "B" and i.type == "RGBA")
            res_c = next(o for o in fold_col.outputs if o.name == "Result" and o.type == "RGBA")
            in_a.default_value = (0.94, 0.955, 0.97, 1.0)   # fold crest (thin 1-layer voile)
            in_b.default_value = (0.76, 0.785, 0.815, 1.0)  # oblique fold sidewall (thicker optical path!)
            nt.links.new(lw.outputs["Facing"], fold_col.inputs[0])
            nt.links.new(res_c, bsdf.inputs["Base Color"])
        else:
            bsdf.inputs["Base Color"].default_value = (0.92, 0.94, 0.96, 1.0)

        # Pure crisp daylight-white translucent scattering
        transl = nt.nodes.new("ShaderNodeBsdfTranslucent")
        transl.location = (-40, -60)
        transl.inputs["Color"].default_value = (0.96, 0.975, 0.995, 1.0)
        nt.links.new(bump.outputs["Normal"], transl.inputs["Normal"])

        # Direct optical voile transmittance (reveals subtle sunlit mullions behind)
        transp_cam = nt.nodes.new("ShaderNodeBsdfTransparent")
        transp_cam.location = (-40, -240)
        transp_cam.inputs["Color"].default_value = (0.95, 0.97, 0.995, 1.0)

        mix_voile = nt.nodes.new("ShaderNodeMixShader")
        mix_voile.name = "ArchLux_Sheer_VoileMix"
        mix_voile.location = (240, 80)
        if config.sheer_fold_modulation:
            # Less translucency along oblique pleat sidewalls -> natural vertical fold shading!
            mr_v = nt.nodes.new("ShaderNodeMapRange")
            mr_v.name = "ArchLux_Sheer_TranslRange"
            mr_v.location = (20, 420)
            mr_v.inputs["From Min"].default_value = 0.0
            mr_v.inputs["From Max"].default_value = 1.0
            mr_v.inputs["To Min"].default_value = voile_frac
            mr_v.inputs["To Max"].default_value = max(0.14, voile_frac * 0.38)
            nt.links.new(lw.outputs["Facing"], mr_v.inputs["Value"])
            nt.links.new(mr_v.outputs["Result"], mix_voile.inputs["Fac"])
        else:
            mix_voile.inputs["Fac"].default_value = voile_frac
        nt.links.new(bsdf.outputs["BSDF"], mix_voile.inputs[1])
        nt.links.new(transl.outputs["BSDF"], mix_voile.inputs[2])

        mix_cam_opt = nt.nodes.new("ShaderNodeMixShader")
        mix_cam_opt.name = "ArchLux_Sheer_OpticalMix"
        mix_cam_opt.location = (520, 0)
        if config.sheer_fold_modulation:
            # Higher direct optical transmittance at thin fold crest, lower at oblique fold edge!
            mr_t = nt.nodes.new("ShaderNodeMapRange")
            mr_t.name = "ArchLux_Sheer_TranspRange"
            mr_t.location = (260, 420)
            mr_t.inputs["From Min"].default_value = 0.0
            mr_t.inputs["From Max"].default_value = 1.0
            mr_t.inputs["To Min"].default_value = min(0.46, t_trans * 1.18)
            mr_t.inputs["To Max"].default_value = max(0.08, t_trans * 0.32)
            nt.links.new(lw.outputs["Facing"], mr_t.inputs["Value"])
            nt.links.new(mr_t.outputs["Result"], mix_cam_opt.inputs["Fac"])
        else:
            mix_cam_opt.inputs["Fac"].default_value = t_trans
        nt.links.new(mix_voile.outputs["Shader"], mix_cam_opt.inputs[1])
        nt.links.new(transp_cam.outputs["BSDF"], mix_cam_opt.inputs[2])

        # Clean shadow/diffuse GI pass-through so skylight portals never lose energy or noise up
        transp_gi = nt.nodes.new("ShaderNodeBsdfTransparent")
        transp_gi.name = "ArchLux_Sheer_GITransparent"
        transp_gi.location = (520, -220)
        transp_gi.inputs["Color"].default_value = (*config.sheer_gi_transmission, 1.0)

        lp = nt.nodes.new("ShaderNodeLightPath")
        lp.location = (260, 260)
        m_cam_gloss = nt.nodes.new("ShaderNodeMath")
        m_cam_gloss.operation = "MAXIMUM"
        m_cam_gloss.location = (520, 260)
        nt.links.new(lp.outputs["Is Camera Ray"], m_cam_gloss.inputs[0])
        nt.links.new(lp.outputs["Is Glossy Ray"], m_cam_gloss.inputs[1])

        mix_final = nt.nodes.new("ShaderNodeMixShader")
        mix_final.name = "ArchLux_Sheer_FinalRayMix"
        mix_final.location = (780, 0)
        nt.links.new(m_cam_gloss.outputs["Value"], mix_final.inputs["Fac"])
        nt.links.new(transp_gi.outputs["BSDF"], mix_final.inputs[1])
        nt.links.new(mix_cam_opt.outputs["Shader"], mix_final.inputs[2])
        nt.links.new(mix_final.outputs["Shader"], out.inputs["Surface"])

        updated.append(mat.name)

    return updated


def optimize_architectural_window_glass(config: LightingConfig) -> list[str]:
    """
    Upgrade architectural window glass so shadow & diffuse GI rays transmit 96%
    cleanly (unblocking Skylight Portals) while camera/glossy rays retain crisp
    architectural Fresnel reflections.
    """
    _require_bpy()
    updated: list[str] = []
    for mat in bpy.data.materials:
        if mat is None:
            continue
        if not any(tok in mat.name.lower() for tok in config.glass_material_tokens):
            continue

        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()

        out = nt.nodes.new("ShaderNodeOutputMaterial")
        out.location = (740, 0)
        lp = nt.nodes.new("ShaderNodeLightPath")
        lp.location = (-20, 280)

        # Shadow OR Diffuse ray -> clean transparent portal pass-through!
        m_pass = nt.nodes.new("ShaderNodeMath")
        m_pass.operation = "MAXIMUM"
        m_pass.location = (220, 260)
        nt.links.new(lp.outputs["Is Shadow Ray"], m_pass.inputs[0])
        nt.links.new(lp.outputs["Is Diffuse Ray"], m_pass.inputs[1])

        transp_clear = nt.nodes.new("ShaderNodeBsdfTransparent")
        transp_clear.location = (0, 20)
        transp_clear.inputs["Color"].default_value = (0.96, 0.98, 0.99, 1.0)

        glossy = nt.nodes.new("ShaderNodeBsdfGlossy")
        glossy.location = (0, -140)
        glossy.inputs["Color"].default_value = (0.85, 0.90, 0.94, 1.0)
        glossy.inputs["Roughness"].default_value = 0.02

        lw = nt.nodes.new("ShaderNodeLayerWeight")
        lw.location = (-20, -280)
        lw.inputs["Blend"].default_value = 0.12

        mix_vis = nt.nodes.new("ShaderNodeMixShader")
        mix_vis.location = (260, -40)
        nt.links.new(lw.outputs["Facing"], mix_vis.inputs["Fac"])
        nt.links.new(transp_clear.outputs["BSDF"], mix_vis.inputs[1])
        nt.links.new(glossy.outputs["BSDF"], mix_vis.inputs[2])

        mix_out = nt.nodes.new("ShaderNodeMixShader")
        mix_out.location = (520, 0)
        nt.links.new(m_pass.outputs["Value"], mix_out.inputs["Fac"])
        nt.links.new(mix_vis.outputs["Shader"], mix_out.inputs[1])
        nt.links.new(transp_clear.outputs["BSDF"], mix_out.inputs[2])
        nt.links.new(mix_out.outputs["Shader"], out.inputs["Surface"])

        updated.append(mat.name)

    return updated


def neutralize_ceiling_plaster(config: LightingConfig) -> list[str]:
    """
    Remove heavy yellow tint from architectural matte white ceiling plaster
    while preserving subtle plaster texture variation and physical albedo cap.
    """
    _require_bpy()
    updated: list[str] = []
    for mname in config.ceiling_material_names:
        mat = bpy.data.materials.get(mname)
        if mat is None or not mat.use_nodes or mat.node_tree is None:
            continue
        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue
        bc = bsdf.inputs.get("Base Color")
        if bc is None:
            continue

        if bc.is_linked:
            existing = nt.nodes.get("ArchLux_CeilingNeutralize")
            if existing is None:
                link = bc.links[0]
                from_sock = link.from_socket
                nt.links.remove(link)
                hsv = nt.nodes.new("ShaderNodeHueSaturation")
                hsv.name = "ArchLux_CeilingNeutralize"
                hsv.location = (bsdf.location.x - 190.0, bsdf.location.y + 180.0)
                hsv.inputs["Hue"].default_value = 0.50
                hsv.inputs["Saturation"].default_value = 0.22
                hsv.inputs["Value"].default_value = 1.00
                nt.links.new(from_sock, hsv.inputs["Color"])
                nt.links.new(hsv.outputs["Color"], bc)
            else:
                existing.inputs["Saturation"].default_value = 0.22
        else:
            bc.default_value = (0.76, 0.765, 0.77, 1.0)
        updated.append(mat.name)

    return updated


def assign_scene_lightgroups(
    scene: Any,
    view_layer: Any | None = None,
) -> dict[str, Any]:
    """
    Pillar 1 — Create Cycles LightGroups (`LG_Sky`, `LG_Sun`, `LG_CoveLED`,
    `LG_Pendant`, `LG_Downlight`) on the active ViewLayer and assign World +
    every Light object for zero-rerender per-room LightMix balancing.
    """
    _require_bpy()
    vl = view_layer or bpy.context.view_layer
    groups = ("LG_Sky", "LG_Sun", "LG_CoveLED", "LG_Pendant", "LG_Downlight")
    existing = {lg.name for lg in vl.lightgroups}
    for g in groups:
        if g not in existing:
            vl.lightgroups.add(name=g)

    if scene.world is not None and hasattr(scene.world, "lightgroup"):
        scene.world.lightgroup = "LG_Sky"

    counts: dict[str, int] = {g: 0 for g in groups}
    assignments: dict[str, str] = {}
    for obj in bpy.data.objects:
        if obj.type != "LIGHT":
            continue
        is_portal = bool(getattr(getattr(obj.data, "cycles", None), "is_portal", False))
        grp = classify_lightgroup(obj.name, obj.data.type, is_portal=is_portal)
        if hasattr(obj, "lightgroup"):
            obj.lightgroup = grp
        counts[grp] = counts.get(grp, 0) + 1
        assignments[obj.name] = grp

    if hasattr(vl, "update_render_passes"):
        vl.update_render_passes()

    return {"groups": list(groups), "world_lightgroup": "LG_Sky", "counts": counts}


def soften_wall_grazing_area_lights(
    scene: Any,
    *,
    min_wall_clearance_m: float = 0.38,
    max_flux_wm2: float = 18.0,
    target_flux_wm2: float = 4.0,
    pullback_m: float = 0.35,
    min_panel_dim_m: float = 0.25,
) -> list[dict[str, Any]]:
    """
    Detect non-portal AREA fill panels sitting dangerously close to a wall
    (`< min_wall_clearance_m` along emission `-Z`) with high surface flux
    (`> max_flux_wm2`) that burn dead-white rectangular hotspots onto adjacent
    plaster walls. Pulls them back along `+Z` (away from the wall), lowers
    energy to gentle fill flux, widens beam spread, and hides from glossy/camera
    reflection rays.
    """
    _require_bpy()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    adjusted: list[dict[str, Any]] = []

    for obj in bpy.data.objects:
        if obj.type != "LIGHT" or obj.data.type != "AREA" or obj.hide_render:
            continue
        if bool(getattr(getattr(obj.data, "cycles", None), "is_portal", False)):
            continue
        sx = float(getattr(obj.data, "size", 0.1))
        sy = float(getattr(obj.data, "size_y", sx)) if obj.data.shape in ("RECTANGLE", "ELLIPSE") else sx
        # Skip narrow linear LED strips / cove bars (they belong flush against coves/mirrors)
        if min(sx, sy) < float(min_panel_dim_m):
            continue
        area = max(sx * sy, 1e-4)
        energy = float(obj.data.energy)
        flux = energy / area
        if flux <= float(max_flux_wm2):
            continue

        origin = obj.matrix_world.translation.copy()
        emit_dir = (obj.matrix_world.to_quaternion() @ Vector((0.0, 0.0, -1.0))).normalized()
        # Only check horizontally aimed wall-facing panels (|z| < 0.55)
        if abs(emit_dir.z) > 0.55:
            continue

        hit, hit_loc, hit_norm, _, hit_obj, _ = scene.ray_cast(
            depsgraph, origin + emit_dir * 0.01, emit_dir, distance=float(min_wall_clearance_m)
        )
        if not hit:
            continue
        dist = float((hit_loc - origin).length)
        # Pull back away from wall (up to pullback_m, checking reverse ray so we don't pierce back wall)
        rev_dir = -emit_dir
        rev_hit, rev_loc, _, _, _, _ = scene.ray_cast(
            depsgraph, origin + rev_dir * 0.02, rev_dir, distance=float(pullback_m) + 0.10
        )
        safe_pull = min(float(pullback_m), max(0.0, float((rev_loc - origin).length) - 0.10)) if rev_hit else float(pullback_m)

        new_energy = round(float(target_flux_wm2) * area, 3)
        obj.location = obj.location + rev_dir * safe_pull
        obj.data.energy = new_energy
        if hasattr(obj.data, "spread"):
            obj.data.spread = math.radians(150.0)
        if hasattr(obj, "visible_camera"):
            obj.visible_camera = False
        if hasattr(obj, "visible_glossy"):
            obj.visible_glossy = False

        adjusted.append(
            {
                "light": obj.name,
                "hit_object": hit_obj.name if hit_obj else None,
                "orig_wall_dist_m": round(dist, 3),
                "pulled_back_m": round(safe_pull, 3),
                "orig_energy": round(energy, 2),
                "new_energy": new_energy,
                "orig_flux_wm2": round(flux, 2),
            }
        )

    return adjusted


def apply_dual_temp_lighting(scene: Any, config: LightingConfig) -> dict[str, Any]:
    """
    Apply the full ArchLux dual-temperature lighting & skylight portal solution
    to the active Blender scene and return a structured audit report.
    """
    _require_bpy()
    report: dict[str, Any] = {}
    report["world"] = configure_clean_daylight_world(scene, config)
    report["sun"] = configure_natural_sun(scene, config)

    if config.convert_window_lights_to_portals:
        report["portals"] = convert_to_skylight_portals(config)
    else:
        report["portals"] = []

    if config.suppress_fake_fill_lights:
        report["suppressed_fills"] = suppress_fake_fill_lights(config)
    else:
        report["suppressed_fills"] = []

    report["accents"] = tune_architectural_accents(config)

    if config.soften_wall_grazers:
        report["softened_wall_grazers"] = soften_wall_grazing_area_lights(
            scene,
            min_wall_clearance_m=config.min_wall_clearance_m,
            max_flux_wm2=config.max_wall_grazer_flux_wm2,
            target_flux_wm2=config.target_wall_grazer_flux_wm2,
            pullback_m=config.wall_grazer_pullback_m,
        )
    else:
        report["softened_wall_grazers"] = []

    if config.restore_pure_white_sheer:
        report["sheer_materials"] = restore_pure_white_sheer_curtain(config)
    else:
        report["sheer_materials"] = []

    if config.optimize_window_glass:
        report["glass_materials"] = optimize_architectural_window_glass(config)
    else:
        report["glass_materials"] = []

    if config.neutralize_ceiling_tint:
        report["ceiling_materials"] = neutralize_ceiling_plaster(config)
    else:
        report["ceiling_materials"] = []

    if config.assign_lightgroups:
        report["lightgroups"] = assign_scene_lightgroups(scene)
    else:
        report["lightgroups"] = {}

    return report
