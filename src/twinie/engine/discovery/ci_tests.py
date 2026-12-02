"""Power-aware partial-correlation test for near-deterministic telemetry.

Why: when a conditioning set Z contains a near-copy of X (or Y), the residual of X given Z has almost
no variance, so a test of X _||_ Y | Z cannot detect even a large causal coefficient. Standard
constraint-based search reads the resulting large p-value as independence and deletes the edge
(a practical faithfulness violation). This test refuses to conclude independence unless it had
power to detect a standardised partial coefficient of ``min_detectable_effect``; underpowered tests
return p = 0 ("dependent"), so the adjacency is kept and FCI must find a better-powered separating
set. Keeping an edge is the conservative direction: it adds possible paths and uncertainty, and
identification abstains more, rather than asserting an absence of effect the data cannot support.

The p-value itself is the Fisher-Z test of the partial correlation, with the sample size replaced by
a Bartlett effective sample size computed from the autocorrelation of both residual series, so that
slowly varying series (setpoint plateaus) do not look more informative than they are.
Rows must be in time order for the autocorrelation correction to mean anything.
"""
from __future__ import annotations

from math import log, sqrt

import numpy as np
from causallearn.utils.cit import CIT_Base, register_ci_test
from scipy.stats import norm

FISHERZ_POWER = "fisherz_power"
_POWER_Z = float(norm.ppf(0.8))  # 80% power


def _autocorrelation(r: np.ndarray, max_lag: int) -> np.ndarray:
    r = r - r.mean()
    n = len(r)
    f = np.fft.rfft(r, 2 * n)
    a = np.fft.irfft(f * np.conj(f))[: max_lag + 1]
    return a / a[0] if a[0] > 0 else np.zeros(max_lag + 1)


def bartlett_effective_n(x: np.ndarray, y: np.ndarray, max_lag: int) -> float:
    """n / (1 + 2 sum_k rho_x(k) rho_y(k)), clipped to [1, n] (Bartlett 1935; Pyper & Peterman 1998)."""
    n = len(x)
    k = min(max_lag, n // 4)
    if k < 1:
        return float(n)
    infl = 1.0 + 2.0 * float(np.sum(_autocorrelation(x, k)[1:] * _autocorrelation(y, k)[1:]))
    return float(min(n, max(1.0, n / infl))) if infl > 0 else float(n)


class PowerAwareFisherZ(CIT_Base):
    """causal-learn CI test; configure through ``DiscoveryConfig`` rather than directly."""

    def __init__(self, data: np.ndarray, significance: float = 0.05, min_detectable_effect: float = 0.05,
                 effective_sample_size: bool = True, max_lag: int = 500, **kwargs) -> None:
        super().__init__(data, **kwargs)
        self.method = FISHERZ_POWER
        self.assert_input_data_is_valid()
        sd = data.std(axis=0)
        if np.any(sd <= 0):
            raise ValueError("Constant column in discovery data; the partial-correlation test is undefined.")
        self._d = (data - data.mean(axis=0)) / sd
        self._crit = float(norm.ppf(1 - significance / 2)) + _POWER_Z
        self._delta = float(min_detectable_effect)
        self._ess = bool(effective_sample_size)
        self._max_lag = int(max_lag)
        self.underpowered = 0  # diagnostics: number of tests that refused to conclude independence

    def __call__(self, X, Y, condition_set=None) -> float:
        Xs, Ys, cs, key = self.get_formatted_XYZ_and_cachekey(X, Y, condition_set)
        if key in self.pvalue_cache:
            return self.pvalue_cache[key]
        x, y = self._d[:, Xs[0]], self._d[:, Ys[0]]
        if cs:
            z = np.column_stack([np.ones(len(x)), self._d[:, cs]])
            x = x - z @ np.linalg.lstsq(z, x, rcond=None)[0]
            y = y - z @ np.linalg.lstsq(z, y, rcond=None)[0]
        sx, sy = float(x.std()), float(y.std())  # = sqrt(1 - R^2 given Z), data standardised
        n_eff = bartlett_effective_n(x, y, self._max_lag) if self._ess else float(len(x))
        dof = max(n_eff - len(cs) - 3, 1.0)
        if sx <= 1e-12 or sy <= 1e-12:
            p = 0.0  # exactly determined by Z: independence is undecidable
            self.underpowered += 1
        # Smallest standardised partial coefficient (either direction) detectable at 80% power.
        elif self._crit * max(sy / sx, sx / sy) / sqrt(dof) > self._delta:
            p = 0.0
            self.underpowered += 1
        else:
            r = float(np.dot(x, y) / (sqrt(float(np.dot(x, x)) * float(np.dot(y, y)))))
            r = min(max(r, -1 + 1e-12), 1 - 1e-12)
            p = float(2 * (1 - norm.cdf(sqrt(dof) * abs(0.5 * log((1 + r) / (1 - r))))))
        self.pvalue_cache[key] = p
        return p


register_ci_test(FISHERZ_POWER, PowerAwareFisherZ)
