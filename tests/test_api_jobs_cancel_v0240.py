# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.40 — a job is cancelled at once, says one thing about how it ended, and
says why it was refused.

Asked by OGR FEM2D. Its cancelled jobs came back ``done``: ``taskkill /T``
took from 1.5 to 2.8 s and a shorter job ended before it was killed. And a
refusal whose problems were objects of the program's own ended the job
without its reason: writing the report failed.

Invariants:

* on Windows the whole tree, however deep, is gone when ``cancel`` returns,
  and ``taskkill`` is not called; it still is when the tree cannot be killed
  by hand;
* only what the job started is killed: a process that names the job's number
  as its parent and is older than the job belongs to an earlier process
  with that number;
* a job that finished before the kill reached it is ``done`` and not
  ``killed``;
* a problem JSON cannot write arrives as its text; one with no text loses
  the list and not the error; a result is still written strictly.
"""
from __future__ import annotations

import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
import _api_job_targets as T  # noqa: E402
from test_api_jobs_v029 import (  # noqa: E402
    _alive, _gone, _manager, _number_in, _wait_for)

_WINDOWS = sys.platform == "win32"


def _only_on_windows():
    if not _WINDOWS:
        pytest.skip("the process table of Windows")


@contextmanager
def _patched(owner, name, value):
    old = getattr(owner, name)
    setattr(owner, name, value)
    try:
        yield
    finally:
        setattr(owner, name, old)


def _sleeper():
    return subprocess.Popen([sys.executable, "-c",
                             "import time; time.sleep(120)"])


def _end(*procs):
    for p in procs:
        if p.poll() is None:
            p.kill()
        p.wait(timeout=10)


class TestTheWholeTreeAtOnce:
    def _cancelled(self, during):
        jm = _manager(target=T.sleep_with_a_line_of_children)
        try:
            job = jm.start("sleep", None, "p_1", "h", {})
            kids = [_number_in(job.folder / "grandchild"),
                    _number_in(job.folder / "great_grandchild")]
            assert all(_alive(k) for k in kids)
            with during:
                out = job.cancel()
            assert out["state"] == "cancelled" and job.killed, out
            return job, kids
        finally:
            jm.shutdown()

    def test_a_grandchilds_child_goes_with_it(self):
        from contextlib import nullcontext
        job, kids = self._cancelled(nullcontext())
        assert job.proc.poll() is not None
        # on POSIX the kill of the group is delivered in its own time
        assert all(_gone(k) for k in kids), kids

    def test_without_taskkill(self):
        _only_on_windows()
        from ogr_core.api import jobs

        def none_of_it(cmd, *a, **k):
            raise AssertionError(f"{cmd[0]} was called")

        class _Subprocess:
            def __getattr__(self, name):
                return getattr(subprocess, name)
        fake = _Subprocess()
        fake.run = none_of_it
        _job, kids = self._cancelled(_patched(jobs, "subprocess", fake))
        assert not any(_alive(k) for k in kids), kids

    def test_with_taskkill_when_it_cannot_be_done_by_hand(self):
        _only_on_windows()
        from ogr_core.api.jobs import _wintree
        _job, kids = self._cancelled(
            _patched(_wintree, "kill_tree", lambda pid: False))
        assert all(_gone(k) for k in kids), kids


class TestOnlyWhatItStarted:
    def _killed_with_the_table_saying(self, root, other):
        """Kill ``root`` while the table names it as ``other``'s parent."""
        from ogr_core.api.jobs import _wintree
        real = _wintree._children

        def table(k, entry_type):
            out = real(k, entry_type)
            out.setdefault(root.pid, []).append(other.pid)
            return out
        with _patched(_wintree, "_children", table):
            assert _wintree.kill_tree(root.pid)
        assert root.wait(timeout=10) is not None

    def test_an_older_process_that_names_its_number_is_left_alone(self):
        _only_on_windows()
        older = _sleeper()
        root = _sleeper()
        try:
            self._killed_with_the_table_saying(root, older)
            assert older.poll() is None
        finally:
            _end(root, older)

    def test_a_younger_one_is_its_child(self):
        _only_on_windows()
        # the same table, the other way round: the age is what decides
        root = _sleeper()
        younger = _sleeper()
        try:
            self._killed_with_the_table_saying(root, younger)
            assert younger.wait(timeout=10) is not None
        finally:
            _end(root, younger)

    def test_a_number_taken_after_the_table_was_read_is_not_its_child(self):
        from ogr_core.api.jobs._wintree import is_child
        assert is_child(created=5, parent_created=5, listed=9)
        assert is_child(created=9, parent_created=5, listed=9)
        assert not is_child(created=4, parent_created=5, listed=9)
        assert not is_child(created=10, parent_created=5, listed=9)

    def test_a_process_that_does_not_exist_is_nobodys(self):
        _only_on_windows()
        from ogr_core.api.jobs import _wintree
        # the numbers of processes are multiples of four
        assert _wintree.kill_tree(0xFFFFFFF1) is False


class TestOneThingAboutHowItEnded:
    def test_finished_before_the_kill_is_done_and_not_killed(self):
        from ogr_core.api import jobs
        jm = _manager(target=T.square)
        try:
            job = jm.start("square", 3, "p_1", "h", {})
            # a kill as slow as the job is long
            with _patched(jobs, "kill_tree",
                          lambda pid: job.proc.wait(timeout=120)):
                out = job.cancel()
            assert out["state"] == "done", out
            assert not job.killed
            assert job.load_results()["value"] == 9
        finally:
            jm.shutdown()

    def test_killed_while_it_worked_is_cancelled_and_killed(self):
        jm = _manager(target=T.stubborn)
        try:
            job = jm.start("stub", None, "p_1", "h", {})
            _wait_for(job.folder / "started")
            assert job.cancel()["state"] == "cancelled"
            assert job.killed
        finally:
            jm.shutdown()


class TestTheReasonOfARefusal:
    def _ended(self, target, data=None):
        jm = _manager(target=target)
        try:
            return jm.start("refuse", data, "p_1", "h", {}).wait(120)
        finally:
            jm.shutdown()

    def test_an_object_arrives_as_its_text(self):
        st = self._ended(T.refuse, "objects")
        assert st["state"] == "failed", st
        assert st["error"] == "Refused: the model was refused"
        assert st["problems"] == ["the load has no span", "plain", 3,
                                  {"where": "slice 4", "value": "nan"}]

    def test_plain_problems_arrive_as_they_are(self):
        st = self._ended(T.refuse, "plain")
        assert st["problems"] == [{"rule": "R1", "where": "slice 4"}]

    def test_problems_that_cannot_be_written_do_not_hide_the_error(self):
        st = self._ended(T.refuse, "unwritable")
        assert st["state"] == "failed", st
        assert st["error"] == "Refused: the model was refused"
        assert st["problems"] is None

    def test_a_result_is_still_written_strictly(self):
        st = self._ended(T.summary_with_an_object)
        assert st["state"] == "failed", st
        assert st["error_args"]["type"] == "TypeError"
