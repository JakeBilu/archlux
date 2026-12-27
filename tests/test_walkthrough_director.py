"""Camera, micro-motion, audio, edit and offline browser contracts for G30–G31."""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from copy import deepcopy
from itertools import pairwise
from pathlib import Path
from xml.etree import ElementTree

import pytest

from archlux import __version__
from archlux.cli import main
from archlux.lint_gate import (
    G30_WALKTHROUGH_PARALLAX_AND_2PT_VERTICALS,
    G31_HARMONIC_MICRO_MOTION_AND_AUDIO_LUFS,
    ArchLuxGateError,
)
from archlux.lint_gate import lint_harmonic_micro_motion_and_audio_lufs as motion_gate
from archlux.lint_gate import lint_walkthrough_parallax_and_2pt_verticals as camera_gate
from archlux.walkthrough_director import (
    FPS,
    PRESET,
    breeze_frequencies_hz,
    build_audio_command,
    build_edl,
    build_video_command,
    centripetal_catmull_rom,
    circle_of_confusion_mm,
    drapery_displacement_mm,
    export_walkthrough_svg,
    fan_metrics,
    foliage_displacement_mm,
    minimum_jerk,
    plan_walkthrough,
    rack_focus_m,
    sample_shot,
    trajectory_metrics,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def reference():
    return plan_walkthrough()


@pytest.fixture
def rig(reference):
    return deepcopy(reference)


def targets(report):
    return {v.target.split(":")[0] for v in report.violations}


def test_minimum_jerk_end_conditions_symmetry_and_domain():
    assert [minimum_jerk(u) for u in (0, 0.5, 1)] == [0, 0.5, 1]
    for u in (0.03, 0.19, 0.55, 0.83):
        assert minimum_jerk(u) + minimum_jerk(1 - u) == pytest.approx(1)
    h = 1e-5
    assert minimum_jerk(h) / h < 1e-8
    assert (minimum_jerk(2 * h) - 2 * minimum_jerk(h)) / h**2 < 0.001
    with pytest.raises(ValueError):
        minimum_jerk(1.1)


def test_centripetal_knots_use_square_root_of_chord_length():
    knots = [(0, 0, 1), (1, 0, 1), (1, 4, 1)]
    # Knot parameter distances 1 and 2 distinguish alpha=1/2 from uniform.
    assert centripetal_catmull_rom(knots, 0) == pytest.approx(knots[0])
    assert centripetal_catmull_rom(knots, 1 / 3) == pytest.approx(knots[1])
    assert centripetal_catmull_rom(knots, 1) == pytest.approx(knots[2])
    x, y, z = centripetal_catmull_rom(knots, 1 / 6)
    assert x > 0.5 and y < 0 and z == 1
    assert centripetal_catmull_rom(knots[:2], 0.4) == pytest.approx((0.4, 0, 1))
    for invalid in ([], knots[:1], [knots[0], knots[0]], [(0, float("nan"), 1), knots[0]]):
        with pytest.raises(ValueError):
            centripetal_catmull_rom(invalid, 0.5)


def test_thin_lens_disc_and_rack_pull_use_mm_and_dioptres():
    assert circle_of_confusion_mm(50, 2, 2, 2) == 0
    assert circle_of_confusion_mm(50, 2, 2, 1) == pytest.approx(2500 / (2 * 1950))
    assert circle_of_confusion_mm(50, 4, 2, 1) == pytest.approx(2500 / (4 * 1950))
    assert rack_focus_m(0.49, 1, 4) == pytest.approx(1.6)
    assert rack_focus_m(0.1, 1, 4) == 1
    assert rack_focus_m(0.9, 1, 4) == 4
    with pytest.raises(ValueError):
        circle_of_confusion_mm(50, 1.8, 0.05, 2)
    with pytest.raises(ValueError):
        rack_focus_m(0.5, 0, 2)


def test_deterministic_16_shot_rig_has_correct_physical_bands(reference):
    assert reference == plan_walkthrough(PRESET)
    with pytest.raises(ValueError):
        plan_walkthrough("other")
    assert reference["shutter"] / reference["fps"] == pytest.approx(1 / 48)
    assert len(reference["shots"]) == 16
    reveals = set()
    for i, s in enumerate(reference["shots"]):
        frames = s["frames"]
        assert len(frames) == s["frame_count"]
        assert [v["frame"] for v in frames] == list(range(1, len(frames) + 1))
        assert (s["kind"], i % 2) in {("wide", 0), ("detail", 1)}
        if i % 2 == 0:
            assert 30 <= s["focal_mm"] <= 38 and 4.5 <= len(frames) / FPS <= 6
        else:
            assert 55 <= s["focal_mm"] <= 85 and 3.5 <= len(frames) / FPS <= 5
        if s["allow_vertical_reveal"]:
            reveals.add(s["setting"])
            assert 1 < abs(s["pitch_deg"]) <= 16
        else:
            assert s["pitch_deg"] == s["roll_deg"] == 0
        assert 1.8 <= s["f_stop"] <= 2.8
        assert 0.12 <= sum(f["speed_m_s"] for f in frames) / (len(frames) - 1) <= 0.28
        assert max(f["speed_m_s"] for f in frames) <= 0.28
        assert all(0.45 <= f["depth_m"]["near"] <= 1.35 for f in frames)
        assert max(abs(f["parallax_px_s"]) for f in frames) > 100
        assert all(math.hypot(*f["rotation_quaternion"]) == pytest.approx(1) for f in frames)
        start, end = s["focus_pull"].split("_to_")
        assert frames[0]["coc_mm"][start] == pytest.approx(0)
        assert frames[-1]["coc_mm"][end] == pytest.approx(0)
        assert frames[0]["coc_mm"][end] > 0 and frames[-1]["coc_mm"][start] > 0
    assert reveals == {"double_height_void", "stair_atrium"}


def test_parallel_slider_parallax_and_vertical_shift_match_projection(rig):
    s = rig["shots"][0]
    s.update(
        position_path_m=[[0, 0, 1.2], [0.7, 0, 1.2]],
        target_path_m=[[0, 4, 1.6], [0.7, 4, 1.6]],
        focal_mm=36,
        foreground={"kind": "door_jamb", "side": 1, "depth_m": 1},
    )
    frames = sample_shot(s)
    for f in frames:
        assert f["shift_x"] == pytest.approx(0)
        assert f["shift_y"] == pytest.approx(0.1)
        # A lateral move subtracts more screen pixels from a 1 m jamb than
        # from the stationary 4 m reference. The sensor spans 3840 pixels.
        assert f["parallax_px_s"] == pytest.approx(-3840 * f["speed_m_s"] * (1 - 1 / 4), abs=1e-8)
    s["target_path_m"] = [[-0.001, -4, 1.5], [0.701, -4, 1.5]]
    keys = sample_shot(s)
    assert all(math.dist(a["rotation_quaternion"], b["rotation_quaternion"]) < 0.01 for a, b in pairwise(keys))


def test_edit_list_counts_each_crossfade_once(reference):
    edl = reference["edl"]
    assert edl["duration_s"] == 69 and edl["total_frames"] == 1656
    assert edl["clips"][0]["start_frame"] == 0
    assert edl["clips"][-1]["end_frame_exclusive"] == 1656
    for i, (clip, shot) in enumerate(zip(edl["clips"], reference["shots"], strict=True)):
        assert clip["shot"] == shot["id"]
        assert clip["end_frame_exclusive"] - clip["start_frame"] == shot["frame_count"]
        if i:
            assert clip["start_frame"] == edl["clips"][i - 1]["end_frame_exclusive"] - clip["overlap_frames"]
            assert clip["overlap_frames"] == (18 if i % 4 == 0 else 12)
    graph = reference["video_command"]
    filters = graph[graph.index("-filter_complex") + 1]
    assert filters.count("xfade=transition=fade:") == 12
    assert filters.count("xfade=transition=custom:") == 3


def test_gate_reports_and_path_round_trip(reference, tmp_path):
    path = tmp_path / "saved.json"
    path.write_text(json.dumps(reference, allow_nan=False))
    g30 = camera_gate(path)
    g31 = motion_gate(path)
    assert g30.passed and g30.checks_run == [G30_WALKTHROUGH_PARALLAX_AND_2PT_VERTICALS]
    assert g31.passed and g31.checks_run == [G31_HARMONIC_MICRO_MOTION_AND_AUDIO_LUFS]
    assert g30.summary["shot_count"] == 16
    assert g31.summary["fan"]["sweep_deg"] == 5.75


def test_g30_finds_independent_lens_height_timing_and_exposure_faults(rig):
    s, detail = rig["shots"][:2]
    rig.update(fps=25, shutter=0.44, use_motion_blur=False)
    s.update(pitch_deg=-1.01, roll_deg=0.251, focal_mm=29, f_stop=2.81)
    s["position_path_m"][0][2] = 1.14
    s["foreground"].update(side=0, kind="missing")
    s["frames"] = sample_shot(s)
    detail.update(kind="wide")
    rig["edl"]["clips"][1]["start_frame"] += 1
    with pytest.raises(ArchLuxGateError) as exc:
        camera_gate(rig)
    assert {
        "fps",
        "shutter",
        "pitch_deg",
        "roll_deg",
        "focal_mm",
        "f_stop",
        "eye_level",
        "foreground",
        "cadence",
        "duration",
        "edl",
    } <= targets(exc.value.report)


def test_g30_recomputes_spikes_and_turns_despite_forged_speed_telemetry(rig):
    frames = rig["shots"][0]["frames"]
    frames[55]["location"][0] += 0.08
    frames[55]["target_m"][1] -= 0.1
    frames[55]["speed_m_s"] = 0.14
    report = camera_gate(rig, strict=False)
    assert {"speed_spike", "camera_curvature", "target_curvature", "camera_bake"} <= targets(report)
    assert report.summary["peak_speed_m_s"] > 0.45
    # A right angle at a low speed independently trips the curvature check.
    m = trajectory_metrics([[0, 0, 1], [0.005, 0, 1], [0.005, 0.005, 1]])
    assert m["peak_speed_m_s"] < 0.45 and m["turn_deg"] == pytest.approx(90)


def test_g30_rejects_unapproved_atrium_bypass_and_pitch_over_limit(rig):
    first, atrium = rig["shots"][0], rig["shots"][8]
    first.update(allow_vertical_reveal=True, pitch_deg=3)
    atrium["pitch_deg"] = 16.01
    report = camera_gate(rig, strict=False)
    assert {"vertical_reveal:S01", "pitch_deg:S01", "pitch_deg:S09"} <= {v.target for v in report.violations}


def test_g30_accepts_exact_edge_values_with_rebaked_keys(rig):
    rig["shutter"] = 0.55
    for shot in [rig["shots"][0], rig["shots"][8]]:
        shot.update(roll_deg=-0.25, pitch_deg=16 if shot["allow_vertical_reveal"] else -1)
        shot["frames"] = sample_shot(shot)
    assert camera_gate(rig).passed


def test_g30_rejects_flat_parallax_forged_optics_and_stale_ffmpeg(rig):
    for key in rig["shots"][1]["frames"]:
        key["parallax_px_s"] = 0
    rig["shots"][2]["frames"][9]["depth_m"]["near"] = 0.41
    rig["shots"][3]["frames"][44]["shift_y"] += 0.05
    rig["shots"][4]["frames"][4]["rotation_quaternion"][0] += 0.01
    rig["shots"][5]["frames"][6]["coc_mm"]["hero"] += 0.1
    rig["video_command"][-1] = "stale.mkv"
    report = camera_gate(rig, strict=False)
    assert {"parallax", "near_plane", "camera_bake", "edl"} <= targets(report)
    assert sum(v.target.startswith("camera_bake:") for v in report.violations) == 5


@pytest.mark.parametrize("blades", [3, 4, 5])
def test_blade_symmetry_is_sampled_independently_from_shutter(blades):
    f = fan_metrics(46, blades)
    assert f["degrees_per_second"] == 276
    assert f["sweep_deg"] == 5.75 and f["step_deg"] == 11.5
    assert not f["alias"]
    limit = 60 * FPS / (2 * blades)
    assert not fan_metrics(limit - 0.001, blades)["alias"]
    assert fan_metrics(limit, blades, shutter=0.1)["alias"]
    assert fan_metrics(limit + 1, blades)["apparent_step_deg"] < 0
    with pytest.raises(ValueError):
        fan_metrics(46, 6)


def test_g31_catches_rotor_key_easing_strobe_and_mount_wobble(rig):
    fan = rig["motion"]["fan"]
    fan.update(rpm=190, blades=4, downrod_wobble_mm=0.1, canopy_wobble_mm=0.2, extrapolation="CONSTANT")
    with pytest.raises(ArchLuxGateError) as exc:
        motion_gate(rig)
    assert {"fan_alias", "rpm", "rotor_velocity", "downrod_wobble_mm", "canopy_wobble_mm"} <= targets(
        exc.value.report
    )
    fan.update(rpm=46, extrapolation="LINEAR", rotor_keys_deg=[[1, 0], [13, 126], [25, 276]])
    assert "rotor_velocity" in targets(motion_gate(rig, strict=False))


def test_sheer_pin_damping_blackout_and_irrational_breeze(reference):
    d = reference["motion"]["drapery"]
    base, b, c = breeze_frequencies_hz(0.21)
    assert (b / base, c / base) == pytest.approx((math.sqrt(2), math.sqrt(5)))
    assert drapery_displacement_mm(d, 0, 1) == pytest.approx((22, 0))
    assert abs(drapery_displacement_mm(d, 1 / base, 1)[0]) < 21
    for i in range(120):
        assert drapery_displacement_mm(d, i / 24, 0) == (0, 0)
        half, blackout = drapery_displacement_mm(d, i / 24, 0.5)
        assert abs(half) < 22 * 0.5**1.5 and blackout == 0


@pytest.mark.parametrize("layer", ["canopy", "frond", "fern"])
def test_foliage_root_height_and_spatial_phase(reference, layer):
    f = reference["motion"]["foliage"]
    assert foliage_displacement_mm(f, layer, 0.37, 0, (3, 8)) == 0
    peak_at = (math.pi / 2 / f["wave_vector_rad_m"][0], 0)
    assert foliage_displacement_mm(f, layer, 0, 1, peak_at) == pytest.approx(f[layer + "_mm"])
    assert foliage_displacement_mm(f, layer, 0, 0.5, peak_at) == pytest.approx(f[layer + "_mm"] * 0.5**1.6)
    assert foliage_displacement_mm(f, layer, 0, 1, (0, 0)) == 0


def test_g31_flags_fabric_and_plant_violations_independently(rig):
    rig["motion"]["drapery"].update(
        top_drift_mm=0.01, blackout_sway_mm=0.51, hem_sway_mm=29, frequencies_hz=[0.22, 0.44, 0.66]
    )
    rig["motion"]["foliage"].update(
        trunk_drift_mm=0.02, canopy_mm=7.9, frond_mm=12.01, fern_mm=2.99, wave_vector_rad_m=[0, 0]
    )
    assert {
        "top_drift_mm",
        "blackout_sway_mm",
        "hem_sway_mm",
        "frequencies_hz",
        "trunk_drift_mm",
        "root_pin",
        "canopy_mm",
        "frond_mm",
        "fern_mm",
        "spatial_phase",
    } <= targets(motion_gate(rig, strict=False))


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("instrumental_lufs", -17.01),
        ("instrumental_lufs", -14.99),
        ("ambient_lufs", -28.01),
        ("ambient_lufs", -23.99),
        ("true_peak_dbtp", -1.49),
        ("voiceover", True),
        ("subtitles", True),
    ],
)
def test_g31_rejects_bad_audio_even_with_matching_command(rig, key, bad):
    rig["audio"][key] = bad
    rig["audio_command"] = build_audio_command(rig["audio"], rig["edl"]["total_frames"])
    assert targets(motion_gate(rig, strict=False)) == {key}


def test_g31_accepts_boundaries_and_rejects_a_stale_mix(rig):
    rig["audio"].update(instrumental_lufs=-15, ambient_lufs=-28, true_peak_dbtp=-2)
    rig["motion"]["drapery"].update(hem_sway_mm=12, blackout_sway_mm=0.5)
    assert targets(motion_gate(rig, strict=False)) == {"audio_command"}
    rig["audio_command"] = build_audio_command(rig["audio"], rig["edl"]["total_frames"])
    assert motion_gate(rig).passed


@pytest.mark.parametrize("gate", [camera_gate, motion_gate])
def test_missing_nonfinite_and_invalid_rigs_fail_closed(rig, gate, tmp_path):
    for value in ([], {}, None, tmp_path / "absent.json"):
        assert gate(value, strict=False).summary["verdict"] == "FAIL"
        with pytest.raises(ArchLuxGateError):
            gate(value)
    for invalid in (True, "0.5", float("nan"), float("inf")):
        rig["shutter"] = invalid
        report = gate(rig, strict=False)
        assert not report.passed
        json.dumps(report.to_dict(), allow_nan=False)
    del rig["shutter"]
    assert not gate(rig, strict=False).passed


def test_cli_writes_rig_and_svg_then_rechecks_edited_export(tmp_path, capsys):
    rig_path = tmp_path / "nested" / "film.json"
    svg_path = tmp_path / "nested" / "blocking.svg"
    assert (
        main(
            [
                "plan-walkthrough",
                "--preset",
                PRESET,
                "--lint",
                "--out-json",
                str(rig_path),
                "--out-svg",
                str(svg_path),
            ]
        )
        == 0
    )
    out = json.loads(capsys.readouterr().out)
    assert out["verdict"] == "PASS" and out["passed"] and out["shot_count"] == 16
    assert all(g["violation_count"] == 0 for g in out["gates"])
    root = ElementTree.parse(svg_path).getroot()
    assert len(root.findall(".//{*}polyline")) == 16
    assert "WARM DIP" in svg_path.read_text()
    assert main(["plan-walkthrough", "--input", str(rig_path), "--lint"]) == 0
    assert json.loads(capsys.readouterr().out)["total_frames"] == 1656
    data = json.loads(rig_path.read_text())
    data["shots"][1]["roll_deg"] = 2
    data["motion"]["fan"]["rpm"] = 270
    rig_path.write_text(json.dumps(data))
    blocked = tmp_path / "blocked.svg"
    assert main(["plan-walkthrough", "--input", str(rig_path), "--out-svg", str(blocked), "--lint"]) == 1
    failure = json.loads(capsys.readouterr().out)
    assert failure["verdict"] == "FAIL" and all(not g["passed"] for g in failure["gates"])
    assert not blocked.exists()


def test_cli_stdout_and_file_errors(tmp_path, capsys):
    assert main(["plan-walkthrough"]) == 0
    assert len(json.loads(capsys.readouterr().out)["shots"]) == 16
    bad = tmp_path / "input.json"
    bad.write_text("{")
    assert main(["plan-walkthrough", "--input", str(bad)]) == 1
    assert not json.loads(capsys.readouterr().out)["passed"]
    assert main(["plan-walkthrough", "--out-json", str(bad), "--out-svg", str(bad)]) == 1
    assert json.loads(capsys.readouterr().out)["verdict"] == "FAIL"
    assert bad.read_text() == "{"


def test_svg_escapes_user_labels(rig, tmp_path):
    rig["shots"][0]["name"] = "<Wardrobe> & linen"
    svg = export_walkthrough_svg(rig, tmp_path / "plan.svg")
    assert "&lt;Wardrobe&gt; &amp; linen" in svg
    ElementTree.fromstring(svg)


def test_offline_lab_matches_python_bake_and_checks_in_node(tmp_path):
    path = ROOT / "docs" / "walkthrough_lab.html"
    html = path.read_text()
    assert f"v{__version__}" in html and "#FFFFFF" in html
    assert not re.search(r"https?://|<script\s+src|<link\s+|\bfetch\(", html)
    assert "walkthrough_lab.html" in (path.parent / "index.html").read_text()
    for token in (
        'id="planCanvas"',
        'id="motionCanvas"',
        'id="bokeh"',
        'id="wind"',
        'id="g30"',
        'id="g31"',
        'id="btnExportJson"',
        "requestAnimationFrame",
        "prefers-reduced-motion",
    ):
        assert token in html
    scripts = re.findall(r"<script>([\s\S]*?)</script>", html)
    assert len(scripts) == 1
    if not shutil.which("node"):
        pytest.skip("Node.js unavailable")
    model = scripts[0].split("// End of the DOM-independent rig model.")[0]
    model += """
const check = require("node:assert/strict");
const rig = makeRig();
check.deepEqual(rig.shots.flatMap((shot,i)=>cameraFaults(shot,rig.shots[i-1])), []);
check.deepEqual(motionFaults(rig), []);
const shot=rig.shots[1];
shot.f_stop=2.2;shot.focal_mm=70;shot.roll_deg=.2;shot.pitch_deg=.6;
bakeShot(shot);
rig.audio.ambient_lufs=-25.5;
rig.audio.true_peak_dbtp=-1.8;
rig.audio_command=audioCommand(rig.audio);
process.stdout.write(JSON.stringify(rig));
rig.motion.fan.rpm=280;
check.ok(motionFaults(rig).some(s=>s.includes("strobe")));
shot.pitch_deg=8;
check.ok(cameraFaults(shot,rig.shots[0]).length);
"""
    result = subprocess.run(["node", "-"], input=model, text=True, capture_output=True, timeout=30, check=True)
    out = tmp_path / "lab.json"
    out.write_text(result.stdout)
    assert camera_gate(out).passed and motion_gate(out).passed


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg unavailable")
def test_ffmpeg_graph_decodes_exact_frame_count_and_warm_black_midpoint(reference):
    # Use tiny generated colour plates. Deliberately remove the output frame
    # cap so an extra frame from a bad cut cannot be hidden by the muxer.
    edl = build_edl(reference["shots"])
    command = build_video_command(edl)
    argv = ["ffmpeg", "-loglevel", "error", "-filter_complex_threads", "1"]
    for i, shot in enumerate(reference["shots"]):
        colour = "red" if i % 2 else "white"
        argv.extend(["-f", "lavfi", "-i", f"color=c={colour}:s=32x24:r=24:d={shot['frame_count'] / FPS}"])
    argv.extend(command[command.index("-filter_complex") : command.index("-frames:v")])
    argv.extend(["-pix_fmt", "rgb24", "-threads", "1", "-f", "rawvideo", "-"])
    frames = subprocess.run(argv, timeout=30, capture_output=True, check=True).stdout
    size = 32 * 24 * 3
    assert len(frames) == edl["total_frames"] * size
    for clip in edl["clips"][4::4]:
        middle = clip["start_frame"] + clip["overlap_frames"] // 2
        assert frames[middle * size : middle * size + 3] == bytes((16, 11, 8))


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg unavailable")
def test_ffmpeg_audio_command_measures_two_stems_and_a_limited_mix(reference, tmp_path):
    for i, name in enumerate(("instrumental.wav", "ambience.wav")):
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"anoisesrc=color=pink:d=5:sample_rate=48000:seed={13 + i}",
                name,
            ],
            cwd=tmp_path,
            capture_output=True,
            timeout=30,
            check=True,
        )
    args = build_audio_command(reference["audio"], 120)
    result = subprocess.run(args, cwd=tmp_path, text=True, timeout=30, capture_output=True, check=True)
    assert (tmp_path / "bed.wav").stat().st_size >= 5 * 48000 * 2 * 3
    levels = sorted(float(i) for i in re.findall(r'"output_i"\s*:\s*"(-?[\d.]+)"', result.stderr))
    assert levels == pytest.approx([-26, -16], abs=0.5)
    peak = re.search(r"Peak:\s+(-?[\d.]+) dBFS", result.stderr)
    assert peak and float(peak.group(1)) <= -1.5
    assert "-sn" in args and "normalize=0" in args[args.index("-filter_complex") + 1]


@pytest.mark.skipif(not shutil.which("blender"), reason="Blender unavailable")
def test_blender_camera_data_only_reprojects_subject_to_frame_centre():
    # Inspect evaluated camera data only. No render operator or scene engine.
    code = f"""
import sys
sys.path.insert(0, {str(ROOT)!r})
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector
from archlux.walkthrough_director import plan_walkthrough, apply_blender_shot

rig = plan_walkthrough()
scene = bpy.context.scene
for i in (0, 5, 8):
    shot = rig["shots"][i]
    camera = apply_blender_shot(scene, rig, shot["id"])
    assert camera.data.lens == shot["focal_mm"] and camera.data.dof.use_dof
    assert scene.render.motion_blur_shutter == 0.5 and scene.render.fps == 24
    for key in shot["frames"][::10] + [shot["frames"][-1]]:
        scene.frame_set(key["frame"])
        x,y,z = world_to_camera_view(scene, camera, Vector(key["target_m"]))
        assert max(abs(x - 0.5),abs(y - 0.5)) < 5e-6
        assert abs(z - key["depth_m"]["hero"]) < 1e-5
        assert abs(camera.data.dof.focus_distance - key["focus_distance"]) < 1e-5
print("CAMERA_DATA_OK")
"""
    result = subprocess.run(
        ["blender", "-b", "--factory-startup", "-t", "2", "--python-exit-code", "2", "--python-expr", code],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert result.returncode == 0 and "CAMERA_DATA_OK" in result.stdout, (
        result.stdout[-1000:] + result.stderr[-1000:]
    )


def test_truncated_preset_fails_even_with_consistent_edit_and_commands(rig):
    rig["shots"].pop()
    rig["edl"] = build_edl(rig["shots"])
    rig["video_command"] = build_video_command(rig["edl"])
    rig["audio_command"] = build_audio_command(rig["audio"], rig["edl"]["total_frames"])
    assert targets(camera_gate(rig, strict=False)) == {"shot_count"}
    assert motion_gate(rig).passed


def test_g31_rejects_fast_non_aliasing_rotor_even_with_consistent_linear_keys(rig):
    rig["motion"]["fan"].update(rpm=56, rotor_keys_deg=[[1, 0], [25, 336]])
    assert not fan_metrics(56, 4)["alias"]
    assert targets(motion_gate(rig, strict=False)) == {"rpm"}


def test_browser_seed_matches_every_unbaked_python_parameter(rig):
    html = (ROOT / "docs" / "walkthrough_lab.html").read_text()
    seed, _ = json.JSONDecoder().raw_decode(html.split("const SEED = ", 1)[1])
    for shot in rig["shots"]:
        del shot["frames"]
    assert seed == rig
