# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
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

**As many workers as the memory holds** (v0.2.22, asked for by OGR FEM2D,
its spec 009, part D). A share of the processors says nothing of the
memory: FEM2D's strength reduction on a fine mesh (11 488 six-noded
triangles) took about 2.3 GB per process, and sixteen of them ran past the
memory of the machine (``BrokenProcessPool``). A worker returns
:func:`peak_memory` with its task, and the program cuts the next pool to
what :func:`available_memory` holds (:func:`workers_for_memory`). With
``ctypes`` and the standard library only. On Windows the free memory is the
smaller of the physical memory and the commit charge free, and the peak is
committed memory (:func:`available_memory`).

Nothing here computes or changes a number: which process runs a task is all
it decides.

Author: Samuel Sáez López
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
# How much memory (v0.2.22)

def _read_meminfo(text: str) -> Optional[int]:
    """``MemAvailable`` of a Linux ``/proc/meminfo``, in bytes; None when
    the text has no such line (kernels before 3.14) or it does not read.
    The file gives kibibytes whatever the line's unit says."""
    for line in text.splitlines():
        if line.startswith("MemAvailable:"):
            try:
                return int(line.split()[1]) * 1024
            except (IndexError, ValueError):
                return None
    return None


def _read_vm_stat(text: str) -> Optional[int]:
    """The memory a macOS ``vm_stat`` says is available, in bytes: its free
    pages plus its inactive ones, by the page size of its first line. None
    when any of the three is missing. Speculative pages (read ahead from
    disk, given back when asked) are left out: they would count as free,
    and leaving them out can only make the count of workers smaller."""
    import re
    size = re.search(r"page size of (\d+) bytes", text)
    if size is None:
        return None
    pages = {}
    for line in text.splitlines():
        m = re.match(r"\s*Pages (free|inactive):\s*(\d+)\.?\s*$", line)
        if m:
            pages[m.group(1)] = int(m.group(2))
    if set(pages) != {"free", "inactive"}:
        return None
    return (pages["free"] + pages["inactive"]) * int(size.group(1))


def _windows_memory_status():
    """``GlobalMemoryStatusEx`` of this machine, a ``MEMORYSTATUSEX``; None
    when the call fails. A ``WinDLL`` of its own, so that the types set here
    do not reach ``ctypes.windll``'s, which other code shares."""
    import ctypes
    from ctypes import wintypes

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD),
                    ("dwMemoryLoad", wintypes.DWORD),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    kernel32 = ctypes.WinDLL("kernel32")
    call = kernel32.GlobalMemoryStatusEx
    call.argtypes = [ctypes.POINTER(MEMORYSTATUSEX)]
    call.restype = wintypes.BOOL
    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    return status if call(ctypes.byref(status)) else None


def available_memory(platform: Optional[str] = None) -> Optional[int]:
    """The memory free on this machine now for one more process, in bytes;
    None when it cannot be known. ``platform`` (``sys.platform`` if None)
    is for the tests.

    * Windows: the smaller of ``ullAvailPhys`` (the physical memory free)
      and ``ullAvailPageFile`` (the commit charge still free) of
      ``GlobalMemoryStatusEx``. Windows does not kill a process when the
      physical memory runs out, it pages; what makes an allocation fail is
      the commit limit. Memory committed and never written counts against
      that limit and not against the physical memory: measured on a machine
      of 32 logical processors, ``import numpy`` and ``import scipy`` commit
      about 1.5 GB in a process (a buffer per BLAS thread) and put 58 MB in
      use, and the free commit charge was below the free physical memory
      (23.2 against 27.0 GB). The smaller one keeps off both: a pool that
      would page and a pool that would die.
    * Linux: ``MemAvailable`` of ``/proc/meminfo`` (:func:`_read_meminfo`),
      which counts the caches the kernel would give back.
    * macOS: free plus inactive pages of ``vm_stat`` (:func:`_read_vm_stat`).

    It is the memory free while it is asked: the workers of a pool that is
    alive already hold theirs, and it is not counted here. Ask it before
    the pool is opened, or count those workers back in.
    """
    import subprocess
    platform = sys.platform if platform is None else platform
    try:
        if platform == "win32":
            status = _windows_memory_status()
            if status is None:
                return None
            return int(min(status.ullAvailPhys, status.ullAvailPageFile))
        if platform.startswith("linux"):
            with open("/proc/meminfo", encoding="ascii") as f:
                return _read_meminfo(f.read())
        if platform == "darwin":
            done = subprocess.run(["vm_stat"], capture_output=True,
                                  text=True, timeout=10)
            if done.returncode != 0:
                return None
            return _read_vm_stat(done.stdout)
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return None
    return None


def _maxrss_bytes(maxrss: int, platform: Optional[str] = None) -> int:
    """``ru_maxrss`` in bytes: macOS gives bytes, Linux and the BSDs give
    kibibytes (``getrusage(2)`` of each)."""
    platform = sys.platform if platform is None else platform
    return int(maxrss) if platform == "darwin" else int(maxrss) * 1024


def _read_kib(text: str, *names) -> Optional[int]:
    """The sum, in bytes, of the lines ``names`` of a ``/proc`` text that
    gives kibibytes (``VmHWM:   1000 kB``); None when one is missing."""
    found = {}
    for line in text.splitlines():
        name, _, value = line.partition(":")
        if name in names:
            found[name] = int(value.split()[0]) * 1024
    return sum(found.values()) if len(found) == len(names) else None


def _worker_peak(status: str, rollup: str) -> Optional[int]:
    """The most memory of its OWN a Linux process has held, from its
    ``/proc/self/status`` and ``/proc/self/smaps_rollup``: the private pages
    it has now, plus what it has given back since its peak
    (``VmHWM - VmRSS``).

    The pages it shares are left out, because one more worker does not cost
    them: a forked worker starts with every page of its parent, counted in
    its resident memory and in its peak. One it writes to becomes a private
    copy, and counts."""
    private = _read_kib(rollup, "Private_Clean", "Private_Dirty")
    peak = _read_kib(status, "VmHWM")
    now = _read_kib(status, "VmRSS")
    if private is None or peak is None or now is None:
        return None
    return private + max(0, peak - now)


def _linux_worker_peak() -> Optional[int]:
    """:func:`_worker_peak` of this process; None when it cannot be read (a
    kernel older than 4.14 has no ``smaps_rollup``)."""
    try:
        with open("/proc/self/status", encoding="ascii",
                  errors="replace") as f:
            status = f.read()
        with open("/proc/self/smaps_rollup", encoding="ascii",
                  errors="replace") as f:
            return _worker_peak(status, f.read())
    except (OSError, ValueError, IndexError):
        return None


def _windows_peak_pagefile() -> Optional[int]:
    """``PeakPagefileUsage`` of this process (``GetProcessMemoryInfo``), in
    bytes; None when the call fails."""
    import ctypes
    from ctypes import wintypes

    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t)]

    kernel32 = ctypes.WinDLL("kernel32")
    psapi = ctypes.WinDLL("psapi")
    current = kernel32.GetCurrentProcess
    current.argtypes = []
    current.restype = wintypes.HANDLE
    call = psapi.GetProcessMemoryInfo
    call.argtypes = [wintypes.HANDLE,
                     ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
    call.restype = wintypes.BOOL
    counters = PROCESS_MEMORY_COUNTERS()
    counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
    if not call(current(), ctypes.byref(counters), counters.cb):
        return None
    return int(counters.PeakPagefileUsage)


def peak_memory() -> Optional[int]:
    """The most memory this process has held, in bytes; None when it cannot
    be known. A pool's worker returns it with its task, so that the parent
    learns what one task costs.

    * Windows: ``PeakPagefileUsage`` of ``GetProcessMemoryInfo``, the peak
      of the private memory the process committed, written or not: the
      measure :func:`available_memory` compares with the commit charge.
      It counts the buffers of every BLAS thread (about 1.5 GB with NumPy
      and SciPy on 32 logical processors, about 40 MB with
      ``OPENBLAS_NUM_THREADS=1``).
    * Linux, in a worker: its own pages (:func:`_worker_peak`). It was
      ``ru_maxrss`` until v0.2.33, which there counts the parent too: a
      forked worker shares its pages, and one started by ``exec`` keeps its
      peak. Measured: a worker of 16 MB whose parent had held 2 GiB gave
      2064 MB, so a pool was cut for memory its workers did not take.
    * Other Unix, and any process that is not a worker: ``ru_maxrss`` of
      ``resource.getrusage``, the peak of its resident memory.

    The two are not the same measure, and both are the peak over the whole
    life of the process, not over one task: a worker that has run several
    tasks gives the largest of them, and one that ran a big task gives it
    after a small one. For sizing a pool that errs on the safe side.
    """
    try:
        if sys.platform == "win32":
            return _windows_peak_pagefile()
        if sys.platform.startswith("linux"):
            import multiprocessing
            if multiprocessing.parent_process() is not None:
                own = _linux_worker_peak()
                if own is not None:
                    return own
        import resource
        usage = resource.getrusage(resource.RUSAGE_SELF)
        return _maxrss_bytes(usage.ru_maxrss)
    except (OSError, ValueError, AttributeError, ImportError):
        return None


def workers_for_memory(workers, per_worker_bytes, reserve=0.2,
                       available: Optional[int] = None, *,
                       alive: int = 0,
                       unknown: Optional[int] = None) -> int:
    """``workers`` (what :func:`workers_for_share` gives) cut to as many as
    fit in the free memory, each taking ``per_worker_bytes``, once a share
    ``reserve`` of that memory is kept back. Never below one.

    * ``available`` is the free memory in bytes; None asks
      :func:`available_memory`. When it cannot be known (None, or not a
      finite number), ``workers`` is returned as it came: a count that
      cannot be checked is not cut.
    * ``unknown`` (v0.2.42), when given, is the most processes to run with
      in that case, instead of all of them.
    * ``alive`` (v0.2.42) is how many workers of the pool are up already
      while the free memory is asked: they hold ``per_worker_bytes`` each,
      which is theirs and not free, and it is counted back in. With the
      count first asked for as ``workers``, a pool that was cut grows again
      once there is room: ``pool_scope.borrow`` of a larger count makes the
      larger pool. Without it a live pool is counted twice, against itself.
    * A ``per_worker_bytes`` that is not a finite number above zero cuts
      nothing either (the program has not measured a task yet).
    * ``reserve`` is clamped to 0–1; one that is not a finite number reads
      as the 0.2 default. At 1 nothing fits, and the count is one.
    * ``workers`` below one, or not a number, reads as one.
    """
    import math
    try:
        count = max(1, int(workers))
    except (TypeError, ValueError, OverflowError):
        count = 1
    try:
        per = float(per_worker_bytes)
    except (TypeError, ValueError):
        return count
    if not math.isfinite(per) or per <= 0:
        return count
    try:
        keep = float(reserve)
    except (TypeError, ValueError):
        keep = 0.2
    if not math.isfinite(keep):
        keep = 0.2
    keep = max(0.0, min(1.0, keep))
    free = available_memory() if available is None else available
    try:
        free = float(free)
    except (TypeError, ValueError):
        free = math.nan
    if not math.isfinite(free):
        return count if unknown is None else min(count, max(1, int(unknown)))
    if alive > 0:
        free = max(0.0, free) + int(alive) * per
    fit = int(max(0.0, free) * (1.0 - keep) // per)
    return max(1, min(count, fit))


# ----------------------------------------------------------------------
# The stop

#: In a pool's worker, the event its pool sets when the run is stopped;
#: None in every other process, so that work run in this one (a test, a
#: calculation that stays in one process) runs exactly as before.
_stop = None

#: In a pool's worker, the flags of its pool's tasks (one byte each, shared
#: with the parent), and the place of the one it is running; None and None
#: in every other process (v0.2.42).
_flags = None
_place = None

#: How many tasks of one pool can be stoppable by themselves at once, queued
#: or running (:func:`submit_task`).
TASK_PLACES = 4096


def _install_stop(event, flags=None) -> None:
    """The initializer of a :func:`stoppable_pool`: runs once in each
    worker process, as it starts."""
    global _stop, _flags
    _stop = event
    _flags = flags


def stop_requested() -> bool:
    """In a pool's worker, whether its pool's event is set or the task it is
    running was stopped by itself (:func:`stop_task`); False in every other
    process."""
    if _place is not None and _flags[_place]:
        return True
    return _stop is not None and _stop.is_set()


def _run_task(place, fn, args, kwargs):
    """What a worker runs for :func:`submit_task`: ``fn``, with the place of
    its flag known while it runs."""
    global _place
    _place = place
    try:
        return fn(*args, **kwargs)
    finally:
        _place = None


def submit_task(pool, fn, /, *args, **kwargs):
    """``pool.submit(fn, ...)`` of a task that :func:`stop_task` can stop by
    itself, without its pool (v0.2.42, asked by OGR FEM2D). ``pool`` is one
    of :func:`stoppable_pool`, or a scope's. The task sees the stop where it
    sees its pool's: ``stop_requested()`` and ``stop_check()``.

    A pool with :data:`TASK_PLACES` such tasks not yet done raises
    ``RuntimeError``."""
    places = getattr(pool, "_ogr_places", None)
    if places is None:
        raise ValueError("submit_task needs a pool of stoppable_pool")
    try:
        place = places.free.pop()
    except IndexError:
        raise RuntimeError(f"more than {TASK_PLACES} stoppable tasks in one "
                           f"pool at once") from None
    places.flags[place] = 0
    try:
        future = pool.submit(_run_task, place, fn, args, kwargs)
    except BaseException:
        places.free.append(place)
        raise
    places.taken[future] = place
    future._ogr_places = places
    future.add_done_callback(places.give_back)
    return future


def stop_task(future) -> bool:
    """Stop one task of :func:`submit_task`: a queued one is cancelled, and
    a running one finds ``stop_requested()`` true at its next stop point; the
    other tasks of its pool go on. True if there was something to stop,
    False for a task already done. What a stopped task gives is its own
    affair: what it returns, or the :class:`BatchStopped` it raises."""
    if future.cancel():
        return True
    places = getattr(future, "_ogr_places", None)
    if places is None:
        raise ValueError("stop_task needs a task of submit_task")
    return places.stop(future)


class _Places:
    """The flags of a pool's stoppable tasks, in the parent: a place is
    taken when a task is submitted and given back when it is done, so the
    worker that read its flag has ended the task before another takes it.
    The lock is for the pool's own thread, which is the one that says a task
    is done."""

    def __init__(self, flags) -> None:
        self.flags = flags
        self.free = list(range(len(flags)))
        self.taken: dict = {}
        self.lock = threading.Lock()

    def give_back(self, future) -> None:
        with self.lock:
            place = self.taken.pop(future, None)
            if place is not None:
                self.free.append(place)

    def stop(self, future) -> bool:
        with self.lock:
            place = self.taken.get(future)
            if place is None or future.done():
                return False
            self.flags[place] = 1
            return True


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
    flags = (context or multiprocessing).Array("b", TASK_PLACES, lock=False)
    extra = {} if context is None else {"mp_context": context}
    pool = ProcessPoolExecutor(max_workers=workers, initializer=_install_stop,
                               initargs=(stop, flags), **extra)
    pool._ogr_places = _Places(flags)            # submit_task's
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
