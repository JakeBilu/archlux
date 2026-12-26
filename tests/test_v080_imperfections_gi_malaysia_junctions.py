"""Measured finishes, GI transport, Malaysian screening and construction details (G23–G26)."""

from __future__ import annotations

import inspect
import json
import math
import shutil
import subprocess
from itertools import combinations
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import pytest

from archlux import architectural_junctions as aj
from archlux import cli
from archlux import surface_imperfections as finish
from archlux.gi_transport import (
    estimate_multibounce_radiosity_equilibrium,
    solve_tropical_gi_profile,
)
from archlux.lint_gate import (
    ArchLuxGateError,
    lint_architectural_junction_detailing,
    lint_malaysian_ubbl_tropical_compliance,
    lint_path_guiding_gi_transport,
    lint_wet_area_drop_and_plinth,
)
from archlux.malaysia_standards import audit_malaysia_standards
from archlux.plan_schema import (
    ArchitecturalPlan,
    RoomSpec,
    WindowSpec,
    build_demo_milan_suite_plan,
)
from archlux.swatch_pbr import synthesize_swatch_pbr

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "docs" / "examples"
LINE = [(0, 0), (1.2, 0)]


def _maps(h=180, w=256, roughness=0.4):
    return {"roughness": np.full((h, w), roughness, np.float32), "albedo": np.full((h, w, 3), 0.8, np.float32)}


def _unit(maps):
    for k, a in maps.items():
        assert a.dtype == np.float32
        assert np.isfinite(a).all() and np.min(a) >= (-1 if k == "normal_xyz" else 0) and np.max(a) <= 1
    np.testing.assert_allclose(np.linalg.norm(maps["normal_xyz"], axis=-1), 1, atol=2e-7)
    np.testing.assert_allclose(2 * maps["normal_gl"] - 1, maps["normal_xyz"], atol=1.3e-7)


@pytest.mark.parametrize("pattern", ["circular_cloth", "finger_smudge"])
def test_wipe_area_and_fresnel_response(pattern):
    maps = _maps()
    base = maps["roughness"].copy()
    head_on, grazing = (
        finish.apply_cleaning_wipe_microtraces(maps, pattern=pattern, view_angle_deg=a) for a in (0, 85)
    )
    np.testing.assert_array_equal(head_on["roughness"], base)
    np.testing.assert_array_equal(grazing["albedo"], maps["albedo"])
    np.testing.assert_array_equal(maps["roughness"], base)
    changed = grazing["roughness"] - base
    assert np.mean(changed > 0) == pytest.approx(0.14, abs=1 / base.size)
    assert 0.04 < changed.max() <= 0.045001
    _unit(grazing)


def test_fresnel_bounded_even_at_tangent():
    angles = np.linspace(0, 90, 10001)
    weight = finish.grazing_fresnel_weight(angles)
    assert np.all(np.diff(weight) >= 0)
    assert weight.min() == 0 and weight.max() == 1
    assert np.all(weight[angles < 60] == 0)
    assert weight[-1] == pytest.approx(1)
    output = finish.apply_cleaning_wipe_microtraces(_maps(1, len(angles), 0.99), view_angle_deg=angles)
    _unit(output)
    assert float(output["roughness"].max()) == 1


def test_actual_swatch_buffer_and_chained_modifiers_are_independent():
    rng = np.random.default_rng(37)
    swatch = synthesize_swatch_pbr(rng.random((128, 192, 3), dtype=np.float32))
    original = swatch.roughness.copy()
    maps = finish.apply_cleaning_wipe_microtraces(swatch)
    assert set(maps) == set(swatch.to_map_dict())
    tiled = finish.apply_rectified_tile_lay_variance(maps)
    np.testing.assert_array_equal(swatch.roughness, original)
    assert not np.shares_memory(tiled["albedo"], swatch.albedo)
    _unit(tiled)


def test_trowel_and_stipple_are_distinct_frequency_bands():
    maps = _maps(304, 700)
    both = finish.apply_skimmed_plaster_and_roller_stipple(maps, size_m=(0.7, 0.304), max_albedo=1)
    grain = finish.apply_skimmed_plaster_and_roller_stipple(maps, trowel_amp_mm=0, size_m=(0.7, 0.304))
    assert np.max(both["albedo"]) <= 0.76
    assert grain["height"].std() > 0.0005
    assert (both["height"] - grain["height"]).std() > 0.01
    assert np.ptp(both["normal_xyz"][..., 0]) > 0.01
    assert np.ptp(both["height"] - grain["height"]) <= 0.18 + 1e-5
    _unit(both)


def test_tile_grid_uses_measured_bevel_grout_and_per_tile_slope():
    # Four pixels per millimetre across a 2 mm joint.
    tile = finish.apply_rectified_tile_lay_variance(_maps(8, 64), size_m=(0.016, 0.01), origin_m=(0.592, 0.5))
    grout = tile["roughness"] >= 0.82
    assert np.flatnonzero(grout[0]).tolist() == list(range(28, 36))
    assert np.all(tile["ao"][grout] < 0.8)
    assert np.all(tile["height"][grout] < 0.5)
    assert np.flatnonzero(tile["normal_xyz"][0, :, 2] < 0.8).tolist() == [26, 27, 36, 37]
    assert tile["normal_xyz"][0, 26, 0] > 0 and tile["normal_xyz"][0, 36, 0] < 0
    np.testing.assert_array_equal(tile["normal_xyz"][0, 1], tile["normal_xyz"][0, 24])
    assert not np.array_equal(tile["normal_xyz"][0, 1], tile["normal_xyz"][0, 40])
    _unit(tile)


def test_negative_tile_coordinates_and_tilt_bound():
    m = _maps(320, 512)
    a, b = [finish.apply_rectified_tile_lay_variance(m, origin_m=(-1.33, -0.7)) for _ in range(2)]
    n = a["normal_xyz"]
    np.testing.assert_array_equal(n, b["normal_xyz"])
    tilt = np.rad2deg(np.arctan2(np.hypot(n[..., 0], n[..., 1]), n[..., 2]))
    assert 0.1 < np.max(tilt[tilt < 1]) <= 0.180001
    assert np.unique(n[..., 0]).size >= 8


def test_phenolic_band_width_bending_and_handle_polish():
    m = _maps(100, 2400)
    flat = finish.apply_hpl_phenolic_seam_and_edge_wear(m)
    bent = finish.apply_hpl_phenolic_seam_and_edge_wear(m, radius_mm=65)
    formed = finish.apply_hpl_phenolic_seam_and_edge_wear(m, post_formed=True)
    assert np.count_nonzero(flat["albedo"][50, :, 0] < 0.25) == 6
    for result in (bent, formed):
        np.testing.assert_array_equal(result["albedo"], m["albedo"])
        assert result["roughness"][44, 2135] < 0.322
        assert result["roughness"][44, 150] == pytest.approx(0.4)
    _unit(flat)


@pytest.mark.parametrize(
    "function,kwargs",
    [
        (finish.apply_cleaning_wipe_microtraces, {"coverage": -0.1}),
        (finish.apply_cleaning_wipe_microtraces, {"view_angle_deg": np.nan}),
        (finish.apply_skimmed_plaster_and_roller_stipple, {"roller_grain_mm": 0}),
        (finish.apply_rectified_tile_lay_variance, {"tile_size_mm": (3, 10)}),
        (finish.apply_hpl_phenolic_seam_and_edge_wear, {"radius_mm": -1}),
    ],
)
def test_invalid_finish_parameters(function, kwargs):
    with pytest.raises(ValueError):
        function(_maps(), **kwargs)


def test_profile_aperture_and_latitude_dependencies():
    profiles = [solve_tropical_gi_profile(wfr) for wfr in (0, 0.08, 0.2, 0.35, 1.6)]
    for key, lo, hi in (
        ("max_bounces", 32, 40),
        ("diffuse_bounces", 16, 20),
        ("glossy_bounces", 12, 16),
        ("transmission_bounces", 16, 20),
    ):
        series = [p["cycles"][key] for p in profiles]
        assert series == sorted(series, reverse=True)
        assert series[0] == hi and series[-1] == lo
    for p in profiles:
        c = p["cycles"]
        assert c["use_guiding"] and c["use_light_tree"]
        assert c["sample_clamp_direct"] == 0
        assert 32 <= c["sample_clamp_indirect"] <= 55
        assert 0.25 <= c["blur_glossy"] <= 0.38
        assert 0.53 <= p["sky"]["sun_angle_deg"] <= 0.85
        assert (
            c["guiding_training_samples"]
            > solve_tropical_gi_profile(p["aperture_wfr"], False)["cycles"]["guiding_training_samples"]
        )
    assert (
        profiles[0]["sky"]["sun_elevation_deg"]
        > solve_tropical_gi_profile(0.1, latitude_deg=45)["sky"]["sun_elevation_deg"]
    )


def test_radiosity_equal_surfaces_closed_form_and_escape():
    for n in (1, 2, 6):
        for wfr in (0, 0.2, 0.7):
            r = estimate_multibounce_radiosity_equilibrium([0.6] * n, wfr, 25, 50)
            expected = 1 / (1 - 0.6 * (1 - r["escape_fraction"]))
            assert r["bounce_amplification"] == pytest.approx(expected)
            assert r["cove_to_downlight_ratio"] == 0.5
            assert r["delta_uv"] < 1e-12
            assert r["absorbed_watts"] + r["escaped_watts"] == pytest.approx(75)
            assert r["escaped_watts"] > 0 if wfr else r["escaped_watts"] == 0


def test_radiosity_matches_direct_matrix_solve_and_color_shift():
    surfaces = {"ceiling": (0.75, 0.72, 0.68), "wall": (0.72, 0.36, 0.16), "floor": (0.22, 0.18, 0.12)}
    r = estimate_multibounce_radiosity_equilibrium(surfaces, 0.1, 30, 60)
    rho = np.array(list(surfaces.values()))
    factors = (np.ones((3, 3)) - np.eye(3)) / 2.1
    channels = [
        np.linalg.solve(np.eye(3) - np.diag(rho[:, i]) @ factors, np.full(3, source / 3)).sum()
        for i, source in enumerate(r["incident_rgb"])
    ]
    np.testing.assert_allclose(channels, r["equilibrium_rgb"], rtol=1e-12)
    assert r["delta_uv"] > 0.005
    assert r["equilibrium_cove_watts"] + r["equilibrium_downlight_watts"] == pytest.approx(r["steady_state_watts"])
    assert r["equilibrium_cove_to_downlight_ratio"] > r["cove_to_downlight_ratio"]
    assert r["equilibrium_uv"][0] > r["source_uv"][0]
    assert abs(r["energy_residual_watts"]) < 1e-10


def test_zero_watt_cavity_is_json_safe():
    r = estimate_multibounce_radiosity_equilibrium([0.76], 0, 0, 0)
    json.dumps(r, allow_nan=False)
    assert r["delta_uv"] == r["steady_state_watts"] == 0
    assert r["cove_to_downlight_ratio"] is None


@pytest.mark.parametrize(
    "rho,wfr,watts",
    [([], 0, 1), ([1], 0, 1), ([-0.1], 1, 1), ([0.6], -1, 1), ([np.nan], 0, 1), ([0.5], 0, -1), ([0.5], 0, np.inf)],
)
def test_radiosity_rejects_nonphysical_inputs(rho, wfr, watts):
    with pytest.raises(ValueError):
        estimate_multibounce_radiosity_equilibrium(rho, wfr, watts, 0)


def test_g23_all_required_failures_and_strict_mode():
    broken = {
        "aperture_wfr": 0.1,
        "sample_clamp_direct": 0.01,
        "diffuse_bounces": 11,
        "lights": [{"type": "AREA", "is_portal": True, "hide_render": True}],
        "room_albedos": {"wall": [0.7, 0.781, 0.7]},
        "dielectric_ior": 1.329,
        "cove_kelvin": 4000,
        "downlight_kelvin": 3000,
    }
    report = lint_path_guiding_gi_transport(broken, strict=False)
    assert {v.target for v in report.violations} == {
        "sample_clamp_direct",
        "diffuse_bounces",
        "window_portals",
        "diffuse_albedo",
        "dielectric_ior",
        "cove_kelvin",
    }
    with pytest.raises(ArchLuxGateError):
        lint_path_guiding_gi_transport(broken)


def test_g23_thresholds_and_portal_accounting():
    receipt = {
        "daylit": False,
        "diffuse_bounces": 12,
        "sample_clamp_direct": 0.0,
        "materials": [{"diffuse_albedo": 0.78, "ior": 1.33}, {"metallic": 1, "ior": 1.2, "albedo": 0.95}],
    }
    assert lint_path_guiding_gi_transport(receipt).passed
    receipt.update(window_count=2, portals=[{"is_portal": True}])
    assert not lint_path_guiding_gi_transport(receipt, strict=False).passed
    receipt["portals"].append({"is_portal": True})
    assert lint_path_guiding_gi_transport(receipt).passed
    receipt["diffuse_bounces"] = np.nan
    assert not lint_path_guiding_gi_transport(receipt, strict=False).passed


def _bedroom(**overrides):
    return {
        "room_type": "bedroom",
        "width_mm": 2000,
        "area_m2": 9.3,
        "ceiling_height_mm": 2600,
        "window_area_m2": 0.93,
        "operable_area_m2": 0.465,
        **overrides,
    }


def _failures(spec):
    return {r["rule"] for r in audit_malaysia_standards(spec)["checks"] if r["verdict"] == "FAIL"}


@pytest.mark.parametrize(
    "field,bad,rule",
    [
        ("area_m2", 9.2999, "floor_area"),
        ("width_mm", 1999, "clear_width"),
        ("ceiling_height_mm", 2499, "habitable_headroom"),
        ("window_area_m2", 0.929, "daylight"),
        ("operable_area_m2", 0.464, "natural_ventilation"),
    ],
)
def test_ubbl_first_bedroom_exact_thresholds(field, bad, rule):
    assert audit_malaysia_standards({"rooms": [_bedroom()]})["verdict"] == "PASS"
    assert _failures({"rooms": [_bedroom(**{field: bad})]}) == {rule}


def test_g24_report_keeps_advisories_out_of_hard_failures():
    for ceiling in (2500, 2599):
        spec = {"rooms": [_bedroom(ceiling_height_mm=ceiling)]}
        report = lint_malaysian_ubbl_tropical_compliance(spec)
        assert report.passed and not report.violations
        assert report.summary["verdict"] == "WARN"
        (warning,) = [c for c in report.summary["checks"] if c["verdict"] == "WARN"]
        assert warning["observed"] == ceiling and warning["threshold"] == 2600 and warning["unit"] == "mm"
    with pytest.raises(ArchLuxGateError):
        lint_malaysian_ubbl_tropical_compliance({"rooms": [_bedroom(width_mm=1999)]})


def test_g24_uses_room_order_and_narrowest_span():
    smaller = _bedroom(area_m2=6.5)
    assert not _failures({"rooms": [_bedroom(), smaller]})
    assert _failures({"rooms": [smaller, _bedroom()]}) == {"floor_area"}
    assert not _failures({"rooms": [smaller, _bedroom(is_first_bedroom=True)]})
    kitchen = _bedroom(room_type="kitchen", width_mm=3000, depth_mm=1500)
    assert not _failures({"rooms": [kitchen]})
    kitchen["depth_mm"] -= 1
    assert _failures({"rooms": [kitchen]}) == {"floor_area", "clear_width"}


def test_plan_and_json_clip_shared_window_and_exclude_fixed_glass():
    plan = ArchitecturalPlan(
        "demo",
        "Neutral rooms",
        "",
        rooms=[
            RoomSpec("a", "A", "", "bedroom", 3.1, 3, 0, 0),
            RoomSpec("b", "B", "", "bedroom", 3.1, 0, 6.2, 3),
        ],
        windows=[WindowSpec("w", 2.1, 0, 4.1, 0, head_z_m=1, cracked_open_m=1)],
    )
    a = audit_malaysia_standards(plan)
    assert a == audit_malaysia_standards(plan.to_dict())
    assert a["verdict"] == "PASS"
    windows = [r for r in a["checks"] if r["rule"] == "daylight"]
    assert len(windows) == 2
    assert all(r["observed"] == pytest.approx(100 / 9.3) for r in windows)
    plan.windows[0].window_type = "fixed"
    assert _failures(plan) == {"natural_ventilation"}
    assert lint_malaysian_ubbl_tropical_compliance(build_demo_milan_suite_plan()).passed


@pytest.mark.parametrize("room_type", ["bathroom", "store"])
def test_windowless_service_rooms_require_ducts_and_ach(room_type):
    room = {"room_type": room_type, "ceiling_mm": 2200, "ducted_exhaust": True, "mechanical_ach": 10}
    assert not _failures({"rooms": [room]})
    room.update(ceiling_mm=2199, ducted_exhaust=False, mechanical_ach=9.99)
    assert _failures({"rooms": [room]}) == {"service_headroom", "ducted_exhaust", "mechanical_ventilation"}


def test_stair_and_guard_thresholds():
    stairs = {"headroom_mm": 2000, "risers_mm": [177, 179, 180], "going_mm": 255}
    guard = {"height_mm": 1000, "clear_gap_mm": 100, "horizontal_rails": False}
    spec = {"stairs": [stairs], "balustrades": [guard]}
    assert not _failures(spec)
    stairs.update(headroom_mm=1999, risers_mm=[177, 181], going_mm=254)
    guard.update(height_mm=999, clear_gap_mm=101, horizontal_rails=True)
    assert _failures(spec) == {
        "stair_headroom",
        "riser",
        "riser_variance",
        "going",
        "guard_height",
        "sphere_test",
        "ladder_rails",
    }


@pytest.mark.parametrize("plinth,radius", [(False, 65), (True, 55)])
def test_hpl_cold_bend_and_sheet_boundaries(plinth, radius):
    item = {"material": "HPL", "recessed_plinth": plinth, "radius_mm": radius, "panel_width_mm": 1220}
    spec = {"joinery": [item]}
    assert not _failures(spec)
    item.update(radius_mm=radius - 1, panel_width_mm=1221)
    assert _failures(spec) == {"hpl_cold_bend", "hpl_sheet_width"}
    item.update(has_split_joint=True, post_formed=True)
    assert not _failures(spec)


@pytest.mark.parametrize(
    "zone,material,ok",
    [
        ("heavy_wet_kitchen", "Aluminum Honeycomb", True),
        ("heavy_wet_kitchen", "SS304", True),
        ("heavy_wet_kitchen", "tiled concrete", True),
        ("heavy_wet_kitchen", "HMR plywood", False),
        ("wet_kitchen", "raw particleboard", False),
        ("stove_splash", "standard MDF", False),
        ("dry_kitchen", "ENF multi-layer plywood", True),
        ("dry_kitchen", "HMR", True),
        ("dry_kitchen", "standard MDF", False),
    ],
)
def test_kitchen_substrate_matrix(zone, material, ok):
    assert audit_malaysia_standards({"joinery": [{"zone": zone, "material": material}]})["passed"] == ok


def test_exterior_glazing_glass_and_track_controls():
    row = {
        "location": "balcony",
        "profile": "slim-frame partition",
        "track": "flush trackless",
        "safety_glass": False,
    }
    assert _failures({"glazing": [row]}) == {
        "exterior_frame",
        "multipoint_lock",
        "stepped_weep_track",
        "safety_glass",
    }
    row.update(
        profile="heavy duty exterior aluminium",
        weather_rated=True,
        multi_point_lock=True,
        track="stepped weep",
        safety_glass=True,
    )
    assert not _failures({"glazing": [row]})
    row.update(location="interior", profile="slim-frame", track="flush")
    assert not _failures({"glazing": [row]})


def test_ac_plenum_soffit_condensate_and_curtain_exact_mm():
    cassette = {
        "type": "cassette",
        "soffit_mm": 2880,
        "ceiling_mm": 2600,
        "condensate_run_mm": 3500,
        "condensate_fall_mm": 35,
        "pelmet_clearance_mm": 180,
    }
    split = {"type": "wall_split", "condensate_slope": 0.01, "pelmet_clearance_mm": 220}
    spec = {"ac_units": [cassette, split]}
    assert not _failures(spec)
    cassette.update(soffit_mm=2879, beam_cut=True, condensate_fall_mm=34, pelmet_clearance_mm=179)
    split.update(pelmet_clearance_mm=221, access_manhole=True)
    assert _failures(spec) == {
        "cassette_plenum",
        "beam_cut",
        "condensate_fall",
        "pelmet_min",
        "pelmet_max",
        "split_manhole",
    }


@pytest.mark.parametrize(
    "room",
    [
        _bedroom(area_m2=0),
        _bedroom(width_mm=-1),
        _bedroom(operable_area_m2=2),
        _bedroom(ceiling_height_mm=np.nan),
        _bedroom(x0=1, y0=0, x1=1, y1=4),
    ],
)
def test_invalid_measurements_do_not_pass_or_produce_nan_json(room):
    report = audit_malaysia_standards({"rooms": [room]})
    assert report["verdict"] == "FAIL"
    json.dumps(report, allow_nan=False)


def _part(junction, role):
    return next(p for p in junction.parts if p.role == role)


def test_closed_solids_outward_faces_and_disjoint_standard_aabbs():
    for junction in aj.standard_junctions():
        assert all(p.volume_m3() > 0 for p in junction.parts)
        for a, b in combinations(junction.parts, 2):
            lo, hi = a.bounds
            p, q = b.bounds
            assert any(min(hi[i], q[i]) < max(lo[i], p[i]) for i in range(3)), (a.role, b.role)
        json.dumps(junction.to_dict(), allow_nan=False)


def test_shadow_channel_welded_perimeter_and_clear_board():
    square = [(0, 0), (4, 0), (4, 3), (0, 3), (0, 0)]
    junction = aj.build_gypsum_shadow_gap(square, 2.7)
    channel, board = junction.parts
    assert len(channel.vertices) == len(channel.faces) == 4 * len(channel.profile_mm)
    assert min(y for y, _ in board.profile_mm) > max(y for y, _ in channel.profile_mm)
    profile = channel.profile_mm
    assert profile[3][0] - profile[2][0] == pytest.approx(12)
    assert profile[3][1] - profile[4][1] == pytest.approx(15)
    assert len(set(channel.vertices)) == len(channel.vertices)


@pytest.mark.parametrize(
    "path",
    [
        [(0, 0)],
        [(0, 0), (1, 0), (1, 0)],
        [(0, 0), (1, 0), (0, 0)],
        [(0, 0), (1, 1), (1, 0), (0, 1)],
        [(0, 0), (0.003, 0), (0.003, 1)],
        [(0, 0), (np.inf, 0)],
    ],
)
def test_shadow_gap_rejects_ambiguous_or_collapsing_paths(path):
    with pytest.raises(ValueError):
        aj.build_gypsum_shadow_gap(path, 2.5)


def test_jolly_miter_bisects_corner_and_caps_do_not_coincide():
    junction = aj.build_wall_skirting_junction([(0, 0), (1, 0), (1, -1)])
    tile = junction.parts[0]
    n = len(tile.profile_mm)
    a, b = tile.vertices[n : n + 2]
    assert abs(b[0] - a[0]) == pytest.approx(abs(b[1] - a[1]))
    assert 0.0001 < math.dist(a, tile.vertices[2 * n]) < 0.0003
    flush = aj.build_wall_skirting_junction(LINE, "flush_plaster_reveal")
    assert _part(flush, "reveal_back").bounds[1][1] == pytest.approx(-0.010)
    assert _part(flush, "flush_plaster").bounds[0][2] - flush.parts[0].bounds[1][2] == pytest.approx(0.010)


def test_cove_sightline_led_and_pelmet_sections():
    cove = aj.build_anti_darkband_cove(LINE, 2.6, 2.78)
    assert cove.measurements["wash_clearance_mm"] > 0
    assert _part(cove, "upstand").bounds[0][2] > _part(cove, "cove_shelf").bounds[1][2]
    assert _part(cove, "led_strip").finish == "led"
    with pytest.raises(ValueError, match="sightline"):
        aj.build_anti_darkband_cove(LINE, 2.6, 2.65, lip_upstand_mm=32)
    pocket = aj.build_curtain_pelmet_pocket(3.1, 2.6)
    assert _part(pocket, "pelmet_backing").bounds[0][2] == pytest.approx(2.76)
    assert _part(pocket, "pelmet_return").bounds[0][1] == pytest.approx(0.2)
    assert len([p for p in pocket.parts if p.role.startswith("curtain_track")]) == 2


def test_cabinet_measured_clearances_and_notch():
    cabinet = aj.build_cabinet_with_service_void_and_scribes(door_count=3)
    assert _part(cabinet, "cabinet_back").bounds[0][1] == pytest.approx(0.035)
    assert _part(cabinet, "scribe").bounds[1][0] == pytest.approx(0.018)
    gable = _part(cabinet, "end_gable")
    assert (12.0, 92.0) in gable.profile_mm
    assert gable.bounds[1][2] == pytest.approx(2.39)
    assert _part(cabinet, "door_2").bounds[0][0] - _part(cabinet, "door_1").bounds[1][0] == pytest.approx(0.0018)
    assert _part(cabinet, "door_1").bounds[0][2] == pytest.approx(0.06)
    assert _part(cabinet, "toe_kick").bounds[1][1] == pytest.approx(0.555)
    with pytest.raises(ValueError):
        aj.build_cabinet_with_service_void_and_scribes(skirting_thickness_mm=36)


def test_wet_curb_slope_geometry_and_drip_kerf_volume():
    wet = aj.build_wet_area_drop_curb(LINE, dry_z=0.3)
    screed = _part(wet, "wet_screed")
    a, b = screed.vertices[3], screed.vertices[2]
    assert a[2] == pytest.approx(0.265)
    assert (a[2] - b[2]) / (b[1] - a[1]) == pytest.approx(1 / 80)
    plinth = aj.build_concrete_stove_plinth_and_drip_edge()
    assert _part(plinth, "plinth_cap").bounds[1][2] == pytest.approx(0.085)
    slab = _part(plinth, "counter_drip_edge")
    assert slab.volume_m3() == pytest.approx(1.2 * (0.63 * 0.04985 - 0.004**2))
    assert math.dist(slab.profile_mm[1], slab.profile_mm[2]) == 4
    assert math.dist(slab.profile_mm[2], slab.profile_mm[3]) == 4


def test_g25_missing_cabinet_reveals_and_hanging_lip():
    bad = {
        "cabinets": [
            {
                "top_gap_mm": 0,
                "outlets_behind": True,
                "rear_void_mm": 24,
                "door_reveal_mm": 0,
                "skirting_height_mm": 90,
                "notch_height_mm": 89,
            }
        ],
        "coves": [{"lip_downstand_mm": 1}],
    }
    report = lint_architectural_junction_detailing(bad, strict=False)
    assert {v.target.split(".")[-1] for v in report.violations} == {
        "top_gap_mm",
        "rear_void_mm",
        "door_reveal_mm",
        "skirting",
        "lip_downstand_mm",
    }
    assert lint_architectural_junction_detailing(
        {"cabinets": [{"top_gap_mm": 1, "outlets_behind": True, "rear_void_mm": 25}]}
    ).passed
    with pytest.raises(ArchLuxGateError):
        lint_architectural_junction_detailing(bad)


def test_g25_geometry_detects_skirting_intrusion_and_contact_with_ceiling():
    spec = {
        "objects": [
            {"category": "cabinet", "min_xyz": [0, 0, 0], "max_xyz": [1, 0.6, 2.4]},
            {"category": "ceiling", "min_xyz": [0, 0, 2.4], "max_xyz": [3, 3, 2.5]},
            {"category": "skirting", "min_xyz": [0, 0, 0], "max_xyz": [2, 0.011, 0.09]},
        ]
    }
    assert len(lint_architectural_junction_detailing(spec, strict=False).violations) == 2
    spec["objects"][0].update(min_xyz=[0, 0.011, 0], max_xyz=[1, 0.6, 2.39])
    assert lint_architectural_junction_detailing(spec).passed


@pytest.mark.parametrize(
    "drop,slope,ok",
    [(20, 0.01, True), (19.999, 0.01, False), (35, 0.00999, False), (-25, 0.02, False), (35, -0.02, False)],
)
def test_g26_exact_thresholds(drop, slope, ok):
    spec = {"wet_areas": [{"drop_mm": drop, "fall_slope": slope}]}
    assert lint_wet_area_drop_and_plinth(spec, strict=False).passed == ok


def test_g26_cross_checks_declarations_against_elevations():
    wet = aj.build_wet_area_drop_curb(LINE).to_dict()
    assert lint_wet_area_drop_and_plinth(wet).passed
    wet.update(wet_z=wet["dry_z"], drain_z=0)
    assert len(lint_wet_area_drop_and_plinth(wet, strict=False).violations) == 2
    with pytest.raises(ArchLuxGateError):
        lint_wet_area_drop_and_plinth(
            {"rooms": [{"room_type": "hall", "floor_z": 0}, {"room_type": "balcony", "floor_z": 0, "fall_slope": 0}]}
        )


def test_cli_lint_receipts_and_bad_json(tmp_path, capsys):
    for command, filename, gate in (("lint-gi", "gi-receipt.json", "G23"), ("lint-malaysia", "malaysia.json", "G24")):
        assert cli.main([command, str(EXAMPLES / filename)]) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["verdict"] == "PASS" and result["checks_run"][0].startswith(gate)
        bad = tmp_path / "invalid.json"
        for payload in ("{", "{}", "null"):
            bad.write_text(payload)
            assert cli.main([command, str(bad)]) == 1
            assert json.loads(capsys.readouterr().out)["verdict"] == "FAIL"
    path = tmp_path / "warn.json"
    path.write_text(json.dumps({"rooms": [_bedroom(ceiling_height_mm=2500)]}))
    assert cli.main(["lint-malaysia", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == "WARN"


def test_cli_export_native_dimensions_layers_and_svg(tmp_path, capsys):
    out = tmp_path / "cad" / "details.dxf"
    assert cli.main(["export-junctions-dxf", "--out", str(out)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert [r["checks_run"][0][:3] for r in result["gates"]] == ["G25", "G26"]
    assert result["passed"] and result["detail_count"] == 6
    dxf = out.read_text(encoding="ascii")
    assert "$ACADVER\n1\nAC1015" in dxf and "$INSUNITS\n70\n4" in dxf
    assert dxf.endswith("0\nEOF\n")
    assert "0\nLAYER\n" in dxf and "8\nGYPSUM\n" in dxf and "8\nHATCH\n" in dxf
    # Independently read the dimension witness coordinates in model space.
    values = []
    for chunk in dxf.split("\n0\nDIMENSION\n")[1:]:
        lines = chunk.split("\n")
        tags = dict(zip(lines[::2], lines[1::2]))
        assert tags["70"] == "33" and tags["8"] == "DIMENSIONS"
        values.append(
            round(math.hypot(float(tags["14"]) - float(tags["13"]), float(tags["24"]) - float(tags["23"])), 4)
        )
    assert len(values) == 22 and {12, 15, 120, 75, 22, 200, 160, 35, 92, 600, 1000, 12.5} <= set(values)
    assert out.with_suffix(".svg").read_bytes() == (ROOT / "docs" / "junction-details.svg").read_bytes()
    svg = ET.parse(out.with_suffix(".svg")).getroot()
    assert svg.attrib["width"] == "1360mm" and svg.attrib["height"] == "960mm"
    labels = [t.text for t in svg.findall("{*}text")]
    for i in range(1, 7):
        title = f"DTL-{i:02d}"
        assert labels.count(title) == dxf.count(title) == 1
    assert all(f"{value:g}" in labels for value in values)
    assert out.read_bytes() == aj.export_junction_details_dxf(tmp_path / "again.dxf").read_bytes()


def _blender_validation():
    """Runs inside a factory-startup bpy process, without a camera or a render call."""
    import bmesh
    import bpy

    from archlux import architectural_junctions as details
    from archlux import surface_imperfections as finishes
    from archlux.gi_transport import solve_tropical_gi_profile
    from archlux.lighting import PortalSpec
    from archlux.lint_gate import (
        lint_architectural_junction_detailing,
        lint_malaysian_ubbl_tropical_compliance,
        lint_path_guiding_gi_transport,
        lint_wet_area_drop_and_plinth,
    )

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    path = [(0, 0), (1.2, 0)]
    square = [(0, 3), (3, 3), (3, 5), (0, 5), (0, 3)]
    scene_units = [
        details.build_gypsum_shadow_gap(square, 2.7),
        details.build_anti_darkband_cove([(0, 6), (1.2, 6)], 2.55, 2.73),
        details.build_curtain_pelmet_pocket([(0, 7), (2, 7)], 2.7),
        details.build_cabinet_with_service_void_and_scribes(),
        details.build_wet_area_drop_curb([(0, 8), (1, 8)]),
        details.build_wall_skirting_junction([*path, (1.2, -0.8)]),
        details.build_wall_skirting_junction([(0, 10), (1.2, 10)], "flush_plaster_reveal"),
        details.build_concrete_stove_plinth_and_drip_edge(origin=(0, 11, 0)),
    ]
    roles = {o["archlux_role"]: o for j in scene_units for o in j.objects}
    count = 0
    for detail in scene_units:
        assert len(detail.parts) == len(detail.objects)
        for part, obj in zip(detail.parts, detail.objects):
            assert not obj.data.validate(), part.role
            obj.data.calc_loop_triangles()
            assert min(t.area for t in obj.data.loop_triangles) > 1e-11
            mesh = bmesh.new()
            mesh.from_mesh(obj.data)
            assert all(e.is_manifold and e.is_contiguous for e in mesh.edges)
            assert all(f.calc_area() > 1e-11 for f in mesh.faces)
            assert abs(mesh.calc_volume(signed=True) / part.volume_m3() - 1) < 0.0001
            mesh.free()
            count += 1
    assert roles["led_strip"].active_material["kelvin"] == 3000
    assert roles["shadow_channel"].active_material.diffuse_color[0] < 0.02
    assert lint_architectural_junction_detailing(scene).passed
    assert lint_wet_area_drop_and_plinth(scene).passed
    # Exercise opposite ends independently. A receipt that reads only the
    # first four vertices or trusts stored lip offsets misses these defects.
    roles["wet_screed"].data.vertices[7].co.z += 0.025
    roles["wet_screed"].data.update()
    assert not lint_wet_area_drop_and_plinth(scene, strict=False).passed
    roles["wet_screed"].data.vertices[7].co.z -= 0.025
    roles["wet_screed"].data.update()
    roles["upstand"].location.y -= 0.045
    blocked = lint_architectural_junction_detailing(scene, strict=False)
    assert any(v.target.endswith(".wash_clearance_mm") for v in blocked.violations)
    roles["upstand"].location.y += 0.045
    # Make two channel and board edges exactly coincident on the first leg.
    roles["ceiling_board"].data.vertices[0].co.y -= 0.00015
    roles["ceiling_board"].data.update()
    blocked = lint_architectural_junction_detailing(scene, strict=False)
    assert any(v.target.endswith(".board_clearance_mm") for v in blocked.violations)
    roles["ceiling_board"].data.vertices[0].co.y += 0.00015
    roles["ceiling_board"].data.update()
    assert lint_architectural_junction_detailing(scene).passed
    roles["cabinet_back"].location.y -= 0.012
    roles["upstand"].location.z -= 0.038
    roles["wet_screed"].location.z += 0.020
    roles["jolly_tile"].location.y += 0.004
    defects = lint_architectural_junction_detailing(scene, strict=False)
    assert {v.target.rsplit(".", 1)[1] for v in defects.violations} >= {
        "rear_void_mm",
        "lip_downstand_mm",
        "skirting",
    }
    assert not lint_wet_area_drop_and_plinth(scene, strict=False).passed

    # Select a measured proxy volume and vary actual mesh dimensions across a threshold.
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 1.3))
    room = bpy.context.object
    room["room_type"] = "bedroom"
    room.dimensions = (2, 4.65, 2.6)
    room["window_area_m2"] = 1.2
    room["operable_area_m2"] = 0.6
    bpy.context.view_layer.update()
    assert lint_malaysian_ubbl_tropical_compliance(scene).passed
    room.dimensions = (1.999, 4.65, 2.6)
    bpy.context.view_layer.update()
    assert not lint_malaysian_ubbl_tropical_compliance(scene, strict=False).passed

    mat = bpy.data.materials.new("Test finish")
    room.data.materials.append(mat)
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    noise = mat.node_tree.nodes.new("ShaderNodeTexNoise")
    mat.node_tree.links.new(noise.outputs["Color"], bsdf.inputs["Base Color"])
    mat.node_tree.links.new(noise.outputs["Fac"], bsdf.inputs["Roughness"])
    for _ in range(2):
        for fn in (
            finishes.apply_cleaning_wipe_microtraces,
            finishes.apply_skimmed_plaster_and_roller_stipple,
            finishes.apply_rectified_tile_lay_variance,
            finishes.apply_hpl_phenolic_seam_and_edge_wear,
        ):
            result = fn(mat)
            assert result["coordinate_space"] == "world_3d_uv_free"
    bpy.context.view_layer.update()
    groups = [n for n in mat.node_tree.nodes if n.type == "GROUP"]
    assert len(groups) == len({g.location.x for g in groups}) == 4
    graph_types = set()
    for group in groups:
        tree = group.node_tree
        assert all(link.is_valid for link in tree.links)
        assert all(s.is_linked for s in group.outputs)
        graph_types.update(n.type for n in tree.nodes)
    assert {"NEW_GEOMETRY", "FRESNEL", "TEX_NOISE", "TEX_WHITE_NOISE", "BUMP"} <= graph_types
    assert "UVMAP" not in graph_types and "TEX_COORD" not in graph_types
    assert all(bsdf.inputs[key].is_linked for key in ("Base Color", "Roughness", "Normal", "Metallic"))
    assert all(noise.outputs[key].is_linked for key in ("Color", "Fac"))
    assert all(link.is_valid for link in mat.node_tree.links)

    receipt = solve_tropical_gi_profile(
        0.15, scene=scene, portal_specs=[PortalSpec("Window", (1, 0, 1.5), (1.5708, 0, 0), 2, 1.2)]
    )
    assert scene.cycles.use_guiding and scene.cycles.use_light_tree
    assert scene.cycles.guiding_training_samples == 224 and not receipt["unsupported_settings"]
    assert scene.cycles.sample_clamp_direct == 0 and scene.cycles.diffuse_bounces == 18
    sky = scene.world.node_tree.nodes["ArchLux Nishita"]
    assert sky.sky_type in {"SINGLE_SCATTERING", "NISHITA"} and sky.outputs[0].is_linked
    assert 0.53 <= receipt["sky"]["sun_angle_deg"] <= 0.85
    assert receipt["sky"]["dust_density"] > 1
    assert scene.objects["Window"].data.cycles.is_portal
    assert lint_path_guiding_gi_transport(receipt).passed
    assert lint_path_guiding_gi_transport(scene).passed
    disconnected = mat.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
    disconnected.inputs["Base Color"].default_value = (1, 1, 1, 1)
    assert lint_path_guiding_gi_transport(scene).passed
    lamp = bpy.data.lights.new("General", "AREA")
    down = bpy.data.objects.new("Downlight", lamp)
    scene.collection.objects.link(down)
    lamp.use_temperature = True
    lamp.temperature = 2700
    inverted = lint_path_guiding_gi_transport(scene, strict=False)
    assert any(v.target == "cove_kelvin" for v in inverted.violations)
    lamp.temperature = 4000
    assert lint_path_guiding_gi_transport(scene).passed
    scene.objects["Window"].data.cycles.is_portal = False
    scene.cycles.sample_clamp_direct = 1
    bsdf.inputs["IOR"].default_value = 1.2
    failures = {v.target for v in lint_path_guiding_gi_transport(scene, strict=False).violations}
    assert {"window_portals", "sample_clamp_direct", "dielectric_ior"} <= failures
    # A stale nominal slope on a separately modelled flat floor must fail.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 0, -0.035))
    plane = bpy.context.object
    plane["archlux_type"] = "wet_floor"
    plane["dry_z"] = 0.0
    plane["fall_slope"] = 0.0125
    assert not lint_wet_area_drop_and_plinth(scene, strict=False).passed
    for v in plane.data.vertices:
        if v.co.y > 0:
            v.co.z -= 0.0125
    plane.data.update()
    assert lint_wet_area_drop_and_plinth(scene).passed
    print("ARCHLUX_CHECKED", count, len(groups))


def test_headless_blender_shader_graphs_openpgl_measurements_and_topology(tmp_path):
    binary = shutil.which("blender")
    if not binary:
        pytest.skip("Headless Blender is unavailable")
    script = tmp_path / "check_blender.py"
    script.write_text(
        f"import sys\nsys.path.insert(0, {str(ROOT)!r})\n"
        + inspect.getsource(_blender_validation)
        + "\n_blender_validation()\n",
        encoding="utf-8",
    )
    process = subprocess.run(
        [binary, "-b", "--factory-startup", "-t", "2", "--python-exit-code", "1", "--python", str(script)],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=180,
        check=False,
    )
    assert process.returncode == 0, process.stdout + process.stderr
    assert "ARCHLUX_CHECKED 38 4" in process.stdout


def test_tile_tilt_cannot_invert_grout_recess_or_flood_tiny_previews():
    for n in (1, 2, 4, 256, 600):
        m = finish.apply_rectified_tile_lay_variance(_maps(n, n))
        grout = m["roughness"] >= 0.82
        assert not np.all(grout)
        if n >= 256:
            assert grout.any()
            assert m["height"][grout].max() < m["height"][~grout].min()


def test_nearly_lossless_cavity_power_balance_avoids_cancellation():
    # Deliberately above G23's architectural albedo limit to stress the solver.
    for n in (1, 3, 31, 1000):
        r = estimate_multibounce_radiosity_equilibrium([0.99999999] * n, 0, 20, 40)
        assert abs(r["energy_residual_watts"]) < 1e-9
        assert r["absorbed_watts"] == pytest.approx(60)


def test_portal_receipt_cannot_count_same_opening_twice():
    receipt = solve_tropical_gi_profile(0.23)
    receipt.update(window_count=2, portals=[{"name": "A", "is_portal": True}] * 2)
    assert not lint_path_guiding_gi_transport(receipt, strict=False).passed
    receipt.pop("portals")
    receipt.update(portal_count=2.1)
    assert not lint_path_guiding_gi_transport(receipt, strict=False).passed


def test_trade_evidence_cannot_be_inferred_from_incidental_words():
    spec = {
        "rooms": [{"room_type": "bathroom", "ceiling_mm": 2200, "mechanical_exhaust_ach": 10}],
        "glazing": [
            {
                "location": "exposed_balcony",
                "profile": "lightweight exterior aluminium",
                "weather_rated": True,
                "multi_point_lock": True,
                "stepped_track": True,
                "weep_drainage": True,
            }
        ],
        "joinery": [
            {"zone": "heavy_wet_kitchen", "material": "MDF non-SS304"},
            {"zone": "sink_splash_zone", "material": "standard MDF"},
        ],
    }
    assert _failures(spec) == {"ducted_exhaust", "exterior_frame", "heavy_wet_base", "wet_substrate"}


@pytest.mark.parametrize(
    "field,invalid",
    [("drop_mm", "NaN"), ("fall_slope", "inf"), ("run_mm", 0), ("fall_mm", 9.99), ("wet_z", 0.1800004)],
)
def test_contradictory_wet_receipts_fail_closed(field, invalid):
    spec = {"dry_z": 0.2, "wet_z": 0.18, "drop_mm": 20, "fall_slope": 0.01, "run_mm": 1000, field: invalid}
    assert not lint_wet_area_drop_and_plinth({"wet_areas": [spec]}, strict=False).passed
    assert not lint_architectural_junction_detailing({"cabinets": [{"top_gap_mm": "nan"}]}, strict=False).passed


def test_window_overlap_cannot_duplicate_area_but_stacked_panes_are_distinct():
    room = {"room_type": "bedroom", "x0": 0, "y0": 0, "x1": 3, "y1": 4, "ceiling_h": 2.7}
    pane = {"x0": 0, "y0": 1, "x1": 0, "y1": 2, "sill_z_m": 0, "head_z_m": 0.82, "cracked_open_m": 0.55}
    spec = {"rooms": [room], "windows": [pane, pane.copy()]}
    assert _failures(spec) == {"input"}
    spec["windows"][1].update(sill_z_m=0.82, head_z_m=1.64)
    assert not _failures(spec)
    spec["windows"][1].update(location="balcony", profile="indoor partition")
    assert "exterior_frame" in _failures(spec)


def test_beam_soffit_controls_cassette_depth_even_when_slab_and_declared_depth_pass():
    unit = {
        "type": "4-way cassette",
        "plenum_mm": 500,
        "slab_soffit_mm": 3100,
        "beam_soffit_mm": 2829,
        "ceiling_mm": 2550,
        "condensate_slope": 0.01,
    }
    report = lint_malaysian_ubbl_tropical_compliance({"ac_units": [unit]}, strict=False)
    assert not report.passed
    assert report.violations[0].observed == 279
    unit["beam_soffit_mm"] += 1
    assert not _failures({"ac_units": [unit]})


def test_occupied_skirting_runs_exclude_room_interior():
    perimeter = [(0, 0), (4, 0), (4, 3), (0, 3), (0, 0)]
    skirting = aj.build_wall_skirting_junction(perimeter)
    cabinet = aj.build_cabinet_with_service_void_and_scribes(origin=(1, 0, 0))
    assert lint_architectural_junction_detailing([cabinet, skirting]).passed
    taller = aj.build_wall_skirting_junction(perimeter, height_mm=100)
    assert not lint_architectural_junction_detailing([cabinet, taller], strict=False).passed


def test_mixed_room_and_cabinet_subtypes_are_all_audited():
    spec = {
        "cabinets": [{"type": "base", "top_gap_mm": 0}, {"type": "cabinet", "top_gap_mm": 10}],
        "wet_areas": [
            {"type": "bathroom", "drop_mm": 21, "fall_slope": 0.02},
            {"type": "bath_wash", "drop_mm": 0, "fall_slope": 0},
        ],
    }
    assert len(lint_architectural_junction_detailing(spec, strict=False).violations) == 1
    assert len(lint_wet_area_drop_and_plinth(spec, strict=False).violations) == 2


def test_gate_remeasures_numeric_geometry_instead_of_cached_dimensions():
    cabinet = aj.build_cabinet_with_service_void_and_scribes()
    back = _part(cabinet, "cabinet_back")
    back.vertices[:] = [(x, y - 0.012, z) for x, y, z in back.vertices]
    assert cabinet.measurements["rear_void_mm"] == 35
    assert cabinet.to_dict()["rear_void_mm"] == 23
    assert not lint_architectural_junction_detailing(cabinet, strict=False).passed
    wet = aj.build_wet_area_drop_curb(LINE)
    screed = _part(wet, "wet_screed")
    screed.vertices[:] = [(x, y, z + 0.02) for x, y, z in screed.vertices]
    assert wet.to_dict()["drop_mm"] == 15
    assert not lint_wet_area_drop_and_plinth(wet, strict=False).passed


def test_raw_shelf_and_lip_boxes_can_reveal_a_hidden_downstand():
    shelf = {"category": "cove_shelf", "min_xyz": [0, 0, 2.6], "max_xyz": [2, 0.12, 2.6125]}
    lip = {"category": "cove_lip", "min_xyz": [0, 0.105, 2.59], "max_xyz": [2, 0.12, 2.64], "lip_downstand_mm": 0}
    report = lint_architectural_junction_detailing({"objects": [shelf, lip]}, strict=False)
    assert not report.passed
    assert report.violations[0].observed == pytest.approx(10)


def test_closed_curved_perimeter_keeps_clear_width_despite_station_angles():
    points = [(2 * math.cos(i * math.tau / 80), 2 * math.sin(i * math.tau / 80)) for i in range(80)]
    detail = aj.build_gypsum_shadow_gap([*points, points[0]], 2.6)
    actual = detail.to_dict()
    assert actual["gap_width_mm"] == pytest.approx(12)
    assert actual["gap_depth_mm"] == pytest.approx(15)
    assert actual["board_clearance_mm"] == pytest.approx(0.15)
