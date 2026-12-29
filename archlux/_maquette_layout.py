"""Rectilinear slab decomposition, keyed seam layout and build-plate packing.

All coordinates here are *print* millimetres. The donor's tongue projects
into the next tile, so that projection must be budgeted before choosing the
cut. Reversing the direction can save an entire row of tiles on an L plan.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import combinations, pairwise

Rect = tuple[float, float, float, float]
Box = tuple[float, float, float, float, float, float]
EPS = 1e-7
MIN_STRIP = 1.2
REACH = 2.8
WEB = 0.8


def intersect(a: Rect, b: Rect) -> Rect | None:
    x, y, u, v = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    if u - x > EPS and v - y > EPS:
        return x, y, u, v
    return None


def extent(rects: list[Rect]) -> Rect:
    return tuple(op(r[i] for r in rects) for i, op in enumerate((min, min, max, max)))


def plan_rect(box: Box) -> Rect:
    return box[0], box[1], box[3], box[4]


def outline_rectangles(outline, scale: int) -> list[Rect]:
    """Scan-convert a simple orthogonal ring into disjoint horizontal bands."""
    points = [(x / scale, y / scale) for x, y in outline]
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()
    if len(points) < 4 or not all(math.isfinite(t) for p in points for t in p):
        raise ValueError("Supply at least four finite XY corners for the slab outline")
    edges = []
    for (x, y), (u, v) in pairwise(points + [points[0]]):
        if (x == u) == (y == v):
            raise ValueError("Slab outline edges must be nonzero and axis-aligned")
        edges.append((min(x, u), min(y, v), max(x, u), max(y, v)))
    for (i, a), (j, b) in combinations(enumerate(edges), 2):
        dx = min(a[2], b[2]) - max(a[0], b[0])
        dy = min(a[3], b[3]) - max(a[1], b[1])
        if dx >= 0 and dy >= 0 and (j - i not in (1, len(edges) - 1) or dx > 0 or dy > 0):
            raise ValueError("Slab outline crosses or doubles back on itself")
    result = []
    for y, v in pairwise(sorted({p[1] for p in points})):
        xs = sorted(x for x, lo, _, hi in edges if lo <= y < hi)
        result.extend((x, y, u, v) for x, u in zip(xs[::2], xs[1::2]))
    if not result:
        raise ValueError("Empty slab outline")
    return result


def _merge(spans):
    merged = []
    for a, b in sorted(spans):
        if merged and merged[-1][1] >= a - EPS:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return merged


def covered(patch: Rect, rects: list[Rect]) -> bool:
    """Return whether every point of a patch lies on a slab, even across bands."""
    x, y, u, v = patch
    if any(a <= x + EPS and b <= y + EPS and c >= u - EPS and d >= v - EPS for a, b, c, d in rects):
        return True
    pieces = [r for s in rects if (r := intersect(patch, s))]
    edges = sorted({x, u, *(p[i] for p in pieces for i in (0, 2))})
    for a, b in pairwise(edges):
        if b - a < EPS:
            continue
        spans = _merge((p[1], p[3]) for p in pieces if p[0] <= a and p[2] >= b)
        if len(spans) != 1 or spans[0][0] > y + EPS or spans[0][1] < v - EPS:
            return False
    return True


def components(rects: list[Rect]) -> list[list[Rect]]:
    """Only area or a shared edge joins material. A corner contact does not."""
    todo = rects.copy()
    groups = []
    while todo:
        group = [todo.pop()]
        for a in group:
            for b in todo.copy():
                dx, dy = (min(a[i+2], b[i+2]) - max(a[i], b[i]) for i in (0, 1))
                if min(dx, dy) >= -EPS and max(dx, dy) > EPS:
                    todo.remove(b)
                    group.append(b)
        groups.append(group)
    return groups


@dataclass
class Cell:
    rect: Rect
    slabs: list[Rect]
    boxes: list[Box]
    keys: list[dict] = field(default_factory=list)


@dataclass
class Layout:
    cells: list[Cell]
    cuts: list[dict]
    rotated: bool
    score: tuple


def _axis_options(axis, bounds, limit, obstacles, keepouts, hints):
    """Shortest paths across candidate cuts, retaining balanced alternatives."""
    lo, hi = bounds[axis], bounds[axis+2]
    length = hi - lo
    if round(length, 8) <= limit:
        return [(0.0, [lo, hi])]
    if limit <= REACH + 2 * MIN_STRIP:
        return []
    # Besides thresholds and partition faces, include the balanced grid, both
    # packing limits and the ends of forbidden strips. This keeps a thin last
    # tile from appearing when a plan is only just too large for one plate.
    capacity = limit - REACH
    n = math.ceil((length - REACH) / capacity)
    if n > 256:
        raise ValueError("Plan requires more than 256 tiles along an axis")
    spans = {(s[axis], s[axis+2]) for s in obstacles}
    forbidden = [(p[axis] - WEB, p[axis+2] + WEB) for p in keepouts]
    candidates = set(hints)
    for a, b in spans:
        candidates.update((a, b, a + MIN_STRIP, b - MIN_STRIP))
    for a, b in forbidden:
        candidates.update((a, b))
    for count in (n, n + 1):
        for i in range(1, count):
            mid = lo + i * length / count
            candidates.update((mid, lo + i * capacity, hi - limit - (count - i - 1) * capacity))

    def valid(t):
        if min(t - lo, hi - t) < 2 * MIN_STRIP:
            return False
        if any(a + EPS < t < b - EPS for a, b in forbidden):
            return False
        return not any(a + EPS < t < b - EPS and min(t - a, b - t) < MIN_STRIP - EPS for a, b in spans)

    nodes = [lo, *sorted({round(t, 8) for t in candidates if valid(round(t, 8))}), hi]
    # Retain a few paths, as a large empty corner of an L can make an
    # otherwise less attractive grid use fewer actual parts.
    paths = [[(0., [lo])]]
    ideal = length / n
    minimum_width = max(REACH + 2 * WEB, 2 * MIN_STRIP)
    penalties = {"doorway": 0., "partition": 0.04, "outline": 0.08}
    for j, end in enumerate(nodes[1:], 1):
        options = []
        cap = limit if end == hi else capacity
        seam_cost = 0. if end == hi else penalties.get(hints.get(end), 0.6)
        for k in range(j - 1, -1, -1):
            width = end - nodes[k]
            if width > cap + 1e-9:
                break
            if width < minimum_width:
                continue
            penalty = ((width - ideal) / ideal) ** 2 + seam_cost
            options.extend((cost + penalty, path + [end]) for cost, path in paths[k])
        paths.append(sorted(options, key=lambda p: (len(p[1]), *p))[:6])
    return paths[-1]


def _seam_spans(left, right, axis, cut):
    other = 1 - axis
    a = [(r[other], r[other+2]) for r in left if abs(r[axis+2] - cut) < EPS]
    b = [(r[other], r[other+2]) for r in right if abs(r[axis] - cut) < EPS]
    return _merge((max(x, y), min(u, v)) for x, u in a for y, v in b if min(u, v) > max(x, y) + EPS)


def _key(cells, i, j, axis, cut, start, end, gap, keepouts, reverse):
    """A full-depth stepped T head drops into a matching through mortise."""
    if reverse:
        i, j = j, i
    donor, receiver = cells[i], cells[j]

    def rect(a, b, c, d):
        if reverse:
            a, c = 2 * cut - c, 2 * cut - a
        return (a, b, c, d) if axis == 0 else (b, a, d, c)

    # Find sound material on both sides of the seam. Never open a mortise
    # through a socket, a thin part of the outline or a perpendicular key.
    margin = WEB + gap
    forbidden = keepouts + [r for cell in (donor, receiver) for key in cell.keys for r in key["rects_mm"]]
    for half in (2.6, 1.8, 1.4):
        pad = half + margin
        if end - start < pad * 2:
            continue
        mid = (start + end) / 2
        trials = {mid, start + pad, end - pad}
        for r in forbidden + donor.slabs + receiver.slabs:
            trials.update((r[1-axis] - pad, r[3-axis] + pad))
        for t in sorted(trials, key=lambda x: (abs(x - mid), x)):
            if not start + pad - EPS <= t <= end - pad + EPS:
                continue
            a, b = t - pad, t + pad
            if not covered(rect(cut - WEB, a, cut, b), donor.slabs):
                continue
            if not covered(rect(cut, a, cut + REACH + margin, b), receiver.slabs):
                continue
            if any(intersect(rect(cut - WEB, a, cut + REACH + margin, b), r) for r in forbidden):
                continue
            for cell, mate, kind, d in ((donor, j, "tenon", 0.), (receiver, i, "mortise", gap)):
                neck = half * 0.55 + d
                shoulder = cut + 1.4 - d
                blocks = [rect(cut, t - neck, shoulder, t + neck),
                          rect(shoulder, t - half - d, cut + REACH + d, t + half + d)]
                cell.keys.append(dict(kind=kind, mate=mate, axis="xy"[axis], cut_mm=cut, at_mm=t,
                                      span_mm=[start, end], clearance_mm=gap, rects_mm=blocks))
            return True
    return False


def _join(cells, gap, keepouts, reverse):
    for i, a in enumerate(cells):
        for j, b in enumerate(cells):
            for axis in (0, 1):
                cut = a.rect[axis+2]
                if abs(cut - b.rect[axis]) > EPS:
                    continue
                for lo, hi in _seam_spans(a.slabs, b.slabs, axis, cut):
                    if not _key(cells, i, j, axis, cut, lo, hi, gap, keepouts, reverse[axis]):
                        return False
    return True


def _directions(axis, bounds, limit, obstacles, keepouts, hints):
    for cost, nodes in _axis_options(axis, bounds, limit, obstacles, keepouts, hints):
        yield cost, nodes, False
    if round(bounds[axis+2] - bounds[axis], 8) <= limit:
        return

    def flip(r):
        return (-r[2], r[1], -r[0], r[3]) if axis == 0 else (r[0], -r[3], r[2], -r[1])

    options = _axis_options(axis, flip(bounds), limit, list(map(flip, obstacles)),
                            list(map(flip, keepouts)), {-t: hint for t, hint in hints.items()})
    for cost, nodes in options:
        yield cost, [-x for x in nodes[::-1]], True


def _clip_grid(slabs, boxes, xx, yy):
    cells = []
    for y, v in pairwise(yy):
        for x, u in pairwise(xx):
            rect = (x, y, u, v)
            pieces = [p for r in slabs if (p := intersect(r, rect))]
            solids = []
            for box in boxes:
                clip = intersect(plan_rect(box), rect)
                if clip:
                    a, b, c, d = clip
                    solids.append((a, b, box[2], c, d, box[5]))
            if not pieces:
                if solids:
                    # Never silently lose an overhanging wall in a notch.
                    return []
                continue
            if len(components(pieces)) == 1:
                cells.append(Cell(rect, pieces, solids))
                continue
            # A cut across a U can leave two separate arms in one grid cell.
            # Give each its own tile and only its own walls and fixtures.
            for group in components(pieces + [plan_rect(s) for s in solids]):
                feet = [p for p in pieces if p in group]
                if not feet:
                    return []
                cells.append(Cell(rect, feet, [s for s in solids if plan_rect(s) in group]))
    return cells


def partition(slabs: list[Rect], boxes: list[Box], keepouts: list[Rect], hints: list[dict],
              bed, gap: float) -> Layout:
    """Minimize nonempty tiles, then seam cost and imbalance in both orientations."""
    obstacles = slabs + [plan_rect(b) for b in boxes]
    bounds = extent(obstacles)
    full_rectangle = len(slabs) == 1 and slabs[0] == bounds
    best = None
    for rotated in (False, True) if bed[0] != bed[1] else (False,):
        # Only a full rectangle is guaranteed to occupy every grid cell.
        # Ignoring key projection here gives a lower bound on tile count.
        if full_rectangle and best:
            least = math.prod(math.ceil(round(bounds[k+2]-bounds[k], 8)/bed[1-k if rotated else k])
                              for k in (0, 1))
            if least > len(best.cells):
                continue
        xs, ys = [list(_directions(k, bounds, bed[1-k if rotated else k], obstacles, keepouts, hints[k]))
                  for k in (0, 1)]
        for xc, xx, rx in xs:
            for yc, yy, ry in ys:
                count = (len(xx)-1)*(len(yy)-1)
                if count > 1024:
                    raise ValueError("Plan grid exceeds 1024 tiles")
                rank = (round(xc + yc, 9), rotated, rx, ry)
                if full_rectangle and best and (count, *rank) >= best.score:
                    continue
                cells = _clip_grid(slabs, boxes, xx, yy)
                if not cells:
                    continue
                score = (len(cells), *rank)
                if best and score >= best.score:
                    continue
                if not _join(cells, gap, keepouts, (rx, ry)):
                    continue
                cuts = [dict(axis="xy"[k], at_mm=t, reason=hints[k].get(t, "balanced"))
                        for k, nodes in enumerate((xx, yy)) for t in nodes[1:-1]]
                best = Layout(cells, cuts, rotated, score)
        if best and len(best.cells) == 1:
            break
    if best is None:
        raise ValueError("No safe keyed seam plan. Check slab connectivity, registration, wall strips and bed size.")
    return best


def pack_plates(parts: list[dict], bed, gap=2.0) -> list[list[str]]:
    """Deterministic first fit at free rectangle corners, with a part-to-part gap."""
    plates = []
    for part in sorted(parts, key=lambda p: -math.prod(p["size_mm"][:2])):
        w, h = part["size_mm"][:2]
        for n, items in enumerate([*plates, []], 1):
            xs = {0., *(u + gap for _, _, u, _, _ in items)}
            ys = {0., *(v + gap for _, _, _, v, _ in items)}
            options = ((x, y) for y in sorted(ys) if y + h <= bed[1]
                       for x in sorted(xs) if x + w <= bed[0])
            spot = next(((x, y) for x, y in options if all(
                x >= u + gap or x + w + gap <= a or y >= v + gap or y + h + gap <= b
                for a, b, u, v, _ in items)), None)
            if spot is not None:
                x, y = spot
                if not items:
                    plates.append(items)
                items.append((x, y, x + w, y + h, part["tile_id"]))
                part.update(batch=n, plate_origin_mm=[x, y])
                break
    return [[item[-1] for item in plate] for plate in plates]
