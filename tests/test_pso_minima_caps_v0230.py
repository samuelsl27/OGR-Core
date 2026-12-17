# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.30 — the two caps of the multimodal Particle Swarm (OGR Slip2D, its
D495).

``SearchSettings.pso_max_minima`` (at most this many minima, those of
lowest factor of safety) and ``SearchSettings.pso_max_minima_fos`` (only the
minima below this factor of safety). Both count only with
``pso_multiple_minima`` on; the swarm that applies them is the engine's, and
the test that shows they move the number (rule 7) is the program's.

Here: both default to ``None``; with ``None`` neither key is written, in
``search`` or in the file, so the file and the fingerprint of an existing
project do not move; set, they survive ``to_dict``/``from_dict`` and a save
and open; a file that carries them opens in a ``SearchSettings.from_dict``
that does not know them (what an older program does). And the two rules:
``pso_max_minima_refusal`` takes ``None`` and integers of at least 1;
``pso_max_minima_fos_refusal`` takes ``None`` and finite numbers above 0;
each refuses the rest with a stable code and a message from the catalogue.
"""
from __future__ import annotations

import json
import math
from dataclasses import fields



CAPS = ("pso_max_minima", "pso_max_minima_fos")


def _search(**values):
    from ogr_core.project.settings import SearchSettings
    s = SearchSettings()
    for k, v in values.items():
        setattr(s, k, v)
    return s


class TestTheDefaults:

    def test_both_are_none(self):
        from ogr_core.project.settings import SearchSettings
        s = SearchSettings()
        assert s.pso_max_minima is None
        assert s.pso_max_minima_fos is None

    def test_they_sit_beside_the_multimodal_switch(self):
        from ogr_core.project.settings import SearchSettings
        names = [f.name for f in fields(SearchSettings)]
        i = names.index("pso_niche_radius_pct")
        assert names[i - 1] == "pso_multiple_minima"
        assert names[i + 1:i + 3] == list(CAPS)


class TestNoneIsNotWritten:

    def test_a_project_without_caps_does_not_carry_the_keys(self):
        from ogr_core.project.settings import ProjectSettings, SearchSettings
        data = ProjectSettings().to_dict()
        for key in CAPS:
            assert key not in data["search"]
        # every other field of ``search`` is still written: the block is
        # the one written before this version. ``pso_convex_only`` (v0.2.31)
        # is not written while off either.
        assert set(data["search"]) == {
            f.name for f in fields(SearchSettings)} - set(CAPS) - {
            "pso_convex_only"}

    def test_nor_with_the_multimodal_swarm_on(self):
        from ogr_core.project import Project
        p = Project("Without caps")
        p.settings.search.search_method = "particle_swarm"
        p.settings.search.pso_multiple_minima = True
        text = json.dumps(p.to_dict())
        for key in CAPS:
            assert key not in text

    def test_one_set_writes_only_that_one(self):
        from ogr_core.project.settings import ProjectSettings
        s = ProjectSettings()
        s.search.pso_max_minima = 3
        data = s.to_dict()
        assert data["search"]["pso_max_minima"] == 3
        assert "pso_max_minima_fos" not in data["search"]
        s = ProjectSettings()
        s.search.pso_max_minima_fos = 1.5
        data = s.to_dict()
        assert data["search"]["pso_max_minima_fos"] == 1.5
        assert "pso_max_minima" not in data["search"]

    def test_to_dict_does_not_change_the_settings(self):
        from ogr_core.project.settings import ProjectSettings
        s = ProjectSettings()
        s.to_dict()
        assert s.search.pso_max_minima is None
        assert s.search.pso_max_minima_fos is None


class TestTheRoundTrip:

    def test_through_the_project_settings(self):
        from ogr_core.project.settings import ProjectSettings
        s = ProjectSettings()
        s.search.pso_multiple_minima = True
        s.search.pso_max_minima = 4
        s.search.pso_max_minima_fos = 1.3
        data = s.to_dict()
        assert data["search"]["pso_max_minima"] == 4
        assert data["search"]["pso_max_minima_fos"] == 1.3
        back = ProjectSettings.from_dict(data)
        assert back.search.pso_max_minima == 4
        assert type(back.search.pso_max_minima) is int
        assert back.search.pso_max_minima_fos == 1.3
        assert back.search.pso_multiple_minima is True
        assert back == s
        assert back.to_dict() == data

    def test_without_caps_too(self):
        from ogr_core.project.settings import ProjectSettings
        s = ProjectSettings()
        back = ProjectSettings.from_dict(s.to_dict())
        assert back.search.pso_max_minima is None
        assert back.search.pso_max_minima_fos is None
        assert back == s

    def test_through_a_save_and_an_open(self, tmp_path):
        from ogr_core.project import Project
        p = Project("With caps")
        p.settings.search.search_method = "particle_swarm"
        p.settings.search.pso_multiple_minima = True
        p.settings.search.pso_max_minima = 2
        p.settings.search.pso_max_minima_fos = 1.25
        path = p.save(tmp_path / "caps.ogr")
        stored = json.loads(path.read_text(encoding="utf-8"))
        assert stored["settings"]["search"]["pso_max_minima"] == 2
        assert stored["settings"]["search"]["pso_max_minima_fos"] == 1.25
        back = Project.load(path)
        assert back.settings.search.pso_max_minima == 2
        assert back.settings.search.pso_max_minima_fos == 1.25
        assert back.settings == p.settings

    def test_a_reader_that_does_not_know_them_still_opens_the_block(self):
        """What a program pinned to v0.2.29 does: ``from_dict`` drops a key
        it does not know, so the file opens and runs without the cap."""
        from ogr_core.project.settings import SearchSettings
        data = SearchSettings().__dict__.copy()
        data.pop("_migration_notes", None)
        data.update(pso_max_minima=2, pso_max_minima_fos=1.25,
                    a_key_from_a_newer_core=7)
        s = SearchSettings.from_dict(data)
        assert s.pso_max_minima == 2
        assert not hasattr(s, "a_key_from_a_newer_core")


def _max_why(value):
    from ogr_core.project.rules import pso_max_minima_refusal
    return pso_max_minima_refusal(_search(pso_max_minima=value))


def _fos_why(value):
    from ogr_core.project.rules import pso_max_minima_fos_refusal
    return pso_max_minima_fos_refusal(_search(pso_max_minima_fos=value))


class TestTheMaxMinimaRule:

    def test_none_and_integers_of_at_least_one_pass(self):
        import numpy as np
        for value in (None, 1, 2, 50, 10**6, np.int64(3)):
            assert _max_why(value) is None, value

    def test_zero_negatives_and_what_is_not_an_integer_are_refused(self):
        for value in (0, -1, -100, 2.5, 3.0, math.nan, math.inf, True,
                      False, "3", [3]):
            why = _max_why(value)
            assert why is not None, value
            assert why.code == "pso_max_minima_invalid", value

    def test_the_message(self):
        from ogr_core.project import messages as M
        why = _max_why(0)
        assert why.message.code == M.PSO_MAX_MINIMA_INVALID
        assert why.message.code == "rule.pso_max_minima_invalid"
        assert why.message.args == {"value": 0}
        assert why.message == (
            "The maximum number of minima the Particle Swarm reports must "
            "be a whole number of at least 1, got 0.")
        assert why.cause is None
        assert M.REFUSALS[M.PSO_MAX_MINIMA_INVALID].english == (
            "The maximum number of minima the Particle Swarm reports must "
            "be a whole number of at least 1, got {value}.")

    def test_it_reads_the_value_alone(self):
        # off or on, the same answer: when the cap counts is the engine's
        from ogr_core.project.rules import pso_max_minima_refusal
        for multiple in (False, True):
            s = _search(pso_max_minima=0, pso_multiple_minima=multiple)
            assert pso_max_minima_refusal(s) is not None
            s = _search(pso_max_minima=3, pso_multiple_minima=multiple)
            assert pso_max_minima_refusal(s) is None

    def test_it_does_not_change_the_settings(self):
        from ogr_core.project.rules import pso_max_minima_refusal
        s = _search(pso_max_minima=2.5)
        pso_max_minima_refusal(s)
        assert s.pso_max_minima == 2.5


class TestTheMaxMinimaFosRule:

    def test_none_and_finite_numbers_above_zero_pass(self):
        for value in (None, 1.5, 1, 0.01, 5e-324, 1e300):
            assert _fos_why(value) is None, value

    def test_zero_negatives_nan_infinities_and_text_are_refused(self):
        for value in (0.0, -0.0, 0, -1.0, math.nan, math.inf, -math.inf,
                      True, False, "abc", [1.5]):
            why = _fos_why(value)
            assert why is not None, value
            assert why.code == "pso_max_minima_fos_invalid", value

    def test_nan_is_refused_although_it_is_not_below_zero(self):
        nan = math.nan
        assert not (nan <= 0.0) and not (nan > 0.0)
        assert _fos_why(nan) is not None

    def test_the_message(self):
        from ogr_core.project import messages as M
        why = _fos_why(-1.0)
        assert why.message.code == M.PSO_MAX_MINIMA_FOS_INVALID
        assert why.message.code == "rule.pso_max_minima_fos_invalid"
        assert why.message.args == {"value": -1.0}
        assert why.message == (
            "The factor of safety below which the Particle Swarm reports a "
            "minimum must be a finite number above 0, got -1.0.")
        assert why.cause is None
        assert _fos_why(math.inf).message.endswith("got inf.")
        assert _fos_why("abc").message.endswith("got abc.")

    def test_it_does_not_change_the_settings(self):
        from ogr_core.project.rules import pso_max_minima_fos_refusal
        s = _search(pso_max_minima_fos=-2)
        pso_max_minima_fos_refusal(s)
        assert s.pso_max_minima_fos == -2


class TestTheOtherRulesDoNotMove:

    def test_the_demo_project_passes_both(self):
        from ogr_core.project.demo import build_demo_project
        from ogr_core.project.rules import (pso_max_minima_fos_refusal,
                                            pso_max_minima_refusal)
        p = build_demo_project()
        assert pso_max_minima_refusal(p.settings.search) is None
        assert pso_max_minima_fos_refusal(p.settings.search) is None

    def test_a_bad_cap_does_not_trip_the_tolerance_rule(self):
        from ogr_core.project.rules import optimize_tolerance_refusal
        s = _search(pso_max_minima=0, pso_max_minima_fos=-1.0)
        assert optimize_tolerance_refusal(s) is None
