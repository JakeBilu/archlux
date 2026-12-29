"""Millimetre plan primitives shared by camera rays and physical takeoff."""

import math
from itertools import pairwise

from ._craft import items, number

EPS = 1e-7


def _point(raw):
    x, y = items(raw, "XY", 2)
    return tuple(number(v, "coordinate", minimum=-1e6) for v in (x, y))


def _segment(raw):
    a, b = [_point(p) for p in items(raw, "segment", 2)]
    if math.dist(a, b) <= EPS:
        raise ValueError("Measure a nonzero segment")
    return a, b


def _sub(a, b):
    return a[0]-b[0], a[1]-b[1]


def _cross(a, b):
    return a[0]*b[1] - a[1]*b[0]


def _edges(poly):
    return pairwise([*poly, poly[0]])


def _on(p, a, b):
    return (abs(_cross(_sub(p, a), _sub(b, a))) < EPS
            and all(min(u, v)-EPS <= x <= max(u, v)+EPS for x, u, v in zip(p, a, b, strict=True)))


def _intersects(a, b, c, d):
    if _on(a, c, d) or _on(b, c, d) or _on(c, a, b) or _on(d, a, b):
        return True
    ab, cd = _sub(b, a), _sub(d, c)
    return (_cross(ab, _sub(c, a))*_cross(ab, _sub(d, a)) < 0
            and _cross(cd, _sub(a, c))*_cross(cd, _sub(b, c)) < 0)


def _polygon(raw):
    poly = [_point(p) for p in items(raw, "polygon", 64)]
    if len(poly) < 3 or len(set(poly)) != len(poly) or abs(sum(_cross(a, b) for a, b in _edges(poly))) < EPS:
        raise ValueError("Provide a simple open list of three or more distinct polygon vertices")
    edges = list(_edges(poly))
    for i, (a, b) in enumerate(edges):
        for j in range(i+2, len(edges)):
            if i == 0 and j == len(edges)-1:
                continue
            if _intersects(a, b, *edges[j]):
                raise ValueError("A polygon cannot cross itself")
    return poly


def _inside(p, poly, *, border=True):
    inside = False
    x, y = p
    for (ax, ay), (bx, by) in _edges(poly):
        if (abs((x-ax)*(by-ay)-(y-ay)*(bx-ax)) < EPS
                and min(ax, bx)-EPS <= x <= max(ax, bx)+EPS
                and min(ay, by)-EPS <= y <= max(ay, by)+EPS):
            return border
        if (ay > y) != (by > y) and x < ax + (bx-ax)*(y-ay)/(by-ay):
            inside = not inside
    return inside
