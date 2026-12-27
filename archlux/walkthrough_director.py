"""CPU-only tropical architectural film planner.

Rig positions are metres in a right-handed Z-up world. Source frames start at
one in Blender. Edit ranges start at zero and exclude their end in FFmpeg.
No renderer, scene, audio asset or external process is required to plan a film.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Sequence
from itertools import pairwise
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

FPS = 24
SENSOR_MM = 36.0
WIDTH_PX = 3840
PRESET = "tropical-villa-16shot"
REVEAL_SETTINGS = ("double_height_void", "stair_atrium")
OCCLUDERS = ("door_jamb", "linen_sheer", "tabletop_vessel", "tropical_leaf")
FOCUS_PULLS = ("near_to_hero", "hero_to_garden")
Vec3 = tuple[float, float, float]
Record = dict[str, Any]


def _unit(value: float) -> float:
    if not 0 <= value <= 1:
        raise ValueError("Expected a normalized position in [0, 1]")
    return value


def minimum_jerk(u: float) -> float:
    """Rest-to-rest time law with zero speed and acceleration at both ends."""
    _unit(u)
    return min(1.0, u**3 * (10 + u * (-15 + 6 * u)))


def _add(a: Vec3, b: Vec3, scale: float = 1.0) -> Vec3:
    return (a[0] + scale * b[0], a[1] + scale * b[1], a[2] + scale * b[2])


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _vector(values: Sequence[float]) -> Vec3:
    x, y, z = values
    if not all(math.isfinite(v) and not isinstance(v, bool) for v in (x, y, z)):
        raise ValueError("Camera coordinates must be finite")
    return (x, y, z)


class _Spline:
    """Non-uniform Catmull-Rom with reflected endpoints and alpha = 1/2."""

    def __init__(self, points: Sequence[Sequence[float]]) -> None:
        p = [_vector(v) for v in points]
        if len(p) < 2:
            raise ValueError("A trajectory needs at least two points")
        self.points = [_add(p[0], _add(p[0], p[1], -1)), *p, _add(p[-1], _add(p[-1], p[-2], -1))]
        self.knots = [0.0]
        for a, b in pairwise(self.points):
            step = math.sqrt(math.dist(a, b))
            if step < 1e-6:
                raise ValueError("Consecutive trajectory knots must be distinct")
            self.knots.append(self.knots[-1] + step)

    def __call__(self, u: float) -> Vec3:
        k = self.knots
        t = k[1] + _unit(u) * (k[-2] - k[1])
        i = min(bisect_right(k, t) - 1, len(k) - 3)
        p = self.points

        def mix(a: Vec3, b: Vec3, j: int, end: int) -> Vec3:
            return _add(a, _add(b, a, -1), (t - k[j]) / (k[end] - k[j]))

        a = mix(p[i - 1], p[i], i - 1, i)
        b = mix(p[i], p[i + 1], i, i + 1)
        c = mix(p[i + 1], p[i + 2], i + 1, i + 2)
        return mix(mix(a, b, i - 1, i + 1), mix(b, c, i, i + 2), i, i + 1)


def centripetal_catmull_rom(points: Sequence[Sequence[float]], u: float) -> Vec3:
    """Evaluate a 3D path at normalized knot time, before applying easing."""
    return _Spline(points)(u)


def circle_of_confusion_mm(focal_mm: float, f_stop: float, focus_m: float, object_m: float) -> float:
    """Diameter of the geometric blur disc on the sensor for a thin lens."""
    focus, obj = focus_m * 1000, object_m * 1000
    if not all(map(math.isfinite, (focal_mm, f_stop, focus, obj))) or not (
        0 < focal_mm < min(focus, obj) and f_stop > 0
    ):
        raise ValueError("Object and focus must lie beyond a positive lens focal length")
    return focal_mm**2 * abs(obj - focus) / (f_stop * obj * (focus - focal_mm))


def rack_focus_m(u: float, start_m: float, end_m: float) -> float:
    """Ease optical power in dioptres, holding focus at both ends of the shot."""
    if not all(math.isfinite(d) and d > 0 for d in (start_m, end_m)):
        raise ValueError("Focus distances must be positive")
    pull = minimum_jerk(min(1.0, max(0.0, (_unit(u) - 0.16) / 0.66)))
    return 1 / ((1 - pull) / start_m + pull / end_m)


def _basis(
    position: Vec3, target: Vec3, pitch_deg: float, roll_deg: float
) -> tuple[Vec3, Vec3, Vec3, list[float]]:
    """Camera forward, right, up and Blender WXYZ rotation for local -Z / +Y."""
    dx, dy, _ = _add(target, position, -1)
    if math.hypot(dx, dy) < 1e-6:
        raise ValueError("A two-point shot needs a horizontal sightline")
    yaw = math.atan2(-dx, dy)
    pitch, roll = math.radians(pitch_deg), math.radians(roll_deg)
    sy, cy = math.sin(yaw), math.cos(yaw)
    sp, cp = math.sin(pitch), math.cos(pitch)
    sr, cr = math.sin(roll), math.cos(roll)
    forward = (-sy * cp, cy * cp, sp)
    right = (cy * cr - sy * sp * sr, sy * cr + cy * sp * sr, -cp * sr)
    up = (cy * sr + sy * sp * cr, sy * sr - cy * sp * cr, cp * cr)
    # Rz(yaw) Rx(pi/2 + pitch) Rz(-roll), expressed as a quaternion.
    x, a, b = math.pi / 4 + pitch / 2, (yaw - roll) / 2, (yaw + roll) / 2
    rotation = [
        math.cos(x) * math.cos(a),
        math.sin(x) * math.cos(b),
        math.sin(x) * math.sin(b),
        math.cos(x) * math.sin(a),
    ]
    return forward, right, up, rotation


def sample_shot(shot: Record) -> list[Record]:
    """Bake one camera per edit with a fixed world-space occluder and garden.

    Track a stationary hero reference for parallax. Subtracting its screen
    velocity from the foreground's cancels a common image pan or lens shift.
    """
    count = shot["frame_count"]
    if type(count) is not int or not 2 <= count <= 6 * FPS:
        raise ValueError("Invalid shot frame count")
    path, aim = _Spline(shot["position_path_m"]), _Spline(shot["target_path_m"])
    lens, aperture = shot["focal_mm"], shot["f_stop"]
    fg = shot["foreground"]
    pitch, roll = shot["pitch_deg"], shot["roll_deg"]
    start, reference = path(0), aim(0)
    fwd, right, _, _ = _basis(start, reference, pitch, roll)
    # Off-axis entrance at 12% or 88% of frame width.
    near = _add(_add(start, fwd, fg["depth_m"]), right, fg["side"] * 0.38 * SENSOR_MM * fg["depth_m"] / lens)
    garden = _add(reference, fwd, 5.0)
    frames: list[Record] = []
    previous_x = 0.0
    for i in range(count):
        u = i / (count - 1)
        s = minimum_jerk(u)
        location, target = path(s), aim(s)
        fwd, right, up, rot = _basis(location, target, pitch, roll)
        if frames and sum(a * b for a, b in zip(rot, frames[-1]["rotation_quaternion"])) < 0:
            rot = [-v for v in rot]
        offsets = [_add(point, location, -1) for point in (near, target, garden, reference)]
        z = [_dot(v, fwd) for v in offsets]
        if not (0 < z[0] < z[1] < z[2] and z[3] > 0):
            raise ValueError("Expected ordered foreground, hero and garden depths")
        x = [lens * _dot(v, right) / (SENSOR_MM * d) for v, d in zip(offsets, z)]
        # Horizontal fit uses sensor width for both shift axes. The lens
        # recentres the target without pitching the camera towards it.
        shift_y = lens * _dot(offsets[1], up) / (SENSOR_MM * z[1])
        relative_x = WIDTH_PX * (x[0] - x[3])
        depths = dict(zip(("near", "hero", "garden"), z))
        pull = shot["focus_pull"]
        if pull not in FOCUS_PULLS:
            raise ValueError("Unsupported focus pull")
        focus = rack_focus_m(u, z[0], z[1]) if pull == FOCUS_PULLS[0] else rack_focus_m(u, z[1], z[2])
        frames.append(
            {
                "frame": i + 1,
                "location": list(location),
                "target_m": list(target),
                "rotation_quaternion": rot,
                "shift_x": x[1],
                "shift_y": shift_y,
                "focus_distance": focus,
                "depth_m": depths,
                "coc_mm": {k: circle_of_confusion_mm(lens, aperture, focus, d) for k, d in depths.items()},
                "foreground_x_px": WIDTH_PX * (0.5 + x[0] - x[1]),
                "parallax_px_s": (relative_x - previous_x) * FPS if i else 0.0,
                "speed_m_s": math.dist(location, frames[-1]["location"]) * FPS if i else 0.0,
            }
        )
        previous_x = relative_x
    return frames


def trajectory_metrics(points: Sequence[Sequence[float]]) -> Record:
    """Frame-derived travel, tangent turns and changes in curvature at 24 fps."""
    p = [_vector(q) for q in points]
    if len(p) < 2:
        raise ValueError("At least two samples are required")
    steps = [_add(b, a, -1) for a, b in pairwise(p)]
    lengths = [math.hypot(*v) for v in steps]
    # Skip sub-micrometre start/end steps where a direction is ill-defined.
    tangents = [tuple(x / d for x in v) for v, d in zip(steps, lengths) if d > 1e-6]
    turns = [_add(b, a, -1) for a, b in pairwise(tangents)]
    return {
        "mean_speed_m_s": sum(lengths) * FPS / len(lengths),
        "peak_speed_m_s": max(lengths) * FPS,
        "turn_deg": max((math.degrees(2 * math.asin(min(1, math.hypot(*v) / 2))) for v in turns), default=0),
        "turn_change_deg": max((math.degrees(math.dist(a, b)) for a, b in pairwise(turns)), default=0),
    }


def fan_metrics(rpm: float, blades: int, shutter: float = 0.5, fps: int = FPS) -> Record:
    """Unwrapped angular speed and sampling relative to the blade symmetry."""
    if not all(math.isfinite(v) for v in (rpm, shutter, fps)):
        raise ValueError("Rotor measurements must be finite")
    if not (fps > 0 and type(blades) is int and blades in (3, 4, 5)):
        raise ValueError("Expected a positive frame rate and 3, 4 or 5 blades")
    step, period = rpm * 6 / fps, 360 / blades
    return {
        "degrees_per_second": rpm * 6,
        "step_deg": step,
        "sweep_deg": abs(step) * shutter,
        "blade_period_deg": period,
        "alias": abs(step) >= period / 2,
        "apparent_step_deg": (step + period / 2) % period - period / 2,
    }


def breeze_frequencies_hz(base_hz: float) -> list[float]:
    """The three pairwise irrational ratios use square-free radicands."""
    if not math.isfinite(base_hz) or base_hz <= 0:
        raise ValueError("Breeze frequency must be positive")
    return [base_hz * math.sqrt(n) for n in (1, 2, 5)]


def drapery_displacement_mm(drapery: Record, time_s: float, drop: float, phase: float = 0) -> tuple[float, float]:
    """Return sheer and blackout motion at normalized distance below the track."""
    h = _unit(drop)
    wave = sum(
        w * math.cos(math.tau * f * time_s + phase + (1 - h) * (i + 1))
        for i, (f, w) in enumerate(zip(drapery["frequencies_hz"], (0.62, 0.26, 0.12), strict=True))
    )
    envelope = h**1.5 * math.exp(-0.45 * (1 - h))
    sheer = drapery["top_drift_mm"] * (1 - h) + drapery["hem_sway_mm"] * wave * envelope
    return sheer, drapery["blackout_sway_mm"] * h * math.cos(time_s)


def foliage_displacement_mm(
    foliage: Record, layer: str, time_s: float, height: float, position_m: tuple[float, float]
) -> float:
    """Sway from a pinned base with a travelling spatial phase k dot position."""
    h = _unit(height)
    hz = {"canopy": 0.17, "frond": 0.29, "fern": 0.43}[layer]
    phase = sum(k * x for k, x in zip(foliage["wave_vector_rad_m"], position_m, strict=True))
    return foliage["trunk_drift_mm"] + foliage[layer + "_mm"] * h**1.6 * math.sin(math.tau * hz * time_s + phase)


def default_motion() -> Record:
    return {
        "fan": {
            "rpm": 46,
            "blades": 4,
            "rotor_keys_deg": [[1, 0], [FPS + 1, 276]],
            "interpolation": "LINEAR",
            "extrapolation": "LINEAR",
            "downrod_wobble_mm": 0,
            "canopy_wobble_mm": 0,
        },
        "drapery": {
            "hem_sway_mm": 22,
            "top_drift_mm": 0,
            "blackout_sway_mm": 0,
            "frequencies_hz": breeze_frequencies_hz(0.21),
        },
        "foliage": {
            "trunk_drift_mm": 0,
            "canopy_mm": 16,
            "frond_mm": 8,
            "fern_mm": 5,
            "wave_vector_rad_m": [0.8, 0.53],
        },
    }


def default_audio() -> Record:
    return {
        "instrumental_lufs": -16.0,
        "ambient_lufs": -26.0,
        "true_peak_dbtp": -1.5,
        "subtitles": False,
        "voiceover": False,
    }


def build_edl(shots: Sequence[Record]) -> Record:
    """Give each fourth cut a longer, warm-black dip between spatial chapters."""
    if not shots:
        raise ValueError("An edit needs at least one shot")
    clips = []
    stop = 0
    for i, shot in enumerate(shots):
        transition = "cut" if not i else "dip_to_warm_black" if i % 4 == 0 else "xfade"
        overlap = 0 if not i else 18 if i % 4 == 0 else 12
        start = stop - overlap
        stop = start + shot["frame_count"]
        clips.append(
            {
                "shot": shot["id"],
                "start_frame": start,
                "end_frame_exclusive": stop,
                "transition": transition,
                "overlap_frames": overlap,
            }
        )
    return {"clips": clips, "total_frames": stop, "duration_s": stop / FPS}


def build_video_command(edl: Record) -> list[str]:
    """Build an argv list for equal-size, full-length, 24 fps camera plates."""
    if not edl["clips"]:
        raise ValueError("An edit needs at least one clip")
    args = ["ffmpeg", "-nostdin", "-filter_complex_threads", "1"]
    graph = []
    for i, clip in enumerate(edl["clips"]):
        args.extend(["-i", f"shot-{i + 1:02d}.mov"])
        length = clip["end_frame_exclusive"] - clip["start_frame"]
        graph.append(f"[{i}:v:0]fps={FPS},trim=end_frame={length},settb=1/{FPS},setpts=N,format=gbrp[s{i}]")
    current = "s0"
    for i, clip in enumerate(edl["clips"][1:], 1):
        effect = "fade"
        if clip["transition"] == "dip_to_warm_black":
            # In planar G/B/R, pass through #100b08 when P = 1/2. FFmpeg's
            # xfade progress decreases from 1 (outgoing) to 0 (incoming).
            effect = (
                "custom:expr='A*max(2*P-1,0)+B*max(1-2*P,0)"
                "+if(eq(PLANE,0),11,if(eq(PLANE,1),8,16))*(1-abs(2*P-1))'"
            )
        duration = clip["overlap_frames"] / FPS
        offset = clip["start_frame"] / FPS
        graph.append(
            f"[{current}][s{i}]xfade=transition={effect}:duration={duration:.9f}:offset={offset:.9f}[v{i}]"
        )
        current = f"v{i}"
    return [
        *args,
        "-filter_complex",
        ";".join(graph),
        "-map",
        f"[{current}]",
        "-an",
        "-sn",
        "-frames:v",
        str(edl["total_frames"]),
        "-c:v",
        "ffv1",
        "walkthrough.mkv",
    ]


def build_audio_command(audio: Record, total_frames: int) -> list[str]:
    """EBU R128 metering with project-specific, independent stem targets.

    Preserve the stem balance when mixing. Limit the sum at 4x the delivery
    rate with 0.2 dB of resampling headroom, then meter the final 48 kHz bed.
    The command produces a new PCM file only when run by the operator.
    """
    if type(total_frames) is not int or total_frames < 1:
        raise ValueError("Audio requires a positive film length in frames")
    samples = total_frames * (48000 // FPS)
    peak = audio["true_peak_dbtp"]
    graph = []
    for i, stem in enumerate(("instrumental", "ambient")):
        target = audio[stem + "_lufs"]
        graph.append(
            f"[{i}:a:0]aformat=sample_rates=48000:channel_layouts=stereo,atrim=end_sample={samples},"
            f"asetpts=PTS-STARTPTS,loudnorm=I={target:.2f}:TP={peak:.2f}:LRA=11:linear=false:"
            f"print_format=json,aresample=192000[{stem}]"
        )
    limit = 10 ** ((peak - 0.2) / 20)
    graph.append(
        f"[instrumental][ambient]amix=inputs=2:duration=longest:normalize=0,"
        f"alimiter=limit={limit:.9f}:level=0:latency=1,aresample=48000,apad,atrim=end_sample={samples},"
        "ebur128=peak=true[bed]"
    )
    return [
        "ffmpeg",
        "-nostdin",
        "-i",
        "instrumental.wav",
        "-i",
        "ambience.wav",
        "-filter_complex",
        ";".join(graph),
        "-map",
        "[bed]",
        "-vn",
        "-sn",
        "-c:a",
        "pcm_s24le",
        "bed.wav",
    ]


# Original Z-up courtyard villa blocking. The two ends of each path are
# eye-level slider marks, independent of the elevation of the framed subject.
# name, frame count, lens, x, y, aim x, aim y, aim z, foreground depth
_MARKS = (
    ("Arrival court", 132, 32, 2.2, 0.9, 2.6, 5.5, 1.55, 1.19),
    ("Timber threshold", 96, 65, 3.8, 2.6, 4.3, 4.6, 1.12, 0.79),
    ("Living gallery", 138, 35, 5.2, 2.3, 7.7, 7.4, 1.42, 1.08),
    ("Linen in light", 102, 75, 7.8, 3.5, 8.3, 6.6, 1.36, 0.86),
    ("Dining terrace", 120, 38, 9.1, 2.2, 10.9, 6.4, 1.34, 1.17),
    ("Clay and grain", 90, 85, 11.7, 3.6, 11.3, 5.8, 1.05, 0.74),
    ("Garden kitchen", 126, 34, 14.0, 2.1, 14.4, 6.5, 1.46, 1.11),
    ("Stone edge", 108, 55, 15.4, 5.4, 13.9, 6.6, 1.08, 0.92),
    ("Stair atrium", 144, 30, 1.8, 5.4, 2.8, 9.8, 2.21, 1.21),
    ("Handrail", 84, 70, 3.7, 6.9, 2.3, 8.4, 1.1, 0.93),
    ("Double-height void", 132, 36, 4.9, 6.3, 5.8, 10.4, 2.15, 1.13),
    ("Palm shadow", 114, 60, 6.7, 7.9, 7.8, 9.8, 1.59, 0.81),
    ("Pool pavilion", 114, 33, 8.9, 6.7, 10.3, 10.9, 1.35, 1.08),
    ("Waterline", 96, 80, 11.1, 7.4, 11.7, 10.8, 0.76, 0.98),
    ("Shaded veranda", 138, 35, 13.6, 7.1, 14.0, 11.0, 1.63, 1.2),
    ("Fern at dusk", 120, 65, 15.5, 8.4, 14.7, 10.2, 1.03, 0.87),
)


def _slider_path(
    start: Vec3, facing: tuple[float, float], side: int, length: float, rise: float = 0
) -> list[list[float]]:
    """Three slider marks with a shallow forward arc at the midpoint."""
    x, y, z = start
    dx, dy = facing
    return [
        [x + side * dy * length * t + dx * bend, y - side * dx * length * t + dy * bend, z + rise * t]
        for t, bend in ((0, 0), (0.5, 0.035 * length), (1, 0))
    ]


def _villa_shots() -> list[Record]:
    shots = []
    for i, (name, count, lens, x, y, tx, ty, height, near) in enumerate(_MARKS):
        wide = i % 2 == 0
        setting = {8: "stair_atrium", 10: "double_height_void"}.get(i, "eye_level")
        reveal = setting in REVEAL_SETTINGS
        eye = (1.32, 1.19, 1.38, 1.24)[i % 4]
        distance = math.hypot(tx - x, ty - y)
        dx, dy = (tx - x) / distance, (ty - y) / distance
        side = 1 if i % 4 in (0, 3) else -1
        travel = (0.14 if wide else 0.13) * (count - 1) / FPS

        shots.append(
            {
                "id": f"S{i + 1:02d}",
                "name": name,
                "kind": "wide" if wide else "detail",
                "setting": setting,
                "frame_count": count,
                "focal_mm": lens,
                "f_stop": 2.8 if wide else 2.0,
                "position_path_m": _slider_path((x, y, eye), (dx, dy), side, travel),
                "target_path_m": _slider_path(
                    (tx, ty, height), (dx, dy), side, travel * (0.48 if wide else 0.76), 0.48 if reveal else 0.03
                ),
                "pitch_deg": 12 if reveal else 0,
                "roll_deg": 0,
                "allow_vertical_reveal": reveal,
                "foreground": {"kind": OCCLUDERS[(i + i // 4) % 4], "depth_m": near, "side": side},
                "focus_pull": FOCUS_PULLS[(i + i // 2) % 2],
            }
        )
    return shots


def plan_walkthrough(preset: str = PRESET) -> Record:
    """Build a serializable, frame-accurate camera rig with its edit and audio bed."""
    if preset != PRESET:
        raise ValueError(f"Unknown walkthrough preset {preset!r}")
    shots = _villa_shots()
    for shot in shots:
        shot["frames"] = sample_shot(shot)
    edl = build_edl(shots)
    audio = default_audio()
    return {
        "preset": preset,
        "fps": FPS,
        "shutter": 0.5,
        "use_motion_blur": True,
        "sensor_fit": "HORIZONTAL",
        "sensor_width_mm": SENSOR_MM,
        "resolution": [WIDTH_PX, 2160],
        "shots": shots,
        "edl": edl,
        "motion": default_motion(),
        "audio": audio,
        "video_command": build_video_command(edl),
        "audio_command": build_audio_command(audio, edl["total_frames"]),
    }


def apply_blender_shot(scene: Any, rig: Record, shot_id: str) -> Any:
    """Create a camera in a Blender 5.2 scene for one plate, without rendering.

    The operator chooses the scene. Nothing is deleted. No FFmpeg command in
    the input is executed. Load the other shots into separate scenes or files.
    """
    import bpy  # type: ignore

    shot = next((s for s in rig["shots"] if s["id"] == shot_id), None)
    if shot is None:
        raise ValueError(f"Unknown shot {shot_id!r}")
    data = bpy.data.cameras.new(shot_id)
    camera = bpy.data.objects.new(shot_id, data)
    scene.collection.objects.link(camera)
    scene.camera = camera
    scene.frame_start, scene.frame_end = 1, shot["frame_count"]
    settings = scene.render
    settings.fps, settings.fps_base = rig["fps"], 1
    settings.resolution_x, settings.resolution_y = rig["resolution"]
    settings.pixel_aspect_x = settings.pixel_aspect_y = 1
    settings.resolution_percentage = 100
    settings.use_motion_blur, settings.motion_blur_shutter = rig["use_motion_blur"], rig["shutter"]
    data.sensor_fit, data.sensor_width, data.lens = rig["sensor_fit"], rig["sensor_width_mm"], shot["focal_mm"]
    data.dof.use_dof, data.dof.aperture_fstop = True, shot["f_stop"]
    camera.rotation_mode = "QUATERNION"
    for key in shot["frames"]:
        camera.location, camera.rotation_quaternion = key["location"], key["rotation_quaternion"]
        data.shift_x, data.shift_y, data.dof.focus_distance = key["shift_x"], key["shift_y"], key["focus_distance"]
        for owner, prop in (
            (camera, "location"),
            (camera, "rotation_quaternion"),
            (data, "shift_x"),
            (data, "shift_y"),
            (data, "dof.focus_distance"),
        ):
            owner.keyframe_insert(data_path=prop, frame=key["frame"])
    # The time law has already been baked. Avoid a second layer of easing.
    for owner in (camera, data):
        for layer in owner.animation_data.action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for point in curve.keyframe_points:
                            point.interpolation = "LINEAR"
    scene.frame_set(1)
    return camera


def export_walkthrough_svg(rig: Record, path: str | Path) -> str:
    """Write a vector blocking sheet and overlap-aware edit strip."""
    edl = rig["edl"]
    out = [
        (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1260 816" width="1260" height="816" '
            'font-family="Arial,sans-serif" fill="#151b20">'
        ),
        "<title>ArchLux · Tropical villa camera blocking and edit</title>",
        (
            '<defs><pattern id="grid" width="44" height="44" patternUnits="userSpaceOnUse" x="36" y="134">'
            '<path d="M44 0H0V44" fill="none" stroke="#dae1df"/></pattern></defs>'
        ),
        '<rect width="1260" height="816" fill="white"/>',
        '<text x="36" y="52" font-size="30" font-weight="bold">Tropical villa / Camera blocking</text>',
        (
            f'<text x="1224" y="50" text-anchor="end" font-size="16">ArchLux · {rig["fps"]} fps · '
            f"{edl['total_frames']} frames · {edl['duration_s']:g} s</text>"
        ),
        '<path d="M36 76H1224M36 685H1224" stroke="#151b20"/>',
        '<text x="36" y="110" font-size="14">01   /   SLIDER PATHS    ·    1 m GRID</text>',
        '<text x="483" y="110" fill="#c54123" font-size="14">WIDE GLIDE</text>',
        '<text x="612" y="110" fill="#146969" font-size="14">TACTILE DETAIL</text>',
        '<rect x="36" y="134" width="748" height="528" fill="url(#grid)" stroke="#ccd4d2"/>',
        (
            '<g font-size="13"><text x="818" y="110">02   /   SHOT</text><text x="1034" y="110">LENS</text>'
            '<text x="1103" y="110">SEC</text><text x="1173" y="110">IN</text></g>'
        ),
        '<text x="36" y="712" font-size="14">03   /   EDIT     ·     12 FRAME CROSSFADE     /     18 FRAME WARM DIP</text>',
    ]

    def xy(v):
        return f"{36 + v[0] * 44:.2f},{662 - v[1] * 44:.2f}"

    for i, (shot, clip) in enumerate(zip(rig["shots"], edl["clips"], strict=True)):
        colour = "#c54123" if shot["kind"] == "wide" else "#146969"
        frames = shot["frames"]
        track = " ".join(xy(f["location"]) for f in frames)
        first = frames[0]
        label = escape(shot["id"])
        y = 156 + i * 32
        start = 36 + 1188 * clip["start_frame"] / edl["total_frames"]
        width = 1188 * shot["frame_count"] / edl["total_frames"]
        out.extend(
            [
                f'<g fill="{colour}"><title>{label} · {escape(shot["name"])}</title>',
                (
                    f'<path d="M{xy(first["location"])} L{xy(first["target_m"])}" stroke="{colour}" '
                    'stroke-dasharray="4 4" opacity=".55" fill="none"/>'
                ),
                f'<polyline points="{track}" stroke="{colour}" stroke-width="5" stroke-linecap="round" fill="none"/>',
                (
                    f'<g transform="translate({xy(first["location"])})"><circle r="4"/>'
                    f'<text y="19" font-size="12" text-anchor="middle" font-weight="bold">{label}</text></g>'
                ),
                (
                    f'<g transform="translate(0,{y})" font-size="14"><path d="M818 9H1224" stroke="#dde3e2"/>'
                    f'<text x="818" font-weight="bold">{label}</text><text x="858" fill="#181818">{escape(shot["name"])}</text>'
                    f'<text x="1034">{shot["focal_mm"]} mm</text><text x="1103">{shot["frame_count"] / FPS:g}</text>'
                    f'<text x="1173">{clip["start_frame"]}</text></g>'
                ),
                (
                    f'<g transform="translate({start:.2f},{727 + 30 * (i % 2)})">'
                    f'<rect width="{width:.2f}" height="27"/><text x="7" y="18" fill="white" font-size="12">{label}</text></g></g>'
                ),
            ]
        )
    svg = "\n".join([*out, "</svg>"])
    dst = Path(path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(svg, encoding="utf-8")
    return svg
