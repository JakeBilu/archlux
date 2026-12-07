"""Unit & hard-gate tests for ArchLux v0.5.0 Plan Schema, 5-Layer 3D MEP Router & Gate G16."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from archlux.lint_gate import ArchLuxGateError, lint_architectural_plan, lint_mep_layout
from archlux.mep_router import (
    MEP_SYSTEM_META,
    MEPLayout,
    MEPPoint,
    MEPRun,
    compute_latch_side_switch_xy,
    route_mep_for_plan,
)
from archlux.plan_schema import (
    ArchitecturalPlan,
    build_demo_milan_suite_plan,
    build_demo_roman_loft_plan,
)


def test_demo01_and_demo02_route_all_five_mep_systems_and_pass_g16() -> None:
    for builder in (build_demo_milan_suite_plan, build_demo_roman_loft_plan):
        plan = builder()
        mep = route_mep_for_plan(plan)
        lengths = mep.length_by_system()
        assert set(lengths.keys()) == set(MEP_SYSTEM_META.keys())
        for sys_name, total_len in lengths.items():
            assert total_len > 0.0, f"{plan.project_id} missing routed length for {sys_name}"
        rep = lint_mep_layout(plan, mep, strict=True)
        assert rep.passed
        assert len(rep.violations) == 0


def test_plan_json_roundtrip_preserves_geometry_and_passes_g16_g17(tmp_path: Path) -> None:
    plan = build_demo_milan_suite_plan()
    json_path = tmp_path / "milan_plan.json"
    plan.save_json(json_path)
    loaded = ArchitecturalPlan.load_json(json_path)
    assert loaded.project_id == plan.project_id
    assert len(loaded.rooms) == len(plan.rooms)
    assert len(loaded.doors) == len(plan.doors)
    assert len(loaded.furniture) == len(plan.furniture)
    rep = lint_architectural_plan(loaded, strict=True)
    assert rep.passed


def test_compute_latch_side_switch_stays_outside_door_swing() -> None:
    plan = build_demo_milan_suite_plan()
    for door in plan.doors:
        room = plan.room_by_id(door.room_to)
        sx, sy = compute_latch_side_switch_xy(door, room)
        # Switch must be closer to latch end than hinge end
        hx, hy = (door.x0, door.y0) if door.hinge_at == "start" else (door.x1, door.y1)
        lx, ly = (door.x1, door.y1) if door.hinge_at == "start" else (door.x0, door.y0)
        dist_latch = ((sx - lx) ** 2 + (sy - ly) ** 2) ** 0.5
        dist_hinge = ((sx - hx) ** 2 + (sy - hy) ** 2) ** 0.5
        assert dist_latch < dist_hinge


def test_g16_blocks_switch_hidden_behind_door_swing() -> None:
    plan = build_demo_milan_suite_plan()
    mep = route_mep_for_plan(plan)
    door = plan.doors[0]
    x0, y0, x1, y1 = door.swing_bbox()
    # Place a bogus lighting switch right inside the door swing swept area
    mep.points.append(
        MEPPoint(
            id="SW_BAD_BEHIND_DOOR",
            system="lighting",
            point_type="switch",
            room_id=door.room_to,
            circuit_id="L1",
            x=(x0 + x1) * 0.5,
            y=(y0 + y1) * 0.5,
            z=1.30,
            door_id=door.id,
        )
    )
    with pytest.raises(ArchLuxGateError) as exc:
        lint_mep_layout(plan, mep, strict=True)
    assert any("SWITCH" in v.message.upper() or "DOOR" in v.message.upper() for v in exc.value.report.violations)


def test_g16_blocks_low_unprotected_outlet_in_wet_zone() -> None:
    plan = build_demo_milan_suite_plan()
    mep = route_mep_for_plan(plan)
    wet = plan.wet_zones[0]
    mep.points.append(
        MEPPoint(
            id="OUT_BAD_WET_LOW",
            system="power",
            point_type="outlet_general",
            room_id=wet.room_id,
            circuit_id="P_WET_BAD",
            x=(wet.x0 + wet.x1) * 0.5,
            y=(wet.y0 + wet.y1) * 0.5,
            z=0.30,
            ip44_splash_proof=False,
        )
    )
    with pytest.raises(ArchLuxGateError) as exc:
        lint_mep_layout(plan, mep, strict=True)
    assert any("WET" in v.message.upper() or "SPLASH" in v.message.upper() for v in exc.value.report.violations)


def test_g16_blocks_flat_or_insufficient_drainage_slope() -> None:
    plan = build_demo_milan_suite_plan()
    mep = route_mep_for_plan(plan)
    mep.runs.append(
        MEPRun(
            id="R_DRN_BAD_FLAT",
            system="drainage",
            circuit_id="D1",
            room_id="ensuite_bath",
            layer="04_MEP_DRAINAGE",
            conduit_spec="PVC-U DN50",
            points_3d=[(6.0, 4.0, -0.05), (7.0, 4.0, -0.052)],  # 0.2% slope (< 1.0% min)
            slope_pct=0.2,
        )
    )
    with pytest.raises(ArchLuxGateError) as exc:
        lint_mep_layout(plan, mep, strict=True)
    assert any("SLOPE" in v.message.upper() or "DRAIN" in v.message.upper() for v in exc.value.report.violations)


def test_g16_blocks_parallel_power_and_data_emi_clash() -> None:
    plan = build_demo_milan_suite_plan()
    mep = route_mep_for_plan(plan)
    mep.runs.append(
        MEPRun(
            id="R_PWR_EMI_TEST",
            system="power",
            circuit_id="P9",
            room_id="master_bedroom",
            layer="04_MEP_POWER",
            conduit_spec="PVC-20mm",
            points_3d=[(1.0, 2.00, 0.06), (3.5, 2.00, 0.06)],
        )
    )
    mep.runs.append(
        MEPRun(
            id="R_ELV_EMI_TEST",
            system="data_elv",
            circuit_id="E9",
            room_id="master_bedroom",
            layer="04_MEP_DATA_ELV",
            conduit_spec="Cat6A",
            points_3d=[(1.0, 2.04, 0.06), (3.5, 2.04, 0.06)],  # 40mm parallel gap -> EMI clash!
        )
    )
    with pytest.raises(ArchLuxGateError) as exc:
        lint_mep_layout(plan, mep, strict=True)
    assert any("EMI" in v.message.upper() or "DATA" in v.message.upper() or "INTERFERENCE" in v.message.upper() for v in exc.value.report.violations)


def test_mep_layout_filtering_and_circuit_summary() -> None:
    plan = build_demo_milan_suite_plan()
    mep = route_mep_for_plan(plan)
    summary = mep.circuits_summary()
    assert len(summary) >= 5

    only_water = mep.filter_by_system({"water_supply", "drainage"})
    assert all(r.system in {"water_supply", "drainage"} for r in only_water.runs)
    assert all(p.system in {"water_supply", "drainage"} for p in only_water.points)
    assert len(only_water.runs) > 0

    first_cid = summary[0]["circuit_id"]
    single_c = mep.filter_by_circuit(first_cid)
    assert all(r.circuit_id == first_cid for r in single_c.runs)
    assert len(single_c.runs) == summary[0]["run_count"]


def test_mep_switch_elevation_standards() -> None:
    plan = build_demo_roman_loft_plan()
    mep = route_mep_for_plan(plan)
    switches = [p for p in mep.points if p.point_type == "switch"]
    assert len(switches) >= 1
    for sw in switches:
        assert 1.15 <= sw.z <= 1.45


def test_mep_lighting_points_enforce_3000k_cove_and_4000k_downlight() -> None:
    plan = build_demo_milan_suite_plan()
    mep = route_mep_for_plan(plan)
    coves = [p for p in mep.points if p.point_type == "cove_led_3000k"]
    downlights = [p for p in mep.points if p.point_type == "downlight_4000k"]
    assert coves and all(p.kelvin == 3000 for p in coves)
    assert downlights and all(p.kelvin == 4000 for p in downlights)


def test_mep_serialization_to_dict_has_all_expected_keys() -> None:
    plan = build_demo_milan_suite_plan()
    mep = route_mep_for_plan(plan)
    d = mep.to_dict()
    assert d["project_id"] == plan.project_id
    assert "points" in d and "runs" in d and "circuits" in d and "length_by_system_m" in d
    assert all("length_m" in r and "color_hex" in r for r in d["runs"])
