# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.42 — the DXF reader reads ELLIPSE when asked (``ellipses=True``),
gives splines and ellipses as the
arcs that follow them (``curves_as_arcs=True``), and says by layer what it
left out. Asked by OGR FEM2D.

Every reference is outside the code: the ellipse's own equation, its area
(pi a b), and the rational quadratic B-spline that IS a circle (Piegl and
Tiller 1997, *The NURBS Book*, section 7.5), whose arcs must have the
circle's centre.
"""
from __future__ import annotations

import math

import pytest

try:
    import ezdxf
except ImportError:  # pragma: no cover
    ezdxf = None


def _requires_ezdxf(cls):
    if ezdxf is None:  # pragma: no cover
        return pytest.mark.skip(reason="ezdxf not installed")(cls)
    return cls


def _doc():
    doc = ezdxf.new("R2010")
    return doc, doc.modelspace()


def _read(doc, tmp_path, name="d.dxf", **kw):
    from ogr_core.dxf.reader import read_dxf
    path = tmp_path / name
    doc.saveas(str(path))
    return read_dxf(path, **kw)


def _only(cat):
    polys = [p for lay in cat.layers for p in lay.polylines]
    assert len(polys) == 1, polys
    return polys[0]


def _area(pts):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:])) / 2.0


def _area_with_arcs(p):
    """The shoelace area plus the segment each arc adds to its chord."""
    total = _area(p.points)
    for k, c in p.arcs.items():
        a, b = p.points[k], p.points[k + 1]
        ua, ub = (a[0] - c[0], a[1] - c[1]), (b[0] - c[0], b[1] - c[1])
        s = math.atan2(ua[0] * ub[1] - ua[1] * ub[0],
                       ua[0] * ub[0] + ua[1] * ub[1])
        total += math.dist(a, c) ** 2 * (s - math.sin(s)) / 2.0
    return total


def _mid(p, k):
    """The middle of the arc piece ``k``."""
    a, b, c = p.points[k], p.points[k + 1], p.arcs[k]
    mx, my = (a[0] + b[0]) / 2 - c[0], (a[1] + b[1]) / 2 - c[1]
    r, d = math.dist(a, c), math.hypot(mx, my)
    return c[0] + mx * r / d, c[1] + my * r / d


A, B, TILT = 5.0, 2.0, 0.5


def _ellipse(msp, layer="0", **kw):
    msp.add_ellipse((3, 1), major_axis=(A * math.cos(TILT),
                                        A * math.sin(TILT)),
                    ratio=B / A, dxfattribs={"layer": layer}, **kw)


def _off(p, mirrored=False):
    """How far a point is from the ellipse of :func:`_ellipse`: its
    equation, (u/A)^2 + (v/B)^2 - 1."""
    dx, dy = p[0] - 3, p[1] - 1
    u = dx * math.cos(TILT) + dy * math.sin(TILT)
    v = -dx * math.sin(TILT) + dy * math.cos(TILT)
    return (u / A) ** 2 + (v / B) ** 2 - 1.0


@_requires_ezdxf
class TestEllipse:
    def test_a_whole_one_is_a_closed_line_on_the_ellipse(self, tmp_path):
        doc, msp = _doc()
        _ellipse(msp)
        cat = _read(doc, tmp_path, ellipses=True, segments_per_circle=128)
        p = _only(cat)
        assert cat.skipped == {}
        assert p.closed and p.points[0] == p.points[-1] and p.n == 129
        assert p.source == "ELLIPSE" and p.arcs == {}
        assert max(abs(_off(q)) for q in p.points) < 1e-12
        # the inscribed polygon at equal steps of the parameter:
        # (n/2) sin(2 pi/n) a b
        exact = 64 * math.sin(2 * math.pi / 128) * A * B
        assert abs(_area(p.points) - exact) < 1e-11

    def test_the_density_is_the_circles(self, tmp_path):
        doc, msp = _doc()
        _ellipse(msp)
        assert _only(_read(doc, tmp_path, ellipses=True,
                           segments_per_circle=32)).n == 33

    def test_a_piece_goes_from_its_start_to_its_end(self, tmp_path):
        doc, msp = _doc()
        _ellipse(msp, start_param=0.0, end_param=math.pi / 2)
        p = _only(_read(doc, tmp_path, ellipses=True))
        c, s = math.cos(TILT), math.sin(TILT)
        assert not p.closed and p.n == 17
        assert math.dist(p.points[0], (3 + A * c, 1 + A * s)) < 1e-12
        assert math.dist(p.points[-1], (3 - B * s, 1 + B * c)) < 1e-12

    def test_a_piece_across_the_zero_of_the_parameter(self, tmp_path):
        doc, msp = _doc()
        msp.add_ellipse((0, 0), major_axis=(A, 0), ratio=B / A,
                        start_param=1.5 * math.pi, end_param=0.5 * math.pi)
        p = _only(_read(doc, tmp_path, ellipses=True))
        assert math.dist(p.points[0], (0, -B)) < 1e-12
        assert math.dist(p.points[-1], (0, B)) < 1e-12
        assert min(q[0] for q in p.points) > -1e-12

    def test_mirrored_it_runs_clockwise(self, tmp_path):
        """Extrusion (0, 0, -1): centre and axes stay the drawing's, and the
        parameter turns the other way."""
        doc, msp = _doc()
        msp.add_ellipse((0, 0), major_axis=(A, 0), ratio=B / A,
                        start_param=0.0, end_param=math.pi / 2,
                        dxfattribs={"extrusion": (0, 0, -1)})
        p = _only(_read(doc, tmp_path, ellipses=True))
        assert math.dist(p.points[0], (A, 0)) < 1e-12
        assert math.dist(p.points[-1], (0, -B)) < 1e-12

    def test_it_is_read_when_it_is_asked_for(self, tmp_path):
        """By default it is counted among the skipped, as it was: a program
        that says what was left out would otherwise get it flattened without
        a word."""
        doc, msp = _doc()
        _ellipse(msp)
        cat = _read(doc, tmp_path)
        assert cat.layers == [] and cat.skipped == {"ELLIPSE": 1}
        assert _read(doc, tmp_path, keep_arcs=True).skipped == {"ELLIPSE": 1}
        for kw in ({"ellipses": True},
                   {"keep_arcs": True, "curves_as_arcs": True}):
            cat = _read(doc, tmp_path, **kw)
            assert _only(cat).source == "ELLIPSE" and cat.skipped == {}

    def test_out_of_the_plane_it_is_left_out_and_said(self, tmp_path):
        doc, msp = _doc()
        msp.add_ellipse((0, 0, 0), major_axis=(A, 0, 0), ratio=B / A,
                        dxfattribs={"extrusion": (0, 1, 1), "layer": "TILTED"})
        cat = _read(doc, tmp_path, ellipses=True)
        assert cat.skipped == {"ELLIPSE (not in the XY plane)": 1}
        assert cat.skipped_by_layer == {
            "TILTED": {"ELLIPSE (not in the XY plane)": 1}}

    def test_the_unit(self, tmp_path):
        doc, msp = _doc()
        msp.add_ellipse((1000, 0), major_axis=(A * 1000, 0), ratio=B / A)
        p = _only(_read(doc, tmp_path, ellipses=True, unit="mm"))
        x0, y0, x1, y1 = p.bbox()
        assert abs(x1 - x0 - 2 * A) < 1e-12 and abs(y1 - y0 - 2 * B) < 1e-12


@_requires_ezdxf
class TestCurvesAsArcs:
    def _kept(self, doc, tmp_path, **kw):
        return _only(_read(doc, tmp_path, keep_arcs=True, curves_as_arcs=True,
                           **kw))

    def test_the_pieces_of_an_ellipse_follow_it(self, tmp_path):
        doc, msp = _doc()
        _ellipse(msp)
        p = self._kept(doc, tmp_path)
        assert p.closed and p.points[0] == p.points[-1]
        assert sorted(p.arcs) == list(range(p.n - 1))
        assert max(abs(_off(q)) for q in p.points) < 1e-12
        assert max(abs(_off(_mid(p, k))) for k in p.arcs) < 1e-2
        # its area against pi a b: closer than the 64 chords, with fewer
        # pieces than them
        flat = _only(_read(doc, tmp_path, "b.dxf", ellipses=True))
        exact = math.pi * A * B
        assert p.n < flat.n
        assert abs(_area_with_arcs(p) - exact) < 0.02 * abs(
            _area(flat.points) - exact)

    def test_each_piece_is_a_minor_arc_of_90_at_most(self, tmp_path):
        doc, msp = _doc()
        _ellipse(msp)
        p = self._kept(doc, tmp_path, segments_per_circle=4)
        for k, c in p.arcs.items():
            a, b = p.points[k], p.points[k + 1]
            r = math.dist(a, c)
            assert abs(math.dist(b, c) - r) < 1e-9 * r
            assert math.dist(a, b) <= math.sqrt(2) * r * (1 + 1e-9)

    def test_a_denser_reading_follows_closer(self, tmp_path):
        """Rule 7: the density still moves the output."""
        doc, msp = _doc()
        _ellipse(msp)
        errors = []
        for n in (8, 64, 512):
            p = self._kept(doc, tmp_path, segments_per_circle=n)
            errors.append(abs(_area_with_arcs(p) - math.pi * A * B))
        assert errors[0] > errors[1] > errors[2], errors
        assert errors[0] > 100 * errors[2], errors

    def test_a_spline_that_is_a_circle_gives_its_centre(self, tmp_path):
        """Nine control points, weights 1 and sqrt(1/2): the circle of
        radius 3 about (10, 20), exactly."""
        doc, msp = _doc()
        ring = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1),
                (1, -1), (1, 0)]
        s = msp.add_spline(degree=2)
        s.control_points = [(10 + 3 * x, 20 + 3 * y, 0) for x, y in ring]
        s.weights = [1 if k % 2 == 0 else math.sqrt(0.5) for k in range(9)]
        s.knots = [0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 4]
        p = self._kept(doc, tmp_path)
        assert p.n == 5 and sorted(p.arcs) == [0, 1, 2, 3]
        for c in p.arcs.values():
            assert math.dist(c, (10, 20)) < 1e-9, c
        assert abs(_area_with_arcs(p) - 9 * math.pi) < 1e-8

    def test_a_straight_spline_is_straight_and_a_corner_is_kept(
            self, tmp_path):
        """Degree 1: a polyline, with its corner on a knot."""
        doc, msp = _doc()
        s = msp.add_spline(degree=1)
        s.control_points = [(0, 0, 0), (4, 0, 0), (4, 3, 0)]
        s.knots = [0, 0, 1, 2, 2]
        p = self._kept(doc, tmp_path)
        assert p.points == [(0, 0), (4, 0), (4, 3)] and p.arcs == {}

    def test_an_s_shaped_spline(self, tmp_path):
        """An inflection: the arcs change side, and every end is on the
        cubic y = x^3 the control points give (a Bezier's from its polar
        form)."""
        doc, msp = _doc()
        s = msp.add_spline(degree=3)
        s.control_points = [(-1, -1, 0), (-1 / 3, 1, 0), (1 / 3, -1, 0),
                            (1, 1, 0)]
        s.knots = [0, 0, 0, 0, 1, 1, 1, 1]
        p = self._kept(doc, tmp_path)
        assert p.arcs
        assert max(abs(y - x ** 3) for x, y in p.points) < 1e-12
        assert max(abs(_mid(p, k)[1] - _mid(p, k)[0] ** 3)
                   for k in p.arcs) < 1e-3
        side = {(p.arcs[k][1] > p.points[k][1]) for k in p.arcs}
        assert side == {True, False}

    def test_it_is_an_option_of_keep_arcs(self, tmp_path):
        """Without it both come flattened, with ``keep_arcs`` or not; and
        alone it is refused, because it would do nothing."""
        doc, msp = _doc()
        _ellipse(msp)
        a = _only(_read(doc, tmp_path, "a.dxf", ellipses=True))
        b = _only(_read(doc, tmp_path, "b.dxf", ellipses=True, keep_arcs=True))
        assert a.points == b.points and b.arcs == {}
        with pytest.raises(ValueError):
            _read(doc, tmp_path, "c.dxf", curves_as_arcs=True)


@_requires_ezdxf
class TestSkippedByLayer:
    def test_each_layer_says_its_own(self, tmp_path):
        doc, msp = _doc()
        msp.add_text("a", dxfattribs={"layer": "NOTES"})
        msp.add_text("b", dxfattribs={"layer": "NOTES"})
        msp.add_text("c", dxfattribs={"layer": "EXTERNAL"})
        msp.add_point((1, 1), dxfattribs={"layer": "EXTERNAL"})
        msp.add_line((0, 0), (1, 0), dxfattribs={"layer": "EXTERNAL"})
        msp.add_line((2, 2), (2, 2), dxfattribs={"layer": "DOTS"})
        cat = _read(doc, tmp_path)
        assert cat.skipped_by_layer == {
            "NOTES": {"TEXT": 2}, "EXTERNAL": {"TEXT": 1, "POINT": 1},
            "DOTS": {"degenerate": 1}}
        # the count of the whole drawing is the sum of them, as it was
        assert cat.skipped == {"TEXT": 3, "POINT": 1, "degenerate": 1}
        # a layer with nothing read is still not one of the table's
        assert cat.by_name("NOTES") is None

    def test_nothing_skipped_nothing_said(self, tmp_path):
        doc, msp = _doc()
        msp.add_line((0, 0), (1, 0))
        assert _read(doc, tmp_path).skipped_by_layer == {}
