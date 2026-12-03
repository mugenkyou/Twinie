"""Offline causal-effect evaluation harness for CausalEffectEstimator."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import tempfile
from typing import Any

import numpy as np
import pandas as pd

from twinie.engine.discovery import CausalDiscoveryEngine, DiscoveryConfig, DiscoveryReport
from twinie.engine.simulator import FactorySimulator, SimulatorConfig
from twinie.engine.monitoring import RegimeMonitor, TelemetryQualityMonitor
from twinie.engine.scm import (
    CausalEffectEstimate,
    CausalEffectEstimator,
    EffectEstimatorConfig,
    InterventionIdentificationResult,
    InterventionIdentifier,
    PartialSCM,
    SCMBuilder,
)

ORACLE_DELTA_COLUMNS: dict[str, str] = {
    "temperature": "delta_temperature_mean",
    "failure": "delta_failure_rate",
}


@dataclass(frozen=True)
class InterventionEvalSpec:
    """Single intervention-outcome pair to evaluate against the simulator oracle."""

    treatment: str
    target_value: float
    outcome: str

    def __post_init__(self) -> None:
        if self.outcome not in ORACLE_DELTA_COLUMNS:
            raise ValueError(
                f"Unsupported outcome {self.outcome!r}; expected one of {sorted(ORACLE_DELTA_COLUMNS)}."
            )
        if not math.isfinite(self.target_value):
            raise ValueError("target_value must be finite.")


DEFAULT_INTERVENTION_SPECS: tuple[InterventionEvalSpec, ...] = (
    InterventionEvalSpec("machine_load_setpoint", 0.25, "temperature"),
    InterventionEvalSpec("machine_load_setpoint", 0.25, "failure"),
    InterventionEvalSpec("coolant_setpoint", 38.0, "temperature"),
    InterventionEvalSpec("coolant_setpoint", 38.0, "failure"),
)


def _single_regime_oracle_config(
    sim_config: SimulatorConfig,
    regime_label: str,
    n_samples: int,
) -> SimulatorConfig:
    """Build a single-regime SimulatorConfig matching `regime_label` for oracle runs."""
    if regime_label == "pre_shift":
        return replace(
            sim_config,
            n_observations=n_samples,
            regime_shift_timestep=n_samples,
        )
    if regime_label == "post_shift":
        return replace(
            sim_config,
            n_observations=n_samples,
            regime_shift_timestep=0,
        )
    raise ValueError(f"Unsupported regime_label {regime_label!r}.")


def _compute_paired_oracle_contrast_df(
    sim_config: SimulatorConfig,
    *,
    regime_label: str,
    treatment: str,
    target_value: float,
    baseline_value: float,
    n_samples: int,
    n_repeats: int,
    base_seed: int,
) -> pd.DataFrame:
    """Run paired single-regime do()-interventions at target and baseline treatment values.

    For each repeat, executes ``do({treatment: target_value})`` and
    ``do({treatment: baseline_value})`` under the same explicit seed and
    regime-specific configuration, returning per-repeat outcome contrasts
    ``E[Y | do(X=target)] - E[Y | do(X=baseline)]`` for ``temperature`` and
    binary ``failure``.
    """
    ora_cfg = _single_regime_oracle_config(sim_config, regime_label, n_samples)
    ora_sim = FactorySimulator(ora_cfg, seed=base_seed)

    rows: list[dict[str, float | int]] = []
    for idx in range(n_repeats):
        run_seed = base_seed + idx
        target_obs = ora_sim.intervene(
            {treatment: target_value}, n_samples=n_samples, seed=run_seed
        )
        baseline_obs = ora_sim.intervene(
            {treatment: baseline_value}, n_samples=n_samples, seed=run_seed
        )
        rows.append(
            {
                "repeat": idx,
                "seed": run_seed,
                "delta_temperature_mean": float(
                    target_obs["temperature"].mean() - baseline_obs["temperature"].mean()
                ),
                "delta_failure_rate": float(
                    target_obs["failure"].mean() - baseline_obs["failure"].mean()
                ),
            }
        )
    return pd.DataFrame(rows)


def evaluate_single_intervention(
    window_df: pd.DataFrame,
    *,
    regime_label: str,
    discovery_report: DiscoveryReport,
    scm: PartialSCM,
    spec: InterventionEvalSpec,
    oracle_obs_df: pd.DataFrame,
    identifier: InterventionIdentifier,
    estimator: CausalEffectEstimator,
    estimand_alignment: str = "ALIGNED_DO_CONTRAST",
    single_regime_confirmed: bool = True,
) -> dict[str, Any]:
    """Evaluate one (treatment, target_value, outcome) against an offline oracle DataFrame."""
    if spec.outcome not in ORACLE_DELTA_COLUMNS:
        raise ValueError(f"Unsupported oracle outcome {spec.outcome!r}.")

    # 1-2. Run identification and estimation strictly before inspecting oracle outputs
    identification: InterventionIdentificationResult = identifier.identify(
        scm, discovery_report, spec.treatment, spec.outcome, effect_type="total"
    )
    estimate: CausalEffectEstimate = estimator.estimate(
        window_df,
        identification,
        scm,
        target_value=spec.target_value,
        baseline_value=None,
        single_regime_confirmed=single_regime_confirmed,
        temporal_continuity_confirmed=True,
    )

    # 3. Oracle comparison runs only after the causal pipeline has finished
    oracle_col = ORACLE_DELTA_COLUMNS[spec.outcome]
    oracle_vals = oracle_obs_df[oracle_col].to_numpy(dtype=np.float64)
    oracle_effect = float(np.mean(oracle_vals))
    oracle_std = float(np.std(oracle_vals, ddof=1)) if len(oracle_vals) > 1 else 0.0

    failure_count = (
        int(np.sum(window_df["failure"].to_numpy() == 1))
        if "failure" in window_df.columns
        else 0
    )

    if identification.status != "IDENTIFIED" or identification.rigour != "FORMAL":
        pipeline_outcome = "IDENTIFICATION_ABSTENTION"
        abstention_reason = list(identification.reasoning)
    elif estimate.status != "ESTIMATED":
        pipeline_outcome = "ESTIMATOR_ABSTENTION"
        abstention_reason = list(estimate.reasoning)
    else:
        pipeline_outcome = "ESTIMATED"
        abstention_reason = []

    if pipeline_outcome == "ESTIMATED" and estimate.estimated_effect is not None:
        est_effect: float | None = float(estimate.estimated_effect)
        if estimand_alignment == "ALIGNED_DO_CONTRAST":
            abs_error: float | None = float(abs(est_effect - oracle_effect))
            if estimate.ci_lower is not None and estimate.ci_upper is not None:
                ci_contains: bool | None = bool(
                    estimate.ci_lower <= oracle_effect <= estimate.ci_upper
                )
            else:
                ci_contains = None
        else:
            abs_error = None
            ci_contains = None
    else:
        est_effect = None
        abs_error = None
        ci_contains = None

    estimand_note = (
        "Both the estimator (with baseline_value=None) and the paired simulator oracle "
        "evaluate E[Y | do(X=target_value)] - E[Y | do(X=mean_observed_X)] within "
        "the single-regime simulator configuration."
        if estimand_alignment == "ALIGNED_DO_CONTRAST"
        else "Estimator and oracle contrasts are marked non-aligned; error and CI coverage are suppressed."
    )

    return {
        "regime_label": regime_label,
        "treatment": spec.treatment,
        "target_value": spec.target_value,
        "outcome": spec.outcome,
        "pipeline_outcome": pipeline_outcome,
        "identification_status": identification.status,
        "identification_rigour": identification.rigour,
        "estimation_status": estimate.status,
        "abstention_reason": abstention_reason,
        "adjustment_set": (
            list(identification.adjustment_set)
            if identification.adjustment_set is not None
            else None
        ),
        "discovery_algorithm": discovery_report.algorithm,
        "ci_test": discovery_report.ci_test,
        "sample_count": estimate.n_rows_used,
        "failure_event_count": failure_count,
        "estimated_effect": est_effect,
        "oracle_effect": oracle_effect,
        "oracle_repeat_std": oracle_std,
        "absolute_estimation_error": abs_error,
        "ci_lower": estimate.ci_lower,
        "ci_upper": estimate.ci_upper,
        "ci_contains_oracle": ci_contains,
        "bootstrap_method": estimate.bootstrap_method,
        "bootstrap_success_rate": estimate.bootstrap_success_rate,
        "estimand_alignment": estimand_alignment,
        "estimand_note": estimand_note,
    }


def run_gate_isolation_evaluation(
    sim_config: SimulatorConfig,
    *,
    estimator_config: EffectEstimatorConfig | None = None,
    seed: int = 42,
    oracle_repeats: int = 10,
) -> dict[str, Any]:
    """Exercise the estimator's gates on hand-constructed PAGs, separately from anything discovery found.

    Three cases on 500 single-regime rows: one valid estimate, one out-of-support abstention and one with the
    stationarity confirmation withheld. The graphs are fixtures, so this shows how the gates behave; it is not
    evidence that FCI/KCI recovers any graph. Only an estimate with an aligned simulator do-contrast contributes
    an error figure.
    """
    from twinie.engine.discovery import DISCOVERY_COLUMNS, DiscoveredEdge

    n = 500
    config = replace(sim_config, n_observations=n, regime_shift_timestep=n, random_seed=seed)
    observed = FactorySimulator(config, seed=seed).run_paired(seed=seed)

    def edge(a: str, ma: str, b: str, mb: str) -> DiscoveredEdge:
        arrow = {("TAIL", "ARROW"): "-->", ("CIRCLE", "ARROW"): "o->"}[(ma, mb)]
        return DiscoveredEdge(a, b, ma, mb, f"{a} {arrow} {b}")

    def fixture(edges: tuple[DiscoveredEdge, ...]) -> DiscoveryReport:
        return DiscoveryReport(
            status="SUCCESS", algorithm="constructed_pag_fixture", ci_test="not_run", alpha=0.05, n_rows_input=n,
            n_rows_used=n, variables=DISCOVERY_COLUMNS, edges=edges, sampling_strategy="constructed_fixture",
            subsampled=False, regime_label="pre_shift", enforce_setpoint_tiers=False,
            assumptions=("Hand-constructed PAG supplied for gate isolation.",),
            limitations=("This fixture is not a graph discovered from telemetry.",))

    load = fixture((edge("machine_load_setpoint", "TAIL", "machine_load", "ARROW"),
                    edge("machine_load", "TAIL", "temperature", "ARROW"),
                    edge("coolant_flow", "CIRCLE", "machine_load_setpoint", "ARROW")))
    coolant = fixture((edge("coolant_setpoint", "TAIL", "coolant_flow", "ARROW"),
                       edge("coolant_flow", "TAIL", "temperature", "ARROW"),
                       edge("machine_load_setpoint", "CIRCLE", "coolant_setpoint", "ARROW")))
    builder, identifier = SCMBuilder(), InterventionIdentifier()
    e_cfg = estimator_config if estimator_config is not None else EffectEstimatorConfig()
    estimator = CausalEffectEstimator(e_cfg)
    scms = {id(r): builder.fit(observed, r) for r in (load, coolant)}
    cases = []
    for case_id, report, spec, confirmed in (
        ("gate_valid_estimate_machine_load_to_temperature", load,
         InterventionEvalSpec("machine_load_setpoint", 0.25, "temperature"), True),
        ("gate_support_abstention_coolant_to_temperature", coolant,
         InterventionEvalSpec("coolant_setpoint", 38.0, "temperature"), True),
        ("gate_stationarity_withheld_machine_load_to_temperature", load,
         InterventionEvalSpec("machine_load_setpoint", 0.25, "temperature"), False),
    ):
        oracle = _compute_paired_oracle_contrast_df(
            config, regime_label="pre_shift", treatment=spec.treatment, target_value=spec.target_value,
            baseline_value=float(observed[spec.treatment].mean()), n_samples=n, n_repeats=oracle_repeats, base_seed=seed)
        row = evaluate_single_intervention(
            observed, regime_label="pre_shift", discovery_report=report, scm=scms[id(report)], spec=spec,
            oracle_obs_df=oracle, identifier=identifier, estimator=estimator, single_regime_confirmed=confirmed)
        cases.append({**row, "case_id": case_id, "track": "gate_isolation", "graph_source": "constructed_pag_fixture",
                      "single_regime_confirmed": confirmed, "constructed_pag_edges": [e.to_dict() for e in report.edges]})
    errors = [c["absolute_estimation_error"] for c in cases if c["absolute_estimation_error"] is not None]
    return {
        "track_type": "constructed_pag_gate_isolation",
        "metadata": {"sample_count": n, "seed": seed, "oracle_repeats": oracle_repeats,
                     "estimator_config": asdict(e_cfg),
                     "limits": ["Constructed PAGs test stage and estimator-gate behaviour only.",
                                "They do not demonstrate graph recovery by FCI/KCI.",
                                "Stationarity confirmation is withheld by design in one case."]},
        "summary": {"n_cases": len(cases), "n_estimated": sum(c["pipeline_outcome"] == "ESTIMATED" for c in cases),
                    "n_abstained": sum(c["pipeline_outcome"] != "ESTIMATED" for c in cases),
                    "mean_absolute_error": float(np.mean(errors)) if errors else None},
        "cases": cases,
    }


def run_effect_evaluation(
    sim_config: SimulatorConfig,
    *,
    specs: Sequence[InterventionEvalSpec] = DEFAULT_INTERVENTION_SPECS,
    discovery_config: DiscoveryConfig | None = None,
    estimator_config: EffectEstimatorConfig | None = None,
    regimes: tuple[str, ...] = ("pre_shift", "post_shift"),
    oracle_repeats: int = 10,
    obs_seed: int | None = None,
    oracle_base_seed: int | None = None,
) -> dict[str, Any]:
    """Run the observable-only causal pipeline and compare against the simulator oracle."""
    if not specs:
        raise ValueError("specs must be non-empty.")
    if oracle_repeats <= 0:
        raise ValueError("oracle_repeats must be a positive integer.")

    shift_t = sim_config.regime_shift_timestep
    if sim_config.n_observations <= shift_t:
        raise ValueError(
            "Simulator n_observations must exceed regime_shift_timestep."
        )

    sim_seed = sim_config.random_seed if obs_seed is None else int(obs_seed)
    ora_seed = (sim_seed + 10_000) if oracle_base_seed is None else int(oracle_base_seed)

    sim = FactorySimulator(sim_config, seed=sim_seed)
    obs_df = sim.run()

    windows: dict[str, pd.DataFrame] = {
        "pre_shift": obs_df.iloc[:shift_t],
        "post_shift": obs_df.iloc[shift_t:],
    }
    for reg in regimes:
        if reg not in windows:
            raise ValueError(f"Unknown regime {reg!r}; expected 'pre_shift' or 'post_shift'.")

    d_cfg = (
        discovery_config
        if discovery_config is not None
        else DiscoveryConfig(algorithm="fci", ci_test="kci", seed=sim_seed + 100)
    )
    e_cfg = estimator_config if estimator_config is not None else EffectEstimatorConfig()

    quality_monitor = TelemetryQualityMonitor()
    regime_monitor = RegimeMonitor()
    discovery_engine = CausalDiscoveryEngine(d_cfg)
    scm_builder = SCMBuilder()
    identifier = InterventionIdentifier()
    estimator = CausalEffectEstimator(e_cfg)

    # Cache paired oracle runs per (regime_label, treatment, target_value, baseline_mean)
    oracle_cache: dict[tuple[str, str, float, float], pd.DataFrame] = {}
    results: list[dict[str, Any]] = []
    regime_summaries: dict[str, dict[str, Any]] = {}

    for reg_idx, reg in enumerate(regimes):
        reg_ora_seed = ora_seed + reg_idx * 1_000
        window_df = windows[reg]
        dq_report = quality_monitor.assess(window_df)
        mid = len(window_df) // 2
        within_regime_report = regime_monitor.assess(
            window_df.iloc[:mid], window_df.iloc[mid:]
        )

        # Observable-only causal discovery and SCM construction
        disc_report = discovery_engine.discover(window_df, regime_label=reg)
        scm = scm_builder.fit(window_df, disc_report)

        regime_summaries[reg] = {
            "n_rows": int(len(window_df)),
            "data_quality_status": dq_report.status,
            "within_window_regime_status": within_regime_report.status,
            "within_window_distribution_changes_count": len(
                within_regime_report.distribution_changes
            ),
            "within_window_relationship_changes_count": len(
                within_regime_report.relationship_changes
            ),
            "discovery_status": disc_report.status,
            "scm_status": scm.status,
            "n_discovered_edges": len(disc_report.edges),
        }

        for spec in specs:
            observed_mean_treatment = float(window_df[spec.treatment].mean())
            cache_key = (reg, spec.treatment, spec.target_value, observed_mean_treatment)
            if cache_key not in oracle_cache:
                oracle_cache[cache_key] = _compute_paired_oracle_contrast_df(
                    sim_config,
                    regime_label=reg,
                    treatment=spec.treatment,
                    target_value=spec.target_value,
                    baseline_value=observed_mean_treatment,
                    n_samples=len(window_df),
                    n_repeats=oracle_repeats,
                    base_seed=reg_ora_seed,
                )

            row = evaluate_single_intervention(
                window_df,
                regime_label=reg,
                discovery_report=disc_report,
                scm=scm,
                spec=spec,
                oracle_obs_df=oracle_cache[cache_key],
                identifier=identifier,
                estimator=estimator,
                estimand_alignment="ALIGNED_DO_CONTRAST",
            )
            results.append(row)

    n_estimated = sum(1 for r in results if r["pipeline_outcome"] == "ESTIMATED")
    n_id_abstain = sum(
        1 for r in results if r["pipeline_outcome"] == "IDENTIFICATION_ABSTENTION"
    )
    n_est_abstain = sum(
        1 for r in results if r["pipeline_outcome"] == "ESTIMATOR_ABSTENTION"
    )

    payload: dict[str, Any] = {
        "evaluation_metadata": {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "obs_seed": sim_seed,
            "oracle_base_seed": ora_seed,
            "oracle_repeats": oracle_repeats,
            "discovery_algorithm": d_cfg.algorithm,
            "ci_test": d_cfg.ci_test,
            "regimes_evaluated": list(regimes),
        },
        "regime_summaries": regime_summaries,
        "summary_counts": {
            "total_evaluations": len(results),
            "estimated": n_estimated,
            "identification_abstentions": n_id_abstain,
            "estimator_abstentions": n_est_abstain,
        },
        "evaluations": results,
    }
    json.dumps(payload, allow_nan=False)
    return payload


def write_effect_evaluation_json(
    report: dict[str, Any],
    output_path: Path,
) -> Path:
    """Validate strict JSON (no NaN/Inf) and write atomically to `output_path`."""
    serialized = json.dumps(report, indent=2, allow_nan=False)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(output_path.parent),
        prefix=f".{output_path.name}.",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, output_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    return output_path
