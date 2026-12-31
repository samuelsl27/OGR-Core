# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
Which Python files are a repository's own: what a test that reads every
source (the licence headers, the oldest Python, the product names) goes over.

``glob("**/*.py")`` does not enter a folder whose name begins with a dot, so
such a test never saw the scripts of the CI in ``.github``; asking it for the
hidden ones enters every environment somebody made inside the tree. So the
hidden folders are declared, in two lists, and :func:`undecided` names the
one that is in neither: that a test keeps empty is what keeps them honest.

v0.2.42 -- from this repository's ``tests/test_project_sources_v023.py``
(v0.2.3), whose docstring tells how it was found. Each program had its own
copy; OGR FEM2D asked for the core's. Only the standard library, as the
licence job of the CI runs on a bare Python.

Author: Samuel Sáez López
"""
from __future__ import annotations

import os
from pathlib import Path

#: Hidden folders that hold code of the project, as paths from the root:
#: the tests that read every source enter them.
HIDDEN_WITH_CODE = (".github",)

#: Hidden folders that may hold Python files and are not sources of the
#: project, as paths from the root, each with why. Nothing under them is
#: read. A program with one more passes its own dict:
#: ``{**HIDDEN_NOT_OURS, ".tools": "why"}``.
HIDDEN_NOT_OURS = {
    ".git": "git's own folder, or a worktree's: no source of the project",
    ".venv": "an environment made inside the tree, as the programs of the "
             "suite have: other projects' packages, under their licences",
    ".claude": "an agent's local settings and its worktrees: copies of the "
               "project, not more of it",
}


def _is_hidden(name: str) -> bool:
    return name.startswith(".")


def python_files(root, with_code=HIDDEN_WITH_CODE, skip=()) -> list:
    """Every ``.py`` of the project under ``root``, sorted: all of them,
    except what is in a ``__pycache__``, under a hidden folder that
    ``with_code`` does not name, or under a folder of ``skip`` (a build's
    output), both by their path from ``root``."""
    root = Path(root)
    out = []
    for folder, dirs, files in os.walk(root):
        here = Path(folder)
        rel = here.relative_to(root)
        dirs[:] = sorted(
            d for d in dirs if d != "__pycache__"
            and (rel / d).as_posix() not in skip
            and (not _is_hidden(d) or (rel / d).as_posix() in with_code))
        out.extend(here / f for f in files if f.endswith(".py"))
    return sorted(out)


def _holds_python(folder: Path) -> bool:
    for _, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        if any(f.endswith(".py") for f in files):
            return True
    return False


def undecided(root, with_code=HIDDEN_WITH_CODE, not_ours=HIDDEN_NOT_OURS,
              skip=()) -> list:
    """The hidden folders under ``root`` that hold a ``.py`` and are in
    neither list, as paths from ``root``. ``skip`` as in
    :func:`python_files`."""
    root = Path(root)
    out = []
    for folder, dirs, _ in os.walk(root):
        here = Path(folder)
        rel = here.relative_to(root)
        enter = []
        for d in sorted(dirs):
            path = (rel / d).as_posix()
            if d == "__pycache__" or path in not_ours or path in skip:
                continue
            if _is_hidden(d) and path not in with_code:
                if _holds_python(here / d):
                    out.append(path)
                continue
            enter.append(d)
        dirs[:] = enter
    return sorted(out)
