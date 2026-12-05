# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.20 — one process pool for a whole calculation
(``ogr_core.processes.pool_scope``).

Moved from the scope tests of OGR Slip2D's ``test_shared_pool_v1396`` (V17
of its compute audit) and ``test_cancel_stops_workers_v1399`` (D384),
without its grid searches. The pools here record and run nothing: what is
tested is who makes a pool, who closes it, and that its event is set before
it is closed.

1. **Scopes:** a nested scope shares the outer one's pool, and only the
   outermost closes it; an exception leaves no scope behind and the pool
   closed; ``discard`` is idempotent; a pool of another size is made anew;
   ``pooled`` is a scope around a function.
2. **Whoever drops a pool sets its event first:** ``discard_pool`` and a
   scope's ``discard``.
3. **The scope is per thread.**
"""
from __future__ import annotations

import contextlib
import threading


class _Recorder:
    """A process pool that runs nothing and records, at each shutdown,
    ``(event set, cancel_futures)``."""

    made: list = []

    def __init__(self, max_workers=None, initializer=None, initargs=(),
                 mp_context=None):
        self.max_workers = max_workers
        self.initializer = initializer
        self.stop = initargs[0] if initargs else None
        self.shutdowns = []
        _Recorder.made.append(self)

    def shutdown(self, wait=True, cancel_futures=False):
        self.shutdowns.append(
            (None if self.stop is None else self.stop.is_set(),
             cancel_futures))


@contextlib.contextmanager
def _recorded_pools():
    """The recording pool in the place of the real one. Without a console
    on Windows ``stoppable_pool`` also points multiprocessing at
    ``pythonw.exe``; that is put back too (rule 5: the suite's leak list
    does not allow it, each program's does if its tests leave it)."""
    import concurrent.futures as cf
    import multiprocessing.spawn as spawn
    raw = cf.ProcessPoolExecutor
    exe = spawn.get_executable()
    cf.ProcessPoolExecutor = _Recorder
    _Recorder.made = []
    try:
        yield _Recorder.made
    finally:
        cf.ProcessPoolExecutor = raw
        spawn.set_executable(exe)


class TestScopes:
    def test_nested_scopes_share_and_the_outermost_closes(self):
        from ogr_core.processes import current_pool_scope, pool_scope
        with _recorded_pools() as made:
            assert current_pool_scope() is None
            with pool_scope() as outer:
                pool = current_pool_scope().borrow(2)
                with pool_scope():
                    assert current_pool_scope() is outer
                    assert current_pool_scope().borrow(2) is pool
                assert made[0].shutdowns == []
            assert made[0].shutdowns == [(True, True)]
            assert current_pool_scope() is None
        assert len(made) == 1

    def test_an_exception_leaves_no_scope(self):
        from ogr_core.processes import current_pool_scope, pool_scope
        with _recorded_pools() as made:
            try:
                with pool_scope():
                    current_pool_scope().borrow(2)
                    raise ValueError("a calculation that failed")
            except ValueError:
                pass
            assert current_pool_scope() is None
        assert made[0].shutdowns == [(True, True)]

    def test_discard_and_another_size(self):
        from ogr_core.processes import pool_scope
        with _recorded_pools() as made:
            with pool_scope() as scope:
                a = scope.borrow(2)
                assert scope.borrow(2) is a
                b = scope.borrow(3)
                assert b is not a and a.shutdowns == [(True, True)]
                scope.discard()
                scope.discard()
                assert b.shutdowns == [(True, True)]
                c = scope.borrow(3)                  # made anew after it
                assert c is not b
            assert b.shutdowns == [(True, True)], "discarded once"
            assert c.shutdowns == [(True, True)]
        assert [m.max_workers for m in made] == [2, 3, 3]

    def test_a_scope_that_lent_nothing_closes_nothing(self):
        from ogr_core.processes import current_pool_scope, pool_scope
        with _recorded_pools() as made:
            with pool_scope():
                pass
            assert current_pool_scope() is None
        assert made == []

    def test_pooled(self):
        from ogr_core.processes import current_pool_scope, pooled
        seen = []

        @pooled
        def calculation(a, b=0):
            """Two parts that share out."""
            seen.append(current_pool_scope().borrow(2))
            seen.append(current_pool_scope().borrow(2))
            return a + b

        with _recorded_pools() as made:
            assert calculation(1, b=2) == 3
            assert current_pool_scope() is None
        assert calculation.__name__ == "calculation"
        assert calculation.__doc__ == "Two parts that share out."
        assert len(made) == 1 and seen == [made[0], made[0]]
        assert made[0].shutdowns == [(True, True)]


class TestWhoeverDropsAPoolSetsItsEventFirst:
    def test_discard_pool(self):
        from ogr_core.processes import discard_pool, stoppable_pool
        with _recorded_pools() as made:
            pool, stop = stoppable_pool(2)
            assert not stop.is_set()
            discard_pool(pool, stop)
        assert made[0].shutdowns == [(True, True)]

    def test_the_pool_has_the_initializer_that_installs_it(self):
        from ogr_core import processes
        with _recorded_pools() as made:
            pool, stop = processes.stoppable_pool(3)
        assert made[0].initializer is processes._install_stop
        assert made[0].stop is stop and made[0].max_workers == 3

    def test_the_pool_a_scope_lends(self):
        from ogr_core.processes import pool_scope
        with _recorded_pools() as made:
            with pool_scope() as scope:
                scope.borrow(2)
                scope.discard()
                scope.discard()            # idempotent
        assert len(made) == 1
        assert made[0].shutdowns == [(True, True)]


class TestTheScopeIsPerThread:
    def test_another_thread_sees_none(self):
        from ogr_core.processes import current_pool_scope, pool_scope
        seen = []
        with pool_scope():
            t = threading.Thread(target=lambda: seen.append(
                current_pool_scope()))
            t.start()
            t.join()
            assert current_pool_scope() is not None
        assert seen == [None]
