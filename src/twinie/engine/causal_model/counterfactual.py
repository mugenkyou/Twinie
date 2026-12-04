"""Observed-row counterfactual for an explicitly assumed additive mechanism."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from twinie.engine.evidence import EvidenceClass

MODEL_VERSION = "additive-outcome-v2"
ASSUMPTIONS = (
    "The identified adjustment variables are pre-treatment and valid inputs to this outcome mechanism.",
    "The structural outcome is a fitted response plus one additive disturbance.",
    "The fitted response equation and the reference unit's disturbance stay invariant under the treatment change.",
    "Fitting rows are independent draws from the same regime.",
)
LIMITATIONS = (
    "This is a prediction for one observed row under a fitted structural model. Population causal effects require their own estimand and identification analysis.",
    "Held-out predictive fit and local support cannot establish structural validity, rule out hidden confounding, or verify disturbance invariance.",
    "The interval holds the selected form, preprocessing and knots fixed. It excludes model-selection uncertainty, functional-form bias and uncertainty about structural assumptions. When candidate fits are close, coverage can be substantially below 95%.",
)
UNCERTAINTY_INTERPRETATION = (
    "The 95% percentile pairs bootstrap estimates sampling uncertainty in the fitted outcome change for this row, "
    "conditional on one selected mechanism and independent fitting rows."
)


def fit_counterfactual(
    data: pd.DataFrame, estimate: dict[str, Any], reference_row: int, *,
    assumptions_confirmed: bool, implied_null: bool, identification_status: str,
) -> dict[str, Any]:
    """Use a registered estimate's exact contrast and support checks before fitting."""
    baseline, target_value = estimate["baseline_value"], estimate["target_value"]
    baseline = float(baseline) if baseline is not None and np.isfinite(baseline) else None
    target_value = float(target_value) if target_value is not None and np.isfinite(target_value) else None
    diagnostics: dict[str, Any] = {}
    result = {
        "model_version": MODEL_VERSION, "reference_row": reference_row,
        "treatment": estimate["treatment"], "outcome": estimate["outcome"],
        "baseline_value": baseline, "target_value": target_value,
        "adjustment_set": estimate["adjustment_set"], "assumptions": list(ASSUMPTIONS),
        "noise_handling": "Infer the additive residual from the reference row and hold it fixed under the intervention.",
        "estimand": "observed_row_counterfactual_outcome", "limitations": list(LIMITATIONS),
        "uncertainty_interpretation": UNCERTAINTY_INTERPRETATION, "diagnostics": diagnostics,
    }

    def abstain(reason: str) -> dict[str, Any]:
        return {**result, "evidence_class": EvidenceClass.UNSUPPORTED_EFFECT, "abstention_reason": reason}

    if not assumptions_confirmed:
        return abstain("Confirm the additive and invariant disturbance, valid pre-treatment adjustment, and independent rows within one regime.")
    if identification_status != "IDENTIFIED":
        return abstain(f"Formal identification did not pass (status {identification_status}).")
    if estimate["status"] != "ESTIMATED" or estimate.get("ci_lower") is None or estimate.get("ci_upper") is None:
        reasons = estimate.get("reasoning") if estimate["status"] != "ESTIMATED" else None
        reason = "The registered contrast lacks empirical support or a bootstrap interval."
        return abstain(f"{reason} {reasons[-1]}" if reasons else reason)
    if implied_null:
        return abstain("The identified graph has no possibly directed pathway for this treatment and outcome.")
    if estimate["outcome_type"] != "continuous":
        return abstain("The additive structural model supports continuous outcomes only.")
    if baseline is None or target_value is None or baseline == target_value:
        return abstain("The treatment contrast requires distinct finite baseline and target values.")
    if not 0 <= reference_row < len(data):
        return abstain("The reference row is outside the registered dataset.")

    columns = [estimate["treatment"], *estimate["adjustment_set"], estimate["outcome"]]
    if any(column not in data for column in columns):
        return abstain("The fitting dataset lacks required treatment, adjustment or outcome columns.")
    values = data[columns].to_numpy(dtype=float, na_value=np.nan)
    if not np.isfinite(values).all():
        return abstain("Required values must be finite. Missing values are not imputed.")
    reference = values[reference_row]
    if reference[0] != baseline:
        return abstain("The registered baseline must equal the reference row's observed treatment.")
    fitting = np.delete(values, reference_row, axis=0)
    if len(fitting) < max(100, 15 * len(columns)):
        return abstain("Too few independent rows for held-out validation and bootstrap fitting.")

    rng = np.random.default_rng(2026)
    order = rng.permutation(len(fitting))
    train_indices, holdout_indices = np.split(order, [int(0.8 * len(order))])
    train, holdout = fitting[train_indices], fitting[holdout_indices]
    x_mean, x_std = train[:, :-1].mean(axis=0), train[:, :-1].std(axis=0)
    target = reference[:-1].copy()
    target[0] = target_value
    endpoints = np.stack([reference[:-1], target])
    lower, upper = train[:, :-1].min(axis=0), train[:, :-1].max(axis=0)
    if not np.isfinite(x_std).all() or np.any(x_std <= 0):
        return abstain("The structural model requires finite, varying treatment and adjustment inputs.")
    if np.any(endpoints < lower) or np.any(endpoints > upper):
        return abstain("The reference or intervention is outside the model's training domain.")
    # Local support supplements the estimator's global overlap check. Require sampled
    # neighbors at both settings, including adjustment coordinates, in the training split.
    normalized_train = (train[:, :-1] - x_mean) / x_std
    neighbors = [int(np.sum(np.max(np.abs(normalized_train - (point - x_mean) / x_std), axis=1) <= 0.5))
                 for point in endpoints]
    diagnostics["local_support_counts"] = neighbors
    if min(neighbors) < 5:
        return abstain("The reference or intervention has fewer than five nearby training observations.")

    knots = np.unique(np.quantile(normalized_train[:, 0], [0.25, 0.5, 0.75]))

    def design(inputs: np.ndarray, form: str) -> np.ndarray:
        scaled = (inputs - x_mean) / x_std
        linear = np.column_stack((np.ones(len(inputs)), scaled))
        if form == "additive_hinges":
            return np.column_stack((linear, np.maximum(scaled[:, [0]] - knots, 0)))
        if form == "additive_quadratic":
            return np.column_stack((linear, scaled[:, 0] ** 2))
        return linear

    def fit(matrix: np.ndarray, outcome: np.ndarray) -> np.ndarray:
        coefficients, _, rank, singular = np.linalg.lstsq(matrix, outcome, rcond=None)
        if rank != matrix.shape[1] or singular[-1] < singular[0] * 1e-8:
            raise ValueError("Rank-deficient or ill-conditioned outcome regression.")
        return coefficients

    y_train, y_holdout = train[:, -1], holdout[:, -1]
    baseline_rmse = float(np.sqrt(np.mean((y_holdout - y_train.mean()) ** 2)))
    scores: dict[str, float | None] = {}
    fit_failures: dict[str, str] = {}
    forms = {"linear": "additive_linear", "hinge": "additive_hinges", "quadratic": "additive_quadratic"}
    for name, form in forms.items():
        try:
            coefficients = fit(design(train[:, :-1], form), y_train)
            error = y_holdout - design(holdout[:, :-1], form) @ coefficients
            score = float(np.sqrt(np.mean(error ** 2)))
            scores[name] = score if np.isfinite(score) else None
        except (ValueError, np.linalg.LinAlgError) as exc:
            fit_failures[name] = str(exc)
            scores[name] = None
    if not np.isfinite(baseline_rmse):
        return abstain("The held-out error is non-finite.")
    diagnostics.update(holdout_rmse=scores, intercept_only_rmse=baseline_rmse,
                       training_rows=len(train), holdout_rows=len(holdout), fit_failures=fit_failures)
    if all(score is None for score in scores.values()):
        return abstain("No candidate structural model produced a stable fit and finite held-out error.")
    available_nonlinear = {name: score for name, score in scores.items() if name != "linear" and score is not None}
    best = min(available_nonlinear, key=available_nonlinear.__getitem__, default="linear")
    linear = scores["linear"]
    selected = best if best != "linear" and (linear is None or available_nonlinear[best] < 0.90 * linear) else "linear"
    score = scores[selected]
    if score is None or score >= 0.9 * baseline_rmse:
        return abstain("No selected mechanism improves held-out RMSE over the intercept-only model by 10%.")

    form = forms[selected]
    matrix = design(fitting[:, :-1], form)
    y = fitting[:, -1]
    endpoint_matrix = design(endpoints, form)
    contrast = endpoint_matrix[1] - endpoint_matrix[0]
    try:
        coefficients = fit(matrix, y)
    except (ValueError, np.linalg.LinAlgError) as exc:
        return abstain(f"Unable to refit the selected mechanism: {exc}")

    changes = []
    for _ in range(199):
        sample = rng.integers(0, len(y), len(y))
        try:
            value = float(contrast @ fit(matrix[sample], y[sample]))
        except (ValueError, np.linalg.LinAlgError):
            continue
        if np.isfinite(value):
            changes.append(value)
    diagnostics.update(bootstrap_successes=len(changes), bootstrap_requested=199)
    predicted = float(reference[-1] + contrast @ coefficients)
    residual = float(reference[-1] - endpoint_matrix[0] @ coefficients)
    if len(changes) < 180 or not np.isfinite([predicted, residual]).all():
        return abstain("The selected mechanism did not produce a stable bootstrap interval.")
    interval = reference[-1] + np.quantile(changes, [0.025, 0.975])
    if not np.isfinite(interval).all():
        return abstain("The bootstrap interval is non-finite.")
    return {
        **result, "evidence_class": EvidenceClass.MODEL_BASED_COUNTERFACTUAL, "abstention_reason": None,
        "reference_outcome": float(reference[-1]), "reference_residual": residual,
        "predicted_outcome": predicted, "outcome_interval": interval.tolist(),
        "functional_form": form,
        "treatment_knots": (knots * x_std[0] + x_mean[0]).tolist() if selected == "hinge" else [],
        "interval_method": "95% percentile pairs bootstrap, conditional on the selected mechanism",
    }
