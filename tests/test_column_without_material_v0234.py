# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.34 — a column with soil at its base always weighs (OGR Slip2D, D506).

What was found. The top of a slice is the MEAN ground elevation over it
(v0.1.96), and the material of a band is looked for on the vertical of its
centre. Where the ground rises sharply inside the slice the top is above the
ground on that vertical; a band in the air takes the material of the one
below (v0.1.143), and a column of ONE band has none below: it weighed 0.

Not with a single material, which skips the lookup. So splitting a ground in
two EQUAL materials changed the weight: the most direct check there is.

The reference is the weight by hand: the unit weight times the area of soil
in the slice. The section, with the slice x in [4, 5.5] and its base at 1.5::

    y = 6            +--------+ x = 10
                     |        |
    y = 2  +---------+ x = 5  |
    y = 1  |- - - - - - - - - |   the contact of the two materials
    y = 0  +------------------+

    area = (2 - 1.5) * 1.0 + (6 - 1.5) * 0.5 = 2.75 m2
    mean ground = 1.5 + 2.75 / 1.5 = 3.3333, over the ground at x = 4.75 (2)
"""
from __future__ import annotations

import pytest

from ogr_core.geometry import Boundary, BoundaryType, Polyline, Vertex
from ogr_core.loads.overburden import _column_weight
from ogr_core.project import Project

GAMMA, GAMMA_SAT = 18.0, 21.0
X_LEFT, X_RIGHT, X, BASE = 4.0, 5.5, 4.75, 1.5
WIDTH = X_RIGHT - X_LEFT
AREA = (2.0 - BASE) * (5.0 - X_LEFT) + (6.0 - BASE) * (X_RIGHT - 5.0)
TOP = BASE + AREA / WIDTH


def _step(n_materials: int, water_y=None, lower=(GAMMA, GAMMA_SAT)):
    """The section above, in ``n_materials``; ``lower`` are the unit weights
    of the first, the one under the contact."""
    from ogr_core.materials import Material
    from ogr_core.materials.builtin_models import MohrCoulomb
    p = Project("step")
    p.add_boundary(Boundary(
        polyline=Polyline([Vertex(0, 0), Vertex(10, 0), Vertex(10, 6),
                           Vertex(5, 6), Vertex(5, 2), Vertex(0, 2)],
                          closed=True),
        btype=BoundaryType.EXTERNAL))
    for i in range(n_materials):
        g, gs = lower if i == 0 else (GAMMA, GAMMA_SAT)
        p.materials.append(Material(
            name=f"M{i}", unit_weight=g, sat_unit_weight=gs,
            use_sat_unit_weight=True,
            strength=MohrCoulomb(cohesion=5.0, friction_angle=30.0)))
    if n_materials > 1:
        p.add_boundary(Boundary(
            polyline=Polyline([Vertex(0, 1), Vertex(10, 1)]),
            btype=BoundaryType.MATERIAL))
        assert p.assign_material_at(2.0, 0.5, p.materials[0].id)
        assert p.assign_material_at(2.0, 1.5, p.materials[1].id)
    if water_y is not None:
        p.add_boundary(Boundary(
            polyline=Polyline([Vertex(0, water_y), Vertex(10, water_y)]),
            btype=BoundaryType.WATER_TABLE))
    return p


def _weight(p, base=BASE, top=TOP):
    return _column_weight(p, X, base, top, WIDTH)[0]


class TestASliceAcrossAStep:
    def test_the_column_is_one_band_in_the_air(self):
        """What makes the case: soil at the base, air at the midpoint."""
        p = _step(2)
        base, mid = p.materials_at([(X, BASE), (X, 0.5 * (BASE + TOP))])
        assert base is p.materials[1] and mid is None

    def test_it_weighs_gamma_times_its_area(self):
        assert AREA == 2.75
        assert _weight(_step(2)) == pytest.approx(49.5, rel=1e-12)

    def test_the_same_as_with_one_material(self):
        assert _weight(_step(2)) == _weight(_step(1))

    def test_it_is_the_material_of_the_base(self):
        """Not the first of the project, which here is ten times as heavy."""
        p = _step(2, lower=(180.0, 210.0))
        assert _weight(p) == pytest.approx(49.5, rel=1e-12)

    def test_the_layer_runs_to_the_top(self):
        assert _column_weight(_step(2), X, BASE, TOP, WIDTH)[1] == TOP


class TestTheWaterTable:
    def test_above_the_column_it_is_saturated(self):
        want = GAMMA_SAT * AREA         # 57.75
        for n in (1, 2):
            assert _weight(_step(n, water_y=5.0)) == pytest.approx(
                want, rel=1e-12)

    def test_below_the_column_it_is_not(self):
        for n in (1, 2):
            assert _weight(_step(n, water_y=0.5)) == pytest.approx(
                GAMMA * AREA, rel=1e-12)

    def test_across_it_each_part_with_its_own(self):
        """At y = 2.8: two bands, 1.5-2.8 and 2.8-3.3333, both with their
        midpoint in the air."""
        p = _step(2, water_y=2.8)
        assert p.materials_at([(X, 2.15), (X, 3.06)]) == [None, None]
        want = (GAMMA_SAT * 1.3 + GAMMA * (TOP - 2.8)) * WIDTH
        for q in (_step(1, water_y=2.8), p):
            assert _weight(q) == pytest.approx(want, rel=1e-12)


class TestWhatDoesNotChange:
    def test_a_band_in_the_air_takes_the_one_below(self):
        """v0.1.143: the lower band is soil, the upper one's midpoint is in
        the air, so it weighs as the lower one, and not as the last material
        of the project."""
        p = _step(2, lower=(30.0, 33.0))
        top = 3.5
        assert p.materials_at([(X, 0.5), (X, 2.25)]) == [p.materials[0],
                                                         None]
        assert _weight(p, base=0.0, top=top) == pytest.approx(
            30.0 * top * WIDTH, rel=1e-12)

    def test_three_bands_take_the_one_below_not_the_base(self):
        """The water table cuts the upper material: 0-1 of the first, 1-1.8
        of the second, 1.8-3.5 with its midpoint in the air. The air takes
        the second, never the material of the base."""
        p = _step(2, water_y=1.8, lower=(30.0, 33.0))
        assert p.materials_at([(X, 0.5), (X, 1.4), (X, 2.65)]) == [
            p.materials[0], p.materials[1], None]
        want = (33.0 * 1.0 + GAMMA_SAT * 0.8 + GAMMA * 1.7) * WIDTH
        assert _weight(p, base=0.0, top=3.5) == pytest.approx(want, rel=1e-12)

    def test_the_base_is_asked_only_when_no_band_has_soil(self):
        def asked(p, **column):
            seen, real = [], p.materials_at
            p.materials_at = lambda pts: seen.append(list(pts)) or real(pts)
            _weight(p, **column)
            return seen
        assert len(asked(_step(2), base=0.0, top=2.0)) == 1
        assert asked(_step(2))[1:] == [[(X, BASE)]]

    def test_without_materials_it_weighs_nothing(self):
        assert _weight(_step(0)) == 0.0

    def test_outside_the_model_it_weighs_nothing(self):
        assert _column_weight(_step(2), -50.0, 0.0, 10.0, 1.0)[0] == 0.0
