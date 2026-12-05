"""Conditional model predictions using an explicit engineer-declared DAG.

Fits local OLS/logistic mechanisms on the observational dataset strictly conditional on
the engineer-declared DAG after cutting incoming edges to the treatment under do(X=x).
Never constitutes formal observational causal identification or real-world execution.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from numbers import Real
import math
from typing import Any, Literal

import numpy as np
import pandas as pd

from twinie.context.engineer_graph import (
    CompatibilityReport,
    EngineerDeclaredDAG,
    validate_engineer_dag_compatibility,
)
from twinie.context.spec import DatasetSpec, VariableSpec
from twinie.engine.monitoring.regime_monitor import RegimeMonitor, RegimeMonitorConfig

ConditionalPredictionStatus = Literal["CONDITIONALLY_PREDICTED", "ABSTAINED", "UNSUPPORTED"]
_MIN_REGIME_WINDOW_ROWS = 30
_EVIDENCE_CLASSIFICATION = (
    "model_based_prediction_conditional_on_engineer_declared_graph_and_observationally_fitted_mechanisms"
)


@dataclass(frozen=True)
class PredictionReason:
    code: str
    message: str
    variable: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "variable": self.variable, "details": dict(self.details)}


@dataclass(frozen=True)
class _FittedMechanism:
    variable: str
    dtype: str
    parents: tuple[str, ...]
    method: str
    coefficients: tuple[float, ...] = ()
    residuals: np.ndarray | None = None
    diagnostics: dict[str, Any] = field(default_factory=dict)


class _MechanismFitError(ValueError):
    pass


def _finite_input(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, Real):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _design(data: pd.DataFrame, parents: tuple[str, ...]) -> np.ndarray:
    if not parents:
        return np.ones((len(data), 1), dtype=np.float64)
    return np.column_stack(
        [np.ones(len(data), dtype=np.float64)] + [data[p].to_numpy(dtype=np.float64, copy=False) for p in parents]
    )


def _fit_continuous(data: pd.DataFrame, var: VariableSpec, parents: tuple[str, ...]) -> _FittedMechanism:
    target = data[var.id].to_numpy(dtype=np.float64, copy=False)
    if not parents:
        return _FittedMechanism(
            variable=var.id,
            dtype="continuous",
            parents=(),
            method="empirical_root_distribution",
            diagnostics={"n_rows": int(len(target)), "mean": float(np.mean(target)),
                         "std": float(np.std(target, ddof=1)) if len(target) > 1 else 0.0},
        )
    matrix = _design(data, parents)
    rank = int(np.linalg.matrix_rank(matrix))
    if rank < matrix.shape[1]:
        raise _MechanismFitError(f"Continuous mechanism for {var.id!r} is rank-deficient (rank {rank}/{matrix.shape[1]}).")
    coef, _, _, _ = np.linalg.lstsq(matrix, target, rcond=None)
    residuals = target - matrix @ coef
    if not np.isfinite(coef).all() or not np.isfinite(residuals).all():
        raise _MechanismFitError(f"Continuous mechanism for {var.id!r} produced non-finite fit values.")
    residuals = residuals - float(np.mean(residuals))
    cond = float(np.linalg.cond(matrix))
    if not math.isfinite(cond) or cond > 1e8:
        raise _MechanismFitError(f"Continuous mechanism for {var.id!r} is ill-conditioned (condition {cond:.3g}).")
    return _FittedMechanism(
        variable=var.id,
        dtype="continuous",
        parents=parents,
        method="additive_ols_with_empirical_residual_resampling",
        coefficients=tuple(float(v) for v in coef),
        residuals=residuals,
        diagnostics={
            "n_rows": int(len(target)), "design_rank": rank, "design_columns": int(matrix.shape[1]),
            "condition_number": cond,
            "residual_std": float(np.std(residuals, ddof=1)) if len(residuals) > 1 else 0.0,
        },
    )


def _fit_binary(data: pd.DataFrame, var: VariableSpec, parents: tuple[str, ...]) -> _FittedMechanism:
    target = data[var.id].to_numpy(dtype=np.float64, copy=False)
    pos, neg = int(np.sum(target == 1.0)), int(np.sum(target == 0.0))
    if not parents:
        return _FittedMechanism(
            variable=var.id,
            dtype="binary",
            parents=(),
            method="empirical_root_distribution",
            diagnostics={"n_rows": int(len(target)), "n_positive": pos, "n_negative": neg, "prevalence": float(np.mean(target))},
        )
    min_events = max(15, 10 * (len(parents) + 2))
    if pos < min_events or neg < min_events:
        raise _MechanismFitError(
            f"Binary mechanism for {var.id!r} has insufficient events: pos={pos}, neg={neg}, required>={min_events}."
        )
    matrix = _design(data, parents)
    rank = int(np.linalg.matrix_rank(matrix))
    if rank < matrix.shape[1]:
        raise _MechanismFitError(f"Binary mechanism for {var.id!r} is rank-deficient (rank {rank}/{matrix.shape[1]}).")
    beta = np.zeros(matrix.shape[1], dtype=np.float64)
    penalty = np.eye(matrix.shape[1], dtype=np.float64) * 1e-6
    penalty[0, 0] = 0.0
    converged = False
    iters = 0
    for iters in range(1, 101):
        eta = np.clip(matrix @ beta, -30.0, 30.0)
        probs = 1.0 / (1.0 + np.exp(-eta))
        w = np.maximum(probs * (1.0 - probs), 1e-8)
        hessian = matrix.T @ (w[:, None] * matrix) + penalty
        grad = matrix.T @ (target - probs) - penalty @ beta
        try:
            step = np.linalg.solve(hessian, grad)
        except np.linalg.LinAlgError as exc:
            raise _MechanismFitError(f"Binary mechanism for {var.id!r} has a singular IRLS update.") from exc
        beta += step
        if not np.isfinite(beta).all() or float(np.linalg.norm(beta)) > 25.0:
            raise _MechanismFitError(f"Binary mechanism for {var.id!r} exceeded coefficient norm limit.")
        if float(np.max(np.abs(step))) < 1e-6:
            converged = True
            break
    if not converged:
        raise _MechanismFitError(f"Binary mechanism for {var.id!r} did not converge in 100 IRLS iterations.")
    cond = float(np.linalg.cond(matrix))
    if not math.isfinite(cond) or cond > 1e8:
        raise _MechanismFitError(f"Binary mechanism for {var.id!r} is ill-conditioned (condition {cond:.3g}).")
    return _FittedMechanism(
        variable=var.id,
        dtype="binary",
        parents=parents,
        method="logistic_irls_bernoulli",
        coefficients=tuple(float(v) for v in beta),
        diagnostics={
            "n_rows": int(len(target)), "n_positive": pos, "n_negative": neg, "minimum_events_required": min_events,
            "design_rank": rank, "design_columns": int(matrix.shape[1]), "condition_number": cond,
            "converged": converged, "iterations": iters, "ridge_penalty": 1e-6,
        },
    )


def _topological_order(variables: tuple[str, ...], parents: dict[str, tuple[str, ...]]) -> tuple[str, ...] | None:
    var_set = set(variables)
    indegree = {v: len(parents[v]) for v in variables}
    children: dict[str, list[str]] = {v: [] for v in variables}
    for child, ps in parents.items():
        for p in ps:
            if p not in var_set:
                return None
            children[p].append(child)
    ready = deque(sorted(v for v in variables if indegree[v] == 0))
    order: list[str] = []
    while ready:
        node = ready.popleft()
        order.append(node)
        for ch in sorted(children[node]):
            indegree[ch] -= 1
            if indegree[ch] == 0:
                ready.append(ch)
    return tuple(order) if len(order) == len(variables) else None


def _compat_status(report: CompatibilityReport) -> ConditionalPredictionStatus:
    unsupported = {
        "specification_id_mismatch", "specification_version_mismatch",
        "variable_not_in_specification", "variable_missing_from_data", "duplicate_data_column",
        "variable_not_observed", "variable_ignored", "unsupported_variable_type", "variable_not_numeric",
        "treatment_not_in_graph", "treatment_not_in_specification", "treatment_role_missing",
        "outcome_not_in_graph", "outcome_not_in_specification", "outcome_role_missing",
    }
    return "UNSUPPORTED" if any(i.code in unsupported for i in report.issues) else "ABSTAINED"


def predict_conditional_intervention(
    graph: EngineerDeclaredDAG,
    data: pd.DataFrame,
    spec: DatasetSpec,
    *,
    spec_id: str,
    spec_version: int,
    treatment: str,
    outcome: str,
    baseline_value: float,
    target_value: float,
    single_regime_confirmed: bool = False,
    temporal_continuity_confirmed: bool = False,
    seed: int = 42,
) -> dict[str, Any]:
    """Run paired CRN conditional prediction under a declared DAG and return a JSON-safe report."""
    baseline = _finite_input(baseline_value)
    target = _finite_input(target_value)

    def make_report(
        status: ConditionalPredictionStatus,
        *,
        reasons: list[PredictionReason] | None = None,
        row_count: int | None = None,
        mechanisms: list[dict[str, Any]] | None = None,
        baseline_outcome: dict[str, Any] | None = None,
        target_outcome: dict[str, Any] | None = None,
        paired_difference: float | None = None,
        regime_diagnostic: dict[str, Any] | None = None,
        assigned_nodes: list[str] | None = None,
    ) -> dict[str, Any]:
        return {
            "status": status,
            "provenance": {
                "dataset_id": graph.dataset_id,
                "dataset_fingerprint": graph.dataset_fingerprint,
                "spec_id": graph.spec_id,
                "spec_version": graph.spec_version,
                "engineer_graph_id": graph.graph_id,
                "engineer_graph_version": graph.version,
                "engineer_graph_fingerprint": graph.graph_fingerprint,
                "graph_origin": graph.origin,
            },
            "treatment": treatment,
            "outcome": outcome,
            "baseline_value": baseline,
            "target_value": target,
            "row_window": {"start_row": 0, "end_row": row_count} if row_count else None,
            "row_count": row_count,
            "mechanism_diagnostics": mechanisms or [],
            "intervention_assigned_nodes": assigned_nodes or [],
            "regime_diagnostic": regime_diagnostic,
            "baseline_outcome": baseline_outcome,
            "target_outcome": target_outcome,
            "paired_difference": paired_difference,
            "evidence_classification": _EVIDENCE_CLASSIFICATION,
            "actual_intervention_executed": False,
            "uncertainty": {
                "parameter_uncertainty_quantified": False,
                "graph_uncertainty_quantified": False,
                "residual_spread_is_confidence_interval": False,
            },
            "reasons": [r.to_dict() for r in (reasons or [])],
            "engineer_assumptions": list(graph.assumptions),
            "model_assumptions": [
                "Predictions are conditional on the engineer-declared DAG; edge directions are assumptions, not discovery or formal identification.",
                "Mechanisms use additive OLS (continuous) or L2 logistic IRLS (binary) with paired common random numbers.",
            ] if status == "CONDITIONALLY_PREDICTED" else [],
            "limitations": [
                "No real intervention was executed; this is not a verified real-world causal effect.",
                "Residual and Bernoulli spread is not a statistical confidence interval.",
                "Heuristic split-window checks do not prove future regime stationarity.",
            ],
        }

    compat = validate_engineer_dag_compatibility(
        graph, dataset_id=graph.dataset_id, data=data, spec=spec, spec_id=spec_id, spec_version=spec_version,
        treatment=treatment, outcome=outcome,
    )
    if not compat.compatible:
        return make_report(
            _compat_status(compat),
            reasons=[PredictionReason(i.code, i.message, i.variable, i.details) for i in compat.issues],
        )

    rows = len(data)
    if baseline is None or target is None:
        return make_report("ABSTAINED", row_count=rows,
                           reasons=[PredictionReason("invalid_intervention_value", "Baseline and target must be finite numbers.")])
    if not single_regime_confirmed:
        return make_report("ABSTAINED", row_count=rows, reasons=[PredictionReason(
            "single_regime_not_confirmed",
            "Explicit single_regime_confirmed=True is required; confirmation is an assumption, not proof.",
        )])
    if spec.time is None:
        return make_report("UNSUPPORTED", row_count=rows, reasons=[PredictionReason(
            "time_specification_missing",
            "An ordered time specification (time_column or row clock) is required on DatasetSpec to assess within-dataset stability.",
        )])
    if not temporal_continuity_confirmed:
        return make_report("ABSTAINED", row_count=rows, reasons=[PredictionReason(
            "temporal_continuity_not_confirmed",
            "Explicit temporal_continuity_confirmed=True is required for ordered evaluation.",
        )])

    parent_lists: dict[str, list[str]] = {v: [] for v in graph.variables}
    for edge in graph.edges:
        parent_lists[edge.target].append(edge.source)
    parents = {v: tuple(sorted(ps)) for v, ps in parent_lists.items()}
    order = _topological_order(graph.variables, parents)
    if order is None:
        return make_report("UNSUPPORTED", row_count=rows,
                           reasons=[PredictionReason("cyclic_or_invalid_graph", "Declared graph failed acyclicity validation.")])

    # Cut incoming edges to treatment under do(treatment=value), tracking ancestors needed for outcome.
    ancestors = {outcome}
    pending = [outcome]
    while pending:
        child = pending.pop()
        if child == treatment:
            continue
        for parent in parents[child]:
            if parent not in ancestors:
                ancestors.add(parent)
                pending.append(parent)
    if treatment not in ancestors:
        return make_report("UNSUPPORTED", row_count=rows, reasons=[PredictionReason(
            "no_declared_treatment_path",
            "The engineer-declared graph has no directed path from treatment to outcome.",
        )])

    if rows < 2 * _MIN_REGIME_WINDOW_ROWS:
        return make_report("ABSTAINED", row_count=rows, reasons=[PredictionReason(
            "insufficient_rows_for_regime_check",
            "At least 60 ordered rows are required to screen two 30-row halves for regime stability.",
            details={"row_count": rows, "minimum_rows": 60},
        )])

    half = rows // 2
    monitored = data.loc[:, list(graph.variables)]
    regime = RegimeMonitor(RegimeMonitorConfig(columns=graph.variables, min_observations=_MIN_REGIME_WINDOW_ROWS)).assess(
        monitored.iloc[:half], monitored.iloc[half:]
    )
    regime_diag = {
        "status": regime.status,
        "first_window": {"start_row": 0, "end_row": half},
        "second_window": {"start_row": half, "end_row": rows},
        "affected_variables": list(regime.affected_variables),
    }
    if regime.status != "STABLE":
        code = "regime_monitor_insufficient_data" if regime.status == "INSUFFICIENT_DATA" else "regime_change_detected"
        msg = ("The split-window regime monitor found distribution or relationship shifts between halves."
               if regime.status != "INSUFFICIENT_DATA" else "The split-window regime monitor returned INSUFFICIENT_DATA.")
        return make_report("ABSTAINED", row_count=rows, regime_diagnostic=regime_diag,
                           reasons=[PredictionReason(code, msg, details={"affected_variables": list(regime.affected_variables)})])

    declared = {v.id: v for v in spec.variables}
    t_spec = declared[treatment]
    for val, label in ((baseline, "baseline_value"), (target, "target_value")):
        if t_spec.minimum is not None and val < t_spec.minimum:
            return make_report("UNSUPPORTED", row_count=rows, regime_diagnostic=regime_diag,
                               reasons=[PredictionReason("below_declared_bound", f"{label} is below declared minimum.", treatment)])
        if t_spec.maximum is not None and val > t_spec.maximum:
            return make_report("UNSUPPORTED", row_count=rows, regime_diagnostic=regime_diag,
                               reasons=[PredictionReason("above_declared_bound", f"{label} exceeds declared maximum.", treatment)])
    obs = data[treatment].to_numpy(dtype=np.float64, copy=False)
    obs_min, obs_max = float(np.min(obs)), float(np.max(obs))
    if baseline < obs_min or baseline > obs_max or target < obs_min or target > obs_max:
        return make_report("ABSTAINED", row_count=rows, regime_diagnostic=regime_diag, reasons=[PredictionReason(
            "outside_observed_support",
            "Baseline and target must stay within observed treatment support.",
            details={"observed_min": obs_min, "observed_max": obs_max},
        )])
    if t_spec.dtype == "binary" and (baseline not in (0.0, 1.0) or target not in (0.0, 1.0)):
        return make_report("UNSUPPORTED", row_count=rows, regime_diagnostic=regime_diag,
                           reasons=[PredictionReason("invalid_binary_intervention", "Binary treatments accept only 0 or 1.", treatment)])

    model_vars = tuple(v for v in order if v in ancestors)
    fitted_vars = tuple(v for v in model_vars if v != treatment)
    mechanisms: dict[str, _FittedMechanism] = {}
    try:
        for name in fitted_vars:
            vs = declared[name]
            mechanisms[name] = (_fit_continuous(data, vs, parents[name]) if vs.dtype == "continuous"
                                else _fit_binary(data, vs, parents[name]))
    except (_MechanismFitError, np.linalg.LinAlgError, ValueError, FloatingPointError) as exc:
        return make_report("ABSTAINED", row_count=rows, regime_diagnostic=regime_diag,
                           reasons=[PredictionReason("mechanism_fit_failed", str(exc))])

    rng = np.random.default_rng(seed)
    innovations: dict[str, np.ndarray] = {}
    for name in fitted_vars:
        m = mechanisms[name]
        if m.dtype == "continuous" and m.parents:
            innovations[name] = rng.integers(0, len(m.residuals), size=rows)  # type: ignore[arg-type]
        elif m.dtype == "binary" and m.parents:
            innovations[name] = rng.random(rows)

    def propagate(intervention: float) -> np.ndarray:
        values: dict[str, np.ndarray] = {}
        for name in model_vars:
            if name == treatment:
                values[name] = np.full(rows, intervention, dtype=np.float64)
                continue
            m = mechanisms[name]
            if not m.parents:
                values[name] = data[name].to_numpy(dtype=np.float64, copy=True)
                continue
            mat = np.column_stack([np.ones(rows, dtype=np.float64)] + [values[p] for p in m.parents])
            eta = mat @ np.asarray(m.coefficients)
            if m.dtype == "continuous":
                values[name] = eta + m.residuals[innovations[name]]  # type: ignore[index]
            else:
                probs = 1.0 / (1.0 + np.exp(-np.clip(eta, -30.0, 30.0)))
                values[name] = (innovations[name] < probs).astype(np.float64)
        return values[outcome]

    base_out, targ_out = propagate(baseline), propagate(target)
    diff = targ_out - base_out
    if not (np.isfinite(base_out).all() and np.isfinite(targ_out).all() and np.isfinite(diff).all()):
        return make_report("ABSTAINED", row_count=rows, regime_diagnostic=regime_diag,
                           reasons=[PredictionReason("non_finite_prediction", "Simulation produced non-finite outcomes.")])

    def summarize(arr: np.ndarray) -> dict[str, Any]:
        return {
            "mean": float(np.mean(arr)),
            "std": float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0,
            "n_simulations": int(len(arr)),
            "interpretation": "Mean of model-generated outcomes conditional on the declared graph and fitted mechanisms.",
        }

    return make_report(
        "CONDITIONALLY_PREDICTED",
        row_count=rows,
        mechanisms=[{"variable": mechanisms[n].variable, "dtype": mechanisms[n].dtype, "method": mechanisms[n].method,
                     "parents": list(mechanisms[n].parents), "diagnostics": mechanisms[n].diagnostics} for n in fitted_vars],
        baseline_outcome=summarize(base_out),
        target_outcome=summarize(targ_out),
        paired_difference=float(np.mean(diff)),
        regime_diagnostic=regime_diag,
        assigned_nodes=[treatment],
    )
