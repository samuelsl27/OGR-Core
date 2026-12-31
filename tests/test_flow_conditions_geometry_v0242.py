# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.42 — the seepage conditions of a project as lines and points, and those
on another mesh (``fem.bc_geometry``, point 6 of OGR FEM2D's request).

The references are the problem itself: the same conditions on the same mesh,
the lines the test drew them from, and a flow whose exact solution both meshes
must give.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _flow_meshes import grid  # noqa: E402

from ogr_core.fem import (  # noqa: E402
    BCType, SeepageBoundaryConditions, TimeTable)
from ogr_core.fem.bc_geometry import (  # noqa: E402
    BoundaryCondition, apply_conditions, conditions_by_boundary)
from ogr_core.fem.bc_targets import (  # noqa: E402
    assign_side, assign_to_nodes, assign_total_head_along, nodes_along)
from ogr_core.fem.seepage import SeepageSolver  # noqa: E402
from ogr_core.hydraulic import HydraulicProperties  # noqa: E402


def _bank(nx, ny):
    """A bank: the top climbs from (0, 4) to (10, 10)."""
    return grid(nx, ny, 10.0, 1.0,
                bend=lambda x, y: (x, y * (4 + 0.6 * x)))


def _conditions(mesh):
    """One of each: a reservoir on the left that follows a table, a face on
    the slope, rain on part of it, a head that varies on the right, a well at
    the base and an impermeable base."""
    bcs = SeepageBoundaryConditions(
        tables={"falls": TimeTable(((0.0, 1.0), (9.0, 0.5)))})
    assign_side(bcs, mesh, "bottom", BCType.NODAL_FLOW, 0.0)
    assign_to_nodes(bcs, mesh, nodes_along(mesh, [(0, 4), (10, 10)]),
                    BCType.UNKNOWN)
    for i in nodes_along(mesh, [(0, 0), (0, 4)]):
        bcs.add_node(i, BCType.TOTAL_HEAD, 4.0, table="falls", reservoir=True)
    assign_total_head_along(bcs, mesh, [(10, 0), (10, 10)], [8.0, 6.0])
    bcs.add_node(nodes_along(mesh, [(5, 0), (5.01, 0)])[0],
                 BCType.NODAL_FLOW, -2e-6)
    assign_to_nodes(bcs, mesh, nodes_along(mesh, [(2, 5.2), (8, 8.8)]),
                    BCType.INFILTRATION, 1e-8, vertical=True)
    return bcs


def _by_node(bcs):
    return {b.node_id: b.to_dict() for b in bcs.nodes
            if not (b.bc_type == BCType.NODAL_FLOW and b.value == 0.0
                    and not b.seepage_face)}


def _by_side(bcs):
    return {(frozenset((s.node_a, s.node_b)), s.q, s.seepage_face, s.table,
             s.vertical) for s in bcs.segments}


def _near(a, b, tol=1e-9):
    return len(a) == len(b) and all(
        abs(p[0] - q[0]) < tol and abs(p[1] - q[1]) < tol
        for p, q in zip(a, b))


def _is_line(points, wanted):
    """The line ``wanted``, from either end."""
    return _near(points, wanted) or _near(points, wanted[::-1])


class TestTheLines:
    def test_they_are_the_ones_it_was_drawn_with(self):
        mesh = _bank(10, 4)
        by = {}
        for c in conditions_by_boundary(_conditions(mesh), mesh):
            by.setdefault(c.bc_type, []).append(c)
        reservoir, varies = sorted(by[BCType.TOTAL_HEAD],
                                   key=lambda c: c.points[0][0])
        assert _is_line(reservoir.points, [(0, 0), (0, 4)])
        assert reservoir.constant and reservoir.values[0] == 4.0
        assert reservoir.reservoir and reservoir.table == "falls"
        assert _is_line(varies.points, [(10, 0), (10, 10)])
        assert not varies.constant
        assert abs(sum(varies.values) - 14.0) < 1e-9
        # the face reaches both heads, not one side short of them
        face, = by[BCType.UNKNOWN]
        assert _is_line(face.points, [(0, 4), (10, 10)])
        rain, = by[BCType.INFILTRATION]
        assert _is_line(rain.points, [(2, 5.2), (8, 8.8)])
        assert rain.vertical and set(rain.values) == {1e-8}
        # the impermeable base says nothing; the well is a point
        well, = by[BCType.NODAL_FLOW]
        assert _near(well.points, [(5, 0)]) and well.values == (-2e-6,)

    def test_on_its_own_mesh_they_are_the_conditions(self):
        mesh = _bank(10, 4)
        bcs = _conditions(mesh)
        back, missed = apply_conditions(
            conditions_by_boundary(bcs, mesh), mesh, bcs.tables)
        assert missed == [] and back.tables == bcs.tables
        a, b = _by_node(bcs), _by_node(back)
        assert a.keys() == b.keys()
        for i in a:
            assert abs(a[i].pop("value") - b[i].pop("value")) < 1e-9
            assert a[i] == b[i]
        assert _by_side(bcs) == _by_side(back)

    def test_a_finer_mesh_has_no_gaps(self):
        """Every node of the slope and of the two ends has its condition."""
        mesh, fine = _bank(10, 4), _bank(37, 9)
        lines = [c for c in conditions_by_boundary(_conditions(mesh), mesh)
                 if c.bc_type != BCType.NODAL_FLOW]
        got, missed = apply_conditions(lines, fine)
        assert missed == []
        slope = nodes_along(fine, [(0, 4), (10, 10)])
        ends = (nodes_along(fine, [(0, 0), (0, 4)])
                + nodes_along(fine, [(10, 0), (10, 10)]))
        kinds = {b.node_id: b.bc_type for b in got.nodes}
        assert set(kinds) == set(slope) | set(ends)
        assert all(kinds[i] == BCType.TOTAL_HEAD for i in ends)
        assert all(kinds[i] == BCType.UNKNOWN
                   for i in set(slope) - set(ends))

    def test_steps_of_a_head_and_two_rains_on_a_side(self):
        """Two levels side by side: between the two nodes the head goes from
        one to the other, and so does the line."""
        mesh = grid(6, 1, 6.0, 1.0)
        bcs = SeepageBoundaryConditions()
        for i in range(7):
            bcs.add_node(i, BCType.TOTAL_HEAD, 5.0 if i < 3 else 2.0)
        bcs.add_segment(7, 8, 1.0)
        bcs.add_segment(8, 7, 0.5)
        head, rain = conditions_by_boundary(bcs, mesh)
        got = sorted(zip(head.points, head.values))
        assert got == [((0, 0), 5.0), ((2, 0), 5.0), ((3, 0), 2.0),
                       ((6, 0), 2.0)]
        assert rain.values == (1.5, 1.5)

    def test_a_closed_line_and_a_point_inside(self):
        mesh = grid(4, 4, 4.0, 4.0)
        bcs = SeepageBoundaryConditions()
        for i in mesh.boundary_node_ids():
            bcs.add_node(i, BCType.TOTAL_HEAD, 3.0)
        bcs.add_node(12, BCType.PRESSURE_HEAD, 1.0)
        ring, inside = conditions_by_boundary(bcs, mesh)
        assert ring.points[0] == ring.points[-1] and len(ring.points) == 5
        assert inside.points == ((2.0, 2.0),)
        back, missed = apply_conditions([ring, inside], mesh)
        assert missed == [] and _by_node(back) == _by_node(bcs)

    def test_what_falls_outside_is_said(self):
        c = BoundaryCondition(BCType.TOTAL_HEAD, ((90.0, 0.0), (99.0, 0.0)),
                              (1.0, 1.0))
        p = BoundaryCondition(BCType.NODAL_FLOW, ((5.3, 0.0),), (1.0,))
        r = BoundaryCondition(BCType.INFILTRATION, ((90.0, 0.0), (99.0, 0.0)),
                              (1.0, 1.0))
        bcs, missed = apply_conditions([c, p, r], _bank(10, 4))
        assert bcs.nodes == [] and bcs.segments == []
        assert set(missed) == {c, p, r}


class TestTheSameProblem:
    def test_the_exact_flow_on_both_meshes(self):
        """H = 9 - 0.4 x between two ends, given on one mesh and read by
        geometry on another that shares only its corners."""
        exact = (lambda x, y: 9 - 0.4 * x + 0.25 * y)
        corners = [(0, 0), (10, 0), (10, 10), (0, 4), (0, 0)]
        one, other = _bank(10, 4), _bank(7, 11)
        bcs = SeepageBoundaryConditions()
        assign_total_head_along(bcs, one, corners,
                                [exact(*p) for p in corners])
        lines = conditions_by_boundary(bcs, one)
        assert sum(len(c.points) for c in lines) == 5
        there, missed = apply_conditions(lines, other)
        assert missed == []
        r = SeepageSolver(other, {"m": HydraulicProperties(ks=1e-5)}).solve(
            there)
        assert max(abs(h - exact(nd.x, nd.y)) for h, nd in zip(
            r.total_head, other.nodes)) < 1e-9
