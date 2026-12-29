"""Independent binary, dimensional and failure tests for FDM maquettes."""

import json
import math
import random
import struct
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from archlux import (
    check_maquette_printability,
    cli,
    compile_maquette_stl,
    verify_watertight_stl,
)
from archlux.plan_schema import build_demo_milan_suite_plan, build_demo_roman_loft_plan


def house():
    corners = [(100, 100), (8100, 100), (8100, 6100), (100, 6100)]
    walls = [
        {"id": name, "start": a, "end": b, "thickness": 200}
        for name, a, b in zip("senw", corners, corners[1:] + corners[:1])
    ]
    walls.append({"id": "partition", "start": [4100, 100], "end": [4100, 6100], "thickness": 100})
    floor = {
        "slab": {"width": 8200, "depth": 6200, "thickness": 200},
        "walls": walls,
        "doors": [{"wall_id": "s", "offset": 600, "width": 900, "head": 2150}],
        "windows": [{"wall_id": "n", "offset": 2200, "width": 1400, "sill": 800, "head": 2300}],
    }
    ground = dict(
        floor,
        stairs=[dict(x=5000, y=500, width=1000, run=4000, rise=3000, steps=12, direction="+y")],
        joinery=[dict(x=500, y=500, width=1400, depth=500, height=1800)],
        furniture=[dict(x=1200, y=3000, width=1600, depth=1500, height=800)],
    )
    return {"levels": [ground, floor], "roof_cap": True}


def read_mesh(part):
    raw = Path(part["path"]).read_bytes()
    count, = struct.unpack_from("<I", raw, 80)
    assert len(raw) == 84 + 50 * count
    facets = np.array([values[:-1] for values in struct.iter_unpack("<12fH", raw[84:])])
    assert np.isfinite(facets).all()
    normals = facets[:, :3]
    triangles = facets[:, 3:].reshape(-1, 3, 3)
    a, b, c = triangles.transpose(1, 0, 2)
    cross = np.cross(b - a, c - a)
    lengths = np.linalg.norm(cross, axis=1)
    assert (lengths > 2e-9).all()
    np.testing.assert_allclose(normals, cross / lengths[:, None], atol=1e-6)
    volume = np.sum(a * np.cross(b, c)) / 6
    assert volume > 0 and volume == pytest.approx(part["volume_mm3"])
    edges = Counter()
    for face in triangles.tolist():
        p, q, r = map(tuple, face)
        edges.update(((p, q), (q, r), (r, p)))
    assert all(n == 1 and edges[v, u] == 1 for (u, v), n in edges.items())
    vertices = np.unique(triangles.reshape(-1, 3), axis=0)
    low, high = vertices.min(axis=0), vertices.max(axis=0)
    assert low[2] == 0
    np.testing.assert_allclose(low[:2], -high[:2], atol=1e-5)
    assert (high - low <= 256).all()
    return vertices


def ring(vertices, xy, z, radius):
    """Check radii on the actual polygon vertices at a given height."""
    dz = np.abs(vertices[:, 2] - z)
    radii = np.linalg.norm(vertices[:, :2] - xy, axis=1)
    assert np.count_nonzero((dz < 1e-5) & (abs(radii - radius) < 1e-5)) == 32


@pytest.mark.parametrize("scale", [50, 75, 100])
def test_house_registration_and_raw_mesh(tmp_path, scale):
    report = compile_maquette_stl(house(), tmp_path, scale=scale)
    assert report["passed"] and report["min_wall_print_mm"] == 0.85
    parts = report["parts"]
    assert [p["file"] for p in parts] == ["level_00_gf.stl", "level_01_1f.stl", "roof_cap.stl"]
    meshes = [read_mesh(part) for part in parts]
    assert not parts[0]["sockets"] and not parts[2]["pins"]
    for part in parts:
        assert part["size_mm"][:2] == pytest.approx([8200 / scale, 6200 / scale])
        assert verify_watertight_stl(part["path"])["triangle_count"] == part["triangle_count"]
    for index, (lower, upper) in enumerate(zip(parts, parts[1:])):
        assert len(lower["pins"]) == len(upper["sockets"]) == 3
        points = [p["xy_mm"] for p in lower["pins"]]
        assert any(all(math.dist([-x, -y], q) > 1 for q in points) for x, y in points)
        for pin, socket in zip(lower["pins"], upper["sockets"]):
            xy, r, h = pin["xy_mm"], pin["radius_mm"], pin["height_mm"]
            assert socket["xy_mm"] == pytest.approx(xy)
            assert pin["tip_radius_mm"] < r
            assert socket["radius_mm"] == pytest.approx(r + 0.22)
            assert socket["height_mm"] == pytest.approx(h + 0.30)
            assert h + 0.30 <= 200 / scale - 0.4 + 1e-8
            ring(meshes[index], xy, 3200 / scale, r)
            ring(meshes[index], xy, 3200 / scale + h, pin["tip_radius_mm"])
            ring(meshes[index + 1], xy, 0, r + 0.22)
            ring(meshes[index + 1], xy, h + 0.30, r + 0.22)
    # Ground-floor step crests, joinery and furniture in real-world coordinates.
    xyz = meshes[0] * scale + [4100, 3100, -200]
    for i in range(12):
        target = (5000, 500 + i * 4000 / 12, (i + 1) * 250)
        assert np.linalg.norm(xyz - target, axis=1).min() < 0.001
    for target in [(500, 500, 1800), (1200, 3000, 800), (700, 0, 2150), (5900, 6200, 800)]:
        assert np.linalg.norm(xyz - target, axis=1).min() < 0.001


def simple(thickness=100):
    return {
        "slab": {"width": 7500, "depth": 3000, "thickness": 150},
        "walls": [{"start": [750, 1500], "end": [6750, 1500], "thickness": thickness}],
    }


def test_wall_and_mullion_conditioning(tmp_path):
    assert not check_maquette_printability(simple())["parts"][0]["adjustments"]
    assert not check_maquette_printability(simple(63))["passed"]
    assert check_maquette_printability(simple(64))["passed"]
    thin = simple(40)
    with pytest.raises(ValueError, match="too thin"):
        compile_maquette_stl(thin, tmp_path)
    assert not list(tmp_path.iterdir())
    result = compile_maquette_stl(thin, tmp_path, auto_thicken=True)
    xyz = read_mesh(result["parts"][0])
    assert np.unique(xyz[xyz[:, 2] > 2, 1]) == pytest.approx([-0.425, 0.425])
    assert thin["walls"][0]["thickness"] == 40
    thin["walls"][0]["windows"] = [{"offset": x, "width": 1000} for x in (500, 1540)]
    result = compile_maquette_stl(thin, tmp_path, auto_thicken=True, nozzle_mm=0.5, min_wall_perimeters=3)
    assert result["min_wall_print_mm"] == 1.55
    xyz = read_mesh(result["parts"][0])
    mid = (750 + 1520 - 3750) / 75
    assert np.unique(xyz[abs(xyz[:, 0] - mid) < 1, 0]) == pytest.approx([mid - 0.775, mid + 0.775])
    assert len(result["parts"][0]["adjustments"]) == 2


@pytest.mark.parametrize("kind", ["windows", "doors"])
def test_bridge_ribs_geometry_and_exact_limit(tmp_path, kind):
    plan = simple(150)
    op = {"offset": 500, "width": 2400}
    plan["walls"][0][kind] = [op]
    assert check_maquette_printability(plan)["passed"]
    op["width"] = 5100
    assert "bridge" in check_maquette_printability(plan)["errors"][0]
    part = compile_maquette_stl(plan, tmp_path, auto_support=True)["parts"][0]
    xyz = read_mesh(part)
    assert "2 breakaway ribs" in part["adjustments"][0]
    for offset in [2200, 3900]:
        x = (750 + offset - 3750) / 75
        assert np.unique(xyz[abs(xyz[:, 0] - x) < 1, 0]) == pytest.approx([x - 0.2, x + 0.2])
    sill = 900 if kind == "windows" else 0
    expected = 100 * 40 * 2 + 80 * 2 * 40 - (68 - 0.8) * 2 * (2100 - sill) / 75
    assert part["volume_mm3"] == pytest.approx(expected)
    op["head"] = 3000  # No lintel at all.
    assert check_maquette_printability(plan)["passed"]


def test_different_footprints_and_clearances():
    upper = {"slab": dict(x=400, y=0, width=6500, depth=2600, thickness=240)}
    a, b = check_maquette_printability(
        {"levels": [simple(), upper]}, xy_clearance_mm=0.33, z_clearance_mm=0.45,
    )["parts"]
    for pin, socket in zip(a["pins"], b["sockets"]):
        absolute = np.add(pin["xy_mm"], a["center_mm"])
        assert absolute == pytest.approx(np.add(socket["xy_mm"], b["center_mm"]))
        assert socket["radius_mm"] - pin["radius_mm"] == pytest.approx(0.33)
        assert socket["height_mm"] - pin["height_mm"] == pytest.approx(0.45)


@pytest.mark.parametrize("make", [build_demo_milan_suite_plan, build_demo_roman_loft_plan])
def test_canonical_metre_inputs(make):
    plan = make()
    assert "bridge" in check_maquette_printability(plan)["errors"][0]
    result = check_maquette_printability(plan, auto_support=True)
    assert result["passed"]
    assert result == check_maquette_printability(plan.to_dict(), auto_support=True)
    x, y, u, v = plan.bounds_2d()
    assert result["parts"][0]["size_mm"][:2] == pytest.approx([(u-x+0.2)*1000/75, (v-y+0.2)*1000/75])


def test_canonical_storeys_and_layer_limit():
    plan = build_demo_milan_suite_plan()
    result = check_maquette_printability({"levels": [plan, plan.to_dict()]}, auto_support=True)
    assert result["passed"]
    assert len(result["parts"][1]["sockets"]) == 3
    level = simple()
    level["walls"][0]["doors"] = [dict(offset_mm=500, width_mm=900, head_mm=2988)]
    assert "lintel" in check_maquette_printability(level)["errors"][0]
    assert check_maquette_printability(level, layer_height_mm=0.1)["passed"]


def test_seeded_wall_volume_and_translation_properties():
    rng = random.Random(172)
    for _ in range(24):
        scale = rng.choice([50, 75, 100])
        thickness = rng.randint(90, 250)
        dx, dy = rng.randint(-10000, 10000), rng.randint(-10000, 10000)
        plan = simple(thickness)
        plan["slab"].update(x=dx, y=dy)
        wall = plan["walls"][0]
        wall.update(start=[dx + 6750, dy + 1500], end=[dx + 750, dy + 1500])
        w = rng.randint(500, 1500)
        wall["openings"] = [dict(offset=1000, width=w, sill=700, head=2100)]
        report = check_maquette_printability(plan, scale=scale)
        assert report["passed"]
        expected = (7500*3000*150 + thickness*(6000*3000 - w*1400)) / scale**3
        assert report["parts"][0]["volume_mm3"] == pytest.approx(expected)


def test_bed_and_invalid_geometry_do_not_publish_partial_set(tmp_path):
    plan = {"levels": [simple(), {"slab": {"width": 20000, "depth": 3000}}]}
    with pytest.raises(ValueError, match="Split"):
        compile_maquette_stl(plan, tmp_path)
    assert not list(tmp_path.iterdir())
    assert "bed" in check_maquette_printability(simple(), bed_size_mm=(256, 256, 40))["errors"][0]
    plan["levels"][1]["slab"].update(width=7500, thickness=30)
    assert "socket" in check_maquette_printability(plan)["errors"][0]
    for settings in (dict(scale=25), dict(nozzle_mm=math.nan), dict(bed_size_mm=(1, 2)),
                     dict(layer_height_mm=0), dict(xy_clearance_mm=-0.01), dict(min_wall_perimeters=1.5)):
        assert not check_maquette_printability(simple(), **settings)["passed"]
    plan = simple()
    plan["walls"][0]["end"][1] += 1
    assert not check_maquette_printability(plan)["passed"]
    plan = simple()
    plan["joinery"] = [dict(x=500, y=500, width=100, depth=200, height=400, z=1000)]
    assert "Disconnected" in check_maquette_printability(plan)["errors"][0]


def test_binary_corruption_rejected(tmp_path):
    part = compile_maquette_stl(simple(), tmp_path)["parts"][0]
    raw = Path(part["path"]).read_bytes()
    assert verify_watertight_stl(raw)["passed"]
    for data in (raw[:60], raw[:-1], raw + b"x", bytes(84)):
        with pytest.raises(ValueError, match="header|length"):
            verify_watertight_stl(data)
    for val in (math.inf, -math.inf, math.nan):
        corrupt = bytearray(raw)
        struct.pack_into("<f", corrupt, 96, val)
        with pytest.raises(ValueError, match="finite"):
            verify_watertight_stl(corrupt)
    with pytest.raises(ValueError, match="Degenerate"):
        verify_watertight_stl(raw[:96] + raw[108:120] + raw[108:])
    count = part["triangle_count"]
    for n, body in [(count - 1, raw[134:]), (count + 1, raw[84:] + raw[84:134])]:
        with pytest.raises(ValueError, match="edge"):
            verify_watertight_stl(raw[:80] + struct.pack("<I", n) + body)
    reversed_faces = [raw[i:i+24] + raw[i+36:i+48] + raw[i+24:i+36] + raw[i+48:i+50]
                      for i in range(84, len(raw), 50)]
    with pytest.raises(ValueError, match="positive signed volume"):
        verify_watertight_stl(raw[:84] + b"".join(reversed_faces))
    raised = bytearray(raw)
    for i in range(84, len(raw), 50):
        for j in (20, 32, 44):
            z, = struct.unpack_from("<f", raw, i+j)
            struct.pack_into("<f", raised, i+j, z + 1)
    with pytest.raises(ValueError, match="Z = 0"):
        verify_watertight_stl(raised)
    with pytest.raises(ValueError, match="bed"):
        verify_watertight_stl(raw, bed_size_mm=(99, 256, 256))


def test_boundary_fan_distinguishes_open_strip_point_contact_and_detached_shell():
    # Each tetrahedron is watertight. When two meet at one vertex, checking
    # reverse edge pairs alone would incorrectly certify their shared fan.
    def shell(sign, offset):
        vertices = np.array([[0., 0., 0.], [sign, 0., 0.], [0., sign, 0.], [0., 0., 1.]])
        vertices[:, 0] += offset
        facets = []
        for indices in ([0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]):
            a, b, c = vertices[indices]
            normal = np.cross(b-a, c-a)
            normal /= np.linalg.norm(normal)
            facets.append(struct.pack("<12fH", *normal, *a, *b, *c, 0))
        return facets

    def binary(faces):
        return bytes(80) + struct.pack("<I", len(faces)) + b"".join(faces)

    main = shell(1, 0)
    touching = shell(-1, 2)
    assert verify_watertight_stl(binary(main))["passed"]
    assert verify_watertight_stl(binary(touching))["passed"]
    for faces, message in (
        (main + touching, "Non-manifold STL vertex"),
        (main + touching[:-1], "Unpaired STL boundary edge"),
        (main + shell(1, 2), "Disconnected STL shells"),
    ):
        for order in (faces, faces[::-1]):
            with pytest.raises(ValueError, match=message):
                verify_watertight_stl(binary(order))


def test_cli_round_trip_and_determinism(tmp_path, capsys):
    plan = simple(30)
    plan["walls"][0]["doors"] = [dict(offset=600, width=3000)]
    source = tmp_path / "plan.json"
    source.write_text(json.dumps(plan), encoding="utf-8")
    out = tmp_path / "out"
    argv = ["maquette", "--input", str(source), "--out-dir", str(out), "--scale", "75",
            "--nozzle-mm", "0.4", "--bed", "256,256,256", "--json"]
    assert cli.main(argv) == 1
    assert not json.loads(capsys.readouterr().err)["passed"] and not out.exists()
    argv += ["--auto-thicken", "--auto-support"]
    assert cli.main(argv) == 0
    report = json.loads(capsys.readouterr().out)
    path = out / "level_00_gf.stl"
    raw = path.read_bytes()
    assert verify_watertight_stl(path)["triangle_count"] == report["parts"][0]["triangle_count"]
    assert cli.main(argv) == 0
    assert path.read_bytes() == raw
