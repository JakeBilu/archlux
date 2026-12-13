# Export checks for Blender and glTF

Both commands run on CPU and print a JSON report. They exit 1 on a violation. In Python, import `lint_lightmap_atlas` or `lint_shapekey_guard` from `archlux.lint_gate`. The default raises `ArchLuxGateError` on failure. Pass `strict=False` to inspect the report instead.

## G20 · Check the evaluated object before delivery

Run `archlux lint-shapekey-guard export.json` with a snapshot of the objects in the export. For example, a window with a width key and a bevel can be represented as follows.

```json
{
  "objects": [{
    "name": "Window",
    "shape_keys": [
      {"name": "Basis"},
      {"name": "Width", "value": 0.7, "expected_value": 0.7, "mute": false}
    ],
    "evaluated_mesh": true,
    "modifiers": [
      {"name": "Bevel", "show_viewport": true, "show_render": true}
    ],
    "expected_dimensions": [1.8, 0.1, 1.2],
    "exported_dimensions": [1.8, 0.1, 1.2]
  }]
}
```

- Record `name`, `shape_keys` and `modifiers` for each mesh. Use empty arrays for a static mesh without keys or modifiers.
- Record intended non-Basis weights as `expected_value` **before** headless evaluation. Otherwise G20 uses the current `value` as the target and cannot detect an earlier reset. A muted active key fails.
- Set `evaluated_mesh` only if the exporter actually used evaluated geometry. For a morph-preserving export, record each active key's `export_value` instead. Any supplied weight must agree with the target within 0.000001. Leave the original Blender object intact.
- Capture both dimension triples in meters in the same coordinate frame, before export and after reading back the result. These optional measurements detect a return to Basis even if evaluation was requested. The absolute comparison tolerance is 0.000001 m per axis. A manifest can only verify what was recorded.
- Each modifier must have matching Boolean `show_viewport` and `show_render` flags. Both may be off.

## G19 · Check a baked UV2 atlas after export

Run `archlux lint-lightmap-atlas scene.glb` or `archlux lint-lightmap-atlas scene.gltf`. Use stable numbered prefixes such as `LM1_wall` and `LM2_stairs` on groups, meshes, materials and lightmap images. G19 follows texture and image references, so two groups sharing an unnamed baked image also fail. A name containing `ShadowBack` on a node or mesh fails even without a material.

G19 recognizes `LM*` materials, explicit `lightmapTexture` or `lightmap` slots (including extras), lightmap extensions such as `MOZ_lightmap`, and baked base-color, emission or occlusion slots identified by UV2 or lightmap names. Keep ordinary shared color maps separate from the identified lightmap slot. Use numbered labels to make ownership checkable. A primitive without any scope label can still be checked for bad UVs.

Each lightmapped primitive needs dense `TEXCOORD_1` pairs within **[0.0005, 0.9995]**, inclusive. Non-finite values and collapsed (0, 0) pairs fail. Supported [glTF 2.0](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html) encodings include float and normalized unsigned byte or short VEC2 data, with offsets and interleaved strides. Use a GLB binary chunk, base64 data URI or local buffer under the scene directory. Expand sparse or compressed UVs first.

The bundled compact walkthrough bakes directly to `TEXCOORD_0`. It has zero UV2 lightmapped primitives. Check `summary.lightmapped_primitives` when expecting a dual-UV asset. G19 checks seam risks from coordinates and bindings, without comparing rendered pixels or testing UV island overlap.
