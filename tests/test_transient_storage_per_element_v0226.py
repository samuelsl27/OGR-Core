# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.26 — the transient seepage solver lumps the storage and the stored
water of a node per element, so a node between two materials stores what
its elements store (``TransientSeepageSolver._node_storage``).

Reported by OGR FEM2D (its spec 018, case 044: the two-layer consolidation
of its verification manual, 2026-12-09). Until v0.2.25 ``_node_props``
gave each node the properties of the FIRST element holding it (its
docstring said "averaged") and ``_step`` and ``stored_water`` multiplied
them by the node's whole lumped mass: at an interface node, m_i C(first)
instead of sum_e (A_e/3) C_e(P_i). Measured here before the fix: one step
of a two-layer column (Ss 1e-3 and 1e-2) stored 0.0027368 m3 by the
solver's own count, equal to dt times the net inflow, while the water in
the mesh, integrated element by element, grew by 0.0033684 m3 (+23 %).

What these tests hold, none of it a capture of what the code prints
(rule 1):

* **an identity, the mass balance**: in the plane and saturated, W = theta_s
  + Ss P is linear on a T3, so (A/3) sum_i W_e(P_i) is the exact integral
  of W over the element. Over one backward-Euler step the change of that
  integral, summed per element with each element's own Ss, is dt times the
  net inflow at the fixed heads (the rows of the lumped system summed).
* **a closed-form solution**: the dissipation of a uniform excess head in a
  column of two layers with the same cv = k/Ss, drained at the top and
  impermeable at the base, by separation of variables in a composite medium
  (Carslaw & Jaeger 1959, *Conduction of Heat in Solids*, composite solids;
  derived in :class:`_TwoLayers`). Checked first against the one-layer
  series of Terzaghi (1923).
* **one material changes nothing, to the bit**: the storage the step
  assembles (its diagonal and its right-hand side, at every Picard
  iteration) and the stored water are those of v0.2.25's code, copied
  below, in the plane and axisymmetric, saturated and unsaturated; and two
  materials with equal properties are one.

Author: Samuel Sáez López (UPCT)
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scipy.integrate import quad  # noqa: E402
from scipy.optimize import brentq  # noqa: E402

from ogr_core.hydraulic import HydraulicProperties  # noqa: E402
from ogr_core.hydraulic.hydraulic_properties import (  # noqa: E402
    PermeabilityModel)
from ogr_core.fem.mesh import Element, Mesh, Node  # noqa: E402
from ogr_core.fem.seepage import (  # noqa: E402
    BCType, SeepageBoundaryConditions, TransientSeepageSolver)


# ----------------------------------------------------------------------
# v0.2.25, copied: the storage of a node and the stored water as they were
def _v0225_lumped_mass(solver):
    mesh = solver.mesh
    m = [0.0] * mesh.node_count
    if solver.axisymmetric:
        for e in mesh.elements:
            a12 = e.area(mesh) / 12.0
            r_sum = sum(mesh.nodes[nid].x for nid in e.nodes)
            for nid in e.nodes:
                m[nid] += a12 * (mesh.nodes[nid].x + r_sum)
        return m
    for e in mesh.elements:
        a3 = e.area(mesh) / 3.0
        for nid in e.nodes:
            m[nid] += a3
    return m


def _v0225_node_props(solver):
    out: list = [None] * solver.mesh.node_count
    for e in solver.mesh.elements:
        p = solver.props_for(e)
        for nid in e.nodes:
            if out[nid] is None:
                out[nid] = p
    return out


def _v0225_storage(solver, H, H_old, dt):
    """The diagonal and the right-hand side ``_step`` assembled."""
    n = solver.mesh.node_count
    mass = _v0225_lumped_mass(solver)
    nprops = _v0225_node_props(solver)
    ys = [nd.y for nd in solver.mesh.nodes]
    theta_old = []
    for i in range(n):
        p = nprops[i]
        theta_old.append(p.storage_content(H_old[i] - ys[i])
                         if p else 0.0)
    extra_q = [0.0] * n
    diag = [0.0] * n
    for i in range(n):
        p = nprops[i]
        if p is None:
            continue
        ph = H[i] - ys[i]
        cap = p.storage_at(ph)
        coef = mass[i] * cap / dt
        diag[i] = coef
        theta_m = p.storage_content(ph)
        extra_q[i] = (coef * H[i]
                      - mass[i] * (theta_m - theta_old[i]) / dt)
    return diag, extra_q


def _v0225_stored_water(solver, H):
    nprops = _v0225_node_props(solver)
    mass = _v0225_lumped_mass(solver)
    total = 0.0
    for i, nd in enumerate(solver.mesh.nodes):
        p = nprops[i]
        if p is None:
            continue
        total += mass[i] * p.storage_content(H[i] - nd.y)
    return total


def _v0225_node_storage(solver):
    """v0.2.25's storage in v0.2.26's form: the first element's properties
    with the whole lumped mass (the control: what the fix fixes)."""
    mass = _v0225_lumped_mass(solver)
    props = _v0225_node_props(solver)
    return [((props[i], mass[i]),) if props[i] is not None else ()
            for i in range(solver.mesh.node_count)]


# ----------------------------------------------------------------------
def _column(ny, *, length=1.0, width=0.1, x0=0.0, split=0.5,
            top="top", bottom="bottom"):
    """A column of 2 x ny T3 from y = 0 to ``length``; the elements above
    ``split`` (a fraction of the length) are ``top``, the rest ``bottom``.
    The bottom elements come first: an interface node's first element is a
    bottom one."""
    nodes, elements = [], []
    for j in range(ny + 1):
        for i in range(2):
            nodes.append(Node(len(nodes), x0 + width * i, length * j / ny))
    for j in range(ny):
        a, c = 2 * j, 2 * j + 2
        mat = top if (j + 0.5) / ny > split else bottom
        elements.append(Element(len(elements), (a, a + 1, c + 1), mat))
        elements.append(Element(len(elements), (a, c + 1, c), mat))
    return Mesh(nodes=nodes, elements=elements, target_size=length / ny)


def _exact_water(mesh, props, H):
    """The integral of W over the mesh, element by element with each
    element's own properties (exact for a W linear on each T3)."""
    total = 0.0
    for e in mesh.elements:
        p = props[e.material_id]
        total += e.area(mesh) / 3.0 * sum(
            p.storage_content(H[nid] - mesh.nodes[nid].y) for nid in e.nodes)
    return total


class _TwoLayers:
    """The excess head e(z, t) / e0 in a column of two layers, depth z from
    the drained top (e = 0) to the impermeable base at L (de/dz = 0); layer
    1 (k1, Ss1) over 0 <= z <= h1, layer 2 (k2, Ss2) below, the same
    cv = k/Ss, a uniform initial excess.

    In each layer Ss de/dt = k d2e/dz2; separating e = phi(z) exp(-l^2 cv t)
    gives phi'' + l^2 phi = 0, so phi = sin(l z) in layer 1 (e = 0 on top)
    and phi = A cos(l (L - z)) in layer 2 (no flow at the base). The head
    and the flux k phi' are continuous at z = h1:

        sin(l h1) = A cos(l h2),   k1 cos(l h1) = A k2 sin(l h2),

    whence the eigenvalues, k2 sin(l h1) sin(l h2) = k1 cos(l h1) cos(l h2)
    (written without the poles of tan(l h1) tan(l h2) = k1/k2). It is a
    Sturm-Liouville problem (k phi')' + l^2 Ss phi = 0: the phi are
    orthogonal with the weight Ss, and the coefficient of each is
    int Ss phi / int Ss phi^2 (Carslaw & Jaeger 1959, composite solids)."""

    def __init__(self, k1, ss1, h1, k2, ss2, h2, modes=60):
        self.h1, self.h2, self.L = h1, h2, h1 + h2
        self.cv = k1 / ss1
        assert abs(k2 / ss2 - self.cv) < 1e-12 * self.cv

        def f(lam):
            return (k2 * math.sin(lam * h1) * math.sin(lam * h2)
                    - k1 * math.cos(lam * h1) * math.cos(lam * h2))

        self.lams = []
        a, step = 1e-9, math.pi / self.L / 200.0
        fa = f(a)
        while len(self.lams) < modes:
            b = a + step
            fb = f(b)
            if fa * fb < 0.0:
                self.lams.append(brentq(f, a, b, xtol=1e-15))
            a, fa = b, fb
        self.A = [math.sin(lam * h1) / math.cos(lam * h2)
                  if abs(math.cos(lam * h2)) > 0.1
                  else k1 * math.cos(lam * h1) / (k2 * math.sin(lam * h2))
                  for lam in self.lams]
        self.c = []
        for j in range(modes):
            num = den = 0.0
            for lo, hi, ss in ((0.0, h1, ss1), (h1, self.L, ss2)):
                num += ss * quad(lambda z: self.phi(j, z), lo, hi,
                                 limit=200)[0]
                den += ss * quad(lambda z: self.phi(j, z) ** 2, lo, hi,
                                 limit=200)[0]
            self.c.append(num / den)

    def phi(self, j, z):
        lam = self.lams[j]
        if z <= self.h1:
            return math.sin(lam * z)
        return self.A[j] * math.cos(lam * (self.L - z))

    def excess(self, z, t):
        return sum(c * self.phi(j, z) * math.exp(-lam * lam * self.cv * t)
                   for j, (c, lam) in enumerate(zip(self.c, self.lams)))


def _terzaghi(z, t, cv, H, terms=200):
    """One layer, drained at z = 0 and impermeable at H, a uniform initial
    excess (Terzaghi 1923): sum 2/M sin(M z/H) exp(-M^2 cv t/H^2),
    M = pi (2m + 1)/2."""
    out = 0.0
    for m in range(terms):
        M = math.pi * (2 * m + 1) / 2.0
        out += (2.0 / M * math.sin(M * z / H)
                * math.exp(-M * M * cv * t / (H * H)))
    return out


# ----------------------------------------------------------------------
TOP_FIRST = ((1.0, 1.0), (10.0, 10.0))      # (k, Ss) of the top, the bottom
SOFT_TOP = ((10.0, 10.0), (1.0, 1.0))
H_FINAL = 11.0                              # above the column: all saturated


def _dissipate(layers, ny, steps, times, *, old=False):
    """The column of :class:`_TwoLayers`, 1 m, the interface at mid-height,
    meshed with ``ny`` rows and stepped to t = 1 in ``steps`` steps of
    backward Euler; the heads at ``times``."""
    (k1, s1), (k2, s2) = layers
    mesh = _column(ny)
    props = {"top": HydraulicProperties(ks=k1, specific_storage=s1),
             "bottom": HydraulicProperties(ks=k2, specific_storage=s2)}
    solver = TransientSeepageSolver(mesh, props, relaxation=1.0)
    if old:
        solver._node_storage = lambda: _v0225_node_storage(solver)
    bcs = SeepageBoundaryConditions()
    for nd in mesh.nodes:
        if nd.y == 1.0:
            bcs.add_node(nd.id, BCType.TOTAL_HEAD, H_FINAL)
    H = [H_FINAL + (0.0 if nd.y == 1.0 else 1.0) for nd in mesh.nodes]
    dt = 1.0 / steps
    out, active = {}, None
    for s in range(1, steps + 1):
        H, active, converged, _it, _res = solver.step(bcs, H, dt, active)
        assert converged
        for t in times:
            if abs(s * dt - t) < 1e-6 * dt:
                out[t] = H
    return mesh, out


def _worst(layers, ny, steps, times, *, old=False):
    exact = _TwoLayers(layers[0][0], layers[0][1], 0.5,
                       layers[1][0], layers[1][1], 0.5)
    mesh, heads = _dissipate(layers, ny, steps, times, old=old)
    return max(abs(heads[t][nd.id] - H_FINAL - exact.excess(1.0 - nd.y, t))
               for t in times for nd in mesh.nodes)


class TestTheReference:
    def test_one_layer_is_terzaghi(self):
        two = _TwoLayers(2.0, 4.0, 0.3, 2.0, 4.0, 0.7)
        for t in (0.01, 0.1, 0.5):
            for z in (0.0, 0.15, 0.3, 0.55, 1.0):
                assert abs(two.excess(z, t)
                           - _terzaghi(z, t, 0.5, 1.0)) < 1e-6

    def test_the_excess_starts_uniform_and_dies(self):
        two = _TwoLayers(*TOP_FIRST[0], 0.5, *TOP_FIRST[1], 0.5)
        assert abs(two.excess(0.7, 1e-4) - 1.0) < 1e-3
        assert abs(two.excess(0.0, 0.3)) < 1e-12
        assert two.excess(1.0, 100.0) < 1e-6

    def test_equal_layers_have_closed_form_eigenvalues(self):
        """With h1 = h2 = h the eigenvalue equation is tan^2(l h) = k1/k2:
        l h = m pi +- atan(sqrt(k1/k2))."""
        for (top, bottom) in (TOP_FIRST, SOFT_TOP):
            two = _TwoLayers(*top, 0.5, *bottom, 0.5)
            a = math.atan(math.sqrt(top[0] / bottom[0]))
            closed = sorted(2.0 * (m * math.pi + s * a)
                            for m in range(12) for s in (1, -1)
                            if m * math.pi + s * a > 0.0)
            for lam, ref in zip(two.lams[:20], closed):
                assert abs(lam - ref) < 1e-10


class TestTheMassBalance:
    """One step of a column of two layers whose heads rise from below."""

    PROPS = {"top": HydraulicProperties(ks=1e-5, specific_storage=1e-2),
             "bottom": HydraulicProperties(ks=1e-5, specific_storage=1e-3)}

    def _step(self, *, old=False, dt=100.0):
        mesh = _column(4, length=2.0, width=1.0)
        solver = TransientSeepageSolver(mesh, self.PROPS)
        if old:
            solver._node_storage = lambda: _v0225_node_storage(solver)
        bcs = SeepageBoundaryConditions()
        for nd in mesh.nodes:
            if nd.y == 0.0:
                bcs.add_node(nd.id, BCType.TOTAL_HEAD, 10.0)
            elif nd.y == 2.0:
                bcs.add_node(nd.id, BCType.TOTAL_HEAD, 12.0)
        H0 = [12.0 if nd.y == 2.0 else 10.0 for nd in mesh.nodes]
        H1, _active, converged, _it, res = solver.step(bcs, H0, dt)
        assert converged
        return (mesh, solver, H0, H1, dt * sum(res.reactions))

    def test_the_water_in_the_mesh_grows_by_what_flows_in(self):
        mesh, solver, H0, H1, inflow = self._step()
        grown = (_exact_water(mesh, self.PROPS, H1)
                 - _exact_water(mesh, self.PROPS, H0))
        assert inflow > 0.0
        assert abs(grown - inflow) < 1e-9 * inflow
        assert abs(solver.stored_water(H1) - solver.stored_water(H0)
                   - inflow) < 1e-9 * inflow

    def test_the_stored_water_is_the_integral(self):
        mesh, solver, H0, H1, _ = self._step()
        for H in (H0, H1):
            exact = _exact_water(mesh, self.PROPS, H)
            assert abs(solver.stored_water(H) - exact) < 1e-12 * exact

    def test_control_the_first_element_misses_it(self):
        mesh, _solver, H0, H1, inflow = self._step(old=True)
        grown = (_exact_water(mesh, self.PROPS, H1)
                 - _exact_water(mesh, self.PROPS, H0))
        assert abs(grown - inflow) > 0.1 * inflow


class TestTwoLayers:
    """The dissipation in a column of two layers, k and Ss 1 and 10, the
    same cv, at h = 0.05 with 1600 steps: the error left is the mesh's
    and the time step's. Measured (max |e - exact| / e0 at t = 0.25, 0.5
    and 1): 2e-4 (stiff top) and 1.8e-3 (soft top); with v0.2.25's storage
    1.1e-2 and 2.7e-2, and it did not fall with the time step."""

    TIMES = (0.25, 0.5, 1.0)
    TOL = 3e-3

    def test_stiff_layer_on_top(self):
        assert _worst(TOP_FIRST, 20, 1600, self.TIMES) < self.TOL

    def test_soft_layer_on_top(self):
        assert _worst(SOFT_TOP, 20, 1600, self.TIMES) < self.TOL

    def test_control_v0225_storage_misses_both(self):
        for layers in (TOP_FIRST, SOFT_TOP):
            assert _worst(layers, 20, 1600, self.TIMES, old=True) > 3 * self.TOL


# ----------------------------------------------------------------------
def _recorded_run(solver, bcs, H0, dt, steps):
    """Step ``solver`` and keep, for each linear solve, the iterate H, the
    step's starting heads and the storage it assembled."""
    seen, state = [], {}
    element_kr, solve = solver._element_kr, solver._solve_linear_step

    def kr(H):
        state["H"] = list(H)
        return element_kr(H)

    def linear(bcs_, kr_, extra_dirichlet, diag, extra_q, **kw):
        seen.append((state["H"], state["H_old"], list(diag), list(extra_q)))
        return solve(bcs_, kr_, extra_dirichlet, diag, extra_q, **kw)

    solver._element_kr, solver._solve_linear_step = kr, linear
    H, active, heads = list(H0), None, []
    for _ in range(steps):
        state["H_old"] = list(H)
        H, active, _conv, _it, _res = solver.step(bcs, H, dt, active)
        heads.append(H)
    del solver._element_kr, solver._solve_linear_step
    return seen, heads


def _hex(values):
    return [v.hex() for v in values]


def _one_material_cases():
    """(label, mesh, props, axisymmetric, bcs, H0, dt): saturated and with
    a falling water table, in the plane and axisymmetric."""
    sat = HydraulicProperties(ks=1e-5, specific_storage=1e-3)
    unsat = HydraulicProperties(
        ks=1e-5, model=PermeabilityModel.VAN_GENUCHTEN, vg_alpha=3.35,
        vg_n=2.0, wc_sat=0.368, wc_res=0.102, kr_min=1e-12,
        specific_storage=1e-4)
    out = []
    for axi in (False, True):
        for label, p, h_bottom, h0 in (("saturated", sat, 10.0, 12.0),
                                       ("unsaturated", unsat, 0.2, 1.0)):
            mesh = _column(8, length=1.0, width=0.5, x0=0.5,
                           top="m", bottom="m")
            bcs = SeepageBoundaryConditions()
            for nd in mesh.nodes:
                if nd.y == 0.0:
                    bcs.add_node(nd.id, BCType.TOTAL_HEAD, h_bottom)
            out.append((f"{label}, {'axisymmetric' if axi else 'plane'}",
                        mesh, {"m": p}, axi, bcs,
                        [h0] * mesh.node_count, 50.0))
    return out


class TestOneMaterialIsV0225:
    def test_the_assembled_storage_is_v0225_to_the_bit(self):
        for label, mesh, props, axi, bcs, H0, dt in _one_material_cases():
            solver = TransientSeepageSolver(mesh, props, axisymmetric=axi,
                                            relaxation=0.5)
            seen, heads = _recorded_run(solver, bcs, H0, dt, 4)
            assert len(seen) > 4, label
            for H, H_old, diag, extra_q in seen:
                d0, q0 = _v0225_storage(solver, H, H_old, dt)
                assert _hex(diag) == _hex(d0), label
                assert _hex(extra_q) == _hex(q0), label
            for H in [H0] + heads:
                assert (solver.stored_water(H).hex()
                        == _v0225_stored_water(solver, H).hex()), label

    def test_the_unsaturated_case_is_unsaturated(self):
        label, mesh, props, axi, bcs, H0, dt = _one_material_cases()[1]
        solver = TransientSeepageSolver(mesh, props, relaxation=0.5)
        _seen, heads = _recorded_run(solver, bcs, H0, dt, 4)
        assert any(h - nd.y < 0.0 for h, nd in zip(heads[-1], mesh.nodes))

    def test_equal_properties_are_one_material(self):
        for label, mesh, props, axi, bcs, H0, dt in _one_material_cases():
            p = props["m"]
            twin = HydraulicProperties(**{f: getattr(p, f)
                                          for f in p.__dataclass_fields__})
            assert twin == p and twin is not p
            split = _column(8, length=1.0, width=0.5, x0=0.5,
                            top="a", bottom="b")
            runs = []
            for m, pr in ((mesh, props), (split, {"a": twin, "b": p})):
                solver = TransientSeepageSolver(m, pr, axisymmetric=axi,
                                                relaxation=0.5)
                runs.append(_recorded_run(solver, bcs, H0, dt, 4)[1])
            assert [_hex(h) for h in runs[0]] == [_hex(h) for h in runs[1]], \
                label


class TestTheWeights:
    def test_axisymmetric_weights_are_the_ring_integrals(self):
        """Per material, a node's weight is the integral of N_i r over that
        material's elements, A (2 r_i + r_j + r_k)/12; together they are
        the node's lumped mass."""
        mesh = _column(4, length=2.0, width=1.0, x0=0.5)
        props = {"top": HydraulicProperties(specific_storage=1e-2),
                 "bottom": HydraulicProperties(specific_storage=1e-3)}
        solver = TransientSeepageSolver(mesh, props, axisymmetric=True)
        expected = [dict() for _ in mesh.nodes]
        for e in mesh.elements:
            xs = [mesh.nodes[n].x for n in e.nodes]
            for k, nid in enumerate(e.nodes):
                w = e.area(mesh) * (xs[k] + sum(xs)) / 12.0
                d = expected[nid]
                d[e.material_id] = d.get(e.material_id, 0.0) + w
        mass = solver._lumped_mass()
        storage = solver._node_storage()
        interface = 0
        for nid, pairs in enumerate(storage):
            got = {("top" if p is props["top"] else "bottom"): w
                   for p, w in pairs}
            assert got.keys() == expected[nid].keys()
            for key, w in got.items():
                assert abs(w - expected[nid][key]) < 1e-14
            assert abs(sum(got.values()) - mass[nid]) < 1e-14
            interface += len(pairs) == 2
        assert interface == 2

    def test_the_weights_follow_the_axisymmetric_switch(self):
        mesh = _column(2, width=1.0, x0=1.0)
        solver = TransientSeepageSolver(mesh)
        plane = [w for _p, w in solver._node_storage()[0]]
        solver.axisymmetric = True
        axi = [w for _p, w in solver._node_storage()[0]]
        assert plane != axi
        assert abs(sum(axi) - solver._lumped_mass()[0]) < 1e-15
        solver.axisymmetric = False
        assert [w for _p, w in solver._node_storage()[0]] == plane

    def test_a_node_no_element_holds_stores_nothing(self):
        mesh = _column(2)
        mesh.nodes.append(Node(len(mesh.nodes), 5.0, 5.0))
        solver = TransientSeepageSolver(mesh)
        assert solver._node_storage()[-1] == ()
