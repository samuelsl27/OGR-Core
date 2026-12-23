# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
Command pattern for Undo/Redo.

Every mutation of a :class:`Project` done from the GUI should go through
a :class:`Command`. The :class:`CommandStack` holds the history and
provides ``undo()`` / ``redo()``.

Benefits:
    - unlimited-depth undo/redo
    - macro commands (grouping several primitive commands)
    - easy debugging: commands have human-readable ``description``
    - the CLI bypasses the stack (it does not need undo)

Author: Samuel Sáez López (UPCT)
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable, Optional

from ogr_core.geometry import Boundary
from ogr_core.loads import DistributedLoad, LineLoad
from ogr_core.materials import Material
from ogr_core.project import Project
from ogr_core.support import SupportInstance


# ----------------------------------------------------------------------
class Command(ABC):
    """A reversible mutation of a Project."""

    description: str = ""

    #: v0.2.34 (D510 of OGR Slip2D) -- True when the last undo or redo of
    #: this command did not find what it had to take away, so nothing was
    #: taken. A program reads it to say so instead of "Undone". Set by
    #: :meth:`AddBoundaryCommand.undo` and
    #: :meth:`RemoveBoundaryCommand.execute`; a macro answers for its children.
    missing: bool = False

    @abstractmethod
    def execute(self, project: Project) -> None: ...

    @abstractmethod
    def undo(self, project: Project) -> None: ...


# ----------------------------------------------------------------------
def add_boundary_step_name(btype) -> str:
    """The undo step of adding a boundary of ``btype``: "Add Weak Layer",
    "Add Tension Crack"… The English name is what an agent reads in
    ``project_history``; the window translates it.

    v0.1.414 (D349) — the one rule for it. The canvas called every added
    boundary "Add Boundary", whatever it was, while ``boundary_add`` and
    Convert Tool to Boundary each wrote ``f"Add {display_name}"``: the same
    object had two names depending on who drew it.
    """
    return f"Add {btype.display_name}"


def step_description(cmd) -> str:
    """The name of the step ``cmd``, as the Edit menu, the status bar and the
    agent's ``project_history`` read it.

    v0.1.434 (D412) -- the one rule for it, with the step's code when it has
    one: a name built from values (``ogr_core.project.step_names``) is a
    :class:`~ogr_core.messages.Coded`, which ``str()`` would turn back into a
    plain string. The three places that read a name each did ``str(d)``.
    """
    d = cmd.description
    d = d() if callable(d) else d
    return d if isinstance(d, str) else str(d)


@dataclass
class AddBoundaryCommand(Command):
    boundary: Boundary
    #: None names the step by the boundary's type (D349)
    description: Optional[str] = None

    def __post_init__(self) -> None:
        if self.description is None:
            self.description = add_boundary_step_name(self.boundary.btype)

    def execute(self, project: Project) -> None:
        self.missing = False
        project.add_boundary(self.boundary)

    def undo(self, project: Project) -> None:
        # OGR Core 0.2.14 (D445) -- this boundary, by identity: by its id
        # it took away every boundary sharing it
        self.missing = not any(b is self.boundary for b in project.boundaries)
        project.remove_boundary(self.boundary)


@dataclass
class RemoveBoundaryCommand(Command):
    boundary: Boundary
    description: str = "Remove Boundary"
    _index: Optional[int] = field(default=None, repr=False, compare=False)

    def execute(self, project: Project) -> None:
        # OGR Core 0.2.14 (D445 of OGR Slip2D) -- the index OF THE OBJECT,
        # and the object removed: by its id, in a file holding two
        # boundaries with the same id, Delete took both away (and found the
        # index of the first), and Undo gave back one, in the place of the
        # other
        self._index = next((i for i, b in enumerate(project.boundaries)
                            if b is self.boundary), None)
        if self._index is None:
            # not this object (a model restored from a copy): the first
            # boundary with its id, ONE, as before
            self._index = next((i for i, b in enumerate(project.boundaries)
                                if b.id == self.boundary.id), None)
            self.missing = self._index is None
            if self._index is not None:
                project.remove_boundary(project.boundaries[self._index])
            return
        self.missing = False
        project.remove_boundary(self.boundary)

    def undo(self, project: Project) -> None:
        # v0.1.203 — back IN ITS PLACE (anomaly A2, reported in v0.1.194).
        # ``add_boundary`` appends, so an undone deletion moved the
        # boundary to the end of the list; the order is not cosmetic (a
        # later edit by index lands elsewhere), and it blocked sharing this
        # stack with an agent's snapshots, which restore the list as it
        # was.
        self.missing = False
        project.add_boundary(self.boundary)
        last = len(project.boundaries) - 1
        if self._index is not None and self._index < last:
            project.boundaries.insert(self._index,
                                      project.boundaries.pop())
            project._notify("boundary_modified")


@dataclass
class AddMaterialCommand(Command):
    material: Material
    description: str = "Add Material"

    def execute(self, project: Project) -> None:
        project.add_material(self.material)

    def undo(self, project: Project) -> None:
        project.materials = [m for m in project.materials if m.id != self.material.id]
        project._notify("material_removed")


@dataclass
class AddSupportCommand(Command):
    support: SupportInstance
    description: str = "Add Support"

    def execute(self, project: Project) -> None:
        project.add_support(self.support)

    def undo(self, project: Project) -> None:
        project.supports = [s for s in project.supports if s.id != self.support.id]
        project._notify("support_removed")


@dataclass
class AddDistributedLoadCommand(Command):
    load: DistributedLoad
    description: str = "Add Distributed Load"

    def execute(self, project: Project) -> None:
        project.add_distributed_load(self.load)

    def undo(self, project: Project) -> None:
        project.distributed_loads = [
            l for l in project.distributed_loads if l.id != self.load.id
        ]
        project._notify("load_removed")


@dataclass
class AddLineLoadCommand(Command):
    load: LineLoad
    description: str = "Add Line Load"

    def execute(self, project: Project) -> None:
        project.add_line_load(self.load)

    def undo(self, project: Project) -> None:
        project.line_loads = [l for l in project.line_loads if l.id != self.load.id]
        project._notify("load_removed")


# ----------------------------------------------------------------------
@dataclass
class ReplaceBoundaryCommand(Command):
    """Replace an existing boundary by index with a new boundary.

    Used for all transformations (translate, rotate, scale, offset,
    convert, vertex edits) — they take the current boundary, compute a
    new one, and swap them.
    """

    index: int
    new_boundary: Boundary
    _prev: Optional[Boundary] = None
    description: str = "Edit Boundary"

    def execute(self, project: Project) -> None:
        if 0 <= self.index < len(project.boundaries):
            self._prev = project.boundaries[self.index]
            project.boundaries[self.index] = self.new_boundary
            project._notify("boundary_replaced")

    def undo(self, project: Project) -> None:
        if self._prev is not None and 0 <= self.index < len(project.boundaries):
            project.boundaries[self.index] = self._prev
            project._notify("boundary_replaced")


@dataclass
class PaintRegionCommand(Command):
    """v0.1.6 — Record a user click painting a material onto a region.

    Stores the click (x, y) and material_id in project.region_assignments.
    Undo removes exactly this assignment entry (by position match);
    if a previous assignment at the same point was overwritten, the
    previous one is restored.
    """
    x: float
    y: float
    material_id: str
    # Filled during execute: (previous_material_id, new_entry_index)
    _prev_state: object = None

    @property
    def description(self) -> str:
        """v0.1.434 (D412) -- a property with its code: it was a METHOD since
        v0.1.6, reported in v0.1.194 and read by calling it; its f-string
        reached the Spanish window as «Paint material at (12.34, 5.67)»."""
        from .step_names import PAINT_MATERIAL, step_name
        return step_name(PAINT_MATERIAL, x=self.x, y=self.y)

    def execute(self, project) -> None:
        # If there is already an entry at this exact point, store its
        # previous material_id so undo can restore it.
        self._prev_state = None
        for i, a in enumerate(project.region_assignments):
            if abs(a["x"] - self.x) < 1e-6 and abs(a["y"] - self.y) < 1e-6:
                self._prev_state = ("replace", i, a["material_id"])
                a["material_id"] = self.material_id
                project._notify("assignments_changed")
                return
        # Check it lands inside some region; if not, no-op
        ok = project.assign_material_at(self.x, self.y, self.material_id)
        if ok:
            self._prev_state = ("append", None, None)

    def undo(self, project) -> None:
        if self._prev_state is None:
            return
        kind = self._prev_state[0]
        if kind == "replace":
            _, idx, prev_mid = self._prev_state
            if 0 <= idx < len(project.region_assignments):
                project.region_assignments[idx]["material_id"] = prev_mid
        elif kind == "append":
            # Remove our added entry (the last one matching this click)
            for i in range(len(project.region_assignments) - 1, -1, -1):
                a = project.region_assignments[i]
                if (abs(a["x"] - self.x) < 1e-6
                        and abs(a["y"] - self.y) < 1e-6
                        and a["material_id"] == self.material_id):
                    del project.region_assignments[i]
                    break
        project._notify("assignments_changed")


@dataclass
class AssignMaterialCommand(Command):
    """Assign a material to an existing material boundary."""

    index: int
    material_id: Optional[str]
    _prev_material_id: Optional[str] = None
    description: str = "Assign Material"

    def execute(self, project: Project) -> None:
        if 0 <= self.index < len(project.boundaries):
            b = project.boundaries[self.index]
            self._prev_material_id = b.material_id
            b.material_id = self.material_id
            project._notify("boundary_material_changed")

    def undo(self, project: Project) -> None:
        if 0 <= self.index < len(project.boundaries):
            project.boundaries[self.index].material_id = self._prev_material_id
            project._notify("boundary_material_changed")


@dataclass
class MacroCommand(Command):
    """Group of commands treated as a single undo unit."""

    children: list[Command] = field(default_factory=list)
    description: str = "Macro"

    @property
    def missing(self) -> bool:
        """Whether a child did not find what it had to take away (v0.2.34,
        D510). The stack hands back the macro, not its children: OGR Slip2D
        deletes a boundary with a macro of its links and the boundary."""
        return any(c.missing for c in self.children)

    def execute(self, project: Project) -> None:
        for c in self.children:
            c.execute(project)

    def undo(self, project: Project) -> None:
        for c in reversed(self.children):
            c.undo(project)


# ----------------------------------------------------------------------
#: The project attributes a :class:`SnapshotCommand` captures by default.
#: They are the MODEL — what the user edits and what an analysis reads —
#: and every one of them is small next to the three below.
LIGHT_ATTRS: tuple[str, ...] = (
    "name", "settings", "boundaries", "materials", "supports",
    "support_types", "distributed_loads", "line_loads", "seismic",
    "seismic_records", "region_assignments", "tension_crack_properties",
    "water_pressure_grid", "seepage_bcs", "random_variables", "annotations",
    "focus_objects", "user_surfaces",
    # v0.1.427 (D357) — the hand-drawn non-circular surfaces
    "user_polylines",
)

#: Computed or generated state that can weigh megabytes. A snapshot only
#: carries them when the operation says it touches them. v0.1.307 (D295):
#: and the transient's initial state, so undoing a computation or a new mesh
#: gives it back with the stages.
HEAVY_ATTRS: tuple[str, ...] = ("fem_mesh", "seepage_result",
                                "transient_results",
                                "transient_initial_result")


class CapturedState(dict):
    """``{attribute: deep copy}``, and in ``refs`` the objects the copies
    were made of: the elements of a list, or the value itself when the
    attribute is not a list.

    v0.2.34 (D510 of OGR Slip2D). With the copies alone a restored model had
    other objects, and a command holding its own (``AddBoundaryCommand``,
    which looks for its boundary by identity, D445) no longer found it.
    """

    def __init__(self, values=(), refs: Optional[dict] = None) -> None:
        super().__init__(values)
        self.refs: dict = dict(refs or {})

    def only(self, attrs) -> "CapturedState":
        """The part of the state that ``attrs`` names."""
        return CapturedState({a: self[a] for a in attrs},
                             {a: self.refs[a] for a in attrs})


def _refs_of(value):
    """The objects of an attribute: the elements of a list, in a list that
    later edits do not move, or the value itself."""
    return list(value) if isinstance(value, list) else value


def _same_objects(a, b) -> bool:
    """Whether two :func:`_refs_of` results are the same objects."""
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(x is y for x, y in zip(a, b))
    return a is b


#: ``Py_TPFLAGS_HEAPTYPE``: set on a class written in Python.
_PYTHON_CLASS = 1 << 9


def _refillable(obj) -> bool:
    """Whether everything ``obj`` holds is in its ``__dict__`` and may be
    written: not a frozen dataclass, nor a class with slots, nor one derived
    from a built-in or compiled type (a ``str``, an array), whose content is
    elsewhere."""
    if getattr(getattr(obj, "__dataclass_params__", None), "frozen", False):
        return False
    return hasattr(obj, "__dict__") and all(
        k.__flags__ & _PYTHON_CLASS and not k.__dict__.get("__slots__")
        for k in type(obj).__mro__ if k is not object)


def _refill(obj, value):
    """``obj`` itself with the content of ``value``, a copy nobody else
    holds; ``value`` when ``obj`` cannot take it (:func:`_refillable`)."""
    if obj is value or type(obj) is not type(value):
        return value
    if type(obj) is dict:
        obj.clear()
        obj.update(value)
        return obj
    if _refillable(obj):
        content = dict(vars(value))
        vars(obj).clear()
        vars(obj).update(content)
        return obj
    return value


def capture_state(project: Project, attrs=LIGHT_ATTRS) -> CapturedState:
    """Deep copies of ``attrs``, detached from the live project, with the
    objects they were made of beside them (:class:`CapturedState`)."""
    import copy

    return CapturedState(
        {a: copy.deepcopy(getattr(project, a)) for a in attrs},
        {a: _refs_of(getattr(project, a)) for a in attrs})


def restore_state(project: Project, state: dict) -> None:
    """Write a :func:`capture_state` result back onto the SAME project.

    Onto the same object, never a replacement: the interface, the canvas
    and an agent's handle all hold a reference to it. The same goes, since
    v0.2.34 (D510), for what the project holds: each element of a list, and
    each value that is not a list, is the object that was captured, with the
    captured content put back in it. One that cannot be written
    (:func:`_refillable`), or a ``state`` without ``refs``, is restored as a
    copy. The content is copied each time, so the stored state can be
    restored again (undo, redo, undo) without aliasing what the model now
    holds. Region and bounding-box caches are dropped, because they are
    keyed by content and a restored list is a different list; and the ponding
    cache, because it is keyed by the mesh OBJECT, which now survives the
    undo of an edit that moved its nodes in place.
    """
    import copy

    refs = getattr(state, "refs", {})
    for a, stored in state.items():
        value = copy.deepcopy(stored)
        if a in refs:
            held = refs[a]
            if isinstance(value, list) and isinstance(held, list):
                value = [_refill(o, v) for o, v in zip(held, value)]
            else:
                value = _refill(held, value)
        setattr(project, a, value)
    project.invalidate_regions_cache()
    project._fea_ponding_cache = None
    project._notify("model_restored")


class SnapshotCommand(Command):
    """Undo for any edit, by capturing the state it can touch.

    v0.1.194 (spec 008). The typed commands above cover boundaries and
    painting; loads, supports, materials, settings and everything a script
    can do had no undo at all. This one runs ``mutate(project)`` and keeps
    the listed attributes as they were before and after.

    It is ATOMIC: if ``mutate`` raises, the state is put back before the
    exception propagates, so ``CommandStack.do`` — which only records a
    command whose ``execute`` returned — leaves no trace of a failed edit.

    ``description`` is a string, set on the instance. v0.1.434 (D412) -- a
    :class:`~ogr_core.messages.Coded` (a step name built from values) is kept
    as it is, code and all; anything else is made a string.
    """

    def __init__(self, description: str, mutate: Callable[[Project], object],
                 attrs: tuple[str, ...] = LIGHT_ATTRS) -> None:
        self.description = (description if isinstance(description, str)
                            else str(description))
        self.attrs = tuple(attrs)
        self._mutate = mutate
        self._before: Optional[CapturedState] = None
        self._after: Optional[CapturedState] = None
        self._diff: Optional[tuple] = None
        #: What ``mutate`` returned the first time it ran.
        self.result = None
        #: Attributes the last undo or redo left alone because something
        #: else had changed them (v0.1.203, :meth:`_restore_where`).
        self.kept: list = []

    def execute(self, project: Project) -> None:
        if self._after is None:
            self._before = capture_state(project, self.attrs)
            try:
                self.result = self._mutate(project)
            except BaseException:
                restore_state(project, self._before.only(
                    self._touched_now(project)))
                raise
            self._after = capture_state(project, self.attrs)
            self._mutate = None
        else:
            self.kept = self._restore_where(project, self._before,
                                            self._after)

    def undo(self, project: Project) -> None:
        if self._before is not None:
            self.kept = self._restore_where(project, self._after,
                                            self._before)

    def captured(self, attr: str) -> list:
        """The values of ``attr`` this step captured, before and after (an
        empty list when it captured none). v0.1.434 (D412) -- the window
        names a step's random variable from here when the project no longer
        has it (the owner's decision: never the key with its UUID)."""
        return [snap[attr] for snap in (self._before, self._after)
                if snap and attr in snap]

    def _changes(self) -> tuple[list, list]:
        """``(content, objects)``: the attributes whose content the edit
        changed, and those it only gave other objects with the same content.

        v0.2.34 (D510). An undo restores both: with the second left out, a
        script that swaps the boundaries for equal ones would leave the
        command before it without its own. Worked out once; neither capture
        changes after the edit.
        """
        if self._before is None or self._after is None:
            return [], []
        if self._diff is None:
            before, after = self._before, self._after
            content = [a for a in self.attrs
                       if _state_key({a: before[a]})
                       != _state_key({a: after[a]})]
            objects = [a for a in self.attrs if a not in content
                       and not _same_objects(before.refs[a], after.refs[a])]
            self._diff = (content, objects)
        return self._diff

    def _touched_now(self, project: Project) -> list:
        """The attributes a failed edit left different from ``_before``. One
        that cannot even be read back counts as different: the edit may have
        left anything there, and its own error is the one to raise."""
        out = []
        for a in self.attrs:
            try:
                same = (_same_objects(_refs_of(getattr(project, a)),
                                      self._before.refs[a])
                        and _state_key({a: getattr(project, a)})
                        == _state_key({a: self._before[a]}))
            except Exception:  # noqa: BLE001
                same = False
            if not same:
                out.append(a)
        return out

    def _restore_where(self, project: Project, expect: CapturedState,
                       target: CapturedState) -> list:
        """Restore ``target`` for the attributes this step changed that are
        still as ``expect`` left them; return the ones something else changed
        since.

        v0.1.203 (spec 008, F4). With the window's stack shared with an
        agent, a snapshot is undone after edits that went through no
        command at all — 27 sites of the interface edit the model without
        one (materials, loads, settings...). Restoring every captured
        attribute would silently revert those. An attribute that still
        holds what this command left is put back; one that another hand
        changed since is kept, and named in ``kept``. With nothing in
        between (the usual case) it is exactly the old undo.

        v0.2.34 (D510) -- an attribute this step did not change is left
        alone: it is not restored, and not in ``kept`` either.
        """
        content, objects = self._changes()
        restore, kept = [], []
        for a in self.attrs:
            if a not in content and a not in objects:
                continue
            now = _state_key({a: getattr(project, a)})
            if now == _state_key({a: expect[a]}):
                restore.append(a)
            elif a in content:
                kept.append(a)
        restore_state(project, target.only(restore))
        return kept

    def rollback(self, project: Project) -> None:
        """Put back what the edit changed, and only that, for an edit that
        is NOT going to be a step: a dialog that wrote into the model while
        open and was then cancelled (v0.1.301, D306).

        Unlike :meth:`undo`, it does not ask whether something else changed
        them since, and an edit that changed nothing notifies nothing.
        """
        content, objects = self._changes()
        if content or objects:
            restore_state(project, self._before.only(content + objects))

    @property
    def changed(self) -> bool:
        """Whether the edit changed anything it captured.

        Compared through the serialised form where one exists, because
        deep copies of the same model are equal in content and never equal
        as objects.
        """
        return bool(self._changes()[0])


def _state_key(state: dict):
    """A comparable rendering of a captured state."""
    import json

    def enc(v):
        if hasattr(v, "to_dict"):
            return v.to_dict()
        if hasattr(v, "to_list"):
            return v.to_list()
        if isinstance(v, (list, tuple)):
            return [enc(x) for x in v]
        if hasattr(v, "__dataclass_fields__"):
            from dataclasses import asdict
            return asdict(v)
        return v

    return json.dumps({k: enc(v) for k, v in state.items()},
                      sort_keys=True, default=str)


# ----------------------------------------------------------------------
class CommandStack:
    """LIFO stacks for undo/redo with optional depth limit."""

    def __init__(self, max_depth: int = 200) -> None:
        self.max_depth = max_depth
        self._undo: list[Command] = []
        self._redo: list[Command] = []
        self._listeners: list[Callable[[], None]] = []

    # ------------------------------------------------------------------
    def do(self, project: Project, command: Command) -> None:
        command.execute(project)
        self.record(command)

    def record(self, command: Command) -> None:
        """Push a command that has ALREADY been executed.

        v0.1.194 — for a caller that has to see what the command did
        before deciding it is worth an undo step: a script that changed
        nothing should not leave an empty entry to undo.
        """
        self._undo.append(command)
        if len(self._undo) > self.max_depth:
            self._undo.pop(0)
        self._redo.clear()
        self._emit()

    def undo(self, project: Project) -> Optional[Command]:
        if not self._undo:
            return None
        c = self._undo.pop()
        c.undo(project)
        self._redo.append(c)
        self._emit()
        return c

    def redo(self, project: Project) -> Optional[Command]:
        if not self._redo:
            return None
        c = self._redo.pop()
        c.execute(project)
        self._undo.append(c)
        self._emit()
        return c

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()
        self._emit()

    # ------------------------------------------------------------------
    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def next_undo_description(self) -> str:
        return step_description(self._undo[-1]) if self._undo else ""

    @property
    def next_redo_description(self) -> str:
        return step_description(self._redo[-1]) if self._redo else ""

    def peek_undo(self) -> Optional[Command]:
        """The step an undo would undo, or None (v0.1.434, D412: the window
        names it against what the step captured)."""
        return self._undo[-1] if self._undo else None

    def peek_redo(self) -> Optional[Command]:
        """The step a redo would redo, or None."""
        return self._redo[-1] if self._redo else None

    def holds(self, command) -> str:
        """Where ``command`` is: ``"undo"`` among the steps an undo would
        undo (done), ``"redo"`` among those a redo would redo (undone), ``""``
        in neither (gone past the depth, or undone and then discarded by a
        new step). By identity (v0.1.437, D414: the window keeps the notes of
        an import while its step is done)."""
        if any(c is command for c in self._undo):
            return "undo"
        if any(c is command for c in self._redo):
            return "redo"
        return ""

    def history(self) -> tuple[list[str], list[str]]:
        """``(undo, redo)`` descriptions, most recent LAST in each list.

        v0.1.194. v0.1.434 (D412) -- through :func:`step_description`, so a
        name keeps its code (the agent reads the same English).
        """
        return ([step_description(c) for c in self._undo],
                [step_description(c) for c in self._redo])

    # ------------------------------------------------------------------
    def on_changed(self, cb: Callable[[], None]) -> None:
        self._listeners.append(cb)

    def _emit(self) -> None:
        for cb in self._listeners:
            try:
                cb()
            except Exception:  # noqa: BLE001
                pass
