# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.29 — the interslice function defined by points (OGR Slip2D, its D481).

``MethodsSettings.interslice_points``: pairs ``[x, f]``, read by GLE only
when ``interslice_function == "points"``. The core only stores them; the
engine validates them and the test that shows they move the number (rule 7)
is the program's.

Here: the default is ``None``; a project without points does not carry the
key, in ``methods`` or in the file, so its fingerprint does not move; points
survive ``to_dict``/``from_dict`` and a save and open, coming back as a list
of lists of ``float`` that compares equal to what was saved, even when they
were set as tuples or ints; a value the engine would refuse still opens; and
``MethodsSettings`` still refuses a key it does not know, which is why a file
with points does not open in a program pinned to v0.2.28 or older.
"""
from __future__ import annotations

import json
from dataclasses import fields

import pytest


POINTS = [[0.0, 0.0], [0.25, 0.8], [0.5, 1.0], [0.75, 0.6], [1.0, 0.0]]


class TestInterslicePoints:
    def test_the_default_is_none(self):
        from ogr_core.project.settings import MethodsSettings
        assert MethodsSettings().interslice_points is None

    def test_a_project_without_points_does_not_carry_the_key(self):
        from ogr_core.project.settings import MethodsSettings, ProjectSettings
        data = ProjectSettings().to_dict()
        assert "interslice_points" not in data["methods"]
        # Every other field of ``methods`` is still written: the block is
        # the one written before this version.
        assert set(data["methods"]) == {
            f.name for f in fields(MethodsSettings)} - {"interslice_points"}

    def test_the_file_of_a_project_without_points_does_not_carry_it(self):
        from ogr_core.project import Project
        p = Project("Without points")
        p.settings.methods.interslice_function = "points"
        text = json.dumps(p.to_dict())
        assert "interslice_points" not in text

    def test_the_points_survive_the_project_settings(self):
        from ogr_core.project.settings import ProjectSettings
        s = ProjectSettings()
        s.methods.interslice_function = "points"
        s.methods.interslice_points = [list(p) for p in POINTS]
        data = s.to_dict()
        assert data["methods"]["interslice_points"] == POINTS
        back = ProjectSettings.from_dict(data)
        assert back.methods.interslice_points == POINTS
        assert back.methods.interslice_function == "points"
        assert back.to_dict() == data

    def test_the_points_survive_a_save_and_an_open(self, tmp_path):
        from ogr_core.project import Project
        p = Project("With points")
        p.settings.methods.enabled_methods = ["gle_morgenstern_price"]
        p.settings.methods.interslice_function = "points"
        p.settings.methods.interslice_points = [list(q) for q in POINTS]
        path = p.save(tmp_path / "points.ogr")
        stored = json.loads(path.read_text(encoding="utf-8"))
        assert stored["settings"]["methods"]["interslice_points"] == POINTS
        back = Project.load(path)
        assert back.settings.methods.interslice_points == POINTS
        assert back.settings == p.settings

    def test_they_come_back_as_lists_of_floats(self):
        """Tuples and ints, set in memory, come back as lists of floats:
        what JSON gives back, so a second save writes the same file."""
        from ogr_core.project.settings import MethodsSettings, ProjectSettings
        m = MethodsSettings.from_dict(
            {"interslice_points": ((0, 0), (0.5, 1), (1, 0))})
        assert m.interslice_points == [[0.0, 0.0], [0.5, 1.0], [1.0, 0.0]]
        assert type(m.interslice_points) is list
        for pair in m.interslice_points:
            assert type(pair) is list
            assert all(type(v) is float for v in pair)

        s = ProjectSettings()
        s.methods.interslice_points = [(0, 0), (1, 1)]
        back = ProjectSettings.from_dict(json.loads(json.dumps(s.to_dict())))
        assert back.methods.interslice_points == [[0.0, 0.0], [1.0, 1.0]]
        assert all(type(v) is float
                   for pair in back.methods.interslice_points for v in pair)

    def test_an_empty_list_is_written(self):
        """Only ``None`` is left out: an empty list is a value, and the
        engine is the one that says it is not enough points."""
        from ogr_core.project.settings import ProjectSettings
        s = ProjectSettings()
        s.methods.interslice_points = []
        data = s.to_dict()
        assert data["methods"]["interslice_points"] == []
        assert ProjectSettings.from_dict(data).methods.interslice_points == []

    def test_a_value_the_engine_would_refuse_still_opens(self):
        """The core does not validate: a file whose points are not pairs
        of numbers opens with them as they are, for the engine to refuse."""
        from ogr_core.project.settings import MethodsSettings
        for raw in ("abc", [[0, "a"], [1, 1]], [5, [1, 1]], [[0.0, None]]):
            m = MethodsSettings.from_dict({"interslice_points": raw})
            assert m.interslice_points is not None
        m = MethodsSettings.from_dict({"interslice_points": [[0, "a"]]})
        assert m.interslice_points == [[0.0, "a"]]
        m = MethodsSettings.from_dict({"interslice_points": [[True, 1]]})
        assert m.interslice_points == [[True, 1.0]]

    def test_the_other_methods_fields_are_read_as_before(self):
        from ogr_core.project.settings import MethodsSettings
        m = MethodsSettings.from_dict({"num_slices": 40,
                                       "interslice_function": "clipped_sine"})
        assert m.num_slices == 40
        assert m.interslice_function == "clipped_sine"
        assert m.interslice_points is None
        assert MethodsSettings.from_dict({}) == MethodsSettings()

    def test_methods_settings_still_refuses_an_unknown_key(self):
        """Why a file with points does not open in a program pinned to an
        older core: if this ever stops raising, the comment beside the field
        no longer holds."""
        from ogr_core.project.settings import MethodsSettings
        with pytest.raises(TypeError):
            MethodsSettings.from_dict({"not_a_field": 1})
        with pytest.raises(TypeError):
            MethodsSettings(not_a_field=1)
