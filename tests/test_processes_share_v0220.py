# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.20 — how many processes a share of the machine buys
(``ogr_core.processes.workers_for_share``).

Moved from OGR Slip2D's ``test_parallel_share_v1540`` (its D137) without
«only the grid search shares out», which stays the program's. The rule, as
Slip2D's ``parallel_cpu_percent`` applies it:

* the share rounds DOWN to a whole process, and never below one: 1 % is
  "as little as possible", not "none";
* it is clamped to 1–100 %;
* a share that is not a number reads as the 50 % default;
* ``maximum`` caps the count, and None caps it only at the machine.

Rule 7: each argument moves the count, and so does the share itself.
"""
from __future__ import annotations

import os


def _w(*args, **kwargs):
    from ogr_core.processes import workers_for_share
    return workers_for_share(*args, **kwargs)


class TestTheRule:
    def test_its_rounding(self):
        assert _w(50, cpu_count=32) == 16
        assert _w(100, cpu_count=4) == 4
        assert _w(30, cpu_count=4) == 1          # 1.2 rounds DOWN
        assert _w(74, cpu_count=4) == 2          # 2.96 rounds DOWN
        assert _w(75, cpu_count=4) == 3

    def test_never_below_one(self):
        assert _w(1, cpu_count=32) == 1
        assert _w(1, cpu_count=1) == 1
        assert _w(0, cpu_count=32) == 1           # clamped to 1 %
        assert _w(-40, cpu_count=32) == 1

    def test_clamped_to_one_hundred(self):
        assert _w(500, cpu_count=4) == 4

    def test_not_a_number_is_the_default(self):
        for bad in ("x", None, "37.5", object(), float("nan"),
                    float("inf"), float("-inf")):
            assert _w(bad, cpu_count=32) == 16, bad

    def test_a_number_written_as_text_is_read(self):
        assert _w("25", cpu_count=32) == 8

    def test_the_maximum(self):
        assert _w(50, cpu_count=32, maximum=8) == 8
        assert _w(100, cpu_count=4, maximum=8) == 4    # below it, untouched
        assert _w(100, cpu_count=32, maximum=0) == 1   # never below one
        assert _w(100, cpu_count=32) == 32             # None: the machine


class TestEachArgumentMovesTheCount:
    """Rule 7."""

    def test_the_share(self):
        got = [_w(p, cpu_count=32) for p in (1, 25, 50, 75, 100)]
        assert got == [1, 8, 16, 24, 32]

    def test_the_machine(self):
        assert [_w(50, cpu_count=n) for n in (2, 8, 32)] == [1, 4, 16]

    def test_the_maximum(self):
        assert [_w(100, cpu_count=32, maximum=m)
                for m in (None, 16, 4)] == [32, 16, 4]

    def test_by_default_it_is_this_machine(self):
        import os as _os
        raw = _os.cpu_count
        _os.cpu_count = lambda: 12
        try:
            assert _w(50) == 6
            _os.cpu_count = lambda: None           # unknown: one processor
            assert _w(100) == 1
        finally:
            _os.cpu_count = raw
        assert _w(100) == max(1, os.cpu_count() or 1)
