# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.39 — the report prints the slices of the surfaces it is given (D533 of
OGR Slip2D): ``generate_report(..., surfaces=[(caption, evaluation)])``.

Invariants:

* without them the report draws what it drew, flowable by flowable;
* with them, a section «Slice Data of Chosen Surfaces» right after the
  global minimums' one, whose tables do not change;
* each surface goes under its caption, in the order given, with one row per
  slice and the numbers of ITS evaluation: width, weight, pore pressure and
  the stresses N/l and τ_f, not the global minimum's;
* a surface of Sarma's method carries the faces of its wedges behind;
* a surface with no slices says so, and a caption is text, not markup.

The reference is the evaluation handed in. The minimum and the chosen
surfaces differ in the number of slices and in every column compared, so a
table read from the wrong one fails.
"""
from __future__ import annotations

import math
import os
import tempfile
from types import SimpleNamespace

MINIMUM = "Slice Data (Global Minimum Query)"
CHOSEN = "Slice Data of Chosen Surfaces"
NO_SLICES = "This surface could not be divided into slices."
_WIDTH, _WEIGHT = "Width\n[m]", "Weight\n[kN/m]"
_SIGMA, _TAU, _U = "Base σ\n[kPa]", "Shear str.\n[kPa]", "u\n[kPa]"


def _evaluation(n, seed, faces=0, fos=1.25):
    """An evaluation of ``n`` slices whose numbers depend on ``seed``."""
    from ogr_core.materials import Material, MohrCoulomb
    mat = Material("Soil", MohrCoulomb(cohesion=5.0, friction_angle=30.0))
    slices = [SimpleNamespace(
        index=i, width=seed + 0.1 * i, weight=10.0 * seed + i, material=mat,
        base_angle=0.1, base_length=2.0 * seed, weight_factor=1.0,
        pore_pressure=seed + i) for i in range(n)]
    return SimpleNamespace(
        fos=fos, method_id="bishop_simplified", details={}, surface=None,
        base_normal_force=[100.0 * seed + i for i in range(n)],
        base_shear_strength=[50.0 * seed + i for i in range(n)],
        slices=SimpleNamespace(slices=slices, load_factors=None, faces=[
            SimpleNamespace(x_base=seed + j, y_base=0.0, x_top=seed + j,
                            y_top=4.0, theta=math.pi / 2, length=4.0,
                            water_force=0.0, cohesion=1.0, tan_phi=0.5,
                            angle_source="", strength_source="")
            for j in range(faces)]))


def _drawn(results=None, **kw) -> list:
    """``(kind, value)`` of what the report draws, in order: a paragraph's
    style and text, or the cells of a table of strings."""
    import ogr_core.report.report_generator as RG
    from ogr_core.project import Project
    from reportlab.platypus import Paragraph, Table
    real, drawn = RG.SimpleDocTemplate, []

    class Doc(real):
        def afterFlowable(self, f):
            if isinstance(f, Paragraph):
                drawn.append((f.style.name, f.getPlainText()))
            elif isinstance(f, Table):
                drawn.append(("table", [list(r) for r in f._cellvalues]))

    RG.SimpleDocTemplate = Doc
    try:
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "r.pdf")
            RG.generate_report(Project("Chosen"), results or {}, out, **kw)
            assert os.path.getsize(out) > 0
    finally:
        RG.SimpleDocTemplate = real
    return drawn


def _results(critical):
    return {"bishop_simplified": SimpleNamespace(
        critical=critical, valid_count=1, invalid_count=0, attempts=0)}


def _section(drawn, title) -> list:
    """What a section holds, without its title."""
    start = drawn.index(("OGRSection", title))
    end = next((i for i in range(start + 1, len(drawn))
                if drawn[i][0] == "OGRSection"), len(drawn))
    return drawn[start + 1:end]


def _titles(drawn) -> list:
    return [v for k, v in drawn if k == "OGRSection"]


def _assert_its_table(cells, evaluation):
    from ogr_core.result_rows import slice_stress
    slices = evaluation.slices.slices
    assert len(cells) == 1 + len(slices)
    for row, sl in zip(cells[1:], slices):
        got = dict(zip(cells[0], row))
        assert got[_WIDTH] == "%.3f" % sl.width
        assert got[_WEIGHT] == "%.1f" % sl.weight
        assert got[_U] == "%.1f" % sl.pore_pressure
        assert got[_SIGMA] == "%.2f" % slice_stress(
            evaluation, "base_normal_force", sl)
        assert got[_TAU] == "%.2f" % slice_stress(
            evaluation, "base_shear_strength", sl)


def _stable(drawn) -> list:
    """Without the summary's table, whose cells are flowables and which
    holds the date."""
    return [d for d in drawn if d[0] != "table"
            or all(isinstance(c, str) for r in d[1] for c in r)]


class TestTheSection:
    def test_without_surfaces_nothing_is_added(self):
        results = _results(_evaluation(4, 1.0))
        plain = _stable(_drawn(results))
        assert CHOSEN not in _titles(plain)
        for given in (None, []):
            assert _stable(_drawn(results, surfaces=given)) == plain

    def test_it_follows_the_global_minimums_which_do_not_change(self):
        results = _results(_evaluation(4, 1.0))
        plain = _drawn(results)
        got = _drawn(results, surfaces=[("User 1", _evaluation(6, 3.0))])
        want = _titles(plain)
        want.insert(want.index(MINIMUM) + 1, CHOSEN)
        assert _titles(got) == want
        assert _section(got, MINIMUM) == _section(plain, MINIMUM)
        assert len(_section(got, MINIMUM)[1][1]) == 1 + 4

    def test_its_texts_go_through_the_translation(self):
        es = {CHOSEN: "Elegidas", NO_SLICES: "Sin dovelas"}
        got = _drawn(surfaces=[("One", SimpleNamespace(slices=None))],
                     translate=lambda t: es.get(t, t))
        assert _section(got, "Elegidas") == [
            ("OGRMethod", "One"), ("OGRBody", "Sin dovelas")]


class TestTheTables:
    def test_each_surface_prints_its_own_slices_in_the_order_given(self):
        minimum, a, b = (_evaluation(4, 1.0), _evaluation(6, 3.0),
                         _evaluation(5, 2.0))
        got = _section(_drawn(_results(minimum), surfaces=[
            ("Second, FS = 1.300", a), ("First, FS = 1.400", b)]), CHOSEN)
        assert [k for k, _v in got] == ["OGRMethod", "table"] * 2
        assert got[0][1] == "Second, FS = 1.300"
        assert got[2][1] == "First, FS = 1.400"
        _assert_its_table(got[1][1], a)
        _assert_its_table(got[3][1], b)

    def test_a_surface_of_sarma_carries_its_faces(self):
        got = _section(_drawn(surfaces=[
            ("Wedges & co", _evaluation(3, 2.0, faces=4)),
            ("Plain", _evaluation(3, 3.0))]), CHOSEN)
        assert [k for k, _v in got] == ["OGRMethod", "table"] * 3
        assert got[2][1] == "Faces of the Wedges — Wedges & co"
        faces = got[3][1]
        assert [r[1] for r in faces[1:]] == ["2.00", "3.00", "4.00", "5.00"]
        assert got[4][1] == "Plain"


class TestWhatCannotBeDrawn:
    def test_a_surface_with_no_slices_says_so_and_the_next_goes_on(self):
        for nothing in (None, SimpleNamespace(slices=[])):
            got = _section(_drawn(surfaces=[
                ("Not cut", SimpleNamespace(slices=nothing, fos=None)),
                ("Cut", _evaluation(3, 2.0))]), CHOSEN)
            assert got[:2] == [("OGRMethod", "Not cut"),
                               ("OGRBody", NO_SLICES)]
            assert got[2] == ("OGRMethod", "Cut") and got[3][0] == "table"

    def test_a_surface_with_no_factor_prints_its_slices(self):
        ev = _evaluation(3, 2.0, fos=None)
        got = _section(_drawn(surfaces=[("No factor", ev)]), CHOSEN)
        _assert_its_table(got[1][1], ev)

    def test_a_caption_is_text_and_not_markup(self):
        caption = "A & B <b>x, FS < 1"
        got = _section(_drawn(surfaces=[
            (caption, _evaluation(3, 2.0, faces=2))]), CHOSEN)
        assert got[0] == ("OGRMethod", caption)
        assert got[2] == ("OGRMethod", "Faces of the Wedges — " + caption)

    def test_an_empty_caption_prints_none(self):
        for caption in ("", "  ", None):
            got = _section(_drawn(surfaces=[
                (caption, _evaluation(3, 2.0, faces=2))]), CHOSEN)
            assert [k for k, _v in got] == ["table", "OGRMethod", "table"]
            assert got[1][1] == "Faces of the Wedges"
