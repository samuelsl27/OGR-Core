# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.23 — the rules of the water on explicit data, without a project
(``ogr_core.hydraulic.water_rules``; asked for by OGR FEM2D, its spec 010,
D2).

Against closed forms (rule 1):

* a horizontal water table: u = γw·h, hydrostatic;
* seepage parallel to a slope of β: u = γw·hw·cos²β, with hw the vertical
  distance to the phreatic surface (Duncan, Wright & Brandon 2014, eq.
  7.15), which is what the automatic Hu gives;
* Ru: u = ru·γ·z (Bishop & Morgenstern 1960), plus γw·d of ponded water;
* a grid of total head on a plane H = a + b·x + c·y: the thin-plate spline
  reproduces a plane, so u = γw·(H − y) at any point inside it.

The rules themselves: the grid governs every model but the constant and Ru,
a water table clips it from above and a piezometric line does not; suction
is cut, Hu is clamped to [0, 1]; a surface that does not cover x answers
None, and ``pore_pressure_at`` keeps answering 0 there. Only water tables
pond, the highest wins; a band weighs saturated below the water table by its
midpoint, if its material asks for it.

That ``pore_pressure_at`` and the explicit rules agree bit for bit on a
project with every model. (That they give the numbers of v0.2.22 was
checked once, out of the suite: two million answers of ``pore_pressure_at``,
the ponding, the water table and the column weight over 193 configurations,
identical before and after. The suites of the programs are the standing
check.)

Every argument moves the number (rule 7). The module imports no project,
read in its source and at run time.

Author: Samuel Sáez López (UPCT)
"""
from __future__ import annotations

import ast
import math
import subprocess
import sys
from pathlib import Path

import pytest

GW = 9.81


def _line(*pts):
    from ogr_core.geometry import Polyline, Vertex
    return Polyline(vertices=[Vertex(x, y) for x, y in pts], closed=False)


def _u(method, x, y, **kw):
    from ogr_core.hydraulic.water_rules import pore_pressure_for
    return pore_pressure_for(method, x, y, **kw)


def _P():
    from ogr_core.materials import PorePressureType
    return PorePressureType


def _close(a, b, tol=1e-12):
    assert abs(a - b) <= tol * max(1.0, abs(b)), (a, b)


# ======================================================================
class TestClosedForms:
    def test_hydrostatic(self):
        wt = _line((-10, 10.0), (50, 10.0))
        for y in (9.0, 4.0, -3.5):
            _close(_u(_P().WATER_TABLE, 7.0, y, surface=wt, gamma_w=GW),
                   GW * (10.0 - y))

    def test_parallel_seepage_cos2_beta(self):
        """Phreatic surface along a slope of β; at hw vertically below it,
        u = γw·hw·cos²β (Duncan, Wright & Brandon 2014, eq. 7.15)."""
        for beta_deg in (10.0, 26.565, 30.0, 45.0):
            b = math.radians(beta_deg)
            surf = _line((0.0, 0.0), (100.0, -100.0 * math.tan(b)))
            x, hw = 40.0, 5.0
            y = -x * math.tan(b) - hw
            _close(_u(_P().WATER_TABLE, x, y, surface=surf, gamma_w=GW,
                      auto_hu=True),
                   GW * hw * math.cos(b) ** 2, 1e-12)

    def test_auto_hu_is_cos2(self):
        from ogr_core.hydraulic import auto_hu
        surf = _line((0, 10), (10, 10), (20, 0), (20, -5), (30, -5))
        _close(auto_hu(surf, 5.0), 1.0)
        _close(auto_hu(surf, 15.0), 0.5)         # 45°
        assert auto_hu(_line((0, 0)), 3.0) == 1.0
        assert auto_hu(surf, 99.0) == 1.0        # does not span x

    def test_ru(self):
        """u = ru·γ·z (Bishop & Morgenstern 1960); the ponded water adds
        γw·d to the vertical pressure."""
        g, z, ru, d = 19.0, 7.5, 0.3, 2.0
        _close(_u(_P().RU_COEFFICIENT, 0, 0, ru=ru, sigma_v=g * z),
               ru * g * z)
        _close(_u(_P().RU_COEFFICIENT, 0, 0, ru=ru, sigma_v=g * z,
                  ponded_depth=d, gamma_w=GW), ru * (g * z + GW * d))

    def test_grid_on_a_plane_of_total_head(self):
        from ogr_core.hydraulic import GridValueType, WaterPressureGrid

        def head(x, y):
            return 12.0 - 0.05 * x + 0.02 * y

        grid = WaterPressureGrid(points=[(x, y, head(x, y))
                                         for x in (0, 20, 40, 60)
                                         for y in (0, 10, 20)])
        for x, y in ((10.0, 3.0), (33.0, 7.5), (51.0, 1.0)):
            _close(_u(_P().NONE, x, y, gamma_w=GW, grid=grid,
                      grid_value_type=GridValueType.TOTAL_HEAD),
                   GW * (head(x, y) - y), 1e-9)


# ======================================================================
class TestRules:
    def test_suction_is_cut(self):
        wt = _line((0, 5), (10, 5))
        assert _u(_P().WATER_TABLE, 5, 6, surface=wt) == 0.0
        assert _u(_P().WATER_TABLE, 5, 5, surface=wt) == 0.0
        assert _u(_P().CONSTANT, 5, 6, constant_u=-3.0) == 0.0

    def test_hu_is_clamped(self):
        wt = _line((0, 5), (10, 5))
        _close(_u(_P().WATER_TABLE, 5, 1, surface=wt, own_hu=1.5,
                  gamma_w=GW), GW * 4)
        assert _u(_P().WATER_TABLE, 5, 1, surface=wt, own_hu=-0.2) == 0.0

    def test_hu_precedence(self):
        from ogr_core.hydraulic import choose_hu
        s = _line((0, 0), (10, 10))               # 45°: auto = 0.5
        _close(choose_hu(s, 5, own_hu=0.7, auto=True, default_hu=0.9), 0.5)
        _close(choose_hu(s, 5, own_hu=0.7, project_auto=True), 0.5)
        _close(choose_hu(s, 5, own_hu=0.7, default_hu=0.9), 0.7)
        _close(choose_hu(s, 5, default_hu=0.9), 0.9)

    def test_surface_not_covering_x_is_none(self):
        wt = _line((0, 5), (10, 5))
        assert _u(_P().WATER_TABLE, 11, 1, surface=wt) is None
        assert _u(_P().PIEZO_LINE, -1, 1, surface=wt) is None
        # no surface at all: a model set and nothing drawn, u = 0
        assert _u(_P().WATER_TABLE, 11, 1) == 0.0

    def test_pore_pressure_at_still_answers_zero_there(self):
        p, mats, _ = _project()
        from ogr_core.geometry import Vertex
        from ogr_core.hydraulic.pore_pressure import pore_pressure_at
        from ogr_core.hydraulic.water_surfaces import water_surface_defined_at
        m = mats["wt"]
        assert not water_surface_defined_at(p, m, 58.0)
        assert pore_pressure_at(p, Vertex(58.0, 1.0), m, 10.0) == 0.0

    def test_grid_precedence(self):
        from ogr_core.hydraulic import (GridValueType, WaterPressureGrid,
                                        grid_governs)
        P = _P()
        g = WaterPressureGrid(points=[(0, 0, 1), (1, 0, 1), (0, 1, 1)])
        vt = GridValueType.PORE_PRESSURE
        for m in (P.NONE, P.WATER_TABLE, P.PIEZO_LINE, P.FEM_SEEPAGE):
            assert grid_governs(vt, g, True, m)
            assert not grid_governs(vt, g, False, m)
            assert not grid_governs(None, g, True, m)
            assert not grid_governs(vt, None, True, m)
        for m in (P.CONSTANT, P.RU_COEFFICIENT):
            assert not grid_governs(vt, g, True, m)

    def test_water_table_clips_the_grid(self):
        from ogr_core.hydraulic import (GridValueType, WaterPressureGrid,
                                        grid_pore_pressure)
        g = WaterPressureGrid(points=[(x, y, 50.0) for x in (0, 10)
                                      for y in (0, 10)])
        pu = GridValueType.PORE_PRESSURE
        _close(grid_pore_pressure(g, 5, 6, GW, pu, None), 50.0, 1e-9)
        _close(grid_pore_pressure(g, 5, 6, GW, pu, 6.0), 50.0, 1e-9)
        assert grid_pore_pressure(g, 5, 6, GW, pu, 5.9) == 0.0

    def test_fem_seepage_is_refused(self):
        with pytest.raises(ValueError):
            _u(_P().FEM_SEEPAGE, 0, 0)

    def test_levels(self):
        from ogr_core.geometry import BoundaryType as B
        from ogr_core.hydraulic import (ponded_depth, ponded_water_level,
                                        water_table_level)
        surfaces = [(B.WATER_TABLE, _line((0, 8), (20, 8))),
                    (B.WATER_TABLE, _line((0, 6), (10, 12))),
                    (B.PIEZOMETRIC, _line((0, 30), (20, 30))),
                    (B.DRAWDOWN, _line((0, 40), (20, 40)))]
        for f in (water_table_level, ponded_water_level):
            assert f(surfaces, 1.0) == 8.0       # the highest WT, not the
            _close(f(surfaces, 9.0), 11.4)       # piezometric or drawdown
            assert f(surfaces, 15.0) == 8.0
            assert f(surfaces, 25.0) is None
            assert f(surfaces[2:], 5.0) is None
        assert ponded_depth(None, 3.0) == 0.0
        assert ponded_depth(2.0, 3.0) == 0.0
        assert ponded_depth(5.5, 3.0) == 2.5

    def test_band_unit_weight(self):
        from ogr_core.hydraulic import band_below_water, band_unit_weight
        assert band_below_water(5.0, 0.0, 9.0)       # midpoint 4.5
        assert not band_below_water(4.5, 0.0, 9.0)
        assert not band_below_water(None, 0.0, 9.0)
        assert band_unit_weight(18.0, 21.0, True, 0.0, 9.0, 5.0) == 21.0
        assert band_unit_weight(18.0, 21.0, True, 0.0, 9.0, 4.0) == 18.0
        assert band_unit_weight(18.0, 21.0, False, 0.0, 9.0, 5.0) == 18.0
        assert band_unit_weight(18.0, 21.0, True, 0.0, 9.0, None) == 18.0


# ======================================================================
class TestEveryArgumentMovesTheNumber:
    """Rule 7: change one argument from a base call, the number moves."""

    def _moves(self, method, base, **change):
        a = _u(method, 5.0, 2.0, **base)
        b = _u(method, 5.0, 2.0, **dict(base, **change))
        assert a != b, (method, change, a, b)

    def test_surface_models(self):
        P = _P()
        base = dict(gamma_w=GW, surface=_line((0, 6), (10, 8)),
                    own_hu=0.8, default_hu=0.9)
        for m in (P.WATER_TABLE, P.PIEZO_LINE):
            self._moves(m, base, gamma_w=10.0)
            self._moves(m, base, surface=_line((0, 9), (10, 9)))
            self._moves(m, base, own_hu=0.6)
            self._moves(m, base, auto_hu=True)
            self._moves(m, base, project_auto_hu=True)
            self._moves(m, dict(base, own_hu=None), default_hu=0.5)

    def test_ru_and_constant(self):
        P = _P()
        base = dict(gamma_w=GW, ru=0.3, sigma_v=100.0, ponded_depth=1.0)
        self._moves(P.RU_COEFFICIENT, base, ru=0.2)
        self._moves(P.RU_COEFFICIENT, base, sigma_v=90.0)
        self._moves(P.RU_COEFFICIENT, base, ponded_depth=2.0)
        self._moves(P.RU_COEFFICIENT, base, gamma_w=10.0)
        self._moves(P.CONSTANT, dict(constant_u=5.0), constant_u=6.0)

    def test_grid(self):
        from ogr_core.hydraulic import GridValueType, WaterPressureGrid
        g = WaterPressureGrid(points=[(x, y, 10.0 + 0.1 * x)
                                      for x in (0, 10) for y in (0, 10)])
        base = dict(gamma_w=GW, grid=g,
                    grid_value_type=GridValueType.TOTAL_HEAD,
                    surface=_line((0, 4), (10, 4)), water_table_y=9.0)
        m = _P().WATER_TABLE
        self._moves(m, base, grid=None)
        self._moves(m, base, use_grid=False)
        self._moves(m, base, grid_value_type=GridValueType.PRESSURE_HEAD)
        self._moves(m, base, grid_value_type=None)
        self._moves(m, base, water_table_y=1.0)
        self._moves(m, base, gamma_w=10.0)


# ======================================================================
def _project():
    """A slope with two water tables (one ponding at the crest), a
    piezometric line, two layers, and one probe material per model."""
    from ogr_core.geometry import Boundary, BoundaryType, Polyline, Vertex
    from ogr_core.materials import Material, MohrCoulomb
    from ogr_core.project import Project
    P = _P()
    p = Project("v0223")
    ext = Polyline(vertices=[Vertex(*v) for v in (
        (0, 0), (60, 0), (60, 10), (40, 10), (20, 20), (0, 20))],
        closed=True)
    ext.ensure_ccw()
    p.add_boundary(Boundary(polyline=ext, btype=BoundaryType.EXTERNAL))
    p.add_boundary(Boundary(polyline=_line((0, 6), (60, 8)),
                            btype=BoundaryType.MATERIAL))
    wt1 = Boundary(polyline=_line((-5, 15), (30, 12), (45, 11)),
                   btype=BoundaryType.WATER_TABLE)
    wt2 = Boundary(polyline=_line((0, 22), (15, 22), (25, 14)),
                   btype=BoundaryType.WATER_TABLE)
    pz = Boundary(polyline=_line((5, 18), (55, 5)),
                  btype=BoundaryType.PIEZOMETRIC)
    for b in (wt1, wt2, pz):
        p.add_boundary(b)

    def mat(name, ppt, **kw):
        d = dict(name=name, strength=MohrCoulomb(cohesion=5.0,
                                                 friction_angle=30.0),
                 unit_weight=18.0, sat_unit_weight=21.0,
                 use_sat_unit_weight=True, pore_pressure=ppt)
        d.update(kw)
        return Material(**d)

    top = mat("top", P.WATER_TABLE, unit_weight=17.0, sat_unit_weight=20.0)
    bot = mat("bot", P.RU_COEFFICIENT, ru=0.3, unit_weight=19.0,
              sat_unit_weight=22.0)
    p.materials = [bot, top]
    assert p.assign_material_at(30, 12.0, top.id)
    assert p.assign_material_at(30, 3.0, bot.id)
    mats = {
        "none": mat("none", P.NONE),
        "wt": mat("wt", P.WATER_TABLE, water_surface_id=wt1.id),
        "wt2": mat("wt2", P.WATER_TABLE, water_surface_id=wt2.id, hu=0.6),
        "wt_auto": mat("wta", P.WATER_TABLE, auto_hu=True),
        "pz": mat("pz", P.PIEZO_LINE, water_surface_id=pz.id),
        "ru": mat("ru", P.RU_COEFFICIENT, ru=0.25),
        "const": mat("c", P.CONSTANT, constant_u=12.5),
        "top": top, "bot": bot,
    }
    return p, mats, {"wt1": wt1, "wt2": wt2, "pz": pz}


def _ground(x):
    return 20.0 if x <= 20 else (20.0 - (x - 20) * 0.5 if x <= 40 else 10.0)


class TestTheProjectFunctionsCallTheRules:
    """``pore_pressure_at`` = the explicit rules, with the data it finds."""

    def _explicit(self, p, m, x, y, g):
        from ogr_core.hydraulic import pore_pressure_for, water_table_level
        from ogr_core.hydraulic.pore_pressure import _ru_column_sigma_v
        from ogr_core.hydraulic.ponded_water import ponded_depth_at
        from ogr_core.hydraulic.water_pressure_grid import \
            value_type_for_method
        from ogr_core.hydraulic.water_surfaces import resolve_water_surface
        from ogr_core.geometry import BoundaryType, Vertex
        P = _P()
        s = p.settings.groundwater
        target = {P.WATER_TABLE: BoundaryType.WATER_TABLE,
                  P.PIEZO_LINE: BoundaryType.PIEZOMETRIC}.get(m.pore_pressure)
        surf = (resolve_water_surface(p, m.water_surface_id, target)
                if target else None)
        u = pore_pressure_for(
            m.pore_pressure, x, y, gamma_w=s.pore_fluid_unit_weight,
            grid=p.water_pressure_grid,
            grid_value_type=value_type_for_method(s.method),
            use_grid=m.use_grid,
            water_table_y=water_table_level(
                [(b.btype, b.polyline) for b in p.boundaries], x),
            surface=surf.polyline if surf else None,
            own_hu=m.hu, auto_hu=m.auto_hu, project_auto_hu=s.auto_hu,
            default_hu=s.default_hu, ru=m.ru,
            sigma_v=_ru_column_sigma_v(p, Vertex(x, y), g, m),
            ponded_depth=ponded_depth_at(p, x, g),
            constant_u=m.constant_u)
        return 0.0 if u is None else u

    def _sweep(self, p, mats):
        from ogr_core.geometry import Vertex
        from ogr_core.hydraulic.pore_pressure import pore_pressure_at
        n = 0
        for x in [i * 2.5 for i in range(-1, 27)]:
            g = _ground(x)
            for y in [-2.0 + 1.5 * j for j in range(18)]:
                for m in mats.values():
                    a = pore_pressure_at(p, Vertex(x, y), m, g)
                    b = self._explicit(p, m, x, y, g)
                    assert a == b, (m.name, x, y, a, b)
                    n += a != 0.0
        assert n > 1000, n

    def test_without_grid(self):
        p, mats, _ = _project()
        p.settings.groundwater.default_hu = 0.8
        self._sweep(p, mats)
        p.settings.groundwater.auto_hu = True
        self._sweep(p, mats)

    def test_with_grid(self):
        from ogr_core.hydraulic import WaterPressureGrid
        p, mats, _ = _project()
        p.water_pressure_grid = WaterPressureGrid(
            points=[(x, y, 14.0 - 0.1 * x + 0.05 * y)
                    for x in (0, 15, 30, 45, 60) for y in (0, 8, 16, 24)])
        for method in ("grid_total_head", "grid_pressure_head",
                       "grid_pore_pressure"):
            p.settings.groundwater.method = method
            self._sweep(p, mats)

    def test_ponding_and_water_table(self):
        from ogr_core.hydraulic import (ponded_water_level,
                                        water_table_level)
        from ogr_core.hydraulic.ponded_water import ponded_water_level_at
        from ogr_core.hydraulic.water_surfaces import water_table_y_at
        p, _, _ = _project()
        surfaces = [(b.btype, b.polyline) for b in p.boundaries]
        for x in [i * 2.5 for i in range(-3, 27)]:
            assert ponded_water_level_at(p, x) == ponded_water_level(
                surfaces, x)
            assert water_table_y_at(p, x) == water_table_level(surfaces, x)
        assert ponded_water_level_at(p, 5.0) == 22.0   # over the crest

    def test_gamma_at(self):
        p, mats, _ = _project()
        from ogr_core.hydraulic import unit_weight_for
        for m in mats.values():
            for below in (False, True):
                assert m.gamma_at(below) == unit_weight_for(
                    m.unit_weight, m.sat_unit_weight,
                    m.use_sat_unit_weight, below)

    def test_old_private_name(self):
        from ogr_core.hydraulic import auto_hu
        from ogr_core.hydraulic.pore_pressure import _auto_hu_at
        assert _auto_hu_at is auto_hu


# ======================================================================
_MODULE = (Path(__file__).resolve().parent.parent / "ogr_core" / "hydraulic"
           / "water_rules.py")


class TestNoProject:
    def test_in_the_source(self):
        tree = ast.parse(_MODULE.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                name = node.module or ""
                assert "project" not in name, name
                assert not any("project" in a.name for a in node.names)
            elif isinstance(node, ast.Import):
                assert not any("project" in a.name for a in node.names)

    def test_at_run_time(self):
        code = ("import sys, ogr_core.hydraulic.water_rules as w\n"
                "w.pore_pressure_for(w.PorePressureType.RU_COEFFICIENT,"
                " 0, 0, ru=0.3, sigma_v=10.0)\n"
                "bad = sorted(m for m in sys.modules"
                " if m.startswith('ogr_core.project'))\n"
                "print(bad)\nsys.exit(1 if bad else 0)\n")
        r = subprocess.run([sys.executable, "-c", code],
                           cwd=str(_MODULE.parents[2]),
                           capture_output=True, text=True)
        assert r.returncode == 0, (r.stdout, r.stderr)
