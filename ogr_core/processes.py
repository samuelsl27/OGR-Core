# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
How a program of the suite shares a calculation out across processes
(v0.2.20): how the pool's workers are started, how they stop when the run is
stopped, how one pool serves a whole calculation, and how many workers a
percentage of the machine buys.

Moved from OGR Slip2D's ``ogr_slip2d/processes.py`` (its v0.1.329 to
v0.1.472, as it stood in its commit ``fe5ce99``) and from the rule of its
``search.workers_for_share`` (v0.1.540, D137), without anything of a slope
search: OGR FEM2D shares out the trials of its strength reduction (its spec
009) and needs the same answers, and a rule two programs need lives in the
core. What each program shares out, and when it stays in one process, is
the program's.

**Workers without a window** (Slip2D v0.1.329, D326). On Windows a process
with no console that starts ``python.exe`` children gives each of them a
console window of its own. A program started from a shortcut put three or
four terminals in front of the user when it computed. A job of
``ogr_core.api.jobs`` has no console either (its child is started with
``CREATE_NO_WINDOW``), nor has an MCP server a desktop client starts.
``pythonw.exe``, next to ``python.exe``, is the same interpreter without a
console, so multiprocessing is pointed at it just before a pool is made
(:func:`windowless_children`). With a console (a terminal, the test runner)
the children share it and nothing changes; neither on another system, nor
with faulthandler on (``pythonw.exe`` cannot start with it, v0.2.20), nor in
a frozen build, whose workers start through the executable itself
(``multiprocessing.freeze_support``, which the program calls first thing in
its entry point).

**Inside a virtual environment** (Slip2D v0.1.472, its spec 010). There
``pythonw.exe`` next to ``python.exe`` is not the interpreter but a
LAUNCHER, which starts the base interpreter's own ``pythonw.exe`` with
``__PYVENV_LAUNCHER__`` naming itself. ``multiprocessing`` copes with that
launcher only when it is ``sys.executable`` (bpo-35797); with the venv's
``pythonw.exe`` the pool died (``BrokenProcessPool``). Measured in Slip2D
with a throwaway venv: the venv's ``pythonw.exe`` kills the pool; the base
``pythonw.exe`` alone runs it, but its children are OUTSIDE the venv (the
base ``sys.prefix``) and can compute with another tree; the base one with
``__PYVENV_LAUNCHER__`` naming the venv's runs it, inside the venv. That is
what :func:`pool_context` does, and only while each worker is created
(:func:`_start_in_venv`), not for the whole process: a base ``python.exe``
started later with that variable in the environment also takes itself for
the venv, and a global executable would send any other pool of the process
to the base interpreter without a word.

**A pool that stops** (Slip2D v0.1.399, D384). Each worker receives an event
as it starts (an initializer: the only way a ``multiprocessing.Event``
reaches a pool's worker), and the work it runs asks :func:`stop_requested`
or :func:`stop_check` at the points where it can stop. Whoever drops the
pool sets the event first (:func:`discard_pool`), so a task that is running
ends at its next such point instead of being waited for to its end; Slip2D
measured a Cancel of a split grid at about 34 s before, about 1 s after.
The parent reads the stop while it waits (:func:`wait_or_stop`): from a
``should_stop`` function it is given, as ``JobContext.should_stop`` of a job
of ``ogr_core.api.jobs``, and from the ``ogr_core.progress`` watcher of its
thread.

**One pool for a calculation** (Slip2D v0.1.396, V17 of its compute audit).
Starting a pool of four workers costs about half a second. A calculation
that shares out several parts opens a :class:`pool_scope`, and the parts
inside borrow its pool.

Nothing here computes or changes a number: which process runs a task is all
it decides.

Author: Samuel Sáez López (UPCT)
"""
from __future__ import annotations

import os
import sys
import threading
from multiprocessing import context as _mp_context
from typing import Callable, Optional

#: How often, in seconds, :func:`wait_or_stop` cuts its wait to read the
#: stop (Slip2D's ``_STOP_POLL_S``, v0.1.399).
STOP_POLL_S = 0.25


class BatchStopped(BaseException):
    """The run was stopped: raised in a pool's worker by :func:`stop_check`
    once its pool's event is set, and in the parent by :func:`wait_or_stop`
    once its ``should_stop`` says so.

    A ``BaseException``, as a window's cancel exception is: a calculation
    catches ``Exception`` around a part it cannot evaluate, and a stop must
    not be counted as one more failed part."""


# ----------------------------------------------------------------------
# How many workers

def workers_for_share(percent, cpu_count: Optional[int] = None,
                      maximum: Optional[int] = None) -> int:
    """How many processes a share of ``percent`` of the logical processors
    buys on a machine with ``cpu_count`` of them (this one if None).

    The rule of OGR Slip2D's ``parallel_cpu_percent`` (v0.1.540, D137),
    without its «only the grid search shares out»: which part of its
    calculation a program shares out is the program's decision.

    * The share rounds DOWN to a whole process and is never below one, so
      1 % is "as little as possible", not "none": switching sharing off is
      a separate setting's job, and a percentage that silently meant off
      would be a second way to say the same thing.
    * The share is clamped to 1–100 %.
    * A share that is not a number reads as the 50 % default; so does an
      infinite one, which ``int`` refuses (Slip2D's copy lets that
      ``OverflowError`` through).
    * ``maximum``, when given, caps the count (Slip2D passes its 8); None
      caps it only at ``cpu_count``.
    """
    try:
        pct = int(percent)
    except (TypeError, ValueError, OverflowError):
        pct = 50
    pct = max(1, min(100, pct))
    total = cpu_count if cpu_count is not None else os.cpu_count()
    total = max(1, int(total or 1))
    count = max(1, int(total * pct / 100))
    if maximum is not None:
        count = min(count, max(1, int(maximum)))
    return count


# ----------------------------------------------------------------------
# The stop

#: In a pool's worker, the event its pool sets when the run is stopped;
#: None in every other process, so that work run in this one (a test, a
#: calculation that stays in one process) runs exactly as before.
_stop = None


def _install_stop(event) -> None:
    """The initializer of a :func:`stoppable_pool`: runs once in each
    worker process, as it starts."""
    global _stop
    _stop = event


def stop_requested() -> bool:
    """In a pool's worker, whether its pool's event is set; False in every
    other process."""
    return _stop is not None and _stop.is_set()


def stop_check() -> None:
    """Raise :class:`BatchStopped` once this worker's pool is stopped; do
    nothing otherwise. It is a watcher for ``ogr_core.progress.watching``:
    a worker that runs its work inside ``watching(stop_check)`` stops at
    every ``checkpoint()`` of that work."""
    if stop_requested():
        raise BatchStopped()


def stoppable_pool(workers: int):
    """A process pool and the event that stops its work, ``(pool, event)``.

    The pool's workers start without a window and inside the venv (see the
    module docstring). Whoever drops the pool sets the event first:
    :func:`discard_pool`."""
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor
    windowless_children()
    # Outside a venv without a console, the call is exactly Slip2D's of
    # v0.1.471, without the keyword: passing mp_context=None broke two test
    # doubles of the pool written with its old signature (Slip2D v0.1.472).
    context = pool_context()
    stop = (context or multiprocessing).Event()
    extra = {} if context is None else {"mp_context": context}
    pool = ProcessPoolExecutor(max_workers=workers, initializer=_install_stop,
                               initargs=(stop,), **extra)
    return pool, stop


def discard_pool(pool, stop) -> None:
    """Close ``pool``: set its event ``stop`` first, so that the work that
    is running ends at its next stop point, then drop what is queued and
    wait for what runs."""
    if stop is not None:
        stop.set()
    pool.shutdown(wait=True, cancel_futures=True)


def wait_or_stop(pending, should_stop: Optional[Callable[[], bool]] = None,
                 drop: Optional[Callable[[], None]] = None,
                 poll_s: Optional[float] = None):
    """Wait until at least one of the futures ``pending`` is done and
    return ``(done, not_done)``, as ``concurrent.futures.wait`` with
    ``FIRST_COMPLETED`` does, reading the stop while it waits.

    The wait is cut every ``poll_s`` seconds (:data:`STOP_POLL_S` if None)
    for ``ogr_core.progress.checkpoint()``, whose watcher may raise, and for
    ``should_stop()``, which raises :class:`BatchStopped` when it returns
    true (Slip2D v0.1.399, D384: a wait with no limit read a Cancel only
    after the next task had finished).

    Whatever ends the wait by raising (the stop, a watcher's exception, a
    Ctrl+C), every future of ``pending`` is cancelled first, which drops the
    ones still queued, then ``drop()`` is called (the pool's
    :func:`discard_pool`, or a scope's ``discard``) and the exception goes
    on. The futures are cancelled here, one at a time, and not left to
    ``shutdown(cancel_futures=True)``: in Slip2D (v0.1.372, D368) a
    ``shutdown(wait=False, cancel_futures=True)`` followed by the ``with``
    exit's ``shutdown(wait=True)`` waited for nothing, and the workers ran
    the rest of a cancelled grid in the background."""
    from concurrent.futures import FIRST_COMPLETED, wait
    from .progress import checkpoint
    poll = STOP_POLL_S if poll_s is None else poll_s
    pending = set(pending)
    try:
        while True:
            done, not_done = wait(pending, timeout=poll,
                                  return_when=FIRST_COMPLETED)
            checkpoint()
            if should_stop is not None and should_stop():
                raise BatchStopped()
            if done or not not_done:
                return done, not_done
    except BaseException:
        for f in pending:
            f.cancel()
        if drop is not None:
            drop()
        raise


# ----------------------------------------------------------------------
# Workers without a window, inside the venv

def _in_venv(in_venv: Optional[bool]) -> bool:
    """Whether this process runs in a virtual environment (the argument is
    for the tests)."""
    return (sys.prefix != sys.base_prefix) if in_venv is None else in_venv


def _fault_handler(fault_handler: Optional[bool]) -> bool:
    """Whether the workers of a pool would start with faulthandler on: the
    ``PYTHONFAULTHANDLER`` variable, not empty, which they inherit, or
    ``-X faulthandler``, which multiprocessing passes them (the argument is
    for the tests). A ``faulthandler.enable()`` in this process's code does
    not reach them."""
    if fault_handler is not None:
        return fault_handler
    return (bool(os.environ.get("PYTHONFAULTHANDLER"))
            or "faulthandler" in getattr(sys, "_xoptions", {}))


def child_executable(platform: Optional[str] = None,
                     executable: Optional[str] = None,
                     console: Optional[int] = None,
                     frozen: Optional[bool] = None,
                     base_executable: Optional[str] = None,
                     in_venv: Optional[bool] = None,
                     fault_handler: Optional[bool] = None) -> Optional[str]:
    """The interpreter a pool's workers should start with, or None to leave
    multiprocessing its own. The arguments are for the tests; by default
    they are read from this process.

    In a venv it is the BASE interpreter's ``pythonw.exe`` (next to
    ``sys._base_executable``): the venv's is a launcher that multiprocessing
    cannot use. It is only right together with ``__PYVENV_LAUNCHER__``,
    which :func:`pool_context` sets while it starts each worker; alone, the
    worker would run outside the venv (see the module docstring).

    v0.2.20 -- None too when the workers would start with faulthandler on
    (:func:`_fault_handler`). ``pythonw.exe`` has no ``stderr``, and with
    faulthandler on it does not even start: it exits with code 1 (measured
    with 3.14 here; on the CI, which sets ``PYTHONFAULTHANDLER=1``, every
    windowless pool died with ``BrokenProcessPool``). Its workers then start
    with ``python.exe``: the pool runs, with a console window per worker in
    that rare case, and a crash dump has somewhere to go."""
    platform = sys.platform if platform is None else platform
    if platform != "win32":
        return None
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    if frozen:
        return None
    if console is None:
        import ctypes
        console = ctypes.windll.kernel32.GetConsoleWindow()
    if console:
        return None
    if _fault_handler(fault_handler):
        return None
    if _in_venv(in_venv):
        executable = (getattr(sys, "_base_executable", sys.executable)
                      if base_executable is None else base_executable)
    else:
        executable = sys.executable if executable is None else executable
    candidate = os.path.join(os.path.dirname(executable), "pythonw.exe")
    return candidate if os.path.isfile(candidate) else None


def venv_launcher(executable: Optional[str] = None) -> str:
    """The venv's own ``pythonw.exe``, next to ``sys.executable``: the value
    of ``__PYVENV_LAUNCHER__`` for a worker started with the base one, so
    that it takes the venv's ``sys.prefix`` and site-packages."""
    executable = sys.executable if executable is None else executable
    return os.path.join(os.path.dirname(executable), "pythonw.exe")


def windowless_children(**kwargs) -> Optional[str]:
    """Point multiprocessing at :func:`child_executable` when it names one,
    and return it; None when nothing changed. Cheap, and the same every
    time, so it is called before every pool rather than once at a start
    that some callers never go through.

    In a venv it names the interpreter but changes nothing global: that
    interpreter needs ``__PYVENV_LAUNCHER__`` too, which only the pool's own
    context gives (:func:`pool_context`). Set for the whole process, every
    other pool would start outside the venv."""
    exe = child_executable(**kwargs)
    if exe is not None and not _in_venv(kwargs.get("in_venv")):
        import multiprocessing
        multiprocessing.set_executable(exe)
    return exe


_LAUNCHER = "__PYVENV_LAUNCHER__"
#: Held while a worker is started with the venv's executable and variable,
#: so that two pools starting workers at once do not restore each other's.
_SPAWN_LOCK = threading.Lock()


def _start_in_venv(process_obj, popen=None):
    """Start one worker of a venv pool: the base ``pythonw.exe`` with
    ``__PYVENV_LAUNCHER__`` naming the venv's, both set only while the
    process is created and put back after, whatever happens.

    ``multiprocessing``'s Windows ``Popen`` reads the executable from
    ``multiprocessing.spawn`` and, when it is not ``sys.executable``, gives
    the child this process's environment as it is at that moment; there is
    no other way in. ``popen`` is for the tests."""
    from multiprocessing import spawn
    if popen is None:
        from multiprocessing.popen_spawn_win32 import Popen as popen
    exe = child_executable()
    launcher = venv_launcher()
    with _SPAWN_LOCK:
        saved_exe = spawn.get_executable()
        saved_launcher = os.environ.get(_LAUNCHER)
        try:
            if exe is not None:
                spawn.set_executable(exe)
            if launcher is not None:
                os.environ[_LAUNCHER] = launcher
            return popen(process_obj)
        finally:
            spawn.set_executable(saved_exe)
            if saved_launcher is None:
                os.environ.pop(_LAUNCHER, None)
            else:
                os.environ[_LAUNCHER] = saved_launcher


class _VenvProcess(_mp_context.SpawnProcess):
    """A worker of a venv pool, started by :func:`_start_in_venv`. At
    module level, not local: the process object itself is pickled to the
    worker, which finds its class by name."""

    @staticmethod
    def _Popen(process_obj):  # noqa: N802 (multiprocessing's name)
        return _start_in_venv(process_obj)


class _VenvContext(_mp_context.SpawnContext):
    Process = _VenvProcess


def pool_context(**kwargs):
    """The multiprocessing context a pool is made with: None
    (multiprocessing's default) unless this is a venv without a console on
    Windows, where its workers start through :func:`_start_in_venv`. The
    arguments are :func:`child_executable`'s."""
    if not _in_venv(kwargs.get("in_venv")):
        return None
    if child_executable(**kwargs) is None:
        return None
    return _VenvContext()


# ----------------------------------------------------------------------
# One pool for a calculation

_local = threading.local()


class pool_scope:
    """``with pool_scope(): ...`` — the parts of a calculation this thread
    shares out while inside borrow one process pool, made by the first that
    asks and closed when the scope ends, however it ends (Slip2D v0.1.396,
    V17; a scope per thread, in the pattern of ``ogr_core.progress``).

    A scope opened inside another shares the outer one's pool, and only the
    outermost closes it. With no scope, a part makes and closes its own
    pool. The workers of a borrowed pool stay alive and idle between the
    parts that borrow it.

    The scope caches nothing in the pool: whoever borrows it sends what its
    tasks need with every task, so a borrowed pool computes what a new one
    would."""

    def __enter__(self):
        self._outer = getattr(_local, "scope", None)
        if self._outer is None:
            self._pool = None
            self._workers = None
            self._stop = None
            _local.scope = self
        return self

    def __exit__(self, *exc) -> bool:
        if self._outer is None:
            try:
                self.discard()
            finally:
                _local.scope = None
        return False

    def borrow(self, workers: int):
        """The pool, made now if there is none or it has another size."""
        if self._pool is not None and self._workers != workers:
            self.discard()
        if self._pool is None:
            self._pool, self._stop = stoppable_pool(workers)
            self._workers = workers
        return self._pool

    def discard(self) -> None:
        """Close the pool (:func:`discard_pool`: its event first). The next
        :meth:`borrow` makes a new one. Idempotent: a stopped part and the
        scope's own end both come here, and so does a part that found the
        pool broken."""
        pool, stop = self._pool, self._stop
        self._pool, self._workers, self._stop = None, None, None
        if pool is not None:
            discard_pool(pool, stop)


def current_pool_scope() -> Optional[pool_scope]:
    """The outermost :class:`pool_scope` open on this thread, or None."""
    return getattr(_local, "scope", None)


def pooled(fn):
    """Run ``fn`` inside a :class:`pool_scope`: the mark of a calculation
    that shares out several parts. Name, docstring and signature are
    ``fn``'s."""
    import functools

    @functools.wraps(fn)
    def run_pooled(*args, **kwargs):
        with pool_scope():
            return fn(*args, **kwargs)
    return run_pooled
