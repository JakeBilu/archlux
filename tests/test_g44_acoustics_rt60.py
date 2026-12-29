"""G44 band arithmetic, constrained treatment areas and transmitted sound power."""

import json
import math
import random
from copy import deepcopy

import pytest

from archlux import audit_acoustics, composite_partition, demo_acoustics_spec, lint_acoustics_rt60_qa
from archlux.acoustics_rt60_qa import ABSORPTION, BANDS_HZ, TREATMENTS, speech_proxy
from archlux.cli import main
from archlux.lint_gate import ArchLuxGateError, G44_ACOUSTICS_RT60_QA


def codes(result):
    return {c["code"] for c in result["violations"]}


def uniform_room(alpha):
    s = demo_acoustics_spec()
    s.update(patches=[], sofa_m2=0, partition=None, absorption={"concrete": [alpha]*6})
    s["faces"] = dict.fromkeys(s["faces"], "concrete")
    return s


def bare_room():
    s = demo_acoustics_spec()
    s.update(patches=[], sofa_m2=0)
    s["faces"]["floor"] = "porcelain"
    return s


def treated(s, areas):
    revised = deepcopy(s)
    for key, amount in areas.items():
        revised["patches"].append(dict(face=s["treatment_faces"][key], material=key, area_m2=amount))
    return audit_acoustics(revised)


def test_demo_does_not_mutate_measurements_and_checks_every_band(tmp_path):
    s = demo_acoustics_spec()
    original = deepcopy(s)
    result = audit_acoustics(s)
    assert result["passed"] and result["gate"] == "G44" and not result["warnings"]
    assert s == original and result == audit_acoustics(s)
    assert [band["hz"] for band in result["bands"]] == [125, 250, 500, 1000, 2000, 4000]
    assert len([c for c in result["checks"] if c["code"] == "RT60_BAND"]) == 6
    m = result["metrics"]
    assert m["volume_m3"] == pytest.approx(74.52)
    assert m["boundary_m2"] == pytest.approx(109.68)
    assert m["rt60_max_s"] == pytest.approx(.6068240842)
    assert m["rt60_min_s"] >= .40 and m["treatment_m2"] == 0
    path = tmp_path / "acoustics.json"
    path.write_text(json.dumps(s))
    report = lint_acoustics_rt60_qa(path)
    assert report.checks_run == [G44_ACOUSTICS_RT60_QA] and report.summary == result


@pytest.mark.parametrize("alpha", [.01, .05, .15, .50, .999999])
def test_uniform_field_closed_form_and_target_inversion(alpha):
    s = uniform_room(alpha)
    for method in ("sabine", "eyring"):
        s["method"] = method
        r = audit_acoustics(s)
        area, numerator = 109.68, .161*74.52
        for band in r["bands"]:
            assert band["mean_alpha"] == pytest.approx(alpha)
            assert band["sabine_s"] == pytest.approx(numerator/(area*alpha))
            assert band["eyring_s"] == pytest.approx(numerator/(-area*math.log(1-alpha)))
            assert 0 < band["eyring_s"] < band["sabine_s"]
            for key, sec in (("min_absorption_m2", .65), ("max_absorption_m2", .40)):
                target = numerator/sec if method == "sabine" else area*(1-math.exp(-numerator/(area*sec)))
                assert band[key] == pytest.approx(target)
        assert r["metrics"]["flutter_count"] == (2 if alpha < .15 else 0)


@pytest.mark.parametrize("alpha", [0, 1e-320, 1])
def test_absorption_limits_produce_strict_json(alpha):
    result = audit_acoustics(uniform_room(alpha))
    assert "RT60_BAND" in codes(result)
    assert result["metrics"]["rt60_max_s"] == (0 if alpha == 1 else None)
    assert all(b["eyring_s"] == (0 if alpha == 1 else None) for b in result["bands"])
    json.dumps(result, allow_nan=False)


def test_finish_patch_replaces_area_but_sofa_adds_absorption_outside_logarithm():
    s = uniform_room(.10)
    s.update(sofa_m2=5, patches=[{"face": "floor", "material": "rug", "area_m2": 12}])
    result = audit_acoustics(s)
    for idx, band in enumerate(result["bands"]):
        energy = .1*(109.68-12)+12*ABSORPTION["rug"][idx]
        sofa = 5*ABSORPTION["upholstered_sofa"][idx]
        assert band["boundary_m2"] == pytest.approx(energy)
        assert band["furniture_m2"] == pytest.approx(sofa)
        assert band["sabine_s"] == pytest.approx(.161*74.52/(energy+sofa))
        assert band["eyring_s"] == pytest.approx(.161*74.52/(-109.68*math.log1p(-energy/109.68)+sofa))


@pytest.mark.parametrize("use,low,high", [
    ("bedroom", .4, .65), ("living", .4, .65), ("dining", .4, .65),
    ("office", .45, .60), ("boardroom", .45, .60), ("training", .45, .60),
    ("media", .25, .4), ("podcast", .25, .4),
])
def test_target_bounds_and_occupancy_specific_speech_check(use, low, high):
    for seconds in (low, high):
        alpha = 1-math.exp(-.161*74.52/(seconds*109.68))
        s = uniform_room(alpha)
        s["room"]["use"] = use
        s["background_dba"] = 80
        r = audit_acoustics(s)
        assert r["metrics"]["target_low_s"] == low and r["metrics"]["target_high_s"] == high
        assert "RT60_BAND" not in codes(r)
        assert ("SPEECH_PROXY" in codes(r)) == (use in ("office", "boardroom", "training"))


def test_speech_proxy_tracks_noise_and_decay_independently():
    assert speech_proxy([None]*6, 30) == 0
    for snr in (-5, 0, 10, 25):
        fast, slow = speech_proxy([.25]*6, snr), speech_proxy([1.8]*6, snr)
        assert 0 <= slow < fast <= 1
        assert speech_proxy([.25]*6, snr+5) > fast
    assert speech_proxy([12, 8, .5, .5, .5, .5], 15) == speech_proxy([.5]*6, 15)


def test_minimum_mix_replays_and_independent_flutter_remains_visible():
    s = bare_room()
    r = audit_acoustics(s)
    assert r["metrics"]["rt60_max_s"] > 3.4
    assert r["flutter_pairs"] == [["north", "south"], ["east", "west"]]
    assert all(v["required_m2"] is None for v in r["treatment"]["individual"].values())
    match = r["treatment"]["combined"]
    areas = match["areas_m2"]
    assert areas["pet_slats"] == pytest.approx(16.2)
    assert areas["rug"] == pytest.approx(19.6830983) and areas["velvet_drapery"] == 0
    assert match["total_m2"] == pytest.approx(sum(areas.values()))
    after = treated(s, areas)
    assert codes(after) == {"FLUTTER_PAIR"}
    assert after["flutter_pairs"] == [["east", "west"]]
    assert after["metrics"]["treatment_m2"] == 0
    for key in ("pet_slats", "rug"):
        assert "RT60_BAND" in codes(treated(s, {**areas, key: areas[key]-.01}))


@pytest.mark.parametrize("method,use,amount", [("sabine", "bedroom", .304374057), ("eyring", "boardroom", .372265604)])
def test_single_surface_exact_threshold(method, use, amount):
    s = demo_acoustics_spec()
    s["method"] = method
    s["room"]["use"] = use
    treatment = audit_acoustics(s)["treatment"]
    q = treatment["individual"]["pet_slats"]["required_m2"]
    assert q == pytest.approx(amount) and treatment["combined"]["total_m2"] == pytest.approx(q)
    assert treated(s, {"pet_slats": q})["passed"]
    assert "RT60_BAND" in codes(treated(s, {"pet_slats": q-.01}))


def test_all_three_treatments_can_be_prescribed_individually():
    s = uniform_room(.14)
    s["method"] = "sabine"
    s["absorption"].update({name: [.75]*6 for name in TREATMENTS})
    treatment = audit_acoustics(s)["treatment"]
    expected = (.161*74.52/.65-.14*109.68)/(.75-.14)
    for name in TREATMENTS:
        amount = treatment["individual"][name]["required_m2"]
        assert amount == pytest.approx(expected)
        assert "RT60_BAND" not in codes(treated(s, {name: amount}))
    assert treatment["combined"]["total_m2"] == pytest.approx(expected)


def test_shared_face_bound_and_infeasible_cases_are_not_fake_zeroes():
    s = uniform_room(.10)
    s["method"] = "sabine"
    s["absorption"].update(velvet_drapery=[.55]*6, pet_slats=[.55]*6, rug=[.10]*6)
    assert audit_acoustics(s)["treatment"]["combined"]["total_m2"] > 16.2
    s["treatment_faces"]["velvet_drapery"] = "north"
    for spec in (s, uniform_room(.9), {**uniform_room(.1), "sofa_m2": 500}):
        result = audit_acoustics(spec)
        assert result["treatment"]["combined"] is None and result["metrics"]["treatment_m2"] is None
        assert result["warnings"] and "RT60_BAND" in codes(result)


def test_seeded_treatment_replay_under_spectrum_and_geometry_changes():
    rng = random.Random(44)
    feasible = 0
    for _ in range(70):
        s = demo_acoustics_spec()
        s["room"].update(width_mm=rng.randrange(5100, 5900), height_mm=rng.randrange(2900, 3400))
        s["method"] = rng.choice(("sabine", "eyring"))
        s["sofa_m2"] = rng.uniform(1, 4)
        for row in s["patches"]:
            row["area_m2"] *= rng.random()
        if rng.random() < .25:
            s["treatment_faces"]["pet_slats"] = "west"
        r = audit_acoustics(s)
        assert "INVALID_SPEC" not in codes(r)
        mix = r["treatment"]["combined"]
        if mix is None:
            continue
        feasible += 1
        assert min(mix["areas_m2"].values()) >= 0
        revised = treated(s, mix["areas_m2"])
        assert not ({"INVALID_SPEC", "RT60_BAND"} & codes(revised))
        assert revised["metrics"]["treatment_m2"] == pytest.approx(0, abs=1e-7)
    assert feasible >= 10


def test_partition_power_under_a_fifteen_mm_gap_and_bypass(tmp_path, capsys):
    s = demo_acoustics_spec()
    p = s["partition"]
    sealed = composite_partition(p)
    assert sealed["composite_stc"] == pytest.approx(38.04034106)
    assert sealed["open_leak_mm2"] == 450
    p["door"]["drop_seal"] = False
    opened = composite_partition(p)
    expected = ((5.5-1.89)*10**(-4.5)+(1.89-.0135)*10**(-3.8)+.0135)/5.5
    assert opened["composite_stc"] == pytest.approx(-10*math.log10(expected))
    assert opened["composite_stc"] == pytest.approx(26, abs=.05)
    assert opened["undercut_leak_mm2"] == 13500
    p["flanking_mm2"] = 4000
    assert composite_partition(p)["composite_stc"] < opened["composite_stc"]
    assert codes(audit_acoustics(s)) == {"PARTITION_PRIVACY"}
    with pytest.raises(ArchLuxGateError):
        lint_acoustics_rt60_qa(s)
    path = tmp_path / "partition.json"
    path.write_text(json.dumps(s))
    assert main(["acoustics-qa", "--input", str(path), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["metrics"]["open_leak_mm2"] == 17500


def test_glass_wall_ratings_and_sealed_doors_with_measured_overrides():
    p = demo_acoustics_spec()["partition"]
    p.update(wall="brick", wall_stc=48)
    p["door"].update(door_stc=48, residual_mm=0)
    assert composite_partition(p)["composite_stc"] == pytest.approx(48)
    p["door"] = None
    del p["wall_stc"]
    for wall, rating in (("brick", 50), ("drywall", 45), ("glass_10mm", 33), ("acoustic_pvb_12_76", 38)):
        p["wall"] = wall
        assert composite_partition(p)["composite_stc"] == pytest.approx(rating)
    p["flanking_mm2"] = p["width_mm"]*p["height_mm"]
    assert composite_partition(p)["composite_stc"] == 0


@pytest.mark.parametrize("key,value", [
    ("method", "other"), ("faces", {}), ("absorption", {"rug": [0]*5}),
    ("absorption", {"concrete": [1.01]*6}), ("absorption", {"concrete": [math.nan]*6}),
    ("absorption", {"unknown": [.2]*6}), ("sofa_m2", -1), ("background_dba", True),
    ("patches", [{"face": "west", "material": "rug", "area_m2": 16}]),
    ("treatment_faces", {"velvet_drapery": "ceiling", "pet_slats": "west", "rug": "floor"}),
    ("treatment_faces", {"velvet_drapery": "north", "pet_slats": "west", "rug": "east"}),
])
def test_invalid_acoustic_spec_returns_a_serializable_hold(key, value):
    s = demo_acoustics_spec()
    s[key] = value
    r = audit_acoustics(s)
    assert r["status"] == "INVALID_SPEC" and not r["passed"]
    json.dumps(r, allow_nan=False)


@pytest.mark.parametrize("field,value", [("width_mm", 2300), ("height_mm", 2600), ("undercut_mm", 2100),
                                         ("residual_mm", 16), ("door_stc", -1), ("drop_seal", 1)])
def test_door_opening_validation(field, value):
    s = demo_acoustics_spec()
    s["partition"]["door"][field] = value
    assert "INVALID_SPEC" in codes(audit_acoustics(s))
    s = demo_acoustics_spec()
    s["partition"]["flanking_mm2"] = 4_000_000
    assert "INVALID_SPEC" in codes(audit_acoustics(s))


def test_material_spectra_are_six_independent_legal_coefficients():
    assert len(ABSORPTION) == 10 and len(BANDS_HZ) == 6
    assert all(len(row) == 6 and 0 <= min(row) < max(row) <= 1 for row in ABSORPTION.values())
