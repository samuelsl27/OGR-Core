# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.34 — an undo keeps the objects of the model (OGR Slip2D, its D510).

What was found. ``SnapshotCommand`` put back COPIES of every attribute it
had captured, whether the step had changed it or not. From then on
``project.boundaries`` held other objects, and ``AddBoundaryCommand.undo``,
which looks for its own boundary by identity (D445), did not find it: the
step left the stack, the window said "Undone" and the boundary stayed.

Looking for it by id is not the answer: with "add, a script moves it from
y = 0 to y = 5, undo both, redo the first", the command puts back its own
object, which the script modified, and the boundary comes out at y = 5.

Invariants:

* after an undo, a redo or a failed step, every element of the model is the
  object it was, with the content it had;
* only what the step changed is put back, and only that can be in ``kept``;
* a command that does not find what it has to take away says so
  (``missing``), and a macro says it for its children;
* D445 (one boundary, by identity) and D203 (what another hand changed since
  is kept, and named) hold as before.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

import pytest

from ogr_core.geometry import Boundary, BoundaryType, Polyline, Vertex
from ogr_core.project import Project
from ogr_core.project import commands as C


def _ring(y: float = 0.0) -> Boundary:
    return Boundary(
        polyline=Polyline([Vertex(0, y), Vertex(10, y), Vertex(10, y + 5),
                           Vertex(0, y + 5)], closed=True),
        btype=BoundaryType.EXTERNAL)


def _material(name: str = "Clay"):
    from ogr_core.materials import Material
    from ogr_core.materials.builtin_models import MohrCoulomb
    return Material(name=name, unit_weight=18.0,
                    strength=MohrCoulomb(cohesion=5.0, friction_angle=30.0))


def _y(project) -> float:
    return project.boundaries[0].polyline.vertices[0].y


def _raise_5m(project) -> None:
    pl = project.boundaries[0].polyline
    pl.vertices = [Vertex(v.x, v.y + 5.0) for v in pl.vertices]


def _slices_77(project) -> None:
    project.settings.methods.num_slices = 77


def _saved(project) -> str:
    return json.dumps(project.to_dict(), sort_keys=True)


class TestTheFourSequences:
    def test_add_then_change_a_setting_undone_twice(self):
        p, stack = Project(), C.CommandStack()
        before = _saved(p)
        stack.do(p, C.AddBoundaryCommand(_ring()))
        stack.do(p, C.SnapshotCommand("setting", _slices_77))
        stack.undo(p)
        cmd = stack.undo(p)
        assert p.boundaries == [] and cmd.missing is False
        assert _saved(p) == before

    def test_add_then_a_script_moves_it_undone_and_redone(self):
        p, stack = Project(), C.CommandStack()
        stack.do(p, C.AddBoundaryCommand(_ring()))
        stack.do(p, C.SnapshotCommand("move", _raise_5m))
        assert _y(p) == 5.0
        stack.undo(p)
        assert _y(p) == 0.0
        stack.undo(p)
        assert p.boundaries == []
        stack.redo(p)
        assert _y(p) == 0.0         # by id it came back at y = 5
        stack.redo(p)
        assert _y(p) == 5.0

    def test_add_then_a_script_that_fails_undone(self):
        p, stack = Project(), C.CommandStack()
        b = _ring()
        stack.do(p, C.AddBoundaryCommand(b))

        def bad(project):
            project.boundaries[0].material_id = "zz"
            raise ValueError("boom")

        with pytest.raises(ValueError):
            stack.do(p, C.SnapshotCommand("bad", bad))
        assert p.boundaries[0] is b and b.material_id is None
        stack.undo(p)
        assert p.boundaries == []

    def test_a_script_adds_it_is_deleted_undone_and_redone(self):
        p, stack = Project(), C.CommandStack()
        stack.do(p, C.SnapshotCommand(
            "script", lambda q: q.add_boundary(_ring())))
        b = p.boundaries[0]
        stack.do(p, C.RemoveBoundaryCommand(b))
        stack.undo(p)
        stack.undo(p)
        assert p.boundaries == []
        stack.redo(p)
        assert len(p.boundaries) == 1 and p.boundaries[0] is b
        cmd = stack.redo(p)
        assert p.boundaries == [] and cmd.missing is False


class TestEveryTypedCommandThenASnapshot:
    """Undone twice, the project is the one before the command."""

    @staticmethod
    def _model() -> Project:
        p = Project("typed")
        p.materials.extend([_material("A"), _material("B")])
        p.add_boundary(_ring())
        assert p.assign_material_at(5.0, 2.0, p.materials[0].id)
        return p

    @staticmethod
    def _commands(p: Project) -> dict:
        from ogr_core.loads import DistributedLoad, LineLoad
        from ogr_core.support import SupportInstance
        b = p.materials[1].id
        return {
            "boundary": C.AddBoundaryCommand(_ring(20.0)),
            "delete": C.RemoveBoundaryCommand(p.boundaries[0]),
            "support": C.AddSupportCommand(SupportInstance(
                type_id="end_anchored", head=Vertex(0, 3), tail=Vertex(5, 2))),
            "distributed load": C.AddDistributedLoadCommand(DistributedLoad(
                Vertex(1, 5), Vertex(4, 5), magnitude_1=10.0)),
            "line load": C.AddLineLoadCommand(LineLoad(
                Vertex(2, 5), magnitude=10.0)),
            "material": C.AddMaterialCommand(_material("C")),
            "replace": C.ReplaceBoundaryCommand(0, _ring(1.0)),
            "paint": C.PaintRegionCommand(5.0, 2.0, b),
            "paint elsewhere": C.PaintRegionCommand(6.0, 3.0, b),
            "assign": C.AssignMaterialCommand(0, b),
            "macro": C.MacroCommand(children=[
                C.AddBoundaryCommand(_ring(30.0)),
                C.AddMaterialCommand(_material("D"))]),
        }

    @staticmethod
    def _edit(project) -> None:
        """An edit that writes into an element of every list there is."""
        _slices_77(project)
        for b in project.boundaries:
            b.name += " edited"
        for m in project.materials:
            m.unit_weight += 1.0
        for x in (project.supports + project.distributed_loads
                  + project.line_loads):
            x.name += " edited"
        for a in project.region_assignments:
            a["x"] += 0.5

    _LISTS = ("boundaries", "materials", "supports", "distributed_loads",
              "line_loads", "region_assignments")

    def test_undone_twice_and_redone_twice(self):
        for name in self._commands(self._model()):
            p, stack = self._model(), C.CommandStack()
            cmd = self._commands(p)[name]
            start = _saved(p)
            stack.do(p, cmd)
            one = _saved(p)
            held = {a: list(getattr(p, a)) for a in self._LISTS}
            stack.do(p, C.SnapshotCommand("edit", self._edit))
            two = _saved(p)
            assert len({start, one, two}) == 3, name
            stack.undo(p)
            assert _saved(p) == one, name
            for a in self._LISTS:       # the same objects, not equal ones
                now = getattr(p, a)
                assert len(now) == len(held[a]), (name, a)
                assert all(x is y for x, y in zip(now, held[a])), (name, a)
            stack.undo(p)
            assert _saved(p) == start and not cmd.missing, name
            stack.redo(p)
            assert _saved(p) == one, name
            stack.redo(p)
            assert _saved(p) == two, name


class TestTheObjectsStay:
    def test_the_boundary_and_the_settings_are_the_ones_before(self):
        p, stack = Project(), C.CommandStack()
        b, settings, seismic = _ring(), p.settings, p.seismic
        stack.do(p, C.AddBoundaryCommand(b))

        def edit(project):
            _slices_77(project)
            _raise_5m(project)

        stack.do(p, C.SnapshotCommand("edit", edit))
        for step in (stack.undo, stack.redo, stack.undo):
            step(p)
            assert p.boundaries[0] is b
            assert p.settings is settings and p.seismic is seismic

    def test_an_edit_that_puts_another_object_gives_the_first_back(self):
        from ogr_core.project.settings import ProjectSettings
        p = Project()
        old, new = p.settings, ProjectSettings()
        new.methods.num_slices = 77
        cmd = C.SnapshotCommand("s", lambda q: setattr(q, "settings", new))
        cmd.execute(p)
        cmd.undo(p)
        assert p.settings is old and old.methods.num_slices != 77
        cmd.execute(p)
        assert p.settings is new and new.methods.num_slices == 77

    def test_equal_objects_in_place_of_the_model_s_are_undone_too(self):
        """A script that rebuilds the boundaries without changing them: by
        content alone the step changed only the setting, the rebuilt ones
        stayed and the command before it did not find its own."""
        p, stack = Project(), C.CommandStack()
        b = _ring()
        stack.do(p, C.AddBoundaryCommand(b))

        def rebuild(project):
            project.boundaries = [Boundary.from_dict(x.to_dict())
                                  for x in project.boundaries]
            _slices_77(project)

        cmd = C.SnapshotCommand("rebuild", rebuild)
        stack.do(p, cmd)
        assert p.boundaries[0] is not b
        stack.undo(p)
        assert p.boundaries[0] is b and cmd.kept == []
        stack.undo(p)
        assert p.boundaries == []

    def test_what_is_stored_is_not_what_the_model_holds(self):
        """Undo, edit in place, redo, undo: the capture is not the live
        object, so the edit does not reach it."""
        p = Project()
        p.add_boundary(_ring())
        cmd = C.SnapshotCommand("move", _raise_5m)
        cmd.execute(p)
        cmd.undo(p)
        p.boundaries[0].polyline.vertices.clear()
        C.restore_state(p, cmd._after)
        assert _y(p) == 5.0
        cmd.undo(p)
        assert _y(p) == 0.0 and len(p.boundaries[0].polyline.vertices) == 4

    def test_a_type_that_cannot_be_written_is_restored_as_a_copy(self):
        @dataclass(frozen=True)
        class Frozen:
            n: int

        @dataclass(slots=True)
        class Slotted:
            n: int

        class Text(str):
            pass

        p = Project()
        old = [Frozen(1), Slotted(1), Text("one"), 1, None, (1, 2)]
        p.seismic_records = list(old)
        attrs = ("seismic_records",)

        def edit(project):
            project.seismic_records = [Frozen(2)]

        cmd = C.SnapshotCommand("s", edit, attrs=attrs)
        cmd.execute(p)
        cmd.undo(p)
        assert p.seismic_records == old
        assert p.seismic_records[0] is not old[0]
        assert p.seismic_records[1] is not old[1]
        cmd.execute(p)
        assert p.seismic_records == [Frozen(2)]

    def test_a_state_without_the_objects_is_restored_as_copies(self):
        p = Project()
        b = _ring()
        p.add_boundary(b)
        C.restore_state(p, dict(C.capture_state(p, ("boundaries",))))
        assert p.boundaries[0] is not b
        assert p.boundaries[0].to_dict() == b.to_dict()


class TestOnlyWhatTheStepChanged:
    def test_an_attribute_that_was_not_its_own_is_not_kept(self):
        p = Project("before")
        p.materials.append(_material())
        cmd = C.SnapshotCommand("rename", lambda q: setattr(q, "name", "x"))
        cmd.execute(p)
        p.materials[0].unit_weight = 25.0       # another hand
        cmd.undo(p)
        assert p.name == "before" and p.materials[0].unit_weight == 25.0
        assert cmd.kept == []

    def test_what_another_hand_changed_since_is_kept_and_named(self):
        """D203, as before."""
        p = Project("before")
        p.materials.append(_material())

        def edit(project):
            project.name = "after"
            project.materials[0].unit_weight = 20.0

        cmd = C.SnapshotCommand("edit", edit)
        cmd.execute(p)
        p.materials[0].unit_weight = 25.0
        cmd.undo(p)
        assert p.name == "before" and p.materials[0].unit_weight == 25.0
        assert cmd.kept == ["materials"]

    def test_a_failed_step_leaves_the_rest_alone(self):
        p = Project("before")
        p.add_boundary(_ring())
        vertices = p.boundaries[0].polyline.vertices
        methods = p.settings.methods

        def bad(project):
            project.name = "after"
            project.materials = None        # not even readable back
            raise ValueError("boom")

        with pytest.raises(ValueError):
            C.SnapshotCommand("bad", bad).execute(p)
        assert p.name == "before" and p.materials == []
        # not even refilled: what is inside them is the same too
        assert p.boundaries[0].polyline.vertices is vertices
        assert p.settings.methods is methods


class TestTwoBoundariesWithOneId:
    def test_the_right_one_goes(self):
        """D445, as before, with a snapshot in between."""
        p, stack = Project(), C.CommandStack()
        first, second = _ring(), _ring(20.0)
        second.id = first.id
        for b in (first, second):
            stack.do(p, C.AddBoundaryCommand(b))
        stack.do(p, C.SnapshotCommand("setting", _slices_77))
        stack.undo(p)
        stack.undo(p)
        assert len(p.boundaries) == 1 and p.boundaries[0] is first
        stack.redo(p)
        stack.do(p, C.RemoveBoundaryCommand(second))
        assert len(p.boundaries) == 1 and p.boundaries[0] is first


class TestMissing:
    def test_no_command_misses_until_it_does(self):
        assert C.Command.missing is False
        assert C.SnapshotCommand("s", _slices_77).missing is False

    def test_adding_undone_with_its_boundary_gone(self):
        p, stack = Project(), C.CommandStack()
        b = _ring()
        stack.do(p, C.AddBoundaryCommand(b))
        p.boundaries.clear()
        cmd = stack.undo(p)
        assert cmd.missing is True
        stack.redo(p)
        assert cmd.missing is False and p.boundaries[0] is b
        stack.undo(p)
        assert cmd.missing is False and p.boundaries == []

    def test_a_boundary_with_its_id_is_not_its_boundary(self):
        p, stack = Project(), C.CommandStack()
        b = _ring()
        stack.do(p, C.AddBoundaryCommand(b))
        p.boundaries[0] = Boundary.from_dict(b.to_dict())
        assert stack.undo(p).missing is True
        assert len(p.boundaries) == 1

    def test_deleting_one_that_is_not_there(self):
        p = Project()
        cmd = C.RemoveBoundaryCommand(_ring())
        cmd.execute(p)
        assert cmd.missing is True
        p.add_boundary(cmd.boundary)
        cmd.execute(p)
        assert cmd.missing is False and p.boundaries == []

    def test_a_macro_answers_for_its_children(self):
        p, stack = Project(), C.CommandStack()
        b = _ring()
        p.add_boundary(b)
        macro = C.MacroCommand(children=[
            C.SnapshotCommand("links", lambda q: None, attrs=("materials",)),
            C.RemoveBoundaryCommand(b)])
        stack.do(p, macro)
        assert macro.missing is False
        stack.undo(p)
        assert macro.missing is False and p.boundaries[0] is b
        p.boundaries.clear()
        assert stack.redo(p) is macro and macro.missing is True


class TestThePondingCache:
    def test_undoing_a_moved_mesh_is_read_again(self):
        """The cache is keyed by the mesh OBJECT, its number of nodes and the
        conditions. The undo gives the same mesh back, so a script that moved
        its nodes left the water of the moved mesh."""
        from ogr_core.fem.mesh import Element, Mesh, Node
        from ogr_core.fem.seepage_data import (BCType,
                                               SeepageBoundaryConditions)
        from ogr_core.hydraulic.ponded_water import _fea_ponding_runs
        p = Project()
        p.fem_mesh = Mesh(
            nodes=[Node(0, 0.0, 0.0), Node(1, 4.0, 0.0), Node(2, 0.0, 4.0)],
            elements=[Element(0, (0, 1, 2))])
        p.seepage_bcs = SeepageBoundaryConditions()
        for i in (0, 1):
            p.seepage_bcs.add_node(i, BCType.TOTAL_HEAD, 3.0)
        mesh = p.fem_mesh

        def shift(project):
            m = project.fem_mesh
            m.nodes = [Node(n.id, n.x + 100.0, n.y) for n in m.nodes]

        cmd = C.SnapshotCommand("shift", shift,
                                attrs=C.LIGHT_ATTRS + C.HEAVY_ATTRS)
        cmd.execute(p)
        assert _fea_ponding_runs(p) == [[(100.0, 3.0), (104.0, 3.0)]]
        cmd.undo(p)
        assert p.fem_mesh is mesh
        assert _fea_ponding_runs(p) == [[(0.0, 3.0), (4.0, 3.0)]]
