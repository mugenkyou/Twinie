"""Data-driven block length for the moving-block bootstrap.

Politis & White (2004), with the correction of Patton, Politis & White (2009), applied to the
estimator's score series psi_t = x_resid_t * y_resid_t (the summand of the OLS slope's numerator).
The block must span the dependence of psi, not of x or y alone: an autocorrelated treatment with
iid outcome errors gives an (almost) uncorrelated psi and needs no long blocks.
"""
from __future__ import annotations

import math

import numpy as np


def _flat_top(t: np.ndarray) -> np.ndarray:
    a = np.abs(t)
    return np.where(a <= 0.5, 1.0, np.where(a <= 1.0, 2.0 * (1.0 - a), 0.0))


def politis_white_block_length(series: np.ndarray) -> float:
    """Optimal moving/circular block length (real-valued, >= 1) for the mean of ``series``."""
    s = np.asarray(series, dtype=np.float64)
    n = len(s)
    if n < 10:
        return 1.0
    s = s - s.mean()
    var = float(np.dot(s, s) / n)
    if var <= 0.0:
        return 1.0
    k_n = max(5, math.ceil(math.log10(n)))
    m_max = min(math.ceil(math.sqrt(n)) + k_n, n - 1)
    f = np.fft.rfft(s, 2 * n)
    acov = np.fft.irfft(f * np.conj(f))[: m_max + 1] / n
    rho = acov / acov[0]
    crit = 2.0 * math.sqrt(math.log10(n) / n)
    # Smallest lag after which k_n consecutive autocorrelations are insignificant.
    m_hat = m_max
    for m in range(0, m_max - k_n + 1):
        if np.all(np.abs(rho[m + 1 : m + 1 + k_n]) < crit):
            m_hat = m
            break
    big_m = min(2 * max(m_hat, 1), m_max)
    k = np.arange(1, big_m + 1)
    lam = _flat_top(k / big_m)
    g = 2.0 * float(np.sum(lam * k * acov[1 : big_m + 1]))
    g0 = float(acov[0] + 2.0 * np.sum(lam * acov[1 : big_m + 1]))
    d = (4.0 / 3.0) * g0 * g0
    if d <= 0.0 or g == 0.0:
        return 1.0
    b = (2.0 * g * g / d) ** (1.0 / 3.0) * n ** (1.0 / 3.0)
    return float(min(max(b, 1.0), 3.0 * math.sqrt(n), n / 3.0))


def score_series(x: np.ndarray, z: np.ndarray, y: np.ndarray) -> np.ndarray:
    """psi_t = (x residualised on [1, z]) * (y residualised on [1, x, z]), by linear least squares."""
    n = len(x)
    zd = np.hstack([np.ones((n, 1)), z]) if z.size else np.ones((n, 1))
    x_res = x - zd @ np.linalg.lstsq(zd, x, rcond=None)[0]
    full = np.hstack([zd, x[:, None]])
    y_res = y - full @ np.linalg.lstsq(full, y, rcond=None)[0]
    return x_res * y_res
