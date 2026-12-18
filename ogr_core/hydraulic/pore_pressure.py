# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
Pore-pressure computation at an arbitrary point in the model.

Implements the different pore-pressure models used by the LEM solver:
    - NONE              → u = 0
    - WATER_TABLE       → u = γw · h  (h = head above the point)
    - PIEZO_LINE        → u = γw · (piezo_elevation - point.y)
    - RU_COEFFICIENT    → u = Ru · σv  (σv = weight of the soil column)
    - CONSTANT          → u = constant

A project-level pore-pressure grid overrides all of these except the two
explicitly per-material ones (constant and Ru). When a water table is
defined alongside the grid it clips the result: u = 0 above it, the
interpolated value below. A piezometric line does not clip — that is the
third of the three differences between the two, the other two living in
``ponded_water``.

All returns are in kPa.

v0.2.23 — the rules are in ``water_rules``, on explicit data and without a
project, for a program with a model of its own (OGR FEM2D). This module
FINDS the data in the project — the surface a material is assigned to, the
soil column over the point, the finite-element field — and hands them to
those rules, with the same numbers to the last bit.

Author: Samuel Sáez López (UPCT)
"""
from __future__ import annotations

import math

from typing import Optional

from ..geometry import Boundary, BoundaryType, Vertex
from ..materials import Material, PorePressureType
from ..project import Project
from ..project.settings import GroundwaterMethod
from .water_rules import (
    GAMMA_WATER_DEFAULT,
    auto_hu,
    grid_governs,
    grid_pore_pressure,
    material_pore_pressure,
)
from .water_surfaces import (
    grid_zero_points_at,
    interp_y_on_polyline,
    resolve_water_surface,
    water_table_y_at,
)

#: v0.2.17 (D249 of OGR Slip2D) — the σv of the Ru model, u = ru·σv, is the
#: weight of the soil column above the point, band by band, as the slice
#: weighs (``ogr_core.loads.overburden._column_weight``): each band with the
#: unit weight of its own material, saturated below the water table and
#: natural above it. ru = u/(γ·z) with γ the TOTAL unit weight of the soil
#: (Bishop & Morgenstern 1960; Duncan, Wright & Brandon 2014, eqs. 7.14 and
#: A.12), and over several layers γ·z is the sum over the layers.
#:
#: Off, the code before it, bit for bit: the unit weight of the material at
#: the BASE (``gamma_at(True)``, so its saturated weight if it opts into
#: one, with or without a water table) times the whole depth. Measured by
#: Slip2D on its two-layer slope (Ru = 0.3 below, γ = 20): a top layer of
#: γ = 24 gave σv 1.2-16 % short of the column, and Bishop 3.1 % on the
#: unsafe side. For the A/B only.
RU_SIGMA_V_FROM_COLUMN = True

# The grid methods, as stored in the settings. Kept as a module constant so
# the guard below compares against the enum instead of loose string
# literals, which is how a renamed method would have failed silently.
_GRID_METHODS = (
    GroundwaterMethod.GRID_TOTAL_HEAD.value,
    GroundwaterMethod.GRID_PRESSURE_HEAD.value,
    GroundwaterMethod.GRID_PORE_PRESSURE.value,
)


# ----------------------------------------------------------------------
# Moved to ``water_surfaces`` in v0.1.62 — four packages imported this
# private name across package boundaries. Alias kept for those importers.
_interp_y_on_polyline = interp_y_on_polyline


# v0.2.23 — the rule is public in ``water_rules`` (asked for by OGR FEM2D).
# The private name stays for its importers.
_auto_hu_at = auto_hu


def _ru_column_sigma_v(
    project: Project,
    point: Vertex,
    ground_surface_y: float,
    fallback: Material,
) -> float:
    """The soil term of Ru's σv: the column weight over ``point`` (kPa).

    ``_column_weight`` finds the material of each band in the regions of
    the project. Where it finds none — a project with no material, or with
    materials and no region over the point: a direct call with a loose
    material, as a script or a test makes — it weighs nothing, and u would
    be 0 where it used to be ru·γ·z. There the column is ONE band of
    ``fallback`` (the material passed in), weighed with the same rule:
    saturated below the water table, natural above it.

    "Found none" is read as a zero weight over a positive depth: a column
    of soil weighs, so zero means no band had a material. (A material of
    γ = 0 would also weigh zero; it is no soil, and the fallback is then
    the material passed in, as before.)
    """
    depth = ground_surface_y - point.y
    if depth <= 0.0:
        return 0.0
    if project.materials:
        # Deferred: ``overburden`` imports from ``hydraulic``.
        from ..loads.overburden import _column_weight
        total = _column_weight(project, point.x, point.y,
                               ground_surface_y, 1.0)[0]
        if total != 0.0:
            return total
    wt_y = water_table_y_at(project, point.x)
    if wt_y is None or wt_y <= point.y:
        return fallback.gamma_at(False) * depth
    if wt_y >= ground_surface_y:
        return fallback.gamma_at(True) * depth
    return (fallback.gamma_at(False) * (ground_surface_y - wt_y)
            + fallback.gamma_at(True) * (wt_y - point.y))


# ----------------------------------------------------------------------
def pore_pressure_at(
    project: Project,
    point: Vertex,
    material: Optional[Material],
    ground_surface_y: Optional[float] = None,
    weight_factor: float = 1.0,
    weight_material: Optional[Material] = None,
) -> float:
    """Compute pore pressure u [kPa] at `point` for `material`.

    Args:
        project: the parent project (provides water surfaces).
        point: location where u is sought.
        material: the material containing that point (None → 0).
        ground_surface_y: y-coordinate of the ground above `point`;
            required only for the Ru model.
        weight_factor: v0.1.244 (D226c) — the permanent-action factor the
            weight of the soil above `point` took in a design-standard
            analysis. Ru reads that weight (u = ru·σv), so its soil term is
            multiplied by it; the ponded water is not soil and is not.
            Nothing else here reads a weight. 1.0 changes nothing.
        weight_material: v0.1.247 (D230) — the material whose unit weight
            Ru's σv is computed with, when it is not ``material``: a
            Generalized Anisotropic slice takes the water of a linked
            material and keeps its own weight. None means ``material``.
            v0.2.17 (D249 of OGR Slip2D) — with
            :data:`RU_SIGMA_V_FROM_COLUMN` on, the Ru branch no longer
            reads it: σv is the weight of the soil column, and each band
            of it, the bottom one included, weighs with the material of
            its region — for that slice the anisotropic material itself,
            which is what this argument carried. It is read only when the
            project has no material for the column to find (see
            ``_ru_column_sigma_v``) and with the switch off. Kept because
            the slicer of OGR Slip2D passes it.

    Returns:
        Pore pressure in kPa (always ≥ 0; suction is clamped to zero).
    """
    if material is None:
        return 0.0

    gw_settings = project.settings.groundwater
    gamma_w = gw_settings.pore_fluid_unit_weight
    ppt = material.pore_pressure

    # v0.1.23 — Water Pressure Grid (Phase 0 of the groundwater plan).
    # When the project-level groundwater method is one of the GRID_*
    # types and a grid is defined, the grid governs the pore pressure
    # by default for every material — including those left at the NONE
    # default — mirroring the reference behaviour where selecting a
    # grid method makes the grid the global water source. Materials
    # with an explicit per-material override (CONSTANT or RU) keep it.
    #
    # v0.1.72 — ``use_grid`` is the documented way out of that default:
    # switching the grid off for one material hands it back to its own
    # water parameters, which is why this falls THROUGH to the chain below
    # rather than returning zero. A material left at NONE still ends up at
    # u = 0, so the reference behaviour is reproduced without a project
    # that merely changed method losing the water surface it had assigned.
    #
    # v0.2.23 — the rule is ``water_rules.grid_governs``; the clipping by
    # the water table (v0.1.62, the third documented difference between a
    # water table and a piezometric line), ``water_rules.grid_pore_pressure``.
    _gw_method = gw_settings.method
    if _gw_method in _GRID_METHODS:
        # v0.1.202 — the method says what the values are.
        from .water_pressure_grid import value_type_for_method
        value_type = value_type_for_method(_gw_method)
        grid = getattr(project, "water_pressure_grid", None)
        if grid_governs(value_type, grid, getattr(material, "use_grid", True),
                        ppt):
            # OGR Core 0.2.32 (D543 of OGR Slip2D) -- the water table as
            # data of the grid, sampled only for a grid that takes it.
            zero_points = (grid_zero_points_at(project)
                           if grid.takes_water_table(value_type) else ())
            return grid_pore_pressure(grid, point.x, point.y, gamma_w,
                                      value_type,
                                      water_table_y_at(project, point.x),
                                      zero_points)

    if ppt == PorePressureType.NONE:
        return 0.0

    if ppt == PorePressureType.CONSTANT:
        return material_pore_pressure(ppt, point.x, point.y,
                                      constant_u=material.constant_u)

    if ppt == PorePressureType.RU_COEFFICIENT:
        if ground_surface_y is None:
            return 0.0
        depth = max(0.0, ground_surface_y - point.y)
        # u = ru · σ_v, with σ_v the vertical earth pressure over the
        # point. v0.1.60 — the soil term goes through ``gamma_at`` rather
        # than reading ``sat_unit_weight`` directly so that a material
        # which has NOT opted into a saturated unit weight cannot have
        # that unused number change its pore pressure through a back door.
        if RU_SIGMA_V_FROM_COLUMN:
            sigma_v = _ru_column_sigma_v(project, point, ground_surface_y,
                                         weight_material or material)
        else:
            sigma_v = (weight_material or material).gamma_at(True) * depth
        if weight_factor != 1.0:
            sigma_v *= weight_factor
        # v0.1.61 — the vertical earth pressure INCLUDES the weight of any
        # ponded water standing above the point, as the reference states
        # for this model. It does NOT include external loads (line,
        # distributed or seismic), which is why the surcharge is absent.
        # ``water_rules.material_pore_pressure`` adds it.
        from .ponded_water import ponded_depth_at

        return material_pore_pressure(
            ppt, point.x, point.y, gamma_w=gamma_w, ru=material.ru,
            sigma_v=sigma_v,
            ponded_depth=ponded_depth_at(project, point.x, ground_surface_y))

    if ppt in (PorePressureType.WATER_TABLE, PorePressureType.PIEZO_LINE):
        # The surface the material was assigned to, falling back to the
        # first of its type. See ``water_surfaces.resolve_water_surface``
        # for why that fallback is a convenience and not a model decision.
        target_type = (
            BoundaryType.WATER_TABLE
            if ppt == PorePressureType.WATER_TABLE
            else BoundaryType.PIEZOMETRIC
        )
        water_boundary: Optional[Boundary] = resolve_water_surface(
            project, material.water_surface_id, target_type)

        if water_boundary is None:
            return 0.0

        # v0.1.7 — Hu coefficient: the material's own, the project's
        # default, or automatic if the material or the project asks for it
        # (``water_rules.choose_hu``).
        #
        # v0.1.69 — the B-bar drawdown excess used to be added here, and
        # this was the wrong place for it in three separate ways. This
        # function knows neither the ground surface above the point (so
        # Δσ_v came out as the gap between the two water surfaces instead
        # of the ponded column actually removed) nor the ponding load (so
        # the reservoir kept loading the slope after being emptied); and
        # the ``h <= 0`` short circuit returns before ever reaching it, so
        # no excess survived above the lower level. It now lives in
        # ``ogr_slip2d.rapid_drawdown.BBarDrawdownMethod``, which has the
        # slice — and therefore the ground surface — in hand.
        u = material_pore_pressure(
            ppt, point.x, point.y, gamma_w=gamma_w,
            surface=water_boundary.polyline, own_hu=material.hu,
            auto_hu=material.auto_hu, project_auto_hu=gw_settings.auto_hu,
            default_hu=gw_settings.default_hu)
        # A surface that stops short of x answers None there. This function
        # has always answered 0 — the slicer asks
        # ``water_surfaces.water_surface_defined_at`` for the refusal.
        return 0.0 if u is None else u

    # v0.1.28 — FEM_SEEPAGE: interpolate the pore pressure from the
    # converged seepage field. The result is stored on the project by
    # the groundwater run; the T3 shape functions give the value at the
    # slice base midpoint (Mesh.interpolate is exact for linear fields).
    # Negative values (matric suction) are returned AS IS here — the
    # unsaturated policy (phi_b / air entry value) is applied by the
    # slicer, so it stays in one place for all LEM methods.
    if ppt == PorePressureType.FEM_SEEPAGE:
        mesh = getattr(project, "fem_mesh", None)
        result = getattr(project, "seepage_result", None)
        if mesh is None or result is None:
            return 0.0
        vals = getattr(result, "pore_pressure", None)
        if not vals:
            return 0.0
        u = mesh.interpolate(vals, point.x, point.y)
        if u is None or not math.isfinite(u):
            # Outside the mesh (e.g. a slice base just off the domain):
            # fall back to dry rather than to a wrong extrapolation.
            return 0.0
        return u

    return 0.0
