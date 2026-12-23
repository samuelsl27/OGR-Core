# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.22 — as many workers as the memory holds (``ogr_core.processes``:
``available_memory``, ``peak_memory``, ``workers_for_memory``).

Asked for by OGR FEM2D (its spec 009, part D): its strength reduction on a
mesh of 11 488 six-noded triangles took about 2.3 GB per process, and
sixteen processes ran past the machine's memory (``BrokenProcessPool``).

1. **The readers of each system**, on texts written by hand with their
   value worked out by hand: ``/proc/meminfo`` gives kibibytes, ``vm_stat``
   pages of the size its first line says, and ``ru_maxrss`` kibibytes on
   Linux and bytes on macOS. The process-pool tests of the CI run on
   macOS too (``Process pools (macos-15)``), so ``vm_stat`` is also read
   there for real.
2. **The free memory of this machine** is above zero and not above its
   total, read from another field (``ullTotalPhys`` on Windows,
   ``MemTotal`` on Linux, ``sysctl hw.memsize`` on macOS). A system it does not know, or a read that
   fails, gives None and not an exception. On Windows it is the smaller of
   the physical memory free and the commit charge free (rule 7: each of
   the two moves it; measured on this machine,
   the commit charge was the smaller, 23.2 against 27.0 GB).
3. **The peak of a worker** (rule 1: against an amount known beforehand,
   not against what the code gives today): a worker of a real pool holds
   256 MiB of written float64, and its peak grows by at least that much
   less 5 %. On Linux that is also the kibibytes of ``/proc`` read as
   such: read as bytes, the growth would be 1024 times too small.
   v0.2.34: and it is the worker's own, not its parent's. On Linux a worker
   that had held nothing gave the peak of the process that opened the pool,
   enough to cut a pool that fitted.
4. **The count** (rule 7): each argument moves it, with cases worked out by
   hand; never below one, and a count that cannot be checked is not cut.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

GiB = 1024 ** 3
MiB = 1024 ** 2


# ----------------------------------------------------------------------
_MEMINFO = """\
MemTotal:       16318412 kB
MemFree:         1203396 kB
MemAvailable:   12063740 kB
Buffers:          402916 kB
Cached:         10123508 kB
SwapCached:            0 kB
"""

_VM_STAT = """\
Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                              100000.
Pages active:                            400000.
Pages inactive:                          200000.
Pages speculative:                         5000.
Pages throttled:                              0.
Pages wired down:                        150000.
"""


class TestTheReaders:
    def test_meminfo_is_kibibytes(self):
        from ogr_core.processes import _read_meminfo
        assert _read_meminfo(_MEMINFO) == 12063740 * 1024

    def test_meminfo_without_the_line(self):
        from ogr_core.processes import _read_meminfo
        old_kernel = "\n".join(l for l in _MEMINFO.splitlines()
                               if not l.startswith("MemAvailable"))
        assert _read_meminfo(old_kernel) is None
        assert _read_meminfo("MemAvailable: lots kB") is None
        assert _read_meminfo("") is None

    def test_vm_stat_is_free_plus_inactive_pages(self):
        from ogr_core.processes import _read_vm_stat
        # (100 000 + 200 000) pages of 16 384 bytes; speculative left out.
        assert _read_vm_stat(_VM_STAT) == 4_915_200_000

    def test_vm_stat_takes_the_page_size_it_says(self):
        from ogr_core.processes import _read_vm_stat
        text = _VM_STAT.replace("16384", "4096")
        assert _read_vm_stat(text) == 300_000 * 4096

    def test_vm_stat_with_a_part_missing(self):
        from ogr_core.processes import _read_vm_stat
        no_size = _VM_STAT.splitlines(True)[1:]
        assert _read_vm_stat("".join(no_size)) is None
        no_inactive = "\n".join(l for l in _VM_STAT.splitlines()
                                if "inactive" not in l)
        assert _read_vm_stat(no_inactive) is None
        assert _read_vm_stat("") is None

    def test_maxrss_units(self):
        from ogr_core.processes import _maxrss_bytes
        assert _maxrss_bytes(1000, platform="linux") == 1_024_000
        assert _maxrss_bytes(1000, platform="freebsd14") == 1_024_000
        assert _maxrss_bytes(1000, platform="darwin") == 1000

    def test_the_own_peak_of_a_linux_worker(self):
        """v0.2.34, by hand: 100 kB private now, and 200 kB given back since
        the peak (1000 - 800): 300 kB. The 700 kB it shares do not count."""
        from ogr_core.processes import _worker_peak
        status = ("Name:\tpython\nVmPeak:\t  900000 kB\n"
                  "VmHWM:\t    1000 kB\nVmRSS:\t     800 kB\n")
        rollup = ("55d0-7ffc ---p 00000000 00:00 0    [rollup]\n"
                  "Rss:                 800 kB\nShared_Clean:        700 kB\n"
                  "Private_Clean:        10 kB\nPrivate_Dirty:        90 kB\n")
        assert _worker_peak(status, rollup) == 300 * 1024
        assert _worker_peak(status, "Rss: 800 kB\n") is None
        assert _worker_peak("Name:\tpython\n", rollup) is None


# ----------------------------------------------------------------------
def _total_memory():
    """This machine's physical memory, from another field than the one
    ``available_memory`` reads; None on a system the test does not know."""
    if sys.platform == "win32":
        from ogr_core.processes import _windows_memory_status
        return int(_windows_memory_status().ullTotalPhys)
    if sys.platform.startswith("linux"):
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) * 1024
    if sys.platform == "darwin":
        import subprocess
        done = subprocess.run(["sysctl", "-n", "hw.memsize"],
                              capture_output=True, text=True, timeout=10)
        return int(done.stdout.strip()) if done.returncode == 0 else None
    return None


class TestThisMachine:
    def test_free_memory_is_within_the_total(self):
        from ogr_core.processes import available_memory
        total = _total_memory()
        if total is None:
            pytest.skip(f"no second reading of the total on {sys.platform}")
        free = available_memory()
        assert isinstance(free, int)
        assert 0 < free <= total, (free, total)

    def test_an_unknown_system_is_none(self):
        from ogr_core.processes import available_memory
        assert available_memory(platform="plan9") is None

    def test_a_read_that_fails_is_none(self):
        from ogr_core.processes import available_memory
        if sys.platform.startswith("linux"):
            pytest.skip("this system has /proc/meminfo")
        assert available_memory(platform="linux") is None

    def test_on_windows_the_smaller_of_physical_and_commit(self):
        from types import SimpleNamespace
        from ogr_core import processes
        saved = processes._windows_memory_status
        try:
            for phys, commit in ((27 * GiB, 23 * GiB), (8 * GiB, 40 * GiB),
                                 (5 * GiB, 5 * GiB)):
                processes._windows_memory_status = (
                    lambda p=phys, c=commit: SimpleNamespace(
                        ullAvailPhys=p, ullAvailPageFile=c))
                assert (processes.available_memory(platform="win32")
                        == min(phys, commit)), (phys, commit)
            processes._windows_memory_status = lambda: None
            assert processes.available_memory(platform="win32") is None
        finally:
            processes._windows_memory_status = saved

    def test_the_peak_of_this_process(self):
        from ogr_core.processes import peak_memory
        first = peak_memory()
        assert isinstance(first, int) and first > 0
        assert peak_memory() >= first


# ----------------------------------------------------------------------
class TestThePeakOfAWorker:
    """A real pool, as FEM2D uses it. ``stoppable_pool`` may point
    multiprocessing at ``pythonw.exe``: the test puts it back (rule 5)."""

    def test_it_grows_by_what_the_task_held(self):
        import multiprocessing.spawn as spawn
        import _process_targets as T
        from ogr_core.processes import discard_pool, stoppable_pool
        nbytes = 256 * MiB
        exe = spawn.get_executable()
        try:
            pool, stop = stoppable_pool(1)
            try:
                before, after, held = pool.submit(
                    T.peak_around, nbytes).result(timeout=120)
            finally:
                discard_pool(pool, stop)
        finally:
            spawn.set_executable(exe)
        assert held == nbytes // 8
        assert before is not None and after is not None
        assert after - before >= 0.95 * nbytes, (before, after)

    def test_it_is_not_its_parent_s(self):
        """v0.2.34: this process holds 768 MiB while the worker starts, and a
        worker that holds nothing says less than half of that, however it is
        started (on Linux, every way there is)."""
        import multiprocessing as mp
        from concurrent.futures import ProcessPoolExecutor
        import _process_targets as T
        nbytes = 768 * MiB
        ways = (mp.get_all_start_methods() if sys.platform == "linux"
                else [mp.get_start_method()])
        block = bytearray(b"x") * nbytes        # written: resident
        said = {}
        for way in ways:
            with ProcessPoolExecutor(1, mp_context=mp.get_context(way)) as ex:
                said[way] = ex.submit(T.peak_alone).result(timeout=120)
        assert len(block) == nbytes
        assert all(0 < v < 0.5 * nbytes for v in said.values()), said


# ----------------------------------------------------------------------
def _w(*args, **kwargs):
    from ogr_core.processes import workers_for_memory
    return workers_for_memory(*args, **kwargs)


class TestTheCount:
    def test_fem2d_case(self):
        # 32 GiB free, 20 % kept back: 25.6 GiB / 2.3 GiB = 11.13 -> 11.
        assert _w(16, 2.3 * GiB, available=32 * GiB) == 11

    def test_each_argument_moves_it(self):
        base = _w(16, 2.3 * GiB, reserve=0.2, available=32 * GiB)
        assert base == 11
        # 32 * 0.5 / 2.3 = 6.96 -> 6
        assert _w(16, 2.3 * GiB, reserve=0.5, available=32 * GiB) == 6
        # 32 / 2.3 = 13.9 -> 13
        assert _w(16, 2.3 * GiB, reserve=0.0, available=32 * GiB) == 13
        # 25.6 / 1.0 = 25.6, but no more than the 16 asked for
        assert _w(16, 1.0 * GiB, available=32 * GiB) == 16
        # 25.6 / 3.2 = 8 exactly
        assert _w(16, 3.2 * GiB, available=32 * GiB) == 8
        # 64 * 0.8 / 2.3 = 22.3, cut to the 16 asked for
        assert _w(16, 2.3 * GiB, available=64 * GiB) == 16
        assert _w(4, 2.3 * GiB, available=32 * GiB) == 4

    def test_never_below_one(self):
        assert _w(16, 40 * GiB, available=32 * GiB) == 1
        assert _w(16, 2.3 * GiB, available=0) == 1
        assert _w(16, 2.3 * GiB, available=-5) == 1
        assert _w(16, 2.3 * GiB, reserve=1.0, available=32 * GiB) == 1
        assert _w(0, 2.3 * GiB, available=32 * GiB) == 1

    def test_the_reserve_is_clamped(self):
        assert _w(16, 2.3 * GiB, reserve=-1, available=32 * GiB) == 13
        assert _w(16, 2.3 * GiB, reserve=7, available=32 * GiB) == 1

    def test_a_reserve_that_is_not_a_number_is_the_default(self):
        for bad in (None, "x", float("nan"), float("inf")):
            assert _w(16, 2.3 * GiB, reserve=bad,
                      available=32 * GiB) == 11, bad

    def test_without_a_measure_nothing_is_cut(self):
        for per in (None, 0, -1, "x", float("nan"), float("inf")):
            assert _w(16, per, available=32 * GiB) == 16, per
        for free in ("x", float("nan"), float("inf")):
            assert _w(16, 2.3 * GiB, available=free) == 16, free

    def test_an_unknown_free_memory_cuts_nothing(self):
        from ogr_core import processes
        saved = processes.available_memory
        processes.available_memory = lambda platform=None: None
        try:
            assert _w(16, 2.3 * GiB) == 16
        finally:
            processes.available_memory = saved

    def test_by_default_it_asks_this_machine(self):
        from ogr_core.processes import available_memory
        free = available_memory()
        if free is None:
            pytest.skip(f"no free memory on {sys.platform}")
        per = free / 3.0            # 0.8 * 3 = 2.4 -> 2 fit, give or take
        got = _w(16, per)
        assert got in (2, 3), (got, free)
        assert _w(16, per, reserve=0.9) == 1
