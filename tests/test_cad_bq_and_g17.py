"""Unit & hard-gate tests for ArchLux v0.5.0 AutoCAD DXF, Swiss SVG, Physical BQ & Gate G17."""

from __future__ import annotations

from pathlib import Path

import pytest

from archlux.cad_bq import (
    STANDARD_CAD_LAYERS,
    compute_bill_of_quantities,
    export_bq_html,
    export_bq_markdown,
    export_plan_to_dxf,
    render_plan_svg,
)
from archlux.lint_gate import ArchLuxGateError, lint_plan_geometry
from archlux.mep_router import route_mep_for_plan
from archlux.plan_schema import (
    CalibrationRef,
    DimensionChainSpec,
    FurnitureSpec,
    build_demo_milan_suite_plan,
    build_demo_roman_loft_plan,
)


def test_export_plan_to_dxf_writes_valid_ac1015_mm_with_all_standard_layers(tmp_path: Path) -> None:
    plan = build_demo_milan_suite_plan()
    mep = route_mep_for_plan(plan)
    dxf_path = tmp_path / "milan_suite.dxf"
    out = export_plan_to_dxf(plan, dxf_path, mep_layout=mep)
    assert out.is_file()
    raw = out.read_text(encoding="utf-8")

    assert "AC1015" in raw
    assert "$INSUNITS" in raw
    assert "ENTITIES" in raw
    assert raw.strip().endswith("EOF")
    for layer_name in STANDARD_CAD_LAYERS:
        assert layer_name in raw, f"Missing standard CAD layer {layer_name}"
    for entity_tok in ("LINE", "LWPOLYLINE", "ARC", "TEXT"):
        assert f"\n{entity_tok}\n" in raw


def test_render_plan_svg_bilingual_with_and_without_mep() -> None:
    plan = build_demo_roman_loft_plan()
    mep = route_mep_for_plan(plan)
    svg_clean = render_plan_svg(plan, show_mep=False)
    svg_mep = render_plan_svg(plan, mep_layout=mep, show_mep=True)

    assert svg_clean.startswith("<svg") and svg_clean.strip().endswith("</svg>")
    assert plan.title_zh in svg_clean
    bx0, by0, bx1, by1 = plan.bounds_2d()
    assert f">{round((bx1 - bx0) * 1000)}<" in svg_clean
    assert f">{round((by1 - by0) * 1000)}<" in svg_clean
    assert len(svg_mep) > len(svg_clean)


def test_bq_calculation_markdown_and_html_use_only_measured_quantities() -> None:
    plan = build_demo_milan_suite_plan()
    mep = route_mep_for_plan(plan)
    bq = compute_bill_of_quantities(plan, mep_layout=mep)
    assert bq.total_floor_area_m2 > 40.0
    assert len(bq.items) >= 10
    assert bq.mep_lengths_m == mep.length_by_system()
    data = bq.to_dict()
    assert set(data) == {"project_id", "title", "disclaimer", "total_floor_area_m2", "mep_lengths_m", "items"}
    assert {it["unit"] for it in data["items"]} == {"m", "m²", "pcs"}
    for item in data["items"]:
        assert set(item) == {"code", "category", "description", "description_zh", "unit", "quantity", "source_note"}
        assert item["quantity"] > 0
    lines = {it.code: (it.quantity, it.unit) for it in bq.items}
    assert lines["05-DOOR"] == (len(plan.doors), "pcs")
    assert lines["06-MEP-PTS"] == (len(mep.points), "pcs")
    assert lines["06-MEP-PWR"] == (round(mep.length_by_system()["power"], 2), "m")
    assert lines["03-CEIL"] == (round(sum(room.area_m2 for room in plan.rooms), 2), "m²")

    md = export_bq_markdown(bq)
    html_doc = export_bq_html(bq)
    table = [line for line in md.splitlines() if line.startswith("|")]
    assert table[0] == "| Code | Category | Item (EN / 中文) | Qty | Unit |"
    assert len(table) == len(bq.items) + 2 and all(line.count("|") == 6 for line in table)
    assert "<table" in html_doc and html_doc.count("</th>") == 5
    assert html_doc.count("</td>") == 5 * len(bq.items)
    for row, it in zip(table[2:], bq.items, strict=True):
        assert row.endswith(f"| {it.quantity:.2f} | {it.unit} |")
        assert f">{it.quantity:.2f}</td><td class='c'>{it.unit}</td>" in html_doc
    for forbidden in ("CONFIDENTIAL", "INTERNAL_ONLY", "CLIENT_SECRET"):
        assert forbidden.lower() not in md.lower()
        assert forbidden.lower() not in html_doc.lower()


def test_g17_passes_on_both_demo_plans() -> None:
    for builder in (build_demo_milan_suite_plan, build_demo_roman_loft_plan):
        plan = builder()
        rep = lint_plan_geometry(plan, strict=True)
        assert rep.passed
        assert len(rep.violations) == 0


def test_g17_blocks_scale_calibration_drift_over_threshold() -> None:
    plan = build_demo_milan_suite_plan()
    plan.calibrations.append(
        CalibrationRef(label="Bad Wall Scale", declared_m=7.60, measured_m=7.95, source="cad_vector")
    )
    with pytest.raises(ArchLuxGateError) as exc:
        lint_plan_geometry(plan, strict=True)
    assert any("CALIBRATION" in v.message.upper() or "SCALE" in v.message.upper() for v in exc.value.report.violations)


def test_g17_blocks_dimension_chain_closure_mismatch() -> None:
    plan = build_demo_milan_suite_plan()
    plan.dimension_chains.append(
        DimensionChainSpec(label="Broken X Chain", axis="x", segments_m=[4.80, 2.50], declared_total_m=7.60)
    )
    with pytest.raises(ArchLuxGateError) as exc:
        lint_plan_geometry(plan, strict=True)
    assert any("CHAIN" in v.message.upper() for v in exc.value.report.violations)


def test_g17_blocks_door_swing_collision_with_furniture() -> None:
    plan = build_demo_milan_suite_plan()
    door = plan.doors[0]
    x0, y0, x1, y1 = door.swing_bbox()
    plan.furniture.append(
        FurnitureSpec(
            id="F_BAD_DOOR_BLOCKER",
            name="Blocking Cabinet",
            label_zh="挡门柜",
            category="console",
            room_id=door.room_to,
            cx=(x0 + x1) * 0.5,
            cy=(y0 + y1) * 0.5,
            width_m=0.60,
            depth_m=0.45,
            height_m=0.80,
        )
    )
    with pytest.raises(ArchLuxGateError) as exc:
        lint_plan_geometry(plan, strict=True)
    assert any("DOOR" in v.message.upper() or "COLLISION" in v.message.upper() for v in exc.value.report.violations)


def test_g17_blocks_narrow_walkway_below_850mm() -> None:
    plan = build_demo_milan_suite_plan()
    primary_room_id = plan.rooms[0].id
    # Add two massive opposing blocks inside primary room creating a 350mm squeeze gap
    plan.furniture.append(
        FurnitureSpec(
            id="F_SQUEEZE_A",
            name="Oversized Island A",
            label_zh="超宽柜A",
            category="console",
            room_id=primary_room_id,
            cx=2.40,
            cy=2.00,
            width_m=1.20,
            depth_m=0.80,
            height_m=0.85,
        )
    )
    plan.furniture.append(
        FurnitureSpec(
            id="F_SQUEEZE_B",
            name="Oversized Island B",
            label_zh="超宽柜B",
            category="console",
            room_id=primary_room_id,
            cx=2.40,
            cy=3.15,  # Edge gap = (3.15 - 0.40) - (2.00 + 0.40) = 0.35m < 0.85m!
            width_m=1.20,
            depth_m=0.80,
            height_m=0.85,
        )
    )
    with pytest.raises(ArchLuxGateError) as exc:
        lint_plan_geometry(plan, strict=True)
    assert any("WALKWAY" in v.message.upper() or "CLEARANCE" in v.message.upper() or "AISLE" in v.message.upper() for v in exc.value.report.violations)


def test_dxf_export_scales_coordinates_to_millimeters(tmp_path: Path) -> None:
    plan = build_demo_roman_loft_plan()
    dxf_path = tmp_path / "roman.dxf"
    export_plan_to_dxf(plan, dxf_path)
    raw = dxf_path.read_text(encoding="utf-8")
    bx0, by0, bx1, by1 = plan.bounds_2d()
    assert f"{round(bx1 * 1000.0, 2)}" in raw
    assert f"{round(by1 * 1000.0, 2)}" in raw


def test_bq_recalculates_proportional_to_room_scale() -> None:
    p1 = build_demo_milan_suite_plan()
    p2 = build_demo_roman_loft_plan()
    bq1 = compute_bill_of_quantities(p1)
    bq2 = compute_bill_of_quantities(p2)
    assert bq1.total_floor_area_m2 != bq2.total_floor_area_m2
    for plan, bq in ((p1, bq1), (p2, bq2)):
        floor = sum(it.quantity for it in bq.items if it.code.startswith("02-FLR-"))
        assert floor == pytest.approx(sum(room.area_m2 for room in plan.rooms), abs=.01)
        assert floor == pytest.approx(bq.total_floor_area_m2, abs=.01)
        assert all(it.quantity > 0 for it in bq.items)
