"""Synthetic manifest checks without Blender or GPU access."""

import copy
import json

import pytest

from archlux import cli
from archlux.lint_gate import ArchLuxGateError, lint_shapekey_guard


@pytest.fixture
def obj():
    return {
        "name": "Window",
        "shape_keys": [{"name": "Basis"}, {"name": "Width", "value": 0.7}],
        "modifiers": [{"name": "Bevel", "show_viewport": True, "show_render": True}],
        "expected_dimensions": [1.8, 0.1, 1.2],
        "exported_dimensions": [1.8, 0.1, 1.2],
    }


@pytest.mark.parametrize("mode", ["evaluated", "preserved", "inactive", "basis_only", "static"])
def test_safe_exports_are_non_destructive(obj, mode):
    if mode == "evaluated":
        obj["evaluated_mesh"] = True
    elif mode == "preserved":
        obj["shape_keys"][1]["export_value"] = 0.7
    elif mode == "inactive":
        obj["shape_keys"][1]["value"] = 0
    elif mode == "basis_only":
        obj["shape_keys"].pop()
    else:
        obj["shape_keys"] = []
    before = copy.deepcopy(obj)
    assert lint_shapekey_guard({"objects": [obj]}).passed
    assert obj == before


@pytest.mark.parametrize("change", [
    {}, {"value": -0.25}, {"mute": True, "export_value": 0.7}, {"export_value": 0},
    {"value": 0, "expected_value": 0.7}, {"value": float("nan")},
])
def test_shape_weight_lost_or_unverified(obj, change):
    obj["shape_keys"][1].update(change)
    with pytest.raises(ArchLuxGateError) as error:
        lint_shapekey_guard({"objects": [obj]})
    assert error.value.report.violations[0].code.startswith("G20")


def test_evaluated_mesh_does_not_excuse_wrong_dimensions(obj):
    obj.update(evaluated_mesh=True, exported_dimensions=[1.0, 0.1, 1.2])
    report = lint_shapekey_guard({"objects": [obj]}, strict=False)
    assert "dimensions" in report.violations[0].message


@pytest.mark.parametrize("viewport,render", [(True, False), (False, True), (False, False)])
def test_modifier_parity_and_cli(obj, tmp_path, capsys, viewport, render):
    obj["evaluated_mesh"] = True
    obj["modifiers"][0].update(show_viewport=viewport, show_render=render)
    path = tmp_path / "export.json"
    path.write_text(json.dumps({"objects": [{"name": "Wall", "shape_keys": [], "modifiers": []}, obj]}))
    assert cli.main(["lint-shapekey-guard", str(path)]) == int(viewport != render)
    report = json.loads(capsys.readouterr().out)
    assert report["summary"]["objects"] == 2
    if viewport != render:
        assert report["violations"][0]["target"] == "Window/Bevel"


@pytest.mark.parametrize("manifest", [{}, {"objects": []}, {"objects": [{"name": "Window"}]},
                                     {"objects": [{"name": "Wall", "shape_keys": {}, "modifiers": []}]},
                                     {"objects": [{"name": "Wall", "shape_keys": [], "modifiers": [{}]}]}])
def test_incomplete_manifest_fails(manifest):
    assert not lint_shapekey_guard(manifest, strict=False).passed
