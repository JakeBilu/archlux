"""Read the glTF 2.0 subset needed for the G19 post-bake check."""

from __future__ import annotations

import base64
import json
import re
import struct
from pathlib import Path
from urllib.parse import unquote, urlsplit

import numpy as np


def _uint(value):
    if type(value) is not int or value < 0:
        raise ValueError(f"expected unsigned integer, got {value!r}")
    return value


def _chunks(data):
    if len(data) < 20 or struct.unpack_from("<II", data, 4) != (2, len(data)):
        raise ValueError("invalid GLB version or file length")
    offset = 12
    while offset < len(data):
        if offset + 8 > len(data):
            raise ValueError("truncated GLB chunk header")
        size, kind = struct.unpack_from("<I4s", data, offset)
        offset += 8
        if size % 4 or offset + size > len(data):
            raise ValueError("invalid GLB chunk size")
        yield kind, data[offset:offset + size]
        offset += size


class Scene:
    """Keep local buffers lazy so unreferenced geometry needs no decoding."""

    def __init__(self, path: Path):
        self.root = path.resolve().parent
        data = path.read_bytes()
        self.binary = None
        self.buffers = {}
        if data.startswith(b"glTF"):
            chunks = _chunks(data)
            kind, data = next(chunks)
            if kind != b"JSON":
                raise ValueError("missing GLB JSON chunk")
            for kind, payload in chunks:
                if kind == b"BIN\x00":
                    if self.binary is not None:
                        raise ValueError("duplicate GLB binary chunk")
                    self.binary = payload
        self.doc = json.loads(data)
        if self.doc["asset"]["version"] != "2.0" or not self.doc["meshes"]:
            raise ValueError("expected a glTF 2.0 scene with meshes")

    def _buffer(self, index):
        if index in self.buffers:
            return self.buffers[index]
        spec = self.doc["buffers"][index]
        uri = spec.get("uri")
        if uri is None and index == 0 and self.binary is not None:
            data = self.binary
        elif not isinstance(uri, str) or not uri:
            raise ValueError("missing buffer URI or GLB binary chunk")
        elif uri.startswith("data:"):
            header, encoded = uri.split(",", 1)
            if not header.endswith(";base64"):
                raise ValueError("expected a base64 buffer")
            data = base64.b64decode(encoded, validate=True)
        else:
            parts = urlsplit(uri)
            path = (self.root / unquote(parts.path)).resolve()
            if parts.scheme or parts.netloc or not path.is_relative_to(self.root) or not path.is_file():
                raise ValueError("expected a local buffer inside the scene directory")
            data = path.read_bytes()
        size = _uint(spec["byteLength"])
        if len(data) < size:
            raise ValueError("truncated glTF buffer")
        self.buffers[index] = memoryview(data)[:size]
        return self.buffers[index]

    def uv2(self, attributes: dict) -> np.ndarray:
        accessors = self.doc["accessors"]
        acc = accessors[_uint(attributes["TEXCOORD_1"])]
        count = _uint(acc["count"])
        if not count or acc["type"] != "VEC2" or "sparse" in acc:
            raise ValueError("expected a non-empty, dense VEC2 accessor")
        if "POSITION" in attributes and count != accessors[_uint(attributes["POSITION"])]["count"]:
            raise ValueError("TEXCOORD_1 and POSITION vertex counts differ")
        dtype = {5126: np.dtype("<f4"), 5123: np.dtype("<u2"), 5121: np.dtype("u1")}.get(acc["componentType"])
        if dtype is None or acc.get("normalized", False) is not (dtype.kind == "u"):
            raise ValueError("expected FLOAT or normalized UNSIGNED_BYTE/SHORT")
        view = self.doc["bufferViews"][_uint(acc["bufferView"])]
        data = self._buffer(_uint(view["buffer"]))
        start, size = _uint(view.get("byteOffset", 0)), _uint(view["byteLength"])
        offset = _uint(acc.get("byteOffset", 0))
        width = 2 * dtype.itemsize
        stride = _uint(view.get("byteStride", width))
        if stride < width or stride > 252 or offset + (count - 1) * stride + width > size or start + size > len(data):
            raise ValueError("invalid TEXCOORD_1 stride or buffer bounds")
        uv = np.ndarray((count, 2), dtype, data, start + offset, (stride, dtype.itemsize))
        return uv if dtype.kind == "f" else uv.astype(np.float32) / np.iinfo(dtype).max


def _scope(name):
    match = re.match(r"LM(\d+)(?=[_. -]|$)", name, re.I)
    return match[0].upper() if match else None


def _slots(mat):
    """Identify explicit lightmap slots and conventional baked texture bindings."""
    pbr = mat.get("pbrMetallicRoughness", {})
    ext = mat.get("extensions", {})
    for obj in (mat, pbr, mat.get("extras", {}), *ext.values()):
        if isinstance(obj, dict):
            for key, slot in obj.items():
                if key.lower() in ("lightmaptexture", "lightmap"):
                    yield True, slot
    for name, slot in ext.items():
        if "lightmap" in name.lower() and "index" in slot:
            yield True, slot
    for obj, key in ((pbr, "baseColorTexture"), (mat, "emissiveTexture"), (mat, "occlusionTexture")):
        if key in obj:
            slot = obj[key]
            yield slot.get("texCoord") == 1, slot


def bindings(doc, mat, names):
    """Return atlas labels and identities, including images shared via texture aliases."""
    name = mat.get("name", "")
    scopes = {s for n in (*names, name) if (s := _scope(n))}
    lightmapped = name.upper().startswith("LM")
    resources = set()
    slots = list(_slots(mat))
    implicit = (lightmapped or bool(scopes)) and not any(flag for flag, _ in slots)
    for explicit, slot in slots:
        index = _uint(slot["index"] if isinstance(slot, dict) else slot)
        texture = doc["textures"][index]
        labels = [texture.get("name", "")]
        images = set()
        for info in (texture, *texture.get("extensions", {}).values()):
            if not isinstance(info, dict) or "source" not in info:
                continue
            source = _uint(info["source"])
            image = doc["images"][source]
            labels.append(image.get("name", ""))
            images.add(("image", source))
            if "uri" in image:
                labels.append(Path(unquote(image["uri"])).name)
                images.add(("uri", image["uri"]))
            if "bufferView" in image:
                images.add(("view", _uint(image["bufferView"])))
        if implicit or explicit or any(n.upper().startswith("LM") or "lightmap" in n.lower() for n in labels):
            lightmapped = True
            resources.add(("texture", index))
            resources.update(images)
            scopes.update(s for n in labels if (s := _scope(n)))
    return lightmapped, scopes, resources
