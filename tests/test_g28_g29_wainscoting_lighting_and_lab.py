"""Tests for ArchLux v0.8.3:
  * Parametric European wainscoting, golden-ratio chair-rail & narrow-pier culling (`archlux.wainscoting_trim`, G28)
  * Residential 2-way switch loop simplicity & 48V magnetic track headroom/voltage-drop (`archlux.lighting_loops`, G29)
  * CLI `archlux lint-wainscoting` & `archlux lint-lighting-loops`
  * Zero-CDN interactive browser lab (`docs/wainscoting_lab.html`) & `docs/index.html` wiring
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from archlux import __version__
from archlux.cli import main as cli_main
from archlux.lighting_loops import (
    LightingFixture,
    MagneticTrackHead,
    SwitchPoint,
    build_demo_lighting_loop_plan,
    compute_48v_track_metrics,
    export_lighting_loops_svg,
    recommend_48v_track_fix,
)
from archlux.lint_gate import (
    ArchLuxGateError,
    G28_WAINSCOTING_PIER_CLEARANCE,
    G29_SWITCH_LOOP_AND_48V_TRACK_LOAD,
    lint_switch_loop_and_48v_track_load,
    lint_wainscoting_pier_clearance,
)
from archlux.wainscoting_trim import (
    GOLDEN_RATIO,
    MouldingFrame,
    build_demo_wainscoting_elevation,
    compute_golden_chair_rail_top_mm,
    export_wainscoting_svg,
    partition_wainscoting_elevation,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_demo_wainscoting_passes_g28_culls_narrow_piers_and_exports_svg(tmp_path: Path) -> None:
    elev = build_demo_wainscoting_elevation()
    rep = lint_wainscoting_pier_clearance(elev, strict=True)
    assert rep.passed
    assert rep.checks_run == [G28_WAINSCOTING_PIER_CLEARANCE]
    assert abs(rep.summary["tier_height_ratio"] - GOLDEN_RATIO) < 0.02
    assert rep.summary["active_pier_count"] == 2
    assert rep.summary["culled_pier_count"] == 2

    # Confirm the two narrow piers (310 mm and 260 mm) were cleanly culled with 0 faux frames
    culled = [p for p in elev.piers if not p.all_frames()]
    assert {p.id for p in culled} == {"Pier_EntryReturn", "Pier_WindowCorner"}
    assert all(p.cull_reason for p in culled)

    out_svg = tmp_path / "wain_demo.svg"
    svg = export_wainscoting_svg(elev, out_svg)
    assert out_svg.is_file() and "<svg" in svg and "CULLED" in svg and "DADO" in svg

    out_json = tmp_path / "wain_demo.json"
    elev.save_json(out_json)
    assert lint_wainscoting_pier_clearance(out_json, strict=True).passed


def test_g28_blocks_narrow_pier_sliver_broken_phi_corner_and_skirting_clashes() -> None:
    elev = build_demo_wainscoting_elevation()
    # 1. Force an illogical narrow faux sliver frame onto the 260 mm window jamb pier
    narrow = next(p for p in elev.piers if p.id == "Pier_WindowCorner")
    narrow.upper_frames.append(
        MouldingFrame(
            id="Bad_Sliver_U1",
            pier_id=narrow.id,
            tier="upper",
            x_mm=narrow.x_start_mm + 40.0,
            y_mm=elev.chair_rail_top_mm + 100.0,
            width_mm=180.0,
            height_mm=1500.0,
            profile_width_mm=38.0,
        )
    )
    # 2. Break golden-ratio chair-rail proportion & chair-rail vs skirting relief hierarchy
    elev.chair_rail_top_mm = 1580.0
    elev.chair_rail_projection_mm = 12.0  # thinner than 18 mm skirting
    # 3. Push main bay lower frame into baseboard skirting & drift vertical axis
    main_bay = next(p for p in elev.piers if p.id == "Pier_SofaMain")
    main_bay.lower_frames[0].y_mm = elev.skirting_height_mm + 20.0
    main_bay.lower_frames[0].x_mm += 15.0
    # 4. Crowd internal corner on side return pier (< 80 mm)
    side_ret = next(p for p in elev.piers if p.id == "Pier_SideReturn")
    side_ret.upper_frames[0].width_mm = side_ret.width_mm - 130.0  # leaves only 30 mm at right internal corner

    with pytest.raises(ArchLuxGateError) as exc:
        lint_wainscoting_pier_clearance(elev, strict=True)
    rules = {v.target.split(":", 1)[0] for v in exc.value.report.violations}
    assert "narrow_pier_sliver_frame" in rules
    assert "golden_ratio_chair_rail" in rules
    assert "skirting_junction" in rules
    assert "internal_corner_clearance" in rules
    assert "external_corner_clearance" in rules
    assert "tier_column_alignment" in rules

    # Auto-cull + golden-rail partitioner repairs every violation deterministically
    repaired = partition_wainscoting_elevation(elev, auto_cull=True, align_golden_chair_rail=True)
    assert lint_wainscoting_pier_clearance(repaired, strict=True).passed
    assert compute_golden_chair_rail_top_mm(3000.0, 120.0, 90.0, 55.0) == repaired.chair_rail_top_mm


def test_demo_lighting_loops_and_48v_tracks_pass_g29_and_export_svg(tmp_path: Path) -> None:
    plan = build_demo_lighting_loop_plan()
    rep = lint_switch_loop_and_48v_track_load(plan, strict=True)
    assert rep.passed
    assert rep.checks_run == [G29_SWITCH_LOOP_AND_48V_TRACK_LOAD]
    assert rep.summary["diagram_crossings"] == 0
    assert rep.summary["min_driver_headroom_pct"] >= 20.0
    assert rep.summary["max_voltage_drop_pct"] <= 3.0

    out_svg = tmp_path / "lighting_demo.svg"
    svg = export_lighting_loops_svg(plan, out_svg)
    assert out_svg.is_file() and "<svg" in svg and "48V DC Magnetic Track Schedule" in svg

    out_json = tmp_path / "lighting_demo.json"
    plan.save_json(out_json)
    assert lint_switch_loop_and_48v_track_load(out_json, strict=True).passed


def test_48v_magnetic_track_topology_physics_and_auto_fix() -> None:
    plan = build_demo_lighting_loop_plan()
    trk = plan.magnetic_tracks[0]
    trk.length_m = 10.0
    trk.feeder_length_m = 6.0
    trk.conductor_area_mm2 = 1.5
    trk.track_busbar_area_mm2 = 1.5
    for idx, h in enumerate(trk.heads):
        h.position_m = 1.0 + idx * 1.4
        h.wattage_w = 24.0  # 7 * 24 = 168 W

    trk.feed_topology = "single_end"
    m_single = compute_48v_track_metrics(trk)
    trk.feed_topology = "center_feed"
    m_center = compute_48v_track_metrics(trk)
    trk.feed_topology = "dual_end"
    m_dual = compute_48v_track_metrics(trk)

    # Exact DC physics ordering: single_end > center_feed > dual_end voltage drop
    assert m_single["voltage_drop_v"] > m_center["voltage_drop_v"] > m_dual["voltage_drop_v"]
    assert m_single["busbar_drop_v"] > m_center["busbar_drop_v"] > m_dual["busbar_drop_v"]

    # Overload driver (100 W < 168 W), long thin single-end feeder (>3% drop), blocked hatch (<150 mm)
    trk.driver_rated_w = 100.0
    trk.feed_topology = "single_end"
    trk.feeder_length_m = 18.0
    trk.driver_access_clear_mm = 60.0

    with pytest.raises(ArchLuxGateError) as exc:
        lint_switch_loop_and_48v_track_load(plan, strict=True)
    rules = {v.target.split(":", 1)[0] for v in exc.value.report.violations}
    assert "track_48v_driver_headroom" in rules
    assert "track_48v_voltage_drop" in rules
    assert "track_48v_driver_access" in rules

    # Auto-fix upgrades driver, feed topology / gauge, and access clearance to pass G29
    plan.magnetic_tracks[0] = recommend_48v_track_fix(trk)
    assert lint_switch_loop_and_48v_track_load(plan, strict=True).passed


def test_g29_blocks_piano_gangs_broken_2way_stacked_switches_orphans_and_crossings() -> None:
    plan = build_demo_lighting_loop_plan()
    # 1. Bloated 6-gang switch plate
    plan.switches[0].gang_count = 6
    # 2. Break 2-way switch parity (remove partner switch)
    plan.loops[0].switch_ids = ["SW_Living_Entry"]
    # 3. Stack two paired switches on the same stud (< 1,000 mm apart)
    plan.switches[3].x_mm = plan.switches[2].x_mm + 200.0
    plan.switches[3].y_mm = plan.switches[2].y_mm
    # 4. Orphan fixture & dead switch
    plan.fixtures.append(LightingFixture("FX_Orphan", "Living", "downlight", 3000.0, 2000.0, 9.0, 4000, "L_NONE"))
    plan.switches.append(SwitchPoint("SW_Dead", "Living", "local", 1000.0, 1000.0, 1, []))
    # 5. Mid-span crossing between L1 [(2000,1400)-(4200,1400)] and L2 switching diagrams
    plan.loops[1].wire_waypoints_mm = [(1000.0, 200.0), (3200.0, 2200.0)]
    # 6. Exceed 10A 48V busbar ceiling (> 480W on single track)
    plan.magnetic_tracks[0].heads.append(MagneticTrackHead("H_Massive", "flood_linear", 3.0, 420.0, 3000))

    with pytest.raises(ArchLuxGateError) as exc:
        lint_switch_loop_and_48v_track_load(plan, strict=True)
    rules = {v.target.split(":", 1)[0] for v in exc.value.report.violations}
    assert "minimalist_gang_limit" in rules
    assert "switch_control_parity" in rules
    assert "two_way_ergonomics" in rules
    assert "orphan_fixture" in rules
    assert "loop_diagram_crossing" in rules
    assert "track_48v_busbar_current" in rules


def test_cli_lint_wainscoting_pass_fail_and_repair(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out_svg = tmp_path / "cli_wain.svg"
    assert cli_main(["lint-wainscoting", "demo", "--out-svg", str(out_svg)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["passed"] is True and payload["verdict"] == "PASS"
    assert out_svg.is_file()

    # Failing elevation exits 1, then passes with --auto-cull --golden-rail
    bad = build_demo_wainscoting_elevation()
    bad.chair_rail_top_mm = 1600.0
    bad_json = tmp_path / "bad_wain.json"
    bad.save_json(bad_json)
    assert cli_main(["lint-wainscoting", str(bad_json)]) == 1
    assert json.loads(capsys.readouterr().out)["passed"] is False

    assert cli_main(["lint-wainscoting", str(bad_json), "--auto-cull", "--golden-rail"]) == 0
    assert json.loads(capsys.readouterr().out)["passed"] is True


def test_cli_lint_lighting_loops_pass_fail_and_fix_48v(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out_svg = tmp_path / "cli_loops.svg"
    assert cli_main(["lint-lighting-loops", "demo", "--out-svg", str(out_svg)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["passed"] is True and payload["verdict"] == "PASS"
    assert out_svg.is_file()

    bad = build_demo_lighting_loop_plan()
    bad.magnetic_tracks[0].driver_rated_w = 100.0
    bad.magnetic_tracks[0].feed_topology = "single_end"
    bad.magnetic_tracks[0].conductor_area_mm2 = 1.5
    bad.magnetic_tracks[0].feeder_length_m = 20.0
    bad_json = tmp_path / "bad_loops.json"
    bad.save_json(bad_json)
    assert cli_main(["lint-lighting-loops", str(bad_json)]) == 1
    assert json.loads(capsys.readouterr().out)["passed"] is False

    assert cli_main(["lint-lighting-loops", str(bad_json), "--fix-48v"]) == 0
    assert json.loads(capsys.readouterr().out)["passed"] is True


def test_wainscoting_lab_html_zero_cdn_tabs_controls_and_valid_js() -> None:
    lab_html = REPO_ROOT / "docs" / "wainscoting_lab.html"
    txt = lab_html.read_text(encoding="utf-8")
    assert f"v{__version__}" in txt
    stripped = txt.replace("http://www.w3.org/2000/svg", "")
    assert "<script src=" not in txt
    assert "<link " not in txt
    assert "http://" not in stripped and "https://" not in stripped
    for token in (
        'role="tablist"',
        'id="tab-g28"',
        'id="tab-g29"',
        'hidden="until-found"',
        'id="chkAutoCull"',
        'id="btnSnapPhi"',
        'id="selDriver"',
        'id="selTopo"',
        'id="btnExportSvg"',
        'id="btnExportJson"',
    ):
        assert token in txt

    index_txt = (REPO_ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    assert "wainscoting_lab.html" in index_txt
    assert "G28" in index_txt and "G29" in index_txt

    scripts = re.findall(r"<script>([\s\S]*?)</script>", txt)
    assert len(scripts) == 1
    try:
        res = subprocess.run(["node", "--check", "-"], input=scripts[0], text=True, capture_output=True)
    except FileNotFoundError:
        pytest.skip("node not installed")
    assert res.returncode == 0, res.stderr
