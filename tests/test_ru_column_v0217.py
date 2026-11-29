# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.17 — the σv of the Ru model is the weight of the soil column (OGR
Slip2D, its D249; the owner's decisions of 2026-11-29).

u = ru·σv. ``pore_pressure_at`` took σv as the unit weight of the material
at the BASE times the whole depth, so under a layer of another unit weight
it was wrong both ways: Slip2D measured, on its two-layer slope, σv from
−16 % to +23 % of the column and Bishop 3.1 % on the unsafe side with a top
layer of γ = 24. ru = u/(γ·z) with γ the total unit weight of the soil
(Bishop & Morgenstern 1960; Duncan, Wright & Brandon 2014, eqs. 7.14 and
A.12); over layers, γ·z is the sum over them.

Invariants, each against a sum written by hand (rule 1):

* two horizontal layers, the point under the top one:
  u = ru·(γ₁h₁ + γ₂h₂), to 1e-12;
* a water table cutting the top layer: γ₁ above it, γ₁sat below it, γ₂sat
  for the bottom layer — the slice's rule, saturated only under the water;
* the ponded water is still added (γw·depth) and the permanent-action
  factor still multiplies the soil term only;
* one layer and no water table: bit for bit the old γ·z;
* a Generalized Anisotropic base linked to a Ru material: u with the γ of
  the anisotropic material, the one of its region, whatever
  ``weight_material`` says;
* a column that finds no material (none in the project, or no region over
  the point): one band of the material passed in, with the same rule;
* the switch off gives back the old γ_base(sat)·depth, and it moves the
  number (rule 7).

Author: Samuel Sáez López (UPCT)
"""
from __future__ import annotations

import contextlib

RU = 0.3
X = 20.0
Y_GROUND = 20.0
Y_CONTACT = 8.0
Y_POINT = 3.0
H1 = Y_GROUND - Y_CONTACT   # 12, top layer over the point
H2 = Y_CONTACT - Y_POINT    # 5, bottom layer over the point
G1, G1SAT = 16.0, 19.0      # top layer
G2, G2SAT = 20.0, 22.0      # bottom layer, the Ru one


@contextlib.contextmanager
def _switch(value: bool):
    from ogr_core.hydraulic import pore_pressure as pp
    old = pp.RU_SIGMA_V_FROM_COLUMN
    pp.RU_SIGMA_V_FROM_COLUMN = value
    try:
        yield
    finally:
        pp.RU_SIGMA_V_FROM_COLUMN = old


def _mc():
    from ogr_core.materials import MohrCoulomb
    return MohrCoulomb(cohesion=5.0, friction_angle=30.0)


def _material(name, g, gsat, use_sat=True, ru=RU, strength=None):
    from ogr_core.materials import Material, PorePressureType
    return Material(name=name, strength=strength or _mc(), unit_weight=g,
                    sat_unit_weight=gsat, use_sat_unit_weight=use_sat,
                    pore_pressure=PorePressureType.RU_COEFFICIENT, ru=ru)


def _box(water_y=None, contact=True):
    """A 40 × 20 box, a horizontal material boundary at y = 8 and,
    optionally, a horizontal water table."""
    from ogr_core.geometry import Boundary, BoundaryType, Polyline, Vertex
    from ogr_core.project import Project
    p = Project("v0217")
    ext = Polyline(vertices=[Vertex(0, 0), Vertex(40, 0),
                             Vertex(40, Y_GROUND), Vertex(0, Y_GROUND)],
                   closed=True)
    ext.ensure_ccw()
    p.add_boundary(Boundary(polyline=ext, btype=BoundaryType.EXTERNAL))
    if contact:
        p.add_boundary(Boundary(polyline=Polyline(
            vertices=[Vertex(0, Y_CONTACT), Vertex(40, Y_CONTACT)],
            closed=False), btype=BoundaryType.MATERIAL))
    if water_y is not None:
        p.add_boundary(Boundary(polyline=Polyline(
            vertices=[Vertex(-10, water_y), Vertex(50, water_y)],
            closed=False), btype=BoundaryType.WATER_TABLE))
    return p


def _two_layers(water_y=None):
    p = _box(water_y)
    top = _material("top", G1, G1SAT)
    base = _material("base", G2, G2SAT)
    p.materials = [base, top]
    assert p.assign_material_at(X, 14.0, top.id)
    assert p.assign_material_at(X, 4.0, base.id)
    return p, base


def _u(p, m, **kw):
    from ogr_core.geometry import Vertex
    from ogr_core.hydraulic.pore_pressure import pore_pressure_at
    return pore_pressure_at(p, Vertex(X, Y_POINT), m,
                            ground_surface_y=Y_GROUND, **kw)


def _close(a, b):
    assert abs(a - b) <= 1e-12 * abs(b), (a, b)


# ======================================================================
class TestTwoLayers:
    def test_dry(self):
        p, base = _two_layers()
        _close(_u(p, base), RU * (G1 * H1 + G2 * H2))

    def test_water_table_cutting_the_top_layer(self):
        wt = 14.0
        p, base = _two_layers(water_y=wt)
        expected = RU * (G1 * (Y_GROUND - wt) + G1SAT * (wt - Y_CONTACT)
                         + G2SAT * H2)
        _close(_u(p, base), expected)

    def test_water_table_in_the_bottom_layer(self):
        wt = 6.0
        p, base = _two_layers(water_y=wt)
        expected = RU * (G1 * H1 + G2 * (Y_CONTACT - wt)
                         + G2SAT * (wt - Y_POINT))
        _close(_u(p, base), expected)

    def test_ponded_water_and_weight_factor(self):
        """Water at 23 over ground at 20: everything saturated, 3 m ponded.
        The factor multiplies the soil, not the water."""
        from ogr_core.hydraulic.ponded_water import ponded_depth_at
        wt, f = 23.0, 1.35
        p, base = _two_layers(water_y=wt)
        assert ponded_depth_at(p, X, Y_GROUND) == wt - Y_GROUND
        gw = p.settings.groundwater.pore_fluid_unit_weight
        soil = G1SAT * H1 + G2SAT * H2
        _close(_u(p, base), RU * (soil + gw * (wt - Y_GROUND)))
        _close(_u(p, base, weight_factor=f),
               RU * (f * soil + gw * (wt - Y_GROUND)))


# ======================================================================
class TestOneLayer:
    def test_no_water_table_is_the_old_value_bit_for_bit(self):
        p = _box(contact=False)
        m = _material("only", G2, G2SAT, use_sat=False)
        p.materials = [m]
        depth = Y_GROUND - Y_POINT
        assert _u(p, m) == RU * (G2 * depth)
        with _switch(False):
            assert _u(p, m) == RU * (G2 * depth)

    def test_no_water_table_natural_weight_even_if_opted_into_sat(self):
        """The slice's rule: γsat only under the water table. Before, the Ru
        branch took γsat over the whole depth whenever the material opted
        into it (finding A1 of the changelog)."""
        p = _box(contact=False)
        m = _material("only", G2, G2SAT, use_sat=True)
        p.materials = [m]
        depth = Y_GROUND - Y_POINT
        _close(_u(p, m), RU * G2 * depth)
        with _switch(False):
            _close(_u(p, m), RU * G2SAT * depth)


# ======================================================================
class TestGeneralizedAnisotropicBase:
    def _project(self):
        """One region, of a Generalized Anisotropic material (γ = 23) whose
        middle range takes the water of a Ru material (γ = 18) that no
        region holds — what the slicer of Slip2D passes as
        ``material`` and ``weight_material``."""
        from ogr_core.materials.builtin_models import GeneralizedAnisotropic
        p = _box(contact=False)
        water = _material("water", 18.0, 18.0, use_sat=False, ru=0.4)
        soil = _mc().to_dict()
        ga = _material("ga", 23.0, 23.0, use_sat=False, strength=(
            GeneralizedAnisotropic(rules=[
                {"model": dict(soil), "angle_min": -90.0, "angle_max": -10.0},
                {"model": dict(soil), "angle_min": -10.0, "angle_max": 10.0,
                 "material_id": water.id},
                {"model": dict(soil), "angle_min": 10.0, "angle_max": 90.0},
            ])))
        p.materials = [ga, water]
        assert p.assign_material_at(X, 10.0, ga.id)
        return p, ga, water

    def test_u_with_the_unit_weight_of_the_anisotropic_material(self):
        p, ga, water = self._project()
        depth = Y_GROUND - Y_POINT
        _close(_u(p, water, weight_material=ga), 0.4 * 23.0 * depth)

    def test_weight_material_is_not_read(self):
        p, ga, water = self._project()
        depth = Y_GROUND - Y_POINT
        _close(_u(p, water), 0.4 * 23.0 * depth)
        _close(_u(p, water, weight_material=water), 0.4 * 23.0 * depth)
        with _switch(False):
            # Before: the D230 argument decided the unit weight.
            _close(_u(p, water), 0.4 * 18.0 * depth)
            _close(_u(p, water, weight_material=ga), 0.4 * 23.0 * depth)


# ======================================================================
class TestNoMaterialFound:
    """Finding A2 of the changelog: a column that finds no material would
    weigh nothing and give u = 0."""

    def test_project_without_materials(self):
        from ogr_core.project import Project
        m = _material("loose", G2, G2SAT, use_sat=True)
        depth = Y_GROUND - Y_POINT
        _close(_u(Project("empty"), m), RU * G2 * depth)

    def test_project_without_materials_water_table_cutting(self):
        p = _box(water_y=12.0, contact=False)
        m = _material("loose", G2, G2SAT, use_sat=True)
        _close(_u(p, m), RU * (G2 * (Y_GROUND - 12.0)
                               + G2SAT * (12.0 - Y_POINT)))

    def test_materials_but_no_region_over_the_point(self):
        from ogr_core.project import Project
        p = Project("no-regions")
        a = _material("a", G1, G1SAT)
        b = _material("b", G2, G2SAT, use_sat=False)
        p.materials = [a, b]
        _close(_u(p, b), RU * G2 * (Y_GROUND - Y_POINT))

    def test_ground_below_the_point(self):
        from ogr_core.geometry import Vertex
        from ogr_core.hydraulic.pore_pressure import pore_pressure_at
        p, base = _two_layers()
        assert pore_pressure_at(p, Vertex(X, Y_POINT), base,
                                ground_surface_y=Y_POINT - 1.0) == 0.0
        assert pore_pressure_at(p, Vertex(X, Y_POINT), base,
                                ground_surface_y=None) == 0.0


# ======================================================================
class TestSwitch:
    def test_off_is_the_base_unit_weight_over_the_depth(self):
        p, base = _two_layers()
        depth = Y_GROUND - Y_POINT
        on = _u(p, base)
        with _switch(False):
            off = _u(p, base)
        assert off == RU * (G2SAT * depth)
        assert abs(on - off) > 1.0, (on, off)

    def test_the_switch_is_on(self):
        from ogr_core.hydraulic import pore_pressure as pp
        assert pp.RU_SIGMA_V_FROM_COLUMN is True
