# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
Meshes and exact solutions for the flow tests of v0.2.42. Not a test file.
"""
from __future__ import annotations

from ogr_core.fem import Element, Mesh, Node


def grid(nx, ny, width, height, x0=0.0, y0=0.0, bend=None, material="m"):
    """A rectangle in nx x ny cells of two triangles; ``bend(x, y)`` moves
    its nodes, and ``material(xc, yc)`` may name each triangle's."""
    pts = [(x0 + width * i / nx, y0 + height * j / ny)
           for j in range(ny + 1) for i in range(nx + 1)]
    if bend is not None:
        pts = [bend(*p) for p in pts]
    nodes = [Node(k, x, y) for k, (x, y) in enumerate(pts)]
    elements = []
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            b, d, c = a + 1, a + nx + 1, a + nx + 2
            for t in ((a, b, c), (a, c, d)):
                name = material
                if callable(material):
                    name = material(sum(pts[k][0] for k in t) / 3.0,
                                    sum(pts[k][1] for k in t) / 3.0)
                elements.append(Element(len(elements), t, name))
    return Mesh(nodes=nodes, elements=elements, target_size=height / ny)
