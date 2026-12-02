"""Bootstrap reliability: interval coverage of the g-computation estimator under different block rules.

Discovery and identification are bypassed: each estimand uses a fixed, known-valid adjustment set, so
the only thing measured is whether the bootstrap interval covers the true effect at its nominal 95%.

Scenarios
* factory  - the simulator on fresh seeds (not the seeds used to develop Phase 1.5/2), both regimes.
             Truth: paired simulator do() runs for setpoint treatments; structural coefficients for
             machine_load and coolant_flow (linear outcomes; clipping ignored, it is rarely active).
* ar1_null / ar1_causal / plateau_null - two-column synthetic series with strong autocorrelation
             (the case where row-level resampling is known to fail), truth known by construction.

Rules: iid row bootstrap, moving blocks of 50 (the default), moving blocks of 200, and the
Politis-White automatic length on the estimator's score series ("auto").

Usage: python -m twinie.evaluation.bootstrap_coverage [--seeds 100..129] [--reps 200]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from twinie.engine.discovery.models import DiscoveryReport
from twinie.engine.scm import CausalEffectEstimator, EffectEstimatorConfig, InterventionIdentifier, SCMBuilder
from twinie.engine.simulator import FactorySimulator, GroundTruthSpec, load_simulator_config
from twinie.evaluation.estimation.effect_evaluation import _compute_paired_oracle_contrast_df

RULES: dict[str, dict[str, Any]] = {
    "iid": {"temporal": False, "config": {}},
    "fixed50": {"temporal": True, "config": {"block_size": 50}},
    "fixed200": {"temporal": True, "config": {"block_size": 200}},
    "auto": {"temporal": True, "config": {"block_length_rule": "auto"}},
}


def _ident(df: pd.DataFrame, x: str, y: str, z: tuple[str, ...]):
    """An IDENTIFIED result with a caller-fixed adjustment set (evaluation only; bypasses discovery)."""
    report = DiscoveryReport(
        status="SUCCESS", algorithm="fci", ci_test="kci", alpha=0.05, n_rows_input=len(df),
        n_rows_used=len(df), variables=tuple(df.columns), edges=(), sampling_strategy="uniform_random",
        subsampled=False, regime_label="coverage", enforce_setpoint_tiers=False,
        assumptions=("adjustment set fixed by the evaluation",), limitations=("evaluation only",))
    scm = SCMBuilder().fit(df, report)
    ident = InterventionIdentifier().identify(scm, report, x, y)
    return replace(ident, adjustment_set=z, implied_null_effect=False), scm


def _estimate_all_rules(df, x, y, z, target, baseline, truth, n_boot) -> list[dict[str, Any]]:
    ident, scm = _ident(df, x, y, z)
    out = []
    for rule, spec in RULES.items():
        est = CausalEffectEstimator(EffectEstimatorConfig(n_bootstrap=n_boot, **spec["config"])).estimate(
            df, ident, scm, target_value=target, baseline_value=baseline,
            single_regime_confirmed=True, temporal_continuity_confirmed=spec["temporal"])
        out.append({"rule": rule, "status": est.status, "effect": est.estimated_effect,
                    "ci": [est.ci_lower, est.ci_upper], "truth": truth, "method": est.bootstrap_method,
                    "block": est.diagnostics.get("bootstrap_block_length")})
    return out


def factory_records(seeds, n_boot: int, log=print) -> list[dict[str, Any]]:
    cfg = load_simulator_config(Path("config/simulator.yaml"))
    coeff = GroundTruthSpec.from_config(cfg).coefficients
    eq = coeff["structural_equations"]
    cool = {"pre_shift": cfg.coolant_coefficients.initial, "post_shift": cfg.coolant_coefficients.degraded}
    load_b, load_t = 0.60, 0.70
    cool_b, cool_t = 22.5, 26.1
    oracle = {}
    for i, regime in enumerate(("pre_shift", "post_shift")):
        for x, (t, b) in (("machine_load_setpoint", (load_t, load_b)), ("coolant_setpoint", (cool_t, cool_b))):
            o = _compute_paired_oracle_contrast_df(cfg, regime_label=regime, treatment=x, target_value=t,
                                                   baseline_value=b, n_samples=5000, n_repeats=20,
                                                   base_seed=90_000 + 100 * i)
            oracle[(regime, x)] = {"temperature": float(o["delta_temperature_mean"].mean()),
                                   "failure": float(o["delta_failure_rate"].mean()),
                                   "failure_mc_se": float(o["delta_failure_rate"].std(ddof=1) / np.sqrt(len(o)))}
    estimands = lambda regime: [  # noqa: E731
        ("machine_load_setpoint", "temperature", (), load_t, load_b, oracle[(regime, "machine_load_setpoint")]["temperature"]),
        ("machine_load_setpoint", "failure", (), load_t, load_b, oracle[(regime, "machine_load_setpoint")]["failure"]),
        ("coolant_setpoint", "temperature", (), cool_t, cool_b, oracle[(regime, "coolant_setpoint")]["temperature"]),
        ("coolant_setpoint", "machine_load_setpoint", (), cool_t, cool_b, 0.0),
        ("machine_load", "temperature", ("coolant_flow",), load_t, load_b, eq["temperature_load_coeff"] * (load_t - load_b)),
        ("coolant_flow", "temperature", ("machine_load",), cool_t, cool_b, -cool[regime] * (cool_t - cool_b)),
    ]
    recs = []
    for seed in seeds:
        obs = FactorySimulator(cfg, seed=seed).run()
        sh = cfg.regime_shift_timestep
        for regime, w in (("pre_shift", obs.iloc[:sh]), ("post_shift", obs.iloc[sh:])):
            for x, y, z, t, b, truth in estimands(regime):
                for r in _estimate_all_rules(w, x, y, z, t, b, truth, n_boot):
                    recs.append({"scenario": "factory", "estimand": f"{x}->{y}|{list(z)}", "regime": regime,
                                 "seed": seed, **r})
        log(f"factory seed {seed} done")
    return recs, oracle


def _plateau(rng, n, p=0.015):
    v = np.empty(n)
    cur = rng.uniform(10, 35)
    for t in range(n):
        if rng.random() < p:
            cur = rng.uniform(10, 35)
        v[t] = cur
    return v + rng.normal(0, 0.25, n)


def _ar1(rng, n, phi=0.95):
    e = rng.normal(size=n)
    v = np.empty(n)
    v[0] = e[0] / np.sqrt(1 - phi * phi)
    for t in range(1, n):
        v[t] = phi * v[t - 1] + e[t]
    return v


def synthetic_records(reps: int, n_boot: int, n: int = 2000, log=print) -> list[dict[str, Any]]:
    recs = []
    for name in ("ar1_null", "ar1_causal", "plateau_null"):
        for rep in range(reps):
            rng = np.random.default_rng(1_000_000 + rep)
            if name == "plateau_null":
                x, y, beta = _plateau(rng, n), _plateau(rng, n), 0.0
            else:
                beta = 0.5 if name == "ar1_causal" else 0.0
                x = _ar1(rng, n)
                y = beta * x + _ar1(rng, n)
            df = pd.DataFrame({"X": x, "Y": y}, index=pd.Index(np.arange(n, dtype=np.int64), name="t"))
            b, t = float(np.mean(x)), float(np.mean(x) + 0.5 * np.std(x))
            for r in _estimate_all_rules(df, "X", "Y", (), t, b, beta * (t - b), n_boot):
                recs.append({"scenario": name, "estimand": "X->Y", "regime": "-", "seed": rep, **r})
        log(f"synthetic {name} done")
    return recs


def summarise(recs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    keys = sorted({(r["scenario"], r["estimand"], r["regime"], r["rule"]) for r in recs})
    for sc, es, rg, rule in keys:
        rs = [r for r in recs if (r["scenario"], r["estimand"], r["regime"], r["rule"]) == (sc, es, rg, rule)]
        ok = [r for r in rs if r["ci"][0] is not None]
        cover = [r["ci"][0] <= r["truth"] <= r["ci"][1] for r in ok]
        excl0 = [not (r["ci"][0] <= 0.0 <= r["ci"][1]) for r in ok]
        rows.append({
            "scenario": sc, "estimand": es, "regime": rg, "rule": rule, "n": len(rs),
            "no_interval": len(rs) - len(ok),
            "coverage": round(float(np.mean(cover)), 3) if ok else None,
            "ci_excludes_0_rate": round(float(np.mean(excl0)), 3) if ok else None,
            "mean_width": float(np.mean([r["ci"][1] - r["ci"][0] for r in ok])) if ok else None,
            "mean_bias": float(np.mean([r["effect"] - r["truth"] for r in rs if r["effect"] is not None])) if rs else None,
            "mean_block": float(np.mean([r["block"] for r in rs if r["block"]])) if any(r["block"] for r in rs) else None,
        })
    return rows


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", type=int, nargs="+", default=list(range(100, 130)))
    ap.add_argument("--reps", type=int, default=200, help="synthetic replications per scenario")
    ap.add_argument("--n-bootstrap", type=int, default=200)
    ap.add_argument("--out", type=Path, default=Path("results/bootstrap_coverage.json"))
    a = ap.parse_args(argv)
    log = lambda m: print(m, file=sys.stderr, flush=True)  # noqa: E731
    t0 = time.time()
    syn = synthetic_records(a.reps, a.n_bootstrap, log=log)
    fac, oracle = factory_records(a.seeds, a.n_bootstrap, log=log)
    recs = syn + fac
    result = {"meta": {"seeds": a.seeds, "synthetic_reps": a.reps, "n_bootstrap": a.n_bootstrap,
                       "seconds": round(time.time() - t0), "oracle": {f"{k[0]}/{k[1]}": v for k, v in oracle.items()}},
              "summary": summarise(recs), "records": recs}
    a.out.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    for row in result["summary"]:
        print(json.dumps(row))


if __name__ == "__main__":
    main()
