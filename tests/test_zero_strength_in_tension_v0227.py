# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.27 — the project setting for the zero strength of a base in tension
(OGR Slip2D, its D536).

``AdvancedSettings.zero_strength_in_tension``: True computes a slice base
whose shear strength would be negative with zero strength, False with that
negative strength. The core only stores it; each method of the program
applies it, and the test that shows it moves the number (rule 7) is the
program's.

Here: the default is True; a block without the key (every file saved
before this version) reads True; False survives ``to_dict`` and
``from_dict``, alone and inside a whole ``ProjectSettings``; and the field
lives in ``advanced`` and not in ``methods``, because ``MethodsSettings``
raises on a key it does not know and a file carrying it would not open in a
program pinned to an older core.
"""
from __future__ import annotations

from dataclasses import asdict

import pytest


class TestZeroStrengthInTension:
    def test_the_default_is_on(self):
        from ogr_core.project.settings import AdvancedSettings
        assert AdvancedSettings().zero_strength_in_tension is True

    def test_a_block_without_the_key_reads_the_default(self):
        from ogr_core.project.settings import AdvancedSettings
        stored = asdict(AdvancedSettings())
        del stored["zero_strength_in_tension"]
        assert AdvancedSettings.from_dict(stored).zero_strength_in_tension is True
        assert AdvancedSettings.from_dict({}).zero_strength_in_tension is True

    def test_the_value_survives_the_advanced_block(self):
        from ogr_core.project.settings import AdvancedSettings
        for value in (True, False):
            stored = asdict(AdvancedSettings(zero_strength_in_tension=value))
            assert stored["zero_strength_in_tension"] is value
            back = AdvancedSettings.from_dict(stored)
            assert back.zero_strength_in_tension is value

    def test_the_value_survives_the_project_settings(self):
        from ogr_core.project.settings import ProjectSettings
        for value in (True, False):
            s = ProjectSettings()
            s.advanced.zero_strength_in_tension = value
            data = s.to_dict()
            assert data["advanced"]["zero_strength_in_tension"] is value
            assert "zero_strength_in_tension" not in data["methods"]
            back = ProjectSettings.from_dict(data)
            assert back.advanced.zero_strength_in_tension is value

    def test_it_does_not_disturb_the_other_advanced_fields(self):
        """A block saved before this version keeps every value it carried."""
        from ogr_core.project.settings import AdvancedSettings
        stored = asdict(AdvancedSettings(check_tensile_stresses=True,
                                         tensile_percent=80.0,
                                         max_lambda=3.0))
        del stored["zero_strength_in_tension"]
        a = AdvancedSettings.from_dict(stored)
        assert a.check_tensile_stresses is True
        assert a.tensile_percent == 80.0
        assert a.max_lambda == 3.0

    def test_methods_settings_still_refuses_an_unknown_key(self):
        """Why the field is not in ``methods``: if this ever stops raising, the
        reason recorded beside the field no longer holds."""
        from ogr_core.project.settings import MethodsSettings
        with pytest.raises(TypeError):
            MethodsSettings(zero_strength_in_tension=True)
