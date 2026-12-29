"""G33. Read physical features and oriented faces back from the exported bytes."""

from __future__ import annotations

import json
import math
import random
import struct
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from archlux import (
    PRINTER_PROFILES,
    check_maquette_printability,
    cli,
    lint_maquette_printability,
    tile_storey_maquette,
    verify_watertight_stl,
)
from archlux.lint_gate import ArchLuxGateError, G33_MSLA_MAQUETTE_PRINTABILITY

ROOT = Path(__file__).resolve().parents[1]
COMPACT = "msla_compact_6in"
SAFE = (126, 76, 160)


def example(name):
    return json.loads((ROOT / "docs" / "examples" / f"{name}.json").read_text())


def room():
    corners = [(100, 100), (6400, 100), (6400, 4900), (100, 4900)]
    return {
        "slab": {"width": 6500, "depth": 5000, "thickness": 200},
        "walls": [{"start": a, "end": b, "thickness": 200}
                  for a, b in zip(corners, corners[1:] + corners[:1])],
    }


def read_mesh(data, part, safe=SAFE):
    """No point welding, and no tolerance when counting oriented edges."""
    count, = struct.unpack_from("<I", data, 80)
    assert count == part["triangle_count"] and len(data) == 84 + count * 50
    values = np.array([row[:12] for row in struct.iter_unpack("<12fH", data[84:])])
    mesh = values[:, 3:].reshape(-1, 3, 3)
    a, b, c = mesh.transpose(1, 0, 2)
    normals = np.cross(b - a, c - a)
    assert np.all(np.linalg.norm(normals, axis=1) > 0)
    np.testing.assert_allclose(values[:, :3], normals / np.linalg.norm(normals, axis=1)[:, None], atol=1e-6)
    volume = (a * np.cross(b, c)).sum() / 6
    assert volume > 0 and volume == pytest.approx(part["volume_mm3"])
    assert (np.ptp(mesh, axis=(0, 1)) <= safe).all()
    assert mesh[:, :, 2].min() == 0
    directed = Counter()
    for face in mesh.tolist():
        p, q, r = map(tuple, face)
        directed.update(((p, q), (q, r), (r, p)))
    assert all(n == 1 and directed[b, a] == 1 for (a, b), n in directed.items())
    assert verify_watertight_stl(data, safe)["boundary_edges"] == 0
    return np.unique(mesh.reshape(-1, 3), axis=0)


def test_profiles_and_rotation():
    profile = PRINTER_PROFILES[COMPACT]
    assert profile.nominal_mm == (130, 80, 165) and profile.safe_mm == SAFE
    assert (profile.xy_pitch_mm, profile.layer_height_mm, profile.wavelength_nm) == (0.051, 0.05, 405)
    assert PRINTER_PROFILES["msla_mid_10in"].nominal_mm == (218, 123, 235)
    assert PRINTER_PROFILES["fdm_256"].safe_mm == (256, 256, 256)
    plan = {"slab": dict(width=7500, depth=12200)}
    assert not check_maquette_printability(plan, printer=COMPACT, scale=100)["passed"]
    tile, = tile_storey_maquette(plan, printer=COMPACT, scale=100)["parts"]
    assert tile["rotation_deg"] == 90 and tile["size_mm"] == [122, 75, 2]


@pytest.mark.parametrize("name", ["maquette", "maquette-l"])
@pytest.mark.parametrize("scale", [50, 75, 100])
def test_every_real_tile_and_mating_feature(tmp_path, name, scale):
    report = tile_storey_maquette(example(name), tmp_path, printer=COMPACT, scale=scale)
    assert report["passed"] and report["tile_count"] > 1
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    parts = {p["tile_id"]: p for p in manifest["parts"]}
    assert "GF-T1" in parts and len(parts) == len(list(tmp_path.glob("*.stl")))
    assert report["resin_ml"] == pytest.approx(sum(p["volume_mm3"] for p in parts.values()) / 1000)
    assert report["mass_g"] == pytest.approx(report["resin_ml"] * 1.12)
    assert {p for batch in report["batches"] for p in batch} == set(parts)
    assert report["batch_count"] == len(report["batches"])
    pins, sockets = [], []
    for label, part in parts.items():
        assert "path" not in part and part["file"] == f"{label}.stl"
        mesh = read_mesh((tmp_path / part["file"]).read_bytes(), part)
        if part["rotation_deg"]:
            mesh[:, :2] = mesh[:, [1, 0]] * [1, -1]
        mesh[:, :2] += part["center_mm"]
        assert part["joints"]
        for key in part["joints"]:
            mate = parts[key["mate"]]
            reverse, = [k for k in mate["joints"] if k["mate"] == label and k["at_mm"] == key["at_mm"]]
            assert key["clearance_mm"] == 0.18 and reverse["kind"] != key["kind"]
            assert reverse["axis"] == key["axis"] and reverse["span_mm"] == key["span_mm"]
            # Check the actual corners of the enlarged receiving head or tongue.
            x, y, u, v = key["rects_mm"][1]
            for point in [(x, y, 0), (u, v, 0)]:
                assert np.linalg.norm(mesh - point, axis=1).min() < 1e-5
            axis = "xy".index(key["axis"])
            if key["kind"] == "tenon":
                receiver = reverse["rects_mm"][1]
                assert receiver == pytest.approx([x - 0.18, y - 0.18, u + 0.18, v + 0.18])
                assert key["cut_mm"] in key["rects_mm"][0][axis::2]
        for dest, features in ((pins, part["pins"]), (sockets, part["sockets"])):
            for fit in features:
                dest.append(tuple(np.round(np.add(fit["xy_mm"], part["center_mm"]), 6)))
    if name == "maquette":
        assert len(pins) == 3 and sorted(pins) == sorted(sockets)
        assert "1F-T1" in parts
    else:
        # At 1:50 only the reversed Y key fits at the re-entrant corner,
        # eliminating two blank tiles. At 1:100 the L needs just one row.
        assert len(parts) == {50: 8, 75: 5, 100: 3}[scale]


def test_vents_are_open_through_the_slab_and_detect_fully_enclosed_voids(tmp_path):
    plan = room()
    no_vent = dict(printer=COMPACT, scale=100, auto_vent=False)
    with pytest.raises(ArchLuxGateError, match="G33"):
        lint_maquette_printability(plan, **no_vent)
    blocked = lint_maquette_printability(plan, **no_vent, strict=False)
    assert blocked.checks_run == [G33_MSLA_MAQUETTE_PRINTABILITY]
    assert "Suction cup" in blocked.violations[0].message
    report = tile_storey_maquette(plan, tmp_path, scale=100, printer=COMPACT, vent_diameter_mm=2.5)
    assert (report["suction_cups_detected"], report["vent_count"], report["unrelieved_cups"]) == (1, 2, 0)
    part, = report["parts"]
    assert part["cups"][0]["kind"] == "film-facing cup"
    raw = Path(part["path"]).read_bytes()
    verts = read_mesh(raw, part)
    reference = tile_storey_maquette(plan, scale=100, printer="fdm_256")
    removed = reference["parts"][0]["volume_mm3"] - part["volume_mm3"]
    expected = 0
    for bore in part["vents"]:
        radius = bore["radius_mm"]
        expected += 16 * math.sin(math.pi / 16) * radius**2 * bore["height_mm"]
        assert 2 * radius * math.cos(math.pi / 32) >= 2.5
        distances = np.linalg.norm(verts[:, :2] - bore["xy_mm"], axis=1)
        for z in (0, 2):
            at_plane = distances[np.isclose(verts[:, 2], z)]
            assert np.count_nonzero(np.isclose(at_plane, radius)) == 32
            assert at_plane.min() >= 1.25
    assert removed == pytest.approx(expected, abs=0.001)
    # A connecting door to the outside remains a path out after lintel closure.
    plan["walls"][0]["doors"] = [{"offset": 500, "width": 900}]
    assert lint_maquette_printability(plan, **no_vent).summary["vent_count"] == 0
    sealed = room()
    sealed["joinery"] = [dict(width=6500, depth=5000, z=3000, height=200)]
    part, = tile_storey_maquette(sealed, scale=100, printer=COMPACT)["parts"]
    assert part["cups"][0]["kind"] == "enclosed cavity" and len(part["vents"]) == 2


def test_clips_on_partition_or_doorway_and_not_on_wall_slivers():
    plan = {"slab": dict(width=20000, depth=6500),
            "walls": [dict(start=[8500, 0], end=[8500, 6500], thickness=150)]}
    parts = tile_storey_maquette(plan, printer=COMPACT, scale=100)["parts"]
    assert len(parts) == 2
    cut, = parts[0]["cuts"]
    assert cut["reason"] == "partition" and cut["at_mm"] in (84.25, 85.75)
    plan["walls"] = [dict(start=[0, 3000], end=[20000, 3000], thickness=150,
                          doors=[dict(offset=9500, width=1000)])]
    cut, = tile_storey_maquette(plan, printer=COMPACT, scale=100)["parts"][0]["cuts"]
    assert cut == {"axis": "x", "at_mm": 100., "reason": "doorway"}
    plan["slab"]["width"] = 26000
    a, b = tile_storey_maquette(plan, printer="fdm_256", scale=100, seam_clearance_mm=0.3)["parts"]
    assert a["joints"][0]["clearance_mm"] == b["joints"][0]["clearance_mm"] == 0.3


def test_seeded_translated_l_plans_conserve_material_and_reentrant_corners():
    rng = random.Random(923)
    for i in range(18):
        scale = rng.choice((50, 75, 100))
        w, d = rng.randrange(13500, 25000), rng.randrange(8500, 18000)
        x, y = rng.randrange(2600, w-2600), rng.randrange(2600, d-2600)
        u, v = rng.randrange(-15000, 15000), rng.randrange(-15000, 15000)
        ring = [(a+u, b+v) for a, b in [(0, 0), (w, 0), (w, y), (x, y), (x, d), (0, d)]]
        plan = {"slab": {"outline": ring + [ring[0]]}}
        if i % 3 == 0:
            plan["walls"] = [dict(start=a, end=b) for a, b in zip(ring, ring[1:] + ring[:1])]
        report = tile_storey_maquette(plan, scale=scale, printer=COMPACT)
        assert report["passed"], report["errors"]
        assert all(max(n / s for n, s in zip(p["size_mm"], SAFE)) <= 1 for p in report["parts"])
        if "walls" not in plan:
            area = (w*y + x*(d-y)) / scale**2
            for part in report["parts"]:
                for key in part["joints"]:
                    area += (1 if key["kind"] == "tenon" else -1) * sum(
                        (c-a)*(e-b) for a, b, c, e in key["rects_mm"])
            assert report["volume_ml"] == pytest.approx(area * 200 / scale / 1000)


def test_msla_minimum_wall_mullion_and_no_partial_output(tmp_path):
    plan = room()
    wall = plan["walls"][0]
    wall["thickness"] = 79
    assert "too thin" in tile_storey_maquette(plan, scale=100, printer=COMPACT)["errors"][0]
    wall["thickness"] = 80
    assert tile_storey_maquette(plan, scale=100, printer=COMPACT)["passed"]
    wall["windows"] = [dict(offset=o, width=1000) for o in [400, 1470]]
    assert "mullion" in tile_storey_maquette(plan, scale=100, printer=COMPACT)["errors"][0]
    assert tile_storey_maquette(plan, scale=100, printer=COMPACT, auto_thicken=True)["passed"]
    plan = {"levels": [room(), dict(room(), height=16000)]}
    with pytest.raises(ValueError, match="bed"):
        tile_storey_maquette(plan, tmp_path, scale=100, printer=COMPACT)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("kwargs", [
    {"printer": "bad"}, {"vent_diameter_mm": 2.49}, {"seam_clearance_mm": -0.1},
    {"bed_size_mm": (130, 80, 165)}, {"seam_clearance_mm": math.nan}, {"auto_vent": "false"},
])
def test_invalid_settings_fail_closed(kwargs):
    options = {"printer": COMPACT, **kwargs}
    assert not tile_storey_maquette(room(), **options)["passed"]


def test_cli_manifest_roundtrip_and_multiple_tiles_on_one_plate(tmp_path, capsys):
    src = ROOT / "docs/examples/maquette.json"
    out = tmp_path / "kit"
    argv = ["maquette", "--input", str(src), "--out-dir", str(out), "--printer", COMPACT,
            "--scale", "75", "--auto-tile", "--json"]
    assert cli.main([*argv, "--no-auto-vent"]) == 1
    assert "Suction cup" in json.loads(capsys.readouterr().err)["errors"][0] and not out.exists()
    assert cli.main(argv) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["gate"] == "G33" and report["vent_count"] > 0
    assert report["profile"]["safe_mm"] == list(SAFE) and report["profile"]["layer_height_mm"] == 0.05
    snapshot = {p.name: p.read_bytes() for p in out.iterdir()}
    assert cli.main(argv) == 0
    assert all((out / name).read_bytes() == data for name, data in snapshot.items())
    report = tile_storey_maquette({"levels": [room(), room()]}, printer="fdm_256", scale=100)
    assert report["batch_count"] == 1 and report["tile_count"] == 2
    assert report["profile"]["seam_clearance_mm"] == 0.25 and report["mass_g"] is None
    a, b = report["parts"]
    assert a["plate_origin_mm"][0] + a["size_mm"][0] + 2 <= b["plate_origin_mm"][0]


def test_offline_lab_exports_every_binary_kit_and_matches_python():
    import io
    import re
    import runpy
    import shutil
    import subprocess
    import zipfile

    html = (ROOT / "docs/maquette_lab.html").read_text()
    assert not re.search(r'https?://|<script[^>]+src=|@import|\bfetch\(|<link\b', html, re.I)
    assert all(f'id="{tag}"' in html for tag in ("view", "printer", "explode", "seams", "vent", "download"))
    data = json.loads(html.split('type="application/json">')[1].split("</script>")[0])
    generator = runpy.run_path(str(ROOT / "scripts/build_maquette_lab.py"))
    assert data == json.loads(json.dumps(generator["recipes"]()))
    if not shutil.which("node"):
        pytest.skip("Install Node.js to exercise the offline ZIP writer")
    engine, ui = re.findall(r'<script(?: id="geometry")?>(.*?)</script>', html, re.S)
    subprocess.run(["node", "--check", "-"], input=ui, text=True, timeout=10, check=True)
    script = engine + """
const data = __DATA__;
(async()=>{
  const blocked = buildKit(data,'maquette','msla_compact_6in',75,false);
  if(blocked.passed || blocked.bores || !blocked.cups) throw Error("vent hold bypassed");
  for(const key of Object.keys(data.kits)) {
    const [model,printer,scale]=key.split("/");
    const {zip}=generate({data,model,printer,scale:Number(scale),vent:true});
    const bytes=Buffer.from(await zip.arrayBuffer()), length=Buffer.alloc(4);
    length.writeUInt32LE(bytes.length); process.stdout.write(length); process.stdout.write(bytes);
  }
})();
""".replace("__DATA__", json.dumps(data))
    result = subprocess.run(["node", "-"], input=script.encode(), capture_output=True, timeout=60, check=True)
    stream = io.BytesIO(result.stdout)
    assert len(data["kits"]) == 18
    for key in data["kits"]:
        name, printer, scale = key.split("/")
        n, = struct.unpack("<I", stream.read(4))
        native = tile_storey_maquette(example(name), printer=printer, scale=int(scale))
        with zipfile.ZipFile(io.BytesIO(stream.read(n))) as kit:
            manifest = json.loads(kit.read("manifest.json"))
            assert len(kit.namelist()) == native["tile_count"] + 1
            assert manifest["passed"] and manifest["batches"] == native["batches"]
            assert manifest["vent_count"] == native["vent_count"]
            assert manifest["volume_ml"] == pytest.approx(native["volume_ml"])
            for part in native["parts"]:
                metrics = verify_watertight_stl(kit.read(part["file"]), PRINTER_PROFILES[printer].safe_mm)
                assert metrics["volume_mm3"] == pytest.approx(part["volume_mm3"])
                assert metrics["triangle_count"] == part["triangle_count"]
    assert not stream.read()


def test_u_plan_arms_are_split_into_connected_tiles_with_their_own_furniture():
    ring = [[0, 0], [7200, 0], [7200, 20500], [5000, 20500],
            [5000, 4300], [2400, 4300], [2400, 20500], [0, 20500]]
    plan = dict(slab=dict(outline=ring), joinery=[
        dict(x=100, y=18000, width=1000, depth=500, height=500),
        dict(x=5200, y=17000, width=1000, depth=500, height=900),
    ])
    report = tile_storey_maquette(plan, scale=100, printer=COMPACT)
    assert report["passed"] and report["tile_count"] == 3
    assert sorted(p["size_mm"][2] for p in report["parts"]) == [2, 7, 11]
    assert sorted(len(p["joints"]) for p in report["parts"]) == [1, 1, 2]


def test_raised_cup_relief_only_pierces_the_soffit():
    plan = room()
    plan["walls"][0]["doors"] = [dict(offset=500, width=900)]
    plan["joinery"] = [
        dict(x=0, y=0, z=3000, width=6500, depth=5000, height=180),
        dict(x=0, y=0, z=3180, width=6500, depth=200, height=1800),
        dict(x=0, y=4800, z=3180, width=6500, depth=200, height=1800),
        dict(x=0, y=0, z=3180, width=200, depth=5000, height=1800),
        dict(x=6300, y=0, z=3180, width=200, depth=5000, height=1800),
    ]
    tile, = tile_storey_maquette(plan, scale=100, printer=COMPACT)["parts"]
    assert len(tile["vents"]) == 2
    for bore in tile["vents"]:
        assert bore["base_z_mm"] == 32 and bore["height_mm"] == pytest.approx(1.8)


def test_slab_rectangle_union_roof_stack_and_unsupported_plans():
    blocks = [dict(width=17000, depth=5000), dict(width=7000, depth=11000)]
    plan = {"slab": {"rectangles": blocks}, "roof_cap": True}
    rep = tile_storey_maquette(plan, scale=75, printer=COMPACT)
    assert rep["passed"] and {p["storey"] for p in rep["parts"]} == {"GF", "RF"}
    assert sum(len(p["sockets"]) for p in rep["parts"]) == 3
    for bad in (
        {"outline": [[0, 0], [2500, 0], [2300, 3000], [0, 3000]]},
        {"outline": [[0, 0], [4000, 0], [4000, 2000], [2000, 2000], [2000, -1000], [0, -1000]]},
        {"rectangles": [blocks[0], dict(x=30000, width=500, depth=500)]},
    ):
        assert not tile_storey_maquette({"slab": bad}, printer=COMPACT)["passed"]


def test_g33_merges_distant_flat_faces_and_rejects_invalid_stored_normal(tmp_path):
    result = tile_storey_maquette(example("maquette"), tmp_path, scale=75, printer=COMPACT)
    # Independent raster cell quads would exceed 26,000 faces for this model.
    assert sum(p["triangle_count"] for p in result["parts"]) < 6000
    raw = bytearray(Path(result["parts"][0]["path"]).read_bytes())
    struct.pack_into("<fff", raw, 84, 0, 0, 0)
    with pytest.raises(ValueError, match="facet normals"):
        verify_watertight_stl(raw, SAFE)


def test_resin_jamb_and_rib_minimums():
    plan = room()
    plan["walls"][0]["doors"] = [dict(offset=55, width=3500)]
    options = dict(scale=100, printer=COMPACT, auto_support=True)
    assert "end pier" in tile_storey_maquette(plan, **options)["errors"][0]
    part, = tile_storey_maquette(plan, **options, auto_thicken=True)["parts"]
    assert any("end pier thickened" in a for a in part["adjustments"])
    assert any("breakaway ribs at 0.8" in a for a in part["adjustments"])
    assert plan["walls"][0]["doors"][0]["offset"] == 55
