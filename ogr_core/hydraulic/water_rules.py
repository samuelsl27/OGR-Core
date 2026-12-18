# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
The rules of the water, on explicit data and without a project.

v0.2.23 — asked for by OGR FEM2D (its spec 010, D2). The rules that decide
the pore pressure at a point, which surfaces pond and to what level, and
whether a band of soil weighs saturated used to live only inside functions
that read an ``ogr_core.project.Project``: ``pore_pressure_at``,
``ponded_water_level_at``, ``water_table_y_at`` and the band loop of
``ogr_core.loads.overburden._column_weight``. A program with a model of its
own could reach them only by building a project of OGR Slip2D, or by
copying them — and copying is how two programs end up saying different
things about the same water.

They live here now, and those functions call them, with the same
arithmetic in the same order, so that every number they gave is given
again to the last bit. What stays with the project is only how the data
are FOUND: the surface a material is assigned to, the soil column above a
point, the finite-element field.

**This module does not import ``ogr_core.project``** (a test reads it), so
that a program with a different model can use it without one.

The three criteria of "which water surface" (``water_surfaces``) are each
here once:

1. the pore pressure of a material uses the surface the CALLER hands in —
   the one assigned to the material;
2. the saturated unit weight asks whether **any water table** stands above
   the band (:func:`water_table_level`, :func:`band_below_water`);
3. the ponding load uses **the highest ponding surface** over the abscissa
   (:func:`ponded_water_level`).

All pressures in kPa, lengths in m, unit weights in kN/m³.

Author: Samuel Sáez López (UPCT)
"""
from __future__ import annotations

import math
from typing import Iterable, Optional, Tuple

from ..geometry import BoundaryType, Polyline
from ..materials import PorePressureType
from ..materials.material import unit_weight_for  # noqa: F401  (re-export)
from .water_pressure_grid import GridValueType, WaterPressureGrid
from .water_surfaces import interp_y_on_polyline

GAMMA_WATER_DEFAULT = 9.81  # kN/m³

#: The boundary types whose polyline defines a free water surface, which
#: ponds where it stands above the ground (criterion 3).
#:
#: Only the water table. A piezometric line records a pressure head measured
#: somewhere in the ground, so drawing it above the surface says nothing
#: about water standing there. v0.1.69 — the drawdown line is NOT one of
#: them, and it used to be: it is the reservoir level AFTER the drawdown, so
#: letting it pond alongside the water table and keeping the highest of the
#: two meant the post-drawdown analysis carried the weight of the reservoir
#: it had just emptied. When the drawdown level does pond it is because
#: ``drawdown_levels.level_project`` has made it the water table for that
#: stage. One surface states the reservoir at a time.
PONDING_BOUNDARY_TYPES = (BoundaryType.WATER_TABLE,)

#: The per-material models the grid never overrides: they state the pore
#: pressure of their material themselves.
GRID_EXEMPT_METHODS = (PorePressureType.CONSTANT,
                       PorePressureType.RU_COEFFICIENT)

#: ``(boundary type, polyline)``: a water surface, as the level functions
#: below take it.
Surface = Tuple[BoundaryType, Polyline]


# ----------------------------------------------------------------------
# Hu
# ----------------------------------------------------------------------
def auto_hu(polyline: Polyline, x: float) -> float:
    """The automatic Hu of a water surface at ``x``: cos² α, with α the
    inclination of the segment of ``polyline`` over ``x``.

    With seepage parallel to the surface the equipotentials are normal to
    it, and the pressure head at a point lies cos² α of the vertical
    distance hw to the surface: u = γw · hw · cos² α (Duncan, Wright &
    Brandon 2014, *Soil Strength and Slope Stability*, 2nd ed., eq. 7.15,
    as OGR FEM2D cites it). For a horizontal surface α = 0 and Hu = 1.

    Returns Hu ∈ [0, 1]: 0 on a vertical segment (α = 90°), and 1 when the
    polyline has fewer than two vertices or does not span ``x``.
    """
    pts = polyline.vertices
    if len(pts) < 2:
        return 1.0
    for p1, p2 in zip(pts[:-1], pts[1:]):
        if (p1.x <= x <= p2.x) or (p2.x <= x <= p1.x):
            dx = p2.x - p1.x
            dy = p2.y - p1.y
            if abs(dx) < 1e-12:
                return 0.0  # vertical segment, α = 90°
            alpha = math.atan2(dy, dx)
            cos_a = math.cos(alpha)
            return max(0.0, min(1.0, cos_a * cos_a))
    return 1.0


def choose_hu(polyline: Polyline, x: float, *,
              own_hu: Optional[float] = None,
              auto: bool = False,
              project_auto: bool = False,
              default_hu: float = 1.0) -> float:
    """The Hu that applies, clamped to [0, 1].

    The automatic one (:func:`auto_hu`) if the material OR the project asks
    for it; otherwise the material's own ``own_hu``; otherwise the
    project's ``default_hu``.
    """
    if auto or project_auto:
        hu = auto_hu(polyline, x)
    elif own_hu is not None:
        hu = float(own_hu)
    else:
        hu = default_hu
    return max(0.0, min(1.0, hu))


# ----------------------------------------------------------------------
# Pore pressure
# ----------------------------------------------------------------------
def grid_governs(grid_value_type: Optional[GridValueType],
                 grid: Optional[WaterPressureGrid],
                 use_grid: bool,
                 method: PorePressureType) -> bool:
    """Does the pore-pressure grid decide u for a material of ``method``?

    ``grid_value_type`` is the value type the groundwater method declares
    (``water_pressure_grid.value_type_for_method``), None for a method that
    does not read the grid. When it does and there is a grid, the grid is
    the water of every material — those left at no pore pressure included
    — except a material that switches it off (``use_grid``, which hands it
    back to its own water parameters) and the two models that state their
    own pressure (:data:`GRID_EXEMPT_METHODS`).
    """
    return (grid_value_type is not None
            and grid is not None
            and use_grid
            and method not in GRID_EXEMPT_METHODS)


def grid_pore_pressure(grid: WaterPressureGrid, x: float, y: float,
                       gamma_w: float, value_type: GridValueType,
                       water_table_y: Optional[float],
                       zero_points: tuple = ()) -> float:
    """u [kPa] at (x, y) from the grid, clipped by the water table.

    ``water_table_y`` is the highest WATER TABLE over ``x``
    (:func:`water_table_level`), None if there is none. Above it u = 0;
    below it the grid governs untouched. A piezometric line does not clip:
    it is a pressure measurement, not a free surface. Where the grid has no
    value (outside what its interpolator covers) u = 0.

    ``zero_points`` -- OGR Core 0.2.32 (D543 of OGR Slip2D): the water
    table's points of value 0 (:func:`water_table_zero_points`), which a
    grid with ``water_table_as_data`` adds to its data. A grid without it,
    or of total heads, ignores them.
    """
    u = grid.pore_pressure_at(x, y, gamma_w, value_type, zero_points)
    if u is None:
        return 0.0
    if water_table_y is not None and y > water_table_y:
        return 0.0
    return u


def material_pore_pressure(
    method: PorePressureType,
    x: float,
    y: float,
    *,
    gamma_w: float = GAMMA_WATER_DEFAULT,
    surface: Optional[Polyline] = None,
    own_hu: Optional[float] = None,
    auto_hu: bool = False,
    project_auto_hu: bool = False,
    default_hu: float = 1.0,
    ru: float = 0.0,
    sigma_v: Optional[float] = None,
    ponded_depth: float = 0.0,
    constant_u: float = 0.0,
) -> Optional[float]:
    """u [kPa] at (x, y) by the material's own water model, no grid.

    Args:
        method: the material's pore-pressure model.
        surface: WATER_TABLE and PIEZO_LINE — the polyline of the surface
            the material uses; the caller chooses it. None: no surface at
            all, u = 0.
        own_hu, auto_hu, project_auto_hu, default_hu: the Hu of the
            surface models (:func:`choose_hu`).
        ru, sigma_v, ponded_depth: RU_COEFFICIENT — u = ru · (σv + γw·d),
            with σv the weight of the SOIL column over the point, which the
            caller computes with its own regions (and factors, if a design
            standard factors the weight), and d the depth of ponded water
            over the ground there (:func:`ponded_depth`). The ponded water
            is part of the vertical pressure; external loads are not.
            ``sigma_v`` None: no ground known over the point, u = 0.
        constant_u: CONSTANT — u itself.

    Returns:
        u ≥ 0 (suction is cut to zero), or **None when the surface does not
        cover ``x``**: there is no water level over that abscissa, which is
        a refusal and not a dry point — the analysis must not compute
        there rather than take u = 0.

    Raises:
        ValueError: for FEM_SEEPAGE, whose field is not data of this
            function.
    """
    if method == PorePressureType.NONE:
        return 0.0

    if method == PorePressureType.CONSTANT:
        return max(0.0, constant_u)

    if method == PorePressureType.RU_COEFFICIENT:
        if sigma_v is None:
            return 0.0
        sigma_v += gamma_w * ponded_depth
        return ru * sigma_v

    if method in (PorePressureType.WATER_TABLE, PorePressureType.PIEZO_LINE):
        if surface is None:
            return 0.0
        water_y = interp_y_on_polyline(surface, x)
        if water_y is None:
            return None
        h = water_y - y
        if h <= 0:
            return 0.0  # water below the point → suction → zero
        hu = choose_hu(surface, x, own_hu=own_hu, auto=auto_hu,
                       project_auto=project_auto_hu, default_hu=default_hu)
        return gamma_w * hu * h

    if method == PorePressureType.FEM_SEEPAGE:
        raise ValueError(
            "the finite-element pore pressure is a field, not a rule: "
            "interpolate it from the seepage result")

    return 0.0


def pore_pressure_for(
    method: PorePressureType,
    x: float,
    y: float,
    *,
    gamma_w: float = GAMMA_WATER_DEFAULT,
    grid: Optional[WaterPressureGrid] = None,
    grid_value_type: Optional[GridValueType] = None,
    use_grid: bool = True,
    water_table_y: Optional[float] = None,
    grid_zero_points: tuple = (),
    **material_water,
) -> Optional[float]:
    """u [kPa] at (x, y) for a material of ``method``: the grid where it
    governs (:func:`grid_governs`, :func:`grid_pore_pressure`), the
    material's own model elsewhere (:func:`material_pore_pressure`, which
    takes ``material_water`` and says what None means).

    ``water_table_y`` is the highest water table over ``x``, read only to
    clip the grid. ``grid_zero_points`` (OGR Core 0.2.32, D543): the water
    table's points for a grid that takes them as data
    (:func:`water_table_zero_points`); empty, the grid reads as before.
    """
    if grid_governs(grid_value_type, grid, use_grid, method):
        return grid_pore_pressure(grid, x, y, gamma_w, grid_value_type,
                                  water_table_y, grid_zero_points)
    return material_pore_pressure(method, x, y, gamma_w=gamma_w,
                                  **material_water)


# ----------------------------------------------------------------------
# Levels
# ----------------------------------------------------------------------
def _highest(surfaces: Iterable[Surface], types, x: float) -> Optional[float]:
    best: Optional[float] = None
    for btype, polyline in surfaces:
        if btype not in types:
            continue
        wy = interp_y_on_polyline(polyline, x)
        if wy is not None and (best is None or wy > best):
            best = wy
    return best


_WATER_TABLE_ONLY = (BoundaryType.WATER_TABLE,)


def water_table_level(surfaces: Iterable[Surface], x: float
                      ) -> Optional[float]:
    """The highest WATER TABLE of ``surfaces`` over ``x``, or None.

    The level that says whether a point is below the free water surface:
    for the saturated unit weight and for clipping the grid (criterion 2).
    Piezometric and drawdown lines are deliberately left out.
    """
    return _highest(surfaces, _WATER_TABLE_ONLY, x)


def water_table_zero_points(surfaces: Iterable[Surface], width: float
                            ) -> tuple:
    """The points ``(x, y)`` of value 0 that a grid with
    ``water_table_as_data`` adds to its data: the water table, sampled.

    OGR Core 0.2.32 (D543 of OGR Slip2D). Every vertex of every WATER TABLE
    of ``surfaces`` and, between two vertices, a point every ``width`` /
    ``WATER_TABLE_SAMPLES_PER_WIDTH`` (100) along the segment: a segment of
    length L is cut into ceil(L / step) equal parts. ``width`` is the width
    of the model (the program says what that is; in a project, the x extent
    of the external boundary). Piezometric and drawdown lines are left out,
    as in the clipping.

    Only the points on the HIGHEST water table over their x
    (:func:`water_table_level`) are kept: it is the one that clips the grid,
    and a lower one is not where u = 0. A point shared by two polylines is
    given once. Empty when there is no water table or ``width`` is not a
    finite number above 0.

    The sampling is the one measured against the reference's results
    (Slip2D's ``_auditoria/P11d/d543_freatico_tps.py``): one point every
    width / 100 reproduces the pore pressure of its problems 11 to 13 to
    about 0.03 kPa rms, where without the water table it was 0.3 to 5 kPa.
    """
    from .water_pressure_grid import WATER_TABLE_SAMPLES_PER_WIDTH
    surfaces = list(surfaces)
    try:
        width = float(width)
    except (TypeError, ValueError):
        return ()
    if not (width > 0.0) or not math.isfinite(width):
        return ()
    step = width / WATER_TABLE_SAMPLES_PER_WIDTH
    out: list = []
    seen: set = set()
    for btype, polyline in surfaces:
        if btype not in _WATER_TABLE_ONLY:
            continue
        vs = [(float(v.x), float(v.y)) for v in polyline.vertices]
        candidates: list = []
        for (x0, y0), (x1, y1) in zip(vs[:-1], vs[1:]):
            # The 1e-9 keeps a segment of exactly k steps at k parts when
            # its length divided by the step rounds a hair above k.
            m = max(1, math.ceil(math.hypot(x1 - x0, y1 - y0) / step - 1e-9))
            for k in range(m):
                candidates.append((x0 + (x1 - x0) * k / m,
                                   y0 + (y1 - y0) * k / m))
        if vs:
            candidates.append(vs[-1])
        for x, y in candidates:
            top = water_table_level(surfaces, x)
            if top is not None and y < top - 1e-9 * max(1.0, abs(top)):
                continue
            key = (round(x, 9), round(y, 9))
            if key in seen:
                continue
            seen.add(key)
            out.append((x, y))
    return tuple(out)


def ponded_water_level(surfaces: Iterable[Surface], x: float
                       ) -> Optional[float]:
    """The highest ponding surface of ``surfaces`` over ``x``, or None
    (criterion 3; the ponding types are :data:`PONDING_BOUNDARY_TYPES`).

    Whether it stands above the ground is the caller's to decide, with
    :func:`ponded_depth`. The level a finite-element seepage analysis
    prescribes is not here (``ponded_water.ponded_water_level_at``).
    """
    return _highest(surfaces, PONDING_BOUNDARY_TYPES, x)


def ponded_depth(level: Optional[float], ground_y: float) -> float:
    """Depth of ponded water over the ground: the level above it, 0 if the
    level is below the ground or there is none."""
    if level is None:
        return 0.0
    return max(0.0, level - ground_y)


# ----------------------------------------------------------------------
# Unit weight
# ----------------------------------------------------------------------
def band_below_water(water_table_y: Optional[float], y_lo: float,
                     y_hi: float) -> bool:
    """Is the band of soil [y_lo, y_hi] below the water table? Yes when the
    water table (:func:`water_table_level`) stands above its midpoint."""
    return water_table_y is not None and water_table_y > 0.5 * (y_lo + y_hi)


def band_unit_weight(unit_weight: float, sat_unit_weight: float,
                     use_sat_unit_weight: bool, y_lo: float, y_hi: float,
                     water_table_y: Optional[float]) -> float:
    """The unit weight a band of soil weighs with: saturated if it is below
    the water table (:func:`band_below_water`) and the material asks for
    it, natural otherwise (:func:`unit_weight_for`)."""
    return unit_weight_for(unit_weight, sat_unit_weight, use_sat_unit_weight,
                           band_below_water(water_table_y, y_lo, y_hi))
