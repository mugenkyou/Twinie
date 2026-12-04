"""Discovery-stability and identification-yield research. Every variant is an EXPERIMENT, labelled as such.

Nothing here changes a production default or an identification gate: the same identifier and the same estimator run for
every variant, so a difference in yield comes from the discovered graph alone. Ground truth is read only here.

Variants (same simulated plant, same window rows unless stated):
  primary         FCI + power-aware Fisher-Z + setpoint tiers, all rows of the regime window (the documented route)
  cap_N           the same, capped to N rows (matched sample-cap comparison); *_ess_off also turns off the
                  autocorrelation correction, which assumes rows in time order and is not valid on a subsample
  mixed_regimes   a window straddling the regime shift (what skipping regime separation would do)
  lagged          primary plus lag-1 copies of the continuous variables (a separately labelled track)
Stability is compared for uniform row subsampling against contiguous-block resampling.

Usage:  python -m twinie.evaluation.yield_research [--seeds 42 43] [--out results/yield_research.json]
"""
from __future__ import annotations

import argparse
import itertools
import json
import statistics
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from twinie.engine.discovery import CausalDiscoveryEngine, DiscoveryConfig
from twinie.engine.scm import CausalEffectEstimator, InterventionIdentifier, SCMBuilder
from twinie.engine.simulator import FactorySimulator, GroundTruthSpec, load_simulator_config
from twinie.evaluation.discovery.benchmark import derive_latent_projected_edges, score_discovery_report
from twinie.evaluation.identification_safety import SETPOINTS, _ci_excludes_zero, is_ancestor, is_valid_adjustment_set

EXPERIMENTAL = "EXPERIMENTAL: a research variant. It changes no default and no identification gate."
LAG = "__lag1"


def _config(n_rows: int, cap: int | None, ess: bool = True) -> DiscoveryConfig:
    return DiscoveryConfig(algorithm="fci", ci_test="fisherz_power", enforce_setpoint_tiers=True,
                           max_samples=min(cap, n_rows) if cap else n_rows, effective_sample_size=ess)


def add_lags(window: pd.DataFrame) -> pd.DataFrame:
    """Append lag-1 copies of the non-binary columns (first row dropped, so every column has the same length)."""
    cont = [c for c in window.columns if c != "failure"]
    lagged = window[cont].shift(1).add_suffix(LAG)
    return pd.concat([window, lagged], axis=1).iloc[1:].reset_index(drop=True)


def block_resample(data: pd.DataFrame, n_rows: int, block: int, seed: int) -> pd.DataFrame:
    """~n_rows rows made of distinct contiguous blocks kept in time order, so local dependence is preserved."""
    rng = np.random.default_rng(seed)
    starts = np.arange(0, len(data) - block + 1, block)
    take = np.sort(rng.choice(starts, size=min(len(starts), max(1, n_rows // block)), replace=False))
    return pd.concat([data.iloc[s:s + block] for s in take]).reset_index(drop=True)


def _skeleton(report: Any) -> set[frozenset]:
    return {frozenset((e.source, e.target)) for e in report.edges}


def _identification_row(window: pd.DataFrame, report: Any, dag: dict, log: Callable) -> dict[str, Any]:
    scm = SCMBuilder().fit(window, report)
    ident, est = InterventionIdentifier(), CausalEffectEstimator()
    base = [c for c in window.columns if not c.endswith(LAG)]  # truth is only defined for same-time variables
    n_ident = invalid = false_claims = pairs = identified_causal = 0
    for x, y in itertools.permutations(base, 2):
        pairs += 1
        r = ident.identify(scm, report, x, y, effect_type="total")
        if r.status != "IDENTIFIED":
            continue
        n_ident += 1
        causal = is_ancestor(dag, x, y)
        identified_causal += causal
        invalid += bool(r.adjustment_set is not None and is_valid_adjustment_set(dag, x, y, set(r.adjustment_set)) is False)
        if not causal:
            e = est.estimate(window, r, scm, target_value=float(window[x].mean() + 0.5 * window[x].std()),
                             baseline_value=None, single_regime_confirmed=True, temporal_continuity_confirmed=True)
            false_claims += int(e.status == "ESTIMATED" and _ci_excludes_zero(e.ci_lower, e.ci_upper))
    return {"pairs": pairs, "identified": n_ident, "identified_true_causal": identified_causal,
            "identified_with_invalid_adjustment_set": invalid, "null_pairs_claimed_causal_by_estimate": false_claims}


def run_variant(name: str, window: pd.DataFrame, cap: int | None, spec: GroundTruthSpec, dag: dict, log: Callable,
                ess: bool = True) -> dict[str, Any]:
    data = add_lags(window) if name == "lagged" else window
    kw = {"columns": tuple(data.columns), "exogenous": SETPOINTS} if name == "lagged" else {}  # generic path for the new columns
    report = CausalDiscoveryEngine(_config(len(data), cap, ess), **kw).discover(data, regime_label=name)
    out: dict[str, Any] = {"variant": name, "effective_sample_size": ess, "label": EXPERIMENTAL, "rows_in": len(data), "rows_used": report.n_rows_used,
                           "status": report.status, "edges": len(report.edges)}
    if report.status != "SUCCESS":
        return out
    if name != "lagged":  # lag columns have no ground-truth edges to score against
        sc = score_discovery_report(report, derive_latent_projected_edges(spec, variables=report.variables))
        out.update({k: sc[k] for k in ("skeleton_precision", "skeleton_recall", "false_definite_ancestral_claims")})
    out.update(_identification_row(data, report, dag, log))
    log(f"    {name}: {out['edges']} edges, identified {out['identified']}/{out['pairs']}")
    return out


def stability_comparison(window: pd.DataFrame, n_rows: int, block: int, seeds: tuple[int, ...]) -> dict[str, Any]:
    cfg = _config(n_rows, n_rows, ess=False)  # the autocorrelation correction is not valid on re-sampled rows
    result: dict[str, Any] = {"rows_per_run": n_rows, "block_length": block, "runs": len(seeds), "label": EXPERIMENTAL}
    for kind in ("uniform_rows", "contiguous_blocks"):
        skeletons = []
        for s in seeds:
            data = window if kind == "uniform_rows" else block_resample(window, n_rows, block, s)
            rep = CausalDiscoveryEngine(replace(cfg, seed=s, max_samples=n_rows)).discover(data)
            skeletons.append(_skeleton(rep))
        freq: dict[frozenset, int] = {}
        for sk in skeletons:
            for e in sk:
                freq[e] = freq.get(e, 0) + 1
        jac = [len(a & b) / len(a | b) if a | b else 1.0 for a, b in itertools.combinations(skeletons, 2)]
        result[kind] = {"mean_pairwise_jaccard": round(statistics.fmean(jac), 3),
                        "adjacencies_in_every_run": sum(v == len(seeds) for v in freq.values()),
                        "adjacencies_in_some_runs_only": sum(v < len(seeds) for v in freq.values())}
    return result


def run(seeds: tuple[int, ...], config_path: Path, log: Callable = print) -> dict[str, Any]:
    cfg = load_simulator_config(config_path)
    spec = GroundTruthSpec.from_config(cfg)
    dag = {k: tuple(v) for k, v in spec.causal_graph.items()}
    shift = cfg.regime_shift_timestep
    rows, stab = [], []
    for seed in seeds:
        obs = FactorySimulator(cfg, seed=seed).run()
        pre = obs.iloc[:shift].reset_index(drop=True)
        log(f"seed {seed}")
        plan = [("primary", pre, None), ("cap_400", pre, 400), ("cap_1500", pre, 1500), ("cap_400_ess_off", pre, 400), ("cap_1500_ess_off", pre, 1500), ("lagged", pre, None),
                ("mixed_regimes", obs.iloc[shift - shift // 2: shift + shift // 2].reset_index(drop=True), None)]
        for name, window, cap in plan:
            rows.append({"seed": seed, **run_variant(name.replace("_ess_off", ""), window, cap, spec, dag, log, ess="ess_off" not in name)})
            rows[-1]["variant"] = name
        stab.append({"seed": seed, **stability_comparison(pre, 1500, 50, tuple(range(100, 105)))})
    return {"experimental": EXPERIMENTAL, "seeds": list(seeds), "variants": rows, "stability": stab,
            "note": "Synthetic plant only. Yield (identified pairs) is not accuracy: see the invalid-set and false-claim counts."}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", type=int, nargs="+", default=[42, 43])
    ap.add_argument("--config", type=Path, default=Path("config/simulator.yaml"))
    ap.add_argument("--out", type=Path, default=Path("results/yield_research.json"))
    a = ap.parse_args(argv)
    result = run(tuple(a.seeds), a.config, lambda m: print(m, file=sys.stderr, flush=True))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    print(json.dumps(result, indent=1, default=str))


if __name__ == "__main__":
    main()
