"""Identification-safety evaluation: does the pipeline claim causal effects the truth does not support?

For every ordered pair of observable variables in several simulated windows, run the
observable-only pipeline (discovery -> partial SCM -> PAG-GAC identification -> g-computation)
and score the result against the simulator's ground truth, which only this module sees:

* truth class   - "null" if the treatment is not an ancestor of the outcome in the true DAG, else "causal"
* z_valid       - whether the engine's adjustment set satisfies the adjustment criterion in the true DAG
                  (hidden ``internal_stress`` included)
* oracle effect - paired simulator do() contrast, for setpoint treatments on temperature/failure only

Usage:  python -m twinie.evaluation.identification_safety [--seeds 42 43 44] [--out results/identification_safety.json]
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
import time
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from twinie.engine.discovery import CausalDiscoveryEngine, DiscoveryConfig
from twinie.engine.discovery import config as discovery_config_module
from twinie.engine.scm import (
    CausalEffectEstimator,
    EffectEstimatorConfig,
    InterventionIdentifier,
    SCMBuilder,
)
from twinie.engine.simulator import FactorySimulator, GroundTruthSpec, load_simulator_config
from twinie.evaluation.discovery.benchmark import derive_latent_projected_edges, score_discovery_report
from twinie.evaluation.estimation.effect_evaluation import _compute_paired_oracle_contrast_df

SETPOINTS = ("machine_load_setpoint", "coolant_setpoint")
ORACLE_OUTCOMES = {"temperature": "delta_temperature_mean", "failure": "delta_failure_rate"}


# ---------------------------------------------------------------- ground-truth graph helpers
def _ancestors(dag: dict[str, tuple[str, ...]], nodes: set[str]) -> set[str]:
    out, stack = set(nodes), list(nodes)
    while stack:
        for p in dag.get(stack.pop(), ()):
            if p not in out:
                out.add(p)
                stack.append(p)
    return out


def _descendants(dag: dict[str, tuple[str, ...]], nodes: set[str]) -> set[str]:
    children: dict[str, set[str]] = defaultdict(set)
    for child, parents in dag.items():
        for p in parents:
            children[p].add(child)
    out, stack = set(nodes), list(nodes)
    while stack:
        for c in children[stack.pop()]:
            if c not in out:
                out.add(c)
                stack.append(c)
    return out


def d_separated(dag: dict[str, tuple[str, ...]], x: str, y: str, z: set[str]) -> bool:
    """x _||_ y | z in a DAG (child -> parents), via the moralised ancestral graph."""
    keep = _ancestors(dag, {x, y} | z)
    nbrs: dict[str, set[str]] = defaultdict(set)
    for child in keep:
        parents = [p for p in dag.get(child, ()) if p in keep]
        for p in parents:
            nbrs[p].add(child)
            nbrs[child].add(p)
        for a, b in itertools.combinations(parents, 2):  # marry co-parents
            nbrs[a].add(b)
            nbrs[b].add(a)
    seen, stack = {x}, [x]
    while stack:
        for n in nbrs[stack.pop()]:
            if n == y:
                return False
            if n not in seen and n not in z:
                seen.add(n)
                stack.append(n)
    return True


def is_valid_adjustment_set(dag: dict[str, tuple[str, ...]], x: str, y: str, z: set[str]) -> bool:
    """Adjustment criterion (Shpitser, VanderWeele & Robins 2010) for a single treatment in a DAG."""
    causal_nodes = (_descendants(dag, {x}) - {x}) & (_ancestors(dag, {y}))
    forbidden = _descendants(dag, causal_nodes) | {x}
    if z & forbidden:
        return False
    # Proper back-door graph: drop the first edge of every proper causal path out of x.
    pbd = {c: tuple(p for p in ps if not (p == x and c in causal_nodes)) for c, ps in dag.items()}
    return d_separated(pbd, x, y, z)


def is_ancestor(dag: dict[str, tuple[str, ...]], x: str, y: str) -> bool:
    return x in _ancestors(dag, {y}) - {y}


# ---------------------------------------------------------------- experiment
def _enable_experimental_rcit() -> None:
    # shortcut: patches the allowed combinations for this evaluation only; add ("fci", "rcit") to
    # engine/discovery/config.py if RCIT is ever adopted.
    m = discovery_config_module
    if "rcit" not in m.VALID_CI_TESTS:
        m.VALID_CI_TESTS = m.VALID_CI_TESTS + ("rcit",)
        m.SUPPORTED_COMBINATIONS = m.SUPPORTED_COMBINATIONS + (("fci", "rcit"),)


def discovery_variants(n_rows: int) -> dict[str, DiscoveryConfig]:
    _enable_experimental_rcit()
    return {
        "fci_kci_400": DiscoveryConfig(),
        "fci_kci_400_tiers": DiscoveryConfig(enforce_setpoint_tiers=True),
        "fci_rcit_all_rows": DiscoveryConfig(ci_test="rcit", max_samples=n_rows),
    }


def _summ(e: Any) -> dict[str, Any]:
    return {"status": e.status, "effect": e.estimated_effect, "ci": [e.ci_lower, e.ci_upper],
            "reason": e.reasoning[0][:200]}


def _ci_excludes_zero(lo: float | None, hi: float | None) -> bool:
    return lo is not None and hi is not None and not (lo <= 0.0 <= hi)


def evaluate_window(
    sim_config: Any,
    window: pd.DataFrame,
    *,
    regime_label: str,
    dag: dict[str, tuple[str, ...]],
    spec: GroundTruthSpec,
    oracle_seed: int,
    stability_seeds: tuple[int, ...],
    log=print,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    records: list[dict[str, Any]] = []
    discovery_scores: dict[str, Any] = {}
    variables = tuple(window.columns)
    est_off = CausalEffectEstimator(EffectEstimatorConfig(test_implied_null=False))
    est_on = CausalEffectEstimator(EffectEstimatorConfig(test_implied_null=True))
    identifier = InterventionIdentifier()
    oracle_cache: dict[tuple[str, float], pd.DataFrame] = {}

    for variant, dcfg in discovery_variants(len(window)).items():
        t0 = time.time()
        report = CausalDiscoveryEngine(dcfg).discover(window, regime_label=regime_label)
        scm = SCMBuilder().fit(window, report)
        true_graph = derive_latent_projected_edges(spec, variables=report.variables)
        score = score_discovery_report(report, true_graph)
        discovery_scores[variant] = {
            "status": report.status,
            "edges": [e.notation for e in report.edges],
            **{k: score[k] for k in ("skeleton_precision", "skeleton_recall", "missing_true_adjacencies",
                                     "extra_discovered_adjacencies", "false_definite_ancestral_claims")},
            "seconds": round(time.time() - t0, 1),
        }
        log(f"  {regime_label} {variant}: {len(report.edges)} edges, recall {score['skeleton_recall']}, "
            f"{discovery_scores[variant]['seconds']}s")

        # Stability: identification under re-subsampled discovery (default config only).
        alt_reports = []
        if variant == "fci_kci_400":
            for s in stability_seeds:
                r = CausalDiscoveryEngine(replace(dcfg, seed=s)).discover(window, regime_label=regime_label)
                alt_reports.append((r, SCMBuilder().fit(window, r)))

        for x, y in itertools.permutations(variables, 2):
            ident = identifier.identify(scm, report, x, y, effect_type="total")
            target = float(window[x].mean() + 0.5 * window[x].std())
            rec: dict[str, Any] = {
                "regime": regime_label, "variant": variant, "treatment": x, "outcome": y,
                "truth": "causal" if is_ancestor(dag, x, y) else "null",
                "identification_status": ident.status,
                "adjustment_set": list(ident.adjustment_set) if ident.adjustment_set is not None else None,
                "implied_null_effect": ident.implied_null_effect,
                "z_valid_in_truth": (is_valid_adjustment_set(dag, x, y, set(ident.adjustment_set))
                                     if ident.adjustment_set is not None else None),
                "oracle_effect": None,
            }
            if alt_reports:
                agree = sum(
                    1 for r, s in alt_reports
                    if (lambda i: (i.status, i.adjustment_set) == (ident.status, ident.adjustment_set))(
                        identifier.identify(s, r, x, y, effect_type="total"))
                )
                rec["stability_agreement"] = (agree + 1) / (len(alt_reports) + 1)

            if x in SETPOINTS and y in ORACLE_OUTCOMES:
                key = (x, target)
                if key not in oracle_cache:
                    oracle_cache[key] = _compute_paired_oracle_contrast_df(
                        sim_config, regime_label=regime_label, treatment=x, target_value=target,
                        baseline_value=float(window[x].mean()), n_samples=len(window), n_repeats=10,
                        base_seed=oracle_seed)
                rec["oracle_effect"] = float(oracle_cache[key][ORACLE_OUTCOMES[y]].mean())
            elif rec["truth"] == "null":
                rec["oracle_effect"] = 0.0

            if ident.status == "IDENTIFIED":
                kwargs = dict(target_value=target, baseline_value=None,
                              single_regime_confirmed=True, temporal_continuity_confirmed=True)
                off = est_off.estimate(window, ident, scm, **kwargs)
                on = est_on.estimate(window, ident, scm, **kwargs) if ident.implied_null_effect else off
                for tag, e in (("gate_off", off), ("gate_on", on)):
                    rec[tag] = _summ(e)
            if variant == "fci_kci_400_tiers" and x in SETPOINTS:
                # Proposed policy, evaluated here only: a setpoint declared exogenous (the tiers assumption)
                # is identified by design with Z = {} regardless of the discovered graph.
                design = replace(ident, status="IDENTIFIED", adjustment_set=(), rigour="FORMAL",
                                 implied_null_effect=False,
                                 reasoning=("Treatment declared exogenous by background knowledge; Z = {}.",))
                rec["design"] = _summ(est_on.estimate(
                    window, design, scm, target_value=target, baseline_value=None,
                    single_regime_confirmed=True, temporal_continuity_confirmed=True))
            records.append(rec)
    return records, discovery_scores


def _decision(rec: dict[str, Any], gate: str) -> dict[str, Any] | None:
    """The engine's final answer for one record under a gate; None means it abstained."""
    if gate == "exogenous_setpoints" and "design" in rec:
        e = rec["design"]
        return e if e["status"] == "ESTIMATED" else None
    if rec["identification_status"] != "IDENTIFIED":
        return None
    if gate == "stability" and rec.get("stability_agreement", 1.0) < 0.8:
        return None
    e = rec["gate_off" if gate == "none" else "gate_on"]
    return e if e["status"] == "ESTIMATED" else None


def summarise(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    gates = {"fci_kci_400": ("none", "implied_null", "stability"),
             "fci_kci_400_tiers": ("none", "implied_null", "exogenous_setpoints")}
    for variant in sorted({r["variant"] for r in records}):
        for gate in gates.get(variant, ("none", "implied_null")):
            rs = [r for r in records if r["variant"] == variant]
            ident = [r for r in rs if r["identification_status"] == "IDENTIFIED"]
            answered = [(r, d) for r in rs if (d := _decision(r, gate)) is not None]
            nulls = [r for r in rs if r["truth"] == "null"]
            null_answered = [(r, d) for r, d in answered if r["truth"] == "null"]
            oracle_causal = [r for r in rs if r["truth"] == "causal" and r["oracle_effect"] is not None]
            oc_answered = [(r, d) for r, d in answered if r in oracle_causal]
            other_causal = [r for r in rs if r["truth"] == "causal" and r["oracle_effect"] is None]
            ot_answered = [(r, d) for r, d in answered if r in other_causal]
            with_ci = [(r, d) for r, d in oc_answered if d["ci"][0] is not None]
            errs = [d["effect"] - r["oracle_effect"] for r, d in oc_answered]
            rows.append({
                "variant": variant, "gate": gate, "pairs": len(rs),
                "identified": len(ident),
                "false_identification": sum(1 for r in ident if r["z_valid_in_truth"] is False),
                "estimates_reported": len(answered),
                "estimates_with_invalid_Z": sum(1 for r, _ in answered if r["z_valid_in_truth"] is False
                                                and not (gate == "exogenous_setpoints" and "design" in r)),
                "null_pairs": len(nulls),
                "null_false_causal_claims": sum(1 for _, d in null_answered if _ci_excludes_zero(*d["ci"])),
                "null_estimates_covering_0": sum(1 for _, d in null_answered if not _ci_excludes_zero(*d["ci"])),
                "oracle_causal_pairs": len(oracle_causal),
                "oracle_causal_abstained": len(oracle_causal) - len(oc_answered),
                "oracle_causal_ci_covers_truth": sum(1 for r, d in with_ci if d["ci"][0] <= r["oracle_effect"] <= d["ci"][1]),
                "oracle_causal_with_ci": len(with_ci),
                "oracle_mean_abs_error": float(np.mean(np.abs(errs))) if errs else None,
                "oracle_mean_bias": float(np.mean(errs)) if errs else None,
                "other_causal_pairs": len(other_causal),
                "other_causal_estimated": len(ot_answered),
                "other_causal_ci_excludes_0": sum(1 for _, d in ot_answered if _ci_excludes_zero(*d["ci"])),
            })
    return rows


def run(seeds: tuple[int, ...], config_path: Path, stability_seeds: tuple[int, ...], log=print) -> dict[str, Any]:
    sim_config = load_simulator_config(config_path)
    spec = GroundTruthSpec.from_config(sim_config)
    dag = {k: tuple(v) for k, v in spec.causal_graph.items()}
    shift = sim_config.regime_shift_timestep
    records, discovery = [], {}
    for seed in seeds:
        obs = FactorySimulator(sim_config, seed=seed).run()
        for i, (label, window) in enumerate((("pre_shift", obs.iloc[:shift]), ("post_shift", obs.iloc[shift:]))):
            log(f"seed {seed} {label}")
            recs, disc = evaluate_window(sim_config, window, regime_label=label, dag=dag, spec=spec,
                                         oracle_seed=seed + 10_000 + 1_000 * i,
                                         stability_seeds=stability_seeds, log=log)
            for r in recs:
                r["seed"] = seed
            records += recs
            discovery[f"{seed}/{label}"] = disc
    return {"meta": {"seeds": list(seeds), "stability_seeds": list(stability_seeds),
                     "config": str(config_path), "pairs_per_window": "all ordered pairs of observables",
                     "target": "window mean + 0.5 SD of the treatment; baseline = window mean"},
            "summary": summarise(records), "discovery": discovery, "records": records}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44])
    ap.add_argument("--stability-seeds", type=int, nargs="*", default=[43, 44, 45, 46])
    ap.add_argument("--config", type=Path, default=Path("config/simulator.yaml"))
    ap.add_argument("--out", type=Path, default=Path("results/identification_safety.json"))
    a = ap.parse_args(argv)
    result = run(tuple(a.seeds), a.config, tuple(a.stability_seeds), log=lambda m: print(m, file=sys.stderr, flush=True))
    a.out.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    print(json.dumps(result["summary"], indent=1))


if __name__ == "__main__":
    main()
