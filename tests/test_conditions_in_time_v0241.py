# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.41 — flow conditions that change with time within a stage: a reservoir
that falls at a rate, a rain given hour by hour (asked for by OGR FEM2D,
point 4 of its request of 2026-12-17).

A condition names a :class:`TimeTable`, whose factor multiplies its value.
In every time step a head takes the factor at the end of the step and a flow
its mean over the step; a node marked as a reservoir passes to the seepage
face when the level falls below it.

What these tests hold, none of it a capture of what the code prints (rule 1):

* **a closed-form solution, saturated**: a column with an impermeable base
  whose head at the top falls at a constant rate, by separation of variables
  (derived in :func:`_falling`). The error of backward Euler is of the first
  order in the step, so it halves when the steps double, and that is checked
  too: a wrong limit would not be approached at that rate.
* **a closed-form solution, unsaturated**: with K = Ks exp(a psi) and theta =
  theta_r + D exp(a psi) Richards' equation is linear in exp(a psi), and a
  column over a water table with a rain R(t) at its top has a series
  (derived in :class:`_Rain`). It was compared, away from this repository,
  with finite differences of the linear equation integrated by a stiff
  method: they agree to 4e-5 in exp(a psi) at the five times used here. Chen,
  Tan, Chen and Parlange (2001, Water Resources Research 37(4), 1091-1093)
  publish solutions of this equation for arbitrary fluxes in time; only its
  bibliographic record has been seen, and nothing here is taken from it.
* **the balance of water**: what enters an impermeable column is the integral
  of the rain, whatever the time step, and is what the column stores.
* **identities, to the bit**: a table of ones is no table; a table that jumps
  within one step is two stages; a marked reservoir is the same analysis with
  the conditions of each step written by hand.
* **the unilateral condition of a seepage face**: no water pressure above the
  level, and no water going in there. There is no published test of a
  reservoir that falls at a rate in two dimensions behind this file.

Author: Samuel Sáez López
"""
from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from scipy.optimize import brentq  # noqa: E402

from ogr_core.fem import TimeTable  # noqa: E402
from ogr_core.fem import messages as M  # noqa: E402
from ogr_core.fem.mesh import Element, Mesh, Node  # noqa: E402
from ogr_core.fem.seepage import (  # noqa: E402
    BCType, SeepageBoundaryConditions, SeepageSolver,
    TransientSeepageSolver, TransientStage, UnsaturatedSeepageSolver)
from ogr_core.hydraulic import HydraulicProperties  # noqa: E402
from ogr_core.hydraulic.hydraulic_properties import (  # noqa: E402
    PermeabilityModel)

HOUR = 3600.0


def _grid(nx, ny, width, height, y0=0.0, x0=0.0):
    nodes = [Node(j * (nx + 1) + i, x0 + width * i / nx, y0 + height * j / ny)
             for j in range(ny + 1) for i in range(nx + 1)]
    elements = []
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            b, d, c = a + 1, a + nx + 1, a + nx + 2
            elements.append(Element(len(elements), (a, b, c), "m"))
            elements.append(Element(len(elements), (a, c, d), "m"))
    return Mesh(nodes=nodes, elements=elements, target_size=height / ny)


def _raises(call, code):
    try:
        call()
    except ValueError as exc:
        assert exc.args[0].code == code, exc.args[0]
        return
    raise AssertionError("not refused")


# ======================================================================
class TestTheTable:
    SHOWERS = TimeTable(((0, 0), (3, 0), (3.5, 1), (4, 0), (10, 0),
                         (11, 3), (13, 0), (24, 0)))

    def test_it_is_straight_between_its_points(self):
        t = TimeTable(((1.0, 2.0), (3.0, 6.0), (4.0, 0.0)))
        assert [t.at(x) for x in (1.0, 1.5, 2.0, 3.0, 3.25, 4.0)] == [
            2.0, 3.0, 4.0, 6.0, 4.5, 0.0]

    def test_the_mean_is_the_area_over_the_time(self):
        # the triangles of the showers: 1/2 x 1 x 1 and 1/2 x 3 x 3
        assert abs(self.SHOWERS.mean(0, 24) * 24 - 5.0) < 1e-13
        # inside the first one: up from 3 to 3.25, a triangle of 0.25 x 0.5/2
        assert abs(self.SHOWERS.mean(2.25, 3.25) - 0.0625) < 1e-15

    def test_the_means_of_the_parts_add_up(self):
        for n in (1, 2, 5, 7, 10, 24, 53):
            h = 24.0 / n
            total = sum(h * self.SHOWERS.mean(i * h, (i + 1) * h)
                        for i in range(n))
            assert abs(total - 5.0) < 1e-12, (n, total)

    def test_a_constant_is_itself_to_the_bit(self):
        t = TimeTable(((0.0, 0.1), (0.7, 0.1), (3.0, 0.1)))
        for a, b in ((0.0, 0.3), (0.1, 2.9), (0.7, 0.7), (1 / 3, 1.7)):
            assert t.mean(a, b) == 0.1 and t.at(b) == 0.1

    def test_what_is_not_a_table_is_said(self):
        nan = float("nan")
        for points in ((), ((0.0,),), ((0.0, nan),), ((0.0, "1"),), (3.0,)):
            assert TimeTable(points).problem("t").code == M.TIME_TABLE_EMPTY
        for points in (((0.0, 1.0), (0.0, 2.0)), ((1.0, 1.0), (0.0, 2.0))):
            assert TimeTable(points).problem("t").code == M.TIME_TABLE_ORDER
        assert self.SHOWERS.problem("t") is None


# ======================================================================
LENGTH, KSAT, SS = 1.0, 1e-5, 1e-3
CV = KSAT / SS
BOTTOM = -50.0                    # far under the heads: always saturated
RATE = CV / LENGTH ** 2           # m/s
T_END = 0.5 * LENGTH ** 2 / CV


def _falling(z, t):
    """The head at height ``z`` over an impermeable base of a saturated
    column of length L, at rest at H = 0 until the head at its top falls as
    -r t.

    H = -r t + v leaves dv/dt = cv v'' + r with v(L) = 0 and v'(0) = 0. In
    the cosines cos(b_n z), b_n = (2n + 1) pi / (2L), the unit source has the
    coefficients 2 (-1)^n / (L b_n), and each grows as (1 - exp(-b_n^2 cv
    t)) / (b_n^2 cv).
    """
    s = 0.0
    for n in range(200):
        b = (2 * n + 1) * math.pi / (2.0 * LENGTH)
        s += (2.0 * (-1) ** n / (LENGTH * b ** 3) * math.cos(b * z)
              * (1.0 - math.exp(-b * b * CV * t)))
    return -RATE * t + RATE / CV * s


def _column(ny=40, **kw):
    mesh = _grid(1, ny, LENGTH / ny, LENGTH, y0=BOTTOM,
                 x0=kw.pop("x0", 0.0))
    solver = TransientSeepageSolver(
        mesh, {"m": HydraulicProperties(ks=KSAT, specific_storage=SS)},
        relaxation=1.0, tolerance=1e-10, **kw)
    return mesh, solver, (2 * ny, 2 * ny + 1)


class TestALevelThatFallsAtARate:
    def _error(self, steps):
        mesh, solver, top = _column(time_steps=steps)
        bcs = SeepageBoundaryConditions(
            tables={"fall": TimeTable(((0.0, 0.0), (T_END, -RATE * T_END)))})
        for nid in top:
            bcs.add_node(nid, BCType.TOTAL_HEAD, 1.0, table="fall")
        r = solver.solve_transient([TransientStage(T_END, bcs=bcs)],
                                   initial_head=[0.0] * mesh.node_count)[0]
        assert r.converged
        return max(abs(h - _falling(nd.y - BOTTOM, T_END))
                   for h, nd in zip(r.total_head, mesh.nodes))

    def test_it_is_the_closed_form_and_the_error_is_of_first_order(self):
        errors = [self._error(n) for n in (20, 40, 80, 160)]
        for a, b in zip(errors, errors[1:]):
            assert 1.8 < a / b < 2.1, errors
        # the level falls 0.5 m
        assert errors[-1] < 0.002 * RATE * T_END, errors


# ======================================================================
@dataclass
class _Exponential(HydraulicProperties):
    """kr = exp(a psi) and theta = theta_r + (theta_s - theta_r) exp(a psi):
    the soil whose Richards equation is linear. The core has no such
    retention (it keeps van Genuchten's for every permeability model), so it
    is here, for the solution to be compared with."""
    a: float = 1.0

    def relative_permeability(self, suction):
        return math.exp(-self.a * max(suction, 0.0))

    def water_content(self, suction):
        return self.wc_res + (self.wc_sat - self.wc_res) * math.exp(
            -self.a * max(suction, 0.0))

    def specific_moisture_capacity(self, suction):
        return (0.0 if suction <= 0.0 else self.a
                * (self.wc_sat - self.wc_res) * math.exp(-self.a * suction))


class _Rain:
    """A column of height L over a water table (psi = 0 at z = 0), in
    equilibrium with a rain f_0 Ks until it changes as f(t) Ks, f of straight
    pieces.

    p = exp(a psi) makes the flow down Ks (p'/a + p) and the equation
    dp/dt = D p'' + V p', D = Ks/(a dtheta), V = Ks/dtheta. The departure from
    the initial state p_0 = f_0 + (1 - f_0) exp(-a z) is exp(-a z/2) v, with

        dv/dt = D v'' - (V a/4) v,  v(0) = 0,
        v'(L) + (a/2) v(L) = a exp(a L/2) (f - f_0)

    whose eigenfunctions are sin(l z), tan(l L) = -2 l/a. By Green's identity
    the amplitude of each follows A' = -m A + c (f - f_0), with m = D l^2 +
    V a/4, c = D a exp(a L/2) sin(l L)/N and N the integral of sin^2(l z),
    solved exactly over each straight piece of f.
    """
    KS, A, DTHETA, L = 1e-5, 1.0, 0.3, 2.0
    POINTS = tuple((h * HOUR, f) for h, f in (
        (0, .1), (10, .1), (12, .7), (20, .3), (30, .3), (31, 0.), (60, 0.)))

    def __init__(self, terms=2000):
        a, L = self.A, self.L
        D, V = self.KS / (a * self.DTHETA), self.KS / self.DTHETA

        def f(x):
            return x * math.cos(x * L) + a / 2 * math.sin(x * L)
        self.lam = np.array([
            brentq(f, (i + .5) * math.pi / L, (i + 1) * math.pi / L,
                   xtol=1e-14) for i in range(terms)])
        self.m = D * self.lam ** 2 + V * a / 4
        norm = L / 2 - np.sin(2 * self.lam * L) / (4 * self.lam)
        self.c = D * a * math.exp(a * L / 2) * np.sin(self.lam * L) / norm

    def p(self, z, t):
        A = np.zeros_like(self.lam)
        f0 = self.POINTS[0][1]
        for (t0, a), (t1, b) in zip(self.POINTS, self.POINTS[1:]):
            if t <= t0:
                break
            h, slope, r = min(t, t1) - t0, (b - a) / (t1 - t0), a - f0
            e = np.exp(-self.m * h)
            A = A * e + self.c * (r * (1 - e) / self.m + slope * (
                h / self.m - (1 - e) / self.m ** 2))
        z = np.asarray(z)
        return (f0 + (1 - f0) * np.exp(-self.A * z)
                + np.exp(-self.A * z / 2) * (np.sin(np.outer(z, self.lam))
                                             @ A))


class TestARainInTimeOnAnUnsaturatedSoil:
    TIMES = (11, 16, 25, 40, 60)              # h
    _cache: dict = {}

    def _run(self, steps, rain=None, ny=80):
        key = (steps, rain, ny)
        if key not in self._cache:
            c = _Rain
            mesh = _grid(1, ny, c.L / ny, c.L)
            soil = _Exponential(
                ks=c.KS, model=PermeabilityModel.VAN_GENUCHTEN,
                kr_min=1e-12, wc_sat=0.05 + c.DTHETA, wc_res=0.05,
                specific_storage=0.0, a=c.A)
            solver = TransientSeepageSolver(
                mesh, {"m": soil}, relaxation=1.0, tolerance=1e-7,
                max_picard=100, time_steps=steps)
            bcs = SeepageBoundaryConditions(
                tables={"rain": TimeTable(rain or c.POINTS)})
            for nid in (0, 1):
                bcs.add_node(nid, BCType.TOTAL_HEAD, 0.0)
            bcs.add_segment(2 * ny, 2 * ny + 1, c.KS, table="rain")
            f0 = c.POINTS[0][1]
            start = [nd.y + math.log(f0 + (1 - f0) * math.exp(-c.A * nd.y))
                     / c.A for nd in mesh.nodes]
            self._cache[key] = (mesh, solver.solve_transient(
                [TransientStage(h * HOUR, bcs=bcs) for h in self.TIMES],
                initial_head=start))
        return self._cache[key]

    def _errors(self, steps):
        mesh, results = self._run(steps)
        exact = self._cache.setdefault("series", _Rain())
        z = [nd.y for nd in mesh.nodes[::2]]
        out = []
        for h, r in zip(self.TIMES, results):
            assert r.converged
            psi = np.log(exact.p(z, h * HOUR)) / _Rain.A
            out.append(float(np.max(np.abs(
                np.asarray(r.pressure_head[::2]) - psi))))
        return out

    def test_the_rain_moves_the_column(self):
        """The case is worth comparing: psi at the top goes over a metre."""
        exact = _Rain(400)
        top = [math.log(exact.p([_Rain.L], h * HOUR)[0])
               for h in self.TIMES]
        assert max(top) - min(top) > 1.0, top

    def test_it_is_the_closed_form(self):
        # psi at the top goes from -0.68 to -1.99 m
        assert max(self._errors(60)) < 0.02, self._errors(60)

    def test_shorter_steps_come_closer(self):
        coarse, fine = self._errors(15), self._errors(60)
        assert max(fine) < 0.5 * max(coarse), (coarse, fine)

    def test_every_stage_says_the_water_that_entered(self):
        _mesh, results = self._run(60)
        for r in results:
            got, stored = r.notes["water_in"], r.notes["storage_change"]
            assert abs(got - stored) < 1e-5 * max(
                abs(x.notes["water_in"]) for x in results), (got, stored)


# ======================================================================
class TestTheWaterOfTheRainIsAllThere:
    SHOWERS = tuple((h * HOUR, f) for h, f in (
        (0, 0), (3, 0), (3.5, 1), (4, 0), (10, 0), (11, 3), (13, 0),
        (24, 0)))
    RAIN = 1e-6                                # m/s
    TOTAL = 5.0 * HOUR * RAIN                  # m: the two triangles

    def _run(self, steps, **kw):
        mesh, solver, top = _column(time_steps=steps, **kw)
        bcs = SeepageBoundaryConditions(
            tables={"rain": TimeTable(self.SHOWERS)})
        bcs.add_segment(*top, self.RAIN, table="rain")
        r = solver.solve_transient([TransientStage(24 * HOUR, bcs=bcs)],
                                   initial_head=[0.0] * mesh.node_count)[0]
        assert r.converged
        return mesh, r

    def test_whatever_the_time_step(self):
        for steps in (1, 4, 10, 24, 50):
            mesh, r = self._run(steps)
            fell = self.TOTAL * mesh.nodes[1].x
            assert abs(r.notes["water_in"] / fell - 1) < 1e-12, steps
            assert abs(r.notes["storage_change"] / fell - 1) < 1e-8, steps

    def test_and_in_axisymmetry_per_radian(self):
        mesh, r = self._run(10, axisymmetric=True, x0=1.0)
        a, b = mesh.nodes[0].x, mesh.nodes[1].x
        fell = self.TOTAL * (b * b - a * a) / 2.0
        assert abs(r.notes["water_in"] / fell - 1) < 1e-12
        assert abs(r.notes["storage_change"] / fell - 1) < 1e-8

    def test_a_flow_at_a_node_takes_its_mean_too(self):
        mesh, solver, top = _column(time_steps=7)
        bcs = SeepageBoundaryConditions(
            tables={"well": TimeTable(self.SHOWERS)})
        bcs.add_node(top[0], BCType.NODAL_FLOW, -2e-8, table="well")
        r = solver.solve_transient([TransientStage(24 * HOUR, bcs=bcs)],
                                   initial_head=[0.0] * mesh.node_count)[0]
        want = -2e-8 * 5.0 * HOUR
        assert abs(r.notes["water_in"] / want - 1) < 1e-12
        assert abs(r.notes["storage_change"] / want - 1) < 1e-8


# ======================================================================
def _same(a, b):
    assert a.converged and b.converged
    for name in ("total_head", "reactions", "velocity", "kr",
                 "seepage_nodes", "iterations"):
        assert getattr(a, name) == getattr(b, name), name


def _block(n=8):
    return _grid(n, n, 4.0, 4.0)


def _block_solver(mesh, steps, kind=TransientSeepageSolver, **kw):
    soil = HydraulicProperties(
        ks=1e-5, model=PermeabilityModel.VAN_GENUCHTEN, vg_alpha=2.0,
        vg_n=2.0, wc_sat=0.4, wc_res=0.05, specific_storage=1e-4)
    if kind is TransientSeepageSolver:
        kw.update(time_steps=steps, max_picard=200)
    return kind(mesh, {"m": soil}, tolerance=1e-6, **kw)


INLAND = 3.5


def _reservoir(mesh, value, table="", tables=None):
    """3.5 m of water inland (x = 0) and, on the whole of the other side, a
    reservoir."""
    bcs = SeepageBoundaryConditions(tables=dict(tables or {}))
    for nd in mesh.nodes:
        if nd.x == 0.0 and nd.y <= INLAND:
            bcs.add_node(nd.id, BCType.TOTAL_HEAD, INLAND)
        elif nd.x == 4.0:
            bcs.add_node(nd.id, BCType.TOTAL_HEAD, value, table=table,
                         reservoir=True)
    return bcs


def _by_hand(mesh, level):
    bcs = SeepageBoundaryConditions()
    for nd in mesh.nodes:
        if nd.x == 0.0 and nd.y <= INLAND:
            bcs.add_node(nd.id, BCType.TOTAL_HEAD, INLAND)
        elif nd.x == 4.0 and nd.y <= level:
            bcs.add_node(nd.id, BCType.TOTAL_HEAD, level)
        elif nd.x == 4.0:
            bcs.add_node(nd.id, BCType.UNKNOWN)
    return bcs


class TestIdentities:
    def test_a_table_of_ones_is_no_table(self):
        mesh = _block()
        plain = _reservoir(mesh, 2.0)
        plain.add_segment(72, 73, 1e-7)
        ones = _reservoir(mesh, 2.0, "one", {
            "one": TimeTable(((0.0, 1.0), (3e4, 1.0), (1e5, 1.0)))})
        ones.add_segment(72, 73, 1e-7, table="one")
        start = [INLAND] * mesh.node_count
        a = _block_solver(mesh, 6).solve_transient(
            [TransientStage(5e4, bcs=plain)], initial_head=start)[0]
        b = _block_solver(mesh, 6).solve_transient(
            [TransientStage(5e4, bcs=ones)], initial_head=start)[0]
        _same(a, b)
        assert "water_in" in b.notes and "water_in" not in a.notes
        b.notes.pop("water_in")
        assert a.to_dict() == b.to_dict()

    def test_a_jump_within_one_step_is_two_stages(self):
        mesh = _block()
        dt = 4096.0
        jump = TimeTable(((0.0, 3.0), (4 * dt, 3.0), (5 * dt, 1.5),
                          (8 * dt, 1.5)))
        one = _block_solver(mesh, 8).solve_transient([TransientStage(
            8 * dt, bcs=_reservoir(mesh, 1.0, "level", {"level": jump}))],
            initial_head=[INLAND] * mesh.node_count)[0]
        two = _block_solver(mesh, 4).solve_transient(
            [TransientStage(4 * dt, bcs=_reservoir(mesh, 3.0)),
             TransientStage(8 * dt, bcs=_reservoir(mesh, 1.5))],
            initial_head=[INLAND] * mesh.node_count)[1]
        assert one.total_head == two.total_head
        assert one.reactions == two.reactions
        assert one.seepage_nodes == two.seepage_nodes

    def test_a_stage_at_a_time_with_its_clock_is_all_at_once(self):
        points = ((0.0, 0.0), (0.4 * T_END, -0.1), (T_END, -0.5))

        def conditions(top):
            bcs = SeepageBoundaryConditions(tables={"h": TimeTable(points)})
            for nid in top:
                bcs.add_node(nid, BCType.TOTAL_HEAD, 1.0, table="h")
            return bcs
        times = (0.25 * T_END, 0.75 * T_END, T_END)
        mesh, solver, top = _column(time_steps=5)
        bcs = conditions(top)
        whole = solver.solve_transient(
            [TransientStage(t, bcs=bcs) for t in times],
            initial_head=[0.0] * mesh.node_count)
        head, before = [0.0] * mesh.node_count, 0.0
        for t, want in zip(times, whole):
            got = solver.solve_transient([TransientStage(t, bcs=bcs)],
                                         initial_head=head,
                                         start_time=before)[0]
            assert got.total_head == want.total_head
            assert got.notes["water_in"] == want.notes["water_in"]
            head, before = got.total_head, t

    def test_the_initial_state_is_that_of_the_start(self):
        mesh = _block()
        t = TimeTable(((0.0, 3.0), (100.0, 2.0), (200.0, 1.0)))
        bcs = _reservoir(mesh, 1.0, "level", {"level": t})
        solver = _block_solver(mesh, 2)
        solver.solve_transient([TransientStage(200.0, bcs=bcs)],
                               start_time=100.0)
        want = _block_solver(mesh, 2)._initial_steady(_by_hand(mesh, 2.0))
        assert solver.initial_result.total_head == want.total_head


# ======================================================================
class TestAReservoirThatFallsAndRises:
    T = 1e5
    DOWN_UP = ((0.0, 3.5), (T, 1.0), (1.5 * T, 1.0), (2 * T, 3.0))
    STEPS = 10
    _cache: dict = {}

    def _run(self):
        if not self._cache:
            mesh = _block()
            table = TimeTable(self.DOWN_UP)
            bcs = _reservoir(mesh, 1.0, "level", {"level": table})
            times = [self.T * k / 4 for k in range(1, 9)]
            self._cache.update(
                mesh=mesh, table=table, bcs=bcs, times=times,
                results=_block_solver(mesh, self.STEPS).solve_transient(
                    [TransientStage(t, bcs=bcs) for t in times]))
        return self._cache

    def test_it_is_the_conditions_of_each_step_written_by_hand(self):
        c = self._run()
        mesh, solver = c["mesh"], _block_solver(c["mesh"], self.STEPS)
        H = solver._initial_steady(_by_hand(mesh, 3.5)).total_head
        active, before = set(), 0.0
        for t, r in zip(c["times"], c["results"]):
            dt = (t - before) / self.STEPS
            for i in range(self.STEPS):
                end = t if i == self.STEPS - 1 else before + (i + 1) * dt
                H, active, ok, _it, res = solver.step(
                    _by_hand(mesh, c["table"].at(end)), H, dt, active)
                assert ok
            assert r.converged and r.total_head == H
            assert r.seepage_nodes == sorted(active)
            before = t

    def test_the_wet_side_has_the_level(self):
        c = self._run()
        for t, r in zip(c["times"], c["results"]):
            level = c["table"].at(t)
            for nd in c["mesh"].nodes:
                if nd.x == 4.0 and nd.y <= level:
                    assert r.total_head[nd.id] == level

    def test_the_face_has_no_pressure_and_takes_no_water(self):
        c = self._run()
        solver, faces = _block_solver(c["mesh"], 1), 0
        for t, r in zip(c["times"], c["results"]):
            level = c["table"].at(t)
            q = max(abs(v) for v in r.reactions)
            for nd in c["mesh"].nodes:
                if nd.x == 4.0 and nd.y > level:
                    faces += r.pressure_head[nd.id] == 0.0
                    assert r.pressure_head[nd.id] <= solver._face_p_tol()
                    assert r.reactions[nd.id] <= 1e-3 * q
        assert faces >= 4, faces

    def test_the_mark_is_what_does_it(self):
        """Without it the nodes above keep the level: a suction the air does
        not make."""
        c = self._run()
        kept = SeepageBoundaryConditions.from_dict(c["bcs"].to_dict())
        for b in kept.nodes:
            b.reservoir = False
        r = _block_solver(c["mesh"], self.STEPS).solve_transient(
            [TransientStage(self.T, bcs=kept)])[0]
        fell = c["results"][3]
        assert max(abs(a - b) for a, b in zip(
            r.total_head, fell.total_head)) > 1.0

    def test_the_balance_of_each_stage_closes(self):
        c = self._run()
        scale = max(abs(r.notes["water_in"]) for r in c["results"])
        for r in c["results"]:
            assert abs(r.notes["water_in"] - r.notes["storage_change"]) \
                < 1e-3 * scale, (r.notes["water_in"],
                                 r.notes["storage_change"])

    def test_a_steady_analysis_reads_the_mark_too(self):
        mesh = _block()
        a = _block_solver(mesh, 0, UnsaturatedSeepageSolver)
        _same(a.solve_unsaturated(_reservoir(mesh, 1.5)),
              a.solve_unsaturated(_by_hand(mesh, 1.5)))
        s = SeepageSolver(mesh, {"m": HydraulicProperties(ks=1e-5)})
        assert s.solve(_reservoir(mesh, 1.5)).total_head == \
            s.solve(_by_hand(mesh, 1.5)).total_head

    def test_a_level_at_a_node_wets_it(self):
        mesh = _block()
        at = _reservoir(mesh, 1.5).on_ground(mesh)
        assert at == SeepageBoundaryConditions(nodes=_by_hand(
            mesh, 1.5).nodes)


# ======================================================================
class TestWhatIsRefused:
    def _why(self, bcs, *, end=100.0, **kw):
        mesh, solver, _top = _column(ny=2, time_steps=2)
        kw.setdefault("initial_head", [0.0] * mesh.node_count)
        out = solver.solve_transient([TransientStage(end, bcs=bcs)], **kw)
        assert len(out) == 1 and not out[0].ok and not out[0].total_head
        return out[0].notes["error"].code

    @staticmethod
    def _bcs(points=((0.0, 1.0), (100.0, 1.0)), kind=BCType.TOTAL_HEAD,
             name="t", **kw):
        bcs = SeepageBoundaryConditions(tables={"t": TimeTable(points)})
        bcs.add_node(4, kind, 1.0, table=name, **kw)
        return bcs

    def test_a_table_that_is_not_there(self):
        assert self._why(self._bcs(name="other")) == M.TIME_TABLE_MISSING

    def test_a_table_that_is_not_one(self):
        assert self._why(self._bcs(())) == M.TIME_TABLE_EMPTY
        assert self._why(self._bcs(((0, 1), (0, 1)))) == M.TIME_TABLE_ORDER

    def test_a_table_that_ends_before_the_stage_or_starts_after(self):
        assert self._why(self._bcs(), end=100.1) == M.TIME_TABLE_SHORT
        late = self._bcs(((1.0, 1.0), (100.0, 1.0)))
        assert self._why(late) == M.TIME_TABLE_SHORT
        # the start counts for the steady state too
        assert self._why(late, initial_head=None) == M.TIME_TABLE_SHORT

    def test_a_table_on_what_has_no_value(self):
        for kind in (BCType.UNKNOWN, BCType.ZERO_PRESSURE):
            assert self._why(self._bcs(kind=kind)) == M.TIME_TABLE_TYPE

    def test_a_reservoir_that_is_not_a_total_head(self):
        bcs = self._bcs(kind=BCType.PRESSURE_HEAD, reservoir=True)
        assert self._why(bcs) == M.RESERVOIR_TYPE

    def test_a_table_where_there_is_no_time(self):
        mesh, solver, _top = _column(ny=2)
        for solve in (solver.solve, solver.solve_unsaturated):
            r = solve(self._bcs())
            assert not r.ok and r.notes["error"].code == M.TIME_STEADY
        _raises(lambda: solver.step(self._bcs(), [0.0] * mesh.node_count,
                                    1.0), M.TIME_STEADY)

    def test_the_rounding_of_a_sum_of_steps_is_not_a_short_table(self):
        end = sum([0.1] * 3)                       # 0.30000000000000004
        assert end > 0.3
        assert self._bcs(((0.0, 1.0), (0.3, 1.0))).time_problem(
            0.0, end) is None

    def test_every_message_can_be_said(self):
        values = dict(name="t", first=1.0, second=2.0, last=3.0, start=0.0,
                      end=4.0, node=1, kind="unknown")
        for code in M.SEEPAGE_TIME_MESSAGES:
            text = M.seepage_time_note(code, **values)
            assert text.code == code and "{" not in text


# ======================================================================
class TestTheFile:
    def test_conditions_without_tables_are_written_as_before(self):
        bcs = SeepageBoundaryConditions()
        bcs.add_node(1, BCType.TOTAL_HEAD, 2.0)
        bcs.add_segment(1, 2, 3.0)
        assert bcs.to_dict() == {
            "nodes": [{"node_id": 1, "bc_type": "total_head", "value": 2.0,
                       "seepage_face": False}],
            "segments": [{"node_a": 1, "node_b": 2, "q": 3.0,
                          "seepage_face": False}]}

    def test_tables_and_marks_come_back(self):
        bcs = SeepageBoundaryConditions(tables={
            "level": TimeTable(((0, 3.5), (10, 1))),
            "rain": TimeTable(((0.0, 0.0), (10.0, 1.0)))})
        bcs.add_node(1, BCType.TOTAL_HEAD, 2.0, table="level",
                     reservoir=True)
        bcs.add_segment(1, 2, 3.0, table="rain")
        stage = TransientStage(10.0, bcs=bcs)
        back = TransientStage.from_dict(json.loads(json.dumps(
            stage.to_dict())))
        assert back.bcs == bcs
