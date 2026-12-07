"""Unit tests for ArchLux v0.5.0 Two-Stage Editorial Photography Prompt Compiler."""

from __future__ import annotations

import json

import pytest

from archlux.prompt_compiler import (
    STYLE_PRESETS,
    compile_architectural_prompts,
    format_prompt_pack,
    list_style_presets,
)


EXPECTED_STYLE_SLUGS = {
    "milanese-quiet-luxury",
    "roman-travertine-wabi-sabi",
    "swiss-minimalist",
    "nordic-warm-oak",
    "tokyo-japandi",
    "tropical-modern",
}


def test_six_luxury_style_presets_registered() -> None:
    presets = list_style_presets()
    assert len(presets) == 6
    assert {p["slug"] for p in presets} == EXPECTED_STYLE_SLUGS
    for p in presets:
        assert p["name"] and p["name_zh"] and p["summary"]


@pytest.mark.parametrize("style_slug", sorted(EXPECTED_STYLE_SLUGS))
def test_every_style_enforces_physical_lighting_and_albedo_laws(style_slug: str) -> None:
    pack = compile_architectural_prompts(room="living", style=style_slug)
    rig = pack.stage1_cycles_rig
    assert rig["camera_eye_height_m"] == 1.35
    assert rig["sun_oblique_angle_deg"] == 45.0
    assert rig["cove_under_cabinet_led_kelvin"] == 3000
    assert rig["ceiling_downlight_kelvin"] == 4000
    assert rig["physical_albedo_ceiling"] <= 0.76
    assert "3000K" in pack.stage1_prompt
    assert "4000K" in pack.stage1_prompt
    assert "1.35m" in pack.stage1_prompt


def test_stage2_occupants_injects_slow_shutter_motion_blur() -> None:
    pack_with = compile_architectural_prompts(room="living", style="milanese-quiet-luxury", stage2_occupants=True)
    pack_without = compile_architectural_prompts(room="living", style="milanese-quiet-luxury", stage2_occupants=False)

    assert "1/15s" in pack_with.stage2_refinement_prompt
    assert "motion blur" in pack_with.stage2_refinement_prompt.lower()
    assert "100.0%" in pack_with.stage2_refinement_prompt
    assert "1/15s" not in pack_without.stage2_refinement_prompt
    assert "unoccupied" in pack_without.stage2_refinement_prompt.lower()


def test_stage2_bathroom_remains_unoccupied_even_when_flag_enabled() -> None:
    pack = compile_architectural_prompts(room="bathroom", style="swiss-minimalist", stage2_occupants=True)
    assert "unoccupied" in pack.stage2_refinement_prompt.lower()
    assert "1/15s" not in pack.stage2_refinement_prompt


def test_time_of_day_modes_and_custom_optics_override() -> None:
    pack = compile_architectural_prompts(
        room="kitchen",
        style="nordic-warm-oak",
        time_of_day="blue_hour_cove",
        lens_mm=32,
        aperture_f=2.2,
        custom_notes="fluted smoked oak island with brushed brass faucet",
    )
    assert pack.stage1_cycles_rig["lens_mm"] == 32
    assert pack.stage1_cycles_rig["aperture_fstop"] == 2.2
    assert "blue-hour" in pack.stage1_prompt.lower()
    assert "32mm" in pack.stage1_prompt
    assert "f/2.2" in pack.stage1_prompt
    assert "fluted smoked oak island" in pack.stage1_prompt
    assert "fluted smoked oak island" in pack.stage2_refinement_prompt


def test_unknown_style_raises_value_error() -> None:
    with pytest.raises(ValueError, match="Unknown style preset"):
        compile_architectural_prompts(room="living", style="nonexistent-style-xyz")


def test_format_prompt_pack_markdown_json_and_text() -> None:
    pack = compile_architectural_prompts(room="bedroom", style="tokyo-japandi", stage2_occupants=True)
    md = format_prompt_pack(pack, fmt="markdown")
    js = format_prompt_pack(pack, fmt="json")
    txt = format_prompt_pack(pack, fmt="text")

    assert "Stage 1" in md and "Stage 2" in md and "VLM QA" in md
    parsed = json.loads(js)
    assert parsed["style"] == "tokyo-japandi"
    assert parsed["stage2_occupants"] is True
    assert "STAGE 1" in txt and "STAGE 2" in txt


def test_vlm_qa_audit_prompt_references_gates_g1_to_g15() -> None:
    pack = compile_architectural_prompts(room="dining", style="tropical-modern")
    assert "G1–G15" in pack.vlm_qa_audit_prompt
    assert "G12" in pack.vlm_qa_audit_prompt
    assert "score_0_100" in pack.vlm_qa_audit_prompt
