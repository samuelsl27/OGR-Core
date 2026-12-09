# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.25 — the streamlines of a seepage field do not depend on the scale of
its velocity (``ogr_core.fem.streamlines``), validated against external
identities (rule 1).

Reported by OGR FEM2D (its spec 017, T7, 2026-12-08): the line of a uniform
field of 3e-6 m/s (a real soil: k = 1e-5 m/s, gradient 0.3) left its straight
line by 1.38 m on its mesh; the same field times 1e6 gave it straight. The
cause: ``_exit`` compared the ray parameter t of ``point + t*v``, a TIME,
with ``eps = 1e-12 * size``, a LENGTH. Leaving an element, the edge it had
come in by lies a rounding away (~1e-16 m), at t ~ 1e-10 s when |v| is
3e-6 m/s, above that eps; the tracer took it as the exit and went back out.
Measured here before the fix, on the 10 x 4 m rectangle meshed at 0.5 m:
the line from (1, 2) bent by 0.38 m and stopped at x = 2.

What these tests hold, none of it a capture of what the code prints:

* **an identity**: the streamlines of c*v are those of v, for any c > 0
  (the direction of the velocity is all a streamline follows);
* **a uniform field** has straight streamlines, from boundary to boundary,
  at the velocity of a real soil;
* **a closed-form flow**: the stagnation-point flow of the potential
  phi = x^2 - y^2, velocity (-2x, 2y), stream function psi = 2xy (its
  harmonic conjugate by Cauchy-Riemann: phi + i psi = z^2), whose
  streamlines are the hyperbolas x*y = constant; times 1e-6 it keeps them.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ogr_core.geometry import Polyline, Vertex  # noqa: E402
from ogr_core.geometry.regions import MaterialRegion  # noqa: E402
from ogr_core.fem.generator import generate_mesh  # noqa: E402
from ogr_core.fem.mesh import Element, Mesh, Node  # noqa: E402
from ogr_core.fem.streamlines import (  # noqa: E402
    _exit, seed_points, streamlines, trace_streamline)

# k = 1e-5 m/s under a gradient of 0.3: the Darcy velocity of a real soil.
SOIL = 3e-6


def _rectangle(w=10.0, h=4.0, size=0.5):
    """An unstructured mesh, as a program builds one."""
    poly = Polyline(vertices=[Vertex(0, 0), Vertex(w, 0), Vertex(w, h),
                              Vertex(0, h)], closed=True)
    return generate_mesh([MaterialRegion(polygon=poly, material_id="m")],
                         target_size=size)


def _grid(nx, ny, x0, x1, y0, y1):
    """A structured mesh of linear triangles, the diagonals alternating so
    that no direction is favoured."""
    nodes = []
    for j in range(ny + 1):
        for i in range(nx + 1):
            nodes.append(Node(len(nodes), x0 + (x1 - x0) * i / nx,
                              y0 + (y1 - y0) * j / ny))
    elements = []
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            b, c = a + 1, a + nx + 1
            d = c + 1
            tris = ((a, b, d), (a, d, c)) if (i + j) % 2 == 0 \
                else ((a, b, c), (b, d, c))
            for t in tris:
                elements.append(Element(len(elements), t))
    return Mesh(nodes=nodes, elements=elements)


def _stagnation(mesh, scale=1.0):
    """``scale`` times the exact velocity -grad(x^2 - y^2) at each
    element's centroid."""
    out = []
    for e in mesh.elements:
        cx, cy = e.centroid(mesh)
        out.append((-2.0 * cx * scale, 2.0 * cy * scale))
    return out


def _on_rectangle_edge(point, x0, x1, y0, y1):
    x, y = point
    return min(abs(x - x0), abs(x - x1), abs(y - y0), abs(y - y1))


# ======================================================================
class TestAUniformFieldOfARealSoil:

    def test_the_reported_line_is_straight_from_side_to_side(self):
        """FEM2D's case: v = (3e-6, 0) everywhere, the line from (1, 2) is
        y = 2 from x = 0 to x = 10."""
        mesh = _rectangle()
        line = trace_streamline(mesh, [(SOIL, 0.0)] * len(mesh.elements),
                                (1.0, 2.0))
        assert max(abs(y - 2.0) for _x, y in line) < 1e-9
        assert abs(line[0][0]) < 1e-9, line[0]
        assert abs(line[-1][0] - 10.0) < 1e-9, line[-1]

    def test_every_line_of_an_oblique_field_is_straight(self):
        mesh = _rectangle()
        v = (SOIL, 0.4 * SOIL)
        field = [v] * len(mesh.elements)
        # 4 of the 8 seeds across the mean flow fall inside the rectangle:
        # a line from each
        seeds = seed_points(mesh, field, count=8)
        lines = streamlines(mesh, field, count=8)
        assert len(seeds) >= 4 and len(lines) == len(seeds)
        for line in lines:
            for (ax, ay), (bx, by) in zip(line, line[1:]):
                dx, dy = bx - ax, by - ay
                sine = abs(dx * v[1] - dy * v[0]) / (math.hypot(dx, dy)
                                                     * math.hypot(*v))
                assert sine < 1e-9, sine
                assert dx * v[0] + dy * v[1] > 0.0     # downstream
            for end in (line[0], line[-1]):
                assert _on_rectangle_edge(end, 0, 10, 0, 4) < 1e-9, end


class TestTheScaleDoesNotMatter:
    """The streamlines of c*v are those of v."""

    SCALES = (1e-9, SOIL, 1.0, 1e3)

    def test_the_same_points_at_every_scale(self):
        mesh = _grid(30, 30, 0.5, 3.0, 0.5, 3.0)
        for start in ((2.5, 1.0), (1.2, 1.2), (2.9, 0.7)):
            ref = trace_streamline(mesh, _stagnation(mesh), start)
            assert len(ref) > 10
            for c in self.SCALES:
                line = trace_streamline(mesh, _stagnation(mesh, c), start)
                assert len(line) == len(ref), (start, c, len(line))
                worst = max(math.hypot(x - rx, y - ry)
                            for (x, y), (rx, ry) in zip(line, ref))
                assert worst < 1e-9, (start, c, worst)

    def test_the_same_lines_on_an_unstructured_mesh(self):
        mesh = _rectangle()
        v = [(1.0, 0.3)] * len(mesh.elements)
        ref = streamlines(mesh, v, count=8)
        for c in self.SCALES:
            lines = streamlines(mesh, [(c * vx, c * vy) for vx, vy in v],
                                count=8)
            assert len(lines) == len(ref)
            for line, r in zip(lines, ref):
                assert len(line) == len(r), c
                for (x, y), (rx, ry) in zip(line, r):
                    assert math.hypot(x - rx, y - ry) < 1e-9, c


class TestTheClosedFormFlowAtASoilsScale:

    def test_x_times_y_is_kept_from_boundary_to_boundary(self):
        """From (2.5, 1): x*y = 2.5, upstream to x = 3 and downstream to
        y = 3, with the velocities of a soil."""
        mesh = _grid(40, 40, 0.5, 3.0, 0.5, 3.0)
        line = trace_streamline(mesh, _stagnation(mesh, SOIL), (2.5, 1.0))
        assert max(abs(x * y - 2.5) / 2.5 for x, y in line) < 3e-3
        (x_up, y_up), (x_down, y_down) = line[0], line[-1]
        assert abs(x_up - 3.0) < 1e-9 and abs(y_up - 2.5 / 3.0) < 1e-2
        assert abs(y_down - 3.0) < 1e-9 and abs(x_down - 2.5 / 3.0) < 1e-2


class TestTheExitIsADistance:

    def test_the_edge_it_came_in_by_is_not_its_exit(self):
        """A ray of 3e-6 m/s that starts a rounding short of the edge it
        came in by leaves by the far edge, x = 1; the old test, t > eps
        with t a time, took the near one, a rounding ahead at t ~ 4e-11."""
        tri = ((0.0, 0.0), (1.0, -1.0), (1.0, 1.0))
        # edge 2, from (1, 1) to (0, 0), is y = x: the point is a rounding
        # above it, outside, and the ray along +x crosses it at once
        point = (0.5, 0.5 + 1e-16)
        hit = _exit(tri, point, (SOIL, 0.0), None, 1e-12)
        assert hit is not None
        t, k, _s = hit
        assert k == 1, k               # x = 1, not edge 2
        x_out = point[0] + t * SOIL
        assert abs(x_out - 1.0) < 1e-12, x_out

    def test_a_stagnant_element_has_no_exit(self):
        tri = ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0))
        assert _exit(tri, (0.2, 0.2), (0.0, 0.0), None, 1e-12) is None
