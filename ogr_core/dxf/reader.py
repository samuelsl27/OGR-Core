# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López
"""
DXF reader and layer catalogue — Phase D0 of the DXF import plan.

This module only **reads and inventories**: it never touches the project
model. Its job is to turn a DXF file into plain polylines grouped by
layer, plus enough information for the import dialog to let the user say
what each layer represents.

What it handles
---------------
* ``LINE`` — a two-point polyline.
* ``LWPOLYLINE`` / ``POLYLINE`` — vertices, honouring the closed flag and
  discretising **bulges** (the arc segments a polyline can carry).
* ``ARC``, ``CIRCLE`` — discretised at a user-chosen density.
* ``SPLINE`` — flattened at a user-chosen density.
* ``ELLIPSE``, whole or a piece of one, with ``ellipses=True`` (v0.2.42) —
  discretised as a circle is, by its parameter. Without it, it is counted in
  ``skipped`` as it always was: a program that tells its user what was left
  out, and what was flattened, has to know that it asked for them.

Curve discretisation is expressed as **segments per full circle**, which
is the parameter that behaves consistently whether the entity is a small
fillet or a large arc: an arc of 90 degrees gets a quarter of that count.

Arcs kept as arcs (v0.2.7)
--------------------------
With ``read_dxf(..., keep_arcs=True)`` the circular arcs are NOT flattened.
Every ``ARC``, ``CIRCLE`` and polyline bulge comes as a few vertices on the
circle, and :attr:`DxfPolyline.arcs` gives the centre of each piece
``points[k] -> points[k + 1]`` that is an arc. Each piece is the **minor**
arc about that centre, of 90 degrees at most: an arc of sweep S is cut into
``ceil(S / 90)`` equal pieces, so a circle gives four quarters and a half
circle two. The ends of a bulge are the polyline's own vertices, exactly.
A mesher that puts its mid-side nodes on the boundary needs the true arc, and
the flattened chords cannot give it back.

A ``SPLINE`` and an ``ELLIPSE`` are not made of arcs, and are still flattened.
With ``curves_as_arcs=True`` too (v0.2.42) they come as the arcs that FOLLOW
them (:func:`_curve_pieces`): each piece starts, ends and has its middle on
the curve, and is halved until it is within a small fraction of the curve's
extent. A stretch that is straight comes as one straight piece.

The entity's own coordinates (v0.2.8)
-------------------------------------
``ARC``, ``CIRCLE``, ``LWPOLYLINE`` and 2-D ``POLYLINE`` store their
coordinates in their own system (OCS), set by their extrusion vector. With
extrusion (0, 0, -1), which a mirror leaves in some CAD, the OCS x is the
drawing's -x. Their points and centres are taken to the drawing's x and y.
One whose extrusion leans away from ±Z does not lie in the drawing's plane:
it is not read, and ``skipped`` counts it as ``"<TYPE> (not in the XY
plane)"``. ``LINE`` and ``SPLINE`` are in the drawing's coordinates already.

Units
-----
The DXF header variable ``$INSUNITS`` is read but treated only as a
**suggestion**, because it is frequently absent or wrong in files exported
from CAD. The importer asks the user, defaulting to metres.

Layer recognition
-----------------
Layer names are matched case-insensitively against a table of defaults and
aliases (including Spanish ones), but the match is only a **proposal**:
the dialog lets the user override every layer, including unrecognised ones
such as the ubiquitous ``0``.

Author: Samuel Sáez López
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional
from ..enum_fields import enum_fields

try:
    import ezdxf
except ImportError:  # pragma: no cover
    ezdxf = None


# ======================================================================
class DxfEntityKind(Enum):
    """What the model should build from a layer's contents."""

    IGNORE = "ignore"
    EXTERNAL = "external"
    MATERIAL = "material"
    WATER_TABLE = "water_table"
    PIEZO = "piezo"
    DRAWDOWN = "drawdown"
    TENSION_CRACK = "tension_crack"
    WEAK_LAYER = "weak_layer"
    ANISOTROPIC_SURFACE = "anisotropic_surface"
    SUPPORT = "support"


# Default layer names and the aliases recognised automatically. Matching
# is case-insensitive and ignores separators, so "OGR_WATER_TABLE",
# "ogr water table" and "OGRWATERTABLE" all match.
LAYER_DEFAULTS: dict[DxfEntityKind, tuple[str, ...]] = {
    DxfEntityKind.EXTERNAL: (
        "OGR_EXTERNAL", "EXTERNAL", "EXTERIOR", "CONTORNO",
        "CONTORNO_EXTERNO", "EXTERNALBOUNDARY"),
    DxfEntityKind.MATERIAL: (
        "OGR_MATERIAL", "MATERIAL", "MATERIALES", "MATERIALS", "SUELO",
        "ESTRATO", "ESTRATOS", "MATERIALBOUNDARY"),
    DxfEntityKind.WATER_TABLE: (
        "OGR_WATER_TABLE", "WATER_TABLE", "WATERTABLE", "WATER", "WT",
        "FREATICO", "NIVEL_FREATICO", "FREATICA"),
    DxfEntityKind.PIEZO: (
        "OGR_PIEZO", "PIEZO", "PIEZOMETRIC", "PIEZOMETRICA",
        "PIEZOMETRICLINE", "LINEA_PIEZOMETRICA"),
    DxfEntityKind.DRAWDOWN: (
        "OGR_DRAWDOWN", "DRAWDOWN", "DESEMBALSE", "DRAWDOWNLINE"),
    DxfEntityKind.TENSION_CRACK: (
        "OGR_CRACK", "CRACK", "TENSION_CRACK", "TENSIONCRACK", "GRIETA",
        "GRIETA_TRACCION"),
    DxfEntityKind.WEAK_LAYER: (
        "OGR_WEAK_LAYER", "WEAK_LAYER", "WEAKLAYER", "WEAK", "JOINT",
        "CAPA_DEBIL", "CAPADEBIL", "JUNTA", "JUNTAS"),
    DxfEntityKind.ANISOTROPIC_SURFACE: (
        "OGR_ANISO_SURFACE", "ANISO_SURFACE", "ANISOTROPIC_SURFACE",
        "ANISOTROPIC", "ANISO", "SUPERFICIE_ANISOTROPA", "ANISOTROPA"),
    DxfEntityKind.SUPPORT: (
        "OGR_SUPPORT", "SUPPORT", "SUPPORTS", "SOPORTE", "SOPORTES",
        "ANCLAJE", "ANCLAJES", "BULON", "BULONES", "REFUERZO"),
}

# Recognised drawing units, as unit-to-metre factors. The values follow
# the DXF $INSUNITS enumeration.
INSUNITS_TO_METRES: dict[int, float] = {
    0: 1.0,          # unitless -> assume metres
    1: 0.0254,       # inches
    2: 0.3048,       # feet
    4: 0.001,        # millimetres
    5: 0.01,         # centimetres
    6: 1.0,          # metres
    9: 1e-6,         # microns
    10: 0.9144,      # yards
    14: 0.1,         # decimetres
    15: 10.0,        # decametres
    16: 100.0,       # hectometres
    17: 1000.0,      # kilometres
}

UNIT_FACTORS: dict[str, float] = {
    "m": 1.0, "cm": 0.01, "mm": 0.001, "km": 1000.0,
    "ft": 0.3048, "in": 0.0254,
}


#: The prefix of the layers the exporter writes for reading only — results
#: and the annotation layer — which a re-import proposes to ignore.
EXPORT_ONLY_PREFIX = "OGR_X_"


def _normalise(name: str) -> str:
    """Layer name reduced to comparable form: upper case, no separators."""
    return "".join(ch for ch in str(name).upper() if ch.isalnum())


def guess_kind(layer_name: str) -> DxfEntityKind:
    """Propose a geometry type for a layer name.

    Exact (normalised) matches win over partial ones, so a layer called
    ``MATERIAL`` is not mistaken for ``MATERIAL_WATER``.
    """
    norm = _normalise(layer_name)
    if not norm:
        return DxfEntityKind.IGNORE
    for kind, aliases in LAYER_DEFAULTS.items():
        if any(norm == _normalise(a) for a in aliases):
            return kind
    for kind, aliases in LAYER_DEFAULTS.items():
        if any(_normalise(a) in norm for a in aliases):
            return kind
    return DxfEntityKind.IGNORE


# ======================================================================
@dataclass
class DxfPolyline:
    """A polyline extracted from the DXF, in model coordinates.

    ``arcs`` is empty unless the drawing was read with ``keep_arcs=True``.
    Then key ``k`` says that the piece ``points[k] -> points[k + 1]`` is the
    minor arc (90 degrees at most) about that centre, in metres. A closed
    polyline repeats its first point at the end, so its closing piece is
    ``k = n - 2``. The radius and the sense follow from the two ends and the
    centre. :class:`~ogr_core.dxf.sanitiser.GeometrySanitiser` does NOT
    keep ``arcs``: it works on the flattened polylines.
    """

    points: list[tuple[float, float]] = field(default_factory=list)
    closed: bool = False
    layer: str = ""
    source: str = ""          # DXF entity type it came from
    handle: str = ""          # DXF handle, for the problem report
    arcs: dict[int, tuple[float, float]] = field(default_factory=dict)

    @property
    def n(self) -> int:
        return len(self.points)

    def length(self) -> float:
        return sum(math.dist(a, b)
                   for a, b in zip(self.points, self.points[1:]))

    def bbox(self):
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        return min(xs), min(ys), max(xs), max(ys)


@enum_fields(proposed_kind=DxfEntityKind, kind=DxfEntityKind)
@dataclass
class DxfLayerInfo:
    """One row of the import dialog's layer table."""

    name: str = ""
    entity_counts: dict = field(default_factory=dict)
    polylines: list = field(default_factory=list)
    proposed_kind: DxfEntityKind = DxfEntityKind.IGNORE
    kind: DxfEntityKind = DxfEntityKind.IGNORE     # user's choice

    @property
    def entity_count(self) -> int:
        return sum(self.entity_counts.values())

    @property
    def vertex_count(self) -> int:
        return sum(p.n for p in self.polylines)

    @property
    def recognised(self) -> bool:
        return self.proposed_kind != DxfEntityKind.IGNORE

    def summary(self) -> str:
        kinds = ", ".join(f"{k}×{v}" for k, v in
                          sorted(self.entity_counts.items()))
        return f"{self.name}: {kinds} ({self.vertex_count} vertices)"


@dataclass
class DxfCatalogue:
    """Everything read from a DXF file, ready for the dialog."""

    layers: list = field(default_factory=list)
    insunits: Optional[int] = None
    unit_factor: float = 1.0          # applied when reading
    skipped: dict = field(default_factory=dict)   # entity type -> count
    notes: dict = field(default_factory=dict)
    #: v0.2.42 -- ``skipped`` by layer: layer name -> {entity type -> count}.
    #: Here and not on :class:`DxfLayerInfo`: a layer with nothing that could
    #: be read is not one of ``layers``, and it is the one that matters.
    skipped_by_layer: dict = field(default_factory=dict)

    def by_name(self, name: str) -> Optional[DxfLayerInfo]:
        for lay in self.layers:
            if lay.name == name:
                return lay
        return None

    def polylines_for(self, kind: DxfEntityKind) -> list:
        out = []
        for lay in self.layers:
            if lay.kind == kind:
                out.extend(lay.polylines)
        return out

    @property
    def total_entities(self) -> int:
        return sum(lay.entity_count for lay in self.layers)

    @property
    def total_vertices(self) -> int:
        return sum(lay.vertex_count for lay in self.layers)

    def suggested_unit(self) -> str:
        """Unit suggested by ``$INSUNITS``, or metres when absent.

        Only a suggestion: the header is often missing or wrong, so the
        dialog asks the user and defaults to metres.
        """
        if self.insunits is None:
            return "m"
        factor = INSUNITS_TO_METRES.get(self.insunits)
        if factor is None:
            return "m"
        for name, f in UNIT_FACTORS.items():
            if abs(f - factor) < 1e-12:
                return name
        return "m"

    def bbox(self):
        """The extent of the drawing, leaving out the layers the exporter
        writes for reading only (``OGR_X_``).

        v0.1.337 — those layers carry results and the annotation layer, and
        an annotation can lie far from the model: measured, a line to
        (1000, 1000) took the diagonal of the demo from 55.9 to 1414, the
        sanitiser's tolerances (a percentage of it) 25 times wider, and on
        re-import a material end 2 or 5 m short of the External was extended
        to it with no warning instead of being reported dangling. Every
        other layer still counts, so a third party's drawing reads as it
        did (decision of the owner). A drawing with nothing but those layers
        falls back to all of them."""
        def boxes_of(layers):
            return [p.bbox() for lay in layers for p in lay.polylines]
        boxes = boxes_of(lay for lay in self.layers
                         if not _normalise(lay.name).startswith(
                             _normalise(EXPORT_ONLY_PREFIX)))
        if not boxes:
            boxes = boxes_of(self.layers)
        if not boxes:
            return None
        return (min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes))

    def diagonal(self) -> float:
        """Model diagonal — the length the RELATIVE tolerances are
        measured against."""
        bb = self.bbox()
        if bb is None:
            return 0.0
        return math.dist((bb[0], bb[1]), (bb[2], bb[3]))


# ======================================================================
# Curve discretisation
# ======================================================================
def _arc_points(cx, cy, r, start_deg, end_deg, segments_per_circle):
    """Points along an arc, at the requested density.

    The density is given per FULL circle, so an arc only receives its
    proportional share — the parameter then behaves the same for a small
    fillet and a large sweep.
    """
    sweep = (end_deg - start_deg) % 360.0
    if sweep <= 1e-12:
        sweep = 360.0
    n = max(2, int(round(segments_per_circle * sweep / 360.0)))
    pts = []
    for i in range(n + 1):
        a = math.radians(start_deg + sweep * i / n)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _bulge_arc(p1, p2, bulge):
    """The circle of a polyline bulge: ``(cx, cy, r, a1, a2)``, with the
    angles of ``p1`` and ``p2`` about the centre, in degrees.

    ``bulge`` is the tangent of a quarter of the included angle θ, positive
    when the arc runs anticlockwise from ``p1`` to ``p2``. The centre lies
    on the perpendicular bisector of the chord. For an anticlockwise arc of
    less than half a circle it is to the LEFT of ``p1 -> p2``, and when
    |bulge| > 1 (θ > 180°) it is to the right.

    v0.2.7 — until v0.2.6 the centre was always put on the minor side, so a
    bulge of more than half a circle was read as the minor arc of the
    mirrored circle. From (0, 0) to (2, 0) with bulge tan 67.5° (θ = 270°,
    centre (1, -1)), it gave 17 points down to y = -0.414 instead of 48
    down to y = -2.414. For |bulge| <= 1 the arithmetic is unchanged.
    """
    chord = math.dist(p1, p2)
    theta = 4.0 * math.atan(abs(bulge))          # included angle
    r = chord / (2.0 * math.sin(theta / 2.0))
    # Centre lies on the perpendicular bisector
    mx, my = (p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0
    dx, dy = (p2[0] - p1[0]) / chord, (p2[1] - p1[1]) / chord
    h = math.sqrt(max(r * r - (chord / 2.0) ** 2, 0.0))
    if abs(bulge) > 1.0:
        h = -h                                   # the major side
    sign = 1.0 if bulge > 0 else -1.0
    cx, cy = mx - sign * h * dy, my + sign * h * dx
    a1 = math.degrees(math.atan2(p1[1] - cy, p1[0] - cx))
    a2 = math.degrees(math.atan2(p2[1] - cy, p2[0] - cx))
    return cx, cy, r, a1, a2


def _is_straight(p1, p2, bulge) -> bool:
    return abs(bulge) < 1e-12 or math.dist(p1, p2) < 1e-12


def _bulge_points(p1, p2, bulge, segments_per_circle):
    """Points along a polyline bulge (the arc between two vertices).

    ``bulge`` is the tangent of a quarter of the included angle, which is
    how DXF stores polyline arcs; ignoring it would silently turn arcs
    into chords.
    """
    if _is_straight(p1, p2, bulge):
        return [p1, p2]
    cx, cy, r, a1, a2 = _bulge_arc(p1, p2, bulge)
    if bulge > 0:
        pts = _arc_points(cx, cy, r, a1, a2, segments_per_circle)
    else:
        pts = _arc_points(cx, cy, r, a2, a1, segments_per_circle)[::-1]
    pts[0], pts[-1] = p1, p2      # keep the exact endpoints
    return pts


#: The largest sweep of one arc piece when the arcs are kept, in degrees.
#: Well below half a circle: near 180° the centre is almost on the chord,
#: and which of the two arcs is meant becomes ill-conditioned.
ARC_PIECE_MAX_DEG = 90.0


def _arc_pieces(cx, cy, r, start_deg, sweep_deg, p_start, p_end):
    """The vertices of an arc cut into equal pieces of
    ``ARC_PIECE_MAX_DEG`` at most. The arc runs from ``p_start`` (at
    ``start_deg``) through ``sweep_deg`` (anticlockwise if positive) to
    ``p_end``. The two ends are the ones given, not recomputed."""
    n = max(1, math.ceil(abs(sweep_deg) / ARC_PIECE_MAX_DEG - 1e-9))
    pts = [p_start]
    for k in range(1, n):
        a = math.radians(start_deg + sweep_deg * k / n)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    pts.append(p_end)
    return pts


def _bulge_pieces(p1, p2, bulge):
    """A bulge as arc pieces: ``(points, centre)``. ``centre`` is None for
    a straight piece."""
    if _is_straight(p1, p2, bulge):
        return [p1, p2], None
    cx, cy, r, a1, a2 = _bulge_arc(p1, p2, bulge)
    if bulge > 0:
        sweep = (a2 - a1) % 360.0
    else:
        sweep = -((a1 - a2) % 360.0)
    return _arc_pieces(cx, cy, r, a1, sweep, p1, p2), (cx, cy)


#: How far from the curve an arc that follows it may pass, as a fraction of
#: the curve's extent times the density asked for: 1/6400 of the extent at
#: the default 64 segments per circle.
CURVE_ARC_TOL = 0.01


def _arc_through(p, q, m):
    """The centre of the arc from ``p`` to ``q`` through ``m``, a point
    between them; None when the three are in line or the arc is of more
    than :data:`ARC_PIECE_MAX_DEG`."""
    ax, ay = p[0] - m[0], p[1] - m[1]
    bx, by = q[0] - m[0], q[1] - m[1]
    cross, dot = ax * by - ay * bx, ax * bx + ay * by
    # the angle at m is 180° less half the sweep (inscribed angle)
    sweep = 360.0 - 2.0 * math.degrees(math.atan2(abs(cross), dot))
    if cross == 0.0 or sweep > ARC_PIECE_MAX_DEG + 1e-9:
        return None
    a2, b2, d = ax * ax + ay * ay, bx * bx + by * by, 2.0 * cross
    return (m[0] + (by * a2 - ay * b2) / d, m[1] + (ax * b2 - bx * a2) / d)


def _curve_pieces(at, breaks, tol):
    """The curve ``at(t)`` as pieces that follow it: ``(points, centres)``,
    a centre None where the piece is straight (v0.2.42).

    ``breaks`` are the parameters it is cut at whatever its shape (the knots
    of a spline, where it may have a corner). Between two of them a piece is
    an arc through its two ends and the point of the middle of its
    parameter, or a chord if the curve is straight there. It is taken when
    the points at a quarter and at three quarters are within ``tol`` of it,
    and halved when not. The error of such an arc falls with the CUBE of its
    length at least, and that of a chord with its square, so far fewer
    pieces do."""
    pts, centres = [at(breaks[0])], []

    def follow(a, b, p, q, depth):
        m = at((a + b) / 2.0)
        inner = (at(a + (b - a) / 4.0), at(b - (b - a) / 4.0))
        chord = math.dist(p, q)
        if chord > 0.0:
            ux, uy = (q[0] - p[0]) / chord, (q[1] - p[1]) / chord
            if all(abs((s[0] - p[0]) * uy - (s[1] - p[1]) * ux)
                   <= 1e-6 * chord
                   and 0.0 <= (s[0] - p[0]) * ux + (s[1] - p[1]) * uy <= chord
                   for s in (m, *inner)):
                pts.append(q)
                centres.append(None)
                return
        c = _arc_through(p, q, m)
        if c is not None:
            r = math.dist(c, m)
            if all(abs(math.dist(c, s) - r) <= tol for s in inner):
                pts.append(q)
                centres.append(c)
                return
        if depth == 0:
            pts.append(q)
            centres.append(c)
            return
        t = (a + b) / 2.0
        follow(a, t, p, m, depth - 1)
        follow(t, b, m, q, depth - 1)

    for a, b in zip(breaks, breaks[1:]):
        follow(a, b, pts[-1], at(b), 12)
    return pts, centres


def _extent(pts) -> float:
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return max(max(xs) - min(xs), max(ys) - min(ys), 1e-9)


def _ellipse_curve(e):
    """An ELLIPSE as ``(at, start, span)``: its point at a parameter, the
    parameter it starts at and how far it goes, in radians; a whole one goes
    2 pi. Centre and axes are the drawing's own coordinates (WCS), and the
    parameter turns about the extrusion, so a mirrored one runs clockwise.
    One out of the drawing's plane raises :class:`_NotInPlane`."""
    ext = e.dxf.extrusion.normalize()
    if abs(ext.x) > PLANE_TOL or abs(ext.y) > PLANE_TOL:
        raise _NotInPlane(e.dxftype())
    c, major, ratio = e.dxf.center, e.dxf.major_axis, float(e.dxf.ratio)
    side = math.copysign(1.0, ext.z)
    # the minor axis: extrusion x major axis, times the ratio
    nx, ny = -side * major.y * ratio, side * major.x * ratio
    start = float(e.dxf.start_param)
    span = (float(e.dxf.end_param) - start) % math.tau
    if span <= 1e-12 or math.tau - span <= 1e-12:
        span = math.tau

    def at(t):
        u, v = math.cos(t), math.sin(t)
        return (c.x + major.x * u + nx * v, c.y + major.y * u + ny * v)
    return at, start, span


def _polyline_with_bulges(raw, closed, keep_arcs, segments_per_circle):
    """The points of a polyline given as ``(x, y, bulge)`` vertices, and
    the centre of each piece. A centre is None where the piece is straight,
    and always None unless ``keep_arcs``. The last vertex's bulge belongs
    to the closing piece, so it only counts when the polyline is closed."""
    pts, centres = [], []
    for i, (x, y, b) in enumerate(raw):
        nxt = raw[(i + 1) % len(raw)]
        if i == len(raw) - 1 and not closed:
            pts.append((x, y))
            break
        if keep_arcs:
            seg, centre = _bulge_pieces((x, y), (nxt[0], nxt[1]), b)
        else:
            seg = _bulge_points((x, y), (nxt[0], nxt[1]), b,
                                segments_per_circle)
            centre = None
        centres.extend([centre] * (len(seg) - 1))
        pts.extend(seg[:-1])
    if not closed and pts and pts[-1] != (raw[-1][0], raw[-1][1]):
        pts.append((raw[-1][0], raw[-1][1]))
    if closed and pts:
        pts.append(pts[0])
    return pts, centres


# ======================================================================
# The entity's own coordinates (OCS)
# ======================================================================
class _NotInPlane(Exception):
    """The entity does not lie in a plane parallel to the drawing's XY."""


#: How far from ±Z (in the components of the unit extrusion) an entity's
#: plane may lean and still count as the drawing's plane. A lean of 1e-9
#: makes a circle's projection an ellipse whose axes differ by 5e-19.
PLANE_TOL = 1e-9


def _plane_of(e):
    """The OCS of an ARC, CIRCLE, LWPOLYLINE or 2-D POLYLINE, or None when
    its coordinates are already the drawing's (extrusion +Z).

    v0.2.8 — those four entities store their coordinates in their own
    system (the OCS of the DXF reference, from the extrusion vector by the
    arbitrary axis algorithm), and until v0.2.7 they were read as if they
    were the drawing's. With extrusion (0, 0, -1), which a mirror leaves in
    some CAD, the OCS x is the drawing's -x: an ARC about (10, 0) from 0°
    to 90° was read from (11, 0) to (10, 1) instead of from (-11, 0) to
    (-10, 1). An extrusion that leans away from ±Z puts the entity out of
    the drawing's plane: it raises :class:`_NotInPlane`, and the entity is
    counted in ``skipped``.
    """
    ocs = e.ocs()
    if not ocs.transform:
        return None
    uz = ocs.uz
    if abs(uz.x) > PLANE_TOL or abs(uz.y) > PLANE_TOL:
        raise _NotInPlane(e.dxftype())
    return ocs


def _ocs_to_wcs(ocs, p):
    """A point of the entity's plane, in the drawing's x and y."""
    w = ocs.to_wcs((float(p[0]), float(p[1]), 0.0))
    return (w.x, w.y)


# ======================================================================
def read_dxf(path, unit: str = "m", segments_per_circle: int = 64,
             keep_arcs: bool = False, *, ellipses: bool = False,
             curves_as_arcs: bool = False) -> DxfCatalogue:
    """Read a DXF file into a :class:`DxfCatalogue`.

    Args:
        path: file to read.
        unit: drawing unit the file is in; coordinates are converted to
            metres. Defaults to metres, as agreed.
        segments_per_circle: discretisation density for arcs, circles,
            ellipses, splines and polyline bulges. With ``keep_arcs`` it only
            applies to ellipses and splines; with ``curves_as_arcs`` it says
            how closely their arcs follow them.
        keep_arcs: keep the circular arcs (``ARC``, ``CIRCLE`` and polyline
            bulges) as arcs. They come as pieces of 90 degrees at most, and
            :attr:`DxfPolyline.arcs` gives the centre of each one (see the
            module's docstring). By default they are flattened, as always.
        ellipses: read the ``ELLIPSE`` entities too, flattened (v0.2.42). By
            default they are counted in ``skipped``, as always.
        curves_as_arcs: with ``keep_arcs``, give a ``SPLINE`` and an
            ``ELLIPSE`` as the arcs that follow them, in ``arcs`` like the
            rest (v0.2.42). It reads the ellipses whatever ``ellipses`` says.

    Raises:
        ValueError: if ``curves_as_arcs`` is asked for without ``keep_arcs``.
        RuntimeError: if ``ezdxf`` is unavailable or the file cannot be
            read. Nothing partial is returned: a half-read drawing would
            be worse than a clear failure.
    """
    from .messages import EZDXF_MISSING, UNREADABLE, DxfReadError
    if curves_as_arcs and not keep_arcs:
        raise ValueError("curves_as_arcs needs keep_arcs=True")
    if ezdxf is None:
        raise DxfReadError(EZDXF_MISSING)
    factor = UNIT_FACTORS.get(unit, 1.0)
    try:
        doc = ezdxf.readfile(str(path))
    except Exception as exc:  # noqa: BLE001
        raise DxfReadError(UNREADABLE, error=str(exc)) from exc

    cat = DxfCatalogue(unit_factor=factor)
    try:
        cat.insunits = int(doc.header.get("$INSUNITS", 0))
    except Exception:  # noqa: BLE001
        cat.insunits = None

    layers: dict[str, DxfLayerInfo] = {}

    def _layer(name):
        if name not in layers:
            layers[name] = DxfLayerInfo(
                name=name, proposed_kind=guess_kind(name),
                kind=guess_kind(name))
        return layers[name]

    def _skip(what, layer_name):
        cat.skipped[what] = cat.skipped.get(what, 0) + 1
        here = cat.skipped_by_layer.setdefault(layer_name, {})
        here[what] = here.get(what, 0) + 1

    def _scale(pts):
        return [(x * factor, y * factor) for x, y in pts]

    def _add(layer_name, etype, pts, closed, handle, centres=(), ocs=None):
        """``centres[k]`` is the centre of the piece ``pts[k] -> pts[k+1]``
        when it is an arc, or None. ``ocs``, from :func:`_plane_of`, takes
        the points and the centres from the entity's own coordinates to
        the drawing's."""
        lay = _layer(layer_name)
        lay.entity_counts[etype] = lay.entity_counts.get(etype, 0) + 1
        if ocs is not None:
            pts = [_ocs_to_wcs(ocs, p) for p in pts]
            centres = [None if c is None else _ocs_to_wcs(ocs, c)
                       for c in centres]
        pts = _scale(pts)
        # Drop consecutive duplicates: they carry no shape and would
        # produce zero-length segments downstream. The piece that reaches
        # a kept point i is the piece i - 1 of the list as it came: the
        # dropped points before it coincide with the last kept one.
        clean = [pts[0]] if pts else []
        arcs = {}
        for i in range(1, len(pts)):
            p = pts[i]
            if math.dist(p, clean[-1]) > 1e-12:
                centre = centres[i - 1] if i - 1 < len(centres) else None
                if centre is not None:
                    arcs[len(clean) - 1] = (float(centre[0]) * factor,
                                            float(centre[1]) * factor)
                clean.append(p)
        if len(clean) < 2:
            _skip("degenerate", layer_name)
            return
        lay.polylines.append(DxfPolyline(points=clean, closed=closed,
                                         layer=layer_name, source=etype,
                                         handle=handle, arcs=arcs))

    def _arc_entity(cx, cy, r, start_deg, end_deg):
        """An ARC (or, with ``end_deg = start_deg + 360``, a CIRCLE) as
        kept arc pieces: ``(points, centres)``. The ends come from the
        start and end angles, and a full turn ends on its own first
        point."""
        sweep = (end_deg - start_deg) % 360.0
        if sweep <= 1e-12:
            sweep = 360.0
        a0, a1 = math.radians(start_deg), math.radians(start_deg + sweep)
        p0 = (cx + r * math.cos(a0), cy + r * math.sin(a0))
        p1 = (p0 if sweep == 360.0
              else (cx + r * math.cos(a1), cy + r * math.sin(a1)))
        pts = _arc_pieces(cx, cy, r, start_deg, sweep, p0, p1)
        return pts, [(cx, cy)] * (len(pts) - 1)

    msp = doc.modelspace()
    for e in msp:
        etype = e.dxftype()
        handle = str(getattr(e.dxf, "handle", ""))
        layer_name = str(getattr(e.dxf, "layer", "0"))
        try:
            if etype == "LINE":
                _add(layer_name, etype,
                     [(e.dxf.start.x, e.dxf.start.y),
                      (e.dxf.end.x, e.dxf.end.y)], False, handle)

            elif etype == "LWPOLYLINE":
                raw = list(e.get_points("xyb"))
                ocs = _plane_of(e)
                pts, centres = _polyline_with_bulges(
                    raw, bool(e.closed), keep_arcs, segments_per_circle)
                _add(layer_name, etype, pts, bool(e.closed), handle,
                     centres, ocs)

            elif etype == "POLYLINE":
                # v0.2.7 — the bulges of a 2-D POLYLINE were ignored until
                # v0.2.6, so its arcs came as chords with no warning. A 3-D
                # polyline or a mesh has no bulges.
                is_2d = bool(getattr(e, "is_2d_polyline", False))
                ocs = _plane_of(e) if is_2d else None
                raw = [(v.dxf.location.x, v.dxf.location.y,
                        float(v.dxf.get("bulge", 0.0)) if is_2d else 0.0)
                       for v in e.vertices]
                pts, centres = _polyline_with_bulges(
                    raw, bool(e.is_closed), keep_arcs, segments_per_circle)
                _add(layer_name, etype, pts, bool(e.is_closed), handle,
                     centres, ocs)

            elif etype == "ARC":
                ocs = _plane_of(e)
                if keep_arcs:
                    pts, centres = _arc_entity(
                        e.dxf.center.x, e.dxf.center.y, e.dxf.radius,
                        e.dxf.start_angle, e.dxf.end_angle)
                else:
                    pts = _arc_points(e.dxf.center.x, e.dxf.center.y,
                                      e.dxf.radius, e.dxf.start_angle,
                                      e.dxf.end_angle, segments_per_circle)
                    centres = ()
                _add(layer_name, etype, pts, False, handle, centres, ocs)

            elif etype == "CIRCLE":
                ocs = _plane_of(e)
                if keep_arcs:
                    pts, centres = _arc_entity(
                        e.dxf.center.x, e.dxf.center.y, e.dxf.radius,
                        0.0, 360.0)
                else:
                    pts = _arc_points(e.dxf.center.x, e.dxf.center.y,
                                      e.dxf.radius, 0.0, 360.0,
                                      segments_per_circle)
                    centres = ()
                _add(layer_name, etype, pts, True, handle, centres, ocs)

            elif etype == "SPLINE":
                # ``flattening`` needs a positive sagitta tolerance; it is
                # derived from the spline's own extent so the density
                # scales with the curve rather than with absolute units.
                ctrl = [(p[0], p[1]) for p in e.control_points]
                extent = _extent(ctrl) if len(ctrl) >= 2 else 1.0
                if curves_as_arcs:
                    curve = e.construction_tool()
                    if len(ctrl) < 2:           # given by its fit points
                        extent = _extent([(p[0], p[1])
                                          for p in curve.control_points])

                    def at(t, curve=curve):
                        p = curve.point(t)
                        return (p[0], p[1])
                    pts, centres = _curve_pieces(
                        at, sorted({float(k) for k in curve.knots()}),
                        CURVE_ARC_TOL * extent / max(segments_per_circle, 4))
                    _add(layer_name, etype, pts, bool(e.closed), handle,
                         centres)
                    continue
                tol = extent / max(segments_per_circle, 4) / 4.0
                pts = [(p[0], p[1]) for p in e.flattening(
                    tol, segments=max(4, int(segments_per_circle) // 8))]
                _add(layer_name, etype, pts, bool(e.closed), handle)

            elif etype == "ELLIPSE" and (ellipses or curves_as_arcs):
                at, start, span = _ellipse_curve(e)
                whole = span == math.tau
                if curves_as_arcs:
                    quarters = math.ceil(span / (math.pi / 2.0) - 1e-9)
                    pts, centres = _curve_pieces(
                        at, [start + span * k / quarters
                             for k in range(quarters + 1)],
                        CURVE_ARC_TOL * 2.0 * e.dxf.major_axis.magnitude
                        / max(segments_per_circle, 4))
                else:
                    n = max(2, int(round(
                        segments_per_circle * span / math.tau)))
                    pts, centres = [at(start + span * k / n)
                                    for k in range(n + 1)], ()
                if whole:
                    pts[-1] = pts[0]
                _add(layer_name, etype, pts, whole, handle, centres)

            else:
                _skip(etype, layer_name)
        except _NotInPlane:
            _skip(f"{etype} (not in the XY plane)", layer_name)
        except Exception:  # noqa: BLE001
            # A malformed entity must not abort the whole import: it is
            # counted so the problem report can mention it.
            _skip(f"{etype} (unreadable)", layer_name)

    cat.layers = sorted(layers.values(), key=lambda p: p.name)
    cat.notes["entities"] = cat.total_entities
    cat.notes["vertices"] = cat.total_vertices
    return cat
