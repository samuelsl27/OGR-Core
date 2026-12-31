# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.42 — ``build_regions(..., drawn_vertices=True)`` gives the vertices of
the drawing back to the bit (asked by OGR FEM2D: they came back moved by
about 1e-9). The reference is the drawing itself.
"""
from __future__ import annotations

import math

from ogr_core.geometry.boundary import Boundary, BoundaryType
from ogr_core.geometry.primitives import Polyline, Vertex
from ogr_core.geometry.regions import build_regions

#: Coordinates that no decimal grid holds.
EXT = [(0.1234567890123, 0.0), (70.98765432109876, 1 / 3),
       (70.98765432109876, 20.111111111111114), (41.23456789012345, 33.3 / 7),
       (0.1234567890123, 40 / 3)]
CUT = [(0.1234567890123, 2 / 3), (35.70000000000123, 3.1415926535),
       (70.98765432109876, 5.4321098765)]
LENS = [(20.0000000012345, 1.1), (24.000000004567, 1.1000000023),
        (22.123456789, 2.0000000071)]


def _b(points, kind, closed):
    return Boundary(polyline=Polyline([Vertex(*p) for p in points],
                                      closed=closed), btype=kind)


def _regions(**kw):
    return build_regions(_b(EXT, BoundaryType.EXTERNAL, True),
                         [_b(CUT, BoundaryType.MATERIAL, False),
                          _b(LENS, BoundaryType.MATERIAL, True)], **kw)


def _nodes(regions):
    return {(v.x, v.y) for r in regions for ring in (r.polygon, *r.holes)
            for v in ring.vertices}


class TestTheDrawingsVertices:
    def test_they_come_back_to_the_bit(self):
        drawn = set(EXT + CUT + LENS)
        assert drawn <= _nodes(_regions(drawn_vertices=True))
        # and that is what the option does: without it none is lost, they
        # are up to a step of the grid away
        plain = _nodes(_regions())
        assert not drawn <= plain
        for d in drawn:
            gap = min(math.dist(d, p) for p in plain)
            assert gap < 1e-6, (d, gap)

    def test_the_regions_are_the_same(self):
        a, b = _regions(), _regions(drawn_vertices=True)
        assert len(a) == len(b) == 3
        for r, s in zip(a, b):
            assert len(r.polygon.vertices) == len(s.polygon.vertices)
            assert len(r.holes) == len(s.holes)
            assert abs(r.area - s.area) < 1e-4
            assert r.material_id == s.material_id
            assert r.inside_point == s.inside_point

    def test_a_shared_node_is_the_same_in_all_its_regions(self):
        """Every side of the cut is a side of the two regions it parts."""
        sides: dict = {}
        for r in _regions(drawn_vertices=True):
            for ring in (r.polygon, *r.holes):
                vs = [(v.x, v.y) for v in ring.vertices]
                for a, b in zip(vs, vs[1:] + vs[:1]):
                    sides.setdefault(frozenset((a, b)), []).append(1)
        for a, b in zip(CUT, CUT[1:]):
            assert len(sides[frozenset((a, b))]) == 2
        for a, b in zip(LENS, LENS[1:] + LENS[:1]):
            assert len(sides[frozenset((a, b))]) == 2

    def test_a_node_the_builder_adds_stays_where_it_was(self):
        """Two cuts that cross: the crossing is no vertex of the drawing."""
        other = _b([(50.1, 1 / 3 - 5), (51.3, 60.0)], BoundaryType.MATERIAL,
                   False)
        args = (_b(EXT, BoundaryType.EXTERNAL, True),
                [_b(CUT, BoundaryType.MATERIAL, False), other])
        plain = _nodes(build_regions(*args))
        exact = _nodes(build_regions(*args, drawn_vertices=True))
        added = exact - set(EXT + CUT)
        assert len(added) == 3 and added <= plain

    def test_two_vertices_closer_than_the_grid_do_not_share_a_node(self):
        """Both are the rounding of one node: the nearest takes it, and the
        ring keeps its number of vertices, none repeated."""
        near = (30.0, 2 / 3 + 3e-8)
        cut = [(0.1234567890123, 2 / 3), (30.0, 2 / 3), near,
               (70.98765432109876, 5.4321098765)]
        for r in build_regions(_b(EXT, BoundaryType.EXTERNAL, True),
                               [_b(cut, BoundaryType.MATERIAL, False)],
                               drawn_vertices=True):
            vs = [(v.x, v.y) for v in r.polygon.vertices]
            assert len(set(vs)) == len(vs)

    def test_a_welded_end_stays_welded(self):
        """An end drawn 10 cm short of the External is moved onto it: it is
        not put back where it was drawn."""
        short = [(0.2234567890123, 2 / 3), *CUT[1:]]
        nodes = _nodes(build_regions(
            _b(EXT, BoundaryType.EXTERNAL, True),
            [_b(short, BoundaryType.MATERIAL, False)], drawn_vertices=True))
        assert short[0] not in nodes and short[1] in nodes
