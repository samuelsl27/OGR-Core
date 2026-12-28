# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.37 — the report takes figures with a caption of their own (D530 of OGR
Slip2D): ``generate_report(..., extra_figures=[(caption, png)])``.

Invariants:

* without them the report has the sections it had, in their order;
* with them, a section «Interpretation Views» between the figures of the
  methods and the valid and invalid surfaces, one figure per entry in the
  order given, each under its caption as written;
* a view of any proportion keeps it and fits its page: an image taller than
  the frame makes reportlab raise ``LayoutError``.
"""
from __future__ import annotations

import os
import struct
import tempfile
import zlib

TITLE = "Interpretation Views"
SECTIONS = ["Project Summary", "General Settings", "Analysis Options",
            "Material Properties", "Global Minimums",
            "Valid / Invalid Surfaces", "Slice Data (Global Minimum Query)",
            "List of Coordinates"]


def _png(w, h) -> bytes:
    """A white picture of ``w`` by ``h`` pixels, one byte of grey each."""
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\0" + b"\xff" * w) * h))
            + chunk(b"IEND", b""))


def _laid_out(**kw) -> list:
    """What the report draws, in order: ``(page, kind, value)`` with a
    section's title, a caption's text or an image's size in points."""
    import ogr_core.report.report_generator as RG
    from ogr_core.project import Project
    from reportlab.platypus import Image, Paragraph
    real, drawn = RG.SimpleDocTemplate, []

    class Doc(real):
        def afterFlowable(self, f):
            if isinstance(f, Image):
                drawn.append((self.page, "image",
                              (f.drawWidth, f.drawHeight)))
            elif isinstance(f, Paragraph) and f.style.name in (
                    "OGRSection", "OGRMethod"):
                drawn.append((self.page, f.style.name, f.getPlainText()))

    RG.SimpleDocTemplate = Doc
    try:
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "r.pdf")
            RG.generate_report(Project("Views"), {}, out, **kw)
            assert os.path.getsize(out) > 0
    finally:
        RG.SimpleDocTemplate = real
    return drawn


def _sections(drawn) -> list:
    return [v for _p, k, v in drawn if k == "OGRSection"]


def _views(drawn) -> list:
    """What was drawn inside the section, its title first."""
    start = next(i for i, d in enumerate(drawn) if d[2] == TITLE)
    end = next(i for i, d in enumerate(drawn)
               if i > start and d[1] == "OGRSection")
    return drawn[start:end]


class TestTheSection:
    def test_without_views_the_report_has_its_sections(self):
        for kw in ({}, {"extra_figures": None}, {"extra_figures": []}):
            assert _sections(_laid_out(**kw)) == SECTIONS, kw

    def test_it_goes_after_the_figures_of_the_methods(self):
        got = _sections(_laid_out(figures=[("bishop", _png(400, 300))],
                                  extra_figures=[("One", _png(400, 300))]))
        want = list(SECTIONS)
        want[5:5] = ["Critical Surface by Method", TITLE]
        assert got == want

    def test_its_title_goes_through_the_translation(self):
        got = _sections(_laid_out(
            extra_figures=[("One", _png(40, 30))],
            translate=lambda t: "Vistas" if t == TITLE else t))
        assert "Vistas" in got and TITLE not in got


class TestTheFigures:
    def test_each_under_its_caption_in_the_order_given(self):
        from ogr_core.report.report_generator import project_width
        views = _views(_laid_out(extra_figures=[
            ("Second & <b>last", _png(400, 200)), ("First", _png(400, 100))]))
        assert [k for _p, k, _v in views] == [
            "OGRSection", "OGRMethod", "image", "OGRMethod", "image"]
        # a caption is the user's text, not markup
        assert views[1][2] == "Second & <b>last" and views[3][2] == "First"
        width = project_width(None)
        for (_p, _k, (w, h)), ratio in ((views[2], 0.5), (views[4], 0.25)):
            assert abs(w - width) < 1e-6 and abs(h - ratio * width) < 1e-6

    def test_an_empty_caption_prints_none(self):
        for caption in ("", "  ", None):
            views = _views(_laid_out(
                extra_figures=[(caption, _png(400, 200))]))
            assert [k for _p, k, _v in views] == ["OGRSection", "image"]

    def test_a_tall_view_fits_its_page_with_its_caption_and_title(self):
        for caption in ("Tall", "", "a caption of several lines " * 20):
            # (100, 75) is not tall: its title goes with it to the next page
            for w, h in ((100, 500), (100, 160), (10, 4000), (100, 75)):
                views = _views(_laid_out(extra_figures=[(caption,
                                                         _png(w, h))]))
                assert len({p for p, _k, _v in views}) == 1, (w, h, views)
                iw, ih = views[-1][2]
                assert abs(ih / iw - h / w) < 1e-6 * h / w

    def test_a_caption_longer_than_a_page_does_not_break_the_report(self):
        drawn = _laid_out(extra_figures=[("word " * 3000, _png(100, 500))])
        assert [k for _p, k, _v in _views(drawn)][-1] == "image"
