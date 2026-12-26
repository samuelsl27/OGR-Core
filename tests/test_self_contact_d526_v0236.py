# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.36 — a boundary that touches or folds back on itself is seen, said with
its point and refused, and the region builder does not raise with it (OGR
Slip2D, its D526, the owner's decision of 2026-12-25: refused on entering,
as a crossing is; a file already saved opens and is warned about).

Only a clean crossing of two segments was seen. A ground drawn (0, 0) (40, 0)
(25, 0) (15, 10) (0, 10) went in with no word and gave a factor of safety for
25 m of the 40 its author meant, and three of the shapes below raised
``'MultiPolygon' object has no attribute 'exterior'``.

The points and the areas are read off the drawings by hand.
"""
from __future__ import annotations

import json
import math
import tempfile
from pathlib import Path

import pytest

# name: (vertices, closed, how it meets itself, where)
CONTACTS = {
    "spike": ([(0, 0), (10, 0), (10, 10), (5, 10), (5, 15), (5, 10),
               (0, 10)], True, "touches", (5, 15)),
    # the same ring stored from its tip: the fold is at the closing vertex
    "spike_at_the_seam": ([(5, 15), (5, 10), (0, 10), (0, 0), (10, 0),
                           (10, 10), (5, 10)], True, "touches", (5, 15)),
    "two_lobes": ([(0, 0), (5, 5), (10, 0), (10, 10), (5, 5), (0, 10)],
                  True, "touches", (5, 5)),
    "vertex_on_a_side": ([(0, 0), (10, 0), (10, 10), (5, 0), (0, 10)],
                         True, "touches", (5, 0)),
    "overlapping_sides": ([(0, 0), (10, 0), (10, 5), (8, 0), (2, 0),
                           (0, 5)], True, "touches", (8, 0)),
    # the model that opened the record
    "ground_of_d526": ([(0, 0), (40, 0), (25, 0), (15, 10), (0, 10)],
                       True, "touches", (40, 0)),
    "open_spike_of_three": ([(0, 0), (10, 0), (5, 0)], False, "touches",
                            (10, 0)),
    "open_line_back_to_its_start": ([(0, 0), (10, 0), (10, 10), (0, 0)],
                                    False, "touches", (0, 0)),
    "crossing": ([(0, 0), (10, 10), (10, 0), (0, 10)], True, "crosses",
                 (5, 5)),
}

# Like them and valid: they went in before and still do.
VALID = {
    "vertex_near_a_side": ([(0, 0), (10, 0), (10, 10), (5, 0.001), (0, 10)],
                           True),
    "narrow_needle": ([(0, 0), (10, 0), (10, 10), (5.001, 10), (5, 15),
                       (4.999, 10), (0, 10)], True),
    "two_equal_in_a_row": ([(0, 0), (10, 0), (10, 0), (10, 10), (0, 10)],
                           True),
    "two_equal_in_a_row_open": ([(0, 0), (10, 0), (10, 0), (20, 5)], False),
    "first_repeated_at_the_end": ([(0, 0), (10, 0), (10, 10), (0, 10),
                                   (0, 0)], True),
    "triangle": ([(0, 0), (10, 0), (0, 10)], True),
    "straight_line_of_three": ([(0, 0), (5, 0), (10, 0)], False),
    "a_point": ([(3, 3)], False),
}

#: name: (scale, origin). A model in millimetres, one with UTM coordinates,
#: the two at once, and one of a centimetre with UTM coordinates.
FRAMES = {
    "metres": (1.0, (0.0, 0.0)),
    "millimetres": (1000.0, (0.0, 0.0)),
    "utm": (1.0, (651234.567, 4167890.123)),
    "utm_in_millimetres": (1000.0, (651234567.0, 4167890123.0)),
    "a_centimetre_in_utm": (0.001, (651234.567, 4167890.123)),
}

RAISED = ("two_lobes", "vertex_on_a_side", "overlapping_sides")


def _polyline(pts, closed, frame="metres"):
    from ogr_core.geometry import Polyline, Vertex
    k, (x0, y0) = FRAMES[frame]
    return Polyline(vertices=[Vertex(x0 + k * x, y0 + k * y)
                              for x, y in pts], closed=closed)


def _boundary(pts, closed=True, external=True, frame="metres"):
    from ogr_core.geometry import Boundary, BoundaryType
    return Boundary(polyline=_polyline(pts, closed, frame),
                    btype=(BoundaryType.EXTERNAL if external
                           else BoundaryType.MATERIAL))


def _is_at(got, where, frame="metres"):
    """Whether ``got`` is the point ``where`` of the drawing, to a millionth
    of its 10 m."""
    k, (x0, y0) = FRAMES[frame]
    return (got is not None and len(got) == 2
            and math.dist(got, (x0 + k * where[0], y0 + k * where[1]))
            <= 1e-5 * k)


def _refusal(pts, closed, frame="metres"):
    from ogr_core.geometry import BoundaryType
    from ogr_core.project.rules import polyline_refusal
    return polyline_refusal(BoundaryType.MATERIAL,
                            _polyline(pts, closed, frame))


def _check_contact(name):
    """The function, the refusal and the inspection: seen, of its kind and
    at its point."""
    from ogr_core.geometry import has_self_intersections
    from ogr_core.geometry.cleanup import inspect_boundaries
    from ogr_core.project.rules import SELF_INTERSECTING
    pts, closed, kind, where = CONTACTS[name]
    assert has_self_intersections(_polyline(pts, closed)) is True

    why = _refusal(pts, closed)
    assert why is not None and why.code == "self_intersecting", why
    assert (why.message == SELF_INTERSECTING) is (kind == "crosses"), why
    assert _is_at(why.point, where), why

    from ogr_core.geometry import self_contact
    found = self_contact(_polyline(pts, closed))
    assert found.kind == kind and found.point == why.point, found

    row = json.loads(json.dumps(inspect_boundaries(
        [_boundary(pts, closed, external=closed)])))["boundaries"][0]
    assert row["self_intersects"] is True
    assert row["self_contact"] == kind
    assert row["self_contact_at"] == list(why.point), row


class TestEachShapeIsSeenAndRefusedWithItsPoint:

    def test_a_spike(self):
        _check_contact("spike")

    def test_a_spike_at_the_seam_of_the_ring(self):
        _check_contact("spike_at_the_seam")

    def test_two_lobes_joined_at_a_vertex(self):
        _check_contact("two_lobes")

    def test_a_vertex_on_a_side_that_is_not_its_own(self):
        _check_contact("vertex_on_a_side")

    def test_two_sides_that_overlap(self):
        _check_contact("overlapping_sides")

    def test_the_ground_of_d526(self):
        _check_contact("ground_of_d526")

    def test_an_open_spike_of_three_vertices(self):
        _check_contact("open_spike_of_three")

    def test_an_open_line_back_to_its_start(self):
        _check_contact("open_line_back_to_its_start")

    def test_a_crossing(self):
        _check_contact("crossing")

    def test_the_texts(self):
        from ogr_core.project.rules import SELF_INTERSECTING, SELF_TOUCHING
        assert SELF_INTERSECTING == ("The edit makes the boundary cross "
                                     "itself.")
        assert SELF_TOUCHING == ("The edit makes the boundary touch itself "
                                 "or fold back on itself.")

    def test_every_door_of_the_rule_asks_it(self):
        """Adding a boundary and converting one, of the types that are
        lines too."""
        from ogr_core.geometry import BoundaryType
        from ogr_core.project.demo import build_demo_project
        from ogr_core.project.rules import (boundary_refusal,
                                            conversion_refusal)
        p = build_demo_project()
        pts, closed, _kind, where = CONTACTS["open_spike_of_three"]
        why = boundary_refusal(p, BoundaryType.WEAK_LAYER,
                               polyline=_polyline(pts, closed))
        assert why.code == "self_intersecting" and _is_at(why.point, where)
        spike = _boundary(pts, closed, external=False)
        p.boundaries.append(spike)
        why = conversion_refusal(p, spike, BoundaryType.PIEZOMETRIC)
        assert why.code == "self_intersecting" and _is_at(why.point, where)

    def test_a_refusal_of_something_else_has_no_point(self):
        from ogr_core.geometry import BoundaryType
        from ogr_core.project.rules import polyline_refusal
        why = polyline_refusal(BoundaryType.EXTERNAL,
                               _polyline([(0, 0), (1, 0)], False))
        assert why.code == "external_not_closed" and why.point is None


def _check_valid(name):
    from ogr_core.geometry.cleanup import inspect_boundaries
    pts, closed = VALID[name]
    assert _refusal(pts, closed) is None
    row = inspect_boundaries(
        [_boundary(pts, closed, external=False)])["boundaries"][0]
    assert row["self_intersects"] is False
    assert row["self_contact"] is None and row["self_contact_at"] is None


class TestTheValidOnesStillEnter:

    def test_vertex_near_a_side(self):
        _check_valid("vertex_near_a_side")

    def test_narrow_needle(self):
        _check_valid("narrow_needle")

    def test_two_equal_in_a_row(self):
        _check_valid("two_equal_in_a_row")

    def test_two_equal_in_a_row_open(self):
        _check_valid("two_equal_in_a_row_open")

    def test_first_repeated_at_the_end(self):
        _check_valid("first_repeated_at_the_end")

    def test_triangle(self):
        _check_valid("triangle")

    def test_straight_line_of_three(self):
        _check_valid("straight_line_of_three")

    def test_a_point(self):
        _check_valid("a_point")

    def test_two_equal_in_a_row_are_counted_as_a_duplicate(self):
        from ogr_core.geometry.cleanup import inspect_boundaries
        for name in ("two_equal_in_a_row", "first_repeated_at_the_end"):
            row = inspect_boundaries(
                [_boundary(*VALID[name])])["boundaries"][0]
            assert row["duplicate_vertices"] == 1, name


def _check_frame(frame):
    """Every shape and every valid one, with its point; and a vertex over
    the side of ``vertex_on_a_side`` at half and at twice a millionth of the
    diagonal of its 10 x 10 box."""
    for name, (pts, closed, kind, where) in CONTACTS.items():
        why = _refusal(pts, closed, frame)
        assert why is not None, name
        assert ("cross" in why.message) == (kind == "crosses"), name
        assert _is_at(why.point, where, frame), (name, why)
    for name, (pts, closed) in VALID.items():
        assert _refusal(pts, closed, frame) is None, name
    tol = 1e-6 * math.hypot(10, 10)
    for gap, seen in ((0.5 * tol, True), (2.0 * tol, False)):
        pts = [(0, 0), (10, 0), (10, 10), (5, gap), (0, 10)]
        assert (_refusal(pts, True, frame) is not None) is seen, gap


class TestTheToleranceIsRelative:

    def test_metres(self):
        _check_frame("metres")

    def test_millimetres(self):
        _check_frame("millimetres")

    def test_utm(self):
        _check_frame("utm")

    def test_utm_in_millimetres(self):
        _check_frame("utm_in_millimetres")

    def test_a_centimetre_in_utm(self):
        _check_frame("a_centimetre_in_utm")

    def test_the_size_of_the_model_does_not_count(self):
        """A lens of 1 cm whose vertex is 1e-6 m off its side: valid when it
        is drawn, and valid in the inspection of a model of 1 km."""
        from ogr_core.geometry.cleanup import inspect_boundaries
        k = 0.001
        lens = [(k * x, k * y) for x, y in
                [(0, 0), (10, 0), (10, 10), (5, 0.001), (0, 10)]]
        assert _refusal(lens, True) is None
        rep = inspect_boundaries(
            [_boundary([(-500, -500), (500, -500), (500, 500), (-500, 500)]),
             _boundary(lens, True, external=False)])
        assert rep["tolerance"] > 1e-3
        assert rep["boundaries"][1]["self_intersects"] is False


def _check_no_regions(name):
    from ogr_core.geometry import build_regions
    found: list = []
    across = _boundary([(-1, 7), (11, 7)], False, external=False)
    assert build_regions(_boundary(CONTACTS[name][0]), []) == []
    assert build_regions(_boundary(CONTACTS[name][0]), [across],
                         welds=found, extensions=found) == []
    assert found == []


class TestTheRegionBuilder:

    def test_no_regions_with_two_lobes(self):
        _check_no_regions("two_lobes")

    def test_no_regions_with_vertex_on_a_side(self):
        _check_no_regions("vertex_on_a_side")

    def test_no_regions_with_overlapping_sides(self):
        _check_no_regions("overlapping_sides")

    def test_nor_with_a_crossing_that_raised_too(self):
        from ogr_core.geometry import build_regions
        ring = [(0, 0), (10, 0), (10, 10), (4, -2), (0, 10)]
        assert build_regions(_boundary(ring), []) == []

    def test_a_saved_spike_keeps_its_region(self):
        """A square of 10 x 10 with a spike of no width, and the ground of
        D526: a trapezium of 25 and 15 m, 10 m high."""
        from ogr_core.geometry import build_regions
        for name, area in (("spike", 100.0), ("ground_of_d526", 200.0)):
            got = build_regions(_boundary(CONTACTS[name][0]), [])
            assert len(got) == 1, name
            assert got[0].area == pytest.approx(area), name

    def test_a_lens_that_touches_itself_is_the_two_it_could_be(self):
        """A saved one goes on giving its two lobes of 25 m2, which are the
        regions of the two lenses that share the vertex."""
        from ogr_core.geometry import build_regions
        box = _boundary([(-20, -20), (40, -20), (40, 40), (-20, 40)])
        lenses = ([CONTACTS["two_lobes"][0]],
                  [[(0, 0), (5, 5), (0, 10)], [(10, 0), (10, 10), (5, 5)]])
        for drawn in lenses:
            areas = sorted(r.area for r in build_regions(
                box, [_boundary(r, True, external=False) for r in drawn]))
            assert areas == [pytest.approx(25.0), pytest.approx(25.0),
                             pytest.approx(3550.0)]


def _check_saved(name):
    from ogr_core.geometry.cleanup import inspect_boundaries
    from ogr_core.project import Project
    from ogr_core.project.demo import build_demo_project
    from ogr_core.project.rules import (contacts_extended,
                                        contacts_welded)
    pts, _closed, kind, where = CONTACTS[name]
    p = build_demo_project()
    p.boundaries = [_boundary(pts)]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "saved.ogr"
        p.save(path)
        q = Project.load(path)
    ring = q.external_boundary().polyline
    assert [(v.x, v.y) for v in ring.vertices] == pts
    row = inspect_boundaries(q.boundaries)["boundaries"][0]
    assert row["self_contact"] == kind
    assert _is_at(row["self_contact_at"], where)
    # what a program asks when it validates the model: none raises
    if name in RAISED:
        assert q.resolve_regions() == []
    assert contacts_welded(q) == [] and contacts_extended(q) == []


class TestASavedFileOpensAndIsWarnedAbout:

    def test_with_spike(self):
        _check_saved("spike")

    def test_with_two_lobes(self):
        _check_saved("two_lobes")

    def test_with_vertex_on_a_side(self):
        _check_saved("vertex_on_a_side")

    def test_with_overlapping_sides(self):
        _check_saved("overlapping_sides")

    def test_with_ground_of_d526(self):
        _check_saved("ground_of_d526")

    def test_with_crossing(self):
        _check_saved("crossing")
