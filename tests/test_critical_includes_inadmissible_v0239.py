# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.39 — ``AdvancedSettings.critical_includes_inadmissible`` (D492 of OGR
Slip2D), a setting the core only keeps.

Off, the critical surface a search publishes is the lowest of the admissible
ones, as until now; on, the lowest of all the valid ones. The search is the
program's, and so is the test that the setting moves the number (rule 7).

Here: off by default, written only when on, so that a project saved before
is saved again as it was, and a file without the key reads the default.
"""
from __future__ import annotations

import json

KEY = "critical_includes_inadmissible"


def _through_a_file(project):
    from ogr_core.project import Project
    return Project.from_dict(json.loads(json.dumps(project.to_dict())))


class TestTheSetting:
    def test_it_is_off_by_default(self):
        from ogr_core.project.settings import AdvancedSettings
        assert AdvancedSettings().critical_includes_inadmissible is False

    def test_off_it_is_not_written(self):
        from ogr_core.project.settings import ProjectSettings
        s = ProjectSettings()
        assert KEY not in s.to_dict()["advanced"]
        s.advanced.critical_includes_inadmissible = True
        assert s.to_dict()["advanced"][KEY] is True
        s.advanced.critical_includes_inadmissible = False
        assert KEY not in s.to_dict()["advanced"]

    def test_it_goes_round_the_file(self):
        from ogr_core.project import Project
        for value in (True, False):
            p = Project("Critical")
            p.settings.advanced.critical_includes_inadmissible = value
            back = _through_a_file(p).settings.advanced
            assert back.critical_includes_inadmissible is value
            assert back == p.settings.advanced

    def test_a_block_without_the_key_reads_the_default(self):
        from ogr_core.project.settings import AdvancedSettings
        assert AdvancedSettings.from_dict({}) == AdvancedSettings()

    def test_it_goes_after_every_field_there_was(self):
        from dataclasses import fields
        from ogr_core.project.settings import AdvancedSettings
        names = [f.name for f in fields(AdvancedSettings)]
        assert names.index(KEY) == names.index("janbu_gps_thrust_ratio") + 1
