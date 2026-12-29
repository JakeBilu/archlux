"""Independent area, water-volume and setting-out checks for G35."""

import json
import math
import random
from copy import deepcopy

import pytest

from archlux import audit_wet_area, demo_wet_area_spec, lint_wet_area_qa, optimize_tile_grid
from archlux.cli import main
from archlux.lint_gate import ArchLuxGateError, G35_WET_AREA_QA


def codes(report):
    return {v["code"] for v in report["violations"]}


def test_plugged_volume_and_tiles_have_explicit_units():
    spec = demo_wet_area_spec()
    before = deepcopy(spec)
    report = audit_wet_area(spec)
    assert spec == before and report == audit_wet_area(spec)
    assert report["passed"] and report["gate"] == "G35" and report["warnings"] == []
    zones = report["zones"]
    assert zones["dry"]["trap_mm"] == [1000, 1000, -12.5]
    assert zones["shower"]["trap_mm"] == [1000, 3200, -34]
    assert len(zones["dry"]["triangles_mm"]) == 4
    assert len(zones["shower"]["triangles_mm"]) == 2
    # A point-drain basin is a pyramid. The linear channel makes a wedge.
    assert zones["dry"]["water_l"] == pytest.approx(4 * (12 + 12.5 / 3))
    assert zones["shower"]["water_l"] == pytest.approx(2.4 * (12 + 20 + 14 / 2))
    m = report["metrics"]
    assert m["ponding_l"] == pytest.approx(158.26666666667)
    assert (m["static_head_mm"], m["freeboard_mm"], m["test_hours"]) == (46, 13, 24)
    assert m["net_area_m2"] == pytest.approx(2 * 3.2 + 2 * (2 + 3.2) * 2.9 - 1.785)
    assert m["order_area_m2"] == pytest.approx(m["net_area_m2"] * 1.1)
    assert m["tile_count"] == 107 and m["boxes"] == 27 and m["min_cut_mm"] == 395
    assert report["checklist"]["start_reading_mm"] is None
    assert lint_wet_area_qa(spec).checks_run == [G35_WET_AREA_QA]


def test_off_centre_trap_closed_plan_area_and_volume_property():
    rng = random.Random(35)
    for _ in range(80):
        s = demo_wet_area_spec()
        w, dry, wet = rng.uniform(1000, 3000), rng.uniform(1000, 2600), rng.uniform(800, 2000)
        s["room"].update(width_mm=w, length_mm=dry+wet, shower_length_mm=wet)
        fall = rng.uniform(1, 30)
        s["dry"].update(x_mm=rng.uniform(10, w-10), y_mm=rng.uniform(10, dry-10),
                        fall_mm=fall, stations=[{"at": .3, "rise_mm": fall*.3}])
        s["shower"]["channel_width_mm"] = w
        zone = audit_wet_area(s)["zones"]["dry"]
        area = 0
        for a, b, c in zone["triangles_mm"]:
            area += abs((b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])) / 2
        assert area == pytest.approx(w*dry)
        assert zone["water_l"] == pytest.approx(w*dry*(12+fall/3)/1e6)


def test_partial_flood_clips_triangles_and_reports_incomplete_coverage():
    s = demo_wet_area_spec()
    s["ponding"]["level_mm"] = -6.25
    r = audit_wet_area(s)
    assert "FLOOD_COVER" in codes(r)
    assert r["zones"]["dry"]["water_l"] == pytest.approx(4 * .5**2 * 6.25 / 3)
    s["ponding"]["level_mm"] = -27
    r = audit_wet_area(s)
    assert r["zones"]["dry"]["water_l"] == 0
    assert r["zones"]["shower"]["water_l"] == pytest.approx(2.4 * .5 * 7 / 2)
    s["ponding"]["level_mm"] = -35
    assert audit_wet_area(s)["metrics"]["ponding_l"] == 0


def test_contour_station_detects_local_flat_and_reverse_despite_average_fall():
    s = demo_wet_area_spec()
    s["dry"]["stations"] = [{"at": .4, "rise_mm": 5}, {"at": .6, "rise_mm": 5}]
    r = audit_wet_area(s)
    assert [v["target"] for v in r["violations"] if v["code"] == "PONDING"] == [
        f"dry.{side}.2" for side in ("front", "right", "rear", "left")]
    assert "BACKFALL" not in codes(r)
    s["dry"]["stations"][1]["rise_mm"] = 4.5
    assert {"BACKFALL", "PONDING"} <= codes(audit_wet_area(s))


def test_longest_valley_and_shortest_face_are_both_checked():
    s = demo_wet_area_spec()
    s["dry"]["fall_mm"] = 10
    r = audit_wet_area(s)
    assert all(face["on_target"] for face in r["zones"]["dry"]["runs"])
    assert codes(r) == {"PONDING"}
    s["dry"]["x_mm"] = 120
    assert codes(audit_wet_area(s)) == {"PONDING", "SLIP_SLOPE"}


@pytest.mark.parametrize("slope,failed", [(1/121, "PONDING"), (1/120, None), (1/100, None),
                                          (1/80, None), (1/45, None), (1/44, "SLIP_SLOPE")])
def test_linear_fall_thresholds(slope, failed):
    s = demo_wet_area_spec()
    s["shower"]["fall_mm"] = 1200 * slope
    r = audit_wet_area(s)
    assert codes(r) == ({failed} if failed else set())
    assert bool(r["warnings"]) == (not 1/100 <= slope <= 1/80)


def test_flush_channel_requires_full_width_and_recess_for_point_drain():
    s = demo_wet_area_spec()
    s["shower"]["drop_mm"] = 0
    assert audit_wet_area(s)["passed"]
    s["shower"]["channel_width_mm"] = 1750
    assert codes(audit_wet_area(s)) == {"CHANNEL_WIDTH"}
    s["shower"] = dict(drain="point", drop_mm=0, x_mm=1000, y_mm=600, fall_mm=12)
    assert codes(audit_wet_area(s)) == {"SHOWER_DROP"}
    s["shower"]["drop_mm"] = 15
    s["threshold_mm"] = 20
    s["ponding"]["hours"] = 48
    s["seat"] = None
    r = audit_wet_area(s)
    assert r["passed"] and r["warnings"] and "legroom_mm" not in r["metrics"]
    assert r["zones"]["shower"]["trap_mm"] == [1000, 2600, -27]


@pytest.mark.parametrize("group,field,value,code", [
    ("dry", "grate_offset_mm", .1, "GRATE_LEVEL"),
    ("shower", "drop_mm", 14.99, "SHOWER_DROP"), ("shower", "drop_mm", 26, "SHOWER_DROP"),
    (None, "threshold_mm", 19.9, "WATER_STOP"), ("ponding", "hours", 23.9, "TEST_DURATION"),
    ("ponding", "hours", 49, "TEST_DURATION"), ("ponding", "level_mm", 25, "OVERTOP"),
    ("membrane", "general_mm", 299, "MEMBRANE_GENERAL"),
    ("membrane", "splash_mm", 1799, "MEMBRANE_SPLASH"),
    ("membrane", "niche_covered_mm", 599, "MEMBRANE_NICHE"),
    ("membrane", "threshold_covered_mm", 849, "MEMBRANE_THRESHOLD"),
    ("seat", "height_mm", 429, "SEAT_HEIGHT"), ("seat", "height_mm", 481, "SEAT_HEIGHT"),
    ("seat", "folded_mm", 96, "SEAT_FOLDED"), ("seat", "projection_mm", 571, "SEAT_LEGROOM"),
    ("seat", "substrate", "hollow", "SEAT_BACKING"), ("seat", "rated_kg", 149.9, "SEAT_RATING"),
    ("tile", "grout_mm", 1.49, "GROUT"), ("tile", "grout_mm", 2.1, "GROUT"),
    ("tile", "waste_pct", 9.99, "WASTE"), ("tile", "waste_pct", 12.01, "WASTE"),
])
def test_individual_clash(group, field, value, code):
    s = demo_wet_area_spec()
    (s[group] if group else s)[field] = value
    assert codes(audit_wet_area(s)) == {code}
    with pytest.raises(ArchLuxGateError):
        lint_wet_area_qa(s)


def test_backed_lightweight_seat_and_wall_limit():
    s = demo_wet_area_spec()
    s["seat"].update(substrate="lightweight", backing_plate=True, height_mm=430,
                     folded_mm=95, projection_mm=650, screen_distance_mm=1400, rated_kg=150)
    s["membrane"].update(general_mm=300, splash_mm=1800)
    r = audit_wet_area(s)
    assert r["passed"] and r["metrics"]["legroom_mm"] == 550
    s["seat"]["projection_mm"] += 1
    assert "SEAT_LEGROOM" in codes(audit_wet_area(s))


def test_centered_grid_maximizes_shorter_cut_and_closes_span():
    rng = random.Random(350)
    for tile in (300, 600, 1200):
        for span in (tile, tile+1, 2*tile+2, *(rng.uniform(100, 6000) for _ in range(70))):
            r = optimize_tile_grid(span, tile)
            n = r["count"]
            assert n == math.ceil((span+2)/(tile+2))
            assert len(r["joint_centres_mm"]) == n-1
            assert r["first_mm"] == r["last_mm"] <= tile+1e-9
            assert r["first_mm"] + (r["last_mm"] if n > 1 else 0) + max(0, n-2)*tile + 2*(n-1) == pytest.approx(span)
            assert r["min_cut_mm"] >= optimize_tile_grid(span, tile, layout="edge")["min_cut_mm"] - 1e-9
    s = demo_wet_area_spec()
    s["room"]["height_mm"] = 2450
    s["tile"]["layout"] = "edge"
    r = audit_wet_area(s)
    assert codes(r) == {"TILE_SLIVER"} and r["grid"]["height"]["last_mm"] == 42
    s["tile"]["layout"] = "center"
    assert audit_wet_area(s)["passed"]


@pytest.mark.parametrize("width,height", [(300, 600), (600, 600), (600, 1200)])
def test_order_rounds_up_after_waste(width, height):
    s = demo_wet_area_spec()
    s["tile"].update(width_mm=width, height_mm=height, grout_mm=1.5, waste_pct=12, pieces_per_box=3)
    r = audit_wet_area(s)
    assert r["passed"]
    assert r["metrics"]["boxes"] == math.ceil(34.775 * 1.12e6 / (3 * width * height))


@pytest.mark.parametrize("field,value", [("x_mm", 0), ("x_mm", 2000), ("y_mm", 2000),
                                        ("stations", [{"at": .7, "rise_mm": 1}, {"at": .6, "rise_mm": 3}]),
                                        ("stations", [{"at": 1e-320, "rise_mm": 15}]), ("fall_mm", math.nan)])
def test_invalid_data_returns_serializable_failure(field, value):
    s = demo_wet_area_spec()
    s["dry"][field] = value
    r = audit_wet_area(s)
    assert r["status"] == "INVALID_SPEC"
    json.dumps(r, allow_nan=False)


def test_cli_saves_ponding_record_even_when_blocked(tmp_path, capsys):
    source, out, checklist = (tmp_path / name for name in ("spec.json", "report.json", "record.json"))
    s = demo_wet_area_spec()
    s["seat"]["substrate"] = "hollow"
    source.write_text(json.dumps(s), encoding="utf-8")
    assert main(["wet-area-qa", "--input", str(source), "--json", "--out-json", str(out),
                 "--out-checklist", str(checklist)]) == 1
    report = json.loads(capsys.readouterr().out)
    assert json.loads(out.read_text()) == report == {**lint_wet_area_qa(source, strict=False).summary,
                                                    "checks_run": [G35_WET_AREA_QA]}
    record = json.loads(checklist.read_text())
    assert record["steps"] and record["status"] == "CLASH" and record["blocking_checks"] == ["SEAT_BACKING"]
    assert record["volume_l"] == report["metrics"]["ponding_l"]
