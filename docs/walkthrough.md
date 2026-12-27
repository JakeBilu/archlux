# Direct a tropical villa walkthrough

The [offline walkthrough lab](walkthrough_lab.html) and `archlux plan-walkthrough` produce the same JSON rig. The preset follows a courtyard villa from its timber threshold to its shaded veranda. It alternates eight spatial glides with eight tactile details. The 24 fps edit runs for 69 seconds.

## Plan and check a film

```sh
archlux plan-walkthrough --preset tropical-villa-16shot \
  --out-json out/rig.json --out-svg out/blocking.svg --lint

# Check a local export from the browser
archlux plan-walkthrough --input archlux-villa-rig.json --lint
```

The CLI prints a JSON report with both gates. On a failed check it returns exit code 1 and blocks export. With no flags it prints the full rig. Planning requires neither Blender nor FFmpeg.

In the lab, choose a numbered shot on the plan or strip. The active cone shows the field of view, its centre line points to the subject and the short dark ray marks the foreground. Drag the frame control to pause and inspect the rack focus. Try **Test camera rush & strobe** to see both gates fail. **Restore passing preset** discards edits to all shots.

The animated section illustrates the same motion controls across the film. The floorplan and optical readouts describe the selected shot. The drawing exaggerates wind displacement threefold for visibility. The numeric values and exported rig stay in physical units. All three blur discs share a linear scale set by the largest diameter in that shot. The fan samples at the film rate while the fabrics and vegetation update on display frames. Reduced-motion settings start the preview paused.

## Rig conventions

| Field | Meaning |
| --- | --- |
| `shots[].frames[].frame` | Local Blender frame number, starting at 1 and ending at `frame_count` inclusive |
| `location`, `target_m` | Right-handed world coordinates in metres, with Z up |
| `rotation_quaternion` | WXYZ rotation for Blender's local −Z viewing direction and +Y up |
| `shift_x`, `shift_y` | Optical offsets in units of the 36 mm sensor width with horizontal fit |
| `focus_distance`, `depth_m` | Distance along the viewing axis, in metres |
| `coc_mm` | Thin-lens blur diameter on the sensor at the foreground, subject and garden |
| `foreground_x_px`, `parallax_px_s` | Screen position and signed speed relative to a fixed subject reference at 3840 × 2160 |
| `edl.clips[]` | Zero-based output frames. Each clip includes its start and excludes its end. |

Each path uses a centripetal Catmull–Rom spline. The time law `10u³ − 15u⁴ + 6u⁵` brings the camera to rest at both ends. Speed is the distance between evaluated positions times 24. G30 measures mean speed over the intervals between samples. It allows 0.12–0.28 m/s, caps any interval at 0.45 m/s, and flags camera or target turns over 5° per frame or changes in turn over 2°. A separate check compares every frame with a fresh calculation from the control points.

Standard shots keep the eye at 1.15–1.42 m and pitch within 1°. Shots S09 and S11 allow up to 16° when `allow_vertical_reveal` is true. Keep roll within 0.25°. Shutter is a fraction of the frame period. At 24 fps, 0.5 exposes each frame for 1/48 s.

A foreground object enters at 12% or 88% of the image width and stays fixed in the world. Its axial distance must stay within 0.45–1.35 m throughout the move. Focus interpolates reciprocal distance from 16% to 82% of the shot. For a lens of focal length `f`, f-number `N`, focus distance `D` and object distance `z`, all lengths in mm, the blur diameter is `f² |z − D| / (N z (D − f))`.

## Apply a shot in Blender 5.2

Run the following in Blender with the ArchLux package on its Python path. The helper creates a new active camera, sets timing, resolution, motion blur and depth of field, and keys its pose, shift and focus. It leaves existing cameras in the scene. Use one camera plate per shot.

```python
import json
from pathlib import Path

import bpy

from archlux.walkthrough_director import apply_blender_shot

rig = json.loads(Path(bpy.path.abspath("//rig.json")).read_text(encoding="utf-8"))
camera = apply_blender_shot(bpy.context.scene, rig, "S01")
```

For manual Python edits, regenerate a shot's frames with `shot["frames"] = sample_shot(shot)`. If clip lengths change, rebuild `edl` with `build_edl(shots)`, then call `build_video_command(edl)` and `build_audio_command(audio, edl["total_frames"])`. Run both lint gates again.

## Motion and sound

G31 checks four layers. The motor spins independently of its mount. The sheer travels from a fixed track, the heavy outer drape stays within 0.5 mm and the planting bends from a fixed root. At 46 RPM the unwrapped rotor turns 276°/s, advances 11.5° per frame and sweeps 5.75° per exposure. A rotor with `b` identical blades aliases at an advance of `180° / b` per frame. Enter the two unwrapped angle keys on the rotor alone with linear interpolation and extrapolation.

The sheer combines frequencies in the ratio 1 ∶ √2 ∶ √5. Its displacement decays towards the track. The canopy, broad Strelitzia or palm fronds and understory ferns use separate amplitudes and phases that vary with position. Call `drapery_displacement_mm` or `foliage_displacement_mm` for the physical displacement at any time. The camera helper only installs the camera. Assign fabric and plant displacements to the corresponding geometry in your scene.

The rig carries two FFmpeg argument lists. The planner and browser never execute them. Use equal-size 24 fps plates named `shot-01.mov` through `shot-16.mov` for the video command. The [xfade graph](https://ffmpeg.org/ffmpeg-filters.html#xfade) uses twelve 12-frame dissolves and three 18-frame dips through warm black (`#100b08`). It produces a silent `walkthrough.mkv`.

Supply your own `instrumental.wav` and `ambience.wav`, each covering the full edit. The [loudnorm filters](https://ffmpeg.org/ffmpeg-filters.html#loudnorm) use EBU R128 metering with ArchLux project targets of −16 ± 1 LUFS for felt piano and cello, and −26 ± 2 LUFS for tropical breeze and birds. The two stems mix at unity gain. A limiter at 192 kHz reserves 0.2 dB of headroom before conversion to the 48 kHz, 24-bit `bed.wav`. The default ceiling is −1.5 dBTP. G31 checks the specification and command. Review FFmpeg's per-stem reports and final true-peak measurement on your own audio before delivery. The rig contains no music, narration or subtitles.
