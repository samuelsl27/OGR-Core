# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.16 — the tolerance of Optimize Surfaces has one rule, in the core
(OGR Slip2D, its D261).

The Monte Carlo walk of Optimize Surfaces stops when the factor of safety of
a pass differs from the mean of the last five by less than
``search.optimize_tolerance``. With 0, a negative value or NaN that never
happens; on Slip2D's example slope, with the flat start (10,25)-(35,15) and
the concave ceiling at 0, the walk did not end (``timeout 30`` killed it).
Slip2D 0.1.527 stopped it on its side, but three doors said three things:
its dialog does not go below 1e-9, its API refused ≤ 0 and NaN with a bound
of its own, and a hand-written ``.ogr`` or a script was taken without a word.

Here: ``optimize_tolerance_refusal`` refuses 0, −1, NaN, ±inf and what is
not a number, with a stable code and a message from the catalogue; the
default (1e-9) and every finite value above 0 pass, and the settings are
read, never changed. The control: ``optimize_technique_refusal`` answers as
before.
"""
from __future__ import annotations

import math


def _settings(value):
    from ogr_core.project.settings import SearchSettings
    s = SearchSettings()
    s.optimize_tolerance = value
    return s


def _why(value):
    from ogr_core.project.rules import optimize_tolerance_refusal
    return optimize_tolerance_refusal(_settings(value))


REFUSED = (0.0, -0.0, -1.0, -1e-9, math.nan, math.inf, -math.inf)
ACCEPTED = (1e-9, 1.0, 5e-324, 0.01, 1e300)


class TestWhatIsRefused:

    def test_zero_negative_nan_and_both_infinities(self):
        for value in REFUSED:
            why = _why(value)
            assert why is not None, value
            assert why.code == "optimize_tolerance_not_positive", value

    def test_nan_is_refused_although_it_is_not_below_zero(self):
        # the identity the rule rests on: NaN compares false with everything,
        # so ``v <= 0`` lets it through and ``not (v > 0)`` does not
        nan = math.nan
        assert not (nan <= 0.0) and not (nan > 0.0)
        assert _why(nan) is not None

    def test_what_is_not_a_number(self):
        for value in ("abc", None, [1e-9]):
            why = _why(value)
            assert why is not None, value
            assert why.code == "optimize_tolerance_not_positive", value

    def test_a_number_written_as_text_is_read_as_its_number(self):
        # as ``seismic_coefficient_refusal`` reads its values
        assert _why("1e-9") is None
        assert _why("0").code == "optimize_tolerance_not_positive"


class TestWhatPasses:

    def test_the_default_passes(self):
        from ogr_core.project.rules import optimize_tolerance_refusal
        from ogr_core.project.settings import SearchSettings
        s = SearchSettings()
        assert s.optimize_tolerance == 1e-9
        assert optimize_tolerance_refusal(s) is None

    def test_every_finite_value_above_zero(self):
        for value in ACCEPTED:
            assert _why(value) is None, value

    def test_an_integer_passes(self):
        assert _why(1) is None
        assert _why(0).code == "optimize_tolerance_not_positive"

    def test_the_settings_are_read_never_changed(self):
        from ogr_core.project.rules import optimize_tolerance_refusal
        for value in ACCEPTED + REFUSED:
            s = _settings(value)
            before = dict(vars(s))
            optimize_tolerance_refusal(s)
            after = dict(vars(s))
            assert before.keys() == after.keys(), value
            for k in before:
                a, b = before[k], after[k]
                assert a is b or a == b, (value, k)

    def test_on_the_demo_project(self):
        from ogr_core.project.demo import build_demo_project
        from ogr_core.project.rules import optimize_tolerance_refusal
        p = build_demo_project()
        assert optimize_tolerance_refusal(p.settings.search) is None
        p.settings.search.optimize_tolerance = 0.0
        assert optimize_tolerance_refusal(p.settings.search) is not None


class TestTheMessage:

    def test_it_carries_its_code_and_its_value(self):
        from ogr_core.project import messages as M
        why = _why(-1.0)
        assert why.message.code == M.OPTIMIZE_TOLERANCE_NOT_POSITIVE
        assert why.message.code == "rule.optimize_tolerance_not_positive"
        assert why.message.args == {"value": -1.0}
        assert why.message == ("The Optimize Surfaces tolerance must be a "
                               "positive number, got -1.0.")

    def test_nan_and_text_say_what_was_given(self):
        assert _why(math.nan).message.endswith("got nan.")
        assert _why(math.inf).message.endswith("got inf.")
        assert _why("abc").message.endswith("got abc.")

    def test_the_code_is_in_the_refusals_table(self):
        from ogr_core.project import messages as M
        spec = M.REFUSALS[M.OPTIMIZE_TOLERANCE_NOT_POSITIVE]
        assert spec.english == ("The Optimize Surfaces tolerance must be a "
                                "positive number, got {value}.")

    def test_no_cause(self):
        assert _why(0.0).cause is None


class TestTheOtherRulesDoNotMove:

    def test_the_technique_rule_answers_as_before(self):
        from ogr_core.project.rules import optimize_technique_refusal
        from ogr_core.project.settings import SearchSettings
        s = SearchSettings()
        assert optimize_technique_refusal(s) is None
        s.optimize_tolerance = 0.0      # the tolerance is not its business
        assert optimize_technique_refusal(s) is None
        s.optimize_technique = "future_technique"
        why = optimize_technique_refusal(s)
        assert why.code == "optimize_technique_unknown"
        assert why.message == (
            "Unknown optimisation technique 'future_technique': it has to be "
            "one of monte_carlo, surface_altering.")
