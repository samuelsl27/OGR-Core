# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.35 — the region builder says which ends of the contacts it extends (OGR
Slip2D, its D520, the owner's decision of 2026-12-24: say it, move no region).

An end of an open material boundary that is inside the External and on no
other boundary is extended in a straight line until it is past the External.
A contact that fell 0.6 m short of another went through it and split the
layer above, and nothing said so; the DXF import said the region would not
close, which is false.

The references are the areas of the geometry, by hand: the demo slope is 50 m
wide and 25 m high, with its face from (25, 25) to (35, 15), 1050 m².
"""
from __future__ import annotations

import pytest


def _approx(value, **tol):
    """``pytest.approx``, which this suite's runner has for numbers only, of
    each number of a list or a tuple."""
    if isinstance(value, (list, tuple)):
        return type(value)(pytest.approx(v, **tol) for v in value)
    return pytest.approx(value, **tol)

H = ((0, 10), (50, 10))
VALLEY = ((0, 0), (100, 0), (100, 30), (60, 10), (40, 10), (0, 30))


def _boundary(pts, closed=False, external=False, k=1.0):
    from ogr_core.geometry import Boundary, BoundaryType, Polyline, Vertex
    return Boundary(
        polyline=Polyline(vertices=[Vertex(k * x, k * y) for x, y in pts],
                          closed=closed),
        btype=BoundaryType.EXTERNAL if external else BoundaryType.MATERIAL)


def _model(*contacts, outline=None, rings=(), k=1.0):
    from ogr_core.geometry import BoundaryType
    from ogr_core.project.demo import build_demo_project
    p = build_demo_project()
    if outline is None:
        outline = [(v.x, v.y) for v in p.external_boundary().polyline.vertices]
    p.boundaries = [_boundary(outline, True, True, k)]
    p.boundaries += [_boundary(c, k=k) for c in contacts]
    p.boundaries += [_boundary(r, True, k=k) for r in rings]
    assert len(p.boundaries_of(BoundaryType.MATERIAL)) == \
        len(contacts) + len(rings)
    return p


def _build(p):
    """``(areas, extensions)``, having checked that asking for them moves no
    region: every vertex the same."""
    from ogr_core.geometry import BoundaryType, build_regions
    ext, mats = p.external_boundary(), p.boundaries_of(BoundaryType.MATERIAL)

    def dump(regions):
        return [([(v.x, v.y) for v in r.polygon.vertices],
                 [[(v.x, v.y) for v in h.vertices] for h in r.holes],
                 r.inside_point) for r in regions]
    found = []
    plain = build_regions(ext, mats)
    told = build_regions(ext, mats, extensions=found)
    assert dump(plain) == dump(told) and plain
    return sorted(r.area for r in told), found


def _vertical(gap):
    return ((20, 0), (20, 10 - gap))


class TestTheCasesOfTheRequest:
    def test_a_contact_loose_at_both_ends(self):
        p = _model(((2, 5), (48, 5)))
        areas, ends = _build(p)
        assert areas == _approx([250, 800], rel=1e-6)
        contact = p.boundaries[1]
        assert [(e.boundary is contact, e.end, e.point) for e in ends] == [
            (True, 0, (2, 5)), (True, -1, (48, 5))]
        assert ends[0].reaches == _approx((0, 5), abs=1e-9)
        assert ends[1].reaches == _approx((50, 5), abs=1e-9)
        assert all(e.crosses == () and not e.reenters for e in ends)

    def test_one_that_falls_short_goes_through_the_other(self):
        for k in (1.0, 10.0):
            for order in (0, 1):
                pair = (H, _vertical(0.6))
                p = _model(*(pair[::-1] if order else pair), k=k)
                areas, ends = _build(p)
                assert areas == _approx(
                    [a * k * k for a in (200, 250, 300, 300)], rel=1e-6)
                (e,) = ends
                assert e.end == -1
                assert e.point == _approx((20 * k, 9.4 * k))
                assert e.reaches == _approx((20 * k, 25 * k))
                assert [b is p.boundaries[2 if order else 1]
                        for b in e.crosses] == [True]

    def test_one_within_the_welding_is_joined_and_not_extended(self):
        for gap in (0, 0.3, 0.4):
            areas, ends = _build(_model(H, _vertical(gap)))
            assert areas == _approx([200, 300, 550], rel=1e-6)
            assert ends == [], gap

    def test_the_ends_that_do_not_count(self):
        for contacts in ((((0, 5), (50, 5)),),          # side to side
                         (((-5, 5), (55, 5)),),         # drawn past it
                         (H, ((20, 0), (20, 10)))):     # ends on another
            areas, ends = _build(_model(*contacts))
            assert ends == [], contacts
            assert sum(areas) == _approx(1050, rel=1e-6)


class TestWhereItGoes:
    def test_the_first_end_too(self):
        _areas, (e,) = _build(_model(H, ((20, 9.4), (20, 0))))
        assert e.end == 0 and e.reaches == _approx((20, 25))
        assert len(e.crosses) == 1

    def test_on_the_slope_it_reaches_the_face(self):
        """y = 20 meets the face from (25, 25) to (35, 15) at x = 30."""
        areas, (e,) = _build(_model(((0, 20), (10, 20))))
        assert e.reaches == _approx((30, 20))
        assert areas == _approx([(25 + 30) / 2 * 5, 1050 - 137.5],
                                      rel=1e-6)

    def test_the_contacts_in_the_order_it_meets_them(self):
        p = _model(((0, 20), (30, 20)), H, ((20, 0), (20, 5)))
        _areas, (e,) = _build(p)
        assert [p.boundaries.index(b) for b in e.crosses] == [2, 1]

    def test_a_lens_counts_and_a_contact_out_of_the_way_does_not(self):
        p = _model(((0, 5), (5, 5)), H,
                   rings=(((20, 3), (24, 3), (24, 7), (20, 7)),))
        areas, (e,) = _build(p)
        assert e.crosses == (p.boundaries[3],)
        # the lens cut in two, 8 m² each, and what is left of its layers
        assert areas == _approx([8, 8, 242, 242, 550], rel=1e-6)

    def test_across_a_valley_it_enters_the_model_again(self):
        """A contact on the left side cuts the right side too: two triangles
        of 20 × 10 / 2 above y = 20, and the other 1600 m² below."""
        areas, (e,) = _build(_model(((0, 20), (10, 20)), outline=VALLEY))
        assert areas == _approx([100, 100, 1600], rel=1e-6)
        assert e.reaches == _approx((20, 20)) and e.reenters
        # and a contact of the other side is crossed there
        p = _model(((0, 20), (10, 20)), ((90, 0), (90, 25)), outline=VALLEY)
        _areas, (e,) = _build(p)
        assert e.reenters and e.crosses == (p.boundaries[2],)

    def test_a_contact_of_the_other_side_of_the_outline_does_not_count(self):
        """Its part drawn outside the model, between the two sides."""
        p = _model(((0, 20), (10, 20)), ((50, 0), (50, 28)), outline=VALLEY)
        _areas, (e,) = _build(p)
        assert e.reenters and e.crosses == ()

    def test_an_arbitrary_model_is_the_same_with_and_without(self):
        import random
        rng = random.Random(520)
        extended = 0
        for _ in range(60):
            contacts = [[(rng.uniform(1, 49), rng.uniform(1, 14))
                         for _ in range(rng.randint(2, 4))]
                        for _ in range(rng.randint(1, 4))]
            areas, ends = _build(_model(*contacts))
            assert sum(areas) == _approx(1050, rel=1e-3)
            extended += len(ends)
        assert extended > 60


class TestTheRule:
    def _notes(self, *a, **k):
        from ogr_core.project.rules import contacts_extended
        return contacts_extended(_model(*a, **k))

    def test_the_four_sentences(self):
        from ogr_core.project import messages as M
        head = ("An end of Material Boundary #{} is at ({}), inside the model "
                "and on no other boundary: the regions are built with it "
                "extended in a straight line to the external boundary, at "
                "({}){}. End it on another boundary, or draw it as far as it "
                "should go.")
        left = ((0, 20), (10, 20))
        again = ", and beyond it, where the line enters the model again"
        cases = (
            ((((0, 5), (48, 5)),), {}, M.CONTACTS_EXTENDED,
             head.format(1, "48.000, 5.000", "50.000, 5.000", "")),
            ((H, _vertical(0.6)), {}, M.CONTACTS_EXTENDED_CROSSING,
             head.format(2, "20.000, 9.400", "20.000, 25.000",
                         ", across Material Boundary #1")),
            ((left,), {"outline": VALLEY}, M.CONTACTS_EXTENDED_REENTERING,
             head.format(1, "10.000, 20.000", "20.000, 20.000", again)),
            ((left, ((90, 0), (90, 25))), {"outline": VALLEY},
             M.CONTACTS_EXTENDED_BOTH,
             head.format(1, "10.000, 20.000", "20.000, 20.000",
                         again + ", across Material Boundary #2")))
        for contacts, kw, code, text in cases:
            (n,) = self._notes(*contacts, **kw)
            assert (n.code, str(n)) == (code, text)

    def test_the_codes_and_their_values_render(self):
        from ogr_core.messages import render
        from ogr_core.project.messages import RULES
        (n,) = self._notes(H, _vertical(0.6))
        assert render(RULES, n.code, n.args, "") == str(n)
        assert set(n.args) == {"boundary", "x", "y", "reach_x", "reach_y",
                               "crosses"}

    def test_none_when_nothing_is_extended(self):
        from ogr_core.project import Project
        from ogr_core.project.rules import contacts_extended
        assert self._notes(H, _vertical(0.4)) == []
        assert contacts_extended(Project("empty")) == []


class TestTheInspection:
    def test_it_lists_the_same_ends(self):
        import json
        from ogr_core.geometry.cleanup import inspect_boundaries
        p = _model(H, _vertical(0.6))
        rep = json.loads(json.dumps(inspect_boundaries(p.boundaries)))
        (e,) = rep["extended_ends"]
        assert (e["id"], e["end"]) == (p.boundaries[2].id, -1)
        assert (e["x"], e["y"], e["reach_x"], e["reach_y"]) == \
            _approx((20, 9.4, 20, 25))
        assert e["crosses"] == [p.boundaries[1].id]
        assert e["reenters"] is False

    def test_none_without_an_external_or_without_loose_ends(self):
        from ogr_core.geometry.cleanup import inspect_boundaries
        p = _model(H)
        assert inspect_boundaries(p.boundaries)["extended_ends"] == []
        assert inspect_boundaries(p.boundaries[1:])["extended_ends"] == []


class TestTheDxfSentence:
    def test_it_says_what_happens(self):
        """The region does close: that is what the sentence denied."""
        from ogr_core.dxf.messages import DANGLING_END, text
        said = text(DANGLING_END)
        assert "not close" not in said
        assert said == (
            "A material boundary end does not reach any other boundary: if "
            "it is inside the model, it will be extended in a straight line "
            "to the external boundary.")
        areas, ends = _build(_model(((2, 5), (48, 5))))
        assert len(ends) == 2 and sum(areas) == _approx(1050, rel=1e-6)
