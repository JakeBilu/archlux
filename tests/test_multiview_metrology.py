"""Independent pinhole and sRGB references for metric reconstruction."""

import json
import math

import numpy as np
import pytest
from PIL import Image

from archlux.cli import main
from archlux.multiview_metrology import (
    MultiViewPlanarSolver,
    ProvenanceTier,
    calibrate_surface_albedo,
)


def room(centers=None, yaw_deg=(0, 0, 0)):
    rng = np.random.default_rng(72)
    centers = centers or [(250, -3500, 1450), (1800, -3100, 1620), (3350, -3500, 1380)]
    cameras = [
        {"id": str(i), "image_size": [6000, 4000], "focal_px": 2950, "fixed_intrinsics": True, "k1": -0.025}
        for i in range(3)
    ]
    planes = {
        "floor": {"type": "ground"},
        "left": {"type": "vertical", "from": [0, 0], "to": [0, 4800], "fixed": True},
        "right": {"type": "vertical", "from": [3608, 0], "to": [3590, 4800]},
        "front": {"type": "vertical", "from": [0, 0], "to": [3600, 0], "fixed": True},
        "back": {"type": "vertical", "from": [0, 4790], "to": [3600, 4810]},
        "beam": {"type": "level", "z_mm": 2690},
        "gable": {"type": "sloped", "seed_points": [[0, 0, 2710], [1800, 0, 3600], [0, 4800, 2710]]},
    }
    points = []

    def add(name, xyz, *surfaces, views=(0, 1, 2)):
        observations = {}
        for i in views:
            dx, dy, dz = np.subtract(xyz, centers[i])
            angle = math.radians(yaw_deg[i])
            c, s = math.cos(angle), math.sin(angle)
            depth = c * dy - s * dx
            uv = np.array([(c * dx + s * dy) / depth, -dz / depth])
            pixel = [3000, 2000] + 2950 * (1 - 0.025 * (uv @ uv)) * uv
            observations[str(i)] = (pixel + rng.uniform(-1, 1, 2)).tolist()
        points.append({"id": name, "on_surfaces": list(surfaces), "observations": observations})

    for x, side in ((0, "left"), (3600, "right")):
        for y, wall in ((0, "front"), (4800, "back")):
            add(side + wall, (x, y, 0), side, wall, "floor")
            add(side + wall + "top", (x, y, 2700), side, wall, "beam")
    for x, end in ((1200, "a"), (2400, "b")):
        add(end, (x, 4800, 900), "back")
        add(end + "top", (x, 4800, 1950), "back")
    add("base", (1200, 4800, 0), "floor", "back")
    add("ledge", (1050, 2200, 1750))
    add("single", (2950, 4800, 1800), "back", views=(1,))
    add("ridge1", (1800, 0, 3600), "gable", "front")
    add("ridge2", (1800, 4800, 3600), "gable", "back")
    add("eave", (0, 4800, 2700), "gable", "left", "back")
    return {
        "mode": "multiview_planar_ba",
        "cameras": cameras,
        "surfaces": planes,
        "points": points,
        "scale_anchors": [
            {"p1": "leftfront", "p2": "rightfront", "distance_mm": 3600, "sigma_mm": 2, "source": "laser"}
        ],
        "queries": [
            {"id": "width", "p1": "a", "p2": "b", "axis": "horizontal"},
            {"id": "sill", "p1": "a", "p2": "base", "axis": "vertical"},
            {"id": "height", "p1": "a", "p2": "atop", "axis": "vertical"},
            {"id": "survey", "p1": "rightfront", "p2": "leftfront", "axis": "3d"},
            {"id": "one", "p1": "single", "p2": "a"},
            {"id": "free", "p1": "ledge", "p2": "rightfront"},
        ],
    }


def test_room():
    result = MultiViewPlanarSolver(room()).solve()
    assert result["converged"] and result["rmse_px"] < 2
    width, sill, height, survey, single, free = result["queries"]
    for q, expected in zip((width, sill, height), (1200, 900, 1050)):
        assert q["value_mm"] == pytest.approx(expected, abs=8)
        assert q["provenance"] == ProvenanceTier.DERIVED.value
        assert q["max_parallax_deg"] >= 8
        assert 0 < q["sigma_mm"] < math.inf
        assert q["ci95_mm"] == pytest.approx(1.96 * q["sigma_mm"])
    assert survey["provenance"] == ProvenanceTier.MEASURED.value
    # With both extents free the laser is the only absolute scale control.
    assert survey["sigma_mm"] == pytest.approx(2, abs=0.01)
    assert single["provenance"] == ProvenanceTier.ASSUMED.value
    assert single["field_verify_required"] is True
    assert single["tag"] == "[MANDATORY LASER CHECK BEFORE FABRICATION]"
    assert free["field_verify_required"] is (free["sigma_mm"] > 15)
    assert result["points_mm"]["ledge"] == pytest.approx([1050, 2200, 1750], abs=12)
    n = result["planes"]["gable"]
    for p in ("eave", "ridge1", "ridge2"):
        assert np.dot(n[:3], result["points_mm"][p]) == pytest.approx(n[3])
    assert result["planes"]["beam"][3] == pytest.approx(2700, abs=5)


def test_rough_pose_and_intrinsics():
    # Converging views constrain focal length separately from camera distance.
    yaw = (-16, 0, 16)
    config = room(yaw_deg=yaw)
    for cam, center in zip(config["cameras"], [[300, -3600, 1450], [1830, -3000, 1600], [3300, -3450, 1390]]):
        cam.update(
            pos=center,
            angles_deg=[yaw[int(cam["id"])] + 1, -1, 0.25],
            fixed_intrinsics=False,
            focal_px=2900,
            k1=-0.015,
        )
    result = MultiViewPlanarSolver(config).solve()
    assert result["converged"] and result["rmse_px"] < 2
    assert result["queries"][0]["value_mm"] == pytest.approx(1200, abs=8)
    assert abs(result["cameras"]["0"]["focal_px"] - 2950) < 30


@pytest.mark.parametrize("failure", ["disconnected", "large_error"])
def test_unreliable_span(failure):
    config = room()
    if failure == "disconnected":
        config["points"].extend(
            [{"id": key, "known_xyz_mm": [x, 0, 0], "observations": {}} for key, x in (("s0", 0), ("s1", 3600))]
        )
        config["scale_anchors"][0].update(p1="s0", p2="s1")
    else:
        config["points"][-1]["observations"]["0"][0] += 125
    result = MultiViewPlanarSolver(config).solve()
    q = result["queries"][0]
    assert q["max_parallax_deg"] > 8
    assert (result["rmse_px"] > 3.5) == (failure == "large_error")
    assert q["provenance"] == "assumed" and q["field_verify_required"]


def test_small_baseline():
    config = room([(x, -3500, 1450) for x in (1690, 1800, 1910)])
    config["scale_anchors"][0]["source"] = "tile_pitch"
    config["surfaces"]["gable"] = {"type": "sloped", "pitch_ratio": [1, 2], "origin_mm": [0, 0, 2700]}
    config["cameras"][0]["hfov_deg"] = math.degrees(2 * math.atan(3000 / config["cameras"][0].pop("focal_px")))
    result = MultiViewPlanarSolver(config).solve()
    q = result["queries"][0]
    assert q["max_parallax_deg"] == pytest.approx(1.5, abs=0.2)
    assert q["provenance"] == "assumed" and q["field_verify_required"]
    assert result["queries"][3]["provenance"] != "measured"


def test_coplanar_initialization_and_field_check():
    config = room()
    config["points"] = [p for p in config["points"] if "top" not in p["id"] and "gable" not in p["on_surfaces"]]
    del config["surfaces"]["beam"], config["surfaces"]["gable"]
    config["queries"] = config["queries"][:2]
    config["obs_sigma_px"] = 12
    config["cameras"][0].update(pos=[240, -3500, 1450], angles_deg=[0, 0, 0], fixed_intrinsics=False)
    result = MultiViewPlanarSolver(config).solve()
    q = result["queries"][0]
    assert result["rmse_px"] < 2 and q["provenance"] == "derived"
    assert q["sigma_mm"] > 15 and q["field_verify_required"]
    assert q["tag"].startswith("[P1 FIELD-VERIFY ±")
    assert result["cameras"]["0"]["pos"][0] != 240


@pytest.mark.parametrize("where", ["name", "source", "notes", "endpoint"])
def test_ceiling_gate(where):
    config = room()
    plane = {"type": "level", "z_mm": 2900, "fixed": True}
    config["surfaces"]["proposed_ceiling" if where == "name" else "board"] = plane
    if where == "endpoint":
        plane.update(fixed=False, notes="sketch CH2900")
        config["points"][0]["on_surfaces"] = ["board"]
    elif where != "name":
        plane[where] = "CH 2900"
    with pytest.raises(
        ValueError,
        match="^STRICT BAN: proposed plasterboard CH notes cannot be used as vertical structural video anchors$",
    ):
        MultiViewPlanarSolver(config)


def tile(tmp_path):
    def save(name, rgb):
        path = tmp_path / (name + ".png")
        srgb = np.rint(255 * (1.055 * np.power(rgb, 1 / 2.4) - 0.055)).astype(np.uint8)
        pixels = np.tile(srgb, (10, 10, 1))
        pixels[:4] = 255
        pixels[4:6] = 0
        Image.fromarray(pixels).save(path)
        return str(path)

    box = [0, 0, 10, 10]
    pair = {
        "video_frame": save("warm", [0.50, 0.4, 0.3]),
        "render_image": save("neutral", [0.2] * 3),
        "video_box": box,
        "render_box": box,
    }
    return {"mode": "albedo_patch_calib", "name": "tile", "pairs": [pair], "current_albedo_rgb": [0.7] * 3}


def test_albedo(tmp_path):
    config = tile(tmp_path)
    result = calibrate_surface_albedo(config)
    assert result["chromaticity_rgb_multiplier"] == pytest.approx([1.25, 1, 0.75], abs=0.012)
    assert result["exposure_delta_ev"] == pytest.approx(math.log2(0.41404 / 0.2), abs=0.02)
    rgb = result["recommended_linear_albedo_rgb"]
    assert result["clamped_to_076"] and max(rgb) == 0.76
    assert rgb[1] == pytest.approx(0.76 / 1.25, abs=0.01)
    custom = calibrate_surface_albedo(config["pairs"], current_albedo_rgb=[0.6] * 3, max_albedo=0.65)
    assert max(custom["recommended_linear_albedo_rgb"]) == 0.65 and custom["clamped"]
    del config["current_albedo_rgb"]
    assert not calibrate_surface_albedo(config)["clamped_to_076"]
    config["pairs"][0]["video_box"] = [0, 0, 5, 4]
    with pytest.raises(ValueError, match="matte"):
        calibrate_surface_albedo(config)


@pytest.mark.parametrize("command", ["solve-multiview", "calibrate-albedo"])
def test_cli(command, tmp_path, capsys):
    spec = tmp_path / "input.json"
    report = tmp_path / "report.json"
    config = room() if command == "solve-multiview" else tile(tmp_path)
    spec.write_text(json.dumps(config))
    assert main([command, "--config", str(spec), "--out", str(report)]) == 0
    data = json.loads(report.read_text())
    assert data["mode"] == config["mode"]
    assert data == json.loads(capsys.readouterr().out)
