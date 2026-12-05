# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.20 — a process pool stops when the run is stopped
(``ogr_core.processes``: ``stoppable_pool``, ``stop_requested``,
``stop_check``, ``discard_pool``, ``wait_or_stop``).

Moved from OGR Slip2D's ``test_cancel_stops_workers_v1399`` (D384) without
its grid: the work here is a function that turns until its pool is stopped
(``_process_targets``). Slip2D measured a Cancel of a split grid at about
34 s before D384 and about 1 s after: the workers had no point at which to
stop, and the parent read the stop only after the next task had finished.

1. **Outside a pool's worker nothing changes:** no event, ``stop_requested``
   is False and ``stop_check`` does nothing.
2. **In a worker the event decides:** ``stop_check`` raises
   ``BatchStopped``, a ``BaseException`` (a calculation's ``except
   Exception`` must not count a stop as one more failed part).
3. **The parent reads the stop while it waits** (``wait_or_stop``): from
   ``should_stop`` and from the thread's ``ogr_core.progress`` watcher;
   whatever ends the wait cancels every pending future and drops the pool;
   without a stop it waits as ``concurrent.futures.wait`` does. Each option
   moves the outcome (rule 7).
4. **A real pool:** every worker gets the event as it starts, and a task
   that would turn for a minute ends within seconds once whoever drops the
   pool sets it, whether it asks ``stop_requested`` or runs inside
   ``watching(stop_check)``. Real processes on every system the CI runs:
   that the event reaches a worker is what a fake pool cannot show.
"""
from __future__ import annotations

import contextlib
import sys
import threading
import time
from concurrent.futures import CancelledError, Future
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))


class _Stop(BaseException):
    """What a window's cancel raises from its watcher: not an
    ``Exception``."""


@contextlib.contextmanager
def _kept_executable():
    """Put multiprocessing's executable back once the pool is closed: a
    ``ProcessPoolExecutor`` may start a worker at any submit."""
    import multiprocessing.spawn as spawn
    exe = spawn.get_executable()
    try:
        yield
    finally:
        spawn.set_executable(exe)


def _later(seconds, fn):
    t = threading.Timer(seconds, fn)
    t.daemon = True
    t.start()
    return t


# ----------------------------------------------------------------------
class TestOutsideAWorkerNothingChanges:
    def test_no_event(self):
        from ogr_core import processes
        assert processes._stop is None
        assert processes.stop_requested() is False
        assert processes.stop_check() is None


class TestInAWorkerTheEventDecides:
    def _with_event(self, fn):
        import threading as th
        from ogr_core import processes
        event = th.Event()
        processes._install_stop(event)
        try:
            return fn(event)
        finally:
            processes._stop = None

    def test_not_set_and_set(self):
        from ogr_core import processes

        def check(event):
            assert processes.stop_requested() is False
            processes.stop_check()
            event.set()
            assert processes.stop_requested() is True
            with pytest.raises(processes.BatchStopped):
                processes.stop_check()
        self._with_event(check)

    def test_a_stop_is_not_an_exception(self):
        from ogr_core.processes import BatchStopped
        assert issubclass(BatchStopped, BaseException)
        assert not issubclass(BatchStopped, Exception)

    def test_through_a_checkpoint(self):
        from ogr_core import processes
        from ogr_core.progress import checkpoint, watching

        def check(event):
            with watching(processes.stop_check):
                checkpoint()
                event.set()
                with pytest.raises(processes.BatchStopped):
                    checkpoint()
        self._with_event(check)


# ----------------------------------------------------------------------
class TestTheParentReadsTheStopWhileItWaits:
    def test_without_a_stop_it_waits_for_the_first(self):
        from ogr_core.processes import wait_or_stop
        a, b = Future(), Future()
        _later(0.1, lambda: a.set_result(1))
        done, not_done = wait_or_stop({a, b}, poll_s=0.01)
        assert done == {a} and not_done == {b}
        assert not b.cancelled()

    def test_nothing_pending(self):
        from ogr_core.processes import wait_or_stop
        assert wait_or_stop(set()) == (set(), set())

    def test_should_stop_ends_it_and_drops_the_pool(self):
        from ogr_core.processes import BatchStopped, wait_or_stop
        a, b = Future(), Future()
        dropped = []
        fail_safe = _later(5.0, lambda: a.set_result(None))
        asked = []

        def should_stop():
            asked.append(1)
            return len(asked) >= 3
        t0 = time.monotonic()
        try:
            with pytest.raises(BatchStopped):
                wait_or_stop([a, b], should_stop=should_stop,
                             drop=lambda: dropped.append(1), poll_s=0.01)
        finally:
            fail_safe.cancel()
        assert time.monotonic() - t0 < 2.0
        assert len(asked) == 3
        assert dropped == [1]
        assert a.cancelled() and b.cancelled()

    def test_without_should_stop_the_same_wait_ends_with_the_result(self):
        """Rule 7: ``should_stop`` is what turned the wait into a stop."""
        from ogr_core.processes import wait_or_stop
        a = Future()
        _later(0.1, lambda: a.set_result(7))
        dropped = []
        done, _ = wait_or_stop([a], should_stop=lambda: False,
                               drop=lambda: dropped.append(1), poll_s=0.01)
        assert done == {a} and a.result() == 7 and dropped == []

    def test_the_watcher_of_the_thread_ends_it(self):
        from ogr_core.processes import wait_or_stop
        from ogr_core.progress import watching
        a = Future()
        dropped = []
        fail_safe = _later(5.0, lambda: a.set_result(None))

        def check():
            raise _Stop()
        try:
            with watching(check), pytest.raises(_Stop):
                wait_or_stop([a], drop=lambda: dropped.append(1),
                             poll_s=0.01)
        finally:
            fail_safe.cancel()
        assert dropped == [1] and a.cancelled()

    def test_without_drop_it_still_cancels(self):
        from ogr_core.processes import BatchStopped, wait_or_stop
        a = Future()
        with pytest.raises(BatchStopped):
            wait_or_stop([a], should_stop=lambda: True, poll_s=0.01)
        assert a.cancelled()

    def test_poll_s_is_how_often_it_asks(self):
        """Rule 7: a shorter cut asks more often in the same wait."""
        from ogr_core.processes import wait_or_stop

        def asks(poll_s):
            a = Future()
            _later(0.3, lambda: a.set_result(None))
            n = []
            wait_or_stop([a], should_stop=lambda: n.append(1) and False,
                         poll_s=poll_s)
            return len(n)
        often, seldom = asks(0.01), asks(1.0)
        assert seldom <= 2 < 5 < often, (often, seldom)


# ----------------------------------------------------------------------
class TestARealPool:
    """Without a console on Windows ``stoppable_pool`` points
    multiprocessing at ``pythonw.exe``: each test puts it back (rule 5)."""

    def test_every_worker_gets_the_event(self):
        import _process_targets as T
        from ogr_core.processes import discard_pool, stoppable_pool
        with _kept_executable():
            pool, stop = stoppable_pool(2)
            try:
                got = list(pool.map(T.worker_state, range(4)))
                assert got == [(True, False)] * 4
                assert list(pool.map(T.square, range(4))) == [0, 1, 4, 9]
            finally:
                discard_pool(pool, stop)

    def _stop_a_minute(self, target):
        from ogr_core.processes import (BatchStopped, discard_pool,
                                        stoppable_pool, wait_or_stop)
        pool, stop = stoppable_pool(2)
        futures = [pool.submit(target, 60.0) for _ in range(2)]
        t0 = time.monotonic()
        try:
            with pytest.raises(BatchStopped):
                while True:
                    wait_or_stop(
                        futures,
                        should_stop=lambda: time.monotonic() - t0 > 1.0,
                        drop=lambda: discard_pool(pool, stop), poll_s=0.05)
        finally:
            if not stop.is_set():
                discard_pool(pool, stop)
        elapsed = time.monotonic() - t0
        outcomes = []
        for f in futures:
            try:
                outcomes.append(f.result(timeout=0)[0])
            except CancelledError:
                outcomes.append("cancelled")
        return elapsed, outcomes

    def test_a_task_that_asks_stops(self):
        import _process_targets as T
        with _kept_executable():
            elapsed, outcomes = self._stop_a_minute(T.spin)
        assert elapsed < 20.0, elapsed
        assert "timeout" not in outcomes, outcomes
        assert "stopped" in outcomes, outcomes

    def test_a_task_at_its_checkpoints_stops(self):
        import _process_targets as T
        with _kept_executable():
            elapsed, outcomes = self._stop_a_minute(T.spin_at_checkpoints)
        assert elapsed < 20.0, elapsed
        assert "timeout" not in outcomes, outcomes
        assert "stopped" in outcomes, outcomes
