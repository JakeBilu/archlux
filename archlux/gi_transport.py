"""Tropical daylight presets, measured Cycles receipts and a diffuse cavity model.

Calculations use linear RGB, SI units and degrees unless a setting is passed
directly to Blender. A profile describes intent. A receipt measures the scene,
including the portals that actually exist. Neither operation launches a render.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from archlux.lighting import PortalSpec, kelvin_to_linear_rgb


def _finite(value: float, name: str, lower: float = 0.0, upper: float = math.inf) -> float:
    x = float(value)
    if not math.isfinite(x) or not lower <= x <= upper:
        raise ValueError(f"{name} must be finite and in [{lower}, {upper}]")
    return x


def _cycles_settings(wfr: float, narrow: bool) -> dict[str, Any]:
    depth = 1.0 - min(wfr / 0.30, 1.0)
    extra = round(4 * depth)
    return {
        "use_guiding": True,
        "use_surface_guiding": True,
        "use_volume_guiding": True,
        "guiding_training_samples": 128 + 64 * int(narrow) + round(64 * depth),
        "surface_guiding_probability": 0.5 + 0.1 * narrow + 0.1 * depth,
        "volume_guiding_probability": 0.5,
        "use_light_tree": True,
        "max_bounces": 32 + round(8 * depth),
        "diffuse_bounces": 16 + extra,
        "glossy_bounces": 12 + extra,
        "transmission_bounces": 16 + extra,
        "sample_clamp_direct": 0.0,
        "sample_clamp_indirect": 55.0 - 23.0 * depth,
        "blur_glossy": 0.38 - 0.13 * depth,
    }


def solve_tropical_gi_profile(
    aperture_wfr: float,
    has_narrow_coves: bool = True,
    latitude_deg: float = 1.49,
    *,
    scene: Any = None,
    portal_specs: Sequence[PortalSpec] = (),
) -> dict[str, Any]:
    """Return a JSON profile, or configure the supplied scene and return a receipt.

    A 30% window/floor ratio exhausts the daylight budget. The equinox at
    10:00 apparent solar time is the reference. The effective disc diameter
    includes a small allowance for aerosol scatter.
    """
    wfr = _finite(aperture_wfr, "aperture_wfr")
    latitude = _finite(latitude_deg, "latitude_deg", -90, 90)
    lat = math.radians(latitude)
    hour = math.radians(-30)
    elevation = math.asin(math.cos(lat) * math.cos(hour))
    east, north = -math.sin(hour), -math.sin(lat) * math.cos(hour)
    humidity = max(0.0, math.cos(lat)) ** 4
    sky = {
        "sky_type": "NISHITA",
        "air_density": 1.0 + 0.08 * humidity,
        "dust_density": 1.0 + 0.65 * humidity,
        "ozone_density": 1.0 - 0.12 * humidity,
        "sun_angle_deg": 0.53 + 0.22 * humidity,
        "sun_elevation_deg": math.degrees(elevation),
        "sun_rotation_deg": math.degrees(math.atan2(east, north)) % 360,
    }
    profile = {
        "aperture_wfr": wfr,
        "latitude_deg": latitude,
        "has_narrow_coves": bool(has_narrow_coves),
        "daylit": wfr > 0,
        "cycles": _cycles_settings(wfr, bool(has_narrow_coves)),
        "sky": sky,
    }
    if scene is not None:
        return apply_tropical_gi_profile(scene, profile, portal_specs=portal_specs)
    if portal_specs:
        raise ValueError("A scene is required to place portal_specs")
    return profile


def _set_if_supported(target: Any, name: str, value: Any) -> bool:
    if not hasattr(target, name):
        return False
    try:
        setattr(target, name, value)
    except (TypeError, AttributeError, ValueError):
        return False
    return True


def _configure_sky(scene: Any, sky: Mapping[str, Any], skipped: list[str]) -> None:
    import bpy

    world = scene.world
    if world is None:
        world = scene.world = bpy.data.worlds.new("ArchLux Tropical Sky")
    elif world.users > 1:
        world = scene.world = world.copy()
    if world.node_tree is None:
        world.use_nodes = True
    tree = world.node_tree
    out = next((n for n in tree.nodes if n.type == "OUTPUT_WORLD" and n.is_active_output), None)
    if out is None:
        out = tree.nodes.new("ShaderNodeOutputWorld")

    def node(label: str, kind: str, x: int) -> Any:
        n = tree.nodes.get(label) or tree.nodes.new(kind)
        n.name = label
        n.location = (out.location.x + x, out.location.y)
        return n

    env = node("ArchLux Nishita", "ShaderNodeTexSky", -540)
    bg = node("ArchLux Sky Background", "ShaderNodeBackground", -240)
    if not any(_set_if_supported(env, "sky_type", t) for t in ("NISHITA", "SINGLE_SCATTERING")):
        skipped.append("sky_type")
    # Cycles 5 renamed the aerosol coefficient. Both are dimensionless.
    if not any(_set_if_supported(env, key, sky["dust_density"]) for key in ("aerosol_density", "dust_density")):
        skipped.append("dust_density")
    suns = [o for o in scene.objects if o.type == "LIGHT" and o.data.type == "SUN" and not o.hide_render]
    angle = math.radians(sky["sun_angle_deg"])
    for sun in suns:
        _set_if_supported(sun.data, "angle", angle)
    for key, value in {
        "air_density": sky["air_density"],
        "ozone_density": sky["ozone_density"],
        "sun_elevation": math.radians(sky["sun_elevation_deg"]),
        "sun_rotation": math.radians(sky["sun_rotation_deg"]),
        "sun_size": angle,
        "sun_disc": not suns,
    }.items():
        if not _set_if_supported(env, key, value):
            skipped.append(key)
    tree.links.new(env.outputs["Color"], bg.inputs["Color"])
    tree.links.new(bg.outputs["Background"], out.inputs["Surface"])


def _window_area(obj: Any) -> bool:
    return (
        obj.type == "LIGHT"
        and obj.data.type == "AREA"
        and (obj.get("is_window", False) or any(k in obj.name.lower() for k in ("window", "portal", "skylight")))
    )


def _configure_portals(scene: Any, specs: Sequence[PortalSpec], skipped: list[str]) -> None:
    """Snap named areas, or create only openings with a complete measured pose."""
    import bpy

    for spec in specs:
        obj = scene.objects.get(spec.light_name)
        if obj is None:
            if any(v is None for v in (spec.location, spec.rotation_euler, spec.size_x, spec.size_y)):
                raise ValueError("New portals require location, rotation_euler, size_x and size_y")
            data = bpy.data.lights.new(spec.light_name, "AREA")
            obj = bpy.data.objects.new(spec.light_name, data)
            scene.collection.objects.link(obj)
        if obj.type != "LIGHT" or obj.data.type != "AREA":
            raise ValueError(f"{spec.light_name} is not an area light")
        obj["is_window"] = True
        obj.hide_render = False
        obj.data.shape = "RECTANGLE"
        for target, key, value in (
            (obj, "location", spec.location),
            (obj, "rotation_euler", spec.rotation_euler),
            (obj.data, "size", spec.size_x),
            (obj.data, "size_y", spec.size_y),
        ):
            if value is not None:
                if key.startswith("size"):
                    _finite(value, key, 1e-6)
                setattr(target, key, value)
    for obj in scene.objects:
        if _window_area(obj) and not obj.hide_render:
            light = obj.data
            if not any(
                _set_if_supported(owner, "is_portal", True) for owner in (getattr(light, "cycles", None), light)
            ):
                skipped.append(f"{obj.name}.is_portal")


def apply_tropical_gi_profile(
    scene: Any, profile: Mapping[str, Any], *, portal_specs: Sequence[PortalSpec] = ()
) -> dict[str, Any]:
    """Apply a solved profile to a Blender scene. Preserve the selected compute device."""
    skipped: list[str] = []
    scene.render.engine = "CYCLES"
    settings = getattr(scene, "cycles", None)
    for key in _cycles_settings(0, False):
        if key in profile["cycles"] and not _set_if_supported(settings, key, profile["cycles"][key]):
            skipped.append(key)
    scene["archlux_aperture_wfr"] = _finite(profile["aperture_wfr"], "aperture_wfr")
    _configure_sky(scene, profile["sky"], skipped)
    if profile["aperture_wfr"] > 0 or portal_specs:
        _configure_portals(scene, portal_specs, skipped)
    return {**capture_gi_receipt(scene), "unsupported_settings": skipped}


def _light_temperature(obj: Any) -> float | None:
    for source in (obj, obj.data):
        if "kelvin" in source:
            return float(source["kelvin"])
    if getattr(obj.data, "use_temperature", False):
        return float(obj.data.temperature)
    tree = getattr(obj.data, "node_tree", None)
    if tree:
        for n in tree.nodes:
            if n.type == "BLACKBODY" and not n.inputs[0].is_linked:
                return float(n.inputs[0].default_value)
    return None


def _surface_nodes(tree: Any) -> list[Any]:
    """Trace active surface networks without auditing disconnected test shaders."""
    pending = [
        link.from_node
        for n in tree.nodes
        if n.type == "OUTPUT_MATERIAL" and n.is_active_output
        for link in n.inputs["Surface"].links
        if link.is_valid
    ]
    nodes, visited = [], set()
    while pending:
        node = pending.pop()
        if node in visited:
            continue
        visited.add(node)
        nodes.append(node)
        pending.extend(link.from_node for socket in node.inputs for link in socket.links if link.is_valid)
    return nodes


def _material_rows(mat: Any, nodes: list[Any], unknown: list[str]) -> list[dict[str, Any]]:
    rows = []
    for n in nodes:
        if n.type not in {"BSDF_PRINCIPLED", "BSDF_DIFFUSE", "BSDF_GLASS", "BSDF_REFRACTION"}:
            continue
        row = {"name": mat.name}
        metal = n.inputs.get("Metallic")
        if metal and not metal.is_linked and metal.default_value >= 0.999:
            continue
        if "IOR" in n.inputs:
            if n.inputs["IOR"].is_linked:
                unknown.append(f"{mat.name}.IOR")
            else:
                row["ior"] = float(n.inputs["IOR"].default_value)
        trans = n.inputs.get("Transmission Weight")
        if n.type in {"BSDF_PRINCIPLED", "BSDF_DIFFUSE"} and not (trans and trans.default_value >= 0.999):
            color = n.inputs.get("Base Color") or n.inputs["Color"]
            if not color.is_linked:
                row["diffuse_albedo"] = list(color.default_value[:3])
            elif "max_diffuse_albedo" in mat:
                row["diffuse_albedo"] = float(mat["max_diffuse_albedo"])
            else:
                unknown.append(f"{mat.name}.Base Color")
        rows.append(row)
    return rows


def capture_gi_receipt(scene: Any) -> dict[str, Any]:
    """Inspect active objects and static dielectric sockets without evaluating textures.

    A linked texture may supply max_diffuse_albedo on its material. Unknown
    inputs are listed separately so no default socket is passed off as measured.
    """
    settings = getattr(scene, "cycles", None)
    cycles = {k: getattr(settings, k) for k in _cycles_settings(0, False) if hasattr(settings, k)}
    wfr = float(scene.get("archlux_aperture_wfr", scene.get("aperture_wfr", 0)))
    lights, materials, unknown = [], [], []
    seen = set()
    windows = 0
    for obj in scene.objects:
        if obj.hide_render:
            continue
        if obj.type == "LIGHT":
            data = obj.data
            portal = getattr(getattr(data, "cycles", None), "is_portal", getattr(data, "is_portal", False))
            lights.append(
                {
                    "name": obj.name,
                    "type": data.type,
                    "is_portal": bool(portal),
                    "is_window": bool(_window_area(obj)),
                    "kelvin": _light_temperature(obj),
                    "role": obj.get("role", getattr(obj, "lightgroup", "")) or obj.name,
                }
            )
        elif (
            obj.get("is_window")
            or obj.get("archlux_type") == "window"
            or obj.name.lower().startswith(("window_opening", "window_aperture", "window_glass"))
        ):
            windows += 1
        for slot in obj.material_slots:
            mat = slot.material
            if mat is None or mat.name in seen or mat.node_tree is None:
                continue
            seen.add(mat.name)
            nodes = _surface_nodes(mat.node_tree)
            materials.extend(_material_rows(mat, nodes, unknown))
            # A cove can be a mesh emitter instead of a Blender light object.
            role = mat.get("role", obj.get("role", obj.name))
            if "cove" in role.lower() or "downlight" in role.lower():
                kelvin = next(
                    (n.inputs[0].default_value for n in nodes if n.type == "BLACKBODY" and not n.inputs[0].is_linked),
                    mat.get("kelvin"),
                )
                if kelvin is not None:
                    lights.append({"name": obj.name, "type": "MESH", "role": role, "kelvin": float(kelvin)})
    windows = max(windows, int(scene.get("window_count", 0)))
    sky = {}
    if scene.world and scene.world.node_tree:
        env = scene.world.node_tree.nodes.get("ArchLux Nishita")
        if env:
            sky = {
                key: getattr(env, key)
                for key in ("sky_type", "air_density", "ozone_density", "sun_disc")
                if hasattr(env, key)
            }
            sky["dust_density"] = getattr(env, "aerosol_density", getattr(env, "dust_density", None))
            for key, prop in (
                ("sun_angle_deg", "sun_size"),
                ("sun_elevation_deg", "sun_elevation"),
                ("sun_rotation_deg", "sun_rotation"),
            ):
                if hasattr(env, prop):
                    sky[key] = math.degrees(getattr(env, prop))
    return {
        "aperture_wfr": wfr,
        "daylit": bool(
            scene.get("daylit", False) or wfr > 0 or windows or any(light["is_window"] for light in lights)
        ),
        "window_count": windows,
        "cycles": cycles,
        "sky": sky,
        "lights": lights,
        "materials": materials,
        "device": getattr(settings, "device", None),
        "unmeasured": unknown,
    }


def _uv(rgb: np.ndarray) -> np.ndarray:
    """CIE 1976 u'v' of a linear Rec.709 tristimulus."""
    x, y, z = (
        np.array(
            [[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]]
        )
        @ rgb
    )
    d = x + 15 * y + 3 * z
    return np.array([4 * x, 9 * y]) / d if d else np.zeros(2)


def estimate_multibounce_radiosity_equilibrium(
    room_albedos: Mapping[str, Any] | Sequence[Any],
    aperture_wfr: float,
    cove_3000k_watts: float,
    downlight_4000k_watts: float,
) -> dict[str, Any]:
    """Solve B = E + diag(rho) F B in each RGB band, in equal-area patches.

    Each scalar or RGB triplet is a diffuse surface. The aperture is an escape
    port with area WFR times one patch. All other patches share the retained
    view factor equally, with no self-view except for a one-zone cavity.
    Watt inputs are optical power proxies split over three normalized bands.
    Aggregated bounce throughput can exceed input. Absorption plus escape cannot.
    """
    wfr = _finite(aperture_wfr, "aperture_wfr")
    cove = _finite(cove_3000k_watts, "cove_3000k_watts")
    down = _finite(downlight_4000k_watts, "downlight_4000k_watts")
    if not math.isfinite(cove + down):
        raise ValueError("Combined power must be finite")
    values = list(room_albedos.values()) if isinstance(room_albedos, Mapping) else list(room_albedos)
    if not values:
        raise ValueError("At least one room albedo is required")
    rho = np.array([np.broadcast_to(np.asarray(v, dtype=float), (3,)) for v in values])
    if not np.isfinite(rho).all() or np.any((rho < 0) | (rho >= 1)):
        raise ValueError("Diffuse albedos must be finite and in [0, 1)")
    count = len(rho)
    other = max(1, count - 1)
    exchange = 1 / (other + wfr)
    escape = wfr * exchange
    # Reciprocal view factors. Solve the diagonal + rank-one system analytically
    # to avoid allocating a quadratic view-factor matrix.
    reflect = rho * exchange
    diagonal = 1 + reflect if count > 1 else np.ones_like(rho)
    weights = reflect / diagonal
    # Evaluate 1 - sum(weights) as a sum of positive losses. Subtracting
    # nearly equal terms otherwise amplifies rounding in bright closed rooms.
    loss = other * (1 - rho) + wfr
    denom = (loss / (other + wfr + rho)).mean(axis=0) if count > 1 else loss[0] / (1 + wfr)
    if np.any(denom <= 0):
        raise ValueError("Unstable closed cavity")
    source = np.array([kelvin_to_linear_rgb(k) for k in (3000, 4000)])
    source /= source.sum(axis=1, keepdims=True)
    source *= np.array([cove, down])[:, None]
    direct = np.broadcast_to(source[:, None, :] / count, (2, count, 3))
    scaled = direct / diagonal
    totals = scaled.sum(axis=1) / denom
    radiosity = scaled + weights * totals[:, None, :]
    incident = exchange * (totals[:, None, :] - radiosity if count > 1 else radiosity)
    absorbed = np.sum((1 - rho) * incident)
    escaped = escape * np.sum(totals)
    emitted = source.sum(axis=0)
    steady = totals.sum(axis=0)
    power = cove + down
    cove_total, down_total = (float(v) for v in totals.sum(axis=1))
    uv_in, uv_out = _uv(emitted), _uv(steady)
    return {
        "source_watts": power,
        "steady_state_watts": float(steady.sum()),
        "indirect_watts": max(0.0, float(steady.sum()) - power),
        "bounce_amplification": float(steady.sum() / power) if power else 1.0,
        "cove_to_downlight_ratio": cove / down if down else None,
        "equilibrium_cove_watts": cove_total,
        "equilibrium_downlight_watts": down_total,
        "equilibrium_cove_to_downlight_ratio": cove_total / down_total if down_total else None,
        "cove_fraction": cove / power if power else 0.0,
        "incident_rgb": emitted.tolist(),
        "equilibrium_rgb": steady.tolist(),
        "source_uv": uv_in.tolist(),
        "equilibrium_uv": uv_out.tolist(),
        "delta_uv": float(np.linalg.norm(uv_out - uv_in)),
        "absorbed_watts": float(absorbed),
        "escaped_watts": float(escaped),
        "escape_fraction": escape,
        "energy_residual_watts": float(power - absorbed - escaped),
    }
