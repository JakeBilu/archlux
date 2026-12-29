"""G52 hydraulic balance, physical clearance and export readback."""

import csv
import io
import json
import math
import random
from copy import deepcopy
from xml.etree import ElementTree as ET

import pytest

from archlux import (
    audit_roof_stormwater_pv, demo_roof_stormwater_pv_spec, gutter_capacity_l_s,
    lint_roof_stormwater_pv_qa, render_roof_stormwater_pv_csv, render_roof_stormwater_pv_svg,
)
from archlux.lint_gate import ArchLuxGateError, G52_ROOF_STORMWATER_PV_QA
from archlux.roof_stormwater_pv_qa import _valley_clearance


def main_roof():
    s = demo_roof_stormwater_pv_spec()
    s["catchments"] = s["catchments"][:1]
    return s, s["catchments"][0]


def codes(s):
    r = audit_roof_stormwater_pv(s)
    json.dumps(r, allow_nan=False)
    return {row["code"] for row in r["violations"]}


def test_independent_runoff_manning_orifice_and_weir_calculation():
    s = demo_roof_stormwater_pv_spec()
    before = deepcopy(s)
    r = audit_roof_stormwater_pv(s)
    assert r == audit_roof_stormwater_pv(s) and before == s
    assert r["gate"] == "G52" and r["status"] == "PASS"
    assert lint_roof_stormwater_pv_qa(s).checks_run == [G52_ROOF_STORMWATER_PV_QA]
    main, canopy = r["catchments"]
    assert main["effective_m2"] == 12*8.5+28/2
    assert canopy["effective_m2"] == pytest.approx(3*2.2+6/2)
    assert r["metrics"]["runoff_l_s"] == pytest.approx(125.6*250/3600)
    assert main["gutter_l_s"] == pytest.approx(1000*.048*(.048/.62)**(2/3)*math.sqrt(75/12000)/.013)
    area = math.pi*.11**2/4
    assert main["vertical_l_s"] == pytest.approx(1500*area)
    assert main["downpipes_l_s"] == pytest.approx(620*area*math.sqrt(2*9.80665*.16))
    assert main["blocked_required_l_s"] == pytest.approx(116*250/3600)
    assert main["overflow_l_s"] == pytest.approx(1700*.45*.06**1.5)
    level = main["blocked_water_level_mm"]
    assert 170 < level < 230
    assert 1700*.45*((level-170)/1000)**1.5 == pytest.approx(main["runoff_l_s"])
    assert canopy["blocked_required_l_s"] == 0 and canopy["blocked_water_level_mm"] is None


@pytest.mark.parametrize("intensity", [200, 225, 250, 275, 300])
def test_cloudburst_intensity_response_and_wind_wall_multiplier(intensity):
    s, roof = main_roof()
    s["intensity_mm_h"] = intensity
    assert not codes(s)
    a = audit_roof_stormwater_pv(s)["metrics"]
    roof["wind_wall_m2"] += 80
    b = audit_roof_stormwater_pv(s)["metrics"]
    assert b["runoff_l_s"]-a["runoff_l_s"] == pytest.approx(40*intensity/3600)
    assert a["array_kwp"] == b["array_kwp"]
    s["intensity_mm_h"] = 199.99
    assert "CLOUDBURST" in codes(s)


@pytest.mark.parametrize("kind,rise,passes", [
    ("box", 60, True), ("box", 59.999, False), ("box", 300, True), ("box", 300.001, False),
    ("eaves", 24, True), ("eaves", 23.999, False), ("eaves", 0, False), ("box", -25, False),
])
def test_hydraulic_grade_edges(kind, rise, passes):
    s, z = main_roof()
    z["gutter"].update(kind=kind, fall_mm=rise)
    assert ("GUTTER_GRADE" not in codes(s)) == passes
    if rise <= 0:
        assert "GUTTER_FLOW" in codes(s)


def test_full_freeboard_means_zero_working_flow_with_no_division_failure():
    s, z = main_roof()
    z["gutter"]["freeboard_mm"] = 250
    # The separate scupper still works when no normal depth remains.
    assert codes(s) == {"GUTTER_FLOW", "OUTLET_HEAD", "DOWNPIPE_FLOW"}
    assert audit_roof_stormwater_pv(s)["catchments"][0]["overflow_l_s"] > 8.06
    z["gutter"]["freeboard_mm"] = 49.999
    assert {"FREEBOARD", "WEIR_LEVEL"} <= codes(s)


def test_manning_monotonicity_with_independent_seeded_channels():
    rng = random.Random(52)
    for _ in range(100):
        b, d = rng.uniform(90, 600), rng.uniform(15, 200)
        grade = rng.uniform(.002, .02)
        q = gutter_capacity_l_s(b, d, grade)
        assert gutter_capacity_l_s(b, d, grade*4) == pytest.approx(2*q)
        assert gutter_capacity_l_s(b*2, d*2, grade) == pytest.approx(2**(8/3)*q)
        assert gutter_capacity_l_s(b, d, grade, .026) == pytest.approx(q/2)
        assert gutter_capacity_l_s(b, d+1, grade) > q


@pytest.mark.parametrize("use,minimum", [("residential", 200), ("commercial", 300)])
def test_box_gutter_alignment_and_maintenance_width(use, minimum):
    s, roof = main_roof()
    s["use"] = use
    roof["gutter"].update(width_mm=minimum)
    assert not codes(s)
    roof["gutter"].update(width_mm=minimum-.01, straight=False)
    assert codes(s) == {"BOX_ALIGNMENT", "BOX_WIDTH"}


def test_blocked_downpipe_never_waives_the_emergency_route():
    s, z = main_roof()
    z["downpipes"]["count"] = 3
    main = audit_roof_stormwater_pv(s)["catchments"][0]
    assert main["blocked_required_l_s"] == pytest.approx(main["runoff_l_s"]/3)
    z["overflow"] = None
    assert codes(s) == {"BOX_OVERFLOW", "BLOCKED_OUTLET"}
    with pytest.raises(ArchLuxGateError):
        lint_roof_stormwater_pv_qa(s)
    z["gutter"]["kind"] = "eaves"
    assert not codes(s)


def test_vertical_pipe_capacity_and_inlet_are_both_limiting():
    s, z = main_roof()
    z["overflow"] = None
    z["gutter"].update(kind="eaves", depth_mm=490, freeboard_mm=40)
    p = audit_roof_stormwater_pv(s)["catchments"][0]
    assert p["orifice_l_s"] > p["downpipes_l_s"] == p["vertical_l_s"]
    z["downpipes"].update(diameter_mm=75)
    assert codes(s) == {"DOWNPIPE_FLOW"}
    z["downpipes"].update(count=0)
    assert "DOWNPIPE_FLOW" in codes(s)


@pytest.mark.parametrize("patch,code", [
    (dict(width_mm=200), "BLOCKED_OUTLET"), (dict(height_mm=10), "BLOCKED_OUTLET"),
    (dict(crest_mm=169.99, height_mm=81), "WEIR_LEVEL"), (dict(crest_mm=100), "WEIR_LEVEL"),
    (dict(crest_mm=230, height_mm=20), "BLOCKED_OUTLET"), (dict(external=False), "SAFE_DISCHARGE"),
])
def test_concealed_overflow_negative_controls(patch, code):
    s, z = main_roof()
    z["overflow"].update(patch)
    assert code in codes(s)


@pytest.mark.parametrize("kind,pitch", [("metal_sheet", 3), ("tile", 17.5), ("polycarbonate", 5), ("glass_skylight", 5)])
def test_pitch_and_flashing_thresholds(kind, pitch):
    s, z = main_roof()
    z.update(cover=kind, pitch_deg=pitch, flashing_mm=150)
    assert not codes(s)
    z.update(pitch_deg=pitch-.001, flashing_mm=149.999)
    assert codes(s) == {"ROOF_PITCH", "FLASHING"}
    z["abutment"] = False
    assert codes(s) == {"ROOF_PITCH"}


def test_pv_power_projection_reserve_and_yield():
    s, roof = main_roof()
    p = roof["pv"]
    m = audit_roof_stormwater_pv(s)["metrics"]
    assert m["module_count"] == 21
    assert m["array_kwp"] == 21*.51
    assert m["yield_kwh_year"] == pytest.approx(21*.51*365*4.3*.78)
    assert m["peak_load_kg_m2"] == pytest.approx(31/(1.1*2.1*math.cos(math.radians(12))))
    p["allowance_kg_m2"] = m["peak_load_kg_m2"]
    assert not codes(s)
    p["mounting_kg"] += .001
    assert codes(s) == {"PV_SURCHARGE"}
    p.update(mounting_kg=5, allowance_kg_m2=18, tilt_deg=10, x_mm=600, y_mm=600)
    assert not codes(s)
    p.update(tilt_deg=9.99, y_mm=599.99, setback_mm=1)
    assert codes(s) == {"SELF_WASH", "PV_PERIMETER"}
    roof["pv"] = None
    assert not codes(s) and audit_roof_stormwater_pv(s)["metrics"]["yield_kwh_year"] == 0


@pytest.mark.parametrize("line,gap", [
    ([0, 0, 5000, 5000], 0), ([0, 0, 1000, 1000], 0), ([0, 400, 3500, 400], 600),
    ([400, 100, 400, 2100], 600), ([0, 0, 700, 600], 500), ([500, 2000, 2000, 500], 0),
    ([3000, 3000, 5000, 3000], math.sqrt(2)*1000),
])
def test_segment_to_panel_distance_including_diagonals_and_crossings(line, gap):
    assert _valley_clearance([1000, 1000, 1000, 1000], line) == pytest.approx(gap)
    assert _valley_clearance([1000, 1000, 1000, 1000], line[2:]+line[:2]) == pytest.approx(gap)


def test_access_and_shadow_distance_is_measured_from_each_module():
    s, z = main_roof()
    z["pv"].update(rows=1, columns=2, gap_x_mm=2500)
    z["skylights_mm"] = [[2600, 1400, 1300, 400]]
    z["valleys_mm"] = [[3000, 1000, 3500, 2400]]
    assert not codes(s)
    assert audit_roof_stormwater_pv(s)["catchments"][0]["skylight_mm"] == pytest.approx(600)
    z["skylights_mm"][0][0] -= .01
    z["valleys_mm"] = [[600, 700], [3300, 3000]]
    assert "INVALID_SPEC" in codes(s)
    z["valleys_mm"] = [[600, 700, 3300, 3000]]
    assert codes(s) == {"SKYLIGHT_BUFFER", "PV_VALLEY"}


def test_exported_pv_access_strip_follows_the_measured_setback():
    s = demo_roof_stormwater_pv_spec()
    roof, canopy = s["catchments"]
    assert canopy["pv"] is None
    for requested in (400, 900, 1600):
        roof["pv"]["setback_mm"] = requested
        root = ET.fromstring(render_roof_stormwater_pv_svg(s))
        strip, = root.findall('{*}rect[@class="setback"]')
        margin = max(600, requested)
        assert float(strip.get("data-mm")) == margin
        ratio = float(strip.get("width")) / float(strip.get("height"))
        assert ratio == pytest.approx((12000-2*margin)/(8500-2*margin), rel=1e-5)


def test_roof_svg_and_register_reconstruct_per_catchment_flows():
    s = demo_roof_stormwater_pv_spec()
    root = ET.fromstring(render_roof_stormwater_pv_svg(s))
    rows = list(csv.DictReader(io.StringIO(render_roof_stormwater_pv_csv(s))))
    assert [row["Catchment"] for row in rows] == ["R01", "R02"]
    assert len(root.findall('{*}rect[@class="module"]')) == int(rows[0]["PV_modules"]) == 21
    assert len(root.findall('{*}path[@class="valley"]')) == 1
    for col, kind in (("Runoff_L_s", "runoff_l_s"), ("Overflow_L_s", "overflow_l_s"), ("Outlets_L_s", "downpipes_l_s")):
        for el, row in zip(root.findall(f'{{*}}rect[@class="{kind}"]'), rows, strict=True):
            assert el.get("data-l-s") == row[col]
    s["catchments"][0]["overflow"] = None
    assert "HOLD" in render_roof_stormwater_pv_svg(s)
    assert "HOLD,HOLD" in render_roof_stormwater_pv_csv(s)


@pytest.mark.parametrize("key,patch", [
    ("gutter", dict(freeboard_mm=251)), ("gutter", dict(run_mm=0)), ("gutter", dict(manning_n=0)),
    ("gutter", dict(straight=1)), ("downpipes", dict(count=1.2)), ("downpipes", dict(diameter_mm=0)),
    ("overflow", dict(external=0)), ("overflow", dict(width_mm=-50)), ("pv", dict(rows=True)),
    ("pv", dict(rows=60, columns=60)), ("pv", dict(performance_ratio=1.01)), ("pv", dict(module_w=math.inf)),
    ("pv", dict(tilt_deg=90)), ("pv", dict(latitude_deg=50)), ("pv", dict(module_width_mm=0)),
])
def test_invalid_shapes_and_nonphysical_measurements_fail_closed(key, patch):
    s, z = main_roof()
    z[key].update(patch)
    assert "INVALID_SPEC" in codes(s)
    with pytest.raises(ValueError):
        render_roof_stormwater_pv_svg(s)
