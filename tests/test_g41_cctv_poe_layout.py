"""G41 synthetic visibility, elevation and privacy regression cases."""

import json
import math
from copy import deepcopy

import pytest

from archlux import audit_cctv_poe, demo_cctv_poe_spec, lint_cctv_poe_layout
from archlux.cctv_poe_layout import _hits, _segments, _spans
from archlux.lint_gate import ArchLuxGateError, G41_CCTV_POE_LAYOUT


def codes(report):
    return {v["code"] for v in report["violations"]}


def test_prepared_segments_preserve_collinear_endpoints_and_ordered_spans():
    origin = (300, 300)
    ray = (1., 0.)
    for pane in ([(900, 300), (500, 300)], [(500, 300), (900, 300)]):
        segments = _segments(origin, pane)
        assert sorted(_hits(ray, segments)) == [200, 600]
        assert _hits((-1., 0.), segments) == []
        assert _hits((0., 1.), segments) == []
    block = [(400, 200), (800, 200), (800, 400), (700, 400), (700, 250), (500, 250),
             (500, 400), (400, 400)]
    for outline in (block, block[::-1]):
        spans = _spans(origin, ray, outline, _segments(origin, outline), 450)
        assert list(spans) == [(100, 200), (400, 450)]


def test_diagonal_pair_height_grid_and_cooling_units():
    spec = demo_cctv_poe_spec()
    before = deepcopy(spec)
    r = audit_cctv_poe(spec)
    assert r["passed"] and before == spec and audit_cctv_poe(spec) == r
    assert lint_cctv_poe_layout(spec).checks_run == [G41_CCTV_POE_LAYOUT]
    assert r["links"] == [dict(pair=[0, 1], forward=True, reverse=True, diagonal=True)]
    assert all(t["cameras"] == [1] for t in r["door_faces"][0])
    m = r["metrics"]
    assert m["score_pct"] == 100 and m["interlocked_pairs"] == 1
    assert all(v["hfov_deg"] == 100 for v in r["views"])
    assert 0 < m["overlap_pct"] < m["face_coverage_pct"] < 100
    assert m["free_volume_l"] == pytest.approx(150-380*300*60/1e6)
    assert m["poe_load_w"] == 24
    assert m["required_airflow_m3_h"] == pytest.approx(70*3600/(1.2*1005*10))
    assert all(0 < v["visible_plan_m2"] <= 7.2*5.6 for v in r["views"])


def test_one_way_interlock_cannot_pass_and_narrow_lens_changes_vertical_fov():
    s = demo_cctv_poe_spec()
    s["cameras"][0]["lens_mm"] = 4
    r = audit_cctv_poe(s)
    assert "INTERLOCK" in codes(r)
    assert r["views"][0]["hfov_deg"] == 80 and r["views"][0]["vfov_deg"] < 60
    assert r["links"][0]["reverse"] and not r["links"][0]["forward"]
    s["cameras"][0].update(pitch_deg=20, range_mm=7000)
    assert "INTERLOCK" in codes(audit_cctv_poe(s))
    s["cameras"][0].update(range_mm=11000)
    assert audit_cctv_poe(s)["links"][0]["forward"]


def test_exact_three_percent_near_wall_threshold():
    s = demo_cctv_poe_spec()
    c = s["cameras"][0]
    c["yaw_deg"] = 50 - math.degrees(math.asin(300/1000)) - 3
    r = audit_cctv_poe(s)
    assert r["views"][0]["wall_clip_pct"] == pytest.approx(3)
    assert "WALL_CLIP" not in codes(r)
    c["yaw_deg"] -= .01
    r = audit_cctv_poe(s)
    assert r["views"][0]["wall_clip_pct"] == pytest.approx(3.01)
    assert "WALL_CLIP" in codes(r)


def test_partial_height_blockers_and_symmetric_ray_reversal():
    s = demo_cctv_poe_spec()
    wall = dict(polygon_mm=[[3400, 2200], [3800, 2200], [3800, 3200], [3400, 3200]], base_mm=0, top_mm=2349)
    s["occluders"].append(wall)
    assert audit_cctv_poe(s)["metrics"]["interlocked_pairs"] == 1
    wall["top_mm"] = 2350
    r = audit_cctv_poe(s)
    assert not r["links"][0]["forward"] and not r["links"][0]["reverse"]
    assert "INTERLOCK" in codes(r)
    wall.update(base_mm=2440, top_mm=3200)
    assert audit_cctv_poe(s)["metrics"]["interlocked_pairs"] == 1


def test_concave_perimeter_occludes_the_pair_without_internal_walls():
    s = demo_cctv_poe_spec()
    s.update(room_mm=[[0, 0], [7200, 0], [7200, 5600], [3900, 5600],
                      [3900, 1900], [3400, 1900], [3400, 5600], [0, 5600]],
             occluders=[], zones=[], fans=[], glass=[])
    r = audit_cctv_poe(s)
    assert "INTERLOCK" in codes(r)
    assert not r["links"][0]["forward"] and not r["links"][0]["reverse"]


def test_unpaired_overhead_camera_cannot_identify_entrants():
    s = demo_cctv_poe_spec()
    s["cameras"].pop()
    s["pairs"] = []
    s["cameras"][0].update(x_mm=3450, y_mm=100, z_mm=3100, pitch_deg=80, mount="ceiling")
    r = audit_cctv_poe(s)
    assert {"DOOR_FACE", "UNPAIRED"} <= codes(r)
    assert all(not p["cameras"] for p in r["door_faces"][0])


def test_frontal_direction_and_interlock_are_independent():
    s = demo_cctv_poe_spec()
    s["doorways"][0]["inward_deg"] = 270
    r = audit_cctv_poe(s)
    assert r["metrics"]["interlocked_pairs"] == 1
    assert codes(r) == {"DOOR_FACE"}


@pytest.mark.parametrize("kind", ["bed", "bathroom"])
def test_privacy_and_glass_occlusion_are_checked_at_their_own_heights(kind):
    s = demo_cctv_poe_spec()
    s["zones"][0]["kind"] = kind
    assert audit_cctv_poe(s)["passed"]
    s["occluders"][0]["top_mm"] = 2400
    assert codes(audit_cctv_poe(s)) == {"IR_GLARE"}
    s["occluders"].clear()
    r = audit_cctv_poe(s)
    assert r["metrics"]["privacy_hits"] == 2
    assert codes(r) == {"IR_GLARE", "PRIVACY"}
    assert all(len(h["point_mm"]) == 2 for h in r["findings"])
    with pytest.raises(ArchLuxGateError):
        lint_cctv_poe_layout(s)


def test_small_private_patch_between_display_rays_still_blocks():
    s = demo_cctv_poe_spec()
    s["zones"].append(dict(kind="bed", base_mm=1350, top_mm=1500,
                           polygon_mm=[[3279, 1501], [3280, 1501], [3280, 1502], [3279, 1502]]))
    assert "PRIVACY" in codes(audit_cctv_poe(s))


@pytest.mark.parametrize("kind", ["aviary", "pet"])
@pytest.mark.parametrize("ir,flash", [(False, False), (False, True), (True, True)])
def test_ir_only_for_animal_zones(kind, ir, flash):
    s = demo_cctv_poe_spec()
    s["zones"][1]["kind"] = kind
    s["cameras"][0].update(ir=ir, white_strobe=flash)
    r = audit_cctv_poe(s)
    assert codes(r) == {"IR_ONLY"}
    assert r["metrics"]["score_pct"] < 100


def test_fan_disc_intersects_a_cone_even_if_its_centre_is_outside():
    s = demo_cctv_poe_spec()
    s["cameras"][0].update(mount="soffit", z_mm=3100, yaw_deg=90)
    # Centre bearing is below 40 degrees, half angle is 50 degrees.
    assert math.degrees(math.atan2(2500, 3300)) < 40
    assert "FAN_STROBE" in codes(audit_cctv_poe(s))
    s["fans"][0]["radius_mm"] = 25
    assert "FAN_STROBE" not in codes(audit_cctv_poe(s))


@pytest.mark.parametrize("change,expected", [
    ({"ventilated": False}, "NVR_VENTILATION"), ({"airflow_m3_h": 20}, "NVR_VENTILATION"),
    ({"enclosure_mm": [400, 320, 200]}, "NVR_VOLUME"), ({"enclosure_mm": [370, 500, 500]}, "NVR_FIT"),
    ({"poe_ports": 1}, "POE_PORTS"), ({"poe_budget_w": 23.9}, "POE_BUDGET"),
    ({"location": "tv_console", "ventilated": False, "enclosure_mm": [600, 300, 600]}, "SHALLOW_CONSOLE"),
])
def test_nvr_power_thermal_and_fit(change, expected):
    s = demo_cctv_poe_spec()
    s["nvr"].update(change)
    assert expected in codes(audit_cctv_poe(s))


@pytest.mark.parametrize("field,value", [
    ("cameras", []), ("pairs", [[0, 1], [1, 0]]), ("pairs", [[0, 2]]), ("pairs", [[0, 0]]),
    ("room_mm", [[0, 0], [1000, 1000], [0, 1000], [1000, 0]]),
    ("room_mm", [[0, 0], [0, 5000], [0, 0]]), ("face_mm", 3500), ("clip_probe_mm", -1),
])
def test_invalid_layout_fails_closed(field, value):
    s = demo_cctv_poe_spec()
    s[field] = value
    r = audit_cctv_poe(s)
    assert r["status"] == "INVALID_SPEC"
    json.dumps(r, allow_nan=False)


@pytest.mark.parametrize("group,key,value", [
    ("nvr", "temperature_rise_c", 1e-320), ("nvr", "airflow_m3_h", math.inf),
    ("nvr", "poe_ports", True), ("nvr", "recorder_mm", [350, 280]),
    ("cameras", "lens_mm", 3.6), ("cameras", "hfov_deg", 180), ("cameras", "vfov_deg", 0),
    ("cameras", "z_mm", 3300), ("cameras", "x_mm", 0), ("cameras", "pitch_deg", math.nan),
    ("glass", "top_mm", 0), ("fans", "radius_mm", -1), ("zones", "kind", "unsupported"),
])
def test_invalid_optics_and_thermal_data_remain_json_safe(group, key, value):
    s = demo_cctv_poe_spec()
    target = s[group] if group == "nvr" else s[group][0]
    target[key] = value
    r = audit_cctv_poe(s)
    assert r["status"] == "INVALID_SPEC"
    json.dumps(r, allow_nan=False)
