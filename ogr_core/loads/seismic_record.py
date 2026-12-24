# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
Earthquake acceleration-time histories.

A :class:`SeismicRecord` is a strong-motion record: a horizontal ground
acceleration sampled at a constant interval. It is the input a Newmark
analysis needs, and the one kind of data this program had no way of
holding — ``SeismicLoad`` stores a single pseudo-static coefficient, and a
coefficient is a summary of a record, not a record.

Two decisions, both deliberate:

* **The samples live INSIDE the project file.** A record kept as a path to
  a file somewhere else is the trap this program already paid for once
  with finite-element seepage fields, which were not serialised until
  v0.1.78 and were silently analysed as ``u = 0`` when they were missing.
  A record of 5000 samples costs of the order of 60 kB of JSON; a wrong
  displacement costs more.
* **Inside, accelerations are ALWAYS in g.** The unit the user typed is
  converted on the way in and remembered only so the interface can show
  it back. One unit inside means the critical acceleration and the record
  are comparable at the point of use, which is where a forgotten factor
  of 981 would hide.

Author: Samuel Sáez López (UPCT)
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from fractions import Fraction
from typing import Optional
from uuid import uuid4

# v0.1.436 (D415) -- the name a record is born with, imported and not
# copied: the interface tells it from a name the user gave by this constant
from ..naming import DEFAULT_RECORD_NAME

__all__ = [
    "AccelerationUnit",
    "MAX_RESAMPLED_SAMPLES",
    "SeismicRecord",
    "STANDARD_GRAVITY_CM_S2",
    "parse_record_text",
]

# Standard gravity, in cm/s². Written out rather than derived from 9.81
# because the published algorithm this program follows converts a critical
# acceleration given in g with exactly this factor — see
# ``ogr_slip2d.newmark``, which cites Jibson (1993).
STANDARD_GRAVITY_CM_S2 = 980.665

#: The most samples resampling an irregular record may make (OGR Core
#: 0.2.35, D515). The common step of times written with five decimals can be
#: 1e-5 s, and 40 s of it are four million samples: some 87 MB of JSON, for
#: accelerations nobody measured. The limit holds 200 s at 1 ms, finer and
#: longer than strong-motion records are sampled, in about 4 MB of project
#: file. It bounds what this module MAKES: a file already uniform is read
#: whatever its length.
MAX_RESAMPLED_SAMPLES = 200_000

#: How many units of its last written digit a step must measure for uneven
#: times to be read as a uniform series that was rounded. Below it the two
#: cannot be told apart (0, 0.1, 0.3 is also 0.14 s rounded), and the times
#: are taken as written.
_ROUNDED_STEP_UNITS = 10


class AccelerationUnit(Enum):
    """How the numbers in an imported file are to be read."""

    G = "g"
    CM_S2 = "cm/s2"
    M_S2 = "m/s2"

    @property
    def per_g(self) -> float:
        """Divisor that turns a value in this unit into a value in g."""
        if self is AccelerationUnit.G:
            return 1.0
        if self is AccelerationUnit.CM_S2:
            return STANDARD_GRAVITY_CM_S2
        return STANDARD_GRAVITY_CM_S2 / 100.0


# ----------------------------------------------------------------------
@dataclass
class SeismicRecord:
    """One acceleration-time history, sampled at a constant interval.

    ``accelerations`` are in **g** and ``dt`` in seconds. A record with
    fewer than two samples has no duration and is refused by
    :meth:`is_usable` rather than silently integrating to zero.

    ``source_unit`` is what the file said; it does not change the stored
    numbers and exists only so the interface can report where they came
    from.
    """

    name: str = DEFAULT_RECORD_NAME
    dt: float = 0.02
    accelerations: list[float] = field(default_factory=list)
    source_unit: AccelerationUnit = AccelerationUnit.G
    source_file: str = ""
    id: str = field(default_factory=lambda: uuid4().hex)

    # ------------------------------------------------------------------
    @property
    def pga(self) -> float:
        """Peak ground acceleration, in g, as an absolute value."""
        if not self.accelerations:
            return 0.0
        return max(abs(a) for a in self.accelerations)

    @property
    def duration(self) -> float:
        """Length of the record in seconds.

        ``(n - 1) * dt`` and not ``n * dt``: the samples are the ends of
        the intervals, so n samples span n-1 of them. The difference is
        one step, the same size as the discretisation error the
        integrator already carries, so getting it wrong here would be
        invisible to every test that does not check the duration itself.
        """
        n = len(self.accelerations)
        return (n - 1) * self.dt if n > 1 else 0.0

    def is_usable(self) -> bool:
        return (len(self.accelerations) > 1 and self.dt > 0.0
                and all(math.isfinite(a) for a in self.accelerations))

    # ------------------------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "dt": self.dt,
            # Stored in g, which is what they are in memory. The key says
            # so, so that a file cannot be read back under another unit.
            "accelerations_g": list(self.accelerations),
            "source_unit": self.source_unit.value,
            "source_file": self.source_file,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "SeismicRecord":
        # OGR Core 0.2.11 (D429) -- a unit this build does not know is
        # refused by its code: it was read as g, said nowhere. Without the
        # key, the record is in g, as it always was.
        from ..file_messages import read_enum
        unit = read_enum(AccelerationUnit, data.get("source_unit", "g"))
        rec = cls(
            name=data.get("name", DEFAULT_RECORD_NAME),
            dt=float(data.get("dt", 0.02)),
            accelerations=[float(a)
                           for a in data.get("accelerations_g", [])],
            source_unit=unit,
            source_file=data.get("source_file", ""),
        )
        if data.get("id"):
            rec.id = data["id"]
        return rec


# ----------------------------------------------------------------------
def _as_written(word: str) -> Decimal:
    """The number ``word`` with the digits it was written with.

    An exponent no float has (``0e999999999``) is read as the float: it says
    nothing of the time, and an integer with that many digits never ends.
    """
    d = Decimal(word)
    if abs(d.as_tuple().exponent) > 400:
        d = Decimal(repr(float(word)))
    return d


def _is_uniform_within(times: list, half: list) -> bool:
    """Whether a uniform series ``a + i s`` passes within ``half[i]`` of
    every ``times[i]`` (integers).

    For a step ``s`` the series exists when the largest ``times[i] - half[i]
    - i s`` is not above the smallest ``times[j] + half[j] - j s``. That
    difference is convex in ``s``, so Newton's method from a step that is
    certainly not too long reaches the first step that fits, or shows there
    is none. In integers, with ``s = p / q``: no tolerance of its own.
    """
    n = len(times)
    lo = [t - h for t, h in zip(times, half)]
    hi = [t + h for t, h in zip(times, half)]
    p, q = lo[-1] - hi[0], n - 1
    while True:
        low = [v * q - i * p for i, v in enumerate(lo)]
        high = [v * q - i * p for i, v in enumerate(hi)]
        top, bottom = max(low), min(high)
        if top <= bottom:
            return True
        i = low.index(top)
        j = n - 1 - high[::-1].index(bottom)
        if i <= j:
            return False        # a longer step does not bring them closer
        p, q = lo[i] - hi[j], i - j


def _rounded_uniform_step(written: list) -> Optional[float]:
    """The mean step of ``written`` when its times are a uniform series that
    was only rounded on writing, or ``None``.

    Rounded means that some uniform series passes within half a unit of the
    last digit of every time. Which digit is the last one depends on how the
    column was written, and trailing zeros may have been dropped («0.05» for
    0.0500), so it is read from the whole column: the same number of decimals
    in all of it, or, as in the E format, the same number of significant
    digits.
    """
    exps = [d.as_tuple().exponent for d in written]
    figures = max(len(d.as_tuple().digits) for d in written if d)
    # the power of ten of each time's last digit; None for a zero written
    # with significant digits, which is exact
    layouts = ([min(exps)] * len(written),
               [d.adjusted() - figures + 1 if d else None for d in written])
    values = [Fraction(d) for d in written]
    mean = (values[-1] - values[0]) / (len(values) - 1)
    for powers in layouts:
        known = [e for e in powers if e is not None]
        if mean < _ROUNDED_STEP_UNITS * Fraction(10) ** max(known):
            continue
        tick = Fraction(10) ** min(min(known), min(exps)) / 2
        times = [int(v / tick) for v in values]
        half = [0 if e is None else int(Fraction(10) ** e / tick) // 2
                for e in powers]
        if _is_uniform_within(times, half):
            return float(mean)
    return None


def _common_step(written: list) -> tuple:
    """``(step, at)``: the largest step that divides every interval of
    ``written``, exact, and which sample of it each time is. In integers of
    the last decimal written, not in floats, where 0.03 - 0.01 is not 0.02."""
    unit = Fraction(10) ** min(d.as_tuple().exponent for d in written)
    ticks = [int(Fraction(d) / unit) for d in written]
    each = math.gcd(*(b - a for a, b in zip(ticks, ticks[1:])))
    return each * unit, [(t - ticks[0]) // each for t in ticks]


def _interpolated(accel: list, at: list) -> list:
    """``accel``, whose values are the samples ``at`` of the resampled
    record, with the ones between them on the straight line. The samples of
    the file are copied, not computed."""
    out = [accel[0]]
    for k in range(1, len(at)):
        n = at[k] - at[k - 1]
        a, b = accel[k - 1], accel[k]
        out.extend(a + (b - a) * (i / n) for i in range(1, n))
        out.append(b)
    return out


def parse_record_text(text: str, unit: AccelerationUnit,
                      dt: Optional[float] = None) -> tuple:
    """Read a strong-motion record from plain text.

    Returns ``(accelerations_in_g, dt, note)``.

    The two layouts are the two that Jibson (1993) names for the input of
    a Newmark integration program: **successive pairs of time and
    acceleration**, and **a single string of acceleration values sampled
    at a constant time interval**. Which one a file is, is decided by how
    many numbers its first data line holds, not by an option the user has
    to get right.

    Blank lines and anything that does not parse as a number are skipped:
    strong-motion files carry headers, and refusing a file because of its
    header would send the user to a text editor for no reason. A file
    whose numbers are all header then produces an empty record, and that
    is what :meth:`SeismicRecord.is_usable` is for.

    With paired data every interval has to grow, or the file is refused.
    The integrator of Wilson and Keefer (1983) assumes a constant step, so
    a record that is not uniformly sampled is resampled, and the note says
    so with its numbers (OGR Core 0.2.35, D515 of OGR Slip2D). Until then
    the first interval was used for all of them, because resampling «would
    be inventing data»; but that changed the motion more, its duration
    included, and said only that the step was not constant. The new step is
    the largest one that divides every interval, so no sample of the file is
    lost or moved, and the values between two of them lie on the straight
    line between them. Times that are a uniform series rounded when it was
    written (1/60 s as 0.0167, 0.0333, 0.05) are uniform, with the mean
    step, and are not resampled.

    Reference: Jibson, R.W. (1993), Predicting earthquake-induced
    landslide displacements using Newmark sliding block analysis,
    Transportation Research Record 1411, 9-17.
    """
    rows: list[list[float]] = []
    first: list[str] = []       # the first number of each row, as written
    for raw in text.splitlines():
        line = raw.strip().replace(",", " ")
        if not line or line[0] in "#;%":
            continue
        try:
            words = line.split()
            nums = [float(p) for p in words]
        except ValueError:
            continue
        if nums:
            rows.append(nums)
            first.append(words[0])
    # v0.1.434 (D412) -- each note carries its code: the English is the one
    # it was, and the dialog says it in the reader's language
    from .messages import (NEEDS_INTERVAL, NO_COMMON_STEP, NO_NUMERIC_DATA,
                           STEP_NOT_CONSTANT, TIME_NOT_INCREASING,
                           TOO_FEW_SAMPLES, seismic_note)
    div = unit.per_g
    if not rows:
        return [], (dt or 0.0), seismic_note(NO_NUMERIC_DATA)

    note = ""
    if len(rows[0]) >= 2:
        pairs = [r for r in rows if len(r) >= 2]
        if len(pairs) < 2:
            return [], (dt or 0.0), seismic_note(TOO_FEW_SAMPLES)
        times = [r[0] for r in pairs]
        accel = [r[1] / div for r in pairs]
        if not (all(math.isfinite(t) for t in times)
                and all(b > a for a, b in zip(times, times[1:]))):
            return [], (dt or 0.0), seismic_note(TIME_NOT_INCREASING)
        step = times[1] - times[0]
        spread = max(abs((times[i + 1] - times[i]) - step)
                     for i in range(len(times) - 1))
        if spread > 1e-6 * step:
            written = [_as_written(w) for w, r in zip(first, rows)
                       if len(r) >= 2]
            mean = _rounded_uniform_step(written)
            if mean is not None:
                return accel, mean, note
            common, at = _common_step(written)
            step, made = float(common), at[-1] + 1
            if made > max(MAX_RESAMPLED_SAMPLES, len(accel)):
                return [], (dt or 0.0), seismic_note(
                    NO_COMMON_STEP, step=step, made=made,
                    limit=MAX_RESAMPLED_SAMPLES)
            if made > len(accel):
                note = seismic_note(
                    STEP_NOT_CONSTANT, step=step, read=len(accel), made=made,
                    duration=float(common * at[-1]))
                accel = _interpolated(accel, at)
    else:
        # One number per line: the interval has to come from outside.
        accel = [r[0] / div for r in rows]
        if dt is None or dt <= 0:
            return [], 0.0, seismic_note(NEEDS_INTERVAL)
        step = dt

    return accel, step, note
