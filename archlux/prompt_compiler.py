"""
ArchLux Two-Stage Architectural Photography Prompt Compiler & Style Engine
(`archlux.prompt_compiler`)
==========================================================================

Encodes the ArchLux editorial architectural photography system into a
composable Python API and CLI (`archlux prompt`):

  * **Stage 1 — Physical Camera & Dual-Temp Lighting Rig**:
    1.35m eye-level two-point tilt-shift perspective (dead-straight verticals),
    35–50mm architectural lens (24mm for compact bays), f/2.2–f/2.8 shallow
    optical DoF with foreground framing bokeh, 45° oblique natural sunlight,
    and strict 3000K cove/under-cabinet LED + 4000K ceiling downlight + 6500K
    north sky color-temperature separation.
  * **Stage 2 — 100% Geometry-Locked AI Photography Refinement Prompt**:
    Locks walls, cabinet joinery seams, window mullions, and furniture geometry
    with zero hallucination while injecting tactile micro-imperfections and
    optional ``1/15s`` tripod slow-shutter motion-blurred occupants
    (``Motion-Blurred Occupants``) for human scale & architectural magazine life.
  * **6 Curated Luxury Architectural Style Presets**:
    ``milanese-quiet-luxury``, ``roman-travertine-wabi-sabi``,
    ``swiss-minimalist``, ``nordic-warm-oak``, ``tokyo-japandi``,
    ``tropical-modern``.
  * **Multimodal VLM QA Audit Prompt**:
    Structured G1–G15 visual inspection rubric for automated self-healing loops.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class StylePreset:
    """Complete architectural material, lighting & editorial photography recipe."""

    slug: str
    name: str
    name_zh: str
    summary: str
    sky_kelvin: int
    sun_kelvin: int
    sun_elevation_deg: float
    cove_led_kelvin: int
    downlight_kelvin: int
    albedo_ceiling: float
    wall_finish: str
    floor_finish: str
    joinery_finish: str
    metal_accent: str
    textile_palette: str
    signature_props: str
    micro_imperfections: str
    color_palette_hex: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


STYLE_PRESETS: dict[str, StylePreset] = {
    "milanese-quiet-luxury": StylePreset(
        slug="milanese-quiet-luxury",
        name="Milanese Quiet-Luxury",
        name_zh="米兰静奢极简",
        summary="Book-matched smoked European walnut, warm limewash micro-cement, 5mm brushed-brass inlays, cognac saddle leather, and breeze-billowing sheer voile.",
        sky_kelvin=6650,
        sun_kelvin=5500,
        sun_elevation_deg=27.0,
        cove_led_kelvin=3000,
        downlight_kelvin=4000,
        albedo_ceiling=0.76,
        wall_finish="hand-troweled warm greige limewash micro-cement plaster with 5mm recessed brass shadow trim",
        floor_finish="wide-plank brushed European smoked oak flooring with matte wax-oil open pores",
        joinery_finish="book-matched smoked European walnut veneer with dual-coat satin wax-oil finish and 1.8mm micro-chamfered edges",
        metal_accent="satin brushed antique brass and matte blackened architectural aluminium reveals",
        textile_palette="unbleached Belgian oatmeal linen, taupe wool bouclé throw with 0.85 grazing sheen, cognac full-grain saddle leather",
        signature_props="sculpted pale terracotta-travertine tapered urn with braided ficus & river pebbles, minimalist ceramic vessels, linen-bound monographs",
        micro_imperfections="12% subtle wiping roughness patina on walnut console, delicate vertical S-fold creases in translucent sheer voile, micro-bevel edge catchlights",
        color_palette_hex=("#EDEAE4", "#C8B9A6", "#8A6D53", "#4A3628", "#B58D59"),
    ),
    "roman-travertine-wabi-sabi": StylePreset(
        slug="roman-travertine-wabi-sabi",
        name="Roman Travertine Wabi-Sabi",
        name_zh="罗马洞石侘寂",
        summary="Large-format unfilled Roman travertine feature slabs with 8mm shadow reveals, sculptural lime-plaster bas-relief artwork, and raw mineral stone textures.",
        sky_kelvin=6550,
        sun_kelvin=5400,
        sun_elevation_deg=26.0,
        cove_led_kelvin=3000,
        downlight_kelvin=4000,
        albedo_ceiling=0.75,
        wall_finish="monumental large-format unfilled Roman travertine stone slabs with crisp 8mm dark shadow reveals",
        floor_finish="matte honed limestone planks and dark smoked oak boards with subtle natural tonal variation",
        joinery_finish="floating low-profile smoked oak & brushed pale walnut joinery with shadow-gap handles",
        metal_accent="patinated oil-rubbed bronze and hairline champagne brass accents",
        textile_palette="raw textured hemp-linen upholstery, washed charcoal-taupe waffle linen throw, hotel-folded Belgian linen napkins with brass rings",
        signature_props="non-repeating hand-troweled bone-white lime plaster bas-relief artwork in recessed walnut float frame, porous raw terracotta urn",
        micro_imperfections="open natural travertine mineral pits, hand-carved plaster impasto shadows, organic cotton slub weave, soft grazing dust-free patina",
        color_palette_hex=("#E5DDD1", "#C6B299", "#8E7A66", "#3D3128", "#A68B6B"),
    ),
    "swiss-minimalist": StylePreset(
        slug="swiss-minimalist",
        name="Swiss Minimalist",
        name_zh="瑞士建筑极简",
        summary="Architectural board-formed concrete, pure chalk-white matte plaster, razor-clean shadow gaps, pale European ash joinery, and disciplined geometric calm.",
        sky_kelvin=6800,
        sun_kelvin=5600,
        sun_elevation_deg=30.0,
        cove_led_kelvin=3000,
        downlight_kelvin=4000,
        albedo_ceiling=0.76,
        wall_finish="ultra-matte mineral chalk plaster paired with fine architectural fair-faced concrete and flush shadow-gap skirtings",
        floor_finish="seamless micro-terrazzo mineral screed or pale soap-finished ash timber planks",
        joinery_finish="flush handleless alpine ash veneer and matte warm-white architectural lacquer with 2mm shadow-line gaps",
        metal_accent="anodized matte black aluminium and raw brushed stainless steel",
        textile_palette="crisp stone-grey virgin wool felt, pure white sheer voile curtains, muted slate bouclé",
        signature_props="single sculptural travertine plinth, architectural monograph stack, minimalist monochrome relief",
        micro_imperfections="microscopic mineral trowel grain, 1.5mm chamfered steel catchlights, subtle grazing roughness break on honed floor",
        color_palette_hex=("#F2F1EE", "#D4D2CC", "#8B8A85", "#242424", "#C4B7A6"),
    ),
    "nordic-warm-oak": StylePreset(
        slug="nordic-warm-oak",
        name="Nordic Warm Oak",
        name_zh="北欧暖橡原木",
        summary="High-latitude crisp daylight balanced by soap-washed white oak, chalky warm walls, tactile shearling & wool textiles, and organic ceramic forms.",
        sky_kelvin=6900,
        sun_kelvin=5550,
        sun_elevation_deg=24.0,
        cove_led_kelvin=3000,
        downlight_kelvin=4000,
        albedo_ceiling=0.76,
        wall_finish="soft chalky warm-white limewash paint with subtle brush clouding",
        floor_finish="wide-plank pale soap-washed white oak floorboards with natural knots and matte oil grain",
        joinery_finish="quarter-sawn pale white oak cabinetry with carved recessed pulls and soft 2mm rounded edges",
        metal_accent="matte brushed nickel, unlacquered brass, and warm matte off-white powder coat",
        textile_palette="ivory curly wool bouclé, sand-colored washed linen curtains, muted sage and oat wool throws",
        signature_props="hand-thrown stoneware vessels, curved oak lounge chair, delicate dried olive branches in matte ceramic jug",
        micro_imperfections="natural oak medullary ray grain variation, subtle woven wool pilling fuzz under backlight, matte stoneware kiln speckles",
        color_palette_hex=("#F0ECE3", "#D8C7AE", "#A98F6E", "#4F463D", "#8A9486"),
    ),
    "tokyo-japandi": StylePreset(
        slug="tokyo-japandi",
        name="Tokyo Japandi",
        name_zh="东京侘寂原木",
        summary="Hinoki and smoked cedar craftsmanship, mineral shikkui lime plaster, shoji-inspired diffusive daylight, low calm horizons, and deeply restrained negative space.",
        sky_kelvin=6600,
        sun_kelvin=5450,
        sun_elevation_deg=28.0,
        cove_led_kelvin=3000,
        downlight_kelvin=4000,
        albedo_ceiling=0.74,
        wall_finish="natural Japanese shikkui lime-straw mineral plaster with serene matte texture",
        floor_finish="narrow-plank matte hinoki / smoked oak timber paired with dark honed basalt threshold stone",
        joinery_finish="straight-grain Japanese cedar & charred yakisugi dark timber accents with precision mortise reveals",
        metal_accent="matte blackened bronze and smoked steel",
        textile_palette="stone-washed indigo-charcoal linen, warm rice-paper ivory diffusive sheer, woven rush & natural wool rug",
        signature_props="low sculptural dark ceramic ikebana vessel with single twisted branch, paper lantern ambient glow, handmade tea tray",
        micro_imperfections="delicate straw flecks in shikkui plaster, fine straight wood pores, gentle grazing sheen on hand-planed cedar",
        color_palette_hex=("#E9E4DA", "#C4B59F", "#7D6B57", "#2B2622", "#59544C"),
    ),
    "tropical-modern": StylePreset(
        slug="tropical-modern",
        name="Tropical Modern",
        name_zh="热带现代度假",
        summary="Deep shaded overhangs, Burmese teak timber soffits, honed limestone floors, wide cracked-open terrace doors with coastal breeze sheer, and post-rain stone reflection.",
        sky_kelvin=6500,
        sun_kelvin=5600,
        sun_elevation_deg=34.0,
        cove_led_kelvin=3000,
        downlight_kelvin=4000,
        albedo_ceiling=0.75,
        wall_finish="warm coral-free honed cream limestone plaster and fluted tropical teak accent panels",
        floor_finish="large-format matte honed cream travertine indoor tiles transitioning seamlessly onto damp post-rain basalt terrace pavers",
        joinery_finish="natural oiled Burmese teak veneer with vertical ventilated louver detailing and 2mm rounded arrises",
        metal_accent="weather-patinated bronze and matte dark charcoal slimline terrace door mullions",
        textile_palette="airy white coastal linen sheer billowing inward, raw rattan weave, warm sand outdoor-grade Belgian cotton upholstery",
        signature_props="lush braided ficus & exterior olive trees silhouetted through open sliding glazing, coarse terracotta amphora urn with river pebbles",
        micro_imperfections="subtle post-rain specular puddle transition on exterior terrace stone, natural oiled teak grain contrast, gentle breeze-rippled translucent sheer",
        color_palette_hex=("#ECE7DD", "#BFA582", "#7C5B3B", "#2F2B26", "#4E6148"),
    ),
}

ROOM_SPECS: dict[str, dict[str, Any]] = {
    "living": {
        "name": "Living Loft & Media Lounge",
        "name_zh": "客餐厅起居空间",
        "lens_mm": 35,
        "foreground_bokeh": "subtle soft-focus edge of foreground sculptural marble coffee table or cognac leather armchair shoulder",
        "occupant_action": "a single homeowner walking casually past the sunlit window carrying a ceramic coffee cup, captured with soft 1/15s tripod motion blur while architecture remains tack-sharp",
    },
    "bedroom": {
        "name": "Master Bedroom Suite",
        "name_zh": "主卧套房",
        "lens_mm": 38,
        "foreground_bokeh": "gentle foreground out-of-focus edge of tufted velvet bed-end bench or draped cashmere throw",
        "occupant_action": "a person gently adjusting the sunlit linen curtain by the terrace window, rendered with subtle 1/15s slow-shutter motion trail while bed and walls stay razor-sharp",
    },
    "kitchen": {
        "name": "Architectural Kitchen & Island",
        "name_zh": "极简厨房与中岛",
        "lens_mm": 40,
        "foreground_bokeh": "softly blurred foreground edge of stoneware fruit bowl or walnut counter barstool",
        "occupant_action": "someone pouring morning filter coffee at the stone island, softened by authentic 1/15s tripod slow-shutter motion blur",
    },
    "dining": {
        "name": "Architectural Dining Room",
        "name_zh": "建筑感餐厅",
        "lens_mm": 42,
        "foreground_bokeh": "subtle out-of-focus foreground curve of sculpted oak dining chair back and hotel-folded Belgian linen napkin",
        "occupant_action": "host placing a ceramic carafe on the sunlit walnut dining table with delicate 1/15s motion trail",
    },
    "bathroom": {
        "name": "Spa Ensuite Bathroom",
        "name_zh": "主卫浴疗空间",
        "lens_mm": 28,
        "foreground_bokeh": "gentle foreground framing edge of architectural fluted glass shower screen or stacked linen hand towels",
        "occupant_action": "none (serene unoccupied architectural spa composition)",
    },
    "study": {
        "name": "Quiet Architectural Study",
        "name_zh": "静谧建筑书房",
        "lens_mm": 40,
        "foreground_bokeh": "soft foreground corner of smoked walnut desk ledge and brass task lamp",
        "occupant_action": "architect reaching for a book along the sunlit shelving wall with restrained 1/15s tripod motion blur",
    },
    "foyer": {
        "name": "Entry Gallery & Dressing Foyer",
        "name_zh": "玄关画廊与衣帽间",
        "lens_mm": 32,
        "foreground_bokeh": "subtle foreground architectural door jamb framing edge in soft bokeh",
        "occupant_action": "person passing calmly through the sunlit gallery threshold with gentle 1/15s motion trail",
    },
}


@dataclass
class CompiledPromptPack:
    """Structured two-stage photography prompt & Cycles rig bundle."""

    room: str
    style: str
    style_name: str
    style_name_zh: str
    time_of_day: str
    stage2_occupants: bool
    stage1_cycles_rig: dict[str, Any]
    stage1_prompt: str
    stage2_refinement_prompt: str
    negative_prompt: str
    vlm_qa_audit_prompt: str
    style_preset: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def list_style_presets() -> list[dict[str, str]]:
    """Return summary table of all 6 built-in luxury architectural style presets."""
    return [
        {"slug": s.slug, "name": s.name, "name_zh": s.name_zh, "summary": s.summary}
        for s in STYLE_PRESETS.values()
    ]


def compile_architectural_prompts(
    *,
    room: str = "living",
    style: str = "milanese-quiet-luxury",
    stage2_occupants: bool = False,
    time_of_day: str = "afternoon_sun",
    lens_mm: int | None = None,
    aperture_f: float = 2.4,
    custom_notes: str = "",
) -> CompiledPromptPack:
    """
    Compile complete Stage-1 physical Cycles rig + Stage-2 100%-geometry-locked
    AI architectural photography refinement prompt + negative guardrails + VLM QA rubric.
    """
    if style not in STYLE_PRESETS:
        valid = ", ".join(sorted(STYLE_PRESETS.keys()))
        raise ValueError(f"Unknown style preset {style!r}. Valid presets: {valid}")
    room_key = room.lower().strip()
    rspec = ROOM_SPECS.get(room_key, ROOM_SPECS["living"])
    preset = STYLE_PRESETS[style]
    eff_lens = int(lens_mm or rspec["lens_mm"])

    tod_map = {
        "afternoon_sun": (
            f"45-degree oblique late-afternoon natural sunlight ({preset.sun_kelvin}K) streaming through "
            f"cracked-open floor-to-ceiling terrace glazing, casting crisp dappled volumetric shafts and soft "
            f"wall-wash gradient shadows balanced by cool {preset.sky_kelvin}K north sky bounce"
        ),
        "morning_mist": (
            f"crisp low-angle morning daylight ({preset.sun_kelvin + 250}K) with luminous misty {preset.sky_kelvin + 200}K "
            f"diffused sky fill and delicate pale grazing floor highlights"
        ),
        "blue_hour_cove": (
            f"deep Nordic twilight blue-hour exterior sky ({preset.sky_kelvin + 1400}K) contrasting dramatically "
            f"against creamy champagne {preset.cove_led_kelvin}K recessed architectural cove LEDs and neutral "
            f"{preset.downlight_kelvin}K ceiling downlights"
        ),
    }
    light_desc = tod_map.get(time_of_day, tod_map["afternoon_sun"])

    stage1_cycles_rig = {
        "camera_eye_height_m": 1.35,
        "camera_projection": "two_point_tilt_shift_vertical_locked",
        "lens_mm": eff_lens,
        "aperture_fstop": round(float(aperture_f), 1),
        "sun_oblique_angle_deg": 45.0,
        "sun_elevation_deg": preset.sun_elevation_deg,
        "sky_diffuse_kelvin": preset.sky_kelvin,
        "sun_kelvin": preset.sun_kelvin,
        "cove_under_cabinet_led_kelvin": preset.cove_led_kelvin,   # Strict 3000K law
        "ceiling_downlight_kelvin": preset.downlight_kelvin,       # Strict 4000K law
        "physical_albedo_ceiling": preset.albedo_ceiling,
        "micro_chamfer_mm": 1.8,
        "smudge_roughness_mix": 0.13,
        "cloth_throw_sheen": 0.85,
    }

    extra = f" Specific design notes: {custom_notes.strip()}." if custom_notes.strip() else ""

    stage1_prompt = (
        f"Editorial architectural photography of a {preset.name} {rspec['name']}, captured on a medium-format "
        f"digital camera with a {eff_lens}mm tilt-shift lens at 1.35m eye level, dead-straight two-point verticals, "
        f"f/{aperture_f:.1f} subtle shallow optical depth of field with {rspec['foreground_bokeh']}. "
        f"Lighting: {light_desc}; localized recessed architectural coves and under-cabinet LED strips strictly at "
        f"{preset.cove_led_kelvin}K creamy warm champagne and ceiling downlights strictly at {preset.downlight_kelvin}K neutral white. "
        f"Materials: {preset.wall_finish}; {preset.floor_finish}; {preset.joinery_finish}; {preset.metal_accent}; {preset.textile_palette}. "
        f"Styling: {preset.signature_props}. Micro-realism: {preset.micro_imperfections}.{extra} "
        f"Shot for Architectural Digest Italia / Wallpaper*, natural filmic dynamic range, grounded 200mm contact shadows."
    )

    occupant_clause = (
        f" Inject authentic editorial architectural life using a locked tripod 1/15s slow-shutter exposure: "
        f"{rspec['occupant_action']} — zero frozen plastic mannequins, zero faces staring at camera."
        if stage2_occupants and room_key != "bathroom"
        else " Keep the composition serenely unoccupied with pure spatial calm and breathing natural light."
    )

    stage2_refinement_prompt = (
        "STAGE-2 GEOMETRY-LOCKED ARCHITECTURAL PHOTOGRAPHY REFINEMENT (IMAGE-TO-IMAGE): "
        "Preserve 100.0% of the input Cycles render's architectural geometry, wall planes, cabinet door divisions, "
        "window mullions, furniture proportions, and camera perspective without moving, adding, or distorting any "
        "structural element. Upgrade ONLY photographic micro-textures and optical light response to medium-format "
        f"magazine print quality ({preset.name}, {eff_lens}mm f/{aperture_f:.1f} tilt-shift, 1.35m eye level): "
        f"enhance {preset.micro_imperfections}; preserve open-pore wood oil grain and woven textile threads without "
        "denoiser wax-smearing; preserve grounded dark contact crevices without crushing dark walnut or leather to "
        f"pure black; keep {preset.cove_led_kelvin}K cove LEDs creamy champagne (never coral orange) and "
        f"{preset.downlight_kelvin}K downlights crisp neutral white; keep sunlit translucent sheer voile delicately "
        f"modulated with natural vertical pleat shading (never clipped flat white).{occupant_clause}{extra}"
    )

    negative_prompt = (
        "tilted converging vertical walls, wide-angle fisheye distortion, global yellow tungsten soup cast, "
        "coral or salmon orange LED wall wash, crushed dead-black RGB(0,0,0) dark timber or shadows, "
        "wax-smeared plastic denoised fabric, razor-sharp 90-degree CG edges, flat uniform scalar specular gloss, "
        "refraction glass-wrap plastic sheer curtains, S-curved procedural fake wood grain, repeating tiled artwork "
        "seams, floating furniture shadows, unrequested added furniture, stiff mannequin people, oversaturated HDR, "
        "watermarks, text overlays."
    )

    vlm_qa_audit_prompt = (
        f"You are an editorial architectural photography QA inspector auditing a {preset.name} {rspec['name']} render "
        "against ArchLux physical gates (G1–G15). Inspect pixel-by-pixel and report ONLY concrete defects with exact "
        "image coordinates: (1) Global yellow/amber cast or coral-orange LED wash [G2/G6/G9]; "
        "(2) Clipped dead-flat white sheer curtains lacking vertical fold modulation [G5/G10]; "
        "(3) Crushed dead-black shadow blocks hiding dark walnut/leather grain [G12]; "
        "(4) Floating furniture, levitating planters, or missing contact shadows [G7/G14]; "
        "(5) Repeating tiled textures on artwork/walls, plastic flat roughness, or razor 90-degree edges [G8/G13/G15]; "
        "(6) Any wall or cabinetry distortion introduced by Stage-2 refinement. "
        "Output JSON: {passed: bool, score_0_100: float, defects: [{gate, region, fix_action}]}."
    )

    return CompiledPromptPack(
        room=room_key,
        style=preset.slug,
        style_name=preset.name,
        style_name_zh=preset.name_zh,
        time_of_day=time_of_day,
        stage2_occupants=bool(stage2_occupants),
        stage1_cycles_rig=stage1_cycles_rig,
        stage1_prompt=stage1_prompt,
        stage2_refinement_prompt=stage2_refinement_prompt,
        negative_prompt=negative_prompt,
        vlm_qa_audit_prompt=vlm_qa_audit_prompt,
        style_preset=preset.to_dict(),
    )


def format_prompt_pack(pack: CompiledPromptPack, fmt: str = "markdown") -> str:
    """Serialize a compiled prompt pack to `json`, `markdown`, or plain `text`."""
    if fmt == "json":
        return json.dumps(pack.to_dict(), indent=2, ensure_ascii=False)
    if fmt == "text":
        return (
            f"=== STAGE 1 (CYCLES RIG + BASE PROMPT) [{pack.style_name} · {pack.room}] ===\n"
            f"{pack.stage1_prompt}\n\n"
            f"=== STAGE 2 (100% GEOMETRY-LOCKED REFINEMENT) ===\n"
            f"{pack.stage2_refinement_prompt}\n\n"
            f"=== NEGATIVE GUARDRAILS ===\n"
            f"{pack.negative_prompt}\n"
        )
    # Default: crisp Swiss Markdown
    rig = pack.stage1_cycles_rig
    return "\n".join(
        [
            f"# ArchLux Two-Stage Photography Prompt — {pack.style_name} ({pack.style_name_zh})",
            "",
            f"- **Room**: `{pack.room}` · **Time of Day**: `{pack.time_of_day}` · **1/15s Motion-Blurred Occupants**: `{pack.stage2_occupants}`",
            f"- **Stage-1 Physical Rig**: `{rig['camera_eye_height_m']}m` eye level · `{rig['lens_mm']}mm` f/`{rig['aperture_fstop']}` tilt-shift · `{rig['sun_oblique_angle_deg']}°` sun (`{rig['sun_kelvin']}K`) · `{rig['sky_diffuse_kelvin']}K` sky · `{rig['cove_under_cabinet_led_kelvin']}K` cove LEDs · `{rig['ceiling_downlight_kelvin']}K` downlights · Albedo `<= {rig['physical_albedo_ceiling']}`",
            "",
            "## Stage 1 — Physical Camera & Cycles Lighting Prompt",
            f"> {pack.stage1_prompt}",
            "",
            "## Stage 2 — 100% Geometry-Locked AI Photography Refinement",
            f"> {pack.stage2_refinement_prompt}",
            "",
            "## Negative Guardrails",
            f"`{pack.negative_prompt}`",
            "",
            "## VLM QA Self-Audit Prompt",
            f"> {pack.vlm_qa_audit_prompt}",
            "",
        ]
    )
