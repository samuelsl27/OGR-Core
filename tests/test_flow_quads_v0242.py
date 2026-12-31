# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.42 — the flow on the nodes of quadrilaterals (``fem.quads``, point 1 of
OGR FEM2D's request). References: a head linear in x and y, which any
consistent element gives exactly, and the harmonic x^2 - y^2 + x y, whose
error must fall with the square of the size.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ogr_core.fem import (  # noqa: E402
    BCType, Element, Mesh, Node, SeepageBoundaryConditions)
from ogr_core.fem.quads import flow_triangles  # noqa: E402
from ogr_core.fem.seepage import SeepageSolver  # noqa: E402
from ogr_core.hydraulic import HydraulicProperties  # noqa: E402


def _bend(x, y):
    """Moves the inside of the unit square and not its sides."""
    w = 0.08 * math.sin(math.pi * x) * math.sin(math.pi * y)
    return x + w * math.sin(5 * y), y + w * math.cos(4 * x)


def _quads(n, eight):
    """The unit square in n x n bent quadrilaterals: the flow's mesh."""
    ids: dict = {}
    nodes, elements = [], []

    def node(i, j):                         # in halves of a cell
        if (i, j) not in ids:
            ids[i, j] = len(nodes)
            nodes.append(Node(len(nodes), *_bend(i / (2 * n), j / (2 * n))))
        return ids[i, j]
    for j in range(0, 2 * n, 2):
        for i in range(0, 2 * n, 2):
            at = [(i, j), (i + 2, j), (i + 2, j + 2), (i, j + 2)]
            if eight:
                at += [(i + 1, j), (i + 2, j + 1), (i + 1, j + 2), (i, j + 1)]
            mine = [node(*a) for a in at]
            for t in flow_triangles([(nodes[k].x, nodes[k].y) for k in mine]):
                elements.append(Element(
                    len(elements), tuple(mine[k] for k in t), "m"))
    return Mesh(nodes=nodes, elements=elements, target_size=1.0 / n)


def _error(n, eight, head):
    mesh = _quads(n, eight)
    assert abs(mesh.total_area() - 1.0) < 1e-12
    assert mesh.is_conforming()
    bcs = SeepageBoundaryConditions()
    for i in mesh.boundary_node_ids():
        bcs.add_node(i, BCType.TOTAL_HEAD,
                     head(mesh.nodes[i].x, mesh.nodes[i].y))
    r = SeepageSolver(mesh, {"m": HydraulicProperties(ks=1e-5)}).solve(bcs)
    assert r.converged and len(r.total_head) == mesh.node_count
    return max(abs(h - head(nd.x, nd.y))
               for h, nd in zip(r.total_head, mesh.nodes))


class TestTheFlowOnQuadrilaterals:
    def test_a_linear_head_is_exact(self):
        for eight in (False, True):
            assert _error(5, eight, lambda x, y: 3 + 2 * x - 7 * y) < 1e-12

    def test_the_error_falls_with_the_square_of_the_size(self):
        def head(x, y):
            return x * x - y * y + x * y
        for eight in (False, True):
            e = [_error(n, eight, head) for n in (4, 8, 16, 32)]
            assert e[-1] < 1e-3, e
            assert 3.0 < e[1] / e[2] < 5.0 and 3.0 < e[2] / e[3] < 5.0, e


SQUARE = [(0, 0), (2, 0), (2, 2), (0, 2)]
MIDS = [(1, 0), (2, 1), (1, 2), (0, 1)]


def _area(points):
    out = 0.0
    for t in flow_triangles(points):
        (a, b), (c, d), (e, f) = (points[k] for k in t)
        out += ((c - a) * (f - b) - (e - a) * (d - b)) / 2.0
    return out


class TestTheTriangles:
    def test_how_many_and_all_the_area(self):
        for points, count, area in (
                (SQUARE[:3], 1, 2.0), (SQUARE, 2, 4.0),
                (SQUARE[:3] + [(1, 0), (2, 1), (1, 1)], 4, 2.0),
                (SQUARE + MIDS, 6, 4.0)):
            tri = flow_triangles(points)
            assert len(tri) == count
            assert {k for t in tri for k in t} == set(range(len(points)))
            assert _area(points) == area

    def test_the_diagonal_of_the_greater_least_angle(self):
        kite = [(0, 0), (4, -1), (5, 0), (4, 1)]    # the short diagonal
        assert flow_triangles(kite) == [(1, 2, 3), (1, 3, 0)]

    def test_a_corner_that_goes_in_is_cut_from_there(self):
        """The other diagonal would give a triangle outside of it."""
        dart = [(0, 0), (3, -1), (1, 0), (3, 1)]
        assert flow_triangles(dart) == [(0, 1, 2), (0, 2, 3)]
        turned = dart[1:] + dart[:1]
        assert all(2 in {(k + 1) % 4 for k in t} and 0 in
                   {(k + 1) % 4 for k in t} for t in flow_triangles(turned))

    def test_the_same_way_in_every_rectangle(self):
        for w, h in ((1, 1), (3, 1), (0.1, 0.3), (1e3, 7)):
            for x in (0.0, 0.1, 1234.567):
                assert flow_triangles([(x, 0), (x + w, 0), (x + w, h),
                                       (x, h)]) == [(0, 1, 2), (0, 2, 3)]

    def test_what_is_refused(self):
        for bad in (SQUARE[::-1], SQUARE + MIDS[:1], SQUARE[:2],
                    [(0, 0), (1, 0), (2, 0)],
                    [(0, 0), (1, 1), (1, 0), (0, 1)]):      # crossed
            with pytest.raises(ValueError):
                flow_triangles(bad)
