"""G47 branch protection, diversity, phase locks and physical rail packing."""

import csv
import io
import json
import math
import random
from copy import deepcopy
from xml.etree import ElementTree

import pytest

from archlux import (
    audit_electrical_db, compile_db_schedule, demo_electrical_db_spec, lint_electrical_db,
    render_db_csv, render_db_svg, voltage_drop_pct,
)
from archlux.cli import main
from archlux.electrical_db_schedule import AREAS, ENCLOSURES, EV, derating_factor
from archlux.lint_gate import ArchLuxGateError, G47_ELECTRICAL_DB_SCHEDULE


def codes(spec):
    return {v["code"] for v in audit_electrical_db(spec)["violations"]}


def isolated(kind, currents):
    spec = demo_electrical_db_spec("single_100")
    template = spec["circuits"][2]
    spec["circuits"] = [dict(template, kind=kind, watts=230*amps, breaker_a=32, area_mm2=10) for amps in currents]
    return spec


def test_house_benchmark_and_no_mutation(tmp_path):
    s = demo_electrical_db_spec()
    original = deepcopy(s)
    r = audit_electrical_db(s)
    assert r == audit_electrical_db(s) and s == original and r["passed"]
    assert r["gate"] == "G47" and r["phase_currents_a"] == pytest.approx([43.8, 44, 44.72])
    assert r["phase_connected_a"] == [49, 44, 52]
    m = r["metrics"]
    assert m["connected_kw"] == pytest.approx(33.31)
    assert m["md_kw"] == pytest.approx(30.4396)
    assert m["md_kva"] == pytest.approx(30.52472517)
    assert m["imbalance_pct"] == pytest.approx(100*(44.72-43.8)/((43.8+44+44.72)/3))
    assert m["max_phase_a"] == 44.72 and m["main_margin_a"] == pytest.approx(15.28)
    assert m["used_ways"] == 40 and m["spare_ways"] == 14 and m["recommended_ways"] == 54
    assert all(c["status"] == "PASS" and c["ib_a"] <= c["breaker_a"] <= c["iz_a"] for c in r["circuits"])
    path = tmp_path / "db.json"
    path.write_text(json.dumps(s))
    assert lint_electrical_db(path).checks_run == [G47_ELECTRICAL_DB_SCHEDULE]
    assert lint_electrical_db(s).summary == r


@pytest.mark.parametrize("name,phases,rating", [
    ("single_63", 1, 63), ("single_100", 1, 100), ("tpn_60", 3, 60), ("tpn_100", 3, 100),
])
def test_incoming_supply_and_main_poles(name, phases, rating):
    s = demo_electrical_db_spec(name)
    r = audit_electrical_db(s)
    assert r["passed"] and len(r["phase_currents_a"]) == phases
    assert r["metrics"]["incoming_a"] == rating and r["metrics"]["phases"] == phases
    if phases == 1:
        assert r["metrics"]["imbalance_pct"] == 0
    s.update(isolator_a=rating-1, isolator_poles=phases, spd_type=1, busbar_a=rating-1)
    assert codes(s) == {"MAIN_SWITCH", "ISOLATOR_POLES", "SURGE_PROTECTION", "BUSBAR_RATING"}


@pytest.mark.parametrize("kind,loads,expected", [
    ("lighting", [6, 4], 6.6), ("sockets", [10, 8, 4], 14.8), ("power", [8], 8),
    ("power", [14, 6], 15), ("cooking", [18, 7], 14.5), ("cooking", [8], 8),
    ("instant_heater", [5, 10, 15, 12], 30.75), ("storage_heater", [8, 10], 18),
    ("cooling", [8, 12], 20), ("pump", [8, 12], 20), ("submain", [16, 25], 41),
])
def test_household_allowances_are_applied_to_each_service_once(kind, loads, expected):
    s = isolated(kind, loads)
    r = audit_electrical_db(s)
    assert r["phase_currents_a"] == pytest.approx([expected])
    assert r["phase_connected_a"] == pytest.approx([sum(loads)])
    assert sum(c["md_a"] for c in r["circuits"]) == pytest.approx(expected)
    assert all(c["ib_a"] == load for c, load in zip(r["circuits"], loads))
    s["use"] = "commercial"
    assert audit_electrical_db(s)["phase_currents_a"] == pytest.approx([sum(loads)])


def test_control_socket_is_counted_once_and_commercial_loads_require_declared_factors():
    s = isolated("cooking", [25])
    s["circuits"][0]["control_socket"] = True
    r = audit_electrical_db(s)
    assert r["phase_connected_a"] == [30] and r["phase_currents_a"] == [19.5]
    s = isolated("power", [20])
    s["circuits"][0]["utilisation"] = .65
    assert "INVALID_SPEC" in codes(s)
    s["use"] = "commercial"
    r = audit_electrical_db(s)
    assert r["warnings"] and r["phase_currents_a"] == [13] and r["circuits"][0]["ib_a"] == 20


def test_supply_review_and_undiversified_board_rating_are_distinct_from_maximum_demand():
    s = isolated("power", [30, 30, 30, 30])
    r = audit_electrical_db(s)
    assert r["phase_currents_a"] == [65] and r["phase_connected_a"] == [120]
    assert codes(s) == {"SINGLE_PHASE_MD"}
    s["busbar_a"] = 100
    assert codes(s) == {"SINGLE_PHASE_MD", "BUSBAR_RATING"}
    s["supply"] = "single_63"
    assert "MAIN_DEMAND" in codes(s)


@pytest.mark.parametrize("zone,allowed", [("general", 30), ("splash_socket", 30), ("bath", 10), ("pool", 10), ("wet", 10)])
def test_residual_limits_at_and_above_threshold(zone, allowed):
    s = isolated("sockets", [5])
    c = s["circuits"][0]
    c.update(zone=zone, rcd_ma=allowed)
    assert not codes(s)
    c["rcd_ma"] += .01
    assert codes(s) == {"RESIDUAL_CURRENT"}
    c.update(rcd_type="none", rcd_ma=0)
    assert codes(s) == {"RESIDUAL_CURRENT"}


@pytest.mark.parametrize("profile,amps", [("ev_7", 32), ("ev_11", 16), ("ev_22", 32)])
@pytest.mark.parametrize("kind,dc,ok", [("B", 0, True), ("A", 6, True), ("A", 0, False),
                                       ("A", 6.1, False), ("AC", 6, False), ("none", 6, False)])
def test_charger_ac_and_dc_fault_protection_are_independent(profile, amps, kind, dc, ok):
    s = demo_electrical_db_spec("single_63" if profile == "ev_7" else "tpn_100")
    n, power, _ = EV[profile]
    ev = s["circuits"][-1]
    ev.update(kind=profile, watts=power, phases=n, area_mm2=10, breaker_a=amps, rcd_type=kind, dc_detection_ma=dc)
    r = audit_electrical_db(s)
    assert r["circuits"][-1]["ib_a"] == r["circuits"][-1]["md_a"] == amps
    assert ("EV_DC_PROTECTION" not in codes(s)) is ok
    assert ("RESIDUAL_CURRENT" in codes(s)) == (kind == "none")
    ev.update(rcd_ma=100, dedicated=False)
    assert {"EV_DEDICATED", "RESIDUAL_CURRENT"} <= codes(s)


def test_invalid_charger_nameplate_and_phase_mismatch():
    s = demo_electrical_db_spec("single_100")
    ev = s["circuits"][-1]
    ev.update(kind="ev_22", watts=7000, phases=3)
    assert {"EV_RATING", "SUPPLY_PHASES"} <= codes(s)
    ev.update(phases=1, watts=22000)
    assert {"EV_RATING", "BREAKER_LOAD"} <= codes(s)
    ev.update(kind="ev_7", watts=7000, phases=1, rated_a=35)
    assert "BREAKER_LOAD" in codes(s)


def test_split_bus_and_individual_ev_protection_with_four_distinct_module_widths():
    s = demo_electrical_db_spec()
    s["rccbs"] = [dict(rcd_type="A", rcd_ma=30, poles=4, rated_a=63),
                  dict(rcd_type="B", rcd_ma=30, poles=4, rated_a=63)]
    for c in s["circuits"][:-1]:
        if c["zone"] in ("general", "splash_socket"):
            c["rccb"] = 0
    s["circuits"][-1].update(rccb=1, dc_detection_ma=0)
    r = audit_electrical_db(s)
    assert r["passed"] and {d["poles"] for d in r["devices"]} == {1, 2, 3, 4}
    assert r["metrics"]["used_ways"] == 36
    assert r["circuits"][-1]["rcd_type"] == "B"
    s["circuits"][0]["rccb"] = 1
    assert "EV_DEDICATED" in codes(s)
    s["rccbs"][0]["rated_a"] = 40
    assert "RCCB_BUS" in codes(s)
    s["circuits"][11]["rccb"] = 0
    assert "RESIDUAL_CURRENT" in codes(s)


@pytest.mark.parametrize("ways", ENCLOSURES)
def test_enclosure_poles_spare_and_rail_continuity(ways):
    s = demo_electrical_db_spec()
    s["enclosure_ways"] = ways
    r = audit_electrical_db(s)
    m = r["metrics"]
    assert m["used_ways"] == 40 and m["spare_ways"] == ways-40
    assert m["recommended_ways"] == 54
    assert ("SPARE_WAYS" in codes(s)) == (ways-40 < math.ceil(ways*.2))
    assert ("RAIL_FIT" in codes(s)) == (m["rail_end"] > ways)
    width = 12 if ways == 24 else 18
    last = 0
    for device in r["devices"]:
        assert (device["first"]-1)//width == (device["last"]-1)//width == device["rail"]-1
        assert device["last"]-device["first"]+1 == device["poles"]
        assert device["first"] > last
        last = device["last"]


def test_seventy_two_way_upgrade_and_overflow_instead_of_silent_truncation():
    s = demo_electrical_db_spec("tpn_100")
    s["circuits"] += deepcopy(s["circuits"][:6])
    r = audit_electrical_db(s)
    assert codes(s) == {"SPARE_WAYS"} and r["metrics"]["recommended_ways"] == 72
    s["enclosure_ways"] = 72
    assert audit_electrical_db(s)["passed"]
    s["circuits"] += deepcopy(s["circuits"][:4])
    r = audit_electrical_db(s)
    assert r["metrics"]["used_ways"] == 60 and r["metrics"]["recommended_ways"] is None
    assert "SPARE_WAYS" in codes(s)


@pytest.mark.parametrize("insulation,n,ratings,factor", [
    ("pvc", 1, [16.5, 23, 30, 38, 52, 69, 90], .94),
    ("pvc", 3, [15, 20, 27, 34, 46, 62, 80], .94),
    ("xlpe", 1, [22, 30, 40, 51, 69, 91, 119], .96),
    ("xlpe", 3, [19.5, 26, 35, 44, 60, 80, 105], .96),
])
@pytest.mark.parametrize("index", range(7))
def test_copper_ambient_and_grouping_for_each_supported_area(insulation, n, ratings, factor, index):
    s = demo_electrical_db_spec()
    c = s["circuits"][0]
    c.update(phases=n, area_mm2=AREAS[index], insulation=insulation, group_factor=.8, installation="trunking")
    r = audit_electrical_db(s)
    row = r["circuits"][0]
    assert row["temperature_factor"] == factor
    assert row["iz_a"] == pytest.approx(ratings[index]*factor*.8)
    assert row["modules"] == n+1
    assert derating_factor(insulation, 30) == 1
    assert derating_factor(insulation, 30.01) == factor
    assert derating_factor(insulation, 40) < factor


def test_breaker_capacity_uses_unrounded_corrected_ampacity():
    s = demo_electrical_db_spec("tpn_100")
    c = s["circuits"][-1]
    c.update(kind="ev_22", watts=22000, breaker_a=32, area_mm2=6, insulation="pvc")
    r = audit_electrical_db(s)
    row = r["circuits"][-1]
    assert row["iz_a"] == pytest.approx(31.96) and row["min_area_mm2"] == 10
    assert codes(s) == {"CABLE_CAPACITY"}
    c["insulation"] = "xlpe"
    assert not codes(s)
    c["breaker_a"] = 25
    assert codes(s) == {"BREAKER_LOAD"} and audit_electrical_db(s)["circuits"][-1]["min_area_mm2"] is None


@pytest.mark.parametrize("n,volts,multiplier", [(1, 230, 2), (3, 400, math.sqrt(3))])
def test_voltage_drop_pf_reactance_and_one_way_length(n, volts, multiplier):
    assert voltage_drop_pct(20, 25, 4, phases=n) == pytest.approx(multiplier*20*25*23.7/4000/volts*100)
    expected = multiplier*20*.025*(23.7*.8/4+.08*.6)/volts*100
    assert voltage_drop_pct(20, 25, 4, phases=n, power_factor=.8) == pytest.approx(expected)
    assert voltage_drop_pct(20, 50, 4, phases=n, power_factor=.8) == pytest.approx(2*expected)


@pytest.mark.parametrize("kind,threshold", [("lighting", 3), ("sockets", 5), ("power", 5), ("submain", 5)])
def test_feeder_consumes_voltage_budget_and_boundaries_are_inclusive(kind, threshold):
    s = isolated(kind, [20])
    c = s["circuits"][0]
    c["length_m"] = (threshold-.5)/voltage_drop_pct(20, 1, 10)
    assert not codes(s)
    c["length_m"] += .01
    assert codes(s) == {"VOLTAGE_DROP"}
    c["length_m"] *= 10
    assert audit_electrical_db(s)["circuits"][0]["min_area_mm2"] is None


def test_locks_are_preserved_and_a_balanced_permutation_is_recovered():
    s = demo_electrical_db_spec()
    for c in s["circuits"][:-1]:
        c["phase"] = 1
    unbalanced = audit_electrical_db(s)
    assert {"MAIN_DEMAND", "PHASE_IMBALANCE"} <= codes(s)
    assert all(c["phase"] == "L1" for c in unbalanced["circuits"][:-1])
    for c in s["circuits"][1:-1]:
        c["phase"] = 0
    s["circuits"][0]["phase"] = 3
    r = audit_electrical_db(s)
    assert r["circuits"][0]["phase"] == "L3" and r["metrics"]["imbalance_pct"] <= 12
    assert r["phase_currents_a"][-1] >= 16


@pytest.mark.parametrize("limit", [10, 12, 15])
def test_phase_spread_boundary_for_pinned_branches(limit):
    s = demo_electrical_db_spec()
    s.update(use="commercial", max_imbalance_pct=limit)
    template = s["circuits"][2]
    s["circuits"] = [dict(template, watts=230*load, phase=i+1)
                     for i, load in enumerate((10-limit/20, 10, 10+limit/20))]
    assert audit_electrical_db(s)["metrics"]["imbalance_pct"] == pytest.approx(limit)
    assert not codes(s)
    s["circuits"][0]["watts"] -= .01
    assert codes(s) == {"PHASE_IMBALANCE"}


def test_seeded_schedules_conserve_amperes_and_order():
    rng = random.Random(47)
    for _ in range(30):
        s = demo_electrical_db_spec("tpn_100")
        s["use"] = "commercial"
        for c in s["circuits"][:-1]:
            c.update(watts=rng.randint(1, 20)*115, power_factor=rng.uniform(.75, 1), phase=rng.choice([0, 0, 0, 2]))
        r = audit_electrical_db(s)
        assert r == audit_electrical_db(s)
        rows = r["circuits"]
        for i in (1, 2, 3):
            projected = sum(c["ib_a"] for c in rows if c["phase"] in (f"L{i}", "3P"))
            assert r["phase_currents_a"][i-1] == pytest.approx(projected)
        assert sum(r["phase_currents_a"]) == pytest.approx(sum(c["ib_a"]*c["phases"] for c in rows))
        assert all(c["phase"] == "L2" for c in rows if c["lock"] == 2)


def test_machine_readable_schedule_and_cli_preserve_holds(tmp_path, capsys):
    s = demo_electrical_db_spec()
    s["enclosure_ways"] = 36
    source = tmp_path / "db.json"
    source.write_text(json.dumps(s))
    paths = [tmp_path / "out" / name for name in ("audit.json", "db.csv", "db.svg")]
    report = compile_db_schedule(s, out_json=paths[0], out_csv=paths[1], out_svg=paths[2])
    assert json.loads(paths[0].read_text()) == report
    assert not report["passed"] and "CLASH" in paths[2].read_text()
    assert paths[1].read_bytes() == render_db_csv(s).encode()
    assert paths[2].read_text() == render_db_svg(s)+"\n"
    rows = list(csv.DictReader(io.StringIO(paths[1].read_text())))
    assert len(rows) == 15 and rows[-1]["Service"] == "ev_11" and rows[-1]["Phase"] == "3P"
    assert float(rows[0]["Iz_A"]) == pytest.approx(15.51)
    root = ElementTree.fromstring(paths[2].read_bytes())
    assert all(row["Circuit"] in " ".join(root.itertext()) for row in rows)
    with pytest.raises(ArchLuxGateError):
        lint_electrical_db(s)
    with pytest.raises(ValueError, match="distinct"):
        compile_db_schedule(s, out_json=paths[0], out_csv=paths[0])
    assert main(["db-panel", "--input", str(source), "--out-csv", str(paths[1]),
                 "--out-svg", str(paths[2]), "--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload.pop("checks_run") == [G47_ELECTRICAL_DB_SCHEDULE] and payload == report
    assert main(["electrical-db", "--input", str(source), "--out-csv", str(source)]) == 1
    assert "distinct" in capsys.readouterr().err and json.loads(source.read_text()) == s


@pytest.mark.parametrize("key,value", [
    ("breaker_a", True), ("power_factor", 0), ("phases", 2), ("phase", 4), ("rccb", 9), ("watts", math.inf),
    ("area_mm2", 12), ("insulation", "other"), ("installation", "other"), ("group_factor", 1.5),
    ("length_m", 0), ("kind", "=formula"), ("zone", "other"), ("rcd_ma", -1),
])
def test_bad_branch_measurements_fail_closed(key, value):
    s = demo_electrical_db_spec()
    s["circuits"][0][key] = value
    r = audit_electrical_db(s)
    assert r["status"] == "INVALID_SPEC"
    json.dumps(r, allow_nan=False)
    with pytest.raises(ValueError, match="complete"):
        render_db_csv(s)


@pytest.mark.parametrize("field,value", [
    ("enclosure_ways", 37), ("supply", "other"), ("ambient_c", 75), ("circuits", []),
    ("max_imbalance_pct", 20), ("max_imbalance_pct", True), ("upstream_drop_pct", -1),
])
def test_invalid_board_parameters(field, value):
    s = demo_electrical_db_spec()
    s[field] = value
    assert "INVALID_SPEC" in codes(s)


def test_only_type_b_can_omit_the_ev_dc_detector_reading():
    s = demo_electrical_db_spec()
    ev = s["circuits"][-1]
    del ev["dc_detection_ma"]
    assert codes(s) == {"EV_DC_PROTECTION"}
    ev["rcd_type"] = "B"
    assert not codes(s)
