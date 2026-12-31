# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
The seepage conditions of a mesh, as geometry (v0.2.42, asked by OGR FEM2D).

A project keeps its conditions by node of its own mesh, so a program with
another mesh could not read them. The file has that mesh too, and between
the two they say where each condition is: :func:`conditions_by_boundary`
gives them as lines and points with their values, and
:func:`apply_conditions` puts such lines on any mesh.

What the lines keep and what they do not:

* **A line is a run of boundary sides whose two nodes have the same
  condition.** Its value may change along it, straight between its points,
  as the head does between two nodes; vertices that say nothing (in line,
  with the value the others already give) are left out.
* **The side between a seepage face and a prescribed head is of the face.**
  By nodes that side belongs to neither, and in a finer mesh its new nodes
  would have no condition, a gap as long as a side of the old mesh. The head
  still rules at its own node.
* **A flow at a node is a point**, not a flux along the boundary: its value
  is the water it gives. A flow of zero without a seepage face or a table is
  what a boundary without conditions is, and is left out.
* A condition on a node that is not on the boundary is a point.

Author: Samuel Sáez López
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from .bc_targets import value_along
from .seepage_data import BCType, SeepageBoundaryConditions

_HEADS = (BCType.TOTAL_HEAD, BCType.PRESSURE_HEAD, BCType.ZERO_PRESSURE)


@dataclass(frozen=True)
class BoundaryCondition:
    """One condition where it is: along the polyline ``points``, or at a
    point when there is only one. ``values[k]`` is its value at
    ``points[k]``; the other fields are those of ``NodeBC`` and
    ``SegmentBC``."""

    bc_type: BCType
    points: tuple
    values: tuple
    seepage_face: bool = False
    table: str = ""
    reservoir: bool = False
    vertical: bool = False

    @property
    def constant(self) -> bool:
        """Whether its value is one number."""
        return all(v == self.values[0] for v in self.values)


# ----------------------------------------------------------------------
def _chains(edges, alone=()) -> list:
    """The sides ``edges`` as chains of nodes, each side in one: they are cut
    where other than two of them meet, and a closed one repeats its first
    node. Then each node of ``alone`` that no side holds, by itself."""
    nbr: dict = {}
    for a, b in edges:
        nbr.setdefault(a, []).append(b)
        nbr.setdefault(b, []).append(a)
    left = {frozenset(e) for e in edges}
    out = []

    def walk(a, b):
        chain = [a, b]
        left.discard(frozenset((a, b)))
        while len(nbr[chain[-1]]) == 2 and chain[-1] != chain[0]:
            nxt = [c for c in nbr[chain[-1]]
                   if frozenset((chain[-1], c)) in left]
            if not nxt:
                break
            left.discard(frozenset((chain[-1], nxt[0])))
            chain.append(nxt[0])
        out.append(chain)
    for a in sorted(nbr):                   # the open ones, from an end
        if len(nbr[a]) != 2:
            for b in sorted(nbr[a]):
                if frozenset((a, b)) in left:
                    walk(a, b)
    for a in sorted(nbr):                   # what is left is closed
        for b in sorted(nbr[a]):
            if frozenset((a, b)) in left:
                walk(a, b)
    out.extend([i] for i in sorted(alone) if i not in nbr)
    return out


def _needed(points, values, tol) -> list:
    """The positions of the vertices a line needs: a vertex goes when the
    line between those that stay passes within ``tol`` of it, going forward,
    with its value there."""
    scale = max((abs(v) for v in values), default=0.0)
    keep, i = [0], 0
    while i < len(points) - 1:
        j = i + 1
        while j + 1 < len(points):
            (x0, y0), (x1, y1) = points[i], points[j + 1]
            dx, dy = x1 - x0, y1 - y0
            L = math.hypot(dx, dy)
            if L <= tol:
                break
            last, fits = 0.0, True
            for k in range(i + 1, j + 1):
                px, py = points[k][0] - x0, points[k][1] - y0
                t = (px * dx + py * dy) / (L * L)
                v = values[i] + (values[j + 1] - values[i]) * t
                if (abs(px * dy - py * dx) > tol * L or not last < t < 1.0
                        or abs(v - values[k]) > 1e-9 * scale):
                    fits = False
                    break
                last = t
            if not fits:
                break
            j += 1
        keep.append(j)
        i = j
    return keep


def conditions_by_boundary(bcs: SeepageBoundaryConditions, mesh) -> list:
    """The conditions ``bcs`` of ``mesh`` as :class:`BoundaryCondition`
    lines and points (the module's notes say what they keep). The tables they
    name are ``bcs.tables``."""
    nodes = mesh.nodes
    xs, ys = [nd.x for nd in nodes], [nd.y for nd in nodes]
    tol = 1e-9 * (math.hypot(max(xs) - min(xs), max(ys) - min(ys)) or 1.0)
    sides = sorted(tuple(sorted(e)) for e in mesh.boundary_edges())
    of = {b.node_id: b for b in bcs.nodes}
    groups: dict = {}
    points_only = []
    for nid in sorted(of):
        b = of[nid]
        if b.bc_type == BCType.NODAL_FLOW:
            if b.value or b.table:
                points_only.append(b)
                continue
            if not b.seepage_face:
                continue
        key = (b.bc_type, b.seepage_face, b.table, b.reservoir)
        groups.setdefault(key, set()).add(nid)

    out = []

    def line(chain, value, **fields):
        pts = [(nodes[i].x, nodes[i].y) for i in chain]
        vals = [value(i) for i in chain]
        keep = _needed(pts, vals, tol)
        out.append(BoundaryCondition(points=tuple(pts[k] for k in keep),
                                     values=tuple(vals[k] for k in keep),
                                     **fields))

    for key, members in groups.items():
        kind, face, table, reservoir = key
        mine = [e for e in sides if e[0] in members and e[1] in members]
        if kind in (BCType.UNKNOWN, BCType.NODAL_FLOW):         # a face
            mine += [(a, b) for a, b in sides
                     if (a in members) != (b in members)
                     and (b if a in members else a) in of
                     and of[b if a in members else a].bc_type in _HEADS]
        for chain in _chains(mine, members):
            line(chain, lambda i: (of[i].value if i in members else 0.0),
                 bc_type=kind, seepage_face=face, table=table,
                 reservoir=reservoir)
    for b in points_only:
        line([b.node_id], lambda i: of[i].value, bc_type=b.bc_type,
             seepage_face=b.seepage_face, table=b.table)
    # two infiltrations of one side add up in the solver, so they do here
    on_side: dict = {}
    for s in bcs.segments:
        on_side.setdefault((tuple(sorted((s.node_a, s.node_b))),
                            s.seepage_face, s.table, s.vertical),
                           []).append(s.q)
    rains: dict = {}
    for (side, *how), qs in on_side.items():
        rains.setdefault((math.fsum(qs), *how), []).append(side)
    for (q, face, table, vertical), edges in rains.items():
        for chain in _chains(edges):
            line(chain, lambda i, q=q: q, bc_type=BCType.INFILTRATION,
                 seepage_face=face, table=table, vertical=vertical)
    return out


# ----------------------------------------------------------------------
def _off(points, x, y) -> float:
    """How far (x, y) is from the polyline ``points``."""
    if len(points) == 1:
        return math.dist(points[0], (x, y))
    best = math.inf
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        dx, dy = x1 - x0, y1 - y0
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 <= 0 else max(0.0, min(1.0, (
            (x - x0) * dx + (y - y0) * dy) / L2))
        best = min(best, math.hypot(x - (x0 + t * dx), y - (y0 + t * dy)))
    return best


def apply_conditions(conditions, mesh, tables: Optional[dict] = None,
                     tol: Optional[float] = None):
    """``conditions`` on ``mesh``: ``(bcs, missed)``, the
    ``SeepageBoundaryConditions`` they are there and the list of those that
    found no node or side of its boundary.

    ``tol`` is how far from a line a node still is on it, 1e-4 of the mesh's
    diagonal unless given. A point goes to the nearest node of the mesh, and
    needs one that near. Where two lines meet, a prescribed head rules over a
    flow and a flow over a seepage face."""
    nodes = mesh.nodes
    if tol is None:
        xs, ys = [nd.x for nd in nodes], [nd.y for nd in nodes]
        tol = 1e-4 * math.hypot(max(xs) - min(xs), max(ys) - min(ys))
    sides = sorted(tuple(sorted(e)) for e in mesh.boundary_edges())
    boundary = sorted({i for e in sides for i in e})
    bcs = SeepageBoundaryConditions(tables=dict(tables or {}))

    def rank(c):
        return (2 if c.bc_type in _HEADS
                else 0 if c.bc_type == BCType.UNKNOWN else 1)
    missed = []
    for c in sorted(conditions, key=rank):
        if c.bc_type == BCType.INFILTRATION:
            on = {i for i in boundary
                  if _off(c.points, nodes[i].x, nodes[i].y) <= tol}
            mine = [(a, b) for a, b in sides if a in on and b in on and _off(
                c.points, (nodes[a].x + nodes[b].x) / 2.0,
                (nodes[a].y + nodes[b].y) / 2.0) <= tol]
            for a, b in mine:
                bcs.add_segment(a, b, c.values[0], c.seepage_face,
                                table=c.table, vertical=c.vertical)
            if not mine:
                missed.append(c)
            continue
        if len(c.points) == 1:
            i = min(range(len(nodes)), key=lambda i: math.dist(
                c.points[0], (nodes[i].x, nodes[i].y)))
            ids = [i] if math.dist(c.points[0],
                                   (nodes[i].x, nodes[i].y)) <= tol else []
        else:
            ids = [i for i in boundary
                   if _off(c.points, nodes[i].x, nodes[i].y) <= tol]
        for i in ids:
            bcs.add_node(i, c.bc_type,
                         value_along(c.points, c.values, nodes[i].x,
                                     nodes[i].y), c.seepage_face,
                         table=c.table, reservoir=c.reservoir)
        if not ids:
            missed.append(c)
    return bcs, missed
