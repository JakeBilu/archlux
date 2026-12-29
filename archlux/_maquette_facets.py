"""Conforming planar triangulation after coordinate-compressed solid union.

Merge equal, coplanar cells before triangulating. A small pin or bore should
not split unrelated walls into long thin strips. Retain every corner on a
shared edge, including splits from the circular feature patches.
"""

from __future__ import annotations

from collections import defaultdict
from itertools import pairwise
from math import dist

import numpy as np

from ._maquette_layout import MIN_STRIP


def _stripes(plane):
    """Extend identical, same-direction runs on adjacent lines of a plane."""
    previous = {}
    regions = []
    for i, row in enumerate(plane.tolist()):
        if not any(row):
            previous = {}
            continue
        current = {}
        a = 0
        for b in range(1, len(row)+1):
            if b < len(row) and row[b] == row[a]:
                continue
            if row[a]:
                key = (row[a], a, b)
                if key in previous:
                    region = previous[key]
                    region[3] = i + 1
                else:
                    region = [row[a], i, a, i + 1, b]
                    regions.append(region)
                current[key] = region
            a = b
        previous = current
    return regions


def rectangles(faces, axis, axes):
    """Choose the sweep that minimizes propagation of thin feature strips."""
    u, v = (axis + 1) % 3, (axis + 2) % 3
    planes = faces.transpose(axis, u, v)
    us, vs = axes[u].tolist(), axes[v].tolist()

    def priority(region):
        _, a, b, c, d = region
        w, h = us[c] - us[a], vs[d] - vs[b]
        return w * h * min(1., min(w, h) / MIN_STRIP)

    for level in np.flatnonzero(planes.any(axis=(1, 2))).tolist():
        flat = planes[level]
        while True:
            runs = _stripes(flat)
            runs.extend([s, b, a, d, c] for s, a, b, c, d in _stripes(flat.T))
            for direction, a, b, c, d in sorted(runs, key=priority, reverse=True):
                region = flat[a:c, b:d]
                if region[0, 0] != direction or not (region == direction).all():
                    continue
                region[:] = 0
                corners = []
                for x, y in ((a, b), (c, b), (c, d), (a, d)):
                    position = [0, 0, 0]
                    position[axis], position[u], position[v] = level, x, y
                    corners.append(tuple(position))
                yield direction, corners
            if not flat.any():
                break


def _half(edges, start):
    """Triangulate a right triangle with any number of splits down its legs."""
    a, b = edges[start], edges[start - 1][::-1]
    origin = a[0]
    i = j = 1
    yield origin, a[i], b[j]
    while i + 1 < len(a) or j + 1 < len(b):
        # Advance the shorter front to keep triangles close to equilateral.
        if j + 1 == len(b) or (i + 1 < len(a) and dist(origin, a[i+1]) <= dist(origin, b[j+1])):
            yield a[i], a[i+1], b[j]
            i += 1
        else:
            yield a[i], b[j+1], b[j]
            j += 1


def _improve(triangles, u, v):
    """Flip interior diagonals only when both new facets improve the worst altitude."""
    if len(triangles) == 2:
        # One unsplit rectangle has the same altitude for either diagonal.
        return

    def sides(a, b, c):
        return ((a, b, c), (b, c, a), (c, a, b))

    def altitude(a, b, c):
        area2 = (b[u] - a[u]) * (c[v] - a[v]) - (b[v] - a[v]) * (c[u] - a[u])
        return area2 / max(dist(a, b), dist(b, c), dist(a, c))

    # All faces here lie on one oriented plane. A negative new altitude
    # indicates a concave pair. Boundary edges, including holes, never move.
    edges, pending = {}, []
    heights = [altitude(*t) for t in triangles]
    # Even the shortest facet already satisfies the flip cutoff, so no
    # diagonal on this plane can enter the first improvement pass.
    if min(heights) >= MIN_STRIP:
        return
    for i, t in enumerate(triangles):
        for a, b, c in sides(*t):
            # Visit each initial interior diagonal once in reverse insertion
            # order. Every flip below requeues all affected neighbours.
            if (b, a) in edges:
                pending.append((a, b))
            edges[a, b] = i, c
    while pending:
        a, b = pending.pop()
        first, second = edges.get((a, b)), edges.get((b, a))
        if first is None or second is None:
            continue
        i, c = first
        j, d = second
        old = min(heights[i], heights[j])
        if old >= MIN_STRIP:
            continue
        h1 = altitude(c, d, b)
        if h1 <= old + 1e-8:
            continue
        h2 = altitude(d, c, a)
        if h2 <= old + 1e-8:
            continue
        heights[i], heights[j] = h1, h2
        del edges[a, b], edges[b, a]
        for index, t in ((i, (c, d, b)), (j, (d, c, a))):
            triangles[index] = t
            for p, q, r in sides(*t):
                edges[p, q] = index, r
                pending.append((p, q))


def triangulate(axes, rectangles, patch_edges):
    """Recover T-junction splits, then select the better diagonal of each face."""
    lines = defaultdict(set)

    def record(p):
        for i in range(3):
            lines[i, p[(i+1) % 3], p[(i+2) % 3]].add(p[i])

    for corner in {p for _, corners in rectangles for p in corners}:
        record(corner)
    for ix, iy, plane in patch_edges:
        for x in range(ix.start, ix.stop + 1):
            for y in (iy.start, iy.stop):
                record((x, y, plane))
        for y in range(iy.start, iy.stop + 1):
            for x in (ix.start, ix.stop):
                record((x, y, plane))

    coords = [axis.tolist() for axis in axes]
    # Shared grid lines are walked in both directions by adjacent faces.
    ticks_by_line = {key: sorted(values) for key, values in lines.items()}

    def edge(a, b):
        i = 0 if a[0] != b[0] else 1 if a[1] != b[1] else 2
        lo, hi = a[i], b[i]
        ticks = ticks_by_line[i, a[(i+1) % 3], a[(i+2) % 3]]
        if lo > hi:
            lo, hi = hi, lo
            ticks = reversed(ticks)
        points = []
        p = [coords[0][a[0]], coords[1][a[1]], coords[2][a[2]]]
        for k in ticks:
            if lo <= k <= hi:
                p[i] = coords[i][k]
                points.append(tuple(p))
        return points

    planes = defaultdict(list)
    for direction, corners in rectangles:
        axis = next(i for i in range(3) if corners[0][i] == corners[2][i])
        edges = [edge(a, b) for a, b in pairwise(corners + [corners[0]])]
        batch = planes[axis, corners[0][axis], direction]
        batch.extend(_half(edges, 0))
        batch.extend(_half(edges, 2))

    result = []
    for (axis, _, direction), triangles in planes.items():
        _improve(triangles, (axis + 1) % 3, (axis + 2) % 3)
        result.extend(triangles if direction > 0 else [t[::-1] for t in triangles])
    return np.asarray(result)
