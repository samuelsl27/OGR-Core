# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
v0.2.37 — the water level symbol of the annotation layer (D530 of OGR Slip2D).

An inverted triangle with its tip on the water line and two short strokes
under it, as the drawings mark it.

Invariants:

* one point, the tip; saved and read back with the project; never geometry;
* the primitives are the mark at the point and, with a text, its label, to
  the right of the triangle and wholly over the water line (v0.2.39: it was
  centred on the tip, and the line struck it through);
* the shape is written once (``water_level_strokes``), and the DXF writes it
  at the point given, y up, whatever the drawing's unit;
* a project without one is written as before.
"""
from __future__ import annotations

import os
import tempfile

LAYER = "OGR_X_DRAWING"
AT = (12.5, 7.25)


def _level(text="", at=AT, **style):
    from ogr_core.annotations import (Annotation, AnnotationKind,
                                      AnnotationStyle)
    return Annotation(kind=AnnotationKind.WATER_LEVEL, points=[at],
                      text=text, style=AnnotationStyle(**style))


def _project(*annotations):
    from ogr_core.project.demo import build_demo_project
    p = build_demo_project()
    for a in annotations:
        p.annotations.add(a)
    return p


class TestTheKind:
    def test_it_goes_round_the_file(self):
        from ogr_core.annotations import AnnotationKind
        from ogr_core.project import Project
        p = _project(_level("NF 7.25"))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "a.ogr")
            p.save(path)
            back = list(Project.load(path).annotations)
        assert [a.to_dict() for a in back] == [
            a.to_dict() for a in p.annotations]
        assert back[0].kind is AnnotationKind.WATER_LEVEL
        assert back[0].to_dict()["kind"] == "water_level"

    def test_it_never_becomes_geometry(self):
        from ogr_core.annotations import to_boundary_points
        a = _level()
        assert to_boundary_points(a) is None
        a.points = [AT, (20.0, 7.25)]       # nor with a point too many
        assert to_boundary_points(a) is None
        assert not a.closed and not a.convertible


class TestThePrimitives:
    def test_with_and_without_text(self):
        from ogr_core.annotations.drawing import Label, Mark, primitives
        assert primitives(_level()) == [Mark("water_level", AT)]
        assert primitives(_level("NF")) == [Mark("water_level", AT),
                                            Label("NF", AT, "above_right")]

    def test_its_text_clears_the_triangle_and_the_line(self):
        from ogr_core.annotations.drawing import (ABOVE_RIGHT_PX,
                                                  water_level_strokes)
        right, up = ABOVE_RIGHT_PX
        assert right > max(x for x, _y in water_level_strokes()[0][0])
        assert up > 0.0

    def test_hidden_or_with_no_point_it_is_not_drawn(self):
        from ogr_core.annotations.drawing import primitives
        a = _level("NF")
        a.points = []
        assert primitives(a) == []
        assert primitives(_level("NF", visible=False)) == []

    def test_the_shape(self):
        from ogr_core.annotations.drawing import (WATER_LEVEL_PX,
                                                  water_level_strokes)
        assert WATER_LEVEL_PX == 12.0
        assert water_level_strokes() == water_level_strokes(12.0)
        (tri, c0), (s1, c1), (s2, c2) = water_level_strokes(100.0)
        assert (c0, c1, c2) == (True, False, False)
        want = [((0, 0), (-50, 100), (50, 100)), ((-35, -25), (35, -25)),
                ((-20, -45), (20, -45))]
        for got, exp in zip((tri, s1, s2), want):
            assert len(got) == len(exp)
            for (x, y), (ex, ey) in zip(got, exp):
                assert abs(x - ex) < 1e-9 and abs(y - ey) < 1e-9


class TestTheDrawing:
    @staticmethod
    def _export(project, unit="m"):
        import ezdxf
        from ogr_core.dxf.exporter import ExportOptions, export_dxf
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "a.dxf")
            rep = export_dxf(project, path, ExportOptions(unit=unit))
            assert rep.ok, rep.error
            doc = ezdxf.readfile(path)
        return rep, [e for e in doc.modelspace() if e.dxf.layer == LAYER]

    def test_its_three_polylines_stand_at_the_point(self):
        from ogr_core.dxf.exporter import _diagonal
        p = _project(_level("NF", line_style="dash", fill="#ff0000"))
        px = _diagonal(p) / 1000.0            # metres per pixel
        for unit, per_metre in (("m", 1.0), ("mm", 1000.0)):
            rep, ents = self._export(p, unit)
            lines = [e for e in ents if e.dxftype() == "LWPOLYLINE"]
            assert sorted(e.dxftype() for e in ents) == [
                "LWPOLYLINE"] * 3 + ["TEXT"]
            assert rep.entities[LAYER] == 4
            assert [bool(e.closed) for e in lines] == [True, False, False]
            # a symbol is drawn in a continuous line, whatever the style
            assert {e.dxf.linetype for e in lines} == {"Continuous"}
            pts = [[(x / per_metre, y / per_metre)
                    for x, y in e.get_points("xy")] for e in lines]
            want = [[(0, 0), (-6, 12), (6, 12)], [(-4.2, -3), (4.2, -3)],
                    [(-2.4, -5.4), (2.4, -5.4)]]
            for got, exp in zip(pts, want):
                assert len(got) == len(exp)
                for (x, y), (ex, ey) in zip(got, exp):
                    assert abs(x - (AT[0] + ex * px)) < 1e-6
                    assert abs(y - (AT[1] + ey * px)) < 1e-6

    def test_its_text_stands_right_of_the_triangle_over_the_line(self):
        # measured on the drawing, with a comma, which hangs below the
        # baseline: the box of the text and not the point it is placed by
        from ezdxf import bbox
        from ogr_core.dxf.exporter import _diagonal
        p = _project(_level("N.F. 18,00"))
        px = _diagonal(p) / 1000.0
        for unit, per_metre in (("m", 1.0), ("mm", 1000.0)):
            _rep, ents = self._export(p, unit)
            text = next(e for e in ents if e.dxftype() == "TEXT")
            triangle = next(e for e in ents if e.dxftype() == "LWPOLYLINE"
                            and e.closed)
            edge = max(x for x, _y in triangle.get_points("xy"))
            box = bbox.extents([text])
            assert box.extmin.x > edge
            assert box.extmin.y > AT[1] * per_metre
            at = text.get_placement()[1]
            assert abs(at.x / per_metre - (AT[0] + 10.0 * px)) < 1e-6
            assert abs(at.y / per_metre - (AT[1] + 2.0 * px)) < 1e-6

    def test_without_text_there_is_none(self):
        _rep, ents = self._export(_project(_level()))
        assert [e.dxftype() for e in ents] == ["LWPOLYLINE"] * 3
