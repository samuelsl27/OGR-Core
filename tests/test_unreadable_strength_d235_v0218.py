# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Samuel Sáez López — Universidad Politécnica de Cartagena
"""
v0.2.18 — ``local_c_phi`` tells an infinite strength from one it cannot
read (OGR Slip2D, its D235; the owner's decision of 2026-12-03, option A).

Until v0.2.17 any τ that was not finite gave ``(1e12, 0)``, the
linearisation of Infinite Strength: ``math.isfinite`` is False for +∞, −∞
and NaN alike. A model that returned NaN read as rigid rock (Bishop 2.787e10
as a valid factor, in Slip2D's lens, against 1.5511 with Mohr-Coulomb).

Invariants:

* +∞ is Infinite Strength: ``(1e12, 0.0)``, exactly as before, at σ'ₙ and
  at a step of the secant;
* NaN or −∞, at σ'ₙ or at either step of the secant (beside a +∞ too),
  raises ``UnreadableStrengthError``, a ``ValueError``, with the material,
  the model's ``MODEL_ID``, the stress read, τ and its class, and a coded
  English message;
* a NaN or infinite analytical tangent is set aside for the secant: the
  result is the one of the same model without a tangent (it was tan φ = 0
  for NaN, ``max(0.0, nan)``);
* a Mohr-Coulomb envelope is its own straight line, c and tan φ (an
  identity of the linearisation, not a capture).

The models of the test are NOT registered: registering one would leak into
the registry (rule 5).
"""
from __future__ import annotations

import math
import pickle
from types import SimpleNamespace

import pytest

_NAN, _INF = float("nan"), float("inf")
_SN = 100.0


def _model(tau_fn, tangent=None):
    """An unregistered model whose τ is ``tau_fn(σ)``."""
    from ogr_core.materials.strength_model import (FactoredStrength,
                                                   StrengthModel)

    class Probe(StrengthModel):
        MODEL_ID = "probe_d235"
        DISPLAY_NAME = "Probe"
        PARAMETERS = {}

        def shear_strength(self, sigma_n_eff):
            return tau_fn(sigma_n_eff)

        def design_factored(self, factors):
            return FactoredStrength(self, {}, "—")

    if tangent is not None:
        Probe.tangent_slope = lambda self, s: tangent(s)
    return Probe()


def _material(strength):
    from ogr_core.materials import Material
    return Material("Lens", strength)


def _read(strength, sn=_SN):
    from ogr_core.materials.strength_model import local_c_phi
    return local_c_phi(SimpleNamespace(suction_cohesion=0.0),
                       _material(strength), sn)


def _error(strength, sn=_SN):
    from ogr_core.materials.strength_model import UnreadableStrengthError
    try:
        _read(strength, sn)
    except UnreadableStrengthError as exc:
        return exc
    raise AssertionError("no UnreadableStrengthError")


class TestInfiniteIsStillRock:
    def test_infinite_strength(self):
        from ogr_core.materials import InfiniteStrength
        assert _read(InfiniteStrength()) == (1e12, 0.0)

    def test_plus_infinity_of_any_model(self):
        assert _read(_model(lambda s: _INF)) == (1e12, 0.0)

    def test_plus_infinity_at_a_step_of_the_secant(self):
        step = _model(lambda s: _INF if s > _SN else 10.0)
        assert _read(step) == (1e12, 0.0)
        # the one-sided secant near zero
        assert _read(_model(lambda s: _INF if s > 0.0 else 1.0),
                     sn=0.0) == (1e12, 0.0)


class TestUnreadableRaises:
    def test_nan(self):
        e = _error(_model(lambda s: _NAN))
        assert isinstance(e, ValueError)
        assert e.tau_class == "nan" and math.isnan(e.tau)
        assert e.sigma_n == _SN
        assert e.model_id == "probe_d235"
        assert e.material_name == "Lens"
        assert e.material.name == "Lens"

    def test_minus_infinity(self):
        e = _error(_model(lambda s: -_INF))
        assert e.tau_class == "-inf" and e.tau == -_INF

    def test_nan_at_a_step_of_the_secant(self):
        e = _error(_model(lambda s: _NAN if s < _SN else 10.0))
        assert e.tau_class == "nan"
        assert e.sigma_n < _SN          # the stress it was read at

    def test_nan_beside_plus_infinity(self):
        e = _error(_model(lambda s: _NAN if s < _SN
                          else (_INF if s > _SN else 10.0)))
        assert e.tau_class == "nan"

    def test_nan_at_the_one_sided_step(self):
        e = _error(_model(lambda s: _NAN if s > 0.0 else 1.0), sn=0.0)
        assert e.sigma_n > 0.0

    def test_the_message(self):
        from ogr_core.materials.messages import (STRENGTH_MESSAGES,
                                                 UNREADABLE_STRENGTH)
        from ogr_core.messages import render
        e = _error(_model(lambda s: _NAN))
        assert e.code == UNREADABLE_STRENGTH in STRENGTH_MESSAGES
        assert e.message.code == UNREADABLE_STRENGTH
        assert str(e) == str(e.message)
        assert "'Lens'" in str(e) and "probe_d235" in str(e)
        assert "nan" in str(e) and "100 kPa" in str(e)
        assert render(STRENGTH_MESSAGES, e.code, e.values, str(e)) == str(e)

    def test_it_pickles(self):
        e = _error(_model(lambda s: -_INF))
        # the material of a test model does not pickle (a local class);
        # the error does with a plain one
        from ogr_core.materials import MohrCoulomb
        from ogr_core.materials.strength_model import UnreadableStrengthError
        plain = UnreadableStrengthError(_material(MohrCoulomb()), e.model_id,
                                        e.sigma_n, e.tau)
        back = pickle.loads(pickle.dumps(plain))
        assert type(back) is UnreadableStrengthError
        assert (back.model_id, back.sigma_n, back.tau_class,
                back.material_name, str(back)) == (
            plain.model_id, plain.sigma_n, plain.tau_class,
            plain.material_name, str(plain))


class TestTheTangent:
    def _line(self, tangent=None):
        return _model(lambda s: 10.0 + 0.5 * s, tangent)

    def test_a_nan_tangent_is_the_secant(self):
        # (c, 0.0): tan φ = max(0.0, nan) = 0 until v0.2.17
        assert _read(self._line(lambda s: _NAN)) == _read(self._line())
        c, t = _read(self._line(lambda s: _NAN))
        assert t == pytest.approx(0.5, rel=1e-6)
        assert c == pytest.approx(10.0, rel=1e-6)

    def test_an_infinite_tangent_is_the_secant(self):
        # (0, ∞) until v0.2.17
        assert _read(self._line(lambda s: _INF)) == _read(self._line())

    def test_a_finite_tangent_is_used(self):
        c, t = _read(self._line(lambda s: 0.5))
        assert (c, t) == (10.0 + 0.5 * _SN - _SN * 0.5, 0.5)


class TestMohrCoulombIsItsLine:
    def test_c_and_tan_phi(self):
        from ogr_core.materials import MohrCoulomb
        c, t = _read(MohrCoulomb(cohesion=12.0, friction_angle=30.0))
        assert t == pytest.approx(math.tan(math.radians(30.0)), rel=1e-12)
        assert c == pytest.approx(12.0, rel=1e-12)
