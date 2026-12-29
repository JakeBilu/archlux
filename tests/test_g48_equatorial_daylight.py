"""Independent G48 solar, lightwell, workplane and glare checks."""

import json
import math
import random
from copy import deepcopy

import pytest

from archlux import (
    audit_equatorial_daylight, demo_daylight_spec, lightwell_efficiency, lint_equatorial_daylight, solar_position,
)
from archlux.cli import main
from archlux.equatorial_daylight import _area, _beam, _clip, _contains, _openings, _paint, _sky_factor
from archlux.lint_gate import ArchLuxGateError, G48_EQUATORIAL_DAYLIGHT


def codes(result):
    return {v["code"] for v in result["violations"]}


def unshaded():
    s = demo_daylight_spec()
    s["location"].update(month=3, hour=16.5)
    s["windows"][0]["overhang_mm"] = 0
    s["skylights"] = []
    return s


def test_daylight_demo_reproduces_without_mutation(tmp_path):
    s = demo_daylight_spec()
    original = deepcopy(s)
    r = audit_equatorial_daylight(s)
    assert s == original and r == audit_equatorial_daylight(s)
    assert r["gate"] == "G48" and r["passed"]
    m = r["metrics"]
    assert m["median_lux"] == pytest.approx(791.5734997)
    assert m["daylight_factor_pct"] == pytest.approx(4.33776039)
    assert m["sunlit_floor_m2"] == pytest.approx(2.13327874)
    assert m["workplane_mm"] == 750 and m["grid_count"] == 99
    assert m["max_target_lux"] == 0 and len(r["sun_path"]) == 31
    assert len(r["patches"]) == 2 and len(r["wells"]) == 1
    path = tmp_path / "daylight.json"
    path.write_text(json.dumps(s))
    report = lint_equatorial_daylight(path)
    assert report.checks_run == [G48_EQUATORIAL_DAYLIGHT] and report.summary == r


@pytest.mark.parametrize("latitude", [1, 1.5, 3, 5])
def test_both_solstices_cross_opposite_sides_of_the_zenith(latitude):
    june, december = [solar_position(latitude, month, 12) for month in (6, 12)]
    assert june["azimuth_deg"] == pytest.approx(0) and december["azimuth_deg"] == pytest.approx(180)
    assert june["north"] > 0 > december["north"]
    assert june["altitude_deg"] == pytest.approx(90-23.44+latitude, abs=.03)
    assert december["altitude_deg"] == pytest.approx(90-23.44-latitude, abs=.03)
    if latitude == 1.5:
        assert 90-june["altitude_deg"] == pytest.approx(22, abs=.1)
        assert 90-december["altitude_deg"] == pytest.approx(25, abs=.1)


@pytest.mark.parametrize("month", range(1, 13))
def test_vector_normalisation_morning_afternoon_and_clock_conversion(month):
    for hour in (7, 9.5, 12, 15, 17.5):
        civil = solar_position(1.5, month, hour, time_basis="civil")
        solar = solar_position(1.5, month, civil["solar_hour"])
        assert civil["solar_hour"] == pytest.approx(hour+103.75/15-8+civil["equation_minutes"]/60)
        assert math.hypot(civil["east"], civil["north"], civil["up"]) == pytest.approx(1, abs=1e-12)
        assert civil["altitude_deg"] == pytest.approx(solar["altitude_deg"], abs=1e-7)
        assert civil["azimuth_deg"] == pytest.approx(solar["azimuth_deg"], abs=1e-7)
    assert solar_position(1.5, month, 9)["east"] > 0
    assert solar_position(1.5, month, 15)["east"] < 0


def test_meridian_and_civil_noon_are_different_in_utc_eight():
    local = solar_position(1.5, 3, 12, time_basis="civil")
    meridian = solar_position(1.5, 3, 12)
    assert local["solar_hour"] == pytest.approx(10.7961, abs=.001)
    assert local["altitude_deg"] < 72 and meridian["altitude_deg"] > 88
    assert local["azimuth_deg"] == pytest.approx(93.884, abs=.01)


@pytest.mark.parametrize("face,index,sign", [("W", 0, -1), ("E", 0, 1), ("S", 1, -1), ("N", 1, 1)])
def test_side_aperture_projection_and_overhang_at_45_degrees(face, index, sign):
    s = unshaded()
    s["windows"][0]["face"] = face
    dims = (5400, 4600, 3000)
    opening, = _openings(s, dims)
    vector = [0., 0., math.sqrt(.5)]
    vector[index] = sign*vector[2]
    poly, projected = _beam(opening, vector, 0, dims)
    assert _area(poly) == pytest.approx(2700*1700)
    assert projected == pytest.approx(2700*1700*math.sqrt(.5))
    edge = dims[index] if sign > 0 else 0
    assert sorted(abs(p[index]-edge) for p in poly) == pytest.approx([800, 800, 2500, 2500])
    desk, _ = _beam(opening, vector, 750, dims)
    assert min(abs(p[index]-edge) for p in desk) == pytest.approx(50)
    opening["shade"] = 1000
    partial, _ = _beam(opening, vector, 0, dims)
    assert _area(partial) == pytest.approx((1700+150-1000)*2700)
    opening["shade"] = 1850
    assert not _beam(opening, vector, 0, dims)[0]
    opening["shade"] = 0
    vector[index] *= -1
    assert not _beam(opening, vector, 0, dims)[0]


@pytest.mark.parametrize("depth", [0, 250, 600, 1200, 1700, 2200])
def test_skylight_beam_needs_clearance_at_both_rims(depth):
    s = demo_daylight_spec()
    s["windows"] = []
    s["skylights"][0]["depth_mm"] = depth
    dims = (5400, 4600, 3000)
    opening, = _openings(s, dims)
    nadir, _ = _beam(opening, (0, 0, 1), 750, dims)
    assert _area(nadir) == pytest.approx(1700*1500)
    beam, projected = _beam(opening, (math.sqrt(.5), 0, math.sqrt(.5)), 750, dims)
    expected = 1500*max(0, 1700-depth)
    assert _area(beam) == pytest.approx(expected, abs=1e-6)
    assert projected == pytest.approx(expected*math.sqrt(.5), abs=1e-6)


def test_convex_clipping_and_scan_lines_agree_with_point_in_polygon():
    assert _area(_clip([(-1, -1), (7, -1), (7, 8), (-1, 8)], 5, 4)) == 20
    assert _clip([(1, -2), (5, -2), (5, 0), (1, 0)], 5, 4) == []
    rng = random.Random(48)
    xs, ys = [250+i*500 for i in range(10)], [250+i*500 for i in range(9)]
    for _ in range(140):
        a, b = rng.uniform(-3000, 5400), rng.uniform(-3000, 4600)
        width, length, shift = rng.uniform(100, 6000), rng.uniform(100, 6000), rng.uniform(-2600, 2600)
        poly = _clip([(a, b), (a+width, b), (a+width+shift, b+length), (a+shift, b+length)], 5400, 4600)
        assert all(-1e-8 <= x <= 5400+1e-8 and -1e-8 <= y <= 4600+1e-8 for x, y in poly)
        values = [0]*len(xs)*len(ys)
        _paint(values, poly, xs, ys, 100)
        assert values == [100*int(_contains(poly, x, y)) for y in ys for x in xs]


def test_cavity_ratio_efficiency_and_diffuse_flux_without_a_window():
    assert lightwell_efficiency(1000, 1000, 0, .5) == (0., 1.)
    ratio, efficiency = lightwell_efficiency(2000, 2000, 1000, .65)
    assert ratio == 5 and efficiency == pytest.approx(math.exp(-5*(.16368-.144678*.65)))
    assert lightwell_efficiency(2000, 2000, 1000, .75)[1] > efficiency
    s = demo_daylight_spec()
    s["windows"] = []
    s["sky"]["direct_normal_lux"] = 0
    readings = []
    for depth in (0, 600, 1200, 3000, 5000):
        s["skylights"][0]["depth_mm"] = depth
        r = audit_equatorial_daylight(s)
        assert 0 < r["wells"][0]["efficiency"] <= 1
        readings.append(r["metrics"]["median_lux"])
    assert all(a > b for a, b in zip(readings, readings[1:]))
    assert readings[0] > 300 > 150 > readings[-1]
    assert "WORKPLANE_MEDIAN" in codes(r)


def test_small_overhead_aperture_matches_projected_solid_angle_limit():
    s = demo_daylight_spec()
    s["windows"] = []
    s["skylights"][0].update(bounds_mm=[2690, 2290, 2710, 2310], depth_mm=0, vt=1.)
    opening, = _openings(s, (5400, 4600, 3000))
    sky = _sky_factor(opening, 2700, 2300, 750, 3000)
    # Zenith luminance relative to diffuse horizontal illuminance.
    expected = 9/(7*math.pi)*400/2250**2
    assert sky == pytest.approx(expected, rel=1e-4)


@pytest.mark.parametrize("width,depth", [(5400, 4600), (5101, 4751), (5000, 4500), (5700, 4671)])
def test_grid_integrates_partial_edge_areas_and_flux_once(width, depth):
    s = demo_daylight_spec()
    s["room"].update(width_mm=width, length_mm=depth)
    r = audit_equatorial_daylight(s)
    grid, m = r["grid"], r["metrics"]
    assert grid["spacing_mm"] == 500
    assert grid["columns"]*grid["rows"] == m["grid_count"]
    cells = grid["cells"]
    assert sum(c["area_m2"] for c in cells) == pytest.approx(width*depth/1e6)
    for axis in ("x_mm", "y_mm"):
        positions = sorted({p[axis] for p in cells})
        assert all(b-a == 500 for a, b in zip(positions, positions[1:]))
    for c in cells:
        assert c["lux"] == pytest.approx(c["sky_lux"]+c["bounce_lux"]+c["direct_lux"])
        assert 0 <= c["daylit_hours"] <= 3650
        assert 0 <= c["exposed_hours"] <= 3650
    annual = 100e6/(width*depth)
    assert m["sda_proxy_pct"] == pytest.approx(annual*sum(c["area_m2"] for c in cells if c["daylit_hours"] >= 1825))
    assert m["ase_proxy_pct"] == pytest.approx(annual*sum(c["area_m2"] for c in cells if c["exposed_hours"] > 250))


def test_dark_room_and_overcast_sky_have_no_direct_patch():
    s = demo_daylight_spec()
    s["windows"] = []
    s["skylights"] = []
    r = audit_equatorial_daylight(s)
    assert codes(r) == {"WORKPLANE_MEDIAN"} and not r["patches"]
    for name in ("sda_proxy_pct", "ase_proxy_pct", "max_lux", "sunlit_floor_m2", "bounce_lux", "daylight_factor_pct"):
        assert r["metrics"][name] == 0
    s = demo_daylight_spec()
    s["sky"]["direct_normal_lux"] = 0
    r = audit_equatorial_daylight(s)
    assert r["metrics"]["sunlit_floor_m2"] == r["metrics"]["ase_proxy_pct"] == 0
    assert r["metrics"]["min_lux"] > 0
    for cell in r["grid"]["cells"]:
        assert cell["lux"] == pytest.approx(r["metrics"]["sky_lux"]*cell["daylight_factor_pct"]/100)
    s["location"]["hour"] = 0
    r = audit_equatorial_daylight(s)
    assert r["metrics"]["max_lux"] == 0 and r["sun"]["altitude_deg"] < 0


@pytest.mark.parametrize("kind", ["monitor", "tv"])
def test_west_glare_depends_on_target_normal_and_actual_shade_geometry(kind):
    s = unshaded()
    s["targets"][0]["kind"] = kind
    r = audit_equatorial_daylight(s)
    assert codes(r) == {"GLARE_HOTSPOT"}
    witness = r["targets"][0]
    assert witness["source"] == "window[0]" and witness["direct_lux"] > 30000
    assert "sheer" in witness["recommendation"] and 2100 < witness["shade_depth_mm"] < 2200
    s["targets"][0]["azimuth_deg"] = 90
    assert audit_equatorial_daylight(s)["metrics"]["max_target_lux"] == 0
    s["targets"][0]["azimuth_deg"] = 270
    s["windows"][0]["overhang_mm"] = witness["shade_depth_mm"]-.1
    assert "GLARE_HOTSPOT" in codes(audit_equatorial_daylight(s))
    s["windows"][0]["overhang_mm"] += .2
    assert "GLARE_HOTSPOT" not in codes(audit_equatorial_daylight(s))


def test_east_morning_and_sheer_transmission_and_strict_glare_limit():
    s = unshaded()
    s["location"]["hour"] = 7.5
    s["windows"][0]["face"] = "E"
    s["targets"][0].update(position_mm=[3800, 1650, 1100], azimuth_deg=90)
    first = audit_equatorial_daylight(s)["targets"][0]["direct_lux"]
    assert first > 2500
    s["windows"][0]["sheer"] = True
    assert audit_equatorial_daylight(s)["targets"][0]["direct_lux"] == pytest.approx(first*.18)
    s["windows"][0]["sheer"] = False
    s["sky"]["direct_normal_lux"] *= 2500/first
    r = audit_equatorial_daylight(s)
    assert r["targets"][0]["direct_lux"] == pytest.approx(2500) and "GLARE_HOTSPOT" not in codes(r)
    s["sky"]["direct_normal_lux"] += .1
    assert "GLARE_HOTSPOT" in codes(audit_equatorial_daylight(s))


def test_pillow_hit_originates_at_the_roof_and_disappears_when_the_roof_is_closed():
    s = demo_daylight_spec()
    s["location"].update(month=12, hour=12)
    r = audit_equatorial_daylight(s)
    assert r["targets"][1]["source"] == "roof[0]"
    assert "diffuser" in r["targets"][1]["recommendation"]
    assert r["targets"][1]["shade_depth_mm"] is None
    s["skylights"] = []
    assert audit_equatorial_daylight(s)["metrics"]["glare_count"] == 0


def test_realistic_reflectance_cap_and_first_bounce():
    s = demo_daylight_spec()
    s["room"].update(wall_reflectance=0, floor_reflectance=0)
    a = audit_equatorial_daylight(s)
    assert a["metrics"]["bounce_lux"] == 0
    s["room"].update(wall_reflectance=.76, floor_reflectance=.76)
    s["skylights"][0]["well_reflectance"] = .76
    b = audit_equatorial_daylight(s)
    assert b["metrics"]["bounce_lux"] > 0 and "ALBEDO_CAP" not in codes(b)
    s["room"]["wall_reflectance"] = .99
    s["skylights"][0]["well_reflectance"] = .85
    c = audit_equatorial_daylight(s)
    assert "ALBEDO_CAP" in codes(c)
    assert c["metrics"] == b["metrics"]


def test_leap_year_sample_weights_and_sky_independence_of_selected_hour():
    s = demo_daylight_spec()
    s["location"].update(year=2028, month=2, day=29, hour=12)
    a = audit_equatorial_daylight(s)["metrics"]
    s["location"].update(hour=17)
    b = audit_equatorial_daylight(s)["metrics"]
    assert a["sample_hours"] == b["sample_hours"] == 3660
    for key in ("sda_proxy_pct", "ase_proxy_pct", "daylight_factor_pct"):
        assert a[key] == b[key]
    assert a["median_lux"] != b["median_lux"]


def test_lint_and_cli_return_glare_evidence(tmp_path, capsys):
    s = unshaded()
    with pytest.raises(ArchLuxGateError):
        lint_equatorial_daylight(s)
    path = tmp_path / "study.json"
    path.write_text(json.dumps(s))
    assert main(["daylight", "--input", str(path), "--json"]) == 1
    r = json.loads(capsys.readouterr().out)
    assert r["checks_run"] == [G48_EQUATORIAL_DAYLIGHT] and r["metrics"]["glare_count"] == 1
    assert len(r["grid"]["cells"]) == 99


@pytest.mark.parametrize("field,key,value", [
    ("location", "latitude_deg", 0), ("location", "latitude_deg", 5.1), ("location", "hour", 24),
    ("location", "month", 13), ("location", "day", 31), ("location", "time_basis", "unknown"),
    ("location", "utc_offset_h", math.nan), ("room", "workplane_mm", 3000),
    ("room", "target_lux", 301), ("room", "target_lux", 149), ("room", "height_mm", 0),
    ("sky", "direct_normal_lux", -1), ("sky", "diffuse_horizontal_lux", math.inf),
    ("window", "sill_mm", 2500), ("window", "head_mm", 3100), ("window", "vt", 1.1),
    ("window", "width_mm", 4500), ("window", "face", "NE"), ("window", "sheer", 1),
    ("roof", "bounds_mm", [1, 5, 5, 4]), ("roof", "depth_mm", -50), ("roof", "well_reflectance", 1.1),
    ("screen", "kind", "other"), ("screen", "position_mm", [400, 300, 4000]),
])
def test_invalid_geometry_and_weather_data(field, key, value):
    s = demo_daylight_spec()
    group = {"roof": s["skylights"][0], "screen": s["targets"][0], "window": s["windows"][0]}.get(field)
    (s[field] if group is None else group)[key] = value
    r = audit_equatorial_daylight(s)
    assert r["status"] == "INVALID_SPEC" and not r["passed"]
    json.dumps(r, allow_nan=False)


@pytest.mark.parametrize("key", ["windows", "skylights"])
def test_overlapping_openings_are_rejected_to_prevent_double_counting(key):
    s = demo_daylight_spec()
    s[key].append(deepcopy(s[key][0]))
    assert "INVALID_SPEC" in codes(audit_equatorial_daylight(s))
