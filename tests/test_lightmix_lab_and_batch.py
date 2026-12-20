"""Tests for ArchLux v0.6.3: LG_Downlight wiring, Kelvin LightMix tint shifting,
multi-room batch exposure solver, and zero-CDN LightMix Lab HTML exporter."""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pytest

from archlux import __version__
from archlux.cli import main as cli_main
from archlux.lightmix_lab import export_lightmix_lab_html
from archlux.lighting import classify_lightgroup
from archlux.studio_benchmark import BENCHMARK_SCENE_SPECS, build_synthetic_studio_scene
from archlux.studio_stack import (
    StudioStackConfig,
    apply_lightmix,
    compose_studio_stack,
    kelvin_shift_multiplier,
    solve_multi_room_batch,
    write_multilayer_exr,
)


def test_classify_lightgroup_supports_5_channels_including_downlight() -> None:
    assert classify_lightgroup("L_Sun_Daylight", "SUN") == "LG_Sun"
    assert classify_lightgroup("L_Living_WinPortal", "AREA", is_portal=True) == "LG_Sky"
    assert classify_lightgroup("L_Ceiling_Downlight_01", "AREA") == "LG_Downlight"
    assert classify_lightgroup("L_Recessed_Spot_4000K", "SPOT") == "LG_Downlight"
    assert classify_lightgroup("L_TrackSpot_Art", "SPOT") == "LG_Downlight"
    assert classify_lightgroup("L_DryKit_BackGlow", "AREA") == "LG_CoveLED"
    assert classify_lightgroup("L_Dining_Pendant", "POINT") == "LG_Pendant"


def test_kelvin_shift_multiplier_and_tinted_lightmix_cool_coral_cove() -> None:
    ident = kelvin_shift_multiplier(3000.0, 3000.0)
    assert ident == pytest.approx((1.0, 1.0, 1.0), abs=1e-3)

    cool_mult = kelvin_shift_multiplier(2600.0, 3200.0)
    # Luminance-preserving (0.2126 R + 0.7152 G + 0.0722 B == 1.0)
    luma = 0.2126 * cool_mult[0] + 0.7152 * cool_mult[1] + 0.0722 * cool_mult[2]
    assert luma == pytest.approx(1.0, abs=1e-2)
    assert cool_mult[2] > cool_mult[0]  # shifts away from red/coral toward cleaner champagne

    layers = build_synthetic_studio_scene("S02_Deep_Dining_DryKitchen", width=96, height=54)
    untinted = apply_lightmix(layers.beauty, layers.lightgroups, {"LG_CoveLED": 1.0})
    tinted = apply_lightmix(
        layers.beauty,
        layers.lightgroups,
        {"LG_CoveLED": 1.0},
        tints={"LG_CoveLED": cool_mult},
    )
    # R - B warm cast strictly drops after shifting LG_CoveLED from 2600K -> 3200K
    rb_before = float((untinted[:, :, 0] - untinted[:, :, 2]).mean())
    rb_after = float((tinted[:, :, 0] - tinted[:, :, 2]).mean())
    assert rb_after < rb_before

    # Compose through StudioStackConfig.lightmix_tints cleanly
    comp, _ = compose_studio_stack(
        layers,
        StudioStackConfig(lightmix_tints={"LG_CoveLED": cool_mult}),
    )
    assert comp.shape == layers.beauty.shape
    assert np.isfinite(comp).all()


def test_solve_multi_room_batch_aligns_exposure_across_4_rooms() -> None:
    scenes = {
        spec.scene_id: build_synthetic_studio_scene(spec.scene_id, width=128, height=72)
        for spec in BENCHMARK_SCENE_SPECS
    }
    batch = solve_multi_room_batch(scenes)
    assert batch["room_count"] == 4
    assert 0.16 <= batch["shared_target_midtone_linear"] <= 0.28
    assert batch["exposure_spread_ev_after_batch"] <= batch["exposure_spread_ev_before"]
    assert batch["exposure_spread_ev_after_batch"] < 0.25

    for spec in BENCHMARK_SCENE_SPECS:
        r = batch["rooms"][spec.scene_id]
        assert r["room_archetype"] == spec.expected_archetype
        assert -1.25 <= r["exposure_ev_offset"] <= 1.25
        assert r["dark_wood_lift_ratio"] >= 1.0


def test_export_lightmix_lab_html_zero_cdn_default_and_exr_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 1. Default 4-room clean-room export
    out_default = tmp_path / "lightmix_default.html"
    info = export_lightmix_lab_html(out_default, max_width=192)
    assert info["scene_count"] == 4
    assert out_default.is_file() and 20_000 < info["size_bytes"] < 400_000

    html = out_default.read_text(encoding="utf-8")
    assert f"v{__version__}" in html
    assert "http://" not in html and "https://" not in html
    m = re.search(r"window\.__ARCHLUX_LIGHTMIX_DATA__\s*=\s*(\{.*?\});", html)
    assert m is not None
    payload = json.loads(m.group(1))
    assert payload["scene_count"] == 4
    s0 = payload["scenes"][0]
    for required_pass in ("beauty", "LG_Sky", "LG_CoveLED", "LG_Downlight", "ao", "diff_col", "wood_mask", "reflect", "trans", "depth"):
        assert required_pass in s0["passes"]

    # 2. Export from a real written Multi-Layer .exr via CLI `archlux lightmix-lab`
    exr_dir = tmp_path / "exrs"
    s02 = build_synthetic_studio_scene("S02_Deep_Dining_DryKitchen", width=128, height=72)
    exr_p = write_multilayer_exr(s02, exr_dir / "dining_layers.exr")

    out_exr_html = tmp_path / "dining_lightmix.html"
    rc = cli_main(["lightmix-lab", "--exr", str(exr_p), "--max-width", "128", "--out-html", str(out_exr_html)])
    assert rc == 0
    cli_res = json.loads(capsys.readouterr().out)
    assert cli_res["scene_count"] == 1
    assert cli_res["scene_ids"] == ["dining_layers"]
    assert out_exr_html.is_file()

    # 3. Export from an --exr-dir directory
    out_dir_html = tmp_path / "dir_lightmix.html"
    dir_res = export_lightmix_lab_html(out_dir_html, exr_dir=exr_dir, max_width=128)
    assert dir_res["scene_count"] == 1
    assert out_dir_html.is_file()
