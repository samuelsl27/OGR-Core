# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.32 — the water table as data of a pore-pressure grid (D543 of OGR
Slip2D).

``WaterPressureGrid.water_table_as_data``: with it on, points of value 0
sampled along the highest water table (its vertices and one every width of
the model / 100, ``water_rules.water_table_zero_points``) join the grid's
own data for the fit. Only for grids of pore pressure and of pressure head,
whose value on the water table is 0; the clipping above the water table
stays. Off in a grid built without saying and in a file without the key, so
nothing computed before changes.

**The external reference** (rule 1) is the reference program's own result
file for verification problem 12 of OGR Slip2D's bank (the Lanester
embankment, Pilot et al. 1982): its ``.s01`` stores, slice by slice, the
pore pressure with which it computed the Bishop minimum, on the circle
centre (25.193, 15.283), R = 7.715. With the water table as data the grid
gives that pressure at the midpoints of the slice bases to 0.084 kPa
(0.038 kPa rms); without it, to 24 kPa (5.1 kPa rms).

**The grid is the one of the reference's model file, not the manual's
table 12.2.** The table puts points 16 and 21 at x = 26; the ``.slim`` the
results come from puts them at x = 26.5. With the table, the same
comparison gives 0.18 kPa (0.093 rms), so the table is not what the
reference computed with; a test below keeps that measurement.
"""
from __future__ import annotations

import copy
import math
import pickle


#: The water pressure grid of problem 12 as the reference's model file
#: holds it, (x, y, u kPa). Table 12.2 of the manual, except points 16 and
#: 21 (x = 26.5 here, 26 in the table).
GRID_12 = (
    (26.5, 9.0, 20.0), (31.5, 8.5, 20.0),
    (10.5, 9.3, 40.0), (16.0, 9.3, 40.0), (21.0, 9.3, 40.0),
    (26.5, 7.5, 40.0), (31.5, 6.8, 40.0),
    (10.5, 8.5, 60.0), (16.0, 8.5, 60.0), (21.0, 8.2, 60.0),
    (26.5, 6.0, 60.0), (31.5, 5.0, 60.0),
    (10.5, 7.5, 80.0), (16.0, 7.5, 80.0), (21.0, 5.6, 80.0),
    (26.5, 4.2, 80.0), (31.5, 3.0, 80.0),
    (10.5, 6.0, 100.0), (16.0, 5.0, 100.0), (21.0, 4.5, 100.0),
    (26.5, 2.5, 100.0), (31.5, 1.3, 100.0),
)
#: Points 16 and 21 as table 12.2 of the manual gives them.
TABLE_12_2_CHANGES = {15: (26.0, 4.2, 80.0), 20: (26.0, 2.5, 100.0)}

#: The water table of problem 12, y = 10 (its vertices as the model file
#: has them), and the width of the model (x from 0 to 40).
WATER_TABLE_12 = ((0.0, 10.0), (26.0, 10.0), (40.0, 10.0))
WIDTH_12 = 40.0

#: The 31 base points (x, y) of the Bishop minimum, from the ``.s01``
#: ("minimum slice info ... method=bishop simplified": xb and yb), as the
#: file writes them.
BASES_12 = """
19.5701257993396 10
19.9449972918949 9.62742801113578
20.3198687844503 9.30137535478885
20.6947402770057 9.01457858080541
21.069611769561 8.76185618601751
21.4444832621164 8.53937613515645
21.8193547546717 8.34422876594872
22.1942262472271 8.17416273077272
22.5690977397825 8.02741412210461
22.9439692323378 7.90259189120975
23.3188407248932 7.7985989014624
23.6937122174485 7.71457648786539
24.0685837100039 7.64986512952089
24.4434552025593 7.60397659999315
24.8183266951146 7.57657464140609
25.19319818767 7.56746228187583
25.5680696802253 7.57657464140609
25.9429411727807 7.60397659999315
26.3178126653361 7.64986512952089
26.6926841578914 7.71457648786538
27.0675556504468 7.79859890146239
27.4424271430021 7.90259189120974
27.8172986355575 8.0274141221046
28.1921701281129 8.1741627307727
28.5670416206682 8.3442287659487
28.9419131132236 8.53937613515643
29.3167846057789 8.76185618601749
29.6916560983343 9.01457858080538
30.0665275908897 9.30137535478882
30.441399083445 9.62742801113575
30.8162705760004 10
"""
#: The pore pressure of its 30 slices, kPa, from the ``.s01`` ("Pore
#: Pressure", the Bishop column).
U_12 = """
8.44501 25.7906 41.7169 51.5704 54.1932 54.2919 53.8131 53.1528 52.4299
51.6583 50.8043 49.822 48.671 47.3231 45.7615 43.9803 41.9891 39.8389
37.7274 35.895 34.0157 31.914 29.5404 26.8773 23.908 20.6063 16.9321
12.8269 8.20023 2.88798
"""


def _midpoints():
    pts = [tuple(float(v) for v in line.split())
           for line in BASES_12.strip().splitlines()]
    assert len(pts) == 31
    return [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            for a, b in zip(pts[:-1], pts[1:])]


def _reference_u():
    u = [float(v) for v in U_12.split()]
    assert len(u) == 30
    return u


def _line(*pts):
    from ogr_core.geometry import Polyline, Vertex
    return Polyline([Vertex(x, y) for x, y in pts])


def _surfaces(*tables, btype=None):
    from ogr_core.geometry import BoundaryType
    btype = btype or BoundaryType.WATER_TABLE
    return [(btype, _line(*t)) for t in tables]


def _grid(points=GRID_12, **kw):
    from ogr_core.hydraulic import WaterPressureGrid
    return WaterPressureGrid(points=list(points), **kw)


def _u_12(grid, zero_points):
    from ogr_core.hydraulic import GridValueType, grid_pore_pressure
    return [grid_pore_pressure(grid, x, y, 9.81, GridValueType.PORE_PRESSURE,
                               10.0, zero_points)
            for x, y in _midpoints()]


def _zeros_12():
    from ogr_core.hydraulic import water_table_zero_points
    return water_table_zero_points(_surfaces(WATER_TABLE_12), WIDTH_12)


def _errors(u):
    d = [a - b for a, b in zip(u, _reference_u())]
    return max(abs(v) for v in d), math.sqrt(sum(v * v for v in d) / len(d))


def _project_12(grid):
    """Problem 12 as a project: its external boundary (figure 12.1), its
    water table, the grid and one material left at no pore pressure, which
    the grid governs."""
    from ogr_core.geometry import Boundary, BoundaryType, Polyline, Vertex
    from ogr_core.materials import Material, MohrCoulomb, PorePressureType
    from ogr_core.project import Project
    p = Project("p012")
    ext = Polyline(vertices=[Vertex(*v) for v in (
        (0, 1), (10, 1), (26, 1), (32, 1), (40, 1), (40, 4), (40, 6),
        (40, 10), (26, 10), (20, 14), (0, 14), (0, 10), (0, 6), (0, 4))],
        closed=True)
    ext.ensure_ccw()
    p.add_boundary(Boundary(polyline=ext, btype=BoundaryType.EXTERNAL))
    p.add_boundary(Boundary(polyline=_line(*WATER_TABLE_12),
                            btype=BoundaryType.WATER_TABLE))
    p.water_pressure_grid = grid
    p.settings.groundwater.method = "grid_pore_pressure"
    m = Material(name="clay", strength=MohrCoulomb(cohesion=4.0,
                                                   friction_angle=37.0),
                 unit_weight=14.0, pore_pressure=PorePressureType.NONE)
    p.materials = [m]
    return p, m


# ======================================================================
class TestProblem12:
    """Rule 1: the reference's own pore pressure, slice by slice."""

    def test_with_the_water_table_as_data(self):
        u = _u_12(_grid(water_table_as_data=True), _zeros_12())
        worst, rms = _errors(u)
        assert worst < 0.1, (worst, rms)
        assert rms < 0.05, (worst, rms)

    def test_without_it_as_until_now(self):
        """What the grid gave before this version, measured: 23.96 kPa off
        at worst, 5.08 rms."""
        u = _u_12(_grid(), _zeros_12())
        worst, rms = _errors(u)
        assert worst > 20.0 and rms > 4.0, (worst, rms)

    def test_through_the_project(self):
        """``pore_pressure_at`` finds the water table and the width of the
        model itself, and gives what the explicit rule gives."""
        from ogr_core.geometry import Vertex
        from ogr_core.hydraulic.pore_pressure import pore_pressure_at
        p, m = _project_12(_grid(water_table_as_data=True))
        u = [pore_pressure_at(p, Vertex(x, y), m, 14.0)
             for x, y in _midpoints()]
        assert u == _u_12(_grid(water_table_as_data=True), _zeros_12())
        worst, _rms = _errors(u)
        assert worst < 0.1, worst

    def test_the_table_of_the_manual_is_not_what_the_reference_used(self):
        """Points 16 and 21 at x = 26, as table 12.2 prints them: the same
        comparison is 0.18 kPa off at worst. The grid of the tests above is
        the model file's."""
        pts = list(GRID_12)
        for i, p in TABLE_12_2_CHANGES.items():
            pts[i] = p
        worst, _rms = _errors(_u_12(_grid(pts, water_table_as_data=True),
                                    _zeros_12()))
        assert worst > 0.15, worst


class TestTheOption:

    def test_off_by_default(self):
        assert _grid().water_table_as_data is False

    def test_it_moves_the_pressure(self):
        """Rule 7: on, off, the same point."""
        from ogr_core.hydraulic import GridValueType
        zeros = _zeros_12()
        on = _grid(water_table_as_data=True)
        off = _grid()
        x, y = 22.0, 9.8              # 0.2 m below the water table
        a = on.pore_pressure_at(x, y, 9.81, GridValueType.PORE_PRESSURE,
                                zeros)
        b = off.pore_pressure_at(x, y, 9.81, GridValueType.PORE_PRESSURE,
                                 zeros)
        # hydrostatic, 1.96 kPa; measured 8.8 with it and 27.9 without
        assert a < 10.0 < 25.0 < b, (a, b)

    def test_off_it_ignores_the_points(self):
        from ogr_core.hydraulic import GridValueType
        g = _grid()
        for x, y in _midpoints():
            assert (g.pore_pressure_at(x, y, 9.81,
                                       GridValueType.PORE_PRESSURE,
                                       _zeros_12())
                    == g.pore_pressure_at(x, y, 9.81,
                                          GridValueType.PORE_PRESSURE))

    def test_a_grid_of_total_heads_does_not_take_them(self):
        """The reference does not, and the water table is not a datum of
        zero total head (Slip2D's problem 10)."""
        from ogr_core.hydraulic import GridValueType
        pts = [(x, y, 12.0 - 0.05 * x) for x, y, _u in GRID_12]
        on = _grid(pts, water_table_as_data=True)
        off = _grid(pts)
        assert not on.takes_water_table(GridValueType.TOTAL_HEAD)
        for x, y in _midpoints():
            assert (on.pore_pressure_at(x, y, 9.81, GridValueType.TOTAL_HEAD,
                                        _zeros_12())
                    == off.pore_pressure_at(x, y, 9.81,
                                            GridValueType.TOTAL_HEAD))

    def test_a_grid_of_pressure_heads_does(self):
        """Pressure head is 0 on the water table, as the pore pressure."""
        from ogr_core.hydraulic import GridValueType
        heads = [(x, y, u / 9.81) for x, y, u in GRID_12]
        g = _grid(heads, water_table_as_data=True)
        assert g.takes_water_table(GridValueType.PRESSURE_HEAD)
        h = [g.pore_pressure_at(x, y, 9.81, GridValueType.PRESSURE_HEAD,
                                _zeros_12()) for x, y in _midpoints()]
        u = _u_12(_grid(water_table_as_data=True), _zeros_12())
        for a, b in zip(h, u):
            assert math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9), (a, b)

    def test_continuous_across_the_water_table(self):
        """The physical reason: with it, u tends to 0 at the water table
        from below, as above it; without it, it jumps."""
        from ogr_core.hydraulic import GridValueType
        on = _grid(water_table_as_data=True)
        off = _grid()
        # Measured 1e-3 kPa at most, and 0.1 at x = 21, halfway between two
        # points of the water table and 0.7 m from a grid point of 40 kPa;
        # without it, 20.6 to 28.0 kPa.
        for x in (12.0, 18.0, 21.0, 23.0):
            a = on.pore_pressure_at(x, 10.0 - 1e-6, 9.81,
                                    GridValueType.PORE_PRESSURE, _zeros_12())
            b = off.pore_pressure_at(x, 10.0 - 1e-6, 9.81,
                                     GridValueType.PORE_PRESSURE)
            assert a < 0.2, (x, a)
            assert b > 20.0, (x, b)

    def test_without_a_water_table_nothing_changes(self):
        from ogr_core.geometry import BoundaryType, Vertex
        from ogr_core.hydraulic.pore_pressure import pore_pressure_at
        on, m = _project_12(_grid(water_table_as_data=True))
        off, _m = _project_12(_grid())
        for p in (on, off):
            p.boundaries = [b for b in p.boundaries
                            if b.btype is not BoundaryType.WATER_TABLE]
        for x, y in _midpoints():
            assert (pore_pressure_at(on, Vertex(x, y), m, 14.0)
                    == pore_pressure_at(off, Vertex(x, y), m, 14.0))

    def test_the_project_follows_a_water_table_moved_in_place(self):
        """The fit is kept by the water table it was made with: the canvas
        moves a vertex without telling anybody."""
        from ogr_core.geometry import BoundaryType, Vertex
        from ogr_core.hydraulic.pore_pressure import pore_pressure_at
        p, m = _project_12(_grid(water_table_as_data=True))
        x, y = 24.0, 8.0
        before = pore_pressure_at(p, Vertex(x, y), m, 14.0)
        vs = p.boundaries_of(BoundaryType.WATER_TABLE)[0].polyline.vertices
        vs[:] = [Vertex(v.x, 9.0) for v in vs]
        after = pore_pressure_at(p, Vertex(x, y), m, 14.0)
        assert after < before - 1.0, (before, after)
        fresh, _m = _project_12(_grid(water_table_as_data=True))
        vs = fresh.boundaries_of(BoundaryType.WATER_TABLE)[0].polyline.vertices
        vs[:] = [Vertex(v.x, 9.0) for v in vs]
        assert after == pore_pressure_at(fresh, Vertex(x, y), m, 14.0)


class TestTheSampling:

    def test_one_point_every_width_over_100(self):
        zeros = _zeros_12()
        # 26 / 0.4 = 65 parts and 14 / 0.4 = 35, plus the last vertex
        assert len(zeros) == 101
        xs = sorted(x for x, _y in zeros)
        steps = [b - a for a, b in zip(xs[:-1], xs[1:])]
        assert all(math.isclose(s, 0.4, rel_tol=1e-9) for s in steps)
        assert all(y == 10.0 for _x, y in zeros)
        for vx, vy in WATER_TABLE_12:
            assert (vx, vy) in zeros

    def test_a_segment_is_cut_into_equal_parts(self):
        from ogr_core.hydraulic import water_table_zero_points
        z = water_table_zero_points(_surfaces(((0.0, 0.0), (1.0, 0.0))),
                                    30.0)            # step 0.3: 4 parts
        assert [x for x, _y in z] == [0.0, 0.25, 0.5, 0.75, 1.0]

    def test_only_the_highest_water_table(self):
        """The one that clips: a lower one is not where u = 0."""
        from ogr_core.hydraulic import water_table_zero_points
        z = water_table_zero_points(
            _surfaces(((0.0, 10.0), (20.0, 10.0)),
                      ((10.0, 5.0), (30.0, 5.0))), 100.0)
        assert all(y == 10.0 for x, y in z if x <= 20.0)
        assert all(y == 5.0 for x, y in z if x > 20.0)
        assert not any(y == 5.0 and x < 20.0 for x, y in z)

    def test_a_shared_point_once(self):
        from ogr_core.hydraulic import water_table_zero_points
        z = water_table_zero_points(
            _surfaces(((0.0, 10.0), (10.0, 10.0)),
                      ((10.0, 10.0), (20.0, 10.0))), 100.0)
        assert len(z) == len(set(z)) == 21

    def test_piezometric_lines_are_not_water_tables(self):
        from ogr_core.geometry import BoundaryType
        from ogr_core.hydraulic import water_table_zero_points
        assert water_table_zero_points(
            _surfaces(WATER_TABLE_12, btype=BoundaryType.PIEZOMETRIC),
            WIDTH_12) == ()

    def test_no_width_no_points(self):
        from ogr_core.hydraulic import water_table_zero_points
        for width in (0.0, -1.0, float("nan"), float("inf"), None, "x"):
            assert water_table_zero_points(_surfaces(WATER_TABLE_12),
                                           width) == (), width

    def test_the_width_of_the_project(self):
        """The x extent of the external boundary: 40 m in problem 12."""
        from ogr_core.hydraulic import grid_zero_points_at
        p, _m = _project_12(_grid())
        assert grid_zero_points_at(p) == _zeros_12()


class TestTheFit:

    def test_a_grid_point_on_the_water_table_keeps_its_value(self):
        from ogr_core.hydraulic import GridValueType
        pts = list(GRID_12) + [(16.0, 10.0, 7.0)]
        g = _grid(pts, water_table_as_data=True, allow_suction=True)
        v = g.value_at(16.0, 10.0, _zeros_12())
        assert math.isclose(v, 7.0, abs_tol=1e-6), v
        assert g.pore_pressure_at(16.0, 10.0, 9.81,
                                  GridValueType.PORE_PRESSURE,
                                  _zeros_12()) > 6.9
        # and the spline is still the spline: the point of the water table
        # at (16, 10) is left out, so the system is not singular and does
        # not fall to IDW
        from ogr_core.interpolation import tps_fit, tps_value
        zeros = [(x, y, 0.0) for x, y in _zeros_12() if (x, y) != (16.0, 10.0)]
        assert len(zeros) == len(_zeros_12()) - 1
        fit = tps_fit(pts + zeros)
        for x, y in _midpoints():
            assert g.value_at(x, y, _zeros_12()) == tps_value(fit, x, y)

    def test_the_limit_counts_the_grid_s_own_points(self):
        """300 points of its own and the water table's 101: still the
        spline, whose answer is exact at a data point. 301 of its own: IDW,
        with the water table too."""
        from ogr_core.hydraulic.water_pressure_grid import TPS_MAX_POINTS
        from ogr_core.interpolation import idw_value, tps_fit, tps_value
        own = [(1.0 + 38.0 * (i % 20) / 19, 1.0 + 8.0 * (i // 20) / 15,
                50.0 - 4.0 * (i // 20) + 0.1 * (i % 7))
               for i in range(TPS_MAX_POINTS)]
        zeros = _zeros_12()
        g = _grid(own, water_table_as_data=True)
        data = own + [(x, y, 0.0) for x, y in zeros]
        fit = tps_fit(data)
        assert fit is not None
        assert g.value_at(17.3, 7.7, zeros) == tps_value(fit, 17.3, 7.7)
        more = own + [(20.5, 9.5, 3.0)]
        g = _grid(more, water_table_as_data=True)
        data = more + [(x, y, 0.0) for x, y in zeros]
        assert g.value_at(17.3, 9.9, zeros) == idw_value(
            data, 17.3, 9.9, neighbours=8)

    def test_an_idw_grid_takes_them_too(self):
        from ogr_core.hydraulic import GridValueType
        on = _grid(interpolation="idw", water_table_as_data=True)
        off = _grid(interpolation="idw")
        a = on.pore_pressure_at(22.0, 9.8, 9.81, GridValueType.PORE_PRESSURE,
                                _zeros_12())
        b = off.pore_pressure_at(22.0, 9.8, 9.81,
                                 GridValueType.PORE_PRESSURE, _zeros_12())
        assert a < 0.5 * b, (a, b)

    def test_the_fit_without_the_water_table_is_the_old_one(self):
        """Off, or with no points: the cache and the path of before."""
        g = _grid()
        before = [g.value_at(x, y) for x, y in _midpoints()]
        g2 = _grid(water_table_as_data=True)
        g2.value_at(20.0, 8.0, _zeros_12())          # a fit with zeros
        assert [g2.value_at(x, y) for x, y in _midpoints()] == before
        assert g2._tps_weights is not None

    def test_it_travels(self):
        """A search shares the project out to other processes by pickle."""
        g = _grid(water_table_as_data=True)
        u = _u_12(g, _zeros_12())
        for other in (pickle.loads(pickle.dumps(g)), copy.deepcopy(g)):
            assert other.water_table_as_data is True
            assert _u_12(other, _zeros_12()) == u
        assert g == _grid(water_table_as_data=True)


class TestTheFile:

    def test_written_only_when_on(self):
        assert "water_table_as_data" not in _grid().to_dict()
        assert _grid(water_table_as_data=True).to_dict()[
            "water_table_as_data"] is True

    def test_a_file_without_the_key_reads_it_off(self):
        from ogr_core.hydraulic import WaterPressureGrid
        d = _grid().to_dict()
        assert WaterPressureGrid.from_dict(d).water_table_as_data is False

    def test_round_trip(self):
        from ogr_core.hydraulic import WaterPressureGrid
        g = WaterPressureGrid.from_dict(
            _grid(water_table_as_data=True).to_dict())
        assert g.water_table_as_data is True
        assert g == _grid(water_table_as_data=True)

    def test_through_the_project_file(self):
        from ogr_core.project import Project
        p, _m = _project_12(_grid(water_table_as_data=True))
        back = Project.from_dict(p.to_dict())
        assert back.water_pressure_grid.water_table_as_data is True
        p, _m = _project_12(_grid())
        d = p.to_dict()
        assert "water_table_as_data" not in d["water_pressure_grid"]
        back = Project.from_dict(d)
        assert back.water_pressure_grid.water_table_as_data is False
