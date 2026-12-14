# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.28 — Anisotropic Linear and modified Snowden read their anisotropic
surface on the VERTICAL of the point (OGR Slip2D, its D488; the owner's
decision of 2026-12-14).

The evidence for the rule is external and lives in Slip2D: problem 105 of
the reference's verification manual, evaluated on the reference's own
critical surface, lands at +0.00 % (Bishop), +0.02 % (Janbu) and +0.07 %
(GLE) on MMO read on the vertical, against +1.40, +1.63 and +0.76 % with
the closest segment (probe ``_auditoria/P11b/d488_lecturas.py``). What is
tested here is the geometry of the rule, on cases whose answer is a
segment's slope by construction:

* a fold where the vertical and the closest segment give different
  angles: the vertical gives the segment under the point;
* a polyline that doubles back in x: of the segments over the point's x,
  the one nearest in y;
* a point beyond the horizontal reach of the surface: the closest segment,
  the rule of v0.2.27;
* a shared vertex: the segment drawn first, in metres and in feet;
* ``bedding_angle_at``, what the supports read, follows the vertical;
* the joints of a Generalized Anisotropic function keep the closest
  point, as the reference's help says.
"""
from __future__ import annotations

import math

import pytest

FOOT = 0.3048


def _line(*pts):
    from ogr_core.geometry import Polyline, Vertex
    return Polyline([Vertex(x, y) for x, y in pts])


# A long flat segment, then a short steep one that climbs back over its
# end. (9.8, 5) is over the flat one, and nearer the steep one: its
# distance to the flat one is 5, to the steep one about 0.69.
FOLD = ((0.0, 0.0), (10.0, 0.0), (11.0, 10.0))
UNDER_FOLD = (9.8, 5.0)
STEEP = math.degrees(math.atan2(10.0, 1.0))


class TestTheVertical:
    def test_on_a_fold_the_vertical_and_the_closest_differ(self):
        from ogr_core.geometry.anisotropic_surface import (
            anisotropy_angle_at, bedding_angle_on_vertical,
            closest_segment_index, vertical_segment_index)
        pl = _line(*FOLD)
        assert vertical_segment_index(pl, *UNDER_FOLD) == 0
        assert bedding_angle_on_vertical(pl, *UNDER_FOLD) == \
            pytest.approx(0.0, abs=1e-12)
        # The same point, read by the closest-point rule: the steep one.
        assert closest_segment_index(pl, *UNDER_FOLD) == 1
        assert anisotropy_angle_at(pl, *UNDER_FOLD) == pytest.approx(STEEP)

    def test_over_the_steep_segment_it_is_the_steep_angle(self):
        from ogr_core.geometry.anisotropic_surface import (
            bedding_angle_on_vertical)
        assert bedding_angle_on_vertical(_line(*FOLD), 10.5, -20.0) == \
            pytest.approx(STEEP)

    def test_a_polyline_that_doubles_back_takes_the_nearest_in_y(self):
        """(0,0)→(10,0)→(0,5): both segments are over x = 5, at heights 0
        and 2.5. The answer goes with the point's y."""
        from ogr_core.geometry.anisotropic_surface import (
            bedding_angle_on_vertical, vertical_segment_index)
        pl = _line((0.0, 0.0), (10.0, 0.0), (0.0, 5.0))
        back = math.degrees(math.atan2(5.0, -10.0)) - 180.0
        assert vertical_segment_index(pl, 5.0, 0.5) == 0
        assert vertical_segment_index(pl, 5.0, 4.0) == 1
        assert vertical_segment_index(pl, 5.0, -3.0) == 0
        assert bedding_angle_on_vertical(pl, 5.0, 4.0) == \
            pytest.approx(back)
        # Equidistant from the two heights (1.25): the first drawn.
        assert vertical_segment_index(pl, 5.0, 1.25) == 0

    def test_a_vertical_segment_is_on_the_vertical_only_at_its_own_x(self):
        """(0,0)→(10,0)→(10,10): at x = 10, above the corner, the vertical
        segment covers the point (distance 0) and the flat one is 5 below."""
        from ogr_core.geometry.anisotropic_surface import (
            vertical_segment_index)
        pl = _line((0.0, 0.0), (10.0, 0.0), (10.0, 10.0))
        assert vertical_segment_index(pl, 10.0, 5.0) == 1
        assert vertical_segment_index(pl, 9.9, 5.0) == 0

    def test_beyond_the_reach_it_is_the_closest_segment(self):
        """Left and right of the surface no segment is on the vertical, and
        the answer is v0.2.27's."""
        from ogr_core.geometry.anisotropic_surface import (
            anisotropy_angle_at, bedding_angle_on_vertical,
            closest_segment_index, vertical_segment_index)
        pl = _line(*FOLD)
        for pt in ((11.6, 5.0), (30.0, 0.0), (-5.0, 3.0), (12.0, 50.0)):
            assert vertical_segment_index(pl, *pt) == \
                closest_segment_index(pl, *pt), pt
            assert bedding_angle_on_vertical(pl, *pt) == \
                anisotropy_angle_at(pl, *pt), pt
        # And the fallback is not trivially segment 0 or 1 everywhere.
        assert vertical_segment_index(pl, 11.6, 5.0) == 1
        assert vertical_segment_index(pl, -5.0, 3.0) == 0

    def test_a_polyline_with_one_vertex_cannot_answer(self):
        from ogr_core.geometry.anisotropic_surface import (
            bedding_angle_on_vertical, vertical_segment_index)
        assert vertical_segment_index(_line((0.0, 0.0)), 5.0, 5.0) is None
        assert bedding_angle_on_vertical(_line((0.0, 0.0)), 5.0, 5.0) is None


class TestTheSharedVertex:
    @staticmethod
    def _answers(scale):
        """A flat segment and a 45-degree one meeting at (10, 0), drawn
        both ways, read at the vertex's x far above it."""
        from ogr_core.geometry.anisotropic_surface import (
            bedding_angle_on_vertical)
        pts = [(0.0, 0.0), (10.0, 0.0), (20.0, 10.0)]
        pts = [(x * scale, y * scale) for x, y in pts]
        fwd = bedding_angle_on_vertical(_line(*pts), 10.0 * scale,
                                        100.0 * scale)
        bwd = bedding_angle_on_vertical(_line(*reversed(pts)), 10.0 * scale,
                                        100.0 * scale)
        return fwd, bwd

    def test_the_first_drawn_wins_and_drawing_backwards_changes_it(self):
        fwd, bwd = self._answers(1.0)
        assert fwd == pytest.approx(0.0, abs=1e-9)
        assert bwd == pytest.approx(45.0)

    def test_in_feet_it_is_the_same(self):
        """The tolerances are relative to the polyline, so the tie is
        recognised whatever the unit."""
        fwd, bwd = self._answers(FOOT)
        assert fwd == pytest.approx(0.0, abs=1e-9)
        assert bwd == pytest.approx(45.0)
        fwd, bwd = self._answers(1.0 / FOOT)
        assert fwd == pytest.approx(0.0, abs=1e-9)
        assert bwd == pytest.approx(45.0)

    def test_a_tie_the_arithmetic_breaks_is_still_a_tie(self):
        """At x = 10 the first segment's height is 12.7 + (0.2 − 12.7),
        which floating point makes 0.19999999999999930, and the second's is
        its first vertex, 0.2. From (10, 0.7) the distances are then
        0.5000000000000007 and 0.49999999999999994: without a tolerance the
        second segment would win a tie that is one by construction."""
        from ogr_core.geometry.anisotropic_surface import (
            bedding_angle_on_vertical, vertical_segment_index)
        pl = _line((0.0, 12.7), (10.0, 0.2), (20.0, 0.2))
        assert abs(0.7 - (12.7 + (0.2 - 12.7))) > abs(0.7 - 0.2)
        assert vertical_segment_index(pl, 10.0, 0.7) == 0
        assert bedding_angle_on_vertical(pl, 10.0, 0.7) == \
            pytest.approx(math.degrees(math.atan2(-12.5, 10.0)))


def _project_with(pl, material_strength=None):
    """A project whose first material names the surface ``pl``."""
    from ogr_core.geometry import Boundary
    from ogr_core.geometry import BoundaryType as BT
    from ogr_core.project.demo import build_demo_project
    p = build_demo_project()
    s = Boundary(btype=BT.ANISOTROPIC_SURFACE, polyline=pl)
    p.add_boundary(s)
    m = p.materials[0]
    if material_strength is not None:
        m.strength = material_strength
    return p, s, m


class TestWhoReadsWhich:
    def test_the_supports_read_the_vertical(self):
        """``bedding_angle_at`` is what ``ogr_core.support.bond`` reads."""
        from ogr_core.geometry.anisotropic_surface import bedding_angle_at
        from ogr_core.materials.builtin_models import AnisotropicLinear
        p, s, m = _project_with(_line(*FOLD), AnisotropicLinear(
            c1=4.0, phi1=18.0, c2=15.0, phi2=32.0, bedding_angle=10.0))
        m.anisotropic_surface_id = s.id
        assert bedding_angle_at(p, m, *UNDER_FOLD) == \
            pytest.approx(0.0, abs=1e-12)
        assert bedding_angle_at(p, m, 10.5, -20.0) == pytest.approx(STEEP)

    def test_the_joints_keep_the_closest_point(self):
        """The reference's help: "The point on the anisotropic surface that
        is closest to the given slice base is found". Under the fold, where
        the vertical would give 0, the joint reads the steep segment."""
        from ogr_core.geometry.anisotropic_surface import (
            joint_surface_angles_at, joint_surfaces, surface_angles_at)
        from ogr_core.materials.builtin_models import (GeneralizedAnisotropic,
                                                       MohrCoulomb)
        soil = MohrCoulomb(cohesion=5.0, friction_angle=30.0)
        p, s, m = _project_with(_line(*FOLD))
        m.strength = GeneralizedAnisotropic(
            input_type="angle_or_surface", definition="surface",
            base={"model": soil.to_dict()},
            joints=[{"surface_id": s.id, "A": 5.0, "B": 20.0,
                     "model": soil.to_dict()}])
        assert surface_angles_at({s.id: s.polyline}, *UNDER_FOLD)[s.id] == \
            pytest.approx(STEEP)
        assert joint_surfaces(p)[m.id] == {s.id: s.polyline}
        assert joint_surface_angles_at(p, m, *UNDER_FOLD)[s.id] == \
            pytest.approx(STEEP)
