"""Layer-by-layer MSLA cup detection on the exact compressed solid grid."""

from __future__ import annotations

import math

import numpy as np

from ._maquette_layout import WEB, Rect, intersect


def _pockets(air, below):
    """Find newly open air islands with no lateral or earlier path out.

    Resin can escape down through *any* previously open part of a connected
    cross-section. A ring above a door lintel consequently needs no new bore.
    The +Z face is the current film interface, never an escape route.
    """
    nx, ny = air.shape
    fresh = air & ~below
    for x, y in np.argwhere(fresh).tolist():
        if not fresh[x, y]:
            continue
        pending = [(x, y)]
        fresh[x, y] = False
        trapped = True
        for i, j in pending:
            for a, b in ((i-1, j), (i+1, j), (i, j-1), (i, j+1)):
                if not (0 <= a < nx and 0 <= b < ny):
                    trapped = False
                elif fresh[a, b]:
                    fresh[a, b] = False
                    pending.append((a, b))
                elif air[a, b] and below[a, b]:
                    trapped = False
        if trapped:
            yield pending


def _enclosed(solid, start):
    """Distinguish a sealed void from a temporary cup with a later opening."""
    shape = solid.shape
    pending, seen = [start], {start}
    while pending:
        p = pending.pop()
        for axis in range(3):
            if p[axis] in (0, shape[axis] - 1):
                return False
            for step in (-1, 1):
                q = (*p[:axis], p[axis] + step, *p[axis+1:])
                if q not in seen and not solid[q]:
                    seen.add(q)
                    pending.append(q)
    return True


def _sites(axes, solid, layer, pocket, avoid, radius):
    """Locate opposite low-edge bores with a continuous floor and a solid web."""
    xs, ys, zs = axes
    mask = np.zeros(solid.shape[:2], dtype=bool)
    mask[tuple(np.asarray(pocket).T)] = True
    half = radius + 0.1
    margin = half + WEB
    candidates = []
    for axis, coords in enumerate((xs, ys)):
        indices = {p[axis] for p in pocket}
        a, b = coords[min(indices)], coords[max(indices)+1]
        values = {(a + b) / 2}
        for i in indices:
            values.update((coords[i] + margin, coords[i+1] - margin))
        for r in avoid:
            values.update((r[axis] - margin, r[axis+2] + margin))
        candidates.append(sorted(float(t) for t in values if a + margin <= t <= b - margin))
    for sign in (1, -1):
        for x in candidates[0][::sign]:
            for y in candidates[1][::sign]:
                patch = (x - margin, y - margin, x + margin, y + margin)
                if any(intersect(patch, r) for r in avoid):
                    continue
                region = tuple(slice(c.searchsorted(t - margin + 1e-8, "right") - 1,
                                     c.searchsorted(t + margin - 1e-8))
                               for c, t in ((xs, x), (ys, y)))
                if not np.all(mask[region]):
                    continue
                # A raised soffit can have another open storey underneath it.
                # Require the same underside plane across the entire patch.
                column = solid[region]
                bottom = layer - 1
                while bottom and np.all(column[:, :, bottom-1]):
                    bottom -= 1
                if bottom and np.any(column[:, :, bottom-1]):
                    continue
                avoid.append((x - half, y - half, x + half, y + half))
                yield (x, y), float(zs[bottom]), float(zs[layer] - zs[bottom])
                break
            else:
                continue
            break
        else:
            raise ValueError("Suction cup has no room for two clear relief bores and 0.8 mm webs")


def relieve(axes, solid: np.ndarray, keepouts: list[Rect], diameter: float, auto: bool):
    """Return cup metadata and real circular through-bores for each island."""
    # Size the 32-gon by its inscribed diameter, allowing for float32 output.
    radius = (diameter + 0.0001) / (2 * math.cos(math.pi / 32))
    cups, bores = [], []
    for layer in range(1, solid.shape[2]):
        air = solid[:, :, layer] == 0
        below = solid[:, :, layer-1] == 0
        if not np.any(air & ~below):
            continue
        for pocket in _pockets(air, below):
            sealed = _enclosed(solid, (*pocket[0], layer))
            kind = "enclosed cavity" if sealed else "film-facing cup"
            if not auto:
                raise ValueError(f"Suction cup trap ({kind}) at Z = {axes[2][layer]:.3f} mm needs relief")
            sites = list(_sites(axes, solid, layer, pocket, keepouts, radius))
            cups.append(dict(kind=kind, floor_z_mm=float(axes[2][layer]), relieved=True,
                             bore_indices=[len(bores), len(bores)+1]))
            bores.extend((xy, base, height, radius) for xy, base, height in sites)
    return cups, bores
