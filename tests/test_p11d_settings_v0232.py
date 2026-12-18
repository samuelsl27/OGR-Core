# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.32 — three requests of OGR Slip2D that the core only keeps.

* ``AdvancedSettings.corps1_interslice_angle_deg`` (its D544): the
  inclination of the interslice forces of Corps of Engineers #1, None for
  the chord. ``rules.corps1_interslice_angle_refusal``: None or a finite
  angle in (-90, 90).
* ``AdvancedSettings.ordinary_pore_force`` (its D500): the form of the
  pore-water force of the Ordinary method, "turnbull_hvorslev" (today) or
  "side_water_thrusts". A file with another value is refused when read;
  ``rules.ordinary_pore_force_refusal`` refuses one set in memory.
* ``SupportInstance.force_at_head`` (its D500): the force of an end-anchored
  bolt in the slice of its head. ``SupportType.FORCE_AT_HEAD`` says which
  types take it; ``rules.support_force_at_head_refusal`` refuses it on any
  other.
* ``LEMMethod.JANBU_GENERALIZED`` and ``AdvancedSettings.
  janbu_gps_thrust_ratio`` (its D501): Janbu's generalized procedure and its
  line of thrust, 1/3 by default; ``rules.janbu_gps_thrust_ratio_refusal``:
  0 < r < 1.

Each new field is written only when it is not its default, so a project
saved before this version is saved again byte for byte. What the methods do
with them, and the tests that each moves the number (rule 7), are the
program's: the core applies none of them.
"""
from __future__ import annotations

import json
import math


NEW_ADVANCED = ("corps1_interslice_angle_deg", "ordinary_pore_force",
                "janbu_gps_thrust_ratio")


def _advanced(**values):
    from ogr_core.project.settings import AdvancedSettings
    return AdvancedSettings(**values)


def _code(refusal):
    return None if refusal is None else refusal.code


# ======================================================================
class TestTheDefaults:

    def test_values(self):
        a = _advanced()
        assert a.corps1_interslice_angle_deg is None
        assert a.ordinary_pore_force == "turnbull_hvorslev"
        assert a.janbu_gps_thrust_ratio == 1.0 / 3.0

    def test_the_method(self):
        from ogr_core.project.settings import LEMMethod
        assert (LEMMethod("janbu_generalized")
                is LEMMethod.JANBU_GENERALIZED)

    def test_every_method_has_its_name_in_the_report(self):
        """The report names a method from its table; one missing came out
        as the id title-cased."""
        from ogr_core.project.settings import LEMMethod
        from ogr_core.report.report_generator import _METHOD_NAMES
        for m in LEMMethod:
            assert m.value in _METHOD_NAMES, m
        assert _METHOD_NAMES["janbu_generalized"] == "Janbu Generalized"

    def test_the_new_fields_go_last(self):
        """After every field there was: a block read positionally (none is,
        but a script may build one) keeps its meaning."""
        from dataclasses import fields
        from ogr_core.project.settings import AdvancedSettings
        names = [f.name for f in fields(AdvancedSettings)]
        assert tuple(names[-3:]) == NEW_ADVANCED
        assert names[-4] == "zero_strength_in_tension"


class TestTheFile:

    def test_the_default_block_is_the_old_one(self):
        """With the defaults the ``advanced`` block has exactly the keys of
        v0.2.31, so the file and its fingerprint do not move."""
        from ogr_core.project.settings import ProjectSettings
        block = ProjectSettings().to_dict()["advanced"]
        for key in NEW_ADVANCED:
            assert key not in block, key
        assert "zero_strength_in_tension" in block

    def test_written_when_set_and_read_back(self):
        from ogr_core.project.settings import ProjectSettings
        s = ProjectSettings()
        s.advanced.corps1_interslice_angle_deg = 19.4
        s.advanced.ordinary_pore_force = "side_water_thrusts"
        s.advanced.janbu_gps_thrust_ratio = 0.4
        d = json.loads(json.dumps(s.to_dict()))
        assert d["advanced"]["corps1_interslice_angle_deg"] == 19.4
        assert d["advanced"]["ordinary_pore_force"] == "side_water_thrusts"
        assert d["advanced"]["janbu_gps_thrust_ratio"] == 0.4
        back = ProjectSettings.from_dict(d)
        assert back.advanced == s.advanced

    def test_each_alone(self):
        from ogr_core.project.settings import ProjectSettings
        for key, value in zip(NEW_ADVANCED,
                              (-5.0, "side_water_thrusts", 0.5)):
            s = ProjectSettings()
            setattr(s.advanced, key, value)
            block = s.to_dict()["advanced"]
            assert [k for k in NEW_ADVANCED if k in block] == [key]
            assert getattr(ProjectSettings.from_dict(s.to_dict()).advanced,
                           key) == value

    def test_a_block_without_the_keys_reads_the_defaults(self):
        from ogr_core.project.settings import AdvancedSettings
        a = AdvancedSettings.from_dict({"tensile_percent": 95.0,
                                        "max_base_angle_deg": 80.0,
                                        "parallel_search": True})
        assert a == AdvancedSettings()

    def test_an_unknown_form_of_the_ordinary_method_is_refused(self):
        """As the grid's interpolation (D429): read as the default it would
        compute another number without a word."""
        from ogr_core.file_messages import VALUE_UNKNOWN
        from ogr_core.project.settings import AdvancedSettings
        for value in ("fellenius", "", None, 3):
            try:
                AdvancedSettings.from_dict({"ordinary_pore_force": value})
            except ValueError as exc:
                assert exc.args[0].code == VALUE_UNKNOWN, (value, exc)
                assert exc.args[0].args["field"] == "ordinary_pore_force"
            else:
                raise AssertionError(f"{value!r} was read")

    def test_the_angle_and_the_ratio_are_read_as_they_are(self):
        """No migration by value (D182): the rule says what is wrong."""
        from ogr_core.project.settings import AdvancedSettings
        a = AdvancedSettings.from_dict({"corps1_interslice_angle_deg": 95.0,
                                        "janbu_gps_thrust_ratio": 1.5})
        assert a.corps1_interslice_angle_deg == 95.0
        assert a.janbu_gps_thrust_ratio == 1.5

    def test_through_the_project_file(self):
        from ogr_core.project import Project
        p = Project("p11d")
        p.settings.advanced.corps1_interslice_angle_deg = 19.4
        p.settings.methods.enabled_methods.append("janbu_generalized")
        back = Project.from_dict(json.loads(json.dumps(p.to_dict())))
        assert back.settings.advanced.corps1_interslice_angle_deg == 19.4
        assert "janbu_generalized" in back.settings.methods.enabled_methods


class TestTheRules:

    def test_corps1_angle(self):
        from ogr_core.project.rules import corps1_interslice_angle_refusal
        ok = (None, 0.0, 19.4, -19.4, 89.999, -89.999, 10, "19.4")
        bad = (90.0, -90.0, 120.0, float("nan"), float("inf"),
               float("-inf"), True, False, "x", [19.4])
        for v in ok:
            assert corps1_interslice_angle_refusal(
                _advanced(corps1_interslice_angle_deg=v)) is None, v
        for v in bad:
            why = corps1_interslice_angle_refusal(
                _advanced(corps1_interslice_angle_deg=v))
            assert _code(why) == "corps1_interslice_angle_invalid", v

    def test_ordinary_pore_force(self):
        from ogr_core.project.rules import ordinary_pore_force_refusal
        for v in ("turnbull_hvorslev", "side_water_thrusts"):
            assert ordinary_pore_force_refusal(
                _advanced(ordinary_pore_force=v)) is None, v
        for v in ("Turnbull_Hvorslev", "fellenius", "", None, 1):
            why = ordinary_pore_force_refusal(
                _advanced(ordinary_pore_force=v))
            assert _code(why) == "ordinary_pore_force_unknown", v
            assert "side_water_thrusts" in str(why.message)

    def test_janbu_ratio(self):
        from ogr_core.project.rules import janbu_gps_thrust_ratio_refusal
        for v in (1.0 / 3.0, 0.5, 0.01, 0.99, "0.3"):
            assert janbu_gps_thrust_ratio_refusal(
                _advanced(janbu_gps_thrust_ratio=v)) is None, v
        for v in (0.0, 1.0, -0.1, 1.5, float("nan"), float("inf"), True,
                  None, "x"):
            why = janbu_gps_thrust_ratio_refusal(
                _advanced(janbu_gps_thrust_ratio=v))
            assert _code(why) == "janbu_gps_thrust_ratio_invalid", v

    def test_the_defaults_pass(self):
        from ogr_core.project.rules import (
            corps1_interslice_angle_refusal, janbu_gps_thrust_ratio_refusal,
            ordinary_pore_force_refusal)
        a = _advanced()
        for rule in (corps1_interslice_angle_refusal,
                     ordinary_pore_force_refusal,
                     janbu_gps_thrust_ratio_refusal):
            assert rule(a) is None, rule

    def test_the_messages(self):
        """Each code has its English template, with the value in it."""
        from ogr_core.project import messages as M
        from ogr_core.project.rules import (
            corps1_interslice_angle_refusal, janbu_gps_thrust_ratio_refusal)
        for code in (M.CORPS1_INTERSLICE_ANGLE_INVALID,
                     M.ORDINARY_PORE_FORCE_UNKNOWN,
                     M.SUPPORT_FORCE_AT_HEAD_INVALID,
                     M.JANBU_GPS_THRUST_RATIO_INVALID):
            assert code in M.REFUSALS, code
        why = corps1_interslice_angle_refusal(
            _advanced(corps1_interslice_angle_deg=95.0))
        assert "95" in str(why.message)
        why = janbu_gps_thrust_ratio_refusal(
            _advanced(janbu_gps_thrust_ratio=1.5))
        assert "1.5" in str(why.message)


# ======================================================================
def _support(type_id="end_anchored", **kw):
    from ogr_core.geometry import Vertex
    from ogr_core.support import SupportInstance
    return SupportInstance(type_id=type_id, head=Vertex(10.0, 20.0),
                           tail=Vertex(20.0, 15.0), **kw)


class TestForceAtHead:

    def test_off_by_default(self):
        assert _support().force_at_head is False

    def test_which_types_take_it(self):
        from ogr_core.support.support import support_registry
        takes = {tid for tid, cls in support_registry().items()
                 if cls.FORCE_AT_HEAD}
        assert takes == {"end_anchored"}

    def test_not_a_field_of_the_property_set(self):
        """A key of the set would keep a newer file from opening in an
        older core (``EndAnchored.from_dict`` is ``cls(**d)``)."""
        from ogr_core.support.support import EndAnchored
        d = EndAnchored().to_dict()
        assert "FORCE_AT_HEAD" not in d and "force_at_head" not in d

    def test_written_only_when_on(self):
        assert "force_at_head" not in _support().to_dict()
        assert _support(force_at_head=True).to_dict()["force_at_head"] is True

    def test_round_trip(self):
        from ogr_core.support import SupportInstance
        s = _support(force_at_head=True)
        back = SupportInstance.from_dict(json.loads(json.dumps(s.to_dict())))
        assert back.force_at_head is True
        assert back == s
        old = _support().to_dict()
        assert SupportInstance.from_dict(old).force_at_head is False

    def test_the_pattern_hands_it_on(self):
        from ogr_core.support import SupportPattern
        pat = SupportPattern(type_id="end_anchored", force_at_head=True)
        rows = pat.generate_along_segment((0.0, 10.0), (6.0, 13.0))
        assert len(rows) > 1
        assert all(r.force_at_head is True for r in rows)
        assert "force_at_head" not in SupportPattern(
            type_id="end_anchored").to_dict()
        back = SupportPattern.from_dict(pat.to_dict())
        assert back.force_at_head is True
        assert not any(r.force_at_head for r in SupportPattern(
            type_id="end_anchored").generate_along_segment((0, 10), (6, 13)))

    def test_the_rule(self):
        from ogr_core.project.rules import support_force_at_head_refusal
        from ogr_core.support.support import support_registry
        assert support_force_at_head_refusal(
            _support(force_at_head=True)) is None
        for tid in support_registry():
            assert support_force_at_head_refusal(_support(tid)) is None, tid
            if tid == "end_anchored":
                continue
            why = support_force_at_head_refusal(
                _support(tid, force_at_head=True))
            assert _code(why) == "support_force_at_head_invalid", tid
        for v in (1, "true", None):
            why = support_force_at_head_refusal(
                _support(force_at_head=v))
            assert _code(why) == "support_force_at_head_invalid", v

    def test_the_rule_names_the_support(self):
        from ogr_core.project.rules import support_force_at_head_refusal
        why = support_force_at_head_refusal(
            _support("grouted_tieback", name="T-3", force_at_head=True))
        assert "T-3" in str(why.message)
        assert "grouted_tieback" in str(why.message)
