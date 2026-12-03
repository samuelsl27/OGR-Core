# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.18 — a field that holds an enumeration holds a MEMBER, whatever the
code that builds the object wrote (OGR Slip2D, its D183;
``ogr_core.enum_fields``).

Until v0.2.17 only ``Material.pore_pressure`` converted. In every class
below, the VALUE of a member kept the string, every comparison of the
engine missed it and the object computed something else without a word
(measured with v0.2.17, 2026-12-03):

* ``LineLoad(orientation="horizontal")`` pointed down, (0, -1);
* ``TensionCrackProperties(mode="filled")`` filled the crack to its bottom;
* ``HydraulicProperties(model="van_genuchten")`` kept kr = 1 under suction,
  and ``simple_soil_type="clay"`` read the general soil (kr 0.316 and not
  0.858 at 50 kPa);
* ``Units(failure_direction="L2R")`` was right to left;
* ``Distribution(dist_type="uniform")`` sampled the mean every time, and
  ``"none"`` was taken as random;
* ``RandomVariable(kind=...)`` was found by no reader of the project;
* ``Annotation(kind="rectangle")`` was an open segment;
* ``DxfLayerInfo(proposed_kind="ignore")`` was a recognised layer;
* ``WaterPressureGrid(declared_type=...)`` disagreed with its own method;
* a support's ``"passive"`` was not ``ForceApplication.PASSIVE``;
* ``NodeBC(..., "total_head", ...)`` left its node free in the seepage
  solver, and a ``BlockObjectSpec(kind="polyline")`` was sampled as a Line
  by the block search (two classes the census of OGR Slip2D did not list,
  found by the sweep of this version; the owner's decision of 2026-12-03).

Invariants, one class at a time:

* with the value, the object is the one built with the member: the field
  holds the member, and what the class computes from it is the same;
* it is the one ``from_dict`` reads from the same value (``to_dict`` is
  identical);
* a value that is not one raises ``ValueError`` where it is written, at
  construction and at assignment;
* ``None`` stays where it means "what the type declares" (supports) or
  "undeclared" (the grid), and nowhere else.

The reference is the member: by construction ``Enum(member) is member``,
so a caller that already passed members gets the same object as before.
"""
from __future__ import annotations

import math
import random

import pytest


def _vertex(x, y):
    from ogr_core.geometry.primitives import Vertex
    return Vertex(x, y)


def _same_dict(a, b, drop=("id",)):
    da = {k: v for k, v in a.to_dict().items() if k not in drop}
    db = {k: v for k, v in b.to_dict().items() if k not in drop}
    assert da == db


# ----------------------------------------------------------------------
class TestLineLoad:
    def _load(self, **kw):
        from ogr_core.loads.loads import LineLoad
        return LineLoad(_vertex(0.0, 0.0), magnitude=10.0, **kw)

    def test_the_string_is_the_member(self):
        from ogr_core.loads.loads import LoadAction, LoadOrientation
        s = self._load(orientation="horizontal", action="permanent")
        m = self._load(orientation=LoadOrientation.HORIZONTAL,
                       action=LoadAction.PERMANENT)
        assert s.orientation is LoadOrientation.HORIZONTAL
        assert s.action is LoadAction.PERMANENT
        # (0.0, -1.0) until v0.2.17
        assert s.direction_vector() == m.direction_vector() == (1.0, 0.0)

    def test_as_from_dict_reads_it(self):
        from ogr_core.loads.loads import LineLoad
        s = self._load(orientation="horizontal", action="permanent")
        _same_dict(s, LineLoad.from_dict(s.to_dict()))

    def test_an_assignment_converts_too(self):
        from ogr_core.loads.loads import LoadOrientation
        ld = self._load()
        ld.orientation = "horizontal"
        assert ld.orientation is LoadOrientation.HORIZONTAL

    def test_a_wrong_value_raises(self):
        with pytest.raises(ValueError):
            self._load(orientation="HORIZONTAL")
        ld = self._load()
        with pytest.raises(ValueError):
            ld.action = "permanent_action"


class TestDistributedLoad:
    def _load(self, **kw):
        from ogr_core.loads.loads import DistributedLoad
        return DistributedLoad(_vertex(0.0, 0.0), _vertex(10.0, 0.0),
                               magnitude_1=10.0, magnitude_2=30.0, **kw)

    def test_the_string_is_the_member(self):
        from ogr_core.loads.loads import (LoadAction, LoadDistribution,
                                          LoadOrientation)
        s = self._load(orientation="vertical", distribution="constant",
                       action="permanent")
        m = self._load(orientation=LoadOrientation.VERTICAL,
                       distribution=LoadDistribution.CONSTANT,
                       action=LoadAction.PERMANENT)
        assert s.orientation is LoadOrientation.VERTICAL
        assert s.distribution is LoadDistribution.CONSTANT
        assert s.action is LoadAction.PERMANENT
        # "constant" interpolated 10 -> 30 until v0.2.17: 20 at mid-span
        assert s.pressure_at(0.5) == m.pressure_at(0.5) == 10.0
        assert s.direction_vector() == m.direction_vector()

    def test_as_from_dict_reads_it(self):
        from ogr_core.loads.loads import DistributedLoad
        s = self._load(orientation="vertical", distribution="trapezoidal",
                       action="permanent")
        _same_dict(s, DistributedLoad.from_dict(s.to_dict()))

    def test_a_wrong_value_raises(self):
        with pytest.raises(ValueError):
            self._load(distribution="uniform")


class TestTensionCrack:
    def test_the_string_is_the_member(self):
        from ogr_core.geometry.tension_crack import (TensionCrackProperties,
                                                     WaterLevelMode)
        s = TensionCrackProperties(mode="filled")
        m = TensionCrackProperties(mode=WaterLevelMode.FILLED)
        assert s.mode is WaterLevelMode.FILLED
        # the bottom of the crack, 4.0, until v0.2.17
        assert s.water_level_at(0.0, 10.0, 4.0) == \
            m.water_level_at(0.0, 10.0, 4.0) == 10.0
        _same_dict(s, TensionCrackProperties.from_dict(s.to_dict()), ())

    def test_a_wrong_value_raises(self):
        from ogr_core.geometry.tension_crack import TensionCrackProperties
        with pytest.raises(ValueError):
            TensionCrackProperties(mode="full")


class TestHydraulicProperties:
    def test_the_model(self):
        from ogr_core.hydraulic.hydraulic_properties import (
            HydraulicProperties, PermeabilityModel)
        s = HydraulicProperties(model="van_genuchten")
        m = HydraulicProperties(model=PermeabilityModel.VAN_GENUCHTEN)
        assert s.model is PermeabilityModel.VAN_GENUCHTEN
        # 1.0 until v0.2.17
        assert s.relative_permeability(50.0) == m.relative_permeability(50.0)
        assert m.relative_permeability(50.0) < 0.1

    def test_the_simple_soil_type(self):
        from ogr_core.hydraulic.hydraulic_properties import (
            HydraulicProperties, PermeabilityModel, SimpleSoilType)
        s = HydraulicProperties(model=PermeabilityModel.SIMPLE,
                                simple_soil_type="clay")
        m = HydraulicProperties(model=PermeabilityModel.SIMPLE,
                                simple_soil_type=SimpleSoilType.CLAY)
        g = HydraulicProperties(model=PermeabilityModel.SIMPLE)
        assert s.simple_soil_type is SimpleSoilType.CLAY
        # the general soil's 0.316 until v0.2.17
        assert s.relative_permeability(50.0) == m.relative_permeability(50.0)
        assert m.relative_permeability(50.0) != g.relative_permeability(50.0)

    def test_as_from_dict_reads_it(self):
        from ogr_core.hydraulic.hydraulic_properties import (
            HydraulicProperties)
        s = HydraulicProperties(model="simple", simple_soil_type="sand")
        _same_dict(s, HydraulicProperties.from_dict(s.to_dict()), ())

    def test_a_wrong_value_raises(self):
        from ogr_core.hydraulic.hydraulic_properties import (
            HydraulicProperties)
        with pytest.raises(ValueError):
            HydraulicProperties(model="vg")
        with pytest.raises(ValueError):
            HydraulicProperties(simple_soil_type=None)


class TestSupportInstance:
    def _support(self, **kw):
        from ogr_core.support.support import SupportInstance
        return SupportInstance("end_anchored", _vertex(0.0, 0.0),
                               _vertex(5.0, -2.0), **kw)

    def test_the_string_is_the_member(self):
        from ogr_core.support.support import (ForceApplication,
                                              ForceOrientation)
        s = self._support(force_application="passive",
                          orientation="horizontal")
        assert s.force_application is ForceApplication.PASSIVE
        assert s.orientation is ForceOrientation.HORIZONTAL
        m = self._support(force_application=ForceApplication.PASSIVE,
                          orientation=ForceOrientation.HORIZONTAL)
        _same_dict(s, m)

    def test_as_from_dict_reads_it(self):
        from ogr_core.support.support import SupportInstance
        s = self._support(force_application="passive",
                          orientation="horizontal")
        _same_dict(s, SupportInstance.from_dict(s.to_dict()))

    def test_none_is_still_what_the_type_declares(self):
        from ogr_core.support.support import EndAnchored
        s = self._support()
        assert s.force_application is EndAnchored.DEFAULT_APPLICATION
        assert s.orientation is EndAnchored.DEFAULT_ORIENTATION

    def test_a_wrong_value_raises(self):
        with pytest.raises(ValueError):
            self._support(force_application="Passive")
        s = self._support()
        with pytest.raises(ValueError):
            s.orientation = "sideways"


class TestSupportPattern:
    def test_the_string_is_the_member(self):
        from ogr_core.support.support import (ForceApplication,
                                              ForceOrientation,
                                              SupportPattern)
        s = SupportPattern("end_anchored", force_application="passive",
                           orientation="horizontal")
        assert s.force_application is ForceApplication.PASSIVE
        assert s.orientation is ForceOrientation.HORIZONTAL
        _same_dict(s, SupportPattern.from_dict(s.to_dict()), ())
        # and the supports it places carry the members
        placed = s.generate_along_segment((0.0, 0.0), (6.0, 0.0))
        assert placed
        assert all(p.force_application is ForceApplication.PASSIVE
                   and p.orientation is ForceOrientation.HORIZONTAL
                   for p in placed)

    def test_none_is_still_what_the_type_declares(self):
        from ogr_core.support.support import EndAnchored, SupportPattern
        s = SupportPattern("end_anchored")
        assert s.force_application is EndAnchored.DEFAULT_APPLICATION
        assert s.orientation is EndAnchored.DEFAULT_ORIENTATION

    def test_a_wrong_value_raises(self):
        from ogr_core.support.support import SupportPattern
        with pytest.raises(ValueError):
            SupportPattern("end_anchored", orientation="tangent")


class TestWaterPressureGrid:
    def test_the_declared_type(self):
        from ogr_core.hydraulic.water_pressure_grid import (
            GridValueType, WaterPressureGrid)
        member = GridValueType.PORE_PRESSURE
        s = WaterPressureGrid(points=[(0.0, 0.0, 1.0)],
                              declared_type=member.value)
        assert s.declared_type is member
        # the constructor's ``value_type`` converted already (v0.1.202)
        v = WaterPressureGrid(points=[(0.0, 0.0, 1.0)],
                              value_type=member.value)
        assert v.declared_type is member

    def test_none_is_undeclared(self):
        from ogr_core.hydraulic.water_pressure_grid import WaterPressureGrid
        g = WaterPressureGrid(points=[(0.0, 0.0, 1.0)])
        assert g.declared_type is None
        g.declared_type = None
        assert g.declared_type is None

    def test_a_wrong_value_raises(self):
        from ogr_core.hydraulic.water_pressure_grid import WaterPressureGrid
        with pytest.raises(ValueError):
            WaterPressureGrid(points=[], declared_type="pressure")


class TestUnits:
    def test_the_string_is_the_member(self):
        from ogr_core.project.units import (FailureDirection,
                                            PermeabilityUnit, TimeUnit,
                                            UnitSystem, Units)
        last_time = list(TimeUnit)[-1]
        last_perm = list(PermeabilityUnit)[-1]
        s = Units(system="imperial", time=last_time.value,
                  permeability=last_perm.value, failure_direction="L2R")
        assert s.system is UnitSystem.IMPERIAL
        assert s.time is last_time
        assert s.permeability is last_perm
        # right to left until v0.2.17
        assert s.failure_direction is FailureDirection.LEFT_TO_RIGHT
        _same_dict(s, Units.from_dict(s.to_dict()), ())

    def test_a_wrong_value_raises(self):
        from ogr_core.project.units import Units
        with pytest.raises(ValueError):
            Units(failure_direction="left_to_right")
        u = Units()
        with pytest.raises(ValueError):
            u.time = None


class TestDistribution:
    def _dist(self, t):
        from ogr_core.statistics.distributions import Distribution
        return Distribution(dist_type=t, mean=10.0, std_dev=2.0,
                            rel_min=3.0, rel_max=3.0)

    def test_the_string_is_the_member(self):
        from ogr_core.statistics.distributions import DistributionType
        s = self._dist("uniform")
        m = self._dist(DistributionType.UNIFORM)
        assert s.dist_type is DistributionType.UNIFORM
        # the mean, 10, every time until v0.2.17
        a = [s.sample(random.Random(1)) for _ in range(3)]
        b = [m.sample(random.Random(1)) for _ in range(3)]
        assert a == b
        assert a[0] != 10.0

    def test_none_is_not_random(self):
        # "" (random) until v0.2.17
        assert self._dist("none").not_random_reason() == "none"

    def test_as_from_dict_reads_it(self):
        from ogr_core.statistics.distributions import Distribution
        s = self._dist("lognormal")
        _same_dict(s, Distribution.from_dict(s.to_dict()), ())

    def test_a_wrong_value_raises(self):
        with pytest.raises(ValueError):
            self._dist("gaussian")


class TestRandomVariable:
    def test_the_string_is_the_member(self):
        from ogr_core.statistics.random_variables import (RandomVariable,
                                                          VariableKind)
        s = RandomVariable(kind="water_table", target_id="", param="offset")
        m = RandomVariable(kind=VariableKind.WATER_TABLE, target_id="",
                           param="offset")
        assert s.kind is VariableKind.WATER_TABLE
        assert s.key == m.key
        _same_dict(s, RandomVariable.from_dict(s.to_dict()), ())

    def test_a_wrong_value_raises(self):
        from ogr_core.statistics.random_variables import RandomVariable
        with pytest.raises(ValueError):
            RandomVariable(kind="watertable", target_id="", param="offset")


class TestAnnotation:
    def test_the_string_is_the_member(self):
        from ogr_core.annotations.annotation import (Annotation,
                                                     AnnotationKind)
        pts = [(0.0, 0.0), (2.0, 1.0)]
        s = Annotation(kind="rectangle", points=pts)
        m = Annotation(kind=AnnotationKind.RECTANGLE, points=pts)
        assert s.kind is AnnotationKind.RECTANGLE
        # an open segment of two points until v0.2.17
        assert s.closed and s.outline() == m.outline()
        assert len(s.outline()) == 5
        _same_dict(s, Annotation.from_dict(s.to_dict()))

    def test_a_wrong_value_raises(self):
        from ogr_core.annotations.annotation import Annotation
        with pytest.raises(ValueError):
            Annotation(kind="rect", points=[])


class TestDxfLayerInfo:
    def test_the_string_is_the_member(self):
        from ogr_core.dxf.reader import DxfEntityKind, DxfLayerInfo
        s = DxfLayerInfo(name="L", proposed_kind="ignore", kind="ignore")
        assert s.proposed_kind is DxfEntityKind.IGNORE
        assert s.kind is DxfEntityKind.IGNORE
        # recognised until v0.2.17
        assert not s.recognised

    def test_a_wrong_value_raises(self):
        from ogr_core.dxf.reader import DxfLayerInfo
        with pytest.raises(ValueError):
            DxfLayerInfo(name="L", kind="ignored")


class TestNodeBC:
    def test_the_string_is_the_member(self):
        from ogr_core.fem.seepage_data import (BCType, NodeBC,
                                               SeepageBoundaryConditions)
        s = NodeBC(1, "total_head", 5.0)
        assert s.bc_type is BCType.TOTAL_HEAD
        bcs = SeepageBoundaryConditions()
        bcs.nodes.append(s)
        # 0 until v0.2.17: the node was not fixed
        assert len(bcs.of_type(BCType.TOTAL_HEAD)) == 1
        _same_dict(s, NodeBC.from_dict(s.to_dict()), ())

    def test_a_wrong_value_raises(self):
        from ogr_core.fem.seepage_data import NodeBC
        with pytest.raises(ValueError):
            NodeBC(1, "head", 5.0)


class TestBlockObjectSpec:
    def test_the_string_is_the_member(self):
        from ogr_core.geometry.block_object import (BlockObjectKind,
                                                    BlockObjectSpec,
                                                    PolylinePointMode)
        last = list(PolylinePointMode)[-1]
        s = BlockObjectSpec(kind="polyline", left_point=last.value)
        m = BlockObjectSpec(kind=BlockObjectKind.POLYLINE, left_point=last)
        assert s.kind is BlockObjectKind.POLYLINE
        assert s.left_point is last
        assert s.right_point is PolylinePointMode.ANY
        # to_dict raised until v0.2.17
        assert s.to_dict() == m.to_dict()
        _same_dict(s, BlockObjectSpec.from_dict(s.to_dict()), ())

    def test_a_wrong_value_raises(self):
        from ogr_core.geometry.block_object import BlockObjectSpec
        with pytest.raises(ValueError):
            BlockObjectSpec(kind="poly")


# ----------------------------------------------------------------------
class TestTheDecorator:
    def test_a_member_is_the_same_object(self):
        from ogr_core.loads.loads import LoadOrientation
        ld = TestLineLoad()._load(orientation=LoadOrientation.HORIZONTAL)
        assert ld.orientation is LoadOrientation.HORIZONTAL

    def test_the_error_carries_the_code_of_the_loader(self):
        from ogr_core.file_messages import ENUM_UNKNOWN
        try:
            TestLineLoad()._load(orientation="sideways")
        except ValueError as exc:
            assert getattr(exc, "code", None) == ENUM_UNKNOWN
        else:
            raise AssertionError("no ValueError")

    def test_a_misspelt_field_fails_at_import(self):
        from dataclasses import dataclass
        from enum import Enum

        from ogr_core.enum_fields import enum_fields

        class E(Enum):
            A = "a"

        with pytest.raises(TypeError):
            @enum_fields(kidn=E)
            @dataclass
            class C:
                kind: E = E.A

    def test_below_the_dataclass_it_refuses(self):
        from dataclasses import dataclass
        from enum import Enum

        from ogr_core.enum_fields import enum_fields

        class E(Enum):
            A = "a"

        with pytest.raises(TypeError):
            @dataclass
            @enum_fields(kind=E)
            class C:
                kind: E = E.A

    def test_copies_keep_the_member(self):
        import copy
        import pickle

        from ogr_core.loads.loads import LoadOrientation
        ld = TestLineLoad()._load(orientation="horizontal")
        for c in (copy.copy(ld), copy.deepcopy(ld),
                  pickle.loads(pickle.dumps(ld))):
            assert c.orientation is LoadOrientation.HORIZONTAL
