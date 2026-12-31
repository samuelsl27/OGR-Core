# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
The flow on a mesh of quadrilaterals (v0.2.42, asked by OGR FEM2D).

The seepage solver takes linear triangles. A stress analysis takes other
elements too, and its flow has to give a head at every one of their nodes:
:func:`flow_triangles` says which triangles an element is for the flow, on
its own nodes and no other. It is what a six-node triangle already was, four
triangles by its mid-side nodes; now for quadrilaterals of four and of eight
nodes as well.

It is a choice, and this is what it gives. Between the nodes the head is
linear in each triangle, not the bilinear or quadratic field of the element,
so the flow converges as linear triangles do: the error of the heads falls
with the square of the size. A head linear in x and y comes out exact.
A quadrilateral of four nodes is cut by ONE of its diagonals; which one is
the choice of the least angle, and in a parallelogram, where the two are
equal or nearly, the first, so a mesh of rectangles has all its diagonals the
same way.

Author: Samuel Sáez López
"""
from __future__ import annotations

import math

#: Two diagonals whose least angles differ by less than this, in degrees,
#: are the same: the choice does not follow the round-off.
_SAME_ANGLE = 1e-6


def _twice_area(p, t) -> float:
    (x0, y0), (x1, y1), (x2, y2) = (p[i] for i in t)
    return (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)


def _least_angle(p, t) -> float:
    out = math.pi
    for k in range(3):
        a, b, c = (p[t[(k + s) % 3]] for s in range(3))
        ux, uy, vx, vy = b[0] - a[0], b[1] - a[1], c[0] - a[0], c[1] - a[1]
        out = min(out, math.atan2(ux * vy - uy * vx, ux * vx + uy * vy))
    return math.degrees(out)


def _halves(p, a, b, c, d) -> list:
    """The quadrilateral a, b, c, d in two triangles, by the diagonal whose
    least angle is the greater."""
    first = [(a, b, c), (a, c, d)]
    second = [(b, c, d), (b, d, a)]
    one = min(_least_angle(p, t) for t in first)
    other = min(_least_angle(p, t) for t in second)
    return second if other > one + _SAME_ANGLE else first


def flow_triangles(points) -> list:
    """The triangles of an element for the flow, as triples of positions in
    ``points``, all anticlockwise.

    ``points`` are the coordinates of the element's nodes, its corners
    anticlockwise and then, if it has them, its mid-side nodes: the first
    between the corners 0 and 1, the next between 1 and 2, and so on.

    * 3 nodes: itself.
    * 6 nodes: the triangle at each corner and the one of the mid-side
      nodes.
    * 4 nodes: two triangles, by one diagonal.
    * 8 nodes: the triangle at each corner, and the quadrilateral of the
      mid-side nodes by one diagonal: six.

    ``ValueError`` for another number of nodes, or when a triangle comes out
    clockwise or flat: the nodes are clockwise, or the element is so
    distorted that it has no such triangles."""
    p = [(float(x), float(y)) for x, y in points]
    n = len(p)
    if n == 3:
        out = [(0, 1, 2)]
    elif n == 6:
        out = [(0, 3, 5), (3, 1, 4), (5, 4, 2), (3, 4, 5)]
    elif n == 4:
        out = _halves(p, 0, 1, 2, 3)
    elif n == 8:
        out = [(0, 4, 7), (4, 1, 5), (5, 2, 6), (6, 3, 7),
               *_halves(p, 4, 5, 6, 7)]
    else:
        raise ValueError(f"an element of the flow has 3, 4, 6 or 8 nodes, "
                         f"not {n}")
    for t in out:
        if not _twice_area(p, t) > 0.0:
            raise ValueError(f"the triangle {t} of the element {p} is "
                             f"clockwise or flat")
    return out
