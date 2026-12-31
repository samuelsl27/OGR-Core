# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.42 — the infiltration per horizontal length, the total head that varies
along a line and the imposed pore pressure (point 3 of OGR FEM2D's request),
and the states of a transient between its stages (``on_step``, point 5).

References: the water a rain gives is its rate times the horizontal length it
falls on; a head linear in x and y solves the flow equation; and the diffusion
into a half-space after a sudden change at its face (Carslaw and Jaeger 1959,
*Conduction of Heat in Solids*, section 2.5).
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _flow_meshes import grid  # noqa: E402

from ogr_core.fem import (  # noqa: E402
    BCType, SeepageBoundaryConditions, SegmentBC, TimeTable)
from ogr_core.fem.bc_targets import (  # noqa: E402
    assign_pore_pressure, assign_side, assign_to_nodes,
    assign_total_head_along)
from ogr_core.fem.seepage import (  # noqa: E402
    SeepageSolver, TransientSeepageSolver, TransientStage)
from ogr_core.hydraulic import HydraulicProperties  # noqa: E402

SAND = HydraulicProperties(ks=1e-5)


def _slope():
    """10 m wide, 4 m high on the left and 10 on the right: the top climbs
    3 in 5."""
    return grid(10, 4, 10.0, 1.0, bend=lambda x, y: (x, y * (4 + 0.6 * x)))


def _top(mesh):
    return [nd.id for nd in mesh.nodes
            if abs(nd.y - (4 + 0.6 * nd.x)) < 1e-9]


class TestVerticalInfiltration:
    def _enters(self, **kw):
        mesh = _slope()
        bcs = SeepageBoundaryConditions()
        n = assign_to_nodes(bcs, mesh, _top(mesh), BCType.INFILTRATION, 1e-7,
                            **kw)
        assert n == 10
        assign_side(bcs, mesh, "bottom", BCType.TOTAL_HEAD, 0.0)
        r = SeepageSolver(mesh, {"m": SAND}).solve(bcs)
        assert r.converged
        return -sum(r.reactions[nd.id] for nd in mesh.nodes if nd.y == 0.0)

    def test_the_rain_on_a_slope(self):
        assert abs(self._enters(vertical=True) - 1e-6) < 1e-18
        # normal to it, on its own length
        assert abs(self._enters() - 1e-7 * math.hypot(10, 6)) < 1e-18

    def _loads(self, axisymmetric=False):
        mesh = _slope()
        bcs = SeepageBoundaryConditions()
        assign_side(bcs, mesh, "right", BCType.INFILTRATION, 1.0,
                    vertical=True)
        assign_to_nodes(bcs, mesh, _top(mesh), BCType.INFILTRATION, 1.0,
                        vertical=True)
        s = SeepageSolver(mesh, {"m": SAND}, axisymmetric=axisymmetric)
        return s.assemble(bcs)[3]

    def test_a_vertical_side_takes_nothing(self):
        assert abs(sum(self._loads()) - 10.0) < 1e-12

    def test_about_an_axis_it_falls_on_the_plan(self):
        """Per radian, R^2/2."""
        assert abs(sum(self._loads(True)) - 50.0) < 1e-11

    def test_it_is_kept_and_only_written_when_it_is(self):
        s = SegmentBC(1, 2, 3.0, vertical=True)
        assert SegmentBC.from_dict(s.to_dict()) == s
        assert "vertical" not in SegmentBC(1, 2, 3.0).to_dict()
        bcs = SeepageBoundaryConditions(
            tables={"t": TimeTable(((0.0, 1.0), (1.0, 3.0)))})
        bcs.add_segment(0, 1, 2.0, table="t", vertical=True)
        step = bcs.over(0.0, 1.0).segments[0]
        assert step.vertical and step.q == 4.0

    def test_with_another_condition_it_is_refused(self):
        with pytest.raises(ValueError):
            assign_to_nodes(SeepageBoundaryConditions(), _slope(), [0],
                            BCType.TOTAL_HEAD, 1.0, vertical=True)


class TestAHeadThatVariesAndAPressure:
    def test_a_head_linear_in_the_plane(self):
        """H = 20 - 0.3 x + 0.1 y given by its corners alone: exact at every
        node."""
        mesh = _slope()
        corners = [(0, 0), (10, 0), (10, 10), (0, 4), (0, 0)]
        bcs = SeepageBoundaryConditions()
        ids = assign_total_head_along(
            bcs, mesh, corners, [20 - 0.3 * x + 0.1 * y for x, y in corners])
        assert set(ids) == mesh.boundary_node_ids()
        r = SeepageSolver(mesh, {"m": SAND}).solve(bcs)
        assert max(abs(h - (20 - 0.3 * nd.x + 0.1 * nd.y)) for h, nd in zip(
            r.total_head, mesh.nodes)) < 1e-12

    def test_a_head_per_point(self):
        with pytest.raises(ValueError):
            assign_total_head_along(SeepageBoundaryConditions(), _slope(),
                                    [(0, 0), (1, 0)], [1.0])

    def test_the_pore_pressure_is_the_one_given(self):
        mesh = _slope()
        bcs = SeepageBoundaryConditions()
        top = _top(mesh)
        assert assign_pore_pressure(bcs, mesh, top, 35.0, 10.0) == len(top)
        assign_side(bcs, mesh, "bottom", BCType.TOTAL_HEAD, 2.0)
        r = SeepageSolver(mesh, {"m": SAND}, gamma_w=10.0).solve(bcs)
        assert all(abs(r.pore_pressure[i] - 35.0) < 1e-12 for i in top[1:])
        for bad in (0.0, -1.0, float("nan")):
            with pytest.raises(ValueError):
                assign_pore_pressure(bcs, mesh, top, 1.0, bad)


KS, SS = 1e-5, 1e-3
CV = KS / SS


def _column(steps):
    """10 m of saturated soil at H = 0 whose base goes to H = 1 at t = 0."""
    mesh = grid(1, 200, 0.05, 10.0, y0=-60.0)
    s = TransientSeepageSolver(
        mesh, {"m": HydraulicProperties(ks=KS, specific_storage=SS)},
        relaxation=1.0, tolerance=1e-12, time_steps=steps)
    bcs = SeepageBoundaryConditions()
    for i in (0, 1):
        bcs.add_node(i, BCType.TOTAL_HEAD, 1.0)
    return mesh, s, bcs


class TestTheStatesBetweenStages:
    STAGES = (50.0, 200.0)

    def _run(self, on_step=None, steps=40):
        mesh, s, bcs = _column(steps)
        return mesh, s.solve_transient(
            [TransientStage(t, bcs=bcs) for t in self.STAGES],
            initial_head=[0.0] * mesh.node_count, on_step=on_step)

    def test_one_per_step_and_the_same_answer(self):
        seen = []
        _m, with_it = self._run(lambda *a: seen.append(a))
        _m, without = self._run()
        for a, b in zip(with_it, without):
            assert a.total_head == b.total_head
            assert a.velocity == b.velocity
            assert a.notes == b.notes and a.iterations == b.iterations
        assert [k for k, _t, _r in seen] == [0] * 40 + [1] * 40
        times = [t for _k, t, _r in seen]
        assert times[39] == 50.0 and times[-1] == 200.0
        assert all(b > a for a, b in zip(times, times[1:]))
        assert seen[39][2] is with_it[0] and seen[-1][2] is with_it[1]
        assert all(r.converged and len(r.velocity) == 400
                   for _k, _t, r in seen)

    def test_the_velocity_at_the_middle_of_a_stage(self):
        """v = k dH erfc'(z / 2 sqrt(cv t)): exp(-z^2/4 cv t) k / sqrt(pi cv
        t), at every time and not only at the end."""
        seen = []
        mesh, _r = self._run(lambda k, t, r: seen.append((t, r)), steps=200)
        for t, r in seen[60::35]:
            for e in (0, 21, 60):
                z = mesh.elements[e].centroid(mesh)[1] + 60.0
                exact = (KS * math.exp(-z * z / (4 * CV * t))
                         / math.sqrt(math.pi * CV * t))
                assert abs(r.velocity[e][1] - exact) < 0.03 * (
                    KS / math.sqrt(math.pi * CV * t)), (t, z)
        # constant over the stage, as FEM2D had to take it, is far off
        assert seen[210][1].velocity[0][1] > 1.5 * seen[-1][1].velocity[0][1]
