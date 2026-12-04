# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.18 — the c and φ of the slice table of the report (OGR Slip2D, its
D205; the owner's decision of 2026-12-03).

``_slice_table`` read ``params.get("cohesion", 0)`` and
``params.get("friction_angle", 0)``: a model without those parameters (a
power curve, Hoek-Brown) printed «0» and «0», a material that does not
exist. Slip2D's ``slice_rows`` publishes None for them. And φ was rounded to
the integer: 19.6° came out «20».

Invariants:

* a Mohr-Coulomb base prints its own c and φ, with one decimal;
* a power-curve base prints «—» in both;
* a model with c and no φ (undrained) prints c and «—»;
* the other columns of the row do not change.

The reference is the material's own stored parameters, written in the test.
"""
from __future__ import annotations

from types import SimpleNamespace

_C, _PHI = 12.5, 19.6
_HEADER_C, _HEADER_PHI = "c\n[kPa]", "φ\n[°]"


def _material(strength):
    from ogr_core.materials import Material
    return Material("Soil", strength)


def _mohr_coulomb():
    from ogr_core.materials import MohrCoulomb
    return _material(MohrCoulomb(cohesion=_C, friction_angle=_PHI))


def _power_curve():
    from ogr_core.materials import PowerCurve
    return _material(PowerCurve())


def _undrained():
    from ogr_core.materials import Undrained
    return _material(Undrained(cohesion=40.0))


def _rows(material):
    from ogr_core.project import Project
    from ogr_core.report.report_generator import _slice_table
    slices = [SimpleNamespace(width=2.0, weight=123.45, material=material,
                              base_angle=0.0, base_length=2.0, index=0,
                              pore_pressure=0.0, weight_factor=1.0)]
    crit = SimpleNamespace(fos=1.2, details={},
                           slices=SimpleNamespace(slices=slices))
    cells = _slice_table(crit, Project("Slices"))._cellvalues
    header = cells[0]
    return {h: v for h, v in zip(header, cells[1])}


class TestTheParametersOfTheBase:
    def test_mohr_coulomb_with_one_decimal(self):
        row = _rows(_mohr_coulomb())
        assert row[_HEADER_C] == "12.5"
        # 19.6 printed «20» until v0.2.17
        assert row[_HEADER_PHI] == "19.6"

    def test_a_power_curve_has_neither(self):
        # «0» and «0» until v0.2.17
        row = _rows(_power_curve())
        assert row[_HEADER_C] == "—"
        assert row[_HEADER_PHI] == "—"

    def test_an_undrained_clay_has_c_and_no_phi(self):
        row = _rows(_undrained())
        assert row[_HEADER_C] == "40.0"
        assert row[_HEADER_PHI] == "—"

    def test_a_model_without_params_reads_attributes(self):
        # the other branch, a strength object without ``params``
        strength = SimpleNamespace(cohesion=_C)
        row = _rows(SimpleNamespace(name="Odd", strength=strength))
        assert row[_HEADER_C] == "12.5"
        assert row[_HEADER_PHI] == "—"

    def test_the_rest_of_the_row_is_unchanged(self):
        row = _rows(_power_curve())
        assert row["Weight\n[kN/m]"] == "123.5"
        assert row["α\n[°]"] == "0.0"
        assert row["Base\nMat."] == "Soil"
