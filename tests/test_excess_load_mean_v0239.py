# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.39 — the excess pore pressure of a distributed load over a slice (D538
of OGR Slip2D): ``interval=(x_left, x_right)``.

Invariants:

* with it, each load that creates excess adds the mean of its vertical
  pressure over the interval, ``∫ q dx / b``, with its own design factor;
* so, with B̄ = 1, what the slices take adds up to the load, however they
  are cut (Skempton 1954: an undrained load leaves σ'v where it was);
* without it, the pressure at the point, as before.

The references are integrals done by hand: a triangular load from 0 at
x = 10 to 100 kPa at x = 20 is q = 10 (x − 10), and ``∫ q dx`` over [a, b]
is 5 ((b − 10)² − (a − 10)²).
"""
from __future__ import annotations


def _load(x1, q1, x2, q2, creates=True, **kw):
    from ogr_core.geometry import Vertex
    from ogr_core.loads import DistributedLoad
    from ogr_core.loads.loads import LoadDistribution, LoadOrientation
    kw.setdefault("orientation", LoadOrientation.VERTICAL)
    return DistributedLoad(
        start=Vertex(x1, 10.0), end=Vertex(x2, 10.0), magnitude_1=q1,
        magnitude_2=q2, distribution=LoadDistribution.TRAPEZOIDAL,
        creates_excess_pore_pressure=creates, **kw)


def _project(*loads):
    from ogr_core.project import Project
    p = Project("Loads")
    p.distributed_loads.extend(loads)
    p.settings.groundwater.excess_pore_pressure = True
    return p


def _mean(p, a, b, **kw):
    from ogr_core.hydraulic.excess_pore_pressure import load_delta_sigma_v
    return load_delta_sigma_v(p, 0.5 * (a + b), interval=(a, b), **kw)


def _close(got, want):
    assert abs(got - want) <= 1e-12 * max(abs(want), 1.0), (got, want)


class TestTheMean:
    def test_a_triangular_load_that_ends_inside(self):
        p = _project(_load(10.0, 0.0, 20.0, 100.0))
        _close(_mean(p, 18.0, 22.0), 5 * (10 ** 2 - 8 ** 2) / 4)     # 45
        _close(_mean(p, 7.0, 12.0), 5 * 2 ** 2 / 5)                  # 4
        _close(_mean(p, 0.0, 40.0), 500.0 / 40)       # all of it inside
        _close(_mean(p, 12.0, 16.0), 40.0)            # no end inside
        assert _mean(p, 20.0, 24.0) == 0.0            # it only touches it

    def test_the_way_the_load_is_drawn_does_not_matter(self):
        p = _project(_load(20.0, 100.0, 10.0, 0.0))
        _close(_mean(p, 18.0, 22.0), 45.0)

    def test_only_the_vertical_part_and_downward_positive(self):
        from ogr_core.loads.loads import LoadOrientation
        flat = _project(_load(10.0, 0.0, 20.0, 100.0,
                              orientation=LoadOrientation.HORIZONTAL))
        assert _mean(flat, 18.0, 22.0) == 0.0
        up = _project(_load(10.0, 0.0, 20.0, -100.0))
        _close(_mean(up, 18.0, 22.0), -45.0)

    def test_each_load_with_its_factor_and_only_those_that_load(self):
        a, b = _load(10.0, 0.0, 20.0, 100.0), _load(19.0, 60.0, 30.0, 60.0)
        silent = _load(0.0, 900.0, 40.0, 900.0, creates=False)
        p = _project(a, b, silent)
        _close(_mean(p, 18.0, 22.0), 45.0 + 60.0 * 3 / 4)
        _close(_mean(p, 18.0, 22.0, load_factors={a.id: 1.5, b.id: 0.9}),
               1.5 * 45.0 + 0.9 * 45.0)

    def test_a_load_on_a_vertical_face_covers_no_width(self):
        from ogr_core.geometry import Vertex
        face = _load(15.0, 50.0, 15.0, 50.0)
        face.end = Vertex(15.0, 20.0)
        assert _mean(_project(face), 14.0, 16.0) == 0.0


class TestWithBBarOne:
    def test_the_slices_take_the_whole_load_however_they_are_cut(self):
        from types import SimpleNamespace
        from ogr_core.hydraulic.excess_pore_pressure import excess_at
        p = _project(_load(10.0, 0.0, 20.0, 100.0))
        clay = SimpleNamespace(b_bar=1.0)
        read_at_the_centre = []
        for n in (1, 3, 7, 40):
            cuts = [5.0 + 18.3 * i / n for i in range(n + 1)]
            total = centre = 0.0
            for a, b in zip(cuts, cuts[1:]):
                x = 0.5 * (a + b)
                total += (b - a) * excess_at(p, clay, x, 5.0, 5.0,
                                             interval=(a, b))
                centre += (b - a) * excess_at(p, clay, x, 5.0, 5.0)
            _close(total, 500.0)
            read_at_the_centre.append(abs(centre - 500.0))
        # what it was: the load of the slices depended on their number
        assert max(read_at_the_centre) > 50.0

    def test_b_bar_scales_it(self):
        from types import SimpleNamespace
        from ogr_core.hydraulic.excess_pore_pressure import excess_at
        p = _project(_load(10.0, 0.0, 20.0, 100.0))
        _close(excess_at(p, SimpleNamespace(b_bar=0.4), 20.0, 5.0, 5.0,
                         interval=(18.0, 22.0)), 0.4 * 45.0)


class TestWithoutTheInterval:
    def test_it_is_the_pressure_at_the_point(self):
        from ogr_core.hydraulic.excess_pore_pressure import load_delta_sigma_v
        p = _project(_load(10.0, 0.0, 20.0, 100.0))
        for x, want in ((9.9, 0.0), (10.0, 0.0), (15.0, 50.0),
                        (20.0, 100.0), (20.1, 0.0)):
            assert load_delta_sigma_v(p, x) == want
            assert load_delta_sigma_v(p, x, interval=None) == want
            # an interval with no width is a point
            assert load_delta_sigma_v(p, x, interval=(x, x)) == want

    def test_line_loads_do_not_read_it(self):
        from ogr_core.geometry import Vertex
        from ogr_core.hydraulic.excess_pore_pressure import load_delta_sigma_v
        from ogr_core.loads import LineLoad
        p = _project()
        p.line_loads.append(LineLoad(point=Vertex(5.0, 10.0), magnitude=80.0,
                                     creates_excess_pore_pressure=True))
        got = load_delta_sigma_v(p, 5.0, 4.0)
        _close(got, 20.0)
        assert load_delta_sigma_v(p, 5.0, 4.0, interval=(3.0, 7.0)) == got
