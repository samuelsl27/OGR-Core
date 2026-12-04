# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
Fields of a dataclass that hold a member of an enumeration, always
(OGR Core 0.2.18, D183 of OGR Slip2D).

The enumerations of the model are plain ``Enum``, not ``str``, so
``"horizontal" == LoadOrientation.HORIZONTAL`` is False. A model built in
code with the VALUE of a member instead of the member kept the string, and
every comparison in the engine missed it without a word:
``LineLoad(orientation="horizontal")`` pointed down, (0, -1), and with the
member to the right, (1, 0). ``to_dict`` failed afterwards, at save time.
The ``.ogr`` loader always converted, so the same model read from disk was
right. OGR Slip2D measured each class in its census
(``docs/audits/enum_coercion_census_v1192.md``).

:func:`enum_fields` is the rule ``Material.__setattr__`` has applied to
``pore_pressure`` since OGR Slip2D 0.1.192 (D154), for the fields it names:
a member comes back as itself, a valid value becomes its member, and
anything else raises ``ValueError`` on the line that wrote it. The
conversion is the loader's own, :func:`ogr_core.file_messages.read_enum`, so
what a field holds after ``Cls(field="value")`` is what ``Cls.from_dict``
gives for the same value. It lives in ``__setattr__`` and not in
``__post_init__`` because a dataclass ``__init__`` assigns through
``setattr``: construction AND every later assignment are covered.
``copy`` and ``pickle`` restore ``__dict__`` without passing through it,
which is fine: what they restore was converted when it was written.

A field declared with :func:`or_none` also keeps ``None``, where ``None``
means something (a support's "whatever its type declares").

Author: Samuel Sáez López (UPCT)
"""
from __future__ import annotations

from .file_messages import read_enum


class _OrNone:
    """An enumeration whose field may also hold ``None``."""

    __slots__ = ("enum",)

    def __init__(self, enum):
        self.enum = enum


def or_none(enum) -> _OrNone:
    """``enum``, for a field where ``None`` is also a value."""
    return _OrNone(enum)


def enum_fields(**fields):
    """Class decorator: each named field holds a member of its enumeration.

    ``fields`` maps a field name to its ``Enum`` class, or to
    :func:`or_none` of it. Put it ABOVE ``@dataclass``: it checks that the
    fields exist, so a misspelt name fails at import and not in silence.
    """
    table = {}
    for name, spec in fields.items():
        if isinstance(spec, _OrNone):
            table[name] = (spec.enum, True)
        else:
            table[name] = (spec, False)

    def decorate(cls):
        known = getattr(cls, "__dataclass_fields__", None)
        if known is None:
            raise TypeError(f"enum_fields: {cls.__name__} is not a "
                            "dataclass (put the decorator above @dataclass)")
        if cls.__dataclass_params__.frozen:
            raise TypeError(f"enum_fields: {cls.__name__} is frozen")
        missing = sorted(set(table) - set(known))
        if missing:
            raise TypeError(f"enum_fields: {cls.__name__} has no field "
                            f"{', '.join(missing)}")
        base = cls.__setattr__

        def __setattr__(self, name, value):
            entry = table.get(name)
            if entry is not None and not (value is None and entry[1]):
                value = read_enum(entry[0], value)
            base(self, name, value)

        __setattr__.__qualname__ = f"{cls.__qualname__}.__setattr__"
        __setattr__.__doc__ = (
            "Store " + ", ".join(sorted(table)) + " as members of their "
            "enumerations (OGR Core 0.2.18, D183): see "
            ":mod:`ogr_core.enum_fields`.")
        cls.__setattr__ = __setattr__
        cls.__enum_fields__ = dict(table)
        return cls

    return decorate
