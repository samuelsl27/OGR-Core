# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.42 — a frozen program is the child of its own jobs
(``ogr_core.api.jobs.freeze_support``, asked by OGR FEM2D).

A job's child is started as ``<sys.executable> -m ogr_core.api.jobs.worker
<folder>``, and a frozen program is its own ``sys.executable``: it gets the
``-m``. Here a real process stands for it (``_frozen_program``); a program
built by PyInstaller is each program's to try, with its own packaging.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
import _api_job_targets as T  # noqa: E402

_PROGRAM = str(_HERE / "_frozen_program.py")


class _FrozenManager:
    """A manager whose children are the program of ``_frozen_program``: the
    command ``Popen`` gets is the one the core writes, with the interpreter
    put before the \"executable\"."""

    def __init__(self, *extra):
        from ogr_core.api import jobs
        self.jobs, self.extra, self.commands = jobs, extra, []

    def __enter__(self):
        raw = self.raw = self.jobs.subprocess.Popen

        def popen(cmd, *a, **kw):
            if list(cmd[1:3]) != ["-m", "ogr_core.api.jobs.worker"]:
                return raw(cmd, *a, **kw)
            self.commands.append(list(cmd))
            return raw([sys.executable, _PROGRAM, *cmd[1:], *self.extra],
                       *a, **kw)
        self.jobs.subprocess.Popen = popen
        self.manager = self.jobs.JobManager(pythonpath=[_HERE])
        return self

    def __exit__(self, *exc):
        self.jobs.subprocess.Popen = self.raw
        self.manager.shutdown()
        return False


class TestTheChildOfAFrozenProgram:
    def test_the_job_runs_and_the_program_does_not_open(self):
        with _FrozenManager() as f:
            job = f.manager.start("square", 7, "p", "h", {}, target=T.square)
            st = job.wait(60)
            assert st["state"] == "done", (st, job.log_tail())
            assert job.load_results()["value"] == 49
            assert len(f.commands) == 1

    def test_without_the_call_the_job_has_no_result(self):
        """What it is for: the program opens instead, and ends (or stays, if
        it is a window) with the job undone."""
        with _FrozenManager("--without") as f:
            job = f.manager.start("square", 7, "p", "h", {}, target=T.square)
            assert job.wait(60)["state"] == "crashed"


class TestAnyOtherStart:
    def _run(self, *args):
        import os
        env = dict(os.environ, PYTHONPATH=str(_HERE.parent))
        return subprocess.run([sys.executable, _PROGRAM, *args], env=env,
                              capture_output=True, text=True, timeout=60)

    def test_the_program_goes_on(self):
        for args in ((), ("model.ogr",), ("-m",), ("-m", "another.module")):
            done = self._run(*args)
            assert done.returncode == 0, done.stderr
            assert "the program opened with" in done.stdout, args

    def test_not_frozen_it_does_nothing(self):
        """From the source tree ``-m`` is the interpreter's: the arguments of
        a program that happen to say it are the program's."""
        from ogr_core.api.jobs import freeze_support
        assert not getattr(sys, "frozen", False)
        freeze_support(["program", "-m", "ogr_core.api.jobs.worker", "x"])

    def test_frozen_it_ends_the_process_with_the_workers_code(self):
        """A folder that is not a job's: the worker fails, and says so with
        its exit code."""
        import tempfile
        from ogr_core.api.jobs import freeze_support
        with tempfile.TemporaryDirectory() as tmp:
            sys.frozen = True
            try:
                with pytest.raises(SystemExit):
                    freeze_support(["program", "-m",
                                    "ogr_core.api.jobs.worker", tmp])
            finally:
                del sys.frozen
            assert (Path(tmp) / "status.json").exists()
