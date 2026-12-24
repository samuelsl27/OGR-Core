# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.35 — a strong-motion record of irregular step is resampled, and the note
says so (OGR Slip2D, its D515, the owner's decision of 2026-12-24).

``parse_record_text`` took the first interval for all of them: times 0, 0.01,
0.03, 0.04, 0.07 came out as five samples every 0.01 s, a record of 0.04 s
instead of 0.07, and a time that went back was accepted.

The references are identities: a record that is linear between the samples a
file keeps is recovered from that file; every sample of a file is in the
record, at its time; and a uniform file is read as it always was.
"""
from __future__ import annotations

import random
from fractions import Fraction

import pytest


def _approx(value, **tol):
    """``pytest.approx``, which this suite's runner has for numbers only, of
    each number of a list or a tuple."""
    if isinstance(value, (list, tuple)):
        return type(value)(pytest.approx(v, **tol) for v in value)
    return pytest.approx(value, **tol)


def _read(times, accel, unit=None, dt=None):
    from ogr_core.loads import AccelerationUnit, parse_record_text
    text = "\n".join(f"{t} {a!r}" for t, a in zip(times, accel))
    return parse_record_text(text, unit or AccelerationUnit.G, dt=dt)


def _code(note):
    return getattr(note, "code", None)


class TestTheThreeCasesOfTheRequest:
    def test_an_irregular_step_keeps_the_duration(self):
        from ogr_core.loads import messages as M
        acc, dt, note = _read(["0", "0.01", "0.03", "0.04", "0.07"],
                              [0.0, 0.01, -0.02, 0.015, 0.0])
        assert dt == 0.01
        # by hand: 0.02, 0.05 and 0.06 s are on the lines between samples
        assert acc == _approx(
            [0.0, 0.01, -0.005, -0.02, 0.015, 0.010, 0.005, 0.0], abs=1e-15)
        assert _code(note) == M.STEP_NOT_CONSTANT
        assert note.args == {"step": 0.01, "read": 5, "made": 8,
                             "duration": 0.07}
        assert str(note) == (
            "The time step is not constant: resampled every 0.01 s by linear "
            "interpolation (5 samples read, 8 made, 0.07 s).")

    def test_a_time_that_does_not_grow_is_refused_wherever_it_is(self):
        from ogr_core.loads import messages as M
        for times in (["0", "0.01", "0.005"], ["0", "0.01", "0.02", "0.02"],
                      ["0", "0"], ["1", "0"], ["0", "0.01", "nan"],
                      ["0", "0.01", "inf"]):
            acc, _dt, note = _read(times, [0.1] * len(times))
            assert acc == [] and _code(note) == M.TIME_NOT_INCREASING, times

    def test_times_that_are_only_rounded_are_uniform(self):
        a = [0.1, 0.2, 0.3, 0.4, 0.5]
        acc, dt, note = _read(["0", "0.0167", "0.0333", "0.05", "0.0667"], a)
        assert acc == a and note == ""
        assert dt == _approx(0.0667 / 4, rel=1e-15)


class TestRounded:
    def test_any_length_and_the_two_ways_of_writing(self):
        """k/60, k/120 and k/30 s written with decimals or with significant
        digits, with and without their trailing zeros."""
        for den in (30, 60, 120):
            for n in (3, 4, 5, 7, 50, 333, 1200):
                a = [float(i) for i in range(n)]
                for how in ("{:.4f}", "{:.5f}", "{:.4E}", "{:.6g}"):
                    times = [how.format(k / den) for k in range(n)]
                    acc, dt, note = _read(times, a)
                    assert (acc, note) == (a, ""), (den, n, how)
                    span = Fraction(times[-1]) - Fraction(times[0])
                    assert dt == _approx(float(span / (n - 1)),
                                               rel=1e-5), (den, n, how)

    def test_a_half_is_rounded_too(self):
        """0.0125 s in three decimals: every other time is half a unit off."""
        times = [f"{k * 0.0125:.3f}" for k in range(9)]
        acc, dt, note = _read(times, [0.0] * 9)
        assert (len(acc), note) == (9, "") and dt == _approx(0.0125)

    def test_one_time_out_of_the_rounding_is_not(self):
        times = [f"{k / 60:.4f}" for k in range(40)]
        times[20] = "0.3335"                    # 20/60 is 0.3333
        acc, dt, note = _read(times, [0.0] * 40)
        assert dt == _approx(1e-4) and note.args["made"] == 6501

    def test_too_coarse_to_tell_is_taken_as_written(self):
        """0, 0.1, 0.3 is also 0.14 s rounded to one decimal."""
        acc, dt, note = _read(["0", "0.1", "0.3"], [1.0, 2.0, 4.0])
        assert dt == 0.1 and note.args["duration"] == 0.3
        assert acc == _approx([1.0, 2.0, 3.0, 4.0])

    def test_the_series_exists_exactly_when_the_pairs_allow_it(self):
        """Against the closed condition: a step fits when it is between the
        bounds that every pair of times sets."""
        from ogr_core.loads.seismic_record import _is_uniform_within
        rng = random.Random(515)
        seen = set()
        for _ in range(3000):
            n = rng.randint(2, 9)
            s = rng.randint(3, 40)
            t = [i * s + rng.randint(-2, 2) for i in range(n)]
            h = [rng.randint(0, 2) for _ in range(n)]
            pairs = [(i, j) for i in range(n) for j in range(i)]
            low = max(Fraction(t[i] - h[i] - t[j] - h[j], i - j)
                      for i, j in pairs)
            high = min(Fraction(t[i] + h[i] - t[j] + h[j], i - j)
                       for i, j in pairs)
            assert _is_uniform_within(t, h) == (low <= high), (t, h)
            seen.add(low <= high)
        assert seen == {True, False}


class TestResampled:
    def test_the_points_on_a_line_come_back(self):
        """A uniform record, linear between some of its samples; the file
        keeps only those, and the record comes back sample by sample."""
        rng = random.Random(2026)
        for _ in range(40):
            n = rng.randint(30, 400)
            keep = sorted({0, 1, n - 1} | set(rng.sample(range(n), n // 3)))
            at = {k: rng.uniform(-0.5, 0.5) for k in keep}
            full = []
            for a, b in zip(keep, keep[1:]):
                full += [at[a] + (at[b] - at[a]) * (k - a) / (b - a)
                         for k in range(a, b)]
            full.append(at[n - 1])
            acc, dt, note = _read([f"{k * 5 / 1000:.3f}" for k in keep],
                                  [at[k] for k in keep])
            assert dt == 0.005 and len(acc) == n
            assert acc == _approx(full, abs=1e-14)
            assert note.args["read"] == len(keep)

    def test_every_sample_of_the_file_is_there_at_its_time(self):
        """Exactly, and so are the peak and the duration; the times do not
        start at zero and are written with several decimals."""
        from ogr_core.loads import SeismicRecord
        rng = random.Random(7)
        ticks, t = [], 1234
        for _ in range(300):
            ticks.append(t)
            t += rng.choice((2, 4, 6, 10))
        a = [rng.uniform(-1, 1) for _ in ticks]
        times = [str(k / 1000) for k in ticks]      # «1.24» beside «1.234»
        acc, dt, note = _read(times, a)
        assert dt == 0.002
        for k, v in zip(ticks, a):
            assert acc[(k - ticks[0]) // 2] == v
        rec = SeismicRecord(dt=dt, accelerations=acc)
        assert rec.pga == max(map(abs, a))
        assert rec.duration == _approx((ticks[-1] - ticks[0]) / 1000)
        assert note.args["duration"] == _approx(rec.duration)

    def test_the_unit_is_converted_once(self):
        from ogr_core.loads import AccelerationUnit
        acc, _dt, _note = _read(["0", "0.01", "0.03"],
                                [980.665, 0.0, 1961.33],
                                AccelerationUnit.CM_S2)
        assert acc == _approx([1.0, 0.0, 1.0, 2.0])


class TestTheLimit:
    def test_without_a_reasonable_step_it_is_refused(self):
        """40 s with five decimals whose only common step is 1e-5 s."""
        from ogr_core.loads import MAX_RESAMPLED_SAMPLES
        from ogr_core.loads import messages as M
        acc, _dt, note = _read(["0", "0.01001", "20", "40"], [0.0] * 4)
        assert acc == [] and _code(note) == M.NO_COMMON_STEP
        assert note.args == {"step": 1e-5, "made": 4_000_001,
                             "limit": MAX_RESAMPLED_SAMPLES}
        assert str(note) == (
            "no reasonable common time step: every 1e-05 s it would take "
            "4000001 samples, and the limit is 200000")

    def test_it_is_the_number_of_samples_made(self):
        from ogr_core.loads import MAX_RESAMPLED_SAMPLES as TOP
        for last, fits in ((TOP - 1, True), (TOP, False)):
            acc, _dt, note = _read(["0", "0.001", f"{last / 1000:.3f}"],
                                   [0.0] * 3)
            assert len(acc) == (TOP if fits else 0)
            assert note.args["made"] == last + 1

    def test_a_uniform_file_has_no_limit(self):
        from ogr_core.loads import MAX_RESAMPLED_SAMPLES as TOP
        n = TOP + 10
        acc, dt, note = _read([f"{k / 1000:.3f}" for k in range(n)], [0.0] * n)
        assert (len(acc), dt, note) == (n, 0.001, "")

    def test_an_exponent_no_float_has_does_not_hang(self):
        from ogr_core.loads import messages as M
        acc, dt, _note = _read(["0e999999999", "0.01", "0.03"], [0.0] * 3)
        assert (len(acc), dt) == (4, 0.01)
        _a, _dt, note = _read(["1e-999999999", "1e-300", "0.03"], [0.0] * 3)
        assert _code(note) == M.NO_COMMON_STEP


class TestAUniformFileIsReadAsBefore:
    def test_two_columns(self):
        """The step is the first interval, to the last bit, as in 0.2.34."""
        for start in (0, 1000):
            times = [f"{(start + k) / 100:.2f}" for k in range(500)]
            a = [0.001 * (k % 17) for k in range(500)]
            acc, dt, note = _read(times, a)
            assert dt == float(times[1]) - float(times[0])
            assert acc == a and note == "" and type(note) is str

    def test_one_column(self):
        from ogr_core.loads import AccelerationUnit, parse_record_text
        got = parse_record_text("# header\n1\n2\n3\n", AccelerationUnit.G,
                                dt=0.02)
        assert got == ([1.0, 2.0, 3.0], 0.02, "")
