# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.42 — a factor per element on the conductivity, given from outside
(``conductivity_factor``), and the discharge of a section that conserves the
water (``discharge_across``). Asked by OGR FEM2D, points 2 of its request.

References: Darcy's law through layers in series; Thiem's radial flow; the
discharge of a rectangular dam, k (H1^2 - H2^2)/(2 L) whatever its free
surface (Charnyi 1951, in Polubarinova-Kochina 1962, *Theory of Ground Water
Movement*); and the identity that a factor on the conductivity is a material
of that conductivity.
"""
from __future__ import annotations

import math
import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _flow_meshes import grid  # noqa: E402

from ogr_core.fem import BCType, SeepageBoundaryConditions, restore_derived  # noqa: E402
from ogr_core.fem.seepage import (  # noqa: E402
    SeepageSolver, TransientSeepageSolver, TransientStage,
    UnsaturatedSeepageSolver, _NewtonSystem)
from ogr_core.hydraulic import HydraulicProperties  # noqa: E402
from ogr_core.hydraulic.hydraulic_properties import PermeabilityModel  # noqa: E402

SAND = HydraulicProperties(ks=1e-5)
GARDNER = HydraulicProperties(ks=1e-5, model=PermeabilityModel.GARDNER,
                              gardner_a=4.0, gardner_n=2.0, kr_min=1e-5)


def _sides(mesh, h_left, h_right):
    bcs = SeepageBoundaryConditions()
    x0, x1 = min(n.x for n in mesh.nodes), max(n.x for n in mesh.nodes)
    for nd in mesh.nodes:
        if nd.x == x0:
            bcs.add_node(nd.id, BCType.TOTAL_HEAD, h_left)
        elif nd.x == x1:
            bcs.add_node(nd.id, BCType.TOTAL_HEAD, h_right)
    return bcs


H1, H2, L = 4.0, 1.0, 4.0


def _dam(nx=20, ny=25, soil=GARDNER, **kw):
    """A rectangular dam: water at H1 and H2, a seepage face above H2."""
    mesh = grid(nx, ny, L, 5.0)
    bcs = SeepageBoundaryConditions()
    for nd in mesh.nodes:
        for x, level in ((0.0, H1), (L, H2)):
            if nd.x == x and nd.y <= level + 1e-9:
                bcs.add_node(nd.id, BCType.TOTAL_HEAD, level)
            elif nd.x == L and nd.y > H2 + 1e-9:
                bcs.add_node(nd.id, BCType.UNKNOWN)
    solver = UnsaturatedSeepageSolver(mesh, {"m": soil}, relaxation=0.5,
                                      tolerance=1e-8, max_iterations=600,
                                      **kw)
    return mesh, solver, bcs


class TestTheFactor:
    def test_layers_in_series(self):
        """Q = dH / sum(L_i / (k f_i)), exactly on linear triangles."""
        mesh = grid(9, 3, 9.0, 2.0)
        of = [1.0 if e.centroid(mesh)[0] < 3 else 0.25
              if e.centroid(mesh)[0] < 6 else 0.01 for e in mesh.elements]
        s = SeepageSolver(mesh, {"m": SAND}, conductivity_factor=of)
        r = s.solve(_sides(mesh, 30.0, 20.0))
        q = 10.0 / sum(3.0 / (1e-5 * f) for f in (1.0, 0.25, 0.01)) * 2.0
        assert abs(sum(r.reactions[i] for i, nd in enumerate(mesh.nodes)
                       if nd.x == 0.0) - q) < 1e-12 * q
        assert all(abs(v[0] * 2.0 - q) < 1e-10 * q for v in r.velocity)
        assert r.kr == of

    def _both(self, factors, solve):
        """``solve(mesh, props, factor)`` with the factor, and with two
        materials that have it in their Ks."""
        a = solve(lambda xc, yc: "m", {"m": GARDNER}, factors)
        b = solve(lambda xc, yc: "low" if yc < 1.5 else "high",
                  {"low": replace(GARDNER, ks=GARDNER.ks * factors[0]),
                   "high": replace(GARDNER, ks=GARDNER.ks * factors[1])},
                  None)
        return a, b

    def test_it_is_a_material_of_that_conductivity(self):
        def solve(material, props, factors):
            mesh = grid(8, 10, 4.0, 5.0, material=material)
            bcs = _sides(mesh, 4.0, 1.5)
            f = factors and [factors[0] if e.centroid(mesh)[1] < 1.5
                             else factors[1] for e in mesh.elements]
            s = UnsaturatedSeepageSolver(mesh, props, relaxation=0.5,
                                         tolerance=1e-10, max_iterations=600,
                                         conductivity_factor=f)
            r = s.solve_unsaturated(bcs)
            assert r.converged, r.notes
            return r
        a, b = self._both((0.05, 2.0), solve)
        assert max(abs(x - y) for x, y in zip(
            a.total_head, b.total_head)) < 1e-9
        for v, w in zip(a.velocity, b.velocity):
            assert math.dist(v, w) < 1e-13
        # and it moves the answer (rule 7)
        c, _ = self._both((1.0, 1.0), solve)
        assert max(abs(x - y) for x, y in zip(
            a.total_head, c.total_head)) > 0.05

    def test_in_a_transient_the_storage_does_not_take_it(self):
        def solve(material, props, factors):
            mesh = grid(2, 20, 1.0, 5.0, material=material)
            f = factors and [factors[0] if e.centroid(mesh)[1] < 1.5
                             else factors[1] for e in mesh.elements]
            bcs = SeepageBoundaryConditions()
            for nd in mesh.nodes:
                if nd.y == 0.0:
                    bcs.add_node(nd.id, BCType.TOTAL_HEAD, 1.0)
            s = TransientSeepageSolver(mesh, props, time_steps=10,
                                       relaxation=1.0, tolerance=1e-10,
                                       max_picard=200, conductivity_factor=f)
            r = s.solve_transient([TransientStage(2e4, bcs=bcs)],
                                  initial_head=[4.0] * mesh.node_count)[0]
            assert r.converged, r.notes
            return r
        a, b = self._both((0.1, 0.5), solve)
        assert max(abs(x - y) for x, y in zip(
            a.total_head, b.total_head)) < 1e-8
        assert abs(a.notes["storage_change"]
                   - b.notes["storage_change"]) < 1e-9

    def test_the_rescue_solves_the_same_equations(self):
        """The residual of Newton's system at the answer of the loop, with
        the factor: zero at the free nodes. And raised to a power, the
        permeability is, and the factor is not."""
        mesh, _s, _b = _dam()
        f = [0.1 if 1.5 < e.centroid(mesh)[0] < 2.5 else 1.0
             for e in mesh.elements]
        mesh, s, bcs = _dam(conductivity_factor=f)
        r = s.solve_unsaturated(bcs)
        assert r.converged, r.notes
        import numpy as np
        R = _NewtonSystem(s, bcs).residual(np.asarray(r.total_head), 1.0)
        held = {b.node_id for b in bcs.nodes}
        worst = max(abs(v) for i, v in enumerate(R) if i not in held)
        assert worst < 1e-5 * max(abs(v) for v in r.reactions), worst
        assert s._element_kr([9.0] * mesh.node_count, 0.5) == f
        dry = s._element_kr([-3.0] * mesh.node_count)
        root = s._element_kr([-3.0] * mesh.node_count, 0.5)
        for k, half, g in zip(dry, root, f):
            assert abs(half / g - math.sqrt(k / g)) < 1e-12

    def test_a_saved_result_gets_its_velocities_back(self):
        from ogr_core.fem import SeepageResult
        mesh, _s, _b = _dam(6, 5)
        mesh, s, bcs = _dam(6, 5, conductivity_factor=[
            0.2 + 0.1 * (e.id % 5) for e in mesh.elements])
        r = s.solve_unsaturated(bcs)
        back = restore_derived(SeepageResult.from_dict(r.to_dict()), mesh,
                               {"m": GARDNER})
        big = max(math.hypot(*v) for v in r.velocity)
        assert max(math.dist(v, w) for v, w in zip(
            r.velocity, back.velocity)) < 1e-7 * big

    def test_none_is_what_it_was_to_the_bit_and_ones_are_none(self):
        _m, s, bcs = _dam(6, 5)
        a = s.solve_unsaturated(bcs)
        mesh, s, bcs = _dam(6, 5)
        s.conductivity_factor = [1.0] * len(mesh.elements)
        b = s.solve_unsaturated(bcs)
        assert a.total_head == b.total_head and a.kr == b.kr

    def test_what_is_not_a_factor_is_refused(self):
        mesh = grid(2, 1, 1.0, 1.0)
        for bad in ([1.0], [1.0, 1.0, 1.0, 0.0], [1.0, 1.0, 1.0, -1.0],
                    [1.0, 1.0, 1.0, float("nan")]):
            with pytest.raises(ValueError):
                SeepageSolver(mesh, {}, conductivity_factor=bad)


class TestADischargeThatConserves:
    def test_the_dam(self):
        """Every vertical gives the same water, that of the reactions. The
        integral of the velocities does not."""
        mesh, s, bcs = _dam()
        r = s.solve_unsaturated(bcs)
        assert r.converged, r.notes
        enters = sum(max(v, 0.0) for v in r.reactions)
        xs = [0.1, 0.77, 1.4, 2.0, 2.63, 3.3, 3.95]
        # from the top down, the left of the section is downstream
        good = [s.discharge_across(r, x, 6.0, x, -1.0) for x in xs]
        assert max(abs(q - enters) for q in good) < 1e-6 * enters, (
            good, enters)
        plain = [s.flux_through_segment(r, x, 6.0, x, -1.0, 4000)
                 for x in xs]
        assert max(abs(q - enters) for q in plain) > 0.01 * enters, plain

    def test_it_is_charnyis_as_the_capillary_zone_goes(self):
        """His dam has no flow above the free surface: the sharper the fall
        of the permeability there, the nearer."""
        exact = 1e-5 * (H1 ** 2 - H2 ** 2) / (2 * L)
        over = []
        for a in (4.0, 40.0, 400.0):
            _m, s, bcs = _dam(soil=replace(GARDNER, gardner_a=a))
            r = s.solve_unsaturated(bcs)
            assert r.converged, r.notes
            over.append(s.discharge_across(r, 1.4, 6.0, 1.4, -1.0) / exact
                        - 1.0)
        assert over[0] > over[1] > over[2] > 0.0 and over[2] < 0.03, over

    def test_uniform_flow_from_node_to_node(self):
        """H linear in x and y: exact at any angle, on a bent mesh too, with
        the sign of ``flux_through_segment``, and the opposite one if the
        section is drawn backwards. Ending elsewhere on a boundary the water
        crosses, it is off by the water of a side at most."""
        mesh = grid(7, 5, 7.0, 5.0, bend=lambda x, y: (
            x + 0.2 * math.sin(3 * y) * (0 < x < 7) * (0 < y < 5),
            y + 0.2 * math.sin(2 * x) * (0 < x < 7) * (0 < y < 5)))
        s = SeepageSolver(mesh, {"m": SAND})
        bcs = SeepageBoundaryConditions()
        for i in mesh.boundary_node_ids():
            nd = mesh.nodes[i]
            bcs.add_node(i, BCType.TOTAL_HEAD, 3 * nd.x - 2 * nd.y)
        r = s.solve(bcs)
        cases = ((((0, 1), (7, 3)), True), (((2, 0), (6, 5)), True),
                 (((7, 3), (0, 1)), True), (((0, 2), (3, 0)), True),
                 (((0, 1.3), (7, 3.1)), False), (((2.1, 0), (5.7, 5)), False))
        for (a, b), at_nodes in cases:
            dx, dy = b[0] - a[0], b[1] - a[1]
            exact = -1e-5 * (3 * -dy + -2 * dx)     # v . (tangent + 90 deg)
            off = abs(s.discharge_across(r, *a, *b) - exact)
            # at most, a side of 1 m at either end with 3e-5 through it
            assert off < (1e-16 if at_nodes else 6e-5), (a, b, off)
            assert abs(s.flux_through_segment(r, *a, *b, 20000)
                       - exact) < 1e-12

    def test_a_section_along_the_sides_of_the_mesh(self):
        mesh = grid(6, 4, 6.0, 2.0)
        s = SeepageSolver(mesh, {"m": SAND})
        r = s.solve(_sides(mesh, 8.0, 2.0))
        for x in (0.0, 1.0, 3.0, 5.0, 6.0):         # the two ends as well
            for y0, y1, sign in ((2.0, 0.0, 1), (0.0, 2.0, -1)):
                assert abs(s.discharge_across(r, x, y0, x, y1)
                           - sign * 1e-5 * 2.0) < 1e-17, (x, sign)

    def test_radial_flow(self):
        """Thiem, per radian: Q = k b dH / ln(r2/r1)."""
        errors = []
        for n in (8, 16, 32):
            mesh = grid(n, 2, 9.0, 1.0, x0=1.0)
            s = SeepageSolver(mesh, {"m": SAND}, axisymmetric=True)
            r = s.solve(_sides(mesh, 5.0, 15.0))
            qs = [s.discharge_across(r, x, 0.0, x, 1.0)
                  for x in (1.3, 4.4, 8.1)]
            assert max(qs) - min(qs) < 1e-10 * abs(qs[0])
            errors.append(abs(qs[0] / (1e-5 * 10.0 / math.log(10.0)) - 1))
        assert errors[0] > 3 * errors[1] > 9 * errors[2], errors
        assert errors[2] < 0.01

    def test_part_of_the_domain(self):
        """A slot in the wall: a section across one side of it does not count
        the water of the other."""
        mesh = grid(6, 6, 6.0, 6.0)
        mesh.elements = [e for e in mesh.elements
                         if not (2 < e.centroid(mesh)[1] < 4)]
        for k, e in enumerate(mesh.elements):
            e.id = k
        used = {i for e in mesh.elements for i in e.nodes}
        bcs = _sides(mesh, 6.0, 0.0)
        for nd in mesh.nodes:                       # nodes in the slot
            if nd.id not in used:
                bcs.add_node(nd.id, BCType.TOTAL_HEAD, 0.0)
        s = SeepageSolver(mesh, {"m": SAND})
        r = s.solve(bcs)
        for a, b in (((2.5, 6.0), (2.5, 4.0)), ((2.5, 2.0), (2.5, 0.0))):
            assert abs(s.discharge_across(r, *a, *b) - 2e-5) < 1e-16
        assert abs(s.discharge_across(r, 2.5, 6.0, 2.5, 0.0) - 4e-5) < 1e-16

    def test_no_result_and_no_section(self):
        mesh = grid(2, 2, 1.0, 1.0)
        s = SeepageSolver(mesh, {"m": SAND})
        assert math.isnan(s.discharge_across(
            s.solve(SeepageBoundaryConditions()), 0, 0, 1, 1))
        r = s.solve(_sides(mesh, 1.0, 0.0))
        assert s.discharge_across(r, 0.5, 0.5, 0.5, 0.5) == 0.0
        assert s.discharge_across(r, 5.0, 0.0, 5.0, 1.0) == 0.0
