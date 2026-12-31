# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.42 — one task of a pool stops without its pool
(``ogr_core.processes``: ``submit_task``, ``stop_task``), and the count of
workers for the memory grows again and has an answer where the free memory
is not known (``workers_for_memory``: ``alive``, ``unknown``). The three
limits OGR FEM2D reported.

The pools are real, on every system the CI runs: that the flag of ONE task
reaches the worker that runs it, and no other, is what a double cannot show.
"""
from __future__ import annotations

import contextlib
import sys
import tempfile
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _process_targets as W  # noqa: E402

GIB = 1024 ** 3


@contextlib.contextmanager
def _pool(workers):
    import multiprocessing.spawn as spawn
    from ogr_core.processes import discard_pool, stoppable_pool
    exe = spawn.get_executable()
    try:
        pool, stop = stoppable_pool(workers)
        try:
            yield pool
        finally:
            discard_pool(pool, stop)
    finally:
        spawn.set_executable(exe)


def _wait_for(path, timeout=60.0):
    end = time.monotonic() + timeout
    while not Path(path).exists():
        assert time.monotonic() < end, path
        time.sleep(0.01)


class TestOneTask:
    def test_a_running_task_stops_and_the_others_go_on(self):
        from ogr_core.processes import stop_task, submit_task
        with tempfile.TemporaryDirectory() as tmp, _pool(2) as pool:
            a, b = f"{tmp}/a", f"{tmp}/b"
            first = submit_task(pool, W.spin_and_mark, 60.0, a)
            other = submit_task(pool, W.spin_and_mark, 3.0, b)
            _wait_for(a)
            _wait_for(b)
            assert stop_task(first)
            assert first.result(timeout=30)[0] == "stopped"
            assert other.result(timeout=30)[0] == "timeout"
            # and the worker that stopped takes the next task as if nothing
            assert pool.submit(W.square, 5).result(timeout=30) == 25
            assert pool.submit(W.spin, 0.05).result(timeout=30)[0] == "timeout"

    def test_a_queued_one_is_cancelled_and_a_done_one_is_done(self):
        from ogr_core.processes import stop_task, submit_task
        with tempfile.TemporaryDirectory() as tmp, _pool(1) as pool:
            running = submit_task(pool, W.spin_and_mark, 60.0, f"{tmp}/a")
            _wait_for(f"{tmp}/a")
            queued = [submit_task(pool, W.square, k) for k in range(4)]
            assert stop_task(queued[3]) and queued[3].cancelled()
            assert stop_task(running)
            assert running.result(timeout=30)[0] == "stopped"
            assert [q.result(timeout=30) for q in queued[:3]] == [0, 1, 4]
            assert not stop_task(queued[0])

    def test_its_place_is_clean_for_the_next(self):
        """One place only: the task after a stopped one must not find its
        flag set, nor a failed task keep the place."""
        from ogr_core import processes
        from ogr_core.processes import stop_task, submit_task
        kept, processes.TASK_PLACES = processes.TASK_PLACES, 1
        try:
            with tempfile.TemporaryDirectory() as tmp, _pool(1) as pool:
                t = submit_task(pool, W.spin_and_mark, 60.0, f"{tmp}/a")
                _wait_for(f"{tmp}/a")
                with pytest.raises(RuntimeError):
                    submit_task(pool, W.square, 1)
                assert stop_task(t)
                assert t.result(timeout=30)[0] == "stopped"
                for fn, args in ((W.spin, (0.05,)), (W.fail, ()),
                                 (W.spin, (0.05,))):
                    f = self._once_free(pool, fn, *args)
                    if fn is W.fail:
                        with pytest.raises(KeyError):
                            f.result(timeout=30)
                    else:
                        assert f.result(timeout=30)[0] == "timeout"
        finally:
            processes.TASK_PLACES = kept

    @staticmethod
    def _once_free(pool, fn, *args):
        """The place comes back in the pool's thread, just after the result
        does."""
        from ogr_core.processes import submit_task
        end = time.monotonic() + 30
        while True:
            try:
                return submit_task(pool, fn, *args)
            except RuntimeError:
                assert time.monotonic() < end
                time.sleep(0.01)

    def test_the_pools_event_still_stops_it(self):
        from ogr_core.processes import submit_task
        with tempfile.TemporaryDirectory() as tmp:
            t0 = time.monotonic()
            with _pool(1) as pool:
                t = submit_task(pool, W.spin_and_mark, 60.0, f"{tmp}/a")
                _wait_for(f"{tmp}/a")
            assert t.result()[0] == "stopped"
            assert time.monotonic() - t0 < 60.0

    def test_what_is_not_such_a_task_is_refused(self):
        from concurrent.futures import Future, ThreadPoolExecutor
        from ogr_core.processes import stop_task, submit_task
        with ThreadPoolExecutor(1) as other:
            with pytest.raises(ValueError):
                submit_task(other, W.square, 2)
        running = Future()
        running.set_running_or_notify_cancel()
        with pytest.raises(ValueError):
            stop_task(running)


class TestTheCountForTheMemory:
    def _count(self, *args, **kw):
        from ogr_core.processes import workers_for_memory
        return workers_for_memory(*args, reserve=0.0, **kw)

    def test_a_cut_pool_grows_back_when_there_is_room(self):
        """8 asked for, 1 GiB each. With 4 GiB free, 4. Once those 4 are up,
        the same machine has 0 free, and they are still 4 that fit; and when
        another program gives back 3 GiB, 7."""
        assert self._count(8, GIB, available=4 * GIB) == 4
        assert self._count(8, GIB, available=0, alive=4) == 4
        assert self._count(8, GIB, available=3 * GIB, alive=4) == 7
        assert self._count(8, GIB, available=9 * GIB, alive=4) == 8
        # without it the live ones are counted against themselves
        assert self._count(8, GIB, available=3 * GIB) == 3

    def test_where_the_memory_is_not_known(self):
        for unknown_memory in (float("nan"), float("inf"), "?"):
            assert self._count(8, GIB, available=unknown_memory) == 8
            assert self._count(8, GIB, available=unknown_memory,
                               unknown=2) == 2
            assert self._count(1, GIB, available=unknown_memory,
                               unknown=2) == 1
        # known, it does not count
        assert self._count(8, GIB, available=6 * GIB, unknown=2) == 6
