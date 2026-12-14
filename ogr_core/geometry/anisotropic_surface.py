# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
Anisotropic surface — a polyline that says which way the bedding runs.

An anisotropic strength model asks one question of the geometry: what is
the angle between the slice base and the bedding? When the bedding is a
single plane, one number answers it everywhere, and that is what
``AnisotropicLinear.bedding_angle`` and its relatives hold. When the
bedding is FOLDED, the answer changes with position, and a polyline
drawn along the fold is what supplies it.

There are two rules, one for each kind of material that reads a surface.

**Anisotropic Linear and modified Snowden: the segment on the vertical.**
For a point in the model, the bedding is that of the segment of the
polyline whose span of x contains the point's x
(:func:`vertical_segment_index`, :func:`bedding_angle_on_vertical`). When
several do, because the polyline doubles back on itself in x, the one
nearest in y. When none does, because the point is beyond the horizontal
reach of the surface, the closest segment (the rule below). Up to
v0.2.27 these materials read the closest segment too, and this docstring
said that reading the vertical "would give the wrong dip everywhere the
fold is steep". The measurement against the reference refutes that for
these two models. OGR Slip2D evaluated problem 105 of the reference's
verification manual (both originals, MMO and UMO) on the critical surface
the reference itself reports (its D488, the probe
``_auditoria/P11b/d488_lecturas.py``). Read on the vertical, MMO lands
at +0.00 % (Bishop), +0.02 % (Janbu) and +0.07 % (GLE) of the reference,
and UMO at +0.54, +0.63 and +0.51 %. The closest segment to the middle of
the base gives +1.40, +1.63 and +0.76 % on MMO and +0.82, +0.96 and
+0.75 % on UMO. The closest to the whole base is worse than both.
Spencer is not reached by any of the three readings, and that is another
question. The owner's decision of 2026-12-14: the vertical, with no
option to go back.

**The joints of a Generalized Anisotropic "Angle or Surface" function:
the closest point.** A joint defined by a surface reads the segment of
the polyline CLOSEST to the point (:func:`closest_segment_index`,
:func:`anisotropy_angle_at`), because the reference's help says so in as
many words: "The point on the anisotropic surface that is closest to the
given slice base is found, and the angle of the anisotropic surface at
that point is taken as the angle of anisotropy". Nothing measured says
otherwise, so they keep it.

**At a vertex, under either rule**, the orientation is that of the
segment drawn FIRST — the one earlier in the polyline — and not an
average of the two meeting there. Averaging is the obvious thing and it
is deliberately not done: the angle then belongs to a direction the user
actually drew rather than to one interpolated between two. The visible
consequence is that on a polyline with a sharp kink, drawing it the
other way round can change the answer. That is a property of the model,
not an accident of this implementation, so it is reproduced and tested
rather than smoothed away. On the vertical the vertex is the point's x
falling on a shared vertex: both segments then contain it at the same y.

The surface is an independent modelling entity: it is never intersected
with other boundaries, never defines a material region and never reaches
the mesh. It exists only to be asked this question.

Author: Samuel Sáez López (UPCT)
"""
from __future__ import annotations

import math
from typing import Optional

from .primitives import Polyline


def _closest_on_segment(px, py, ax, ay, bx, by):
    """Closest point of segment AB to P, as ``(t, qx, qy, d2)``.

    ``t`` is the parameter along AB clamped to [0, 1], so ``t == 0`` and
    ``t == 1`` are exactly the two endpoints — which is what lets the
    caller recognise a vertex hit without a second distance test.
    """
    dx, dy = bx - ax, by - ay
    den = dx * dx + dy * dy
    if den <= 0.0:
        return 0.0, ax, ay, (px - ax) ** 2 + (py - ay) ** 2
    t = ((px - ax) * dx + (py - ay) * dy) / den
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    qx, qy = ax + t * dx, ay + t * dy
    return t, qx, qy, (px - qx) ** 2 + (py - qy) ** 2


def closest_segment_index(polyline: Polyline, x: float,
                          y: float) -> Optional[int]:
    """Index of the segment whose closest point to ``(x, y)`` wins.

    Ties go to the LOWER index, which is what implements the
    drawn-first rule: when the closest point is a shared vertex both
    adjoining segments report the same distance, and the earlier one is
    the one the user drew first.

    The tie has to be recognised as a tie rather than left to floating
    point, because the two distances are computed by different
    arithmetic and can differ in the last bit. The tolerance is
    RELATIVE to the model's own size, by the project's rule that a
    geometric tolerance may not read differently in metres and in feet.

    Returns None when the polyline has fewer than two vertices.
    """
    verts = list(getattr(polyline, "vertices", ()) or ())
    if len(verts) < 2:
        return None

    span = max(
        max(v.x for v in verts) - min(v.x for v in verts),
        max(v.y for v in verts) - min(v.y for v in verts),
        1e-12,
    )
    tol2 = (1e-9 * span) ** 2

    best_i = 0
    best_d2 = None
    for i in range(len(verts) - 1):
        a, b = verts[i], verts[i + 1]
        _t, _qx, _qy, d2 = _closest_on_segment(x, y, a.x, a.y, b.x, b.y)
        if best_d2 is None or d2 < best_d2 - tol2:
            best_d2, best_i = d2, i
    return best_i


def segment_angle_deg(polyline: Polyline, index: int) -> float:
    """Orientation of one segment, in degrees, folded to (-90, 90].

    A bedding direction has no sense: dipping 30 degrees one way and 150
    the other are the same plane. The anisotropic models fold the
    difference to 0-90 anyway, but folding here too keeps the value the
    user sees in a report from flipping sign with the drawing order.
    """
    verts = list(getattr(polyline, "vertices", ()) or ())
    a, b = verts[index], verts[index + 1]
    ang = math.degrees(math.atan2(b.y - a.y, b.x - a.x))
    while ang > 90.0:
        ang -= 180.0
    while ang <= -90.0:
        ang += 180.0
    return ang


def anisotropy_angle_at(polyline: Polyline, x: float,
                        y: float) -> Optional[float]:
    """Bedding orientation at ``(x, y)``, in degrees from horizontal.

    Returns None when the polyline cannot answer — fewer than two
    vertices — so the caller can fall back on the material's own global
    angle instead of silently using zero, which would be a dip nobody
    entered.
    """
    i = closest_segment_index(polyline, x, y)
    if i is None:
        return None
    return segment_angle_deg(polyline, i)


def vertical_segment_index(polyline: Polyline, x: float,
                           y: float) -> Optional[int]:
    """Index of the segment on the vertical of ``(x, y)``.

    v0.2.28 (OGR Slip2D, D488). The segment whose span of x contains
    ``x``, ends included; among several, the one whose height at ``x`` is
    nearest ``y``. A vertical segment contains only its own x, and its
    distance is to the span of y it covers. When no segment contains
    ``x`` the point is beyond the reach of the surface, and the answer is
    :func:`closest_segment_index`'s.

    Ties go to the LOWER index, as in :func:`closest_segment_index`: at a
    shared vertex both segments contain ``x`` at the same height, and the
    one drawn first wins. Both tolerances, on x and on y, are relative to
    the polyline's own size, so the answer does not change between
    metres and feet.

    Returns None when the polyline has fewer than two vertices.
    """
    verts = list(getattr(polyline, "vertices", ()) or ())
    if len(verts) < 2:
        return None

    span = max(
        max(v.x for v in verts) - min(v.x for v in verts),
        max(v.y for v in verts) - min(v.y for v in verts),
        1e-12,
    )
    tol = 1e-9 * span

    best_i = None
    best_d = None
    for i in range(len(verts) - 1):
        a, b = verts[i], verts[i + 1]
        lo, hi = (a.x, b.x) if a.x <= b.x else (b.x, a.x)
        if x < lo - tol or x > hi + tol:
            continue
        dx = b.x - a.x
        if abs(dx) <= tol:
            ylo, yhi = (a.y, b.y) if a.y <= b.y else (b.y, a.y)
            d = ylo - y if y < ylo else (y - yhi if y > yhi else 0.0)
        else:
            t = (x - a.x) / dx
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            d = abs(y - (a.y + t * (b.y - a.y)))
        if best_d is None or d < best_d - tol:
            best_d, best_i = d, i
    if best_i is None:
        return closest_segment_index(polyline, x, y)
    return best_i


def bedding_angle_on_vertical(polyline: Polyline, x: float,
                              y: float) -> Optional[float]:
    """Bedding orientation at ``(x, y)`` for Anisotropic Linear and
    modified Snowden, in degrees from horizontal: the segment on the
    vertical of the point (:func:`vertical_segment_index`). v0.2.28
    (OGR Slip2D, D488); the module docstring says why.

    None when the polyline cannot answer, as :func:`anisotropy_angle_at`.
    """
    i = vertical_segment_index(polyline, x, y)
    if i is None:
        return None
    return segment_angle_deg(polyline, i)


def material_surfaces(project) -> dict:
    """``{material id: polyline}`` for the materials that name one.

    v0.1.126. Empty when no material points at an anisotropic surface,
    which is every project until somebody draws one — so the per-slice
    cost of the feature is a dictionary lookup that finds nothing.

    A material naming a surface that has been DELETED is left out rather
    than made to fail: the strength model then falls back on its own
    global bedding angle, which is what it did before the surface
    existed. Silently ignoring a dangling id would be wrong if it changed
    an answer, and it cannot: the fallback is the documented behaviour of
    a material with no surface.

    v0.1.231 (D228) -- moved here, bit for bit, from the slicer
    (``ogr_slip2d.slicer._anisotropic_surfaces``), so that the supports,
    which live in ``ogr_core``, read the same surfaces the slice bases do.
    """
    from .boundary_type import BoundaryType

    wanted = {getattr(m, "anisotropic_surface_id", None): None
              for m in project.materials}
    wanted.pop(None, None)
    if not wanted:
        return {}
    by_id = {b.id: b.polyline for b in project.boundaries
             if b.btype == BoundaryType.ANISOTROPIC_SURFACE}
    out = {}
    for m in project.materials:
        sid = getattr(m, "anisotropic_surface_id", None)
        pl = by_id.get(sid) if sid else None
        if pl is not None:
            out[m.id] = pl
    return out


def bedding_angle_at(project, material, x: float,
                     y: float) -> Optional[float]:
    """The local bedding of ``material`` at ``(x, y)``: the angle of the
    segment of its anisotropic surface on the vertical of the point
    (:func:`bedding_angle_on_vertical`), or None when it names none (or
    names one that no longer exists). v0.1.231 (D228): the supports ask
    it, with the rule the slicer applies to a slice base. v0.2.28 (OGR
    Slip2D, D488): that rule is now the vertical, no longer the closest
    point."""
    if material is None or not getattr(material, "anisotropic_surface_id",
                                       None):
        return None
    pl = material_surfaces(project).get(getattr(material, "id", None))
    if pl is None:
        return None
    return bedding_angle_on_vertical(pl, x, y)


# ----------------------------------------------------------------------
# v0.1.249 (D231b) -- the joints of a Generalized Anisotropic "Angle or
# Surface" function defined by a SURFACE: each joint takes the orientation
# of its own anisotropic surface at the point closest to the slice base,
# by the closest-point rule, which v0.2.28 leaves to them alone (the
# reference: "The point on the anisotropic surface
# that is closest to the given slice base is found, and the angle of the
# anisotropic surface at that point is taken as the angle of anisotropy").
def joint_surfaces(project) -> dict:
    """``{material id: {surface id: polyline}}`` for the Generalized
    Anisotropic materials whose "Angle or Surface" joints are defined by a
    surface. Empty when there is none, so the per-slice cost is a
    dictionary lookup that finds nothing. A joint naming a surface that is
    not in the model is left out here; the analysis refuses it before it
    starts (``rules.generalized_surfaces_refusal``)."""
    from .boundary_type import BoundaryType

    out = {}
    by_id = None
    for m in getattr(project, "materials", ()):
        st = getattr(m, "strength", None)
        if not (getattr(st, "angle_or_surface", False)
                and getattr(st, "definition", None) == "surface"):
            continue
        if by_id is None:
            by_id = {b.id: b.polyline for b in project.boundaries
                     if b.btype == BoundaryType.ANISOTROPIC_SURFACE}
        surfaces = {}
        for joint in getattr(st, "joints", None) or []:
            sid = joint.get("surface_id") if isinstance(joint, dict) else None
            if sid and sid in by_id:
                surfaces[sid] = by_id[sid]
        out[m.id] = surfaces
    return out


def surface_angles_at(surfaces: dict, x: float, y: float) -> Optional[dict]:
    """``{surface id: orientation at (x, y)}`` of ``surfaces`` (one entry
    of :func:`joint_surfaces`), or None when there are none."""
    if not surfaces:
        return None
    out = {}
    for sid, pl in surfaces.items():
        ang = anisotropy_angle_at(pl, x, y)
        if ang is not None:
            out[sid] = ang
    return out


def joint_surface_angles_at(project, material, x: float,
                            y: float) -> Optional[dict]:
    """The orientations the joints of ``material`` read at ``(x, y)``, or
    None: the supports ask it with the rule the slicer applies to a slice
    base (v0.1.249, D231b)."""
    if material is None:
        return None
    return surface_angles_at(
        joint_surfaces(project).get(getattr(material, "id", None), {}), x, y)
