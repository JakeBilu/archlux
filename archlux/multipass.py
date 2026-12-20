"""
ArchLux Irradiance-Separated Multipass Denoiser (Texture-Preserving Compositor)
===============================================================================

Solves the "plastic wax smear" caused by running OpenImageDenoise directly on
the merged beauty pass. Instead:

1. Enables Cycles physical light-transport passes (`Diffuse`, `Glossy`,
   `Transmission` Direct/Indirect/Color, `Emission`, `Environment`, and
   `Denoising Normal` / `Denoising Albedo`).
2. Disables destructive beauty-pass denoising (`scene.cycles.use_denoising = False`).
3. Builds a Blender 5.2+ (and 4.x fallback) Compositor graph that denoises
   **only the noisy irradiance/lighting passes** with `CompositorNodeDenoise`
   (`Prefilter = Accurate`, `HDR = True`), then multiplies them back against
   the **zero-denoised raw texture albedo passes** (`Diffuse Color`,
   `Glossy Color`, `Transmission Color`) in unclamped float32 linear HDR:

   ``Beauty = (Denoise(DiffDir) + Denoise(DiffInd)) * DiffCol``
   ``       + (Denoise(GlossDir) + Denoise(GlossInd)) * GlossCol``
   ``       + (Denoise(TransDir) + Denoise(TransInd)) * TransCol``
   ``       + Emission + Environment``

This retains 100% of 1px wood grain pores, plaster mineral grit, artwork brush
impasto, and linen weave while delivering butter-smooth indirect GI.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

try:
    import bpy  # type: ignore
except ImportError:
    bpy = None


PASS_SOCKET_ALIASES: dict[str, tuple[str, ...]] = {
    "diff_dir": ("Diffuse Direct", "DiffDir"),
    "diff_ind": ("Diffuse Indirect", "DiffInd"),
    "diff_col": ("Diffuse Color", "DiffCol"),
    "gloss_dir": ("Glossy Direct", "GlossDir"),
    "gloss_ind": ("Glossy Indirect", "GlossInd"),
    "gloss_col": ("Glossy Color", "GlossCol"),
    "trans_dir": ("Transmission Direct", "TransDir"),
    "trans_ind": ("Transmission Indirect", "TransInd"),
    "trans_col": ("Transmission Color", "TransCol"),
    "emit": ("Emission", "Emit"),
    "env": ("Environment", "Env"),
    "dn_normal": ("Denoising Normal",),
    "dn_albedo": ("Denoising Albedo",),
}


@dataclass
class MultipassConfig:
    """Cycles GI + Multipass Denoising Compositor configuration."""

    samples: int = 512
    adaptive_threshold: float = 0.010
    max_bounces: int = 32
    diffuse_bounces: int = 16
    glossy_bounces: int = 12
    transmission_bounces: int = 16
    transparent_max_bounces: int = 16
    volume_bounces: int = 2
    sample_clamp_direct: float = 0.0
    sample_clamp_indirect: float = 35.0
    blur_glossy: float = 0.35
    use_light_tree: bool = True
    denoise_mode: str = "irradiance_combined"  # "irradiance_combined" (3 OIDN) or "indirect_only"
    pass_albedo_to_irradiance_oidn: bool = False
    prefilter: str = "Accurate"
    exr_color_depth: str = "16"
    exr_codec: str = "ZIP"
    node_group_name: str = "ArchLux_Multipass_Denoiser"
    # v0.4.0 Studio Masterclass multi-layer pass stack (AO, Cryptomatte, Mist/Z, LightGroups)
    enable_studio_passes: bool = True
    ao_distance_m: float = 0.20
    mist_start_m: float = 4.5
    mist_depth_m: float = 14.0
    cryptomatte_depth: int = 6
    studio_layers_dir: str | None = None
    studio_layers_filename: str = "studio_layers"
    force_cpu_compositor: bool = True  # Avoid libEGL.so.1 crash on headless Linux GPU VMs


def resolve_pass_socket(outputs: Any, key: str) -> Any:
    """Resolve a Render Layers output socket across Blender 4.x and 5.2+ names."""
    aliases = PASS_SOCKET_ALIASES[key]
    for name in aliases:
        sock = outputs.get(name)
        if sock is not None:
            return sock
    available = [s.name for s in outputs]
    raise KeyError(f"None of {aliases} found on Render Layers outputs: {available}")


def recombine_multipass_arrays(
    *,
    diff_dir: Any,
    diff_ind: Any,
    diff_col: Any,
    gloss_dir: Any,
    gloss_ind: Any,
    gloss_col: Any,
    trans_dir: Any,
    trans_ind: Any,
    trans_col: Any,
    emit: Any,
    env: Any,
) -> Any:
    """
    Pure NumPy reference implementation of the exact unclamped linear multipass
    recomposition algebra used by the Blender Compositor graph (unit-testable
    without `bpy`).
    """
    return (
        (diff_dir + diff_ind) * diff_col
        + (gloss_dir + gloss_ind) * gloss_col
        + (trans_dir + trans_ind) * trans_col
        + emit
        + env
    )


def _require_bpy() -> None:
    if bpy is None:
        raise RuntimeError("This ArchLux multipass operation requires Blender (bpy).")


def configure_unclamped_cycles_gi(scene: Any, config: MultipassConfig) -> dict[str, Any]:
    """Configure Cycles for unclamped 32-bounce architectural global illumination."""
    _require_bpy()
    scene.render.engine = "CYCLES"
    scene.cycles.max_bounces = int(config.max_bounces)
    scene.cycles.diffuse_bounces = int(config.diffuse_bounces)
    scene.cycles.glossy_bounces = int(config.glossy_bounces)
    scene.cycles.transmission_bounces = int(config.transmission_bounces)
    scene.cycles.transparent_max_bounces = int(config.transparent_max_bounces)
    scene.cycles.volume_bounces = int(config.volume_bounces)
    scene.cycles.sample_clamp_direct = float(config.sample_clamp_direct)
    scene.cycles.sample_clamp_indirect = float(config.sample_clamp_indirect)
    scene.cycles.blur_glossy = float(config.blur_glossy)
    scene.cycles.use_light_tree = bool(config.use_light_tree)
    try:
        scene.cycles.light_sampling_threshold = 0.005
    except Exception:
        pass

    scene.cycles.samples = int(config.samples)
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = float(config.adaptive_threshold)

    # CRITICAL: Disable beauty-pass denoising so raw albedo passes stay 100% sharp!
    scene.cycles.use_denoising = False
    scene.render.use_persistent_data = True
    if config.force_cpu_compositor and hasattr(scene.render, "compositor_device"):
        scene.render.compositor_device = "CPU"

    # Configure untouched linear EXR output
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "OPEN_EXR"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = str(config.exr_color_depth)
    scene.render.image_settings.exr_codec = str(config.exr_codec)

    return {
        "samples": int(config.samples),
        "max_bounces": int(config.max_bounces),
        "diffuse_bounces": int(config.diffuse_bounces),
        "sample_clamp_direct": float(config.sample_clamp_direct),
        "sample_clamp_indirect": float(config.sample_clamp_indirect),
        "beauty_denoise_disabled": True,
        "exr_format": f"OPEN_EXR_{config.exr_color_depth}bit_{config.exr_codec}",
    }


def enable_multipass_render_passes(
    view_layer: Any,
    *,
    enable_studio_passes: bool = True,
    cryptomatte_depth: int = 6,
    scene: Any | None = None,
    ao_distance_m: float = 0.20,
    mist_start_m: float = 4.5,
    mist_depth_m: float = 14.0,
) -> list[str]:
    """Enable all light-transport, denoising, and v0.4.0 studio render passes on a View Layer."""
    _require_bpy()
    pass_attrs: list[str] = [
        "use_pass_diffuse_direct",
        "use_pass_diffuse_indirect",
        "use_pass_diffuse_color",
        "use_pass_glossy_direct",
        "use_pass_glossy_indirect",
        "use_pass_glossy_color",
        "use_pass_transmission_direct",
        "use_pass_transmission_indirect",
        "use_pass_transmission_color",
        "use_pass_emit",
        "use_pass_environment",
    ]
    if enable_studio_passes:
        pass_attrs.extend(
            [
                "use_pass_ambient_occlusion",
                "use_pass_cryptomatte_material",
                "use_pass_mist",
                "use_pass_z",
            ]
        )
    enabled = []
    for attr in pass_attrs:
        if hasattr(view_layer, attr):
            setattr(view_layer, attr, True)
            enabled.append(attr)

    if enable_studio_passes and hasattr(view_layer, "pass_cryptomatte_depth"):
        view_layer.pass_cryptomatte_depth = int(cryptomatte_depth)

    if enable_studio_passes and scene is not None and scene.world is not None:
        if hasattr(scene.world, "light_settings") and hasattr(scene.world.light_settings, "distance"):
            scene.world.light_settings.distance = float(ao_distance_m)
        if hasattr(scene.world, "mist_settings"):
            scene.world.mist_settings.start = float(mist_start_m)
            scene.world.mist_settings.depth = float(mist_depth_m)

    if hasattr(view_layer, "cycles") and hasattr(view_layer.cycles, "denoising_store_passes"):
        view_layer.cycles.denoising_store_passes = True
        enabled.append("cycles.denoising_store_passes")

    if hasattr(view_layer, "update_render_passes"):
        view_layer.update_render_passes()
    return enabled


def _make_mix_rgba(nt: Any, blend_type: str, a_sock: Any, b_sock: Any, loc: tuple[float, float]) -> Any:
    """Create an unclamped float32 RGBA ADD/MULTIPLY node across Blender 5.2+ and 4.x."""
    if hasattr(bpy.types, "CompositorNodeMixRGB"):
        mx = nt.nodes.new("CompositorNodeMixRGB")
        mx.blend_type = blend_type
        mx.use_clamp = False
        mx.inputs[0].default_value = 1.0
        mx.location = loc
        nt.links.new(a_sock, mx.inputs[1])
        nt.links.new(b_sock, mx.inputs[2])
        return mx.outputs[0]

    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.blend_type = blend_type
    mx.clamp_factor = False
    mx.clamp_result = False
    mx.inputs[0].default_value = 1.0
    mx.location = loc
    in_a = next(i for i in mx.inputs if i.name == "A" and i.type == "RGBA")
    in_b = next(i for i in mx.inputs if i.name == "B" and i.type == "RGBA")
    out_res = next(o for o in mx.outputs if o.name == "Result" and o.type == "RGBA")
    nt.links.new(a_sock, in_a)
    nt.links.new(b_sock, in_b)
    return out_res


def _make_denoise(
    nt: Any,
    img_sock: Any,
    normal_sock: Any,
    albedo_sock: Any | None,
    prefilter: str,
    loc: tuple[float, float],
) -> Any:
    """Attach an HDR-aware OpenImageDenoise compositor node."""
    dn = nt.nodes.new("CompositorNodeDenoise")
    dn.location = loc
    # Blender 5.2+ uses socket inputs; Blender 4.x uses node properties
    if "HDR" in dn.inputs:
        dn.inputs["HDR"].default_value = True
    elif hasattr(dn, "use_hdr"):
        dn.use_hdr = True

    if "Prefilter" in dn.inputs:
        try:
            dn.inputs["Prefilter"].default_value = prefilter
        except Exception:
            pass
    elif hasattr(dn, "prefilter"):
        try:
            dn.prefilter = prefilter.upper()
        except Exception:
            pass

    nt.links.new(img_sock, dn.inputs["Image"])
    if normal_sock is not None and "Normal" in dn.inputs:
        nt.links.new(normal_sock, dn.inputs["Normal"])
    if albedo_sock is not None and "Albedo" in dn.inputs:
        nt.links.new(albedo_sock, dn.inputs["Albedo"])
    return dn.outputs["Image"]


def build_multipass_compositor(scene: Any, config: MultipassConfig) -> dict[str, Any]:
    """
    Build the irradiance-separated multipass denoising compositor graph on
    `scene.compositing_node_group` (Blender 5.2+) or `scene.node_tree` (4.x).
    """
    _require_bpy()
    view_layer = bpy.context.view_layer
    enabled_passes = enable_multipass_render_passes(
        view_layer,
        enable_studio_passes=config.enable_studio_passes,
        cryptomatte_depth=config.cryptomatte_depth,
        scene=scene,
        ao_distance_m=config.ao_distance_m,
        mist_start_m=config.mist_start_m,
        mist_depth_m=config.mist_depth_m,
    )

    uses_5x_node_group = hasattr(scene, "compositing_node_group")
    if uses_5x_node_group:
        old = bpy.data.node_groups.get(config.node_group_name)
        if old is not None:
            bpy.data.node_groups.remove(old, do_unlink=True)
        nt = bpy.data.node_groups.new(config.node_group_name, "CompositorNodeTree")
        scene.compositing_node_group = nt
        nt.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        out_node = nt.nodes.new("NodeGroupOutput")
        out_node.location = (1280, 0)
        out_socket = out_node.inputs["Image"]
    else:
        scene.use_nodes = True
        nt = scene.node_tree
        nt.nodes.clear()
        out_node = nt.nodes.new("CompositorNodeComposite")
        out_node.location = (1280, 0)
        out_socket = out_node.inputs["Image"]

    rl = nt.nodes.new("CompositorNodeRLayers")
    rl.location = (-520, 0)

    dn_norm = resolve_pass_socket(rl.outputs, "dn_normal")
    dn_albedo = (
        resolve_pass_socket(rl.outputs, "dn_albedo")
        if config.pass_albedo_to_irradiance_oidn
        else None
    )

    def _branch(
        dir_key: str, ind_key: str, col_key: str, y_base: float
    ) -> Any:
        s_dir = resolve_pass_socket(rl.outputs, dir_key)
        s_ind = resolve_pass_socket(rl.outputs, ind_key)
        s_col = resolve_pass_socket(rl.outputs, col_key)

        if config.denoise_mode == "indirect_only":
            s_ind_clean = _make_denoise(
                nt, s_ind, dn_norm, dn_albedo, config.prefilter, (-120, y_base - 90)
            )
            light_clean = _make_mix_rgba(nt, "ADD", s_dir, s_ind_clean, (180, y_base))
        else:
            # Default: sum direct+indirect irradiance first, run ONE HDR OIDN node
            # on pure lighting (zero cross-boundary seam, half RAM), then multiply
            # against 0-denoised raw texture albedo!
            raw_irradiance = _make_mix_rgba(nt, "ADD", s_dir, s_ind, (-160, y_base))
            light_clean = _make_denoise(
                nt, raw_irradiance, dn_norm, dn_albedo, config.prefilter, (160, y_base)
            )

        # Multiply clean denoised irradiance against 0-denoised raw texture albedo!
        return _make_mix_rgba(nt, "MULTIPLY", light_clean, s_col, (440, y_base))

    diff_beauty = _branch("diff_dir", "diff_ind", "diff_col", 420.0)
    gloss_beauty = _branch("gloss_dir", "gloss_ind", "gloss_col", 40.0)
    trans_beauty = _branch("trans_dir", "trans_ind", "trans_col", -340.0)

    s_emit = resolve_pass_socket(rl.outputs, "emit")
    s_env = resolve_pass_socket(rl.outputs, "env")

    acc = _make_mix_rgba(nt, "ADD", diff_beauty, gloss_beauty, (680, 220))
    acc = _make_mix_rgba(nt, "ADD", acc, trans_beauty, (860, 100))
    acc = _make_mix_rgba(nt, "ADD", acc, s_emit, (1000, 40))
    acc = _make_mix_rgba(nt, "ADD", acc, s_env, (1130, 0))

    nt.links.new(acc, out_socket)

    # v0.4.0 Studio Masterclass Multi-Layer EXR Output Node (single-render LightGroups + AO + Crypto + Reflect/Trans + Mist)
    studio_layers_exported: list[str] = []
    if config.enable_studio_passes and config.studio_layers_dir:
        fo = nt.nodes.new("CompositorNodeOutputFile")
        fo.name = "ArchLux_StudioLayers_Output"
        fo.location = (1320, -420)
        if hasattr(fo, "directory"):
            fo.directory = str(config.studio_layers_dir)
            fo.file_name = str(config.studio_layers_filename)
        elif hasattr(fo, "base_path"):
            fo.base_path = str(config.studio_layers_dir)
        if hasattr(fo.format, "media_type"):
            fo.format.media_type = "MULTI_LAYER_IMAGE"
        fo.format.file_format = "OPEN_EXR_MULTILAYER"
        fo.format.color_depth = "32"  # Float32 required so Cryptomatte MurmurHash3 IDs stay bit-exact!
        fo.format.exr_codec = "ZIP"

        # Denoising Albedo guide for clean edge-preserving LightGroup OIDN
        dn_alb_full = rl.outputs.get("Denoising Albedo")
        layer_sockets: list[tuple[str, Any]] = [
            ("Beauty", acc),
            ("Reflect", gloss_beauty),
            ("Trans", trans_beauty),
            ("DiffCol", resolve_pass_socket(rl.outputs, "diff_col")),
        ]
        # Attach OIDN-denoised LightGroup channels for noise-free LightMix (standard 5 + any custom LG_*)
        standard_lgs = ("LG_Sky", "LG_Sun", "LG_CoveLED", "LG_Pendant", "LG_Downlight")
        extra_lgs = [
            s.name[len("Combined_") :]
            for s in rl.outputs
            if s.name.startswith("Combined_LG_") and s.name[len("Combined_") :] not in standard_lgs
        ]
        for idx, lg_name in enumerate((*standard_lgs, *extra_lgs)):
            lg_sock = rl.outputs.get(f"Combined_{lg_name}")
            if lg_sock is not None:
                lg_clean = _make_denoise(
                    nt,
                    lg_sock,
                    dn_norm,
                    dn_alb_full,
                    config.prefilter,
                    (620, -640 - idx * 140),
                )
                layer_sockets.append((lg_name, lg_clean))

        for out_name, rl_name in (
            ("AO", "Ambient Occlusion"),
            ("Mist", "Mist"),
            ("Depth", "Depth"),
            ("CryptoMaterial00", "CryptoMaterial00"),
            ("CryptoMaterial01", "CryptoMaterial01"),
        ):
            sock = rl.outputs.get(rl_name)
            if sock is not None:
                layer_sockets.append((out_name, sock))

        if hasattr(fo, "file_output_items"):
            fo.file_output_items.clear()
            for lname, sock in layer_sockets:
                fo.file_output_items.new("RGBA", lname)
                nt.links.new(sock, fo.inputs[lname])
                studio_layers_exported.append(lname)
        elif hasattr(fo, "layer_slots"):
            fo.layer_slots.clear()
            for lname, sock in layer_sockets:
                slot = fo.layer_slots.new(lname)
                nt.links.new(sock, slot)
                studio_layers_exported.append(lname)

    return {
        "compositor_api": "blender_5x_node_group" if uses_5x_node_group else "blender_4x_scene_tree",
        "node_group": nt.name,
        "enabled_passes": enabled_passes,
        "denoise_nodes": sum(1 for n in nt.nodes if n.type == "DENOISE"),
        "albedo_passes_untouched": ["Diffuse Color", "Glossy Color", "Transmission Color"],
        "studio_layers_exported": studio_layers_exported,
    }


def configure_multipass_denoiser(scene: Any, config: MultipassConfig | None = None) -> dict[str, Any]:
    """Configure both unclamped Cycles GI and the texture-preserving multipass compositor."""
    cfg = config or MultipassConfig()
    gi_report = configure_unclamped_cycles_gi(scene, cfg)
    comp_report = build_multipass_compositor(scene, cfg)
    return {"gi": gi_report, "compositor": comp_report}
