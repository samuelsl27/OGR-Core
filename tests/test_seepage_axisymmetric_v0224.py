# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.24 — axisymmetric seepage (``SeepageSolver(axisymmetric=True)``),
asked for by OGR FEM2D (its spec 017, D2): r = x, the axis at x = 0, every
flow per radian.

What is checked, and against what:

* **Thiem (1906)**, steady radial flow to a well in a confined aquifer of
  thickness b: h(r) = h_w + (H - h_w) ln(r/r_w) / ln(r_e/r_w), with the
  discharge per radian Q/(2 pi) = k b (H - h_w) / ln(r_e/r_w).
  - Heads prescribed at both radii, on a mesh graded geometrically in r
    (r_i = r_w rho^i): every column of the mesh has the same conductance
    per radian, k b r_m / dr = k b / (2 tanh(delta/2)), delta = ln rho,
    r_m = (r_i + r_i+1)/2 (the integral of r over the column's two
    triangles over its area). The discrete heads are then linear in i,
    as ln r is, so they ARE Thiem's at the nodes, and the discrete
    discharge is k b (H - h_w) / (2 N tanh(delta/2)), which tends to
    Thiem's as delta^2/12. Both closed forms are checked to round-off, and
    the limit with the rate.
  - The discharge Q imposed as an infiltration on the well's wall and the
    head H at r_e (FEM2D's case 039, VER-GW-15): the far boundary returns
    Q/(2 pi) to round-off (the wall's load integrates q r over the wall);
    the head on the wall, averaged over it, tends to Thiem's as delta^2;
    and the discharge through a vertical section at the middle radius of
    a column, ``flux_through_segment``, tends to Q/(2 pi) as delta^2.
    The heads at the two corners of the wall converge only as delta: the
    two triangles of a column weigh r differently ((r_i + 2 r_i+1)/3 and
    (2 r_i + r_i+1)/3), so the discrete field is not exactly level in y
    next to a flux boundary. Found here; FEM2D is told.
* **Uniform vertical flow**: h linear in y is exact for the continuous
  axisymmetric problem and lies in the T3 space, so the heads are exact to
  round-off on any mesh touching the axis, and the discharge through any
  horizontal section of radius R is k i R^2 / 2 per radian.
* **Rule 7**: h linear in r is the exact plane solution between two
  prescribed heads, and not the axisymmetric one: the option moves the
  heads by metres.
* **Theis (1935)**, transient drawdown of a well pumping Q from a confined
  aquifer of transmissivity T = k b and storativity S = Ss b:
  s = Q/(4 pi T) W(u), u = r^2 S/(4 T t), W the exponential integral.
  This is what checks the lumped mass weighted with r: within 1 % with
  80 columns and 20 steps per stage, within 0.5 % with 160 and 40.
* **The closed-form integrals**: the infiltration of a side, the integral
  of N_i q r ds; the lumped mass, the integral of N_i r dA, whose sum over
  a rectangle is b (r2^2 - r1^2)/2 (Pappus).
* **The rescue's own matrices** (``_NewtonSystem``, which assembles its
  K0 without ``assemble``) carry the same weight.
* With the option off, the plane solve: the same bits and no note.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from scipy.special import exp1  # noqa: E402

from ogr_core.geometry import Polyline, Vertex  # noqa: E402
from ogr_core.geometry.regions import MaterialRegion  # noqa: E402
from ogr_core.hydraulic import HydraulicProperties  # noqa: E402
from ogr_core.fem.generator import generate_mesh  # noqa: E402
from ogr_core.fem.mesh import Element, Mesh, Node  # noqa: E402
from ogr_core.fem.seepage import (  # noqa: E402
    BCType,
    SeepageBoundaryConditions,
    SeepageSolver,
    TransientSeepageSolver,
    TransientStage,
    UnsaturatedSeepageSolver,
    _NewtonSystem,
)

import pytest  # noqa: E402

# FEM2D's case 039 (VER-GW-15)
RW, RE, B, H_FAR, Q, K = 0.15, 40.0, 5.0, 16.0, 0.125, 0.002
H_WELL = 10.0


def _radial_mesh(rw, re, b, nr, ny):
    """A rectangle [rw, re] x [0, b], graded geometrically in r (nr
    columns) and uniform in y (ny rows), each cell split along the
    diagonal from its lower-left corner. Returns the mesh and the radii."""
    rs = [rw * (re / rw) ** (i / nr) for i in range(nr)] + [re]
    nodes = []
    for j in range(ny + 1):
        for r in rs:
            nodes.append(Node(len(nodes), r, b * j / ny))
    elements = []
    for j in range(ny):
        for i in range(nr):
            a = j * (nr + 1) + i
            c = a + nr + 2
            elements.append(Element(len(elements), (a, a + 1, c), "m"))
            elements.append(Element(len(elements), (a, c, c - 1), "m"))
    return Mesh(nodes=nodes, elements=elements, target_size=b / ny), rs


def _at(mesh, x):
    return [nd for nd in mesh.nodes if nd.x == x]


def _wall_infiltration(bcs, mesh, x, q):
    wall = sorted(_at(mesh, x), key=lambda n: n.y)
    for a, c in zip(wall, wall[1:]):
        bcs.add_segment(a.id, c.id, q)
    return wall


def _thiem_heads(nr, ny=2):
    mesh, rs = _radial_mesh(RW, RE, B, nr, ny)
    bcs = SeepageBoundaryConditions()
    for nd in _at(mesh, RE):
        bcs.add_node(nd.id, BCType.TOTAL_HEAD, H_FAR)
    for nd in _at(mesh, RW):
        bcs.add_node(nd.id, BCType.TOTAL_HEAD, H_WELL)
    solver = SeepageSolver(mesh, {"m": HydraulicProperties(ks=K)},
                           axisymmetric=True)
    return mesh, rs, solver, solver.solve(bcs)


def _thiem_flux(nr, ny=2):
    mesh, rs = _radial_mesh(RW, RE, B, nr, ny)
    bcs = SeepageBoundaryConditions()
    for nd in _at(mesh, RE):
        bcs.add_node(nd.id, BCType.TOTAL_HEAD, H_FAR)
    wall = _wall_infiltration(bcs, mesh, RW, -Q / (2.0 * math.pi * RW * B))
    solver = SeepageSolver(mesh, {"m": HydraulicProperties(ks=K)},
                           axisymmetric=True)
    return mesh, rs, wall, solver, solver.solve(bcs)


def _rectangle_mesh(w, h, size):
    poly = Polyline(vertices=[Vertex(0, 0), Vertex(w, 0), Vertex(w, h),
                              Vertex(0, h)], closed=True)
    return generate_mesh([MaterialRegion(polygon=poly, material_id="m")],
                         target_size=size)


# ======================================================================
class TestThiemWithBothHeads:

    def test_the_heads_are_thiem_s_at_the_nodes(self):
        for nr in (10, 40):
            mesh, _rs, _s, res = _thiem_heads(nr)
            assert res.ok
            b = (H_FAR - H_WELL) / math.log(RE / RW)
            for nd in mesh.nodes:
                exact = H_WELL + b * math.log(nd.x / RW)
                assert abs(res.total_head[nd.id] - exact) < 1e-10, nd

    def test_the_discharge_is_the_discrete_closed_form(self):
        for nr in (10, 20, 40):
            mesh, _rs, _s, res = _thiem_heads(nr)
            delta = math.log(RE / RW) / nr
            closed = K * B * (H_FAR - H_WELL) / (2 * nr * math.tanh(delta / 2))
            far = sum(res.reactions[nd.id] for nd in _at(mesh, RE))
            well = sum(res.reactions[nd.id] for nd in _at(mesh, RW))
            assert abs(far / closed - 1.0) < 1e-11
            assert abs(well + far) < 1e-12 * closed

    def test_the_discharge_tends_to_thiem_s_as_delta_squared(self):
        thiem = K * B * (H_FAR - H_WELL) / math.log(RE / RW)
        errors = []
        for nr in (10, 20, 40, 80):
            mesh, _rs, _s, res = _thiem_heads(nr)
            far = sum(res.reactions[nd.id] for nd in _at(mesh, RE))
            errors.append(far / thiem - 1.0)
        for coarse, fine in zip(errors, errors[1:]):
            assert 3.8 < coarse / fine < 4.2, errors
        assert 0 < errors[-1] < 5e-4

    def test_more_rows_change_nothing(self):
        _m, _r, _s, two = _thiem_heads(20, ny=2)
        mesh, _r, _s, eight = _thiem_heads(20, ny=8)
        far2 = sum(two.reactions[nd.id] for nd in _at(_m, RE))
        far8 = sum(eight.reactions[nd.id] for nd in _at(mesh, RE))
        assert abs(far8 / far2 - 1.0) < 1e-11


class TestThiemWithTheDischargeOnTheWall:
    """FEM2D's case 039: Q as an infiltration on the well's wall."""

    def test_the_far_boundary_returns_q_over_two_pi(self):
        mesh, _rs, _wall, _s, res = _thiem_flux(20)
        assert res.ok and res.notes["axisymmetric"] is True
        far = sum(res.reactions[nd.id] for nd in _at(mesh, RE))
        assert abs(far / (Q / (2 * math.pi)) - 1.0) < 1e-11

    def test_the_wall_head_tends_to_thiem_s_as_delta_squared(self):
        thiem = H_FAR - Q / (2 * math.pi * K * B) * math.log(RE / RW)
        errors = []
        for nr in (10, 20, 40, 80):
            _m, _rs, wall, _s, res = _thiem_flux(nr)
            mean = sum(res.total_head[nd.id] for nd in wall) / len(wall)
            errors.append(mean - thiem)
        for coarse, fine in zip(errors, errors[1:]):
            assert 3.5 < coarse / fine < 4.5, errors
        assert 0 < errors[-1] < 5e-3

    def test_the_corners_of_the_wall_converge_as_delta(self):
        thiem = H_FAR - Q / (2 * math.pi * K * B) * math.log(RE / RW)
        low = []
        for nr in (20, 40, 80):
            _m, _rs, wall, _s, res = _thiem_flux(nr)
            low.append(res.total_head[wall[0].id] - thiem)
        for coarse, fine in zip(low, low[1:]):
            assert 1.8 < coarse / fine < 2.5, low

    def test_a_section_through_mid_column_carries_q_over_two_pi(self):
        errors = []
        for nr in (10, 20, 40, 80):
            _m, rs, _wall, solver, res = _thiem_flux(nr)
            i = max(j for j in range(nr) if rs[j] <= 5.0)
            xs = 0.5 * (rs[i] + rs[i + 1])
            flow = solver.flux_through_segment(res, xs, 0.0, xs, B,
                                               samples=400)
            errors.append(flow / (Q / (2 * math.pi)) - 1.0)
        assert abs(errors[-1]) < 2e-5, errors
        assert abs(errors[-1]) < abs(errors[-2]) < abs(errors[0]), errors


# ======================================================================
class TestUniformVerticalFlow:
    R, L, H_TOP, H_BOT = 3.0, 2.0, 12.0, 10.0

    def _solve(self, axisymmetric=True):
        mesh = _rectangle_mesh(self.R, self.L, 0.35)
        bcs = SeepageBoundaryConditions()
        for nd in mesh.nodes:
            if abs(nd.y - self.L) < 1e-9:
                bcs.add_node(nd.id, BCType.TOTAL_HEAD, self.H_TOP)
            elif abs(nd.y) < 1e-9:
                bcs.add_node(nd.id, BCType.TOTAL_HEAD, self.H_BOT)
        solver = SeepageSolver(mesh, {"m": HydraulicProperties(ks=K)},
                               axisymmetric=axisymmetric)
        return mesh, solver, solver.solve(bcs)

    def test_the_heads_are_exact_on_a_mesh_touching_the_axis(self):
        mesh, _s, res = self._solve()
        assert any(nd.x == 0.0 for nd in mesh.nodes)
        for nd in mesh.nodes:
            exact = self.H_BOT + (self.H_TOP - self.H_BOT) * nd.y / self.L
            assert abs(res.total_head[nd.id] - exact) < 1e-10

    def test_the_discharge_is_k_i_r_squared_over_two(self):
        mesh, solver, res = self._solve()
        i = (self.H_TOP - self.H_BOT) / self.L
        per_radian = K * i * self.R ** 2 / 2.0
        top = sum(res.reactions[nd.id] for nd in mesh.nodes
                  if abs(nd.y - self.L) < 1e-9)
        assert abs(top / per_radian - 1.0) < 1e-10
        # downwards across y = 0.7: the section's normal points down
        down = solver.flux_through_segment(res, self.R, 0.7, 0.0, 0.7,
                                           samples=600)
        assert abs(down / per_radian - 1.0) < 1e-9

    def test_the_velocity_is_the_plane_one(self):
        _m, _s, axi = self._solve(True)
        _m, _s, plane = self._solve(False)
        for (ax, ay), (px, py) in zip(axi.velocity, plane.velocity):
            assert abs(ax - px) < 1e-15 and abs(ay - py) < 1e-15


# ======================================================================
class TestTheOptionMovesTheNumber:
    """Rule 7: between two prescribed heads, h linear in r is the plane
    solution and ln r the axisymmetric one."""

    def _solve(self, axisymmetric):
        mesh, _rs = _radial_mesh(1.0, 11.0, 2.0, 20, 2)
        bcs = SeepageBoundaryConditions()
        for nd in _at(mesh, 1.0):
            bcs.add_node(nd.id, BCType.TOTAL_HEAD, 0.0)
        for nd in _at(mesh, 11.0):
            bcs.add_node(nd.id, BCType.TOTAL_HEAD, 10.0)
        solver = SeepageSolver(mesh, {"m": HydraulicProperties(ks=K)},
                               axisymmetric=axisymmetric)
        return mesh, solver.solve(bcs)

    def test_linear_in_the_plane_logarithmic_about_the_axis(self):
        mesh, plane = self._solve(False)
        _m, axi = self._solve(True)
        moved = 0.0
        for nd in mesh.nodes:
            linear = 10.0 * (nd.x - 1.0) / 10.0
            assert abs(plane.total_head[nd.id] - linear) < 1e-10
            log = 10.0 * math.log(nd.x) / math.log(11.0)
            assert abs(axi.total_head[nd.id] - log) < 1e-10
            moved = max(moved, abs(axi.total_head[nd.id] - linear))
        assert moved > 2.5          # 2.79 m at x = 10/ln 11
        assert "axisymmetric" not in plane.notes
        assert axi.notes["axisymmetric"] is True


# ======================================================================
class TestTheisTransient:
    """A well pumping Q from a confined aquifer at rest, the far boundary
    held at its level 5 km away (Theis's drawdown there at the last time is
    5e-5 m)."""

    KT, BT, SS, QT = 1e-4, 10.0, 1e-5, 0.01
    RWT, RET = 0.1, 5000.0
    TIMES = [10.0 * 2 ** j for j in range(14)]          # 10 s to 22.8 h

    def _run(self, nr, steps):
        mesh, _rs = _radial_mesh(self.RWT, self.RET, self.BT, nr, 1)
        h0 = self.BT + 100.0                            # confined throughout
        bcs = SeepageBoundaryConditions()
        for nd in _at(mesh, self.RET):
            bcs.add_node(nd.id, BCType.TOTAL_HEAD, h0)
        _wall_infiltration(bcs, mesh, self.RWT,
                           -self.QT / (2 * math.pi * self.RWT * self.BT))
        props = {"m": HydraulicProperties(ks=self.KT,
                                          specific_storage=self.SS)}
        solver = TransientSeepageSolver(mesh, props, axisymmetric=True,
                                        time_steps=steps, relaxation=1.0)
        stages = [TransientStage(time=t, bcs=bcs) for t in self.TIMES]
        results = solver.solve_transient(stages,
                                         initial_head=[h0] * mesh.node_count)
        return mesh, h0, results

    def _errors(self, mesh, h0, res, t):
        T, S = self.KT * self.BT, self.SS * self.BT
        out = []
        for radius in (1.0, 10.0, 100.0):
            nd = min((n for n in mesh.nodes if n.y == 0.0),
                     key=lambda n: abs(n.x - radius))
            theis = self.QT / (4 * math.pi * T) * exp1(nd.x ** 2 * S
                                                       / (4 * T * t))
            out.append((h0 - res.total_head[nd.id]) / theis - 1.0)
        return out

    def test_the_drawdown_is_theis_s(self):
        mesh, h0, coarse = self._run(80, 20)
        assert all(r.converged for r in coarse)
        assert coarse[-1].notes["axisymmetric"] is True
        e80 = self._errors(mesh, h0, coarse[-1], self.TIMES[-1])
        assert max(abs(e) for e in e80) < 1e-2, e80
        mesh, h0, fine = self._run(160, 40)
        e160 = self._errors(mesh, h0, fine[-1], self.TIMES[-1])
        assert max(abs(e) for e in e160) < 5e-3, e160
        assert all(abs(f) < abs(c) for f, c in zip(e160, e80))

    def test_the_water_released_is_the_water_pumped(self):
        mesh, _h0, res = self._run(80, 20)
        last = res[-1]
        pumped = self.QT * (self.TIMES[-1] - self.TIMES[-2]) / (2 * math.pi)
        # the rest comes in through the far boundary
        assert abs(-last.notes["storage_change"] / pumped - 1.0) < 2e-3


# ======================================================================
class TestTheClosedFormIntegrals:

    def test_the_infiltration_of_a_side_is_the_integral_of_ni_q_r(self):
        mesh, _rs = _radial_mesh(1.0, 4.0, 1.0, 1, 1)   # one cell
        a, b = 0, 1                                     # the bottom side
        ra, rb = mesh.nodes[a].x, mesh.nodes[b].x
        bcs = SeepageBoundaryConditions()
        bcs.add_segment(a, b, 0.3)
        q = SeepageSolver(mesh, axisymmetric=True).assemble(bcs)[3]
        L = rb - ra
        assert abs(q[a] - 0.3 * L * (2 * ra + rb) / 6) < 1e-15
        assert abs(q[b] - 0.3 * L * (ra + 2 * rb) / 6) < 1e-15
        assert abs(q[a] + q[b] - 0.3 * L * (ra + rb) / 2) < 1e-14
        plane = SeepageSolver(mesh).assemble(bcs)[3]
        assert plane[a] == plane[b] == 0.5 * 0.3 * L

    def test_the_lumped_mass_sums_to_pappus(self):
        mesh, _rs = _radial_mesh(0.5, 3.0, 2.0, 6, 3)
        solver = TransientSeepageSolver(mesh, axisymmetric=True)
        m = solver._lumped_mass()
        assert abs(sum(m) - 2.0 * (3.0 ** 2 - 0.5 ** 2) / 2.0) < 1e-12

    def test_the_lumped_mass_of_one_triangle(self):
        nodes = [Node(0, 1.0, 0.0), Node(1, 3.0, 0.0), Node(2, 2.0, 2.0)]
        mesh = Mesh(nodes=nodes, elements=[Element(0, (0, 1, 2), "m")])
        m = TransientSeepageSolver(mesh, axisymmetric=True)._lumped_mass()
        area = 2.0
        for i, r in enumerate((1.0, 3.0, 2.0)):
            assert abs(m[i] - area * (r + 6.0) / 12.0) < 1e-15
        assert TransientSeepageSolver(mesh)._lumped_mass() == [area / 3] * 3


# ======================================================================
class TestTheUnsaturatedSolverHasTheSameWeight:

    def test_the_rescue_s_k0_is_the_assembled_matrix(self):
        mesh, _rs, solver, _res = _thiem_heads(6)
        bcs = SeepageBoundaryConditions()
        bcs.add_node(0, BCType.TOTAL_HEAD, 1.0)
        rows, cols, vals, _q = solver.assemble(bcs)
        system = _NewtonSystem(solver, bcs)
        flat = [v for ke in system.K0 for row in ke for v in row]
        assert len(flat) == len(vals)
        for a, b in zip(flat, vals):
            assert abs(a - b) <= 1e-15 * max(1.0, abs(b))
        assert list(system.rows) == rows and list(system.cols) == cols

    def test_a_confined_unsaturated_run_is_the_saturated_one(self):
        mesh, _rs, _wall, sat_solver, sat = _thiem_flux(20)
        bcs = SeepageBoundaryConditions()
        for nd in _at(mesh, RE):
            bcs.add_node(nd.id, BCType.TOTAL_HEAD, H_FAR)
        _wall_infiltration(bcs, mesh, RW, -Q / (2.0 * math.pi * RW * B))
        un = UnsaturatedSeepageSolver(mesh, {"m": HydraulicProperties(ks=K)},
                                      axisymmetric=True).solve_unsaturated(bcs)
        assert un.converged and un.notes["axisymmetric"] is True
        for a, b in zip(un.total_head, sat.total_head):
            assert abs(a - b) < 1e-9


# ======================================================================
class TestTheOptionItself:

    def test_off_is_the_plane_solve_bit_for_bit(self):
        mesh = _rectangle_mesh(4.0, 3.0, 0.5)
        bcs = SeepageBoundaryConditions()
        for nd in mesh.nodes:
            if abs(nd.x) < 1e-9:
                bcs.add_node(nd.id, BCType.TOTAL_HEAD, 3.0 + 0.1 * nd.y)
            elif abs(nd.x - 4.0) < 1e-9 and nd.y < 1.5:
                bcs.add_node(nd.id, BCType.TOTAL_HEAD, 1.0)
        top = sorted((nd for nd in mesh.nodes if abs(nd.y - 3.0) < 1e-9),
                     key=lambda n: n.x)
        for a, b in zip(top, top[1:]):
            bcs.add_segment(a.id, b.id, 1e-4)
        props = {"m": HydraulicProperties(ks=K)}
        default = SeepageSolver(mesh, props).solve(bcs)
        off = SeepageSolver(mesh, props, axisymmetric=False).solve(bcs)
        assert default.total_head == off.total_head
        assert default.reactions == off.reactions
        assert default.notes == off.notes
        assert "axisymmetric" not in off.notes

    def test_switching_it_forgets_the_kept_matrices(self):
        mesh, _rs = _radial_mesh(1.0, 11.0, 2.0, 10, 2)
        bcs = SeepageBoundaryConditions()
        for nd in _at(mesh, 1.0):
            bcs.add_node(nd.id, BCType.TOTAL_HEAD, 0.0)
        for nd in _at(mesh, 11.0):
            bcs.add_node(nd.id, BCType.TOTAL_HEAD, 10.0)
        props = {"m": HydraulicProperties(ks=K)}
        solver = SeepageSolver(mesh, props)
        plane = solver.solve(bcs)
        solver.axisymmetric = True
        axi = solver.solve(bcs)
        fresh = SeepageSolver(mesh, props, axisymmetric=True).solve(bcs)
        assert axi.total_head == fresh.total_head
        assert axi.total_head != plane.total_head
        solver.axisymmetric = False
        assert solver.solve(bcs).total_head == plane.total_head

    def test_a_node_at_negative_x_is_refused(self):
        mesh, _rs = _radial_mesh(1.0, 3.0, 1.0, 2, 1)
        mesh.nodes[0] = Node(0, -0.25, mesh.nodes[0].y)
        bcs = SeepageBoundaryConditions()
        bcs.add_node(1, BCType.TOTAL_HEAD, 1.0)
        with pytest.raises(ValueError):
            SeepageSolver(mesh, axisymmetric=True).solve(bcs)
        with pytest.raises(ValueError):
            TransientSeepageSolver(mesh, axisymmetric=True)._lumped_mass()
        assert SeepageSolver(mesh).solve(bcs).ok     # the plane solve isn't
