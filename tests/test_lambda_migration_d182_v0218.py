# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.18 — ``AdvancedSettings.from_dict`` migrates the range of λ by the
presence of keys, not by the value alone (OGR Slip2D, its D182; the owner's
decision of 2026-12-03).

Until v0.2.17 a block saved today with max_lambda = 1.5 and
min_lambda = -1.5, values a user may type on purpose, reopened as 6.0 and
-0.1. The keys that date a block, from the history of OGR Slip2D (where the
core lived until its v0.1.473):

    tensile_percent, initial_fos, check_m_alpha    v0.1.74
    parallel_search, parallel_cpu_percent           v0.1.97
    max_base_angle_deg                              v0.1.121

and the defaults of λ: ±1.25 until v0.1.73; ±1.5 from v0.1.74; max 6.0
from v0.1.90; min -0.1 from v0.1.106.

Invariants:

* a complete block of today keeps ±1.5 and ±1.25;
* a block of each era lands on the defaults it would have had, -0.1 / 6.0,
  when it carries the default of its era;
* the two ambiguous windows still migrate (documented in the code);
* a partial block written by hand counts as older than v0.1.74;
* the defaults and the migration of D178 do not move.
"""
from __future__ import annotations

from dataclasses import asdict


def _read(block):
    from ogr_core.project.settings import AdvancedSettings
    return AdvancedSettings.from_dict(block)


def _today(**over):
    from ogr_core.project.settings import AdvancedSettings
    block = asdict(AdvancedSettings())
    block.update(over)
    return block


_V174 = ("tensile_percent", "initial_fos", "check_m_alpha")
_V197 = ("parallel_search", "parallel_cpu_percent")
_V121 = ("max_base_angle_deg",)


def _era(min_lambda, max_lambda, born):
    """A block holding only the keys born up to its era."""
    block = {"min_lambda": min_lambda, "max_lambda": max_lambda,
             "check_tensile_stresses": False, "iterate_steffensen": True}
    defaults = _today()
    for key in born:
        block[key] = defaults[key]
    return block


class TestTodayKeepsWhatWasTyped:
    def test_plus_minus_one_and_a_half(self):
        # 6.0 and -0.1 until v0.2.17
        a = _read(_today(min_lambda=-1.5, max_lambda=1.5))
        assert (a.min_lambda, a.max_lambda) == (-1.5, 1.5)

    def test_plus_minus_one_and_a_quarter(self):
        # -0.1 and 6.0 until v0.2.17, through the chain
        a = _read(_today(min_lambda=-1.25, max_lambda=1.25))
        assert (a.min_lambda, a.max_lambda) == (-1.25, 1.25)

    def test_other_values_untouched(self):
        a = _read(_today(min_lambda=-0.7, max_lambda=3.0))
        assert (a.min_lambda, a.max_lambda) == (-0.7, 3.0)


class TestEachEraMigrates:
    def test_before_v0174(self):
        # ±1.25, the default then: the whole chain, to -0.1 / 6.0
        block = _era(-1.25, 1.25, ())
        block["check_tensile_stresses"] = True
        a = _read(block)
        assert (a.min_lambda, a.max_lambda) == (-0.1, 6.0)
        assert a.check_tensile_stresses is False          # D178

    def test_v0174_to_v0189(self):
        a = _read(_era(-1.5, 1.5, _V174))
        assert (a.min_lambda, a.max_lambda) == (-0.1, 6.0)

    def test_v0190_to_v0196(self):
        # min still the -1.5 of its era; max already 6.0
        a = _read(_era(-1.5, 6.0, _V174))
        assert (a.min_lambda, a.max_lambda) == (-0.1, 6.0)

    def test_v0197_to_v01105(self):
        a = _read(_era(-1.5, 6.0, _V174 + _V197))
        assert (a.min_lambda, a.max_lambda) == (-0.1, 6.0)

    def test_v01106_on(self):
        a = _read(_era(-0.1, 6.0, _V174 + _V197))
        assert (a.min_lambda, a.max_lambda) == (-0.1, 6.0)


class TestTheAmbiguousWindows:
    def test_a_typed_max_of_v0190_to_v0196_still_migrates(self):
        a = _read(_era(-0.1, 1.5, _V174))
        assert a.max_lambda == 6.0

    def test_a_typed_max_of_v0197_on_is_kept(self):
        a = _read(_era(-0.1, 1.5, _V174 + _V197))
        assert a.max_lambda == 1.5

    def test_a_typed_min_of_v01106_to_v01120_still_migrates(self):
        a = _read(_era(-1.5, 6.0, _V174 + _V197))
        assert a.min_lambda == -0.1

    def test_a_typed_min_of_v01121_on_is_kept(self):
        a = _read(_era(-1.5, 6.0, _V174 + _V197 + _V121))
        assert a.min_lambda == -1.5

    def test_one_and_a_quarter_after_v0174_is_kept(self):
        a = _read(_era(-1.25, 1.25, _V174))
        assert (a.min_lambda, a.max_lambda) == (-1.25, 1.25)


class TestWhatDoesNotMove:
    def test_a_partial_block_is_older_than_v0174(self):
        # the blocks of Slip2D's tests/test_lambda_range_v190.py
        assert _read({"max_lambda": 1.5}).max_lambda == 6.0
        assert _read({"min_lambda": -1.5}).min_lambda == -0.1
        assert _read({"max_lambda": 1.25}).max_lambda == 6.0
        assert _read({"min_lambda": -1.25}).min_lambda == -0.1

    def test_the_defaults(self):
        a = _read({})
        assert (a.min_lambda, a.max_lambda) == (-0.1, 6.0)

    def test_a_block_of_today_round_trips(self):
        block = _today()
        assert asdict(_read(block)) == block

    def test_d178_keeps_a_typed_tensile_check(self):
        assert _read(_today(check_tensile_stresses=True)
                     ).check_tensile_stresses is True
