"""G34 hardware fit, worktop and pre-cut service checks, in real millimetres."""

from __future__ import annotations

import json
import math
import random
from copy import deepcopy
from pathlib import Path

import pytest

from archlux import audit_kitchen_joinery, cli, demo_kitchen_spec, lint_kitchen_joinery_qa
from archlux.kitchen_joinery_qa import HOLD_TEMPLATE_REQUIRED
from archlux.lint_gate import ArchLuxGateError, G34_KITCHEN_JOINERY_QA

ROOT = Path(__file__).resolve().parents[1]


def failures(spec):
    return {v["code"] for v in audit_kitchen_joinery(spec)["violations"]}


def test_example_is_synthetic_deterministic_and_passes_g34():
    path = ROOT / "docs/examples/kitchen.json"
    spec = json.loads(path.read_text())
    assert spec == demo_kitchen_spec()
    original = deepcopy(spec)
    gate = lint_kitchen_joinery_qa(path)
    assert gate.passed and gate.checks_run == [G34_KITCHEN_JOINERY_QA]
    audit = audit_kitchen_joinery(spec)
    assert audit == gate.summary and audit["status"] == "PASS" and spec == original
    m = audit["metrics"]
    assert (m["rack_clear_depth_mm"], m["runner_side_mm"], m["prep_mm"]) == (265, 13, 890)
    assert (m["finger_clearance_mm"], m["chassis_clearance_mm"], m["elbow_clearance_mm"]) == (28, 35, 11)
    assert m["socket_clearances_mm"] == [337]
    assert audit["violation_count"] == 0 and len(audit["checks"]) >= 25


@pytest.mark.parametrize("group,field,value,code", [
    ("rack", "bay_mm", 850, "RACK_MODULE"),
    ("rack", "module_mm", 900, "RACK_MODULE"),
    ("rack", "hinge_mm", 25.001, "RACK_DEPTH"),
    ("basket", "bay_mm", 175, "BASKET_MODULE"),
    ("basket", "module_mm", 250, "BASKET_MODULE"),
    ("basket", "runner_side_mm", 13.51, "RUNNER_CLEARANCE"),
    ("basket", "basket_width_mm", 135, "RUNNER_CLEARANCE"),
    ("basket", "center_x_mm", 1600, "BASKET_ADJACENCY"),
    ("basket", "center_x_mm", 1760, "BASKET_ADJACENCY"),
    ("basket", "center_x_mm", 1100, "BASKET_SINK"),
    ("stone", "thickness_mm", 16, "STONE_THICKNESS"),
    ("stone", "apron_mm", 45, "EDGE_PROFILE"),
    ("base", "rail_depth_mm", 65.1, "HOB_RAIL"),
    ("base", "rail_thickness_mm", 22, "FINGER_GRIP"),
    ("base", "drawer_below_rail_mm", 44.99, "HOB_DRAWER"),
    ("hob", "chassis_drop_mm", 90, "HOB_PROJECTION"),
    ("hob", "elbow_drop_mm", 30.1, "GAS_ELBOW"),
    ("hob", "louver_cm2", 99.99, "GAS_LOUVER"),
    ("sink", "rim_mm", 9.9, "SINK_RIM"),
    ("sink", "mount", None, "SINK_MOUNT"),
    ("sink", "cutout_width_mm", 708, "SINK_RIM"),
    ("sink", "center_y_mm", 279.999, "SINK_FRONT_WEB"),
    ("sink", "center_y_mm", 350.001, "SINK_REAR_WEB"),
    ("hob", "center_y_mm", 274.99, "HOB_FRONT_WEB"),
    ("hob", "center_y_mm", 355.01, "HOB_REAR_WEB"),
    ("base", "carcass_depth_mm", 600, "SERVICE_CAVITY"),
    ("base", "end_panel_depth_mm", 565, "END_PANEL"),
    ("base", "notch_depth_mm", 11.9, "SKIRTING_DEPTH"),
    ("base", "notch_height_mm", 89.99, "SKIRTING_HEIGHT"),
])
def test_clashes_are_targeted(group, field, value, code):
    spec = demo_kitchen_spec()
    spec[group][field] = value
    audit = audit_kitchen_joinery(spec)
    assert code in failures(spec)
    assert not audit["passed"] and audit["status"] == "CLASH"
    gate = lint_kitchen_joinery_qa(spec, strict=False)
    assert not gate.passed and any(v.target.startswith(code + ":") for v in gate.violations)
    with pytest.raises(ArchLuxGateError, match="G34"):
        lint_kitchen_joinery_qa(spec)


def test_modules_are_exterior_sizes_and_can_be_omitted_explicitly():
    spec = demo_kitchen_spec()
    for rack in (600, 700, 800, 900):
        for basket in (150, 200, 250, 300):
            spec["rack"].update(module_mm=rack, bay_mm=rack, hinge_mm=25)
            spec["basket"].update(module_mm=basket, bay_mm=basket, basket_width_mm=basket - 62,
                                  center_x_mm=1850 - basket / 2)
            assert not failures(spec)
    spec.update(basket=None, rack=None)
    assert audit_kitchen_joinery(spec)["passed"]


def test_mitre_bevel_drawer_and_elbow_datum():
    spec = demo_kitchen_spec()
    spec["stone"].update(edge="mitred", apron_mm=45)
    assert failures(spec) == {"FINGER_GRIP"}
    spec["base"].update(grip="bevel_45", front_top_mm=63, drawer_below_rail_mm=69)
    assert not failures(spec)
    spec["base"]["drawer_below_rail_mm"] = 68.99
    assert failures(spec) == {"GAS_ELBOW"}
    spec["hob"].update(type="induction", louver_cm2=0)
    assert not failures(spec)
    spec["base"]["drawer_below_rail_mm"] = 20
    assert failures(spec) == {"HOB_DRAWER"}
    spec["base"].update(front_top_mm=90, drawer_below_rail_mm=75)
    for t in (12, 15, 20):
        for apron in (39.9, 40, 45, 50, 50.1):
            spec["stone"].update(apron_mm=apron, thickness_mm=t)
            assert ("EDGE_PROFILE" in failures(spec)) == (not 40 <= apron <= 50)


@pytest.mark.parametrize("template", [
    None, "700–840 × 400–480 mm", {"locked": False},
    {"model": "Demo", "width_mm": 710, "depth_mm": 420, "locked": True},
    {"model": "", "width_mm": 710, "depth_mm": 420, "radius_mm": 10, "locked": True},
    {"model": "Demo", "width_mm": "700–840", "depth_mm": 420, "radius_mm": 10, "locked": True},
    {"model": "Demo", "width_mm": [700, 840], "depth_mm": 420, "radius_mm": 10, "locked": True},
    {"model": "Demo", "width_mm": 710, "depth_mm": 420, "radius_mm": 250, "locked": True},
    {"model": "Demo", "width_mm": 710, "depth_mm": 420, "radius_mm": 0, "locked": True},
    {"model": "Demo", "width_mm": 710, "depth_mm": 420, "radius_mm": 8, "locked": 1},
])
def test_hold_unlocked_or_range_templates_and_still_find_other_faults(template):
    spec = demo_kitchen_spec()
    spec["hob"]["template"] = template
    spec["rack"]["bay_mm"] = 850
    audit = audit_kitchen_joinery(spec)
    assert not audit["passed"] and audit["status"] == HOLD_TEMPLATE_REQUIRED
    assert failures(spec) == {HOLD_TEMPLATE_REQUIRED, "RACK_MODULE"}
    assert "hob_front_web_mm" not in audit["metrics"]  # never interpolate a range


def test_hob_envelope_and_sink_mount_web_include_flush_rebate():
    spec = demo_kitchen_spec()
    spec["hob"]["template"]["width_mm"] = spec["hob"]["width_mm"]
    assert failures(spec) == {"HOB_TEMPLATE_FIT"}
    spec = demo_kitchen_spec()
    del spec["sink"]["mount"]
    assert "SINK_MOUNT" in failures(spec)
    spec["sink"].update(mount="topmount", center_y_mm=285, cutout_depth_mm=460, cutout_width_mm=710)
    assert not failures(spec)
    spec["sink"]["mount"] = "flushmount"
    assert failures(spec) == {"SINK_FRONT_WEB"}
    assert audit_kitchen_joinery(spec)["metrics"]["sink_front_web_mm"] == 40
    spec["sink"]["center_y_mm"] = 300
    assert not failures(spec)
    spec["sink"]["cutout_depth_mm"] = 472
    assert failures(spec) == {"SINK_RIM"}


def test_nearest_socket_edge_on_either_side_and_rear_service_rules():
    spec = demo_kitchen_spec()
    for side in (-1, 1):
        # Translate the run so that both candidate plate locations are positive.
        spec["sink"]["center_x_mm"] = 1650
        spec["hob"]["center_x_mm"] = 3300
        spec["basket"]["center_x_mm"] = 2750
        for gap in (299.99, 300, 300.01):
            spec["sockets"] = [{"center_x_mm": 1650 + side * (370 + 43 + gap), "width_mm": 86}]
            assert ("WET_SOCKET" in failures(spec)) == (gap < 300)
    spec["sockets"].append({"center_x_mm": 3300, "width_mm": 86})
    assert "SOCKET_OVER_HOB" in failures(spec)
    spec["sockets"] = []
    del spec["base"]["service_mm"]
    spec["base"].update(retained_skirting=False, notch_height_mm=0)
    assert audit_kitchen_joinery(spec)["metrics"]["required_carcass_depth_mm"] == 565
    for led in (0, 39.9, 40, 80, 80.1, 180):
        spec["led_from_wall_mm"] = led
        assert ("LED_OFFSET" in failures(spec)) == (not 40 <= led <= 80)


def test_seeded_prep_and_under_counter_projection_properties():
    rng = random.Random(34)
    spec = demo_kitchen_spec()
    for _ in range(120):
        target = rng.randint(600, 900)
        actual = target + rng.choice((-0.1, 0, 0.1))
        spec["prep_min_mm"] = target
        spec["hob"]["center_x_mm"] = 650 + 370 + actual + 390
        spec["basket"]["center_x_mm"] = spec["hob"]["center_x_mm"] - 550
        t, rail, drawer, drop, elbow = (rng.choice((12, 15, 20)), rng.randint(10, 26),
                                        rng.randint(16, 105), rng.randint(55, 85), rng.randint(10, 36))
        spec["stone"]["thickness_mm"] = t
        spec["base"].update(rail_thickness_mm=rail, drawer_below_rail_mm=drawer)
        spec["hob"].update(chassis_drop_mm=drop, elbow_drop_mm=elbow)
        codes = failures(spec)
        assert ("PREP_ZONE" in codes) == (actual < target)
        assert ("HOB_DRAWER" in codes) == (t + rail + drawer - drop < 5)
        assert ("GAS_ELBOW" in codes) == (t + rail + drawer - drop - elbow < 5)


@pytest.mark.parametrize("value", [math.nan, math.inf, -1, True, "12", None])
def test_malformed_measurements_fail_closed_without_invalid_json(value):
    spec = demo_kitchen_spec()
    spec["stone"]["thickness_mm"] = value
    assert "INVALID_SPEC" in failures(spec)
    json.dumps(audit_kitchen_joinery(spec), allow_nan=False)
    assert not audit_kitchen_joinery({})["passed"]


def test_cli_returns_hold_saves_findings_and_protects_the_spec(tmp_path, capsys):
    assert cli.main(["kitchen-qa", "--demo", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["gate"] == "G34"
    spec = demo_kitchen_spec()
    spec["hob"]["template"] = "700–840 × 400–480 mm"
    source, out = tmp_path / "input.json", tmp_path / "out.json"
    source.write_text(json.dumps(spec))
    args = ["kitchen-qa", "--input", str(source), "--out-json"]
    assert cli.main([*args, str(out), "--json"]) == 1
    audit = json.loads(capsys.readouterr().out)
    assert audit == json.loads(out.read_text())
    assert audit["status"] == HOLD_TEMPLATE_REQUIRED and audit["checks_run"] == [G34_KITCHEN_JOINERY_QA]
    assert cli.main([*args, str(source)]) == 1
    assert json.loads(source.read_text()) == spec
    capsys.readouterr()
    for invalid in ("{", "null", '"input.json"'):
        source.write_text(invalid)
        assert cli.main([*args, str(out), "--json"]) == 1
        assert not json.loads(capsys.readouterr().err)["passed"]


def test_offline_kitchen_lab_matches_cli_across_control_combinations():
    import re
    import shutil
    import subprocess

    html = (ROOT / "docs/kitchen_qa_lab.html").read_text()
    assert not re.search(r'https?://|<script[^>]+src=|@import|\bfetch\(|<link\b', html, re.I)
    assert all(f'id="{key}"' in html for key in (
        "elevation", "plan", "section", "rackBay", "basketModule", "edge", "mount", "locked", "export"))
    demo = json.loads(html.split('type="application/json">')[1].split("</script>")[0])
    assert demo == demo_kitchen_spec()
    if not shutil.which("node"):
        pytest.skip("Install Node.js to compare both G34 implementations")
    engine, ui = re.findall(r'<script(?: id="rules")?>(.*?)</script>', html, re.S)
    subprocess.run(["node", "--check", "-"], input=ui, text=True, check=True, timeout=10)
    rng = random.Random(34)
    default = dict(rackBay=800, rackModule=800, basketBay=200, basketModule=200, hinge=20, runner=13,
                   edge=0, stone=12, rail=18, front=58, drawer=75, grip="g_profile", locked=True,
                   chassis=70, prep=890, louver=120, fuel="lpg", mount="undermount", sinkY=315,
                   wet=337, led=65, cavity=True, panel=True, notch=True)
    states = [default]
    for _ in range(120):
        states.append(dict(rackBay=rng.choice((600, 700, 800, 850, 900)), rackModule=rng.choice((0, 600, 800)),
                           basketBay=rng.choice((150, 175, 200, 250, 300)), basketModule=rng.choice((0, 150, 300)),
                           hinge=rng.randint(0, 50), runner=rng.randint(16, 36)/2, edge=rng.choice((0, 40, 45, 50)),
                           stone=rng.choice((12, 15, 20)), rail=rng.randint(8, 36), front=rng.randint(35, 100),
                           drawer=rng.randint(15, 120), grip=rng.choice(("g_profile", "bevel_45")),
                           locked=rng.choice((True, False)), chassis=rng.randint(55, 85), prep=rng.randint(450, 1100),
                           louver=rng.randint(0, 200), fuel=rng.choice(("lpg", "induction")),
                           mount=rng.choice(("undermount", "topmount", "flushmount")), sinkY=rng.randint(255, 375),
                           wet=rng.randint(0, 600), led=rng.randint(10, 160),
                           cavity=rng.choice((True, False)), panel=rng.choice((True, False)), notch=rng.choice((True, False))))
    run = engine + """
const [base,states]=__INPUT__;
for(const v of states) {
  const sample=measurements(base,v);
  const {metrics,status,checks}=checkKitchen(sample);
  console.log(JSON.stringify({sample,metrics,status,checks:checks.map(c=>[c.code,c.pass])}));
}
""".replace("__INPUT__", json.dumps([demo, states]))
    lines = subprocess.run(["node", "-"], input=run, capture_output=True, text=True, check=True, timeout=15).stdout.splitlines()
    assert len(lines) == len(states) and json.loads(lines[0])["sample"] == demo
    for row in lines:
        js = json.loads(row)
        audit = audit_kitchen_joinery(js["sample"])
        assert js["metrics"] == audit["metrics"]
        assert js["status"] == audit["status"]
        assert js["checks"] == [[check["code"], check["passed"]] for check in audit["checks"]]
