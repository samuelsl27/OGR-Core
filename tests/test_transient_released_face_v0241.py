# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.41 — a node leaves the seepage face when its condition stops being one.

The defect
----------
``TransientSeepageSolver`` carries the nodes held at P = 0 from one time step
to the next, and from one stage to the next. The switching only looks at the
nodes that are a seepage face NOW, so a node that was one in the stage before
and has another condition in this one was never released: P = 0 was written
over its new condition. Measured on this block, a reservoir that goes back
from 1 m to 3 m left two nodes at 1.25 m and 1.5 m, their own elevations,
instead of the 3 m prescribed there, and the stage said it had converged.

What is checked, none of it a capture of what the code prints (rule 1):

* a prescribed head is the head of the result, exactly;
* a node that becomes impermeable is not held at P = 0;
* where no node stays on the face, a step starts from the head field alone:
  the stage computed after another is, to the bit, the same stage started
  from that one's heads.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ogr_core.hydraulic import HydraulicProperties  # noqa: E402
from ogr_core.hydraulic.hydraulic_properties import (  # noqa: E402
    PermeabilityModel)
from ogr_core.fem.mesh import Element, Mesh, Node  # noqa: E402
from ogr_core.fem.seepage import (  # noqa: E402
    BCType, SeepageBoundaryConditions, TransientSeepageSolver,
    TransientStage)

SIDE, N = 4.0, 16
INLAND = 3.5
LOW, HIGH = 1.0, 3.0
T1, T2 = 5e4, 1e5


def _mesh():
    h = SIDE / N
    nodes = [Node(j * (N + 1) + i, i * h, j * h)
             for j in range(N + 1) for i in range(N + 1)]
    elements = []
    for j in range(N):
        for i in range(N):
            a = j * (N + 1) + i
            b, d, c = a + 1, a + N + 1, a + N + 2
            elements.append(Element(len(elements), (a, b, c), "m"))
            elements.append(Element(len(elements), (a, c, d), "m"))
    return Mesh(nodes=nodes, elements=elements, target_size=h)


def _bcs(mesh, level, above=BCType.UNKNOWN):
    """Water at 3.5 m inland (x = 0) and a reservoir at ``level`` on the
    other side, whose nodes above it are ``above``."""
    bcs = SeepageBoundaryConditions()
    for nd in mesh.nodes:
        if nd.x == 0.0 and nd.y <= INLAND:
            bcs.add_node(nd.id, BCType.TOTAL_HEAD, INLAND)
        elif nd.x == SIDE:
            if nd.y <= level:
                bcs.add_node(nd.id, BCType.TOTAL_HEAD, level)
            else:
                bcs.add_node(nd.id, above)
    return bcs


def _solver(mesh):
    soil = HydraulicProperties(
        ks=1e-5, model=PermeabilityModel.VAN_GENUCHTEN, vg_alpha=2.0,
        vg_n=2.0, wc_sat=0.4, wc_res=0.05, specific_storage=1e-4)
    return TransientSeepageSolver(mesh, {"m": soil}, time_steps=8,
                                  max_picard=200, tolerance=1e-6)


class TestARisingReservoir:
    _cache: dict = {}

    def _run(self):
        if not self._cache:
            mesh = _mesh()
            low, high = _bcs(mesh, LOW), _bcs(mesh, HIGH)
            stages = _solver(mesh).solve_transient(
                [TransientStage(T1, bcs=low), TransientStage(T2, bcs=high)],
                initial_bcs=low)
            alone = _solver(mesh).solve_transient(
                [TransientStage(T2 - T1, bcs=high)],
                initial_head=stages[0].total_head)[0]
            self._cache.update(mesh=mesh, high=high, stages=stages,
                               alone=alone)
        return self._cache

    def test_the_case_has_a_face_below_the_new_level(self):
        c = self._run()
        assert all(r.converged for r in c["stages"])
        ys = [c["mesh"].nodes[i].y for i in c["stages"][0].seepage_nodes]
        assert any(LOW < y <= HIGH for y in ys), ys

    def test_every_prescribed_head_is_the_head(self):
        c = self._run()
        H = c["stages"][1].total_head
        for b in c["high"].nodes:
            if b.bc_type == BCType.TOTAL_HEAD:
                assert H[b.node_id] == b.value, (
                    c["mesh"].nodes[b.node_id].y, H[b.node_id], b.value)

    def test_the_stage_is_the_one_started_from_its_heads(self):
        c = self._run()
        assert c["stages"][1].total_head == c["alone"].total_head
        assert c["stages"][1].seepage_nodes == c["alone"].seepage_nodes


class TestAFaceThatIsSealed:
    def test_an_impermeable_node_is_not_held_at_zero_pressure(self):
        mesh = _mesh()
        low = _bcs(mesh, LOW)
        sealed = _bcs(mesh, LOW, above=BCType.NODAL_FLOW)
        r1, r2 = _solver(mesh).solve_transient(
            [TransientStage(T1, bcs=low), TransientStage(T2, bcs=sealed)],
            initial_bcs=low)
        assert r1.seepage_nodes and r1.converged and r2.converged
        assert r2.seepage_nodes == []
        # nothing leaves through them, and the water behind stands above
        q = max(abs(v) for v in r2.reactions)
        for i in r1.seepage_nodes:
            assert abs(r2.reactions[i]) < 1e-9 * q, r2.reactions[i]
            assert r2.pressure_head[i] > 0.0, r2.pressure_head[i]


class TestTheStep:
    def test_step_releases_a_node_its_caller_still_calls_active(self):
        mesh = _mesh()
        high = _bcs(mesh, HIGH)
        H = [INLAND] * mesh.node_count
        # a node of the reservoir, given as held
        nid = next(b.node_id for b in high.nodes
                   if b.value == HIGH and mesh.nodes[b.node_id].y == 2.0)
        got, active, _ok, _it, _r = _solver(mesh).step(high, H, 1e3, {nid})
        want, active2, _ok, _it, _r = _solver(mesh).step(high, H, 1e3, set())
        assert nid not in active
        assert got == want and active == active2
