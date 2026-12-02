"""Phase 2 end-to-end evaluation: discovery accuracy and what it does to causal claims.

For each simulated window and each discovery configuration, run the observable-only pipeline
(discovery -> partial SCM -> PAG-GAC -> g-computation with the implied-null gate) on all 56 ordered
pairs and score it against ground truth, which only the evaluation layer sees:

* skeleton/orientation scores vs the latent-projected true graph, runtime, stability across windows;
* truth class per pair (null / causal) and the do()-contrast for every causal pair (structural oracle);
* "identifiable in truth": the oracle PAG (FCI with a d-separation oracle) under the same background
  knowledge identifies a non-zero effect. Abstaining on such a pair is a false abstention.

Usage:
  python -m twinie.evaluation.discovery_reliability --seeds 42 43 44 --out results/discovery_reliability.json
  python -m twinie.evaluation.discovery_reliability --seeds 45 46 47 48 49 --variants fzp_d10_tiers kci400_tiers ...
"""
from __future__ import annotations

import argparse
import contextlib
import io
import itertools
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from twinie.engine.discovery import CausalDiscoveryEngine, DiscoveryConfig
from twinie.engine.discovery.models import DiscoveryReport
from twinie.engine.scm import CausalEffectEstimator, EffectEstimatorConfig, InterventionIdentifier, SCMBuilder
from twinie.engine.simulator import FactorySimulator, GroundTruthSpec, load_simulator_config
from twinie.evaluation.discovery.benchmark import derive_latent_projected_edges, score_discovery_report
from twinie.evaluation.identification_safety import _enable_experimental_rcit, is_ancestor, is_valid_adjustment_set
from twinie.evaluation.structural_oracle import oracle_pag, structural_do_contrast, true_dag


def variants(n_rows: int) -> dict[str, DiscoveryConfig]:
    _enable_experimental_rcit()
    fzp = lambda d, tiers: DiscoveryConfig(ci_test="fisherz_power", max_samples=n_rows,  # noqa: E731
                                           min_detectable_effect=d, enforce_setpoint_tiers=tiers)
    return {
        "kci400": DiscoveryConfig(),                                  # Phase 1.5 default (baseline)
        "kci400_tiers": DiscoveryConfig(enforce_setpoint_tiers=True),
        "rcit_all_tiers": DiscoveryConfig(ci_test="rcit", max_samples=n_rows, enforce_setpoint_tiers=True),
        # Plain Fisher-Z on all rows (power guard and ESS disabled): isolates the effect of the guard.
        "fz_all_tiers": DiscoveryConfig(ci_test="fisherz_power", max_samples=n_rows, min_detectable_effect=1e9,
                                        effective_sample_size=False, enforce_setpoint_tiers=True),
        "fzp_d10": fzp(0.1, False),
        "fzp_d05_tiers": fzp(0.05, True),
        "fzp_d10_tiers": fzp(0.1, True),
        "fzp_d20_tiers": fzp(0.2, True),
    }


def _report(variables: tuple[str, ...], edges, tiers: bool) -> DiscoveryReport:
    return DiscoveryReport(status="SUCCESS", algorithm="fci", ci_test="kci", alpha=0.05, n_rows_input=100,
                           n_rows_used=100, variables=variables, edges=edges, sampling_strategy="uniform_random",
                           subsampled=False, regime_label="oracle", enforce_setpoint_tiers=tiers,
                           assumptions=("oracle PAG",), limitations=("oracle PAG",))


def identifiable_in_truth(cfg, window: pd.DataFrame, tiers: bool) -> dict[tuple[str, str], bool]:
    """(x, y) -> True if the oracle PAG identifies a non-zero total effect (no implied null)."""
    with contextlib.redirect_stdout(io.StringIO()):  # causal-learn prints BK orientations
        rep = _report(tuple(window.columns), oracle_pag(cfg, tiers), tiers)
    scm = SCMBuilder().fit(window, rep)
    idf = InterventionIdentifier()
    out = {}
    for x, y in itertools.permutations(window.columns, 2):
        r = idf.identify(scm, rep, x, y)
        out[(x, y)] = r.status == "IDENTIFIED" and not r.implied_null_effect
    return out


def _summ(e) -> dict[str, Any]:
    return {"status": e.status, "effect": e.estimated_effect, "ci": [e.ci_lower, e.ci_upper],
            "block": e.diagnostics.get("bootstrap_block_length"), "reason": e.reasoning[0][:160]}


def evaluate_window(cfg, window, *, regime, seed, dag, spec, variant_names, block_rule, n_bootstrap, log):
    variables = tuple(window.columns)
    truth_graph = derive_latent_projected_edges(spec, variables=variables)
    ident_truth = {t: identifiable_in_truth(cfg, window, t) for t in (False, True)}
    est_cfg = dict(n_bootstrap=n_bootstrap, block_length_rule=block_rule)
    est_on = CausalEffectEstimator(EffectEstimatorConfig(**est_cfg))
    est_off = CausalEffectEstimator(EffectEstimatorConfig(test_implied_null=False, **est_cfg))
    identifier = InterventionIdentifier()
    oracle: dict[tuple[str, float], dict[str, float]] = {}
    records, disc = [], {}
    for name, dcfg in variants(len(window)).items():
        if variant_names and name not in variant_names:
            continue
        t0 = time.time()
        with contextlib.redirect_stdout(io.StringIO()):
            report = CausalDiscoveryEngine(dcfg).discover(window, regime_label=regime)
        secs = time.time() - t0
        scm = SCMBuilder().fit(window, report)
        sc = score_discovery_report(report, truth_graph)
        disc[name] = {"edges": [e.notation for e in report.edges], "seconds": round(secs, 2),
                      "skeleton": sorted("|".join(sorted((e.source, e.target))) for e in report.edges),
                      **{k: sc[k] for k in ("skeleton_precision", "skeleton_recall", "skeleton_f1", "fully_oriented_rate",
                                            "ambiguity_rate", "incompatible_rate", "definite_ancestral_claims",
                                            "false_definite_ancestral_claims", "false_definite_claim_edges")}}
        log(f"  {seed} {regime} {name}: P={sc['skeleton_precision']} R={sc['skeleton_recall']} {secs:.1f}s")
        for x, y in itertools.permutations(variables, 2):
            ident = identifier.identify(scm, report, x, y, effect_type="total")
            base = float(window[x].mean())
            target = base + 0.5 * float(window[x].std())
            causal = is_ancestor(dag, x, y)
            if causal:
                key = (x, target)
                if key not in oracle:
                    oracle[key] = structural_do_contrast(cfg, regime, x, target, base, seed=seed)
                truth = oracle[key][y]
            else:
                truth = 0.0
            rec = {"seed": seed, "regime": regime, "variant": name, "treatment": x, "outcome": y,
                   "truth": "causal" if causal else "null", "oracle_effect": truth,
                   "identifiable_in_truth": ident_truth[dcfg.enforce_setpoint_tiers][(x, y)],
                   "identification_status": ident.status, "implied_null_effect": ident.implied_null_effect,
                   "adjustment_set": list(ident.adjustment_set) if ident.adjustment_set is not None else None,
                   "z_valid_in_truth": (is_valid_adjustment_set(dag, x, y, set(ident.adjustment_set))
                                        if ident.adjustment_set is not None else None)}
            if ident.status == "IDENTIFIED":
                kw = dict(target_value=target, baseline_value=base, single_regime_confirmed=True,
                          temporal_continuity_confirmed=True)
                on = est_on.estimate(window, ident, scm, **kw)
                rec["gate_on"] = _summ(on)
                rec["gate_off"] = _summ(est_off.estimate(window, ident, scm, **kw)) if ident.implied_null_effect else rec["gate_on"]
            records.append(rec)
    return records, disc


def _excl0(ci) -> bool:
    return ci[0] is not None and not (ci[0] <= 0.0 <= ci[1])


def summarise(records: list[dict[str, Any]], discovery: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for v in sorted({r["variant"] for r in records}):
        rs = [r for r in records if r["variant"] == v]
        ds = [d[v] for d in discovery.values() if v in d]
        skel = [frozenset(d["skeleton"]) for d in ds]
        jac = [len(a & b) / len(a | b) if (a | b) else 1.0 for a, b in itertools.combinations(skel, 2)]
        row: dict[str, Any] = {
            "variant": v, "windows": len(ds), "pairs": len(rs),
            "skeleton_precision": float(np.mean([d["skeleton_precision"] or 0 for d in ds])),
            "skeleton_recall": float(np.mean([d["skeleton_recall"] or 0 for d in ds])),
            "skeleton_f1": float(np.mean([d["skeleton_f1"] or 0 for d in ds])),
            "fully_oriented_rate": float(np.mean([d["fully_oriented_rate"] or 0 for d in ds])),
            "incompatible_rate": float(np.mean([d["incompatible_rate"] or 0 for d in ds])),
            "false_definite_ancestral_claims": int(sum(d["false_definite_ancestral_claims"] for d in ds)),
            "skeleton_jaccard_across_windows": float(np.mean(jac)) if jac else None,
            "discovery_seconds_mean": float(np.mean([d["seconds"] for d in ds])),
        }
        ident = [r for r in rs if r["identification_status"] == "IDENTIFIED"]
        row["identified"] = len(ident)
        row["identified_non_null"] = sum(1 for r in ident if not r["implied_null_effect"])
        row["false_identification"] = sum(1 for r in ident if r["z_valid_in_truth"] is False)
        row["false_identification_non_null"] = sum(1 for r in ident if r["z_valid_in_truth"] is False and not r["implied_null_effect"])
        for gate in ("gate_off", "gate_on"):
            est = [r for r in ident if r[gate]["status"] == "ESTIMATED"]
            nulls = [r for r in est if r["truth"] == "null"]
            causal = [r for r in est if r["truth"] == "causal"]
            causal_nn = [r for r in causal if abs(r["oracle_effect"]) > 1e-9]
            with_ci = [r for r in causal if r[gate]["ci"][0] is not None]
            p = "" if gate == "gate_on" else "ungated_"
            row[p + "null_false_causal_claims"] = sum(1 for r in nulls if _excl0(r[gate]["ci"]))
            if gate == "gate_off":
                continue
            row["estimates_reported"] = len(est)
            row["estimates_with_invalid_Z"] = sum(1 for r in est if r["z_valid_in_truth"] is False)
            row["causal_pairs"] = sum(1 for r in rs if r["truth"] == "causal")
            row["causal_effects_estimated"] = len(causal)
            row["causal_effects_estimated_non_null_claim"] = sum(1 for r in causal_nn if _excl0(r[gate]["ci"]))
            row["causal_ci_covers_oracle"] = sum(1 for r in with_ci if r[gate]["ci"][0] <= r["oracle_effect"] <= r[gate]["ci"][1])
            row["causal_with_ci"] = len(with_ci)
            row["wrong_sign_causal_claims"] = sum(1 for r in causal_nn if _excl0(r[gate]["ci"])
                                                  and np.sign(r[gate]["effect"]) != np.sign(r["oracle_effect"]))
            rel = [abs(r[gate]["effect"] - r["oracle_effect"]) / abs(r["oracle_effect"]) for r in causal_nn]
            row["causal_median_abs_relative_error"] = float(np.median(rel)) if rel else None
            row["causal_mean_signed_relative_error"] = (float(np.mean([(r[gate]["effect"] - r["oracle_effect"]) / abs(r["oracle_effect"]) for r in causal_nn]))
                                                        if causal_nn else None)
            idt = [r for r in rs if r["identifiable_in_truth"]]
            row["identifiable_in_truth"] = len(idt)
            row["identifiable_recovered"] = sum(1 for r in idt if r.get("gate_on", {}).get("status") == "ESTIMATED")
            row["false_abstention"] = len(idt) - row["identifiable_recovered"]
            why = {"not_identified_from_discovered_graph": 0, "support_positivity_check": 0,
                   "implied_null_gate": 0, "other_estimator_abstention": 0}
            for r in idt:
                g = r.get("gate_on")
                if g is None:
                    why["not_identified_from_discovered_graph"] += 1
                elif g["status"] != "ESTIMATED":
                    reason = g["reason"]
                    key = ("support_positivity_check" if "support" in reason.lower() or "extrapolat" in reason.lower()
                           else "implied_null_gate" if "inconsistent with the data" in reason or "implied" in reason
                           else "other_estimator_abstention")
                    why[key] += 1
            row["false_abstention_by_reason"] = why
        rows.append(row)
    return rows


def run(seeds, config_path: Path, variant_names, block_rule: str, n_bootstrap: int, log=print) -> dict[str, Any]:
    cfg = load_simulator_config(config_path)
    spec = GroundTruthSpec.from_config(cfg)
    dag = true_dag(cfg)
    shift = cfg.regime_shift_timestep
    records, discovery = [], {}
    t0 = time.time()
    for seed in seeds:
        obs = FactorySimulator(cfg, seed=seed).run()
        for regime, window in (("pre_shift", obs.iloc[:shift]), ("post_shift", obs.iloc[shift:])):
            recs, disc = evaluate_window(cfg, window, regime=regime, seed=seed, dag=dag, spec=spec,
                                         variant_names=variant_names, block_rule=block_rule,
                                         n_bootstrap=n_bootstrap, log=log)
            records += recs
            discovery[f"{seed}/{regime}"] = disc
    return {"meta": {"seeds": list(seeds), "config": str(config_path), "block_length_rule": block_rule,
                     "n_bootstrap": n_bootstrap, "seconds": round(time.time() - t0),
                     "target": "window mean + 0.5 SD of the treatment; baseline = window mean",
                     "oracle": "structural Monte Carlo do()-contrast, 200k draws, common random numbers"},
            "summary": summarise(records, discovery), "discovery": discovery, "records": records}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44])
    ap.add_argument("--variants", nargs="*", default=None)
    ap.add_argument("--block-rule", choices=("fixed", "auto"), default="fixed")
    ap.add_argument("--n-bootstrap", type=int, default=200)
    ap.add_argument("--config", type=Path, default=Path("config/simulator.yaml"))
    ap.add_argument("--out", type=Path, default=Path("results/discovery_reliability.json"))
    a = ap.parse_args(argv)
    result = run(tuple(a.seeds), a.config, a.variants, a.block_rule, a.n_bootstrap,
                 log=lambda m: print(m, file=sys.stderr, flush=True))
    a.out.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    print(json.dumps(result["summary"], indent=1))


if __name__ == "__main__":
    main()
