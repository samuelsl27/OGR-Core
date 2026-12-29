# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
OGR Slip2D — Analysis report generator.

Produces a multi-page PDF that mirrors the structure of a professional
slope-stability analysis report:

    1. Project Summary
    2. General Settings
    3. Analysis Options (methods, tolerance, surface options)
    4. Material Properties
    5. Global Minimums (one block per analysis method)
    6. Valid / Invalid Surfaces (per method)
    7. Slice Data (global-minimum query, per method; then the surfaces the
       caller chose, if any)
    8. List of Coordinates (external + material boundaries)

The report is generated from a :class:`Project` and the dict of
``{method_id: SearchResult}`` produced by a Compute run.

Author: Samuel Sáez López
"""
from __future__ import annotations

import math
import numbers
import os
from datetime import datetime, timezone
from typing import Optional
from xml.sax.saxutils import escape

from ogr_core.geometry.surface_ends import polyline_points, surface_ends
from ogr_core.project.reported import (KY, NEWMARK, displacement_in_units,
                                       factor_kh, reported_caption,
                                       run_caption, standard_note)
from ogr_core.project.user_surfaces import is_user_surface_of
from ogr_core.result_rows import face_rows, slice_stress

try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak,
        HRFlowable, CondPageBreak,
    )
    _HAS_REPORTLAB = True
except ImportError:  # pragma: no cover
    _HAS_REPORTLAB = False

#: The format the report writes its dates in.
STAMP_FORMAT = "%d/%m/%Y, %H:%M:%S"

#: reportlab's default Frame pads its content by 6 pt on each side, so the
#: width a flowable may take is the page's minus the margins minus these.
_FRAME_PADDING = 6

#: v0.1.417 (D351) -- the four faces the report is set in, DejaVu Sans,
#: registered once and EMBEDDED in the PDF. With the 14 standard fonts
#: nothing is embedded and the text is in WinAnsi: a viewer without
#: Helvetica's metrics drew «[kN/m ]» for «[kN/m³]», and σ, φ, α or ≤ are
#: not in WinAnsi at all. The files are the copy matplotlib ships (a
#: dependency already), so nothing is installed; licence: Bitstream Vera,
#: with DejaVu's changes in the public domain.
_DEJAVU = {"regular": "DejaVuSans", "bold": "DejaVuSans-Bold",
           "italic": "DejaVuSans-Oblique",
           "boldItalic": "DejaVuSans-BoldOblique"}
#: Only if matplotlib's copy cannot be read: the standard fonts, as before.
_STANDARD = {"regular": "Helvetica", "bold": "Helvetica-Bold",
             "italic": "Helvetica-Oblique",
             "boldItalic": "Helvetica-BoldOblique"}
_FONTS: dict = {}


def report_fonts() -> dict:
    """``{"regular", "bold", "italic", "boldItalic"}`` -> the font names
    the report uses: DejaVu Sans, embedded (registered with reportlab on
    the first call, as one family so that ``<b>`` and ``<i>`` find their
    faces), or the standard Helvetica if its files cannot be read."""
    if not _FONTS:
        _FONTS.update(_register_dejavu() or _STANDARD)
    return _FONTS


def _register_dejavu() -> Optional[dict]:
    try:
        import matplotlib
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFError, TTFont
    except ImportError:  # pragma: no cover - both are dependencies
        return None
    folder = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")
    try:
        known = set(pdfmetrics.getRegisteredFontNames())
        for name in _DEJAVU.values():
            if name not in known:
                pdfmetrics.registerFont(
                    TTFont(name, os.path.join(folder, name + ".ttf")))
    except (OSError, TTFError):
        return None
    pdfmetrics.registerFontFamily(
        _DEJAVU["regular"], normal=_DEJAVU["regular"],
        bold=_DEJAVU["bold"], italic=_DEJAVU["italic"],
        boldItalic=_DEJAVU["boldItalic"])
    return dict(_DEJAVU)


def local_timestamp(text: str) -> str:
    """``summary.date_created`` as the report writes its own dates: in local
    time and as ``dd/mm/YYYY, HH:MM:SS`` (v0.1.417, D351).

    The project stamps it in ISO 8601, in UTC and without the zone
    (``Project.__init__``), so a stamp without a zone is read as UTC; one
    with a zone is read with it. Anything else -- a date typed through the
    API, a date with no time, which has no hour to move -- is shown as
    written. The file keeps what it had: only the report converts."""
    text = text or ""
    if "T" not in text and " " not in text.strip():
        return text
    try:
        when = datetime.fromisoformat(text.strip())
    except ValueError:
        return text
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.astimezone().strftime(STAMP_FORMAT)


# Method id → human-readable name (matches the reference program)
_METHOD_NAMES = {
    "ordinary_fellenius": "Ordinary / Fellenius",
    "ordinary": "Ordinary / Fellenius",
    "fellenius": "Ordinary / Fellenius",
    "bishop_simplified": "Bishop Simplified",
    "bishop": "Bishop Simplified",
    "janbu_simplified": "Janbu Simplified",
    "janbu": "Janbu Simplified",
    "janbu_corrected": "Janbu Corrected",
    # OGR Core 0.2.32 (D501 of OGR Slip2D)
    "janbu_generalized": "Janbu Generalized",
    "spencer": "Spencer",
    "gle_morgenstern_price": "GLE / Morgenstern-Price",
    "morgenstern_price": "GLE / Morgenstern-Price",
    "lowe_karafiath": "Lowe-Karafiath",
    "sarma": "Sarma (non-vertical)",
    "corps_engineers_1": "Corps of Engineers #1",
    "corps_engineers_2": "Corps of Engineers #2",
}


def _method_name(mid: str) -> str:
    return _METHOD_NAMES.get(mid, mid.replace("_", " ").title())


def _fmt(x, nd=3):
    """``x`` with ``nd`` decimals, or a dash for None and NaN.

    OGR Core 0.2.14 (D446 of OGR Slip2D, the owner's decision B): EVERY real
    number that is not a ``bool`` is written with ``nd`` decimals -- an
    ``int``, a ``float`` and the numpy scalars alike. It wrote so only a
    ``float`` and passed the rest through ``str()``, so an integer
    coordinate came out ``'0'`` where a real one came out ``'0.000'``: the
    vertices of the demo slope are integers, and with one vertex edited to
    (35.5, 15) the same row mixed ``'35.500'`` and ``'15'``. The counts
    that are written without decimals (slices, vertices, indices) do not
    come through here: their callers write them with ``str()``.
    """
    if x is None:
        return "—"
    if isinstance(x, numbers.Real) and not isinstance(x, bool):
        if math.isnan(x):
            return "—"
        return f"{float(x):.{nd}f}"
    return str(x)


def generate_report(
    project,
    results: dict,
    output_path: str,
    *,
    author: Optional[str] = None,
    company: Optional[str] = None,
    title: Optional[str] = None,
    factor_report=None,
    figures=None,
    extra_figures=None,
    surfaces=None,
    translate=None,
    method_name=None,
    standard_name=None,
    load_name=None,
) -> str:
    """Generate a PDF analysis report.

    Parameters
    ----------
    project : Project
        The analysed project.
    results : dict[str, SearchResult]
        Mapping of method id → search result (from a Compute run).
    output_path : str
        Destination .pdf path.
    author, company, title : str, optional
        Override the project-summary fields. An author or a company that is
        empty, or only spaces, in both places prints no row (v0.2.37).
    factor_report : FactorReport, optional
        The run's design-factor report (v0.1.242, D226a). With partial
        factors applied, the report says which, and the headline number is
        an over-design factor rather than a factor of safety. Asked of the
        run and not of ``project.settings``, which can change after it.
    figures : list of (method id, png bytes), optional
        v0.1.339 (D336) -- the figure of the critical surface of each
        method (``ogr_api.report_figures.method_figures``), embedded after
        the global minimums with the caption the report writes for it. The core draws nothing itself: the
        figures need the engine's reading of a search, which it cannot
        import.
    extra_figures : list of (caption, png bytes), optional
        v0.2.37 (D530 of OGR Slip2D) -- views the user prepared, in a section
        of their own («Interpretation Views») after the figures of the
        methods, in the order given. The caption is printed as it comes,
        already in the reader's language; an empty one prints none.
    surfaces : list of (caption, evaluation), optional
        v0.2.39 (D533 of OGR Slip2D) -- surfaces whose slices the report
        prints besides each method's global minimum, in a section of their
        own («Slice Data of Chosen Surfaces») after it, in the order given
        and with the same tables. ``evaluation`` is the surface's
        ``LEMResult``; one with no slices prints a line that says so. The
        caption is printed as it comes, as in ``extra_figures``: the core
        does not know what a surface is called, nor which number it is
        reported by.
    translate : callable, optional
        v0.1.355 (D335) -- the report in the reader's language: every fixed
        text of the report, and every message with a code (the design
        standard's summary and notes), is passed through it. The window
        passes its own (``ogr_gui.core_messages.note_text``); the core cannot
        import the interface's dictionary, so without it the report is in
        English, as the API and the MCP server write it.
    method_name : callable, optional
        A method's name from its identifier, in the reader's language (the
        window's ``ogr_gui.labels.method_name``). Without it, the report's
        own English names.
    standard_name : callable, optional
        v0.1.434 (D412) -- a design standard's name from its identifier.
    load_name : callable, optional
        v0.1.436 (D415) -- a load's name from what the run kept for it
        (``ogr_core.naming.LoadName``): the window names an unnamed load by
        the magnitude of the run (``ogr_gui.labels.load_name_label``).
        Without it, the text the run kept, as the API's report prints it.

    Returns
    -------
    str
        The output path.
    """
    if not _HAS_REPORTLAB:  # pragma: no cover
        raise RuntimeError(
            "reportlab is required for PDF report generation "
            "(pip install reportlab)."
        )

    T = translate or _same
    name_of = method_name or _method_name
    # v0.1.434 (D412) -- the design standard by its name in the reader's
    # language, when the caller knows it (the window); the API's report
    # keeps the stored id it always printed
    standard_of = standard_name or str
    load_of = load_name or str
    summary = project.settings.summary
    author = _written(author) or _written(summary.author)
    company = _written(company) or _written(summary.company)
    # v0.1.433 (D411) -- a default title is the program's, not the user's:
    # in the reader's language (it printed «Untitled Project» in Spanish);
    # a title the user wrote is data. Asked of the title that is PRINTED,
    # whoever passes it: the window passes ``title=summary.title``, and a
    # project's summary is born with the project's name («Untitled», «Demo
    # slope»), so the summary's alone never reached the window's report
    # (review of 0.1.433).
    from ogr_core.project.demo import DEMO_PROJECT_NAME
    from ogr_core.project.project import DEFAULT_PROJECT_NAME
    from ogr_core.project.settings import DEFAULT_SUMMARY_TITLE
    title = title or summary.title
    if title in (DEFAULT_SUMMARY_TITLE, DEFAULT_PROJECT_NAME,
                 DEMO_PROJECT_NAME):
        title = T(title)
    title = title or T("OGR Slip2D — Slope Stability Analysis")

    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=16 * mm, bottomMargin=16 * mm,
        title=title, author=author or "OGR Slip2D",
    )

    styles = getSampleStyleSheet()
    font = report_fonts()
    # v0.1.417 (D351) -- the width a flowable may take, the same for the
    # rules, the tables and the figures: they used the page's width minus
    # the margins, 2 mm wider on each side than the frame lets them be
    width = project_width(project)
    h_title = ParagraphStyle(
        "OGRTitle", parent=styles["Title"], fontSize=18,
        fontName=font["bold"],
        textColor=colors.HexColor("#1a3a5c"), spaceAfter=4,
    )
    h_sub = ParagraphStyle(
        "OGRSub", parent=styles["Normal"], fontSize=11,
        fontName=font["regular"],
        textColor=colors.HexColor("#456"), alignment=1, spaceAfter=14,
    )
    # v0.1.417 (D351) -- a heading stays with what follows it: «Global
    # Minimums» was left alone at the foot of page 1
    h_sec = ParagraphStyle(
        "OGRSection", parent=styles["Heading2"], fontSize=13,
        fontName=font["bold"],
        textColor=colors.HexColor("#1a3a5c"), spaceBefore=12, spaceAfter=6,
        borderWidth=0, leading=16, keepWithNext=1,
    )
    h_method = ParagraphStyle(
        "OGRMethod", parent=styles["Heading3"], fontSize=11,
        fontName=font["boldItalic"],
        textColor=colors.HexColor("#2a5a8c"), spaceBefore=8, spaceAfter=3,
        keepWithNext=1,
    )
    # v0.1.447 (D424) — the heading of a table that may run over a page.
    # It does NOT keep with what follows: reportlab gathers a flowable that
    # keeps with the next one INTO one KeepTogether with it, the whole table
    # included, and a table that did not fit went to the next page whole
    # and left the rest of the page empty. Measured: a page with nothing but
    # its foot before the vertices of a long polyline, and, since D351,
    # 450 to 640 pt empty under Slice Data's first method from about 48
    # slices on. A ``CondPageBreak`` of ``table_room`` before it keeps it
    # off a page's foot instead (``table_heading``). Same name as
    # ``h_method``: it is a method's heading, and the page tests look for
    # it by that name.
    h_table_method = ParagraphStyle("OGRMethod", parent=h_method,
                                    keepWithNext=0)
    # a heading and the header and first rows of its table
    table_room = 35 * mm
    body = ParagraphStyle(
        "OGRBody", parent=styles["Normal"], fontSize=9, leading=12,
        fontName=font["regular"],
    )

    story = []

    def table_heading(text, first=False):
        """A method's heading over a table that may run over a page. The
        first one under its section's heading asks no room of its own: the
        section asked it before its heading, because the section's heading
        and rule keep with this one, and a ``CondPageBreak`` between them
        would sit inside their KeepTogether."""
        if not first:
            story.append(CondPageBreak(table_room))
        story.append(Paragraph(text, h_table_method))

    def section(txt):
        story.append(Paragraph(txt, h_sec))
        story.append(_hrule())

    def _hrule():
        # The frame's width, as the tables under it: the one-cell table it
        # was took the page's and crossed their edges
        rule = HRFlowable(width=width, thickness=0.8,
                          color=colors.HexColor("#1a3a5c"),
                          spaceBefore=0, spaceAfter=2)
        # the platypus way to say «with the next one»: the document groups
        # the heading, this rule and what follows in one KeepTogether
        rule.keepWithNext = 1
        return rule

    def kv_table(rows):
        t = Table([[Paragraph(f"<b>{k}</b>", body), Paragraph(str(v), body)]
                   for k, v in rows], colWidths=[55 * mm, width - 55 * mm])
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 1),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ]))
        return t

    # ---- Title -----------------------------------------------------
    # v0.2.37 -- the title, the author, the company and a load's name are the
    # user's text, and a Paragraph reads markup: «R&D» printed «R&D;», «<SL>»
    # vanished and an unclosed «<b>» left no report at all
    story.append(Paragraph(escape(title), h_title))
    story.append(Paragraph(
        "OGR Slip2D — OpenGeoRock Suite", h_sub))

    # ---- 1. Project Summary ---------------------------------------
    section(T("Project Summary"))
    # v0.1.417 (D351) -- «File» is the file the project was saved in; it
    # said the project's name, and the demo had never been saved
    path = getattr(project, "file_path", None)
    now = datetime.now().strftime(STAMP_FORMAT)
    signed = [(label, escape(value)) for label, value in
              ((T("Author"), author), (T("Company"), company)) if value]
    story.append(kv_table([
        (T("Project Title"), escape(title)),
        (T("File"), escape(str(path)) if path else T("not saved")),
        *signed,
        # v0.1.417 (D351) -- in local time and in the format of the line
        # below: it was the stored ISO stamp, in UTC and to the microsecond
        (T("Date Created"), local_timestamp(summary.date_created) or now),
        (T("Report Generated"), now),
    ]))
    if summary.comments:
        # v0.1.417 -- one line per comment: ``comments`` is a list, and the
        # report printed its Python repr, brackets and quotes included
        lines = ([summary.comments] if isinstance(summary.comments, str)
                 else list(summary.comments))
        story.append(Spacer(1, 4))
        story.append(Paragraph("<b>%s</b> %s" % (
            T("Comments:"),
            "<br/>".join(escape(str(c)) for c in lines)), body))

    # ---- 2. General Settings --------------------------------------
    units = project.settings.units
    section(T("General Settings"))
    story.append(kv_table([
        (T("Units of Measurement"), T(_unit_label(
            getattr(units, "system", None),
            {"metric": "Metric Units", "imperial": "Imperial Units"}))),
        (T("Time Units"), T(_unit_label(
            getattr(units, "time", None), TIME_UNIT_WORDS))),
        (T("Permeability Units"), T(_unit_label(
            getattr(units, "permeability", None), PERMEABILITY_UNIT_WORDS))),
        (T("Failure Direction"), T(_unit_label(
            getattr(units, "failure_direction", None),
            {"R2L": "Right to Left", "L2R": "Left to Right"}))),
    ]))

    # ---- 3. Analysis Options --------------------------------------
    m = project.settings.methods
    s = project.settings.search
    section(T("Analysis Options"))
    story.append(Paragraph("<b>%s</b>" % T("Analysis Methods Used"), body))
    method_ids = list(results.keys()) or list(m.enabled_methods)
    for mid in method_ids:
        story.append(Paragraph(f"&nbsp;&nbsp;&nbsp;• {name_of(mid)}",
                               body))
    story.append(Spacer(1, 4))
    story.append(kv_table([
        (T("Number of Slices"), m.num_slices),
        (T("Tolerance"), m.tolerance),
        (T("Maximum Iterations"), m.max_iterations),
    ]))
    if "sarma" in method_ids:
        # v0.1.468 (D357) -- Sarma's method has settings of its own, which
        # the global ones above do not reach
        story.append(Spacer(1, 6))
        story.append(Paragraph("<b>%s</b>" % escape(name_of("sarma")), body))
        story.append(kv_table(_sarma_settings_rows(project, T)))
    story.append(Spacer(1, 6))
    story.append(Paragraph("<b>%s</b>" % T("Surface Options"), body))
    story.append(kv_table([
        # v0.1.433 (D411) -- «Non-Circular» by its key: the title-case of
        # the identifier printed «Non_Circular», in English
        (T("Surface Type"),
         T("Circular") if s.surface_type in ("circular", "Circular")
         else T("Non-Circular") if s.surface_type in ("non_circular",
                                                      "Non-Circular")
         else T(str(s.surface_type).title())),
        (T("Search Method"),
         T(_search_method_name(s.search_method))),
        (T("Radius Increment"), s.radius_increment),
        (T("Composite Surfaces"),
         T("Enabled") if getattr(s, "composite_surfaces", False)
         else T("Disabled")),
    ]))

    # ---- 3b. Design Standard --------------------------------------
    # v0.1.242 (D226a) — what the run factored, from its own factor report.
    # Without one nothing is said here, as before; the slice table still
    # carries each slice's weight factor, which comes from the result.
    factored = bool(getattr(factor_report, "applied", False))
    if factored:
        story.append(Spacer(1, 6))
        story.append(Paragraph("<b>%s</b>" % T("Design Standard"), body))
        story.append(kv_table([
            (T("Standard"), standard_of(getattr(factor_report, "standard",
                                                "—"))),
            # v0.1.355 (D335) -- the summary and the notes carry their codes
            (T("Factored"), T(factor_report.summary())),
        ]))
        for note in getattr(factor_report, "notes", None) or []:
            story.append(Paragraph(
                f"&nbsp;&nbsp;&nbsp;• {escape(str(T(note)))}", body))
        # v0.1.449 (D408) — on a Ky or a Newmark run, what the reported
        # values are under the standard: the coefficient and the
        # displacement are those of the factored model, and the factor
        # printed beside them is an over-design factor. The sentence the
        # window's notes panel prints (``MainWindow._factor_report_notes``;
        # ``shows_factor``: this report gives the factor of the critical
        # surface too), for the run (``run_caption``: a Newmark displacement
        # of any method makes it a Newmark run, D397). Only when some method
        # has a critical surface: with none there is no coefficient and no
        # factor to qualify (review of 0.1.449). On any other run nothing is
        # added, and the report is the one it was.
        seismic = run_caption(list(results.values()), factor_report)
        if seismic in (KY, NEWMARK) and any(
                getattr(r, "critical", None) is not None
                for r in results.values()):
            note = standard_note(seismic, factor_report, shows_factor=True)
            story.append(Paragraph(
                f"&nbsp;&nbsp;&nbsp;• {escape(str(T(note)))}", body))
    # The caption follows the value printed: with partial factors on the
    # inputs the number is an over-design factor, which must exceed 1.
    fs_label = (T("Over-design Factor") if factored
                else T("Factor of Safety (FS)"))
    fs_short = T("ODF") if factored else T("FS")

    # ---- 4. Material Properties -----------------------------------
    section(T("Material Properties"))
    story.append(_materials_table(project, body, T))

    # ---- 5. Global Minimums ---------------------------------------
    section(T("Global Minimums"))
    for mid in method_ids:
        res = results.get(mid)
        story.append(Paragraph(T("Method: {0}").format(name_of(mid)),
                               h_method))
        if res is None or res.critical is None:
            story.append(Paragraph(T("No valid critical surface found."),
                                   body))
            continue
        crit = res.critical
        surf = crit.surface
        # v0.1.449 (D408) — the number at the head is the one the run
        # minimised (``reported_caption``, asked of the result): on a Ky run
        # the critical surface is the one with the lowest Ky, and on a
        # Newmark run the one that moves the most (the lowest Ky; with upslope
        # sliding, since Slip2D 0.1.499, the largest NET displacement, which
        # the result says with ``net_newmark``), and its factor need not be
        # the lowest. The block wrote that factor under «Over-design Factor»
        # as if it were the minimum (1.5463 on the demo slope with c = 20 kPa
        # and a standard of 1.05, where the lowest admissible factor is
        # 1.4559), and neither the Ky nor the displacement anywhere.
        caption = reported_caption(res, factor_report)
        seismic_head = _seismic_rows(crit, caption, project, T, res=res)
        rows = seismic_head or [(fs_label, _fmt(crit.fos, 4))]
        # v0.1.448 (D404) — whose the surface is, when the user drew it: the
        # critical surface competes over every surface the run analysed
        # (D58), so a hand-drawn one can be the global minimum, and the block
        # read exactly as one of the search's. Asked by the rule the windows,
        # the API and the back analysis ask, which moved to the core for this
        # (the core does not import the engine): a result without the user's
        # list writes no row. The words are the windows' since D401
        # (``surface_note``), one name for one thing.
        if is_user_surface_of(res, crit):
            rows.append((T("Surface"), T("Defined by the user")))
        if seismic_head:
            # v0.1.449 (D408) — the factor as a datum of THIS surface, under
            # the caption of the standard, never as a minimum; and, when the
            # project applies a kh of its own, at that kh, which is said:
            # the Ky beside it is solved over kh from zero (the rule is
            # ``factor_kh``, in the core, which Interpret asks too since
            # v0.1.452, D409; the two write the kh with «%g»)
            kh = factor_kh(crit)
            label = (T("{0} of this surface").format(fs_label) if kh == 0.0
                     else T("{0} of this surface, kh = {1:g}").format(
                         fs_label, kh))
            rows.append((label, _fmt(crit.fos, 4)))
        if hasattr(surf, "centre_x") and surf.centre_x is not None:
            rows += [
                (T("Centre"), f"({_fmt(surf.centre_x)}, "
                              f"{_fmt(surf.centre_y)})"),
                (T("Radius"), _fmt(surf.radius)),
            ]
        # v0.1.447 (D424) — a polyline (a non-circular search's, or one the
        # user drew) wrote its factor and its area alone. It is identified
        # as the reference's report does: the axis its moments were taken
        # about, kept only by the methods that took one (Bishop and the
        # Ordinary; Janbu has no axis, and Spencer and GLE do not keep
        # theirs), its two ends, and its vertices further down. A circle, a
        # composite and a weak-layer clip carry no polyline and go through
        # the rows below, unchanged.
        if polyline_points(surf) is not None:
            axis = (getattr(crit, "details", None) or {}).get("moment_axis")
            if axis is not None:
                rows.append((T("Axis Location"),
                             f"({_fmt(axis[0])}, {_fmt(axis[1])})"))
            (pxl, pyl), (pxr, pyr) = surface_ends(surf)
            rows += [
                (T("Left Slip Surface Endpoint"),
                 f"({_fmt(pxl)}, {_fmt(pyl)})"),
                (T("Right Slip Surface Endpoint"),
                 f"({_fmt(pxr)}, {_fmt(pyr)})"),
            ]
        if (getattr(surf, "x_left", None) is not None
                and getattr(surf, "x_right", None) is not None):
            # v0.1.447 (D424) — from the core's rule, the one the engine's
            # ``slope_intercepts`` asks: bit for bit what this block wrote
            # (its own ``x_left`` and ``base_y_at`` there)
            (x_l, y_l), (x_r, y_r) = surface_ends(surf)
            rows += [
                (T("Left Slip Surface Endpoint"),
                 f"({_fmt(x_l)}, {_fmt(y_l)})"),
                (T("Right Slip Surface Endpoint"),
                 f"({_fmt(x_r)}, {_fmt(y_r)})"),
            ]
        # Slice-area sum
        try:
            if getattr(crit.slices, "wedge_fields", None) is not None:
                # v0.1.464 (D357) -- Sarma's wedges: their polygons
                area = sum(sl.area for sl in crit.slices.slices)
            else:
                area = sum(sl.width * max(
                    0.5 * ((sl.top_y_left - sl.base_y_left)
                           + (sl.top_y_right - sl.base_y_right)), 0.0)
                    for sl in crit.slices.slices)
            rows.append((T("Total Slice Area"), f"{_fmt(area)} m²"))
        except Exception:  # noqa: BLE001
            pass
        rows += _sarma_result_rows(crit, T)
        # v0.1.243 (D226b) — how the design standard classed each load on
        # this surface: whether a load drives depends on the surface, so it
        # is said here and not in the run's section.
        for name, text in _load_factor_rows(crit, T):
            # v0.1.436 (D415) -- a load the program named reads by its kind
            # and magnitude, which already say «load»: «Carga 'Carga
            # distribuida — 25.0 kN/m²'» said it twice (review of 0.1.436)
            shown = escape(str(load_of(name)))
            if load_name is not None and not getattr(name, "given", True):
                rows.append((shown, text))
            else:
                rows.append((T("Load '{0}'").format(shown), text))
        story.append(kv_table(rows))
        story.append(Spacer(1, 4))

    # ---- 5a. Global Minimum Coordinates ---------------------------
    # v0.1.447 (D424) — the vertices of each method's critical polyline,
    # as the reference's report lists them after the block; a report with
    # no polyline has no such section. The page rules of D351: no heading
    # at a page's foot (the room of ``table_heading``), the table repeats
    # its header row over a page break and fits the frame, and it is not
    # kept together whole (see ``h_table_method``).
    polylines = []
    for mid in method_ids:
        res = results.get(mid)
        crit = None if res is None else res.critical
        pts = None if crit is None else polyline_points(crit.surface)
        if pts:
            polylines.append((mid, pts))
    if polylines:
        story.append(CondPageBreak(table_room + 15 * mm))
        section(T("Global Minimum Coordinates"))
        for k, (mid, pts) in enumerate(polylines):
            table_heading(T("Method: {0}").format(name_of(mid)),
                          first=(k == 0))
            vrows = [[T("Vertex"), "X", "Y"]] + [
                [str(k), _fmt(x), _fmt(y)] for k, (x, y) in enumerate(pts, 1)]
            cw = [20, 40, 40]
            t = Table(vrows, colWidths=[c * width / sum(cw) for c in cw],
                      repeatRows=1)
            t.setStyle(_grid_style())
            story.append(t)
            story.append(Spacer(1, 4))

    # ---- 5b. Critical surface by method ---------------------------
    if figures:
        section(T("Critical Surface by Method"))
        story.extend(_figure_flowables(figures, results, fs_short,
                                       width, h_method, T, name_of,
                                       factor_report=factor_report,
                                       project=project))

    # ---- 5c. The views the user prepared --------------------------
    if extra_figures:
        section(T("Interpretation Views"))
        story.extend(_extra_figure_flowables(
            extra_figures, width, doc.height - 2 * _FRAME_PADDING, h_method))

    # ---- 6. Valid / Invalid Surfaces ------------------------------
    section(T("Valid / Invalid Surfaces"))
    # v0.1.187 (D160) — "Attempted" beside the population. Total is the
    # population the search ANALYSED; attempted is what it cost to get
    # it, and the two differ by the candidates a focus object removed,
    # which belong to neither of the first two columns.
    vi_rows = [[T("Method"), T("Valid"), T("Invalid"), T("Total"),
                T("Attempted")]]
    for mid in method_ids:
        res = results.get(mid)
        if res is None:
            vi_rows.append([name_of(mid), "—", "—", "—", "—"])
        else:
            v = res.valid_count
            iv = res.invalid_count
            at = getattr(res, "attempts", 0)
            vi_rows.append([name_of(mid), str(v), str(iv),
                            str(v + iv), str(at) if at else "—"])
    # v0.1.417 (D351) -- at the frame's width, as the rule above it: at
    # 164 mm the rule crossed its edges
    cw = [64, 24, 24, 24, 28]
    t = Table(vi_rows, colWidths=[c * width / sum(cw) for c in cw])
    t.setStyle(_grid_style())
    story.append(t)

    # ---- 7. Slice Data --------------------------------------------
    def slice_tables(evaluation, name):
        """The slices of one evaluation and, for Sarma's method, the faces
        of its wedges: the same for a global minimum and a chosen surface.
        ``name`` goes into a heading, so it comes escaped."""
        story.append(_slice_table(evaluation, project, T))
        story.append(Spacer(1, 8))
        # v0.1.468 (D357) -- the faces of Sarma's wedges, with the forces the
        # method solved on them (``result_rows.face_rows``)
        faces = _face_table(evaluation, project, T)
        if faces is not None:
            table_heading(" — ".join(
                t for t in (T("Faces of the Wedges"), name) if t))
            story.append(faces)
            story.append(Spacer(1, 8))

    story.append(PageBreak())
    section(T("Slice Data (Global Minimum Query)"))
    sliced = 0
    for mid in method_ids:
        res = results.get(mid)
        if res is None or res.critical is None:
            continue
        # v0.1.447 (D424) — not kept with its table: see ``h_table_method``
        # v0.1.449 (D408) — with the number the run minimised
        table_heading(
            T("Method: {0}").format(name_of(mid)) + " — " + _headline(
                res, factor_report, fs_short, project, T),
            first=(sliced == 0))
        sliced += 1
        slice_tables(res.critical, name_of(mid))

    # ---- 7b. The surfaces the caller chose ------------------------
    if surfaces:
        story.append(CondPageBreak(table_room + 15 * mm))
        section(T("Slice Data of Chosen Surfaces"))
        for k, (caption, evaluation) in enumerate(surfaces):
            text = escape(_written(caption))
            if text:
                table_heading(text, first=(k == 0))
            if getattr(getattr(evaluation, "slices", None), "slices", None):
                slice_tables(evaluation, text)
            else:
                story.append(Paragraph(
                    T("This surface could not be divided into slices."),
                    body))
                story.append(Spacer(1, 8))

    # ---- 8. List of Coordinates -----------------------------------
    story.append(PageBreak())
    section(T("List of Coordinates"))
    story.extend(_coordinates_flowables(project, h_method, T))

    # ---- Footer ----------------------------------------------------
    def _footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont(font["regular"], 7)
        canvas.setFillColor(colors.HexColor("#888"))
        # v0.1.355 -- the program's licence, AGPL-3.0-or-later: the footer
        # said GPL-3.0, which is not the licence of this program
        canvas.drawString(
            18 * mm, 8 * mm,
            "OGR Slip2D — OpenGeoRock Suite  ·  AGPL-3.0-or-later  ·  "
            "Samuel Sáez López")
        canvas.drawRightString(
            doc_.pagesize[0] - 18 * mm, 8 * mm,
            T("Page {0}").format(doc_.page))
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return output_path


def _written(text) -> str:
    """What somebody wrote in a field of the summary, without the spaces
    around it: empty when it is only spaces."""
    return str(text or "").strip()


def _same(text):
    """The report's text as written: the default of ``translate``."""
    return text


def _seismic_rows(crit, caption, project, T=_same, res=None) -> list:
    """The head rows of a method's «Global Minimums» block on a Ky or a
    Newmark run (v0.1.449, D408), empty on any other run.

    In the words the window uses for the same numbers
    (``ogr_gui.reported_quantity``): the Newmark displacement first when the
    run integrated one, in the project's unit (``displacement_in_units``, as
    Interpret prints it); the critical seismic coefficient; and a row that
    says why this surface is the critical one. Of this method's surfaces it
    is, on most runs, the one with the lowest Ky, which is what the search
    minimises under both modes (``surface_score``) and, without upslope
    sliding, the one that moves the most: the displacement of a rigid block
    does not increase with its critical acceleration (Newmark, 1965). With
    upslope sliding allowed the displacement is a net one (downslope minus
    upslope) and that premise fails, so since OGR Slip2D 0.1.499 (its D437)
    such a run publishes the surface of the LARGEST net displacement and
    says so on the result (``net_newmark``, asked with ``getattr`` as
    ``reported_caption`` asks ``objective``: the core does not import the
    engine); the row then says that. The factor of the surface follows, as
    a datum of it.

    v0.2.13 — ``res``, the method's result, to ask it which surface it
    published. ``None`` (or a result without the field) is the lowest-Ky
    row of always."""
    if caption not in (KY, NEWMARK):
        return []
    details = getattr(crit, "details", None) or {}
    rows = []
    if caption == NEWMARK:
        value, unit = displacement_in_units(
            project, details["newmark_displacement"])
        rows.append((T("Newmark displacement"), "%.3f %s" % (value, unit)))
    rows.append((T("Critical seismic coefficient"),
                 _fmt(details.get("ky"), 4)))
    if getattr(res, "net_newmark", False):
        rows.append((T("Critical surface"),
                     T("the one with the largest net Newmark displacement "
                       "of this method")))
    else:
        rows.append((T("Critical surface"),
                     T("the one with the lowest Ky of this method")))
    return rows


def _headline(res, factor_report, fs_short, project, T=_same) -> str:
    """``«FS = 1.1081»`` -- the number a method's critical surface is
    reported by, as the headings of Slice Data and the captions of the
    figures write it after the method's name. The run's own
    (``reported_caption``, v0.1.449, D408): its Ky on a Ky run, its
    displacement on a Newmark run, and its factor otherwise, the text of
    always."""
    crit = res.critical
    caption = reported_caption(res, factor_report)
    details = getattr(crit, "details", None) or {}
    if caption == NEWMARK:
        value, unit = displacement_in_units(
            project, details["newmark_displacement"])
        return "%s = %.3f %s" % (T("Newmark displacement"), value, unit)
    if caption == KY:
        return "%s = %s" % (T("Ky"), _fmt(details.get("ky"), 4))
    return "%s = %s" % (fs_short, _fmt(crit.fos, 4))


def _figure_flowables(figures, results, fs_short, width, caption_style,
                      T=_same, name_of=None, *, factor_report=None,
                      project=None):
    """One figure per method at the page's width, each under its caption:
    the method and the number it found, called what the run calls it
    (``_headline``)."""
    import io

    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image, KeepTogether
    out = []
    for mid, png in figures:
        res = results.get(mid)
        crit = getattr(res, "critical", None)
        caption = T("Method: {0}").format((name_of or _method_name)(mid))
        if crit is not None:
            caption += " — " + _headline(res, factor_report, fs_short,
                                         project, T)
        w, h = ImageReader(io.BytesIO(png)).getSize()
        out.append(KeepTogether([
            Paragraph(caption, caption_style),
            Image(io.BytesIO(png), width=width, height=width * h / max(w, 1)),
        ]))
    return out


#: What a section's heading and its rule take over the first figure, in pt.
_HEADING_ROOM = 40


def _extra_figure_flowables(figures, width, height, caption_style):
    """One figure per ``(caption, png)`` at the page's width, each under its
    caption. A tall one is made smaller, in proportion, until it fits a frame
    of ``height`` together with its caption and the section's heading:
    reportlab raises ``LayoutError`` with an image taller than its frame. A
    caption longer than half a page runs over it instead, and leaves the
    figure the other half.

    They come loose and not in a ``KeepTogether`` each: the caption's style
    keeps with what follows, as the section's heading and rule do, and the
    document gathers the run in one block. A ``KeepTogether`` INSIDE that
    block asks for an endless height (``KeepTogether.wrap``), so the block
    never fits and the heading stays alone on the page before."""
    import io

    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image
    out = []
    for caption, png in figures:
        room = height - _HEADING_ROOM
        text = _written(caption)
        if text:
            par = Paragraph(escape(text), caption_style)
            room -= (par.wrap(width, height)[1] + caption_style.spaceBefore
                     + caption_style.spaceAfter)
            out.append(par)
        w, h = ImageReader(io.BytesIO(png)).getSize()
        scale = min(width / max(w, 1), max(room, height / 2) / max(h, 1))
        out.append(Image(io.BytesIO(png), width=w * scale,
                         height=h * scale))
    return out


#: v0.1.434 (D412) -- the report's words for every time and permeability
#: unit the enums have (``ogr_core.project.units``): the others printed the
#: member's name title-cased, «Minutes», «M Day», «Mm Hour», in either
#: language. «ft/s» is no member, and went.
TIME_UNIT_WORDS = {"s": "seconds", "min": "minutes", "h": "hours",
                   "d": "days", "mo": "months", "yr": "years"}
PERMEABILITY_UNIT_WORDS = {"m/s": "meters/second", "m/day": "meters/day",
                           "m/year": "meters/year", "cm/s": "cm/second",
                           "mm/hour": "mm/hour"}


def _unit_label(enum_val, mapping):
    """Map an enum (by .value) to a friendly label, with fallbacks."""
    if enum_val is None:
        return "—"
    val = getattr(enum_val, "value", enum_val)
    if val in mapping:
        return mapping[val]
    # v0.1.434 (D412) -- a value with no label prints as it is stored («mo»,
    # «m/day»); the member's name title-cased read «M Day»
    return str(val)


def _search_method_name(mid: str) -> str:
    names = {
        "grid": "Grid Search",
        "slope": "Slope Search",
        "auto_refine": "Auto Refine Search",
        "block": "Block Search",
        "path": "Path Search",
        "simulated_annealing": "Simulated Annealing",
        # v0.1.433 (D411) -- it was missing: «Particle Swarm»
        "particle_swarm": "Particle Swarm Search",
    }
    return names.get(mid, str(mid).replace("_", " ").title())


def _grid_style():
    return TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a3a5c")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("FONTNAME", (0, 0), (-1, -1), report_fonts()["regular"]),
        ("FONTNAME", (0, 0), (-1, 0), report_fonts()["bold"]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#bbb")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#eef2f6")]),
        ("ALIGN", (1, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ])


def _materials_table(project, body, T=_same):
    from reportlab.lib.units import mm
    mats = project.materials
    header = [T("Property")] + [mm_name(mat) for mat in mats]
    rows = [header]

    def srow(label, fn):
        return [label] + [fn(mat) for mat in mats]

    def strength_type(mat):
        shown = getattr(mat.strength, "DISPLAY_NAME", None)
        return T(shown) if shown else type(mat.strength).__name__

    def _param(mat, key):
        params = getattr(mat.strength, "params", None)
        if isinstance(params, dict) and key in params:
            return params[key]
        return getattr(mat.strength, key, None)

    rows.append(srow(T("Strength Type"), strength_type))
    rows.append(srow(T("Unit Weight") + " [kN/m³]",
                     lambda m: _fmt(getattr(m, "unit_weight", None), 1)))
    # v0.1.60 — only report γsat for materials that actually use it, so the
    # report never states a weight the analysis did not apply.
    rows.append(srow(T("Sat. Unit Weight") + " [kN/m³]",
                     lambda m: _fmt(getattr(m, "sat_unit_weight", None), 1)
                     if getattr(m, "use_sat_unit_weight", False) else "—"))
    rows.append(srow(T("Cohesion") + " [kPa]",
                     lambda m: _fmt(_param(m, "cohesion"), 1)))
    # v0.1.370 (D344) -- "[°]" in both languages, as the slice table writes
    # φ: "[deg]" read as English in the Spanish report
    rows.append(srow(T("Friction Angle") + " [°]",
                     lambda m: _fmt(_param(m, "friction_angle"), 1)))
    ncol = len(mats) + 1
    w0 = 50 * mm
    wc = (project_width(project) - w0) / max(len(mats), 1)
    t = Table(rows, colWidths=[w0] + [wc] * len(mats))
    t.setStyle(_grid_style())
    return t


def project_width(project):
    """The width a flowable may take on the report's page: A4 minus the
    18 mm margins minus the frame's padding (v0.1.417, D351 -- without the
    padding the full-width tables stood 2 mm out of the frame each side)."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    return A4[0] - 36 * mm - 2 * _FRAME_PADDING


def mm_name(mat):
    return getattr(mat, "name", "Material")


def _load_factor_rows(crit, T=_same) -> list:
    """``[(load name, "variable, drives the sliding: × 1.5")]`` for the loads
    a design standard factored on ``crit``'s surface; empty without one."""
    factors = getattr(getattr(crit, "slices", None), "load_factors", None)
    if not factors:
        return []
    return [(name,
             (T("{0}, drives the sliding: × {1:g}") if drives
              else T("{0}, resists the sliding: × {1:g}")).format(
                  T(f"{action}"), factor))
            for _load_id, (action, drives, factor, name) in factors.items()]


def _slice_table(crit, project, T=_same):
    """The table of the slices of ``crit``, one row per slice.

    What it publishes, column by column: the width in m; the weight per metre
    of slope in kN/m (the factored one, beside its factor, when a design
    standard applied one); the material the base cuts; its c in kPa and φ in
    degrees, as the material's strength model stores them, or «—» when the
    model has no such parameter (OGR Core 0.2.18, D205 of OGR Slip2D: a power
    curve or Hoek-Brown has neither, and the table printed 0 and 0); the base
    inclination α; «Base σ», the TOTAL normal stress N/l, and «Shear str.»,
    the shear strength τ_f per unit length of base, both in kPa by
    ``slice_stress``, the rule the window of Interpret applies to the same
    arrays; and the pore pressure u at the base in kPa. c, φ and α carry one
    decimal.
    """
    from reportlab.lib.units import mm
    # v0.2.15 (D455 of OGR Slip2D) -- the weight is a force per metre of
    # slope (``LEMResult``), in kN/m as the face table below writes its PW,
    # E, E′ and X: one unit for every force per metre (the owner, 2026-11-28)
    header = ["#", T("Width") + "\n[m]", T("Weight") + "\n[kN/m]",
              T("Base\nMat."), "c\n[kPa]", "φ\n[°]", "α\n[°]",
              T("Base σ") + "\n[kPa]", T("Shear str.") + "\n[kPa]",
              "u\n[kPa]"]
    slices = crit.slices.slices
    # v0.1.242 (D226a) — the permanent-action factor each weight carries,
    # beside it, when the run applied one: the weight column is the
    # FACTORED weight, and a reader checking it by hand needs the factor.
    weighted = any(getattr(sl, "weight_factor", 1.0) != 1.0
                   for sl in slices)
    if weighted:
        header.insert(3, T("Weight\nfactor"))
    rows = [header]
    fos = crit.fos
    for i, sl in enumerate(slices):
        mat = sl.material
        # v0.2.18 (D205 of OGR Slip2D) -- no default: a material whose model
        # has no c or no φ (a power curve, Hoek-Brown, an undrained clay)
        # prints «—», as ``slice_rows`` publishes None for it. Both fell
        # back to 0, so the table showed a material that does not exist.
        c = phi = None
        if mat is not None:
            params = getattr(mat.strength, "params", None)
            if isinstance(params, dict):
                c = params.get("cohesion")
                phi = params.get("friction_angle")
            else:
                c = getattr(mat.strength, "cohesion", None)
                phi = getattr(mat.strength, "friction_angle", None)
        # v0.1.468 (D453) -- the STRESSES the columns say, N/l and τ_f: the
        # arrays are forces in kN/m (``LEMResult``, v0.1.107), and the table
        # printed them under its kPa, in every method; by the rule the panel
        # of Interpret divides them by (``result_rows.slice_stress``)
        bn = slice_stress(crit, "base_normal_force", sl)
        ss = slice_stress(crit, "base_shear_strength", sl)
        row = [
            str(i + 1),
            _fmt(sl.width, 3),
            _fmt(sl.weight, 1),
            mm_name(mat) if mat else "—",
            _fmt(c, 1), _fmt(phi, 1),
            _fmt(math.degrees(sl.base_angle), 1),
            _fmt(bn, 2),
            _fmt(ss, 2),
            _fmt(sl.pore_pressure, 1),
        ]
        if weighted:
            row.insert(3, _fmt(getattr(sl, "weight_factor", 1.0), 3))
        rows.append(row)
    w = project_width(project)
    cw = [8, 13, 15, 18, 11, 9, 11, 16, 17, 12]
    if weighted:
        cw.insert(3, 12)
    scale = w / sum(cw)
    t = Table(rows, colWidths=[c * scale for c in cw], repeatRows=1)
    st = _grid_style()
    st.add("FONTSIZE", (0, 0), (-1, -1), 6.5)
    st.add("ALIGN", (0, 0), (-1, -1), "CENTER")
    t.setStyle(st)
    return t


#: v0.1.468 (D357) -- the words of Sarma's settings, as the Methods page
#: shows them (``project_settings_dialog``)
_SARMA_POLICY = {"bisector": "Bisector", "mean_normal": "Mean normal",
                 "vertical": "Vertical faces",
                 # v0.1.471 (D357)
                 "optimized_global": "Optimised, global minimum",
                 "optimized_all": "Optimised, all surfaces"}
_SARMA_STRENGTH = {"materials": "From the materials", "given": "Given c and φ",
                   "none": "No face strength"}
_SARMA_SENSE = {"fixed": "Fixed: the upper wedge moves down",
                "kinematic": "Kinematic: the rigid wedges' own"}


def _sarma_settings_rows(project, T=_same) -> list:
    """The rows of Sarma's own settings (``settings.sarma``) for the
    report's Analysis Options (v0.1.468, D357)."""
    sa = project.settings.sarma
    rows = [
        # the setting as the Methods page names it: the wedges a surface
        # gets are its own row in Global Minimums (the review of 0.1.468:
        # both were «Number of Wedges», 25 and 19). v0.2.10 (Slip2D D454)
        # -- the number ASKED FOR, not the least: a surface gets more wedges
        # where a vertex, a contact or a water-table cut adds a boundary,
        # and fewer where a division is dropped on a straight stretch of
        # one Mohr-Coulomb material
        (T("Number of Wedges Asked For"), sa.num_slices),
        (T("Face Angles"), T(_SARMA_POLICY.get(sa.slice_angles,
                                               sa.slice_angles))),
        (T("Face Strength"), T(_SARMA_STRENGTH.get(sa.interslice_strength,
                                                   sa.interslice_strength))),
    ]
    if sa.interslice_strength == "given":
        rows += [(T("Face Cohesion") + " [kPa]", _fmt(sa.interslice_cohesion)),
                 (T("Face Friction Angle") + " [°]",
                  _fmt(sa.interslice_phi))]
    rows += [
        (T("Boundaries at Material Contacts"),
         T("At every contact") if sa.boundaries_at_materials
         else T("Not at contacts")),
        (T("Sense of the Face Shear"), T(_SARMA_SENSE.get(sa.shear_sense,
                                                         sa.shear_sense))),
        (T("Tolerance"), sa.tolerance),
        (T("Maximum Iterations"), sa.max_iterations),
    ]
    return rows


def _sarma_result_rows(crit, T=_same) -> list:
    """The rows a critical surface of Sarma's method adds to its Global
    Minimums block (v0.1.468, D357): Kc at F = 1 (Sarma 1973), the least
    |q| of the faces (how near the root sits to a pole, D451), the largest
    force over the vertical load, the wedges and the faces made vertical.
    None for another method."""
    d = getattr(crit, "details", None) or {}
    if "sarma_kc" not in d:
        return []
    faces = getattr(getattr(crit, "slices", None), "faces", None)
    rows = [(T("Kc at F = 1"), _fmt(d.get("sarma_kc"), 4)),
            (T("Least |q| of the Faces"), _fmt(d.get("sarma_min_abs_q"), 3)),
            (T("Largest Force / Vertical Load"),
             _fmt(d.get("sarma_max_force_ratio"), 3))]
    if faces:
        rows.append((T("Number of Wedges"), len(faces) - 1))
    rows.append((T("Faces Made Vertical"), int(d.get("sarma_verticalized")
                                               or 0)))
    if d.get("sarma_angle_mode"):
        # v0.1.471 (D357) -- the optimiser of the faces: where it started
        # and the factor there, so the gain it made can be read
        policy = d.get("sarma_start_policy")
        rows += [(T("Faces Optimised From"),
                  T(_SARMA_POLICY.get(policy, policy or ""))),
                 (T("Factor Before Optimising"),
                  _fmt(d.get("sarma_start_fos"), 4))]
    return rows


def _face_table(crit, project, T=_same):
    """The faces of the wedges of a critical surface of Sarma's method, with
    the forces the method solved on them (``result_rows.face_rows``), or
    None for any other result (v0.1.468, D357)."""
    rows_in = face_rows(crit)
    if not rows_in:
        return None
    header = ["#", "x\n[m]", "y\n[m]", "θ\n[°]", T("Length") + "\n[m]",
              "PW\n[kN/m]", "c̄\n[kPa]", "φ̄\n[°]", "E\n[kN/m]",
              "E′\n[kN/m]", "X\n[kN/m]"]
    rows = [header]
    for r in rows_in:
        # from 1, as the wedges of the slice table above
        rows.append([str(r["index"] + 1), _fmt(r["x_base"], 2),
                     _fmt(r["y_base"], 2),
                     _fmt(r["angle_deg"], 1), _fmt(r["length"], 2),
                     _fmt(r["water_force"], 1), _fmt(r["cohesion"], 1),
                     _fmt(r["friction_angle"], 1), _fmt(r["E"], 1),
                     _fmt(r["E_effective"], 1), _fmt(r["X"], 1)])
    w = project_width(project)
    cw = [7, 11, 11, 10, 11, 12, 11, 10, 14, 14, 14]
    scale = w / sum(cw)
    t = Table(rows, colWidths=[c * scale for c in cw], repeatRows=1)
    st = _grid_style()
    st.add("FONTSIZE", (0, 0), (-1, -1), 6.5)
    st.add("ALIGN", (0, 0), (-1, -1), "CENTER")
    t.setStyle(st)
    return t


def _coordinates_flowables(project, h_method, T=_same):
    """Return a flat list of flowables: a heading + coordinate table
    per boundary. Wrapping each (heading, table) pair in KeepTogether
    keeps them on the same page."""
    from reportlab.lib.units import mm
    from reportlab.platypus import Table, Spacer, KeepTogether, Paragraph
    out = []

    def coord_table(verts):
        rows = [["X", "Y"]] + [[_fmt(v.x), _fmt(v.y)] for v in verts]
        t = Table(rows, colWidths=[25 * mm, 25 * mm])
        t.setStyle(_grid_style())
        return t

    for b in project.boundaries:
        label = T(b.btype.display_name)
        out.append(KeepTogether([
            Paragraph(label, h_method),
            coord_table(b.polyline.vertices),
            Spacer(1, 6),
        ]))
    return out
