"""CPU-only post-bake checks, with two synthetic triangle meshes."""

import base64
import json
import struct

import pytest

from archlux import cli
from archlux.lint_gate import ArchLuxGateError, lint_lightmap_atlas


@pytest.fixture
def scene():
    positions = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
    uv = struct.pack("<6f", 0.0005, 0.1, 0.9995, 0.1, 0.5, 0.95)
    data = positions + uv
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0, "scenes": [{"nodes": [0, 1]}],
        "nodes": [{"mesh": i} for i in range(2)],
        "buffers": [{"byteLength": len(data)}],
        "bufferViews": [{"buffer": 0, "byteLength": 36},
                        {"buffer": 0, "byteOffset": 36, "byteLength": len(uv)}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3",
             "min": [0, 0, 0], "max": [1, 1, 0]},
            {"bufferView": 1, "componentType": 5126, "count": 3, "type": "VEC2"},
        ],
        "meshes": [{"name": f"LM{i+1}_wall", "primitives": [{
            "material": i, "attributes": {"POSITION": 0, "TEXCOORD_0": 1, "TEXCOORD_1": 1},
        }]} for i in range(2)],
        "materials": [{"name": f"LM{i+1}_day", "emissiveTexture": {"index": i, "texCoord": 1}}
                      for i in range(2)],
        "textures": [{"source": i} for i in range(2)],
        "images": [{"uri": f"bakes/LM{i+1}_day.png"} for i in range(2)],
    }
    return doc, data


def _glb(tmp_path, doc, data):
    meta = json.dumps(doc).encode()
    meta += b" " * (-len(meta) % 4)
    data += b"\0" * (-len(data) % 4)
    chunks = struct.pack("<I4s", len(meta), b"JSON") + meta + struct.pack("<I4s", len(data), b"BIN\0") + data
    path = tmp_path / "walk.glb"
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(chunks)) + chunks)
    return path


def test_clean_multi_atlas(scene, tmp_path, capsys):
    path = _glb(tmp_path, *scene)
    assert lint_lightmap_atlas(path).summary == {"lightmapped_primitives": 2, "uv_pairs": 6, "zero_pairs": 0}
    assert cli.main(["lint-lightmap-atlas", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["passed"]


@pytest.mark.parametrize("source", ["name", "extras", "extension", "channel"])
def test_missing_uv2_on_second_primitive(scene, tmp_path, source):
    doc, data = scene
    doc["materials"][0] = {
        "name": {"name": "LM_plaster"},
        "extras": {"extras": {"lightmapTexture": 0}},
        "extension": {"extensions": {"MOZ_lightmap": {"index": 0}}},
        "channel": {"occlusionTexture": {"texCoord": 1, "index": 0}},
    }[source]
    doc["meshes"][0]["primitives"].append({"material": 0, "attributes": {"POSITION": 0}})
    with pytest.raises(ArchLuxGateError) as error:
        lint_lightmap_atlas(_glb(tmp_path, doc, data))
    issue = error.value.report.violations[0]
    assert "TEXCOORD_1" in issue.message and issue.target.endswith("primitive[1]")


@pytest.mark.parametrize("kind", ["material", "slot", "source", "named_texture", "node", "parent", "anonymous_image"])
def test_atlas_scope(scene, tmp_path, kind):
    doc, data = scene
    if kind == "material":
        doc["meshes"][1]["primitives"][0]["material"] = 0
    elif kind == "slot":
        doc["materials"][1]["emissiveTexture"]["index"] = 0
    elif kind == "source":
        doc["textures"][1]["source"] = 0
    elif kind == "named_texture":
        doc["textures"][0]["name"] = "LM10_day"
    elif kind == "parent":
        doc["nodes"].append({"name": "LM2_floor", "children": [0]})
    elif kind == "node":
        doc["nodes"][0]["name"] = "LM2_stairs"
    else:
        doc["images"][0]["uri"] = "day.png"
        doc["textures"][1]["source"] = 0
    report = lint_lightmap_atlas(_glb(tmp_path, doc, data), strict=False)
    assert "Cross-atlas" in report.violations[0].message


@pytest.mark.parametrize("where", ["nodes", "meshes"])
def test_shadowback_banned_even_without_material(scene, tmp_path, capsys, where):
    doc, data = scene
    doc[where][1]["name"] = "Rear_ShadowBack.002"
    del doc["meshes"][1]["primitives"][0]["material"]
    assert cli.main(["lint-lightmap-atlas", str(_glb(tmp_path, doc, data))]) == 1
    assert "ShadowBack" in json.loads(capsys.readouterr().out)["violations"][0]["message"]


@pytest.mark.parametrize("pair", [(0, 0), (0.00049, 0.5), (0.5, 0.99951), (float("nan"), 0.1), (0.2, float("inf"))])
def test_check_actual_samples(scene, tmp_path, pair):
    doc, data = scene
    data = data[:-8] + struct.pack("<2f", *pair)
    report = lint_lightmap_atlas(_glb(tmp_path, doc, data), strict=False)
    assert not report.passed
    assert report.summary["zero_pairs"] == (2 if pair == (0, 0) else 0)
    json.dumps(report.to_dict(), allow_nan=False)


@pytest.mark.parametrize("inline", [False, True])
def test_gltf_normalized_interleaved(scene, tmp_path, inline):
    doc, data = scene
    data = data[:36] + struct.pack("<12H", *([0, 1000, 60000, 0] * 3))
    doc["accessors"][1].update(componentType=5123, normalized=True, byteOffset=2)
    doc["bufferViews"][1]["byteStride"] = 8
    uri = "data:application/octet-stream;base64," + base64.b64encode(data).decode()
    if not inline:
        (tmp_path / "walk.bin").write_bytes(data)
        uri = "walk.bin"
    doc["buffers"][0]["uri"] = uri
    path = tmp_path / "walk.gltf"
    path.write_text(json.dumps(doc))
    assert lint_lightmap_atlas(path).passed


def test_unmapped_geometry_does_not_require_uv2(scene, tmp_path):
    doc, data = scene
    doc["meshes"][0]["name"] = "Window"
    doc["materials"][0] = {"name": "Glass", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}
    doc["images"][0]["uri"] = "tint.png"
    del doc["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_1"]
    assert lint_lightmap_atlas(_glb(tmp_path, doc, data)).summary["lightmapped_primitives"] == 1


@pytest.mark.parametrize("kind", ["truncated", "negative", "overrun", "wrong_count", "sparse"])
def test_fail_closed(scene, tmp_path, kind):
    doc, data = scene
    if kind == "negative":
        doc["accessors"][1]["bufferView"] = -1
    elif kind == "overrun":
        doc["bufferViews"][1]["byteLength"] = 16
    elif kind == "wrong_count":
        doc["accessors"][1]["count"] = 2
    elif kind == "sparse":
        doc["accessors"][1]["sparse"] = {}
    path = _glb(tmp_path, doc, data)
    if kind == "truncated":
        path.write_bytes(path.read_bytes()[:-8])
    assert not lint_lightmap_atlas(path, strict=False).passed
