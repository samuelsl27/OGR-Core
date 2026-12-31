# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
Stands for the executable of a frozen program in the tests of
``ogr_core.api.jobs.freeze_support`` (v0.2.42). Not a test file.

A frozen program has ``sys.frozen`` and receives every argument itself: here
the interpreter runs this file, so ``-m`` reaches ``sys.argv`` as it reaches a
frozen program's, and is not the interpreter's.
"""
import sys

sys.frozen = True

if __name__ == "__main__":
    if "--without" not in sys.argv:
        from ogr_core.api.jobs import freeze_support
        freeze_support()
    # what the program does in any other start: it opens
    print("the program opened with", sys.argv[1:])
