"""Resampling stability of discovery on a fixed dataset (a diagnostic, separate from the discovery result).

Re-runs discovery on the same window with different subsampling seeds and reports how often each adjacency and
each edge state recurs. Frequencies are empirical recurrence counts under row subsampling: they are NOT causal
probabilities, are not calibrated, and do not account for temporal dependence. Needs no ground truth.
"""
from __future__ import annotations

import itertools
import statistics
from dataclasses import replace
from typing import Any

import pandas as pd

from twinie.engine.discovery import CausalDiscoveryEngine, DiscoveryConfig

NOTE = ("Recurrence frequencies under uniform row subsampling, not causal probabilities. A stable edge is not "
        "thereby correct or causal; an unstable edge is weakly supported by this dataset.")


def _mean_jaccard(sets: list[set]) -> float | None:
    if len(sets) < 2:
        return None
    # Two empty skeletons count as identical.
    return statistics.fmean(1.0 if not a | b else len(a & b) / len(a | b) for a, b in itertools.combinations(sets, 2))


def window_stability(
    data: pd.DataFrame, config: DiscoveryConfig | None = None, seeds: tuple[int, ...] = (100, 101, 102, 103, 104),
    regime_label: str | None = None,
) -> dict[str, Any]:
    """Run discovery once per seed on ``data`` and summarise skeleton and orientation stability."""
    if len(seeds) < 2:
        raise ValueError("At least two resampling seeds are required.")
    config = config or DiscoveryConfig()
    order = {v: i for i, v in enumerate(data.columns)}
    states: dict[tuple[str, str], list[str | None]] = {}
    skeletons: list[set] = []
    for seed in seeds:
        report = CausalDiscoveryEngine(replace(config, seed=seed)).discover(data, regime_label=regime_label)
        if report.status != "SUCCESS":
            raise ValueError(f"Discovery failed for seed {seed}: {report.status}")
        run: dict[tuple[str, str], str] = {}
        for e in report.edges:
            flip = order[e.source] > order[e.target]
            a, b = (e.target, e.source) if flip else (e.source, e.target)
            lm, rm = (e.target_endpoint, e.source_endpoint) if flip else (e.source_endpoint, e.target_endpoint)
            run[(a, b)] = f"{lm}-{rm}"
        skeletons.append(set(run))
        for pair in run:
            states.setdefault(pair, [])
        for pair in states:
            states[pair].append(run.get(pair))
    n = len(seeds)
    edges = []
    for pair, seen in sorted(states.items()):
        present = [s for s in seen if s is not None]
        counts: dict[str, int] = {}
        for s in present:
            counts[s] = counts.get(s, 0) + 1
        directed = {k: counts.get(k, 0) for k in ("TAIL-ARROW", "ARROW-TAIL")}
        n_dir = sum(directed.values())
        warnings = []
        if len(present) < n:
            warnings.append(f"adjacency present in only {len(present)}/{n} runs")
        if len(counts) > 1:
            warnings.append("edge state varies across runs")
        if n_dir == 0:
            warnings.append("never definitely directed in any run")
        edges.append({
            "pair": list(pair), "adjacency_frequency": len(present) / n, "state_counts": counts,
            "orientation_agreement": max(directed.values()) / n_dir if n_dir else None,
            "definitely_directed_runs": n_dir, "warnings": warnings,
        })
    return {"n_runs": n, "seeds": list(seeds), "skeleton_mean_pairwise_jaccard": _mean_jaccard(skeletons),
            "edges": edges, "note": NOTE}


def regime_stability(
    data: pd.DataFrame, boundary: int, config: DiscoveryConfig | None = None,
    seeds: tuple[int, ...] = (100, 101, 102, 103, 104),
) -> dict[str, Any]:
    """Stability within the pre- and post-boundary windows, kept separate so regimes are never mixed."""
    if not 0 < boundary < len(data):
        raise ValueError("boundary must lie strictly inside the data.")
    return {
        "boundary": boundary,
        "pre": window_stability(data.iloc[:boundary], config, seeds, "pre"),
        "post": window_stability(data.iloc[boundary:], config, seeds, "post"),
    }
