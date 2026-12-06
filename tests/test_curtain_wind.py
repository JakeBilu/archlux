"""Unit tests for archlux.curtain_wind (Cloth Physics breeze curtain solver)."""
from __future__ import annotations

import math

import pytest

from archlux.curtain_wind import (
    CurtainWindConfig,
    compute_curtain_basis,
    heavy_linen_preset,
    score_breeze_frame_metrics,
)


def test_compute_curtain_basis_orthonormal_west_and_east_walls() -> None:
    u_w, n_w, z_w, len_w = compute_curtain_basis((0.14, 1.0, 3.08), (0.14, 3.8, 3.08), (1.0, 0.0, 0.0))
    assert math.isclose(len_w, 2.8, rel_tol=1e-5)
    assert math.isclose(u_w[0] * n_w[0] + u_w[1] * n_w[1] + u_w[2] * n_w[2], 0.0, abs_tol=1e-6)
    assert math.isclose(n_w[0], 1.0, abs_tol=1e-6)
    assert z_w == (0.0, 0.0, 1.0)

    # Diagonal window wall with slightly non-orthogonal inward hint
    u_d, n_d, _, len_d = compute_curtain_basis((0.0, 0.0, 3.0), (2.0, 2.0, 3.0), (1.0, 0.0, 0.2))
    assert math.isclose(len_d, math.sqrt(8.0), rel_tol=1e-5)
    assert math.isclose(u_d[0] * n_d[0] + u_d[1] * n_d[1], 0.0, abs_tol=1e-6)
    assert math.isclose(math.hypot(n_d[0], n_d[1]), 1.0, abs_tol=1e-6)
    assert n_d[2] == 0.0


def test_compute_curtain_basis_rejects_degenerate_rail() -> None:
    with pytest.raises(ValueError):
        compute_curtain_basis((1.0, 1.0, 3.0), (1.0, 1.0, 3.0), (0.0, 1.0, 0.0))


def test_score_breeze_frame_prefers_graceful_asymmetric_editorial_billow() -> None:
    ideal = score_breeze_frame_metrics(
        p90_inward_m=0.35,
        max_inward_m=0.45,
        asymmetry_std_m=0.095,
        min_z_m=0.001,
        floor_z_m=0.0,
    )
    stiff_plank = score_breeze_frame_metrics(
        p90_inward_m=0.02,
        max_inward_m=0.04,
        asymmetry_std_m=0.002,
        min_z_m=0.001,
        floor_z_m=0.0,
    )
    uniform_board = score_breeze_frame_metrics(
        p90_inward_m=0.35,
        max_inward_m=0.36,
        asymmetry_std_m=0.003,
        min_z_m=0.001,
        floor_z_m=0.0,
    )
    hurricane = score_breeze_frame_metrics(
        p90_inward_m=0.82,
        max_inward_m=1.15,
        asymmetry_std_m=0.09,
        min_z_m=0.35,
        floor_z_m=0.0,
    )
    floor_clip = score_breeze_frame_metrics(
        p90_inward_m=0.35,
        max_inward_m=0.45,
        asymmetry_std_m=0.095,
        min_z_m=-0.06,
        floor_z_m=0.0,
    )
    assert ideal > 90.0
    assert ideal > uniform_board
    assert ideal > stiff_plank + 40.0
    assert ideal > hurricane + 50.0
    assert ideal > floor_clip + 25.0


def test_presets_obey_physical_and_g14_highpoly_invariants() -> None:
    sheer = CurtainWindConfig()
    linen = heavy_linen_preset()

    # Sheer voile must be substantially lighter and more supple than heavy Belgian linen
    assert sheer.mass_kg < linen.mass_kg
    assert sheer.bending_stiffness < linen.bending_stiffness
    assert sheer.use_self_collision and linen.use_self_collision
    assert sheer.floor_puddle_m >= 0.03 and linen.floor_puddle_m >= 0.05

    # Post-subsurf vertex count must exceed G14 curtain floor (15,000 verts)
    sheer_eval_verts = (sheer.seg_x + 1) * (sheer.seg_y + 1) * (4 ** sheer.subsurf_levels)
    linen_eval_verts = (linen.seg_x + 1) * (linen.seg_y + 1) * (4 ** linen.subsurf_levels)
    assert sheer_eval_verts >= 50_000
    assert linen_eval_verts >= 40_000
