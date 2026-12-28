# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.37 — the runner's ``pytest`` lets NumPy 2.6 be imported.

NumPy 2.6.0 (2026-12-28) runs ``pytest.mark.xfail(condition, reason=...)``
when ``numpy.testing`` is imported, if there is a ``pytest``; SciPy imports
that module. The runner's stand-in had no ``mark``, and 65 tests of this
suite failed on GitHub the day it came out.

The mark can be made but not used: this runner has no expected failures, and
one that did nothing would hide it (rule 7).
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from ogr_core.testing import runner as _R

_ROOT = Path(__file__).resolve().parent.parent


class TestTheMarkNumpyMakes:
    def test_it_is_made_as_numpy_makes_it(self):
        assert _R._FakePytest().mark.xfail(False, reason="a platform")

    def test_numpy_testing_and_scipy_import_after_the_shim(self):
        """In a process of its own: here both may be imported already."""
        env = dict(os.environ)
        env["PYTHONPATH"] = str(_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
        out = subprocess.run(
            [sys.executable, "-c",
             "import sys\n"
             "from ogr_core.testing import runner\n"
             "assert 'numpy.testing' not in sys.modules\n"
             "runner.install_pytest_shim()\n"
             "import numpy.testing, scipy.sparse, scipy.stats\n"
             "print('ok')"],
            env=env, capture_output=True, text=True, timeout=120,
            cwd=str(_ROOT))
        assert out.stdout.strip() == "ok", out.stderr


class TestNoMarkPassesForOneThatWorks:
    def test_a_test_cannot_be_marked_xfail(self):
        try:
            @_R._FakePytest().mark.xfail(reason="it fails")
            def a_test():
                pass
        except NotImplementedError as e:
            assert "a_test" in str(e)
        else:
            raise AssertionError("the mark was accepted and does nothing")

    def test_any_other_mark_is_an_error(self):
        for name in ("parametrize", "skipif", "skip", "slow"):
            assert not hasattr(_R._FakePytest().mark, name), name
