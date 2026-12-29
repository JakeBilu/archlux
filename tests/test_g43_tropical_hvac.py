"""Design-hour heat balance, comfort geometry, drainage and G43 integration."""

import json
import math
import random
from copy import deepcopy

import pytest

from archlux import audit_tropical_hvac, demo_tropical_hvac_spec, lint_tropical_hvac_qa
from archlux.cli import main
from archlux.lint_gate import ArchLuxGateError, G43_TROPICAL_HVAC_QA
from archlux.tropical_hvac_qa import (
    BTU_H_PER_W, CAPACITY_BTU_H, PEOPLE_W, humidity_ratio, solar_vector, supply_hits,
)


def codes(spec):
    return {v["code"] for v in audit_tropical_hvac(spec)["violations"]}


def test_design_hour_energy_water_balance_and_reproducibility(tmp_path):
    s = demo_tropical_hvac_spec()
    original = deepcopy(s)
    r = audit_tropical_hvac(s)
    assert r["passed"] and r["gate"] == "G43" and not r["warnings"]
    assert s == original and audit_tropical_hvac(s) == r
    m = r["metrics"]
    assert m["area_m2"] == pytest.approx(5.4*4.6)
    assert m["volume_m3"] == pytest.approx(74.52)
    assert m["roof_w"] == pytest.approx(24.84*1.4*22)
    assert m["glazing_m2"] == pytest.approx(3.2*2.1+1.8*1.5)
    assert m["glass_conduction_w"] == pytest.approx((6.72*5.4+2.7*5.7)*10)
    assert m["sensible_w"] == pytest.approx(4058.4487718)
    assert m["latent_w"] == pytest.approx(858.5617337)
    assert m["sensible_ratio"] == pytest.approx(m["sensible_w"]/(m["sensible_w"]+m["latent_w"]))
    assert m["load_kw"] == pytest.approx((m["sensible_w"]+m["latent_w"])*1.05/1000)
    assert m["load_btu_h"] == pytest.approx(17616.41307)
    assert m["condensate_l_h"] == pytest.approx(1.235835, abs=1e-6)
    assert m["recommended_hp"] == 2 and m["capacity_btu_h"] == 18000
    assert m["drain_margin_mm"] == 6 and m["drain_run_mm"] == 4400
    assert m["throw_contacts"] == 0 and len(r["outlets"]) == 1
    path = tmp_path / "room.json"
    path.write_text(json.dumps(s))
    report = lint_tropical_hvac_qa(path)
    assert report.checks_run == [G43_TROPICAL_HVAC_QA] and report.summary == r


@pytest.mark.parametrize("latitude", [1, 3, 5])
def test_solar_symmetry_and_horizon(latitude):
    for day in (1, 81, 172, 266, 355, 366):
        for hour in (0, 6, 8.75, 12):
            e, n, u = solar_vector(latitude, day, hour)
            assert math.hypot(e, n, u) == pytest.approx(1)
            assert (-e, n, u) == pytest.approx(solar_vector(latitude, day, 24-hour))
            assert e >= -1e-9
    assert solar_vector(latitude, 81, 12)[2] == pytest.approx(math.cos(math.radians(latitude)))
    s = demo_tropical_hvac_spec()
    s["design"].update(latitude_deg=latitude, solar_hour=0)
    r = audit_tropical_hvac(s)
    assert r["metrics"]["solar_w"] == 0 and r["metrics"]["solar_altitude_deg"] < 0
    assert all(f["direct_cosine"] == 0 for f in r["facades"])


def test_cardinal_afternoon_and_morning_exposure_and_overhang_projection():
    s = demo_tropical_hvac_spec()
    f = s["facades"][0]
    w = f["windows"][0]

    def gain(direction, hour):
        f["orientation"] = direction
        s["design"]["solar_hour"] = hour
        return audit_tropical_hvac(s)["facades"][0]["windows"][0]["solar_w"]

    assert gain("W", 15.5) > gain("NW", 15.5) > max(gain("N", 15.5), gain("S", 15.5))
    assert gain("W", 15.5) == pytest.approx(gain("E", 8.5))
    assert gain("E", 8.5) > gain("W", 8.5)
    gain("W", 15.5)
    e, _, up = solar_vector(3, 105, 15.5)
    for fraction in (0, .25, .75, 1, 1.5):
        w["overhang_mm"] = (150+2100*fraction)*(-e)/up
        pane = audit_tropical_hvac(s)["facades"][0]["windows"][0]
        assert pane["shaded_fraction"] == pytest.approx(min(1, fraction))
        assert pane["incident_w_m2"] == pytest.approx(100+740*(-e)*max(1-fraction, 0))


def test_glass_rating_replacements_roof_and_height():
    s = demo_tropical_hvac_spec()
    w = s["facades"][0]["windows"][0]
    loads = []
    for glass in ("clear_6mm", "tinted", "solar_laminated", "low_e_double"):
        w["glass"] = glass
        loads.append(audit_tropical_hvac(s)["metrics"]["load_kw"])
    assert all(a > b for a, b in zip(loads, loads[1:]))
    w.update(shgc=0, u_w_m2k=1.2)
    r = audit_tropical_hvac(s)
    assert r["facades"][0]["windows"][0]["solar_w"] == 0
    assert r["metrics"]["glass_conduction_w"] == pytest.approx((6.72*1.2+2.7*5.7)*10)
    s["room"]["top_floor"] = False
    m = audit_tropical_hvac(s)["metrics"]
    assert m["sensible_w"] == pytest.approx(r["metrics"]["sensible_w"]-r["metrics"]["roof_w"])
    s["room"]["height_mm"] *= 2
    taller = audit_tropical_hvac(s)["metrics"]
    assert taller["volume_m3"] == pytest.approx(2*m["volume_m3"])
    assert taller["air_latent_w"] > m["air_latent_w"] and taller["wall_w"] > m["wall_w"]


@pytest.mark.parametrize("use", PEOPLE_W)
def test_internal_loads_and_fresh_air_are_counted_once(use):
    s = demo_tropical_hvac_spec()
    s["room"].update(use=use, top_floor=False)
    s["facades"] = []
    s["design"].update(infiltration_ach=0, fresh_air_l_s=0, allowance_pct=0)
    s["heat_gains"].update(cooking_w=1000, moisture_kg_h=1.2, occupants=12)
    m = audit_tropical_hvac(s)["metrics"]
    sensible, latent = PEOPLE_W[use]
    assert m["air_latent_w"] == m["air_sensible_w"] == 0
    assert m["sensible_w"] == 12*sensible+130+230+1000
    assert m["latent_w"] == pytest.approx(12*latent+1.2*2501000/3600)
    assert m["condensate_l_h"] == pytest.approx(1.2+12*latent*3600/2501000)
    s["design"].update(fresh_air_l_s=100, outdoor_rh_pct=0)
    d = audit_tropical_hvac(s)["metrics"]
    assert d["air_latent_w"] == 0 and d["air_sensible_w"] == pytest.approx(1.18*1006)
    assert humidity_ratio(24, 55) == pytest.approx(.01022, abs=1e-5)
    assert humidity_ratio(34, 70) > humidity_ratio(34, 60) > humidity_ratio(24, 60) > 0


def test_seeded_solar_and_latent_load_monotonicity():
    rng = random.Random(43)
    for _ in range(80):
        s = demo_tropical_hvac_spec()
        s["design"].update(solar_hour=rng.uniform(6, 18), latitude_deg=rng.uniform(1, 5),
                           day_of_year=rng.randint(1, 366), outdoor_rh_pct=rng.uniform(10, 90))
        w = s["facades"][0]["windows"][0]
        w.update(overhang_mm=rng.uniform(0, 1200), shgc=rng.random())
        first = audit_tropical_hvac(s)["metrics"]
        w["overhang_mm"] += 900
        w["shgc"] *= .8
        s["design"]["outdoor_rh_pct"] += 10
        second = audit_tropical_hvac(s)["metrics"]
        assert second["solar_w"] <= first["solar_w"]+1e-9
        assert second["latent_w"] >= first["latent_w"]
        assert 0 < second["sensible_ratio"] <= 1


@pytest.mark.parametrize("hp,rating", [(1, 9300), (1.5, 12500), (2, 18000), (2.5, 23000),
                                       (3, 28000), (3.5, 32000), (4, 36000), (5, 46000)])
def test_class_thresholds_and_over_capacity(hp, rating):
    s = demo_tropical_hvac_spec()
    s["unit"]["hp"] = hp
    s["room"]["top_floor"] = False
    s["facades"] = []
    s["design"].update(infiltration_ach=0, fresh_air_l_s=0, allowance_pct=0)
    s["heat_gains"].update(occupants=0, lighting_w=0, equipment_w=rating/BTU_H_PER_W)
    m = audit_tropical_hvac(s)["metrics"]
    assert m["capacity_btu_h"] == rating and m["recommended_hp"] == hp
    s["heat_gains"]["equipment_w"] += 1
    r = audit_tropical_hvac(s)
    nxt = next((n for n in CAPACITY_BTU_H if n > hp), None)
    assert r["metrics"]["recommended_hp"] == nxt
    assert bool(r["warnings"]) == (hp == 5)


def test_fixed_speed_modulation_and_latent_limits():
    s = demo_tropical_hvac_spec()
    m = audit_tropical_hvac(s)["metrics"]
    u = s["unit"]
    u["inverter"] = False
    for ratio, blocked in ((.89999, {"UNDERSIZED"}), (.9, set()), (1.35, set()), (1.35001, {"SHORT_CYCLING"})):
        u["rated_btu_h"] = ratio*m["load_btu_h"]
        assert codes(s) == blocked
    for inverter, dry in [(True, False), (False, True)]:
        u.update(inverter=inverter, dehumidification=dry)
        assert not codes(s) and audit_tropical_hvac(s)["warnings"]
    u["latent_capacity_w"] = m["latent_w"]-1
    assert codes(s) == {"LATENT_CAPACITY"}
    u["latent_capacity_w"] += 1
    assert not codes(s)


@pytest.mark.parametrize("kind,code", [
    ("pillow", "PILLOW_DRAFT"), ("fan", "FAN_TURBULENCE"),
    ("gas_hob", "FLAME_THROW"), ("dining_flame", "FLAME_THROW"),
])
def test_real_height_draft_disc_and_rotation(kind, code):
    s = demo_tropical_hvac_spec()
    s["unit"].update(x_mm=2300, y_mm=2300, z_mm=2550, down_deg=30, vertical_deg=10, spread_deg=20)
    target = dict(kind=kind, x_mm=2300, y_mm=300, z_mm=1400, radius_mm=80)
    s["targets"] = [target]
    assert not codes(s)
    s["unit"]["style"] = "cassette"
    r = audit_tropical_hvac(s)
    assert codes(s) == {code}
    assert r["contacts"] == [{"target": 0, "kind": kind, "outlets": [3]}]
    s["unit"].update(style="wall_split", yaw_deg=-90)
    assert supply_hits(s["unit"], target) == [0]
    s["targets"][0]["z_mm"] = 2700
    assert not codes(s)
    s["unit"].update(down_deg=0, vertical_deg=20)
    assert codes(s) == {code}


def test_finite_jet_caps_and_side_tangency():
    u = demo_tropical_hvac_spec()["unit"]
    u.update(x_mm=0, y_mm=0, down_deg=0, spread_deg=60, throw_mm=3000)
    obj = dict(x_mm=3300, y_mm=0, z_mm=u["z_mm"], radius_mm=300)
    assert supply_hits(u, obj) == [0]
    obj["x_mm"] += .01
    assert not supply_hits(u, obj)
    phi = math.radians(30)
    obj.update(x_mm=1800*math.cos(phi)-300*math.sin(phi), y_mm=1800*math.sin(phi)+300*math.cos(phi))
    assert supply_hits(u, obj) == [0]
    obj["radius_mm"] -= .01
    assert not supply_hits(u, obj)
    u.update(down_deg=90, vertical_deg=5)
    obj.update(x_mm=0, y_mm=0, z_mm=1000)
    assert supply_hits(u, obj) == [0]


@pytest.mark.parametrize("threshold", [15, 20, 25])
def test_confirmed_charge_extension_and_condensation(threshold):
    s = demo_tropical_hvac_spec()
    s["refrigerant"].update(run_m=threshold, precharge_m=threshold)
    assert not codes(s)
    s["refrigerant"]["run_m"] += .001
    s["drain"]["insulated"] = False
    assert codes(s) == {"REFRIGERANT_CHARGE", "DRAIN_INSULATION"}
    s["refrigerant"]["additional_charge_confirmed"] = True
    s["drain"]["concealed"] = False
    r = audit_tropical_hvac(s)
    assert r["passed"] and r["warnings"] and r["metrics"]["precharge_margin_m"] < 0


def test_gravity_segments_are_checked_individually_including_vertical_drops():
    s = demo_tropical_hvac_spec()
    route = s["drain"]["route_mm"]
    route[1][-1] = 2480
    assert not codes(s) and audit_tropical_hvac(s)["metrics"]["drain_margin_mm"] == 0
    for level in (2480.01, 2500, 2510):
        route[1][-1] = level
        r = audit_tropical_hvac(s)
        assert codes(s) == {"DRAIN_FALL"}
        assert r["violations"][0]["target"] == "drain.route_mm[0:1]"
        assert r["drain_segments"][2]["slope"] is None
        assert r["metrics"]["drain_fall_mm"] > r["metrics"]["drain_run_mm"]/100
    route[1][-1] = 2480
    route[-1][-1] = s["drain"]["outlets"][0]["point_mm"][-1] = 2441
    assert codes(s) == {"DRAIN_FALL"}
    route[-1] = route[-2]
    assert "INVALID_SPEC" in codes(s)


def test_drain_endpoint_and_nearest_surveyed_outlet_review(tmp_path, capsys):
    s = demo_tropical_hvac_spec()
    s["drain"]["outlets"][1]["point_mm"] = [300, 1700, 150]
    assert audit_tropical_hvac(s)["warnings"] and not codes(s)
    s["drain"]["destination"] = 1
    assert codes(s) == {"DRAIN_OUTLET"}
    with pytest.raises(ArchLuxGateError):
        lint_tropical_hvac_qa(s)
    file = tmp_path / "drain.json"
    file.write_text(json.dumps(s))
    assert main(["hvac-qa", "--input", str(file), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["violations"][0]["code"] == "DRAIN_OUTLET"


@pytest.mark.parametrize("group,key,value", [
    ("design", "solar_hour", 25), ("design", "latitude_deg", .5), ("design", "latitude_deg", 6),
    ("design", "day_of_year", 366.5), ("design", "outdoor_c", 24), ("design", "indoor_rh_pct", 101),
    ("room", "height_mm", 0), ("room", "top_floor", 1), ("unit", "hp", 2.2), ("unit", "depth_mm", -1),
    ("heat_gains", "occupants", True), ("heat_gains", "equipment_w", math.inf), ("unit", "x_mm", 6000),
    ("unit", "style", "other"), ("refrigerant", "precharge_m", 26), ("refrigerant", "precharge_m", 14),
    ("drain", "destination", True), ("drain", "route_mm", [[0, 0, 0]]), ("drain", "outlets", []),
])
def test_malformed_measurements_are_finite_failures(group, key, value):
    s = demo_tropical_hvac_spec()
    s[group][key] = value
    result = audit_tropical_hvac(s)
    assert result["status"] == "INVALID_SPEC" and not result["passed"]
    json.dumps(result, allow_nan=False)


def test_glazing_area_is_not_double_counted_or_overfilled():
    s = demo_tropical_hvac_spec()
    f = s["facades"][0]
    w = f["windows"][0]
    w["shgc"] = 1.01
    assert "INVALID_SPEC" in codes(s)
    w.update(shgc=.3, width_mm=4601)
    assert "INVALID_SPEC" in codes(s)
    w["width_mm"] = 4600
    f["windows"].append(deepcopy(w))
    assert "INVALID_SPEC" in codes(s)
    f["windows"] = []
    f["wall_width_mm"] = 17000
    assert "INVALID_SPEC" in codes(s)


def test_cassette_footprint_uses_the_full_plan_width_and_depth():
    s = demo_tropical_hvac_spec()
    s["unit"].update(style="cassette", x_mm=420, y_mm=420, width_mm=840, depth_mm=840)
    s["targets"] = []
    assert not codes(s)
    for x, y in [(419, 420), (420, 419), (4981, 420), (420, 4181)]:
        s["unit"].update(x_mm=x, y_mm=y)
        assert codes(s) == {"CASSETTE_FIT"}
