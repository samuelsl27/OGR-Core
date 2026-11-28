# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.15 — the slice table of the report titles the weight in kN/m (OGR
Slip2D, its D455; the owner's decision of 2026-11-28: one unit, kN/m, for
every force per metre of slope that is shown or exported).

The forces of the slices are per metre of slope (``LEMResult``), and the
face table of Sarma's method (``_face_table``) already wrote its PW, E, E′
and X in [kN/m]. The slice table just above it titled the weight «[kN]».

Invariants:

* the slice table (``_slice_table``) titles the weight «Weight\\n[kN/m]»,
  with and without the column of the weight factor;
* that unit is the one of the forces of the face table;
* the label only: the weight is written as before, with one decimal.
"""
from __future__ import annotations

from types import SimpleNamespace


def _slices(weight_factor=1.0):
    return [SimpleNamespace(width=2.0, weight=123.45, material=None,
                            base_angle=0.0, base_length=2.0, index=i,
                            pore_pressure=0.0, weight_factor=weight_factor)
            for i in range(3)]


def _table(slices):
    from ogr_core.project import Project
    from ogr_core.report.report_generator import _slice_table
    crit = SimpleNamespace(fos=1.2, details={},
                           slices=SimpleNamespace(slices=slices))
    return _slice_table(crit, Project("Slices"))._cellvalues


def _unit(label):
    return label.rsplit("\n", 1)[1]


class TestTheWeightIsPerMetre:
    def test_the_header(self):
        header = _table(_slices())[0]
        assert header[2] == "Weight\n[kN/m]"

    def test_the_header_with_the_weight_factor(self):
        header = _table(_slices(weight_factor=1.35))[0]
        assert header[2] == "Weight\n[kN/m]"
        assert header[3] == "Weight\nfactor"

    def test_the_unit_of_the_face_table(self):
        # the face table's own header, built from one face of a wedge: its
        # forces are the columns PW, E, E′ and X
        import math
        from ogr_core.project import Project
        from ogr_core.report.report_generator import _face_table
        face = SimpleNamespace(x_base=0.0, y_base=0.0, x_top=0.0, y_top=5.0,
                               theta=math.pi / 2, length=5.0,
                               water_force=0.0, cohesion=10.0,
                               tan_phi=math.tan(math.radians(30.0)),
                               angle_source="user", strength_source="user")
        crit = SimpleNamespace(details={}, slices=SimpleNamespace(
            slices=_slices(), faces=[face]))
        header = _face_table(crit, Project("Faces"))._cellvalues[0]
        force_units = {_unit(h) for h in header
                       if h.split("\n")[0] in ("PW", "E", "E′", "X")}
        assert force_units == {"[kN/m]"}
        assert _unit(_table(_slices())[0][2]) in force_units

    def test_the_number_is_the_same(self):
        rows = _table(_slices())[1:]
        assert [r[2] for r in rows] == ["123.5"] * 3

    def test_no_force_in_kn_alone(self):
        # no column of the slice table is a force in kN
        header = _table(_slices(weight_factor=1.35))[0]
        assert not any(str(h).endswith("[kN]") for h in header)
