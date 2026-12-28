# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.37 — a new project is signed by nobody (D529 of OGR Slip2D).

The author of the program was the author of every new project: the name
reached the report of any user and its metadata. The company went in v0.2.36.

Invariants:

* a new project's author is empty; a saved one keeps what it says, and the
  key is still written;
* the report prints no row for an author or a company nobody wrote;
* what the user wrote (title, author, company, a load's name) is printed as
  written: a ``Paragraph`` reads markup, and «R&D» printed «R&D;», «<SL>»
  vanished and an unclosed «<b>» left no report.
"""
from __future__ import annotations

import os
import tempfile
from types import SimpleNamespace

OWNER = "Samuel Sáez López"
MARKUP = ("Pérez & Hijos <SL>", "R&D", "A <b>x", "a < b & c")


def _report(project=None, results=None, **kw):
    """The flowables ``generate_report`` lays out and the document's author,
    from a report really built."""
    import ogr_core.report.report_generator as RG
    from ogr_core.project import Project
    real, seen = RG.SimpleDocTemplate, {}

    class Doc(real):
        def build(self, story, **k):
            seen["story"], seen["author"] = list(story), self.author
            return real.build(self, story, **k)

    RG.SimpleDocTemplate = Doc
    try:
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "r.pdf")
            RG.generate_report(project or Project("Signature"),
                               results or {}, out, **kw)
            assert os.path.getsize(out) > 0
    finally:
        RG.SimpleDocTemplate = real
    return seen


def _rows(story) -> dict:
    """Every label-value row of the report's tables, as printed."""
    from reportlab.platypus import Paragraph, Table
    out = {}
    for f in story:
        if isinstance(f, Table):
            for row in f._cellvalues:
                # laid out, a cell with one flowable is a sequence of one
                row = [c[0] if isinstance(c, (list, tuple)) and c else c
                       for c in row]
                if len(row) == 2 and all(isinstance(c, Paragraph)
                                         for c in row):
                    out[row[0].getPlainText()] = row[1].getPlainText()
    return out


class TestTheSummary:
    def test_a_new_project_has_no_author(self):
        from ogr_core.project import Project
        from ogr_core.project.settings import ProjectSummary
        assert ProjectSummary().author == ""
        assert Project("x").settings.summary.author == ""

    def test_a_saved_author_is_kept(self):
        from ogr_core.project import Project
        for name in (OWNER, "Acme"):
            p = Project("x")
            p.settings.summary.author = name
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "a.ogr")
                p.save(path)
                assert Project.load(path).settings.summary.author == name

    def test_the_key_is_written_and_its_absence_reads_empty(self):
        from ogr_core.project.settings import ProjectSettings
        data = ProjectSettings().to_dict()
        assert data["summary"]["author"] == ""
        del data["summary"]["author"]
        assert ProjectSettings.from_dict(data).summary.author == ""

    def test_the_program_keeps_its_author(self):
        import ogr_core
        assert ogr_core.__author__ == OWNER


class TestTheReport:
    def test_an_empty_field_prints_no_row(self):
        for blank in (None, "", "   "):
            seen = _report(author=blank, company=blank)
            rows = _rows(seen["story"])
            assert "Project Title" in rows and "Date Created" in rows
            assert "Author" not in rows and "Company" not in rows, blank
            # it names the program, not a person
            assert seen["author"] == "OGR Slip2D"

    def test_each_row_goes_on_its_own(self):
        rows = _rows(_report(author="Ana")["story"])
        assert rows["Author"] == "Ana" and "Company" not in rows
        rows = _rows(_report(company="Acme")["story"])
        assert rows["Company"] == "Acme" and "Author" not in rows

    def test_the_projects_own_are_printed(self):
        from ogr_core.project import Project
        p = Project("x")
        p.settings.summary.author = OWNER
        p.settings.summary.company = "Acme"
        # spaces passed by the caller do not hide what the project says
        for kw in ({}, {"author": "  ", "company": "  "}):
            seen = _report(p, **kw)
            rows = _rows(seen["story"])
            assert (rows["Author"], rows["Company"]) == (OWNER, "Acme")
            assert seen["author"] == OWNER

    def test_the_users_text_is_printed_as_written(self):
        from reportlab.platypus import Paragraph
        for text in MARKUP:
            seen = _report(author=text, company=text, title=text)
            rows = _rows(seen["story"])
            assert rows["Author"] == rows["Company"] == text
            assert rows["Project Title"] == text
            head = next(f for f in seen["story"] if isinstance(f, Paragraph))
            assert head.getPlainText() == text
            assert seen["author"] == text      # the metadata is no markup

    def test_a_loads_name_is_printed_as_written(self):
        surf = SimpleNamespace(centre_x=10.0, centre_y=30.0, radius=20.0,
                               x_left=None, x_right=None)
        for text in MARKUP:
            crit = SimpleNamespace(
                surface=surf, fos=1.5, details={},
                slices=SimpleNamespace(
                    slices=[], load_factors={
                        "id": ("variable", True, 1.5, text)}))
            import ogr_core.report.report_generator as RG
            real = RG._slice_table
            RG._slice_table = lambda *a, **k: RG.Spacer(1, 1)
            try:
                rows = _rows(_report(results={"bishop": SimpleNamespace(
                    critical=crit, valid_count=1,
                    invalid_count=0)})["story"])
            finally:
                RG._slice_table = real
            assert "Load '%s'" % text in rows, rows
