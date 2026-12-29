"""Independent stair endpoints, guard build-ups and mullion load checks."""

import json
import math
import random
from copy import deepcopy

import pytest

from archlux import audit_facade_stair, demo_facade_stair_spec, lint_facade_stair_ubbl_qa, mullion_deflection
from archlux.lint_gate import ArchLuxGateError, G40_FACADE_STAIR_UBBL_QA


def codes(result):
    return {v["code"] for v in result["violations"]}


def test_stair_demo_units_and_controlling_beam():
    s = demo_facade_stair_spec()
    before = deepcopy(s)
    r = audit_facade_stair(s)
    assert r == audit_facade_stair(s) and s == before
    assert r["passed"] and r["gate"] == "G40" and not r["warnings"] and all(r["model_review"].values())
    assert lint_facade_stair_ubbl_qa(s).checks_run == [G40_FACADE_STAIR_UBBL_QA]
    assert r["nosings_mm"][0][0] == [0, 170] and r["nosings_mm"][0][-1] == [3080, 2040]
    assert r["landings"][0]["end_mm"] == [4880, 2040]
    assert r["metrics"]["headroom_mm"] == 3300 - 170*(1+1540/280)
    assert r["metrics"]["headroom_x_mm"] == 1540
    assert r["metrics"]["water_head_mm"] == 35


def test_narrow_beam_between_nosings_and_comfort_margin():
    s = demo_facade_stair_spec()
    s["stair"]["soffits"] = [dict(kind="beam", start_mm=1390., end_mm=1390.25, z_start_mm=3000, z_end_mm=3000)]
    r = audit_facade_stair(s)
    assert codes(r) == {"HEADROOM"}
    assert r["metrics"]["headroom_mm"] == pytest.approx(3000-170-1390.25*170/280)
    top = 2000+170+1390.25*170/280
    s["stair"]["soffits"][0].update(z_start_mm=top, z_end_mm=top)
    r = audit_facade_stair(s)
    assert r["passed"] and r["warnings"] and r["metrics"]["comfort_margin_mm"] == pytest.approx(-150)
    s["stair"]["soffits"][0].update(z_start_mm=top+150, z_end_mm=top+150)
    assert not audit_facade_stair(s)["warnings"]


def test_developed_second_flight_and_landing():
    s = demo_facade_stair_spec()
    s["stair"]["ceiling_mm"] = 6500
    s["stair"]["flights"].append(deepcopy(s["stair"]["flights"][0]))
    s["stair"]["soffits"] = [dict(kind="slab", start_mm=3920, end_mm=4880, z_start_mm=4600, z_end_mm=4160)]
    r = audit_facade_stair(s)
    assert codes(r) == {"HEADROOM"}
    assert r["nosings_mm"][1][0] == [4880, 2210]
    assert r["metrics"]["headroom_mm"] == 1950
    assert r["metrics"]["total_rise_mm"] == 4080
    s["stair"]["flights"][0]["landing_mm"] = 0
    assert audit_facade_stair(s)["status"] == "INVALID_SPEC"


def test_uniformity_across_flight_and_model_comparison_are_separate():
    s = demo_facade_stair_spec()
    a = s["stair"]
    f = a["flights"][0]
    f.update(risers_mm=[177, 178, 179]+[180]*13, goings_mm=[255, 256, 257]+[258]*12)
    a.update(ceiling_mm=5500, handrail_mm=1000, soffits=[])
    r = audit_facade_stair(s)
    assert r["passed"] and r["warnings"]
    assert not r["model_review"]["going_275"] and not r["model_review"]["nosing_rail_825_900"]
    f["risers_mm"][0] = 176
    f["goings_mm"][-1] = 259
    assert codes(audit_facade_stair(s)) == {"RISE_SPREAD", "GOING_SPREAD"}
    f["goings_mm"].append(258)
    f["risers_mm"].append(180)
    assert "FLIGHT_RISERS" in codes(audit_facade_stair(s))


@pytest.mark.parametrize("r,g,code", [(180, 340, None), (145, 260, None), (181, 285, "RISER"),
                                        (160, 254, "GOING"), (145, 259, "STRIDE"), (180, 341, "STRIDE")])
def test_project_stair_limits(r, g, code):
    s = demo_facade_stair_spec()
    s["stair"].update(soffits=[], flights=[dict(risers_mm=[r]*10, goings_mm=[g]*9, landing_mm=1800)])
    assert codes(audit_facade_stair(s)) == ({code} if code else set())


def test_sloping_soffit_against_seeded_dense_rays():
    rng = random.Random(40)
    for _ in range(75):
        s = demo_facade_stair_spec()
        a, b = sorted(rng.sample(range(3081), 2))
        high, low = rng.randint(2600, 4800), rng.randint(2600, 4800)
        s["stair"]["soffits"] = [dict(kind="beam", start_mm=a, end_mm=b, z_start_mm=high, z_end_mm=low)]
        worst = min(high+(low-high)*i/500-170*(1+(a+(b-a)*i/500)/280) for i in range(501))
        r = audit_facade_stair(s)
        assert r["headroom"][1]["clear_mm"] == pytest.approx(worst)
        assert r["metrics"]["headroom_mm"] == pytest.approx(min(4650-2040, worst))


@pytest.mark.parametrize("layer", ["PVB", "SGP"])
@pytest.mark.parametrize("thickness", [10.76, 12.76, 13.52, 17.52])
def test_guard_laminate_examples(layer, thickness):
    s = demo_facade_stair_spec()
    b = s["barrier"]
    b.update(location="void", fall_mm=600, height_mm=1000, gaps_mm=[100], interlayer=layer, thickness_mm=thickness)
    assert audit_facade_stair(s)["passed"]
    b["glass"] = "monolithic_toughened"
    assert codes(audit_facade_stair(s)) == {"LAMINATED_GUARD"}
    b.update(fall_mm=599, interlayer="none")
    assert audit_facade_stair(s)["passed"]


@pytest.mark.parametrize("group,key,value,code", [
    ("stair", "handrail_mm", 899, "HANDRAIL"), ("stair", "handrail_mm", 1001, "HANDRAIL"),
    ("barrier", "height_mm", 1099, "BARRIER_HEIGHT"), ("barrier", "gaps_mm", [40, 100.1], "SPHERE_GAP"),
    ("barrier", "interlayer", "none", "LAMINATED_GUARD"), ("barrier", "glass", "annealed_laminated", "LAMINATED_GUARD"),
    ("door", "profile", "ultra-slim interior partition", "EXTERIOR_PROFILE"),
    ("door", "pressure_kpa", .749, "WIND_PRESSURE"), ("door", "pressure_kpa", 1.201, "WIND_PRESSURE"),
    ("door", "ix_mm4", 600000, "MULLION_DEFLECTION"),
    ("door", "weather_sealed", False, "WEATHER_SEAL"), ("door", "rebated_sill", False, "WEATHER_SEAL"),
    ("door", "weep_open", False, "SILL_DRAIN"), ("door", "water_bar_mm", 34.9, "WATER_BAR_HEAD"),
])
def test_detail_clash(group, key, value, code):
    s = demo_facade_stair_spec()
    s[group][key] = value
    assert codes(audit_facade_stair(s)) == {code}
    with pytest.raises(ArchLuxGateError):
        lint_facade_stair_ubbl_qa(s)


def test_uniform_line_load_units_span_fourth_power_and_stiffness():
    r = mullion_deflection(2400, 1100, 1.2, 1.1e6)
    assert r["line_load_n_per_mm"] == pytest.approx(1.32)
    assert r["deflection_mm"] == pytest.approx(5*1.32*2400**4/(384*69000*1.1e6))
    assert r["allowable_mm"] == 10
    assert mullion_deflection(4800, 1100, 1.2, 2.2e6)["deflection_mm"] == pytest.approx(8*r["deflection_mm"])
    s = demo_facade_stair_spec()
    s["door"]["ix_mm4"] = audit_facade_stair(s)["metrics"]["required_ix_mm4"]
    assert audit_facade_stair(s)["passed"]
    s["door"]["ix_mm4"] *= .9
    assert codes(audit_facade_stair(s)) == {"MULLION_DEFLECTION"}
    s["door"]["laminated"] = False
    assert audit_facade_stair(s)["passed"]
    s["door"].update(exposed=False, profile="interior_partition", pressure_kpa=0, weep_open=False)
    assert audit_facade_stair(s)["passed"]


@pytest.mark.parametrize("group,key,value", [
    ("stair", "flights", []), ("stair", "soffits", [{"kind": "beam", "start_mm": 3, "end_mm": 2}]),
    ("barrier", "gaps_mm", []), ("door", "ix_mm4", 0), ("door", "pressure_kpa", math.nan),
    ("door", "laminated", 1), ("door", "weather_sealed", "yes"),
])
def test_invalid_measurements_fail_closed(group, key, value):
    s = demo_facade_stair_spec()
    s[group][key] = value
    r = audit_facade_stair(s)
    assert r["status"] == "INVALID_SPEC"
    json.dumps(r, allow_nan=False)
