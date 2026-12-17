# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.31 — two fields asked for by OGR Slip2D.

``WaterLevelMode.FILLED_HEIGHT_ABOVE_BOUNDARY`` with
``TensionCrackProperties.height`` (its D546): the water in a tension crack
stands ``height`` above the crack's own boundary, at the x of the wall. On a
horizontal boundary that is a fixed elevation; on an inclined one the level
follows the boundary, which ``FILLED_BELOW_ELEVATION`` cannot say. The level
is clamped to ``[bottom, top]`` like every other mode. ``height`` is written
only when it is not 0, so a file saved before this version reads the same
and keeps its fingerprint. ``rules.tension_crack_height_refusal`` takes
finite numbers of at least 0.

``SearchSettings.pso_convex_only`` (its D495): the Particle Swarm's own
"only convex surfaces", beside the other ``pso_*`` fields. Off by default
and written only when on.

What the engine does with either (the level on the wall, the filter on the
candidates), and the test that each moves the number (rule 7), are the
program's.
"""
from __future__ import annotations

import json
import math
from dataclasses import fields


#: The tension crack boundary of case 027-4 of OGR Slip2D's bank, in m
BOUNDARY = ((30.785, 26.822), (60.96, 30.175))
#: and its 6 ft of water
SIX_FEET = 6 * 0.3048


def _props(**values):
    from ogr_core.geometry.tension_crack import (TensionCrackProperties,
                                                 WaterLevelMode)
    values.setdefault("mode", WaterLevelMode.FILLED_HEIGHT_ABOVE_BOUNDARY)
    return TensionCrackProperties(**values)


def _boundary_y(x):
    """The boundary of 027-4 at ``x``, as the caller interpolates it."""
    from ogr_core.geometry.primitives import Polyline, Vertex
    from ogr_core.geometry.tension_crack import _y_on_polyline
    line = Polyline([Vertex(*p) for p in BOUNDARY])
    return _y_on_polyline(line, x)


class TestTheMode:

    def test_its_value(self):
        from ogr_core.geometry.tension_crack import WaterLevelMode
        assert (WaterLevelMode("filled_height_above_boundary")
                is WaterLevelMode.FILLED_HEIGHT_ABOVE_BOUNDARY)

    def test_the_height_defaults_to_zero(self):
        from ogr_core.geometry.tension_crack import TensionCrackProperties
        assert TensionCrackProperties().height == 0.0

    def test_the_other_modes_do_not_read_the_height(self):
        from ogr_core.geometry.tension_crack import WaterLevelMode
        for mode in WaterLevelMode:
            if mode is WaterLevelMode.FILLED_HEIGHT_ABOVE_BOUNDARY:
                continue
            a = _props(mode=mode, elevation=25.0, depth=1.0,
                       percent_filled=40.0)
            b = _props(mode=mode, elevation=25.0, depth=1.0,
                       percent_filled=40.0, height=3.0)
            assert (a.water_level_at(40.0, 32.0, 27.0)
                    == b.water_level_at(40.0, 32.0, 27.0)), mode
            assert a.is_dry() == b.is_dry(), mode


class TestTheLevel:

    def test_on_an_inclined_boundary_it_follows_the_wall(self):
        p = _props(height=SIX_FEET)
        levels = []
        for x in (35.0, 45.0, 55.0):
            bottom = _boundary_y(x)
            top = bottom + 10.0
            wl = p.water_level_at(x, top, bottom)
            assert math.isclose(wl, bottom + SIX_FEET, abs_tol=1e-12), x
            levels.append(wl)
        # the boundary rises 3.353 m over 30.175 m: so does the water
        slope = (BOUNDARY[1][1] - BOUNDARY[0][1]) / (
            BOUNDARY[1][0] - BOUNDARY[0][0])
        assert math.isclose(levels[1] - levels[0], 10.0 * slope,
                            rel_tol=1e-12)
        assert math.isclose(levels[2] - levels[1], 10.0 * slope,
                            rel_tol=1e-12)

    def test_a_fixed_elevation_does_not(self):
        """The difference that is the reason for the mode: the elevation
        that gives the same water at one wall gives other water at the
        next."""
        from ogr_core.geometry.tension_crack import WaterLevelMode
        x0, x1 = 35.0, 55.0
        b0, b1 = _boundary_y(x0), _boundary_y(x1)
        fixed = _props(mode=WaterLevelMode.FILLED_BELOW_ELEVATION,
                       elevation=b0 + SIX_FEET)
        above = _props(height=SIX_FEET)
        assert math.isclose(fixed.water_level_at(x0, b0 + 10, b0),
                            above.water_level_at(x0, b0 + 10, b0))
        assert not math.isclose(fixed.water_level_at(x1, b1 + 10, b1),
                                above.water_level_at(x1, b1 + 10, b1))

    def test_on_a_horizontal_boundary_it_is_a_fixed_elevation(self):
        from ogr_core.geometry.tension_crack import WaterLevelMode
        fixed = _props(mode=WaterLevelMode.FILLED_BELOW_ELEVATION,
                       elevation=21.5)
        above = _props(height=1.5)
        for x in (0.0, 7.0, 13.0):
            assert (above.water_level_at(x, 25.0, 20.0)
                    == fixed.water_level_at(x, 25.0, 20.0) == 21.5)

    def test_clamped_to_the_top(self):
        p = _props(height=100.0)
        assert p.water_level_at(40.0, 31.0, 28.0) == 31.0

    def test_clamped_to_the_bottom(self):
        # a negative height is refused by the rule; the level still does
        # not go below the crack
        p = _props(height=-2.0)
        assert p.water_level_at(40.0, 31.0, 28.0) == 28.0

    def test_zero_is_the_bottom(self):
        assert _props(height=0.0).water_level_at(40.0, 31.0, 28.0) == 28.0

    def test_inside_the_crack(self):
        assert _props(height=1.25).water_level_at(40.0, 31.0, 28.0) == 29.25


class TestIsDry:

    def test_zero_and_below_are_dry(self):
        for h in (0.0, -0.0, -1.0):
            assert _props(height=h).is_dry(), h

    def test_a_height_above_zero_is_not(self):
        for h in (1e-9, 0.5, 100.0):
            assert not _props(height=h).is_dry(), h

    def test_the_height_alone_does_not_dry_another_mode(self):
        from ogr_core.geometry.tension_crack import WaterLevelMode
        assert not _props(mode=WaterLevelMode.FILLED, height=0.0).is_dry()


class TestTheFile:

    def test_the_round_trip(self):
        from ogr_core.geometry.tension_crack import TensionCrackProperties
        p = _props(height=SIX_FEET)
        data = p.to_dict()
        assert data["mode"] == "filled_height_above_boundary"
        assert data["height"] == SIX_FEET
        back = TensionCrackProperties.from_dict(data)
        assert back == p
        assert back.to_dict() == data

    def test_zero_is_not_written(self):
        from ogr_core.geometry.tension_crack import TensionCrackProperties
        assert "height" not in TensionCrackProperties().to_dict()
        assert "height" not in _props(height=0.0).to_dict()

    def test_the_block_of_an_existing_project_does_not_move(self):
        from ogr_core.geometry.tension_crack import TensionCrackProperties
        assert set(TensionCrackProperties().to_dict()) == {
            "mode", "percent_filled", "elevation", "depth", "piezo_id"}

    def test_a_block_without_height_reads_zero(self):
        from ogr_core.geometry.tension_crack import (TensionCrackProperties,
                                                     WaterLevelMode)
        old = {"mode": "filled_to_depth", "percent_filled": 100.0,
               "elevation": 0.0, "depth": 1.5, "piezo_id": None}
        p = TensionCrackProperties.from_dict(old)
        assert p.height == 0.0
        assert p.mode is WaterLevelMode.FILLED_TO_DEPTH
        assert p.to_dict() == old

    def test_through_a_save_and_an_open(self, tmp_path):
        from ogr_core.geometry.tension_crack import WaterLevelMode
        from ogr_core.project import Project
        p = Project("Crack")
        p.tension_crack_properties = _props(height=SIX_FEET)
        path = p.save(tmp_path / "crack.ogr")
        stored = json.loads(path.read_text(encoding="utf-8"))
        assert stored["tension_crack_properties"]["height"] == SIX_FEET
        back = Project.load(path)
        tc = back.tension_crack_properties
        assert tc.mode is WaterLevelMode.FILLED_HEIGHT_ABOVE_BOUNDARY
        assert tc.height == SIX_FEET

    def test_a_project_saved_without_it_opens_with_zero(self, tmp_path):
        from ogr_core.project import Project
        p = Project("No height")
        path = p.save(tmp_path / "old.ogr")
        stored = json.loads(path.read_text(encoding="utf-8"))
        assert "height" not in stored["tension_crack_properties"]
        back = Project.load(path)
        assert back.tension_crack_properties.height == 0.0


def _why(value):
    from ogr_core.project.rules import tension_crack_height_refusal
    return tension_crack_height_refusal(_props(height=value))


class TestTheRule:

    def test_finite_numbers_of_at_least_zero_pass(self):
        import numpy as np
        for value in (0.0, -0.0, 0, 1, SIX_FEET, 1e300, np.float64(2.0)):
            assert _why(value) is None, value

    def test_negatives_nan_infinities_and_text_are_refused(self):
        for value in (-1e-12, -1.0, math.nan, math.inf, -math.inf, True,
                      False, "abc", [1.0], None):
            why = _why(value)
            assert why is not None, value
            assert why.code == "tension_crack_height_invalid", value

    def test_nan_is_refused_although_it_is_not_below_zero(self):
        nan = math.nan
        assert not (nan < 0.0)
        assert _why(nan) is not None

    def test_the_message(self):
        from ogr_core.project import messages as M
        why = _why(-1.0)
        assert why.message.code == M.TENSION_CRACK_HEIGHT_INVALID
        assert why.message.code == "rule.tension_crack_height_invalid"
        assert why.message.args == {"value": -1.0}
        assert why.message == (
            "The height of the water in the tension crack, measured from "
            "the crack's boundary, must be a finite number of at least 0, "
            "got -1.0.")
        assert why.cause is None
        assert _why(math.inf).message.endswith("got inf.")
        assert _why("abc").message.endswith("got abc.")

    def test_it_reads_the_value_alone(self):
        from ogr_core.geometry.tension_crack import WaterLevelMode
        from ogr_core.project.rules import tension_crack_height_refusal
        for mode in WaterLevelMode:
            assert tension_crack_height_refusal(
                _props(mode=mode, height=-1.0)) is not None, mode
            assert tension_crack_height_refusal(
                _props(mode=mode, height=1.0)) is None, mode

    def test_it_does_not_change_the_properties(self):
        from ogr_core.project.rules import tension_crack_height_refusal
        p = _props(height=-3.0)
        tension_crack_height_refusal(p)
        assert p.height == -3.0

    def test_the_demo_project_passes(self):
        from ogr_core.project.demo import build_demo_project
        from ogr_core.project.rules import tension_crack_height_refusal
        p = build_demo_project()
        assert tension_crack_height_refusal(p.tension_crack_properties) is None


class TestPsoConvexOnly:

    def test_off_by_default(self):
        from ogr_core.project.settings import SearchSettings
        assert SearchSettings().pso_convex_only is False

    def test_it_sits_with_the_swarm(self):
        from ogr_core.project.settings import SearchSettings
        names = [f.name for f in fields(SearchSettings)]
        i = names.index("pso_convex_only")
        assert names[i - 1] == "pso_max_minima_fos"
        assert all(n.startswith("pso_") for n in names[i - 5:i + 1])

    def test_off_is_not_written(self):
        from ogr_core.project.settings import ProjectSettings
        assert "pso_convex_only" not in ProjectSettings().to_dict()["search"]

    def test_the_other_convex_switches_still_are(self):
        from ogr_core.project.settings import ProjectSettings
        search = ProjectSettings().to_dict()["search"]
        for key in ("sa_convex_only", "path_convex_only",
                    "block_convex_only"):
            assert search[key] is False, key

    def test_on_is_written_and_read(self):
        from ogr_core.project.settings import ProjectSettings
        s = ProjectSettings()
        s.search.pso_convex_only = True
        data = s.to_dict()
        assert data["search"]["pso_convex_only"] is True
        back = ProjectSettings.from_dict(data)
        assert back.search.pso_convex_only is True
        assert back == s
        assert back.to_dict() == data

    def test_to_dict_does_not_change_the_settings(self):
        from ogr_core.project.settings import ProjectSettings
        s = ProjectSettings()
        s.to_dict()
        assert s.search.pso_convex_only is False

    def test_a_block_without_it_reads_off(self):
        from ogr_core.project.settings import SearchSettings
        data = SearchSettings().__dict__.copy()
        data.pop("_migration_notes", None)
        data.pop("pso_convex_only")
        assert SearchSettings.from_dict(data).pso_convex_only is False

    def test_through_a_save_and_an_open(self, tmp_path):
        from ogr_core.project import Project
        p = Project("Convex swarm")
        p.settings.search.search_method = "particle_swarm"
        p.settings.search.pso_convex_only = True
        path = p.save(tmp_path / "convex.ogr")
        stored = json.loads(path.read_text(encoding="utf-8"))
        assert stored["settings"]["search"]["pso_convex_only"] is True
        back = Project.load(path)
        assert back.settings.search.pso_convex_only is True
        assert back.settings == p.settings
