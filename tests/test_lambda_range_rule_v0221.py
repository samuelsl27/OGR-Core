# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.21 — the low end of the λ range has one rule, in the core (OGR Slip2D,
its D473).

Spencer and GLE walk a calibrated grid of λ from -1.5 to 1.5; OGR Slip2D's
``LEMMethod.lambda_grid`` clips it to ``[min_lambda, max_lambda]`` and to
the grid's own reach, and samples past the grid, when no bracket is found,
upwards only. So a ``min_lambda`` of -3 gives exactly what -1.5 gives: a
setting that does nothing (rule 7). Measured in Slip2D 0.1.541 with core
0.2.19: no ``.ogr`` of its bank (33 204) or of its suite asks for less than
-1.5. The owner's decision (2026-12-05): refuse it, by the road of
``optimize_tolerance_refusal`` (v0.2.16).

Here: ``MIN_LAMBDA_FLOOR`` is -1.5; ``lambda_range_refusal`` refuses -3,
-1.5000001, NaN, ±inf and what is not a number, with a stable code and a
message from the catalogue; -1.5 (the value of Slip2D's validation models),
the default -0.1, 0 and 1 pass, whatever ``max_lambda`` says; the settings
are read, never changed; and ``AdvancedSettings.from_dict`` reads a -3 as
-3 (no migration by value, D182), while the migrations by presence of
v0.2.18 answer as before.
"""
from __future__ import annotations

import math

CODE = "min_lambda_below_floor"


def _advanced(value, max_lambda=None):
    from ogr_core.project.settings import AdvancedSettings
    a = AdvancedSettings()
    a.min_lambda = value
    if max_lambda is not None:
        a.max_lambda = max_lambda
    return a


def _why(value, max_lambda=None):
    from ogr_core.project.rules import lambda_range_refusal
    return lambda_range_refusal(_advanced(value, max_lambda))


REFUSED = (-3.0, -1.5000001, math.nan, -math.inf, math.inf,
           math.nextafter(-1.5, -math.inf))
ACCEPTED = (-1.5, -0.1, 0.0, 1.0, math.nextafter(-1.5, 0.0), -0.0, 6.0)


class TestTheFloor:

    def test_the_floor_is_the_low_end_of_the_calibrated_grid(self):
        from ogr_core.project.settings import MIN_LAMBDA_FLOOR
        assert MIN_LAMBDA_FLOOR == -1.5

    def test_the_default_is_above_it(self):
        from ogr_core.project.settings import (MIN_LAMBDA_FLOOR,
                                               AdvancedSettings)
        assert AdvancedSettings().min_lambda == -0.1
        assert AdvancedSettings().min_lambda > MIN_LAMBDA_FLOOR


class TestWhatIsRefused:

    def test_below_the_floor_nan_and_both_infinities(self):
        for value in REFUSED:
            why = _why(value)
            assert why is not None, value
            assert why.code == CODE, value

    def test_nan_is_refused_although_it_is_not_below_the_floor(self):
        # the identity the rule rests on: NaN compares false with everything,
        # so ``v < floor`` lets it through and ``not (v >= floor)`` does not
        nan = math.nan
        assert not (nan < -1.5) and not (nan >= -1.5)
        assert _why(nan) is not None

    def test_plus_infinity_is_refused_although_it_is_above_the_floor(self):
        assert math.inf >= -1.5
        assert _why(math.inf).code == CODE

    def test_what_is_not_a_number(self):
        for value in ("abc", None, [-0.1]):
            why = _why(value)
            assert why is not None, value
            assert why.code == CODE, value

    def test_a_number_written_as_text_is_read_as_its_number(self):
        # as ``optimize_tolerance_refusal`` reads its value
        assert _why("-0.1") is None
        assert _why("-3").code == CODE


class TestWhatPasses:

    def test_the_default_passes(self):
        from ogr_core.project.rules import lambda_range_refusal
        from ogr_core.project.settings import AdvancedSettings
        assert lambda_range_refusal(AdvancedSettings()) is None

    def test_the_floor_and_every_finite_value_above_it(self):
        for value in ACCEPTED:
            assert _why(value) is None, value

    def test_an_integer_passes(self):
        assert _why(0) is None
        assert _why(-1) is None
        assert _why(-2).code == CODE

    def test_max_lambda_does_not_change_the_verdict(self):
        for max_lambda in (-3.0, -1.5, 0.0, 1.5, 6.0, 100.0, math.nan,
                           math.inf, -math.inf):
            for value in ACCEPTED:
                assert _why(value, max_lambda) is None, (value, max_lambda)
            for value in REFUSED:
                assert _why(value, max_lambda).code == CODE, (value,
                                                              max_lambda)

    def test_the_settings_are_read_never_changed(self):
        from ogr_core.project.rules import lambda_range_refusal
        for value in ACCEPTED + REFUSED:
            a = _advanced(value)
            before = dict(vars(a))
            lambda_range_refusal(a)
            after = dict(vars(a))
            assert before.keys() == after.keys(), value
            for k in before:
                x, y = before[k], after[k]
                assert x is y or x == y, (value, k)

    def test_on_the_demo_project(self):
        from ogr_core.project.demo import build_demo_project
        from ogr_core.project.rules import lambda_range_refusal
        p = build_demo_project()
        assert lambda_range_refusal(p.settings.advanced) is None
        p.settings.advanced.min_lambda = -3.0
        assert lambda_range_refusal(p.settings.advanced).code == CODE


class TestTheMessage:

    def test_it_carries_its_code_its_value_and_the_floor(self):
        from ogr_core.project import messages as M
        why = _why(-3.0)
        assert why.message.code == M.MIN_LAMBDA_BELOW_FLOOR
        assert why.message.code == "rule.min_lambda_below_floor"
        assert why.message.args == {"value": -3.0, "floor": -1.5}
        assert why.message == (
            "The minimum λ must be a finite number of at least -1.5, the "
            "lowest λ the interslice-force search of Spencer and GLE can "
            "reach (a lower value would change nothing); got -3.0.")

    def test_a_value_just_below_the_floor_is_not_printed_as_the_floor(self):
        # ``{value:g}`` would print -1.5000001 as -1.5, and the sentence
        # would refuse the floor it asks for
        assert _why(-1.5000001).message.endswith("got -1.5000001.")

    def test_nan_infinities_and_text_say_what_was_given(self):
        assert _why(math.nan).message.endswith("got nan.")
        assert _why(math.inf).message.endswith("got inf.")
        assert _why(-math.inf).message.endswith("got -inf.")
        assert _why("abc").message.endswith("got abc.")

    def test_the_code_is_in_the_refusals_table(self):
        from ogr_core.project import messages as M
        spec = M.REFUSALS[M.MIN_LAMBDA_BELOW_FLOOR]
        assert spec.english == (
            "The minimum λ must be a finite number of at least {floor:g}, "
            "the lowest λ the interslice-force search of Spencer and GLE "
            "can reach (a lower value would change nothing); got {value}.")
        assert M.MIN_LAMBDA_BELOW_FLOOR not in M.RULES

    def test_no_cause(self):
        assert _why(-3.0).cause is None


class TestTheFileKeepsWhatItSays:

    def test_a_minus_three_is_read_as_minus_three(self):
        from ogr_core.project.settings import AdvancedSettings
        assert AdvancedSettings.from_dict({"min_lambda": -3.0}).min_lambda \
            == -3.0

    def test_also_in_a_whole_block_of_today(self):
        from dataclasses import asdict
        from ogr_core.project.settings import AdvancedSettings
        data = asdict(AdvancedSettings())
        data["min_lambda"] = -3.0
        assert AdvancedSettings.from_dict(data).min_lambda == -3.0

    def test_and_the_analysis_refuses_what_was_read(self):
        from ogr_core.project.rules import lambda_range_refusal
        from ogr_core.project.settings import AdvancedSettings
        a = AdvancedSettings.from_dict({"min_lambda": -3.0})
        assert lambda_range_refusal(a).code == CODE

    def test_the_migrations_by_presence_answer_as_before(self):
        # control (v0.2.18, D182 of Slip2D): untouched by this version
        from dataclasses import asdict
        from ogr_core.project.settings import AdvancedSettings
        old = AdvancedSettings.from_dict({"min_lambda": -1.25})
        assert old.min_lambda == -0.1          # -1.25 -> -1.5 -> -0.1
        today = asdict(AdvancedSettings())
        today["min_lambda"] = -1.5
        assert AdvancedSettings.from_dict(today).min_lambda == -1.5


class TestTheOtherRulesDoNotMove:

    def test_the_tolerance_rule_answers_as_before(self):
        from ogr_core.project.rules import optimize_tolerance_refusal
        from ogr_core.project.settings import SearchSettings
        s = SearchSettings()
        assert optimize_tolerance_refusal(s) is None
        s.optimize_tolerance = 0.0
        assert (optimize_tolerance_refusal(s).code
                == "optimize_tolerance_not_positive")
