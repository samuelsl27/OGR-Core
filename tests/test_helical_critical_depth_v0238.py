# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
The bearing of a helical plate stops growing at a critical depth (OGR
Slip2D, its spec 013; the owner's decisions of 2026-12-28).

The plate bore ``sigma'_v N_q``, which grows with depth without limit, and
the module credited it to Perko (2009). He compares almost the same
expression with 54 load tests, finds that it overshoots them, and replaces
the overburden with the weight of two diameters of soil (pp. 112-114,
eq. 4.18). In a slope that error is on the unsafe side.

What this file protects, each against something from outside the program
(rule 1):

* **the rule**, against numbers worked out by hand from the formulas of the
  spec: the factors at 35 degrees, a plate at five depths, the plate and
  the force of a published example;
* **the effective unit weight** with water and layers, against sums written
  next to each case;
* **published uplift tests**: Tsuha and Aoki (2010), 18 in a centrifuge,
  and the 13 of Mitsch and Clemence tabulated by Perko (2009). They are
  measurements, and the bounds are the ones the spec set;
* **never more than the whole overburden**, over a sweep: ``N'_q`` is
  greater than ``N_q``, and without that bound a shallow plate would come
  out stronger with a critical depth than without one;
* **what is already saved does not move**: a set, or a placed anchor, that
  says nothing of the choice computes as before and is written back as it
  was. A value that is neither of the two is declared, not guessed.

The published hand calculation of the old form lives in OGR Slip2D
(``test_helical_anchor_v1124``), which asks for it by its name.

Author: Samuel Sáez López
"""
from __future__ import annotations

import copy
import json
import math
import statistics

GAMMA_W = 9.81
PHI35 = math.radians(35.0)


# ----------------------------------------------------------------------
# Models
# ----------------------------------------------------------------------
def _project(layers, half_width=20.0, bottom=-30.0, water_y=None, dry=()):
    """Level ground at y = 0. ``layers``: ``(y of the bottom, gamma,
    gamma_sat, c, phi)`` from the top down; the last one goes to the floor.
    ``dry``: indexes of the layers without pore pressure under the water
    table."""
    from ogr_core.geometry import Boundary, BoundaryType, Polyline, Vertex
    from ogr_core.materials import Material, PorePressureType
    from ogr_core.materials.builtin_models import MohrCoulomb
    from ogr_core.project import Project

    a = half_width
    p = Project("helical")
    ext = Polyline(vertices=[Vertex(-a, bottom), Vertex(a, bottom),
                             Vertex(a, 0.0), Vertex(-a, 0.0)], closed=True)
    ext.ensure_ccw()
    p.add_boundary(Boundary(polyline=ext, btype=BoundaryType.EXTERNAL))
    for y, *_ in layers[:-1]:
        p.add_boundary(Boundary(
            polyline=Polyline(vertices=[Vertex(-a, y), Vertex(a, y)]),
            btype=BoundaryType.MATERIAL))
    table = None
    if water_y is not None:
        table = Boundary(polyline=Polyline(
            vertices=[Vertex(-a, water_y), Vertex(a, water_y)]),
            btype=BoundaryType.WATER_TABLE)
        p.add_boundary(table)
    mats = []
    for i, (_y, g, gsat, c, phi) in enumerate(layers):
        wet = table is not None and i not in dry
        m = Material(name=f"L{i}", unit_weight=g, sat_unit_weight=gsat,
                     use_sat_unit_weight=True,
                     strength=MohrCoulomb(cohesion=c, friction_angle=phi),
                     pore_pressure=(PorePressureType.WATER_TABLE if wet
                                    else PorePressureType.NONE))
        if wet:
            m.water_surface_id = table.id
        mats.append(m)
    p.materials = mats
    for reg in p.resolve_regions():
        v = reg.polygon.vertices
        cy = sum(q.y for q in v) / len(v)
        i = next((k for k, (y, *_r) in enumerate(layers[:-1]) if cy > y),
                 len(layers) - 1)
        p.assign_material_at(sum(q.x for q in v) / len(v), cy, mats[i].id)
    return p


def _soil(gamma=20.0, phi=35.0, c=0.0, depth=30.0, half_width=20.0):
    return _project([(None, gamma, gamma, c, phi)], half_width, -depth)


def _anchor(mode, **kw):
    """Only the soil decides: the shaft and the head never govern."""
    from ogr_core.support import HelicalAnchor
    args = dict(tensile_capacity=1e9, head_assembly_capacity=1e9,
                out_of_plane_spacing=1.0, shaft_width=0.09,
                number_of_helices=1, average_helix_diameter=0.25,
                helix_spacing=0.75, plate_bearing=mode)
    args.update(kw)
    return HelicalAnchor(**args)


def _profile(project, stype, head, tail, segments=50):
    from ogr_core.geometry import Vertex
    from ogr_core.support import SupportInstance, build_bond_profile
    s = SupportInstance(type_id=stype.TYPE_ID, head=Vertex(*head),
                        tail=Vertex(*tail))
    return s.length(), build_bond_profile(project, s, stype, segments)


def _plate(project, mode, depth, x=0.0, **kw):
    """Bearing of the one plate of an anchor whose tip is at ``depth``."""
    _, bond = _profile(project, _anchor(mode, **kw), (x - 6.0, -depth),
                       (x, -depth), segments=1)
    (_, value), = bond.stations
    return value


def _pullout(stype, project, depth):
    """Uplift capacity of a vertical anchor from the ground surface, kN."""
    length, bond = _profile(project, stype, (0.0, 0.0), (0.0, -depth))
    m = stype.capacity_modes(0.0, length, bond)
    return (m["pullout_shallow"], m["pullout_bearing"],
            m["pullout_cylindrical"])


# ======================================================================
class TestTheFactors:
    def test_the_deep_factor_at_thirty_five_degrees(self):
        """By hand: 33.2961 x 1.70021 x 1.40000."""
        from ogr_core.support import bearing_factors, deep_bearing_factor
        assert abs(bearing_factors(PHI35)[0] - 33.2961) < 5e-5
        assert abs(deep_bearing_factor(PHI35) - 79.2543) < 5e-5

    def test_it_is_the_literal_product(self):
        from ogr_core.support import bearing_factors, deep_bearing_factor
        for deg in (1, 10, 20, 30, 40, 45):
            phi = math.radians(deg)
            t = math.tan(phi)
            literal = (bearing_factors(phi)[0] * (1.0 + t)
                       * (1.0 + math.pi * t * (1.0 - math.sin(phi)) ** 2))
            assert abs(deep_bearing_factor(phi) / literal - 1.0) < 1e-12, deg

    def test_it_starts_at_one_and_refuses_what_is_not_an_angle(self):
        from ogr_core.support import deep_bearing_factor
        assert deep_bearing_factor(0.0) == 1.0
        for bad in (0.5 * math.pi, 2.0, float("nan"), float("inf")):
            try:
                deep_bearing_factor(bad)
            except ValueError:
                continue
            raise AssertionError(f"accepted {bad}")


# ======================================================================
class TestThePlateByHand:
    """phi = 35, c = 0, gamma = 20, D = 0.25 m, round shaft of 0.09 m:
    A = pi/4 (0.25^2 - 0.09^2) = 0.0427257 m2."""

    # depth (m): (critical depth, overburden), kN
    BY_HAND = {
        0.5: (14.2260, 14.2260),
        1.0: (28.4519, 28.4519),
        # A x 2 x 0.25 x 20 x (79.2543 - 1), and no more from there down
        2.0: (33.4347, 56.9039),
        5.0: (33.4347, 142.2597),
        10.0: (33.4347, 284.5195),
    }

    def test_five_depths(self):
        p = _soil()
        for depth, (capped, whole) in self.BY_HAND.items():
            got = _plate(p, "critical_depth", depth)
            assert abs(got - capped) < 1e-4, (depth, got)
            got = _plate(p, "overburden", depth)
            assert abs(got - whole) < 1e-4, (depth, got)

    def test_the_old_form_is_the_old_form_to_the_last_bit(self):
        """Terzaghi (1943), written out: no tolerance. It is what a saved
        model is computed with, so its factor of safety cannot move."""
        from ogr_core.support import (bearing_factors, equivalent_c_phi_at,
                                      equivalent_projected_area,
                                      sigma_v_effective_at)
        area = equivalent_projected_area(0.25, 0.09)
        p = _soil(c=12.0)
        for depth in (0.3, 1.7, 9.1):
            sigma, u, z = sigma_v_effective_at(p, 0.0, -depth)
            c, t = equivalent_c_phi_at(p, 0.0, -depth, sigma, depth=z,
                                       pore_pressure=u)
            n_q, n_c = bearing_factors(math.atan(t))
            assert (_plate(p, "overburden", depth)
                    == area * (1.3 * c * n_c + sigma * n_q)), depth

    def test_the_published_example(self):
        """The anchor of the published verification example: 4.5 m deep, c
        = 15, phi = 35, gamma = 20, three helices of 0.2 m every metre at 3,
        4 and 5 m from the head, cut at 3.5 m.

        By hand, A = 0.0235619: 1.3 x 15 x 46.1236 = 899.41 kPa of cohesion
        and 0.4 x 20 x 78.2543 = 626.03 of friction, 35.9424 kN a plate.
        Two are left beyond the cut, 71.8849 kN/m, below the 73.5309 of the
        shallow failure that used to govern.
        """
        p = _soil(c=15.0)
        kw = dict(tensile_capacity=85.0, head_assembly_capacity=80.0,
                  shaft_width=0.1, number_of_helices=3,
                  average_helix_diameter=0.2, helix_spacing=1.0)
        force = {}
        for mode, plate in (("critical_depth", 35.9424),
                            ("overburden", 91.7987)):
            stype = _anchor(mode, **kw)
            length, bond = _profile(p, stype, (-2.5, -4.5), (2.5, -4.5))
            assert [d for d, _ in bond.stations] == [3.0, 4.0, 5.0]
            for _, q in bond.stations:
                assert abs(q - plate) < 1e-4, (mode, q)
            force[mode] = stype.force_at(3.5, length, bond)
        assert abs(force["critical_depth"] - 71.8849) < 1e-4
        assert abs(force["overburden"] - 73.5309) < 1e-3

    def test_the_choice_moves_the_whole_diagram(self):
        """Rule 7. In deep sand the plates govern, and the force between
        the head and the first plate is another one."""
        p = _soil(phi=32.0)
        out = []
        for mode in ("critical_depth", "overburden"):
            stype = _anchor(mode, number_of_helices=3)
            length, bond = _profile(p, stype, (-6.0, -8.0), (6.0, -8.0))
            out.append([stype.force_at(0.5 * i, length, bond)
                        for i in range(8, 23)])
        assert all(a < b for a, b in zip(*out)), out


# ======================================================================
class TestTheUnitWeightOnThePlate:
    """0-5 m: 17 kN/m3, 19 saturated; below, 19 and 21. D = 0.25 m, so the
    soil on the plate is the 0.5 m over it."""

    LAYERS = [(-5.0, 17.0, 19.0, 0.0, 35.0), (None, 19.0, 21.0, 0.0, 35.0)]

    def _gamma(self, project, depth):
        from ogr_core.support import (effective_unit_weight_above,
                                      sigma_v_effective_at)
        _, u, z = sigma_v_effective_at(project, 0.0, -depth)
        return effective_unit_weight_above(project, 0.0, -depth, 0.5, z, u)

    # (elevation of the water table, depth of the plate, by hand)
    CASES = [
        (None, 10.0, 19.0),
        (None, 5.25, (17.0 + 19.0) / 2),            # contact half way up
        (-2.0, 10.0, 21.0 - GAMMA_W),               # 11.19, buoyant
        (-9.75, 10.0, (19.0 + 21.0 - GAMMA_W) / 2),  # 15.095, half in water
        (-12.0, 10.0, 19.0),                        # the water below it
        (4.0, 10.0, 21.0 - GAMMA_W),                # 4 m over the ground
        (4.0, 0.3, 19.0 - GAMMA_W),                 # shallower than 2 D
    ]

    def test_against_the_sum(self):
        for water_y, depth, by_hand in self.CASES:
            got = self._gamma(_project(self.LAYERS, water_y=water_y), depth)
            assert abs(got - by_hand) < 1e-9, (water_y, depth, got)

    def test_water_in_the_lower_layer_only(self):
        """The plate 0.25 m below the contact, the water table at -1 and the
        upper layer without pore pressure. By hand: 0.25 x 19 + 0.25 x 21 =
        10 kPa of soil, less 0.5 x 9.81 of uplift, over 0.5 m = 10.19. The
        difference of sigma'_v between the ends of those 0.5 m is NEGATIVE,
        because u jumps from 0 to 41.7 kPa at the contact."""
        from ogr_core.support import sigma_v_effective_at
        p = _project(self.LAYERS, water_y=-1.0, dry=(0,))
        assert abs(self._gamma(p, 5.25) - 10.19) < 1e-9
        below = sigma_v_effective_at(p, 0.0, -5.25)[0]
        above = sigma_v_effective_at(p, 0.0, -4.75)[0]
        assert below - above < 0.0

    def test_with_ru_no_more_is_taken_than_those_metres_hold(self):
        """ru = 0.3 at 10 m: u is 0.3 x 190 = 57 kPa and the half metre of
        soil weighs 9.5. What is taken away is 0.5 x 9.81, not 57."""
        from ogr_core.materials import PorePressureType
        p = _project([(None, 19.0, 19.0, 0.0, 35.0)])
        p.materials[0].pore_pressure = PorePressureType.RU_COEFFICIENT
        p.materials[0].ru = 0.3
        assert abs(self._gamma(p, 10.0) - (19.0 - GAMMA_W)) < 1e-9

    def test_suction_adds_nothing_and_there_is_no_soil_in_the_air(self):
        from ogr_core.support import effective_unit_weight_above as g
        p = _project(self.LAYERS)
        assert abs(g(p, 0.0, -10.0, 0.5, 10.0, -40.0) - 19.0) < 1e-12
        assert g(p, 0.0, 1.0, 0.5, 0.0, 0.0) == 0.0

    def test_the_factor_of_a_design_standard_reaches_it(self):
        """1.35 on the soil above an anchor multiplies sigma'_v, so it has
        to multiply what sigma'_v is compared with. Dry and without
        cohesion, everything is 1.35 times itself; the plate, to the 1e-9
        of the linearisation tan phi comes from."""
        from ogr_core.loads.actions import ActionFactors
        p = _project(self.LAYERS)
        before = self._gamma(p, 10.0), _plate(p, "critical_depth", 10.0)
        p.action_factors = ActionFactors(permanent_unfavourable=1.35,
                                         anchor_permanent=True)
        after = self._gamma(p, 10.0), _plate(p, "critical_depth", 10.0)
        assert abs(after[0] / before[0] - 1.35) < 1e-12, (before, after)
        assert abs(after[1] / before[1] - 1.35) < 1e-7, (before, after)


# ======================================================================
class TestWithoutFriction:
    """A = 1 m2, c = 50 kPa: 1.3 x (2 + pi) x 50 = 334.20 kPa (Prandtl
    1921), at any depth. The old form adds sigma'_v to it."""

    BEARING = 1.3 * (2.0 + math.pi) * 50.0

    def test_the_plate_does_not_depend_on_the_depth(self):
        area = math.pi / 4.0 * (0.25 ** 2 - 0.09 ** 2)
        p = _soil(phi=0.0, c=50.0)
        for depth in (0.4, 3.0, 12.0):
            q = _plate(p, "critical_depth", depth) / area
            assert abs(q - self.BEARING) < 1e-9, depth
            q = _plate(p, "overburden", depth) / area
            assert abs(q - self.BEARING - 20.0 * depth) < 1e-9, depth

    def test_it_is_reached_without_a_step(self):
        """The gap over phi settles on a constant: first order, no
        threshold, down to angles where ``N'_q - 1`` written literally has
        lost most of its digits."""
        from ogr_core.support import plate_bearing_critical_depth as q
        slopes = [(q(1.0, 50.0, 10.0 ** -k, 200.0, 20.0, 0.25)
                   - self.BEARING) / 10.0 ** -k for k in range(4, 10)]
        assert all(s > 0.0 for s in slopes), slopes
        assert abs(slopes[-1] / slopes[-2] - 1.0) < 1e-4, slopes


# ======================================================================
# Tsuha and Aoki (2010), Can. Geotech. J. 47, 635-647: shaft and helix (m)
# of the three sizes, one to three helices 3 D apart, the deepest at 13.5 D;
# uplift capacity in kN, prototype scale, in dry sand of two densities.
TA_SIZES = ((0.0643, 0.214), (0.0977, 0.326), (0.132, 0.440))
TA_SAND = {(15.46, 31.0): (14, 19, 43, 46, 83, 112, 69, 108, 150),
           (16.30, 41.0): (60, 88, 116, 177, 234, 275, 413, 475, 475)}

# Mitsch and Clemence (1985), full scale, in the table of Perko (2009,
# app. C, pp. 468-469): square shaft of 1.5 in, helices of 8, 10 and 12 in,
# phi = 37; depth in feet and load in kip. gamma from his p. 113.
MC_TESTS = ((10, 31), (10, 36), (10, 38), (10, 42), (14, 52), (14, 52),
            (14, 43), (14, 50), (10, 31), (10, 33), (10, 32), (14, 45),
            (14, 45))
INCH, FOOT, KIP = 0.0254, 0.3048, 4.44822


class TestPublishedUpliftTests:
    """Computed over measured, vertical anchors cut at the ground surface,
    without the friction of the shaft."""

    @staticmethod
    def _tsuha_aoki(mode):
        out = []
        for (gamma, phi), loads in TA_SAND.items():
            for i, load in enumerate(loads):
                shaft, helix = TA_SIZES[i // 3]
                depth = 13.5 * helix
                stype = _anchor(mode, shaft_width=shaft,
                                average_helix_diameter=helix,
                                number_of_helices=i % 3 + 1,
                                helix_spacing=3.0 * helix)
                p = _soil(gamma, phi, depth=2.0 * depth)
                out.append(min(_pullout(stype, p, depth)) / load)
        return out

    def test_the_eighteen_of_tsuha_and_aoki(self):
        capped = self._tsuha_aoki("critical_depth")
        whole = self._tsuha_aoki("overburden")
        assert len(capped) == 18
        assert 0.7 < statistics.mean(capped) < 1.0, capped
        assert max(capped) < 1.7, capped

        def spread(v):
            return statistics.pstdev(v) / statistics.mean(v)
        assert spread(capped) < spread(whole)
        # What it was before: more than three times one of the tests.
        assert max(whole) > 3.0, whole

    def test_the_thirteen_of_mitsch_and_clemence(self):
        """At 12 and 17 diameters in dense sand the shallow failure
        governs, on the safe side, and the plates have no say."""
        for depth_ft, kip in MC_TESTS:
            depth, helix = depth_ft * FOOT, 10 * INCH
            p = _soil(18.9, 37.0, depth=2.0 * depth)
            got = {}
            for mode in ("critical_depth", "overburden"):
                modes = _pullout(
                    _anchor(mode, shaft_type="square",
                            shaft_width=1.5 * INCH, number_of_helices=3,
                            average_helix_diameter=helix,
                            helix_spacing=3.0 * helix), p, depth)
                assert min(modes) == modes[0], (depth_ft, mode, modes)
                got[mode] = modes[0]
            assert got["critical_depth"] == got["overburden"]
            assert got["overburden"] < kip * KIP


# ======================================================================
class TestNeverMoreThanTheOverburden:
    def test_one_plate(self):
        from ogr_core.support import (plate_bearing,
                                      plate_bearing_critical_depth)
        lower = 0
        for deg in (0, 5, 20, 30, 35, 40, 45):
            for c in (0.0, 20.0):
                for sigma in (0.0, 1.0, 5.0, 20.0, 60.0, 300.0):
                    for gamma in (0.0, 9.0, 20.0):
                        phi = math.radians(deg)
                        whole = plate_bearing(1.0, c, phi, sigma)
                        capped = plate_bearing_critical_depth(
                            1.0, c, phi, sigma, gamma, 0.25)
                        assert 0.0 <= capped <= whole * (1.0 + 1e-14), (
                            deg, c, sigma, gamma)
                        lower += capped < whole * (1.0 - 1e-9)
        assert lower > 100, lower

    def test_the_bound_is_what_holds_a_shallow_plate(self):
        """Two diameters deep at 35 degrees, ``N'_q - 1`` over ``N_q`` is
        2.35: the term of Perko alone would give that many times more."""
        from ogr_core.support import (deep_bearing_factor, plate_bearing,
                                      plate_bearing_critical_depth)
        whole = plate_bearing(1.0, 0.0, PHI35, 10.0)
        alone = 10.0 * (deep_bearing_factor(PHI35) - 1.0)
        assert alone / whole > 2.3
        assert plate_bearing_critical_depth(
            1.0, 0.0, PHI35, 10.0, 20.0, 0.25) == whole

    def test_the_force_of_the_anchor_and_its_zero_at_the_tip(self):
        """Depth, friction, cohesion, helices, cut, water and two layers."""
        n = 0
        for phi, c in ((0.0, 30.0), (20.0, 15.0), (30.0, 0.0), (38.0, 0.0)):
            for water_y in (None, 2.0, -1.0, -6.0):
                p = _project([(-5.0, 17.0, 19.0, c, phi),
                              (None, 19.0, 21.0, c, max(0.0, phi - 5.0))],
                             water_y=water_y)
                for depth in (0.4, 1.5, 5.2, 9.0):
                    for helices in (1, 3):
                        kw = dict(number_of_helices=helices)
                        ends = (-6.0, -depth), (6.0, -depth - 0.3)
                        a = _anchor("critical_depth", **kw)
                        b = _anchor("overburden", **kw)
                        length, bond_a = _profile(p, a, *ends, segments=8)
                        _, bond_b = _profile(p, b, *ends, segments=8)
                        for left in (0.8, 2.5, 5.0):
                            fa = a.force_at(length - left, length, bond_a)
                            fb = b.force_at(length - left, length, bond_b)
                            assert fa <= fb * (1.0 + 1e-12), (
                                phi, water_y, depth, helices, left)
                            n += 1
                        assert a.force_at(length, length, bond_a) == 0.0
        assert n == 384


# ======================================================================
class TestWhatIsSaved:
    #: What OGR Core 0.2.36 writes for a helical anchor.
    OLD = {"type_id": "helical_anchor", "tensile_capacity": 150.0,
           "head_assembly_capacity": 100.0, "shear_capacity": 0.0,
           "out_of_plane_spacing": 2.0, "shaft_type": "round",
           "shaft_width": 0.09, "number_of_helices": 3,
           "average_helix_diameter": 0.25, "helix_spacing": 1.5,
           "id": "5b1c0b36-3f39-4b2c-9d3e-0c4b6f0f7a10",
           "_extras": {"_display_name": "Row A"}}

    def test_a_new_anchor_has_the_critical_depth(self):
        from ogr_core.support import HelicalAnchor
        a = HelicalAnchor()
        assert a.plate_bearing == "critical_depth"
        assert a.to_dict()["plate_bearing"] == "critical_depth"

    def test_an_old_file_keeps_its_bearing_and_its_text(self):
        from ogr_core.support import support_from_dict
        a = support_from_dict(copy.deepcopy(self.OLD))
        assert a.plate_bearing == "overburden"
        assert json.dumps(a.to_dict()) == json.dumps(self.OLD)
        # and turning it on is one more key, which survives the file
        a.plate_bearing = "critical_depth"
        again = support_from_dict(json.loads(json.dumps(a.to_dict())))
        assert again.plate_bearing == "critical_depth"
        assert again == a

    def test_a_whole_project_and_the_number_it_gives(self):
        """Two sets of the same data and different bearing, saved, opened
        and saved again: each keeps its own, and its plates their value."""
        from ogr_core.project import Project
        p = _soil()
        p.support_types = [_anchor("critical_depth"), _anchor("overburden")]
        saved = json.loads(json.dumps(p.to_dict()))
        q = Project.from_dict(copy.deepcopy(saved))
        assert q.to_dict()["support_types"] == saved["support_types"]
        assert ["plate_bearing" in t for t in saved["support_types"]] == [
            True, False]
        for old, new, value in zip(p.support_types, q.support_types,
                                   (33.4347, 142.2597)):
            assert new == old
            _, bond = _profile(q, new, (-6.0, -5.0), (0.0, -5.0))
            assert abs(bond.stations[0][1] - value) < 1e-4

    def test_a_copy_and_an_import_keep_it(self):
        from ogr_core.project.properties_import import import_properties
        from ogr_core.support import HelicalAnchor
        for mode in ("critical_depth", "overburden"):
            source, target = _soil(), _soil()
            source.support_types = [_anchor(mode)]
            import_properties(target, source, materials=False)
            assert [t.plate_bearing for t in target.support_types] == [mode]
            twin = HelicalAnchor.from_dict(source.support_types[0].to_dict())
            assert twin.plate_bearing == mode

    def test_an_anchor_with_no_set_of_its_own(self):
        """A file may place an anchor and define no set. It says nothing of
        the bearing either, and used to get the defaults of the class: it
        must not change its number because a default did."""
        from ogr_core.geometry import Vertex
        from ogr_core.project import Project
        from ogr_core.support import (HelicalAnchor, SupportInstance,
                                      resolve_support_type)
        p = _soil()
        p.supports.append(SupportInstance(
            type_id="helical_anchor", head=Vertex(-6.0, -5.0),
            tail=Vertex(0.0, -5.0)))
        q = Project.from_dict(json.loads(json.dumps(p.to_dict())))
        got = resolve_support_type(q, q.supports[0])
        assert got == HelicalAnchor(plate_bearing="overburden")
        # A set of the project decides as soon as there is one.
        q.support_types = [_anchor("critical_depth")]
        assert resolve_support_type(q, q.supports[0]) is q.support_types[0]

    def test_no_other_type_changes_its_undeclared_set(self):
        from ogr_core.support import support_registry
        for tid, cls in support_registry().items():
            if tid != "helical_anchor":
                assert cls.undeclared() == cls(), tid


# ======================================================================
class TestTheChoiceItself:
    def test_a_value_that_is_neither_is_declared(self):
        """Not taken for one of the two: they give different answers. And
        what came in the file is what is kept and shown."""
        from ogr_core.support import SupportEvaluationError, support_from_dict
        p = _soil()
        for bad in ("other", "", None, "Critical_Depth"):
            a = support_from_dict(dict(TestWhatIsSaved.OLD,
                                       plate_bearing=bad))
            assert a.plate_bearing == bad
            assert a.to_dict()["plate_bearing"] == bad
            try:
                _profile(p, a, (-6.0, -5.0), (0.0, -5.0))
            except SupportEvaluationError as exc:
                assert "plate_bearing" in exc.reason, exc.reason
                assert repr(bad) in exc.reason, exc.reason
            else:
                raise AssertionError(f"accepted {bad!r}")

    def test_the_editor_can_offer_it(self):
        """What a program builds its editor from says the same as the
        class: the two values, the default and the tab."""
        from ogr_core.support import (PLATE_BEARING_CRITICAL_DEPTH,
                                      PLATE_BEARING_OVERBURDEN, HelicalAnchor)
        from ogr_core.support.support import PARAMETER_CHOICES
        assert PARAMETER_CHOICES["plate_bearing"] == (
            PLATE_BEARING_CRITICAL_DEPTH, PLATE_BEARING_OVERBURDEN)
        assert (HelicalAnchor.PARAMETERS["plate_bearing"][0]
                == HelicalAnchor().plate_bearing)
        tabbed = [n for names in HelicalAnchor.PARAMETER_TABS.values()
                  for n in names]
        assert sorted(tabbed) == sorted(HelicalAnchor.PARAMETERS)
