# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
Work for the tests of ``ogr_core.processes`` (v0.2.20).

Not a test file: the tests hand these functions to a real process pool, and
its workers import this module when they unpickle one (a spawned worker
gets this process's ``sys.path``, this folder included).
"""
from __future__ import annotations

import time


def worker_state(_=None):
    """What the worker sees of its pool's stop: ``(installed, requested)``."""
    from ogr_core import processes
    return processes._stop is not None, processes.stop_requested()


def spin(limit_s: float):
    """Turn until the pool's stop is requested or ``limit_s`` passes, and
    say which: ``("stopped" | "timeout", seconds)``."""
    from ogr_core import processes
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit_s:
        if processes.stop_requested():
            return "stopped", time.monotonic() - t0
        time.sleep(0.01)
    return "timeout", time.monotonic() - t0


def spin_at_checkpoints(limit_s: float):
    """:func:`spin` written as a calculation is: it only calls
    ``ogr_core.progress.checkpoint()``, inside ``watching(stop_check)``,
    and the stop comes as :class:`BatchStopped`."""
    from ogr_core import processes
    from ogr_core.progress import checkpoint, watching
    t0 = time.monotonic()
    try:
        with watching(processes.stop_check):
            while time.monotonic() - t0 < limit_s:
                checkpoint()
                time.sleep(0.01)
    except processes.BatchStopped:
        return "stopped", time.monotonic() - t0
    return "timeout", time.monotonic() - t0


def square(x):
    return x * x


def peak_alone():
    """The worker's ``peak_memory()``, having held nothing (v0.2.34)."""
    from ogr_core.processes import peak_memory
    return peak_memory()


def peak_around(nbytes: int):
    """The worker's ``peak_memory()`` before and after it holds ``nbytes``
    of written float64 (v0.2.22): what a worker returns with its task."""
    import numpy as np
    from ogr_core.processes import peak_memory
    before = peak_memory()
    block = np.ones(nbytes // 8)   # written, so committed and resident
    held = float(block.sum())
    del block
    return before, peak_memory(), held


def spin_and_mark(limit_s: float, mark: str):
    """:func:`spin`, leaving the file ``mark`` once it runs (v0.2.42)."""
    with open(mark, "w", encoding="ascii"):
        pass
    return spin(limit_s)


def fail():
    raise KeyError("a task that fails")
