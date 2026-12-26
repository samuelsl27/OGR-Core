# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.36 — no institution in the core (the owner's decision, 2026-12-25).

The university where the author does the doctorate was the company of every
new project ("UPCT") and was named in the footer of every report. It has no
other relation with the suite.

Invariants:

* a new project's company is empty, and a saved one keeps what it says;
* no file of the package names the university.
"""
from __future__ import annotations

from pathlib import Path

_PACKAGE = Path(__file__).resolve().parent.parent / "ogr_core"


class TestNoInstitution:
    def test_a_new_project_has_no_company(self):
        from ogr_core.project.settings import ProjectSummary
        assert ProjectSummary().company == ""

    def test_a_saved_company_is_kept(self):
        from ogr_core.project.settings import ProjectSettings
        data = ProjectSettings().to_dict()
        data["summary"]["company"] = "Acme"
        assert ProjectSettings.from_dict(data).summary.company == "Acme"
        del data["summary"]["company"]
        assert ProjectSettings.from_dict(data).summary.company == ""

    def test_the_package_names_no_university(self):
        files = sorted(_PACKAGE.rglob("*.py"))
        assert len(files) > 50
        for path in files:
            text = path.read_text(encoding="utf-8")
            assert "UPCT" not in text and "Cartagena" not in text, path
