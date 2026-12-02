"""Conditional slope diagnostic: does the outcome's linear dependence on a treatment, holding controls fixed,
differ between operating windows?

For each window it fits, by least squares,

    outcome = b0 + sum_k b_k * control_k + beta * treatment + e

and reports beta with a moving-block bootstrap interval. For each pair of windows it reports
beta_b - beta_a with an interval from independent block bootstraps of the two windows.

Generalises CausalTwin's cooling-slope check (temperature on coolant_flow given machine_load), but no variable
is fixed: treatment, outcome and controls come from the caller.

What a difference does NOT show. beta is a conditional association. It equals a causal effect only if the controls
block every confounding path between treatment and outcome in that window and the relationship is linear over the
range observed. A changed beta can also come from: confounding that differs between windows, a nonlinearity seen
over different treatment ranges, a different mix of operating conditions, or sensor saturation. The result lists
those checks it can make (range overlap, control shifts, curvature) and never states that a mechanism changed.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
from typing import Any

import numpy as np
import pandas as pd

from twinie.engine.estimation.block_length import politis_white_block_length, score_series

DIAGNOSTIC = "conditional_slope_v1"
INTERPRETATION = (
    "beta is the change in the outcome per unit of the treatment with the controls held fixed, estimated by linear "
    "least squares within each window. It is an association conditional on the controls. A difference between "
    "windows is evidence that the relationship differs, not proof that a physical mechanism changed: confounding "
    "not blocked by the controls, nonlinearity over different treatment ranges, a different operating mix, or "
    "sensor saturation can produce the same pattern.")


@dataclass(frozen=True)
class ConditionalSlopeConfig:
    treatment: str
    outcome: str
    controls: tuple[str, ...] = ()
    n_bootstrap: int = 500
    confidence: float = 0.95
    # None: Politis-White length from the slope's score series, per window (as the effect estimator's "auto" rule).
    block_length: int | None = None
    min_rows: int = 200
    min_blocks: int = 10  # a window must hold this many bootstrap blocks, or its interval is not trusted
    # beta is unstable when the treatment's variation left after the controls is below this share of its own SD.
    min_residual_variation: float = 0.05
    max_relative_bootstrap_sd: float = 1.0  # unstable when the bootstrap SD exceeds |beta| times this...
    min_abs_beta_for_relative_check: float = 1e-9  # ...unless beta is essentially zero
    seed: int = 0

    def __post_init__(self) -> None:
        if not self.treatment or not self.outcome:
            raise ValueError("treatment and outcome are required.")
        names = (self.treatment, self.outcome, *self.controls)
        if len(set(names)) != len(names):
            raise ValueError("treatment, outcome and controls must be distinct variables.")
        if not 50 <= self.n_bootstrap <= 5000:
            raise ValueError("n_bootstrap must be between 50 and 5000.")
        if not 0.5 < self.confidence < 1:
            raise ValueError("confidence must be in (0.5, 1).")
        if self.block_length is not None and self.block_length < 1:
            raise ValueError("block_length must be a positive integer.")
        if self.min_rows < 10:
            raise ValueError("min_rows must be at least 10.")


@dataclass
class WindowSlope:
    label: str
    status: str  # OK | INSUFFICIENT_DATA | UNSTABLE
    n_rows: int
    beta: float | None = None
    ci: tuple[float, float] | None = None
    bootstrap_sd: float | None = None
    block_length: int | None = None
    r_squared: float | None = None
    residual_variation: float | None = None  # SD of treatment given controls / SD of treatment
    curvature_r2_gain: float | None = None  # R^2 gained by adding treatment^2: a crude nonlinearity check
    treatment_range: tuple[float, float] | None = None  # 5th-95th percentile
    reasons: list[str] = field(default_factory=list)
    _draws: np.ndarray | None = field(default=None, repr=False)


def _design(df: pd.DataFrame, cfg: ConditionalSlopeConfig) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    z = df[list(cfg.controls)].to_numpy(dtype=np.float64) if cfg.controls else np.empty((len(df), 0))
    return df[cfg.treatment].to_numpy(dtype=np.float64), z, df[cfg.outcome].to_numpy(dtype=np.float64)


def _beta(x: np.ndarray, z: np.ndarray, y: np.ndarray) -> float:
    a = np.column_stack([np.ones(len(x)), z, x])
    return float(np.linalg.lstsq(a, y, rcond=None)[0][-1])


def _block_indices(rng: np.random.Generator, n: int, block: int) -> np.ndarray:
    starts = rng.integers(0, n - block + 1, size=math.ceil(n / block))
    return (starts[:, None] + np.arange(block)[None, :]).ravel()[:n]


def _fit_window(label: str, df: pd.DataFrame, cfg: ConditionalSlopeConfig, rng: np.random.Generator) -> WindowSlope:
    cols = [cfg.treatment, cfg.outcome, *cfg.controls]
    clean = df[cols].apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    out = WindowSlope(label=label, status="OK", n_rows=int(len(clean)))
    if len(clean) < max(cfg.min_rows, len(cols) + 2):
        out.status = "INSUFFICIENT_DATA"
        out.reasons.append(f"{len(clean)} complete rows; at least {cfg.min_rows} are required.")
        return out
    x, z, y = _design(clean, cfg)
    sd_x = float(np.std(x))
    if sd_x == 0.0:
        out.status = "INSUFFICIENT_DATA"
        out.reasons.append(f"{cfg.treatment} does not vary in this window.")
        return out
    n = len(x)
    zd = np.column_stack([np.ones(n), z])
    x_res = x - zd @ np.linalg.lstsq(zd, x, rcond=None)[0]
    out.residual_variation = float(np.std(x_res) / sd_x)
    a = np.column_stack([zd, x])
    coef, *_ = np.linalg.lstsq(a, y, rcond=None)
    resid = y - a @ coef
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    out.beta = float(coef[-1])
    out.r_squared = 1.0 - float(resid @ resid) / ss_tot if ss_tot > 0 else None
    xs = (x - x.mean()) / sd_x
    a2 = np.column_stack([a, xs ** 2])
    resid2 = y - a2 @ np.linalg.lstsq(a2, y, rcond=None)[0]
    out.curvature_r2_gain = (float(resid @ resid) - float(resid2 @ resid2)) / ss_tot if ss_tot > 0 else None
    lo, hi = np.percentile(x, [5, 95])
    out.treatment_range = (float(lo), float(hi))

    block = cfg.block_length or max(1, int(round(politis_white_block_length(score_series(x, z, y)))))
    out.block_length = int(block)
    if n // block < cfg.min_blocks:
        out.status = "INSUFFICIENT_DATA"
        out.reasons.append(f"Autocorrelation needs blocks of {block} rows; {n} rows give fewer than "
                           f"{cfg.min_blocks} blocks, too few for a bootstrap interval.")
        return out
    draws = np.empty(cfg.n_bootstrap)
    for b in range(cfg.n_bootstrap):
        idx = _block_indices(rng, n, block)
        draws[b] = _beta(x[idx], z[idx], y[idx])
    alpha = 1.0 - cfg.confidence
    out._draws = draws
    out.bootstrap_sd = float(np.std(draws, ddof=1))
    out.ci = (float(np.quantile(draws, alpha / 2)), float(np.quantile(draws, 1 - alpha / 2)))
    if out.residual_variation < cfg.min_residual_variation:
        out.status = "UNSTABLE"
        out.reasons.append(f"Only {out.residual_variation:.1%} of {cfg.treatment}'s variation is left once the "
                           "controls are held fixed; beta rests on very little independent variation.")
    if (abs(out.beta) > cfg.min_abs_beta_for_relative_check
            and out.bootstrap_sd > cfg.max_relative_bootstrap_sd * abs(out.beta)):
        out.status = "UNSTABLE"
        out.reasons.append(f"Bootstrap SD {out.bootstrap_sd:.3g} exceeds |beta| = {abs(out.beta):.3g}.")
    return out


def _overlap(a: tuple[float, float] | None, b: tuple[float, float] | None) -> float | None:
    if a is None or b is None:
        return None
    union = max(a[1], b[1]) - min(a[0], b[0])
    return max(0.0, min(a[1], b[1]) - max(a[0], b[0])) / union if union > 0 else 1.0


def conditional_slope(windows: list[tuple[str, pd.DataFrame]], config: ConditionalSlopeConfig) -> dict[str, Any]:
    """Fit beta in each labelled window and compare every later window with the first (the reference)."""
    if len(windows) < 1:
        raise ValueError("At least one window is required.")
    labels = [w[0] for w in windows]
    if len(set(labels)) != len(labels):
        raise ValueError("Window labels must be unique.")
    needed = {config.treatment, config.outcome, *config.controls}
    for label, df in windows:
        missing = sorted(needed - set(map(str, df.columns)))
        if missing:
            raise ValueError(f"Window {label!r} is missing column(s) {missing}.")
    rng = np.random.default_rng(config.seed)
    fits = [_fit_window(label, df, config, rng) for label, df in windows]
    alpha = 1.0 - config.confidence
    ref = fits[0]
    comparisons = []
    for f in fits[1:]:
        comp: dict[str, Any] = {"reference": ref.label, "window": f.label, "difference": None, "ci": None,
                                "verdict": "inconclusive", "warnings": []}
        if ref.status != "OK" or f.status != "OK":
            comp["warnings"].append("At least one window has no reliable slope; the difference is not assessed.")
        else:
            diff = f._draws - ref._draws  # independent bootstraps of two disjoint windows
            comp["difference"] = f.beta - ref.beta
            comp["ci"] = [float(np.quantile(diff, alpha / 2)), float(np.quantile(diff, 1 - alpha / 2))]
            comp["verdict"] = ("slope_differs" if comp["ci"][0] > 0 or comp["ci"][1] < 0
                               else "no_detectable_difference")
        overlap = _overlap(ref.treatment_range, f.treatment_range)
        comp["treatment_range_overlap"] = overlap
        if overlap is not None and overlap < 0.5:
            comp["warnings"].append(f"The windows cover different {config.treatment} ranges (overlap {overlap:.0%}); "
                                    "a nonlinear relationship alone could produce different slopes.")
        shifts = {}
        for c in config.controls:
            a = pd.to_numeric(windows[0][1][c], errors="coerce").dropna()
            b = pd.to_numeric(dict(windows)[f.label][c], errors="coerce").dropna()
            pooled = math.sqrt((a.var() + b.var()) / 2) if len(a) > 1 and len(b) > 1 else 0.0
            if pooled > 0:
                shifts[c] = float((b.mean() - a.mean()) / pooled)
        comp["control_mean_shift_sd"] = shifts
        moved = [c for c, s in shifts.items() if abs(s) > 1.0]
        if moved:
            comp["warnings"].append(f"Operating mix changed: {moved} shifted by more than 1 SD between windows.")
        if any((w.curvature_r2_gain or 0) > 0.01 for w in (ref, f)):
            comp["warnings"].append(f"Adding {config.treatment}^2 raises R^2 by more than 0.01 in at least one "
                                    "window; the linear slope summarises a curved relationship.")
        comparisons.append(comp)

    def view(w: WindowSlope) -> dict[str, Any]:
        d = asdict(w)
        d.pop("_draws")
        return d

    return {"diagnostic": DIAGNOSTIC, "config": asdict(config), "model": (
                f"{config.outcome} = b0 + " + "".join(f"b*{c} + " for c in config.controls)
                + f"beta*{config.treatment} + e"),
            "windows": [view(w) for w in fits], "comparisons": comparisons,
            "status": ("OK" if all(w.status == "OK" for w in fits) else
                       "INSUFFICIENT_DATA" if any(w.status == "INSUFFICIENT_DATA" for w in fits) else "UNSTABLE"),
            "interpretation": INTERPRETATION,
            "assumptions": [
                "The controls block every confounding path between treatment and outcome within each window.",
                "The relationship is linear in the treatment over the range observed in each window.",
                "Rows within a window may be autocorrelated; the moving-block bootstrap assumes blocks of the "
                "chosen length capture that dependence.",
                "The two windows are disjoint in time, so their bootstraps are drawn independently."]}
