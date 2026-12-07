"""Controlled discovery sweep over sample size, seed, noise, setpoint tracking, CI test and background knowledge.

Offline only (it reads the simulator's ground truth). The ground-truth structure is never modified: noise and
tracking change only the standard deviations of the structural equations' additive terms.

Metric definitions (all over unordered adjacencies of the latent-projected true graph):
  tp/fp/fn            adjacency recovery; precision = tp/(tp+fp), recall = tp/(tp+fn), fdr = fp/(tp+fp)
  orientation_correct true adjacencies recovered AND drawn as a definite arrow in the true direction
  orientation_accuracy = orientation_correct / tp. Circle or undirected marks count as NOT correct, so unresolved
                      edges lower this number; they are also counted in `unresolved_edges` (all predicted edges)
  shd                 fn + fp + (recovered adjacencies that are not exactly the true arrow); a CPDAG-style SHD
Rows with background knowledge: one tiers-on run yields both configurations, because the engine keeps the run
without background knowledge as `observational_edges`. `orientation_correct_excluding_bk` counts only edges whose
marks were learned from the data. Background-knowledge orientation is never counted as observational discovery.
"""
from __future__ import annotations

import csv
import json
import time
from dataclasses import dataclass, replace
from itertools import product
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from twinie.engine.discovery.config import SETPOINT_COLUMNS, DiscoveryConfig
from twinie.engine.discovery.engine import DISCOVERY_COLUMNS, CausalDiscoveryEngine
from twinie.engine.discovery.models import DiscoveredEdge
from twinie.engine.simulator.ground_truth import GroundTruthSpec
from twinie.engine.simulator.simulator import FactorySimulator, SimulatorConfig
from twinie.evaluation.discovery.benchmark import LatentProjectedGraph, derive_latent_projected_edges

BASE_SEED = 1000


@dataclass(frozen=True)
class Cell:
    ci_test: str
    n_rows: int
    seed: int
    noise_scale: float = 1.0      # multiplies temperature/vibration/pressure noise std
    tracking_scale: float = 1.0   # multiplies machine_load/coolant_flow tracking-noise std (larger = weaker setpoint correlation)


def score_edges(edges: Sequence[DiscoveredEdge], truth: LatentProjectedGraph,
                orientation_sources: dict[frozenset, str] | None = None) -> dict[str, Any]:
    """Adjacency, orientation and SHD for one edge set. See the module docstring for definitions."""
    true_dir = {frozenset(e): e for e in truth.directed_edges}
    true_pairs = set(true_dir) | {frozenset(e) for e in truth.bidirected_edges}
    pred = {frozenset((e.source, e.target)): e for e in edges}
    tp = set(pred) & true_pairs
    fp, fn = set(pred) - true_pairs, true_pairs - set(pred)
    correct, correct_obs = 0, 0
    for pair in tp:
        e, t = pred[pair], true_dir.get(pair)
        ok = t is not None and (e.source, e.target) == t and (e.source_endpoint, e.target_endpoint) == ("TAIL", "ARROW")
        if t is not None and (e.source, e.target) == t[::-1] and (e.source_endpoint, e.target_endpoint) == ("ARROW", "TAIL"):
            ok = True
        correct += ok
        correct_obs += ok and (orientation_sources or {}).get(pair, "observational") == "observational"
    unresolved = sum(1 for e in edges if "CIRCLE" in (e.source_endpoint, e.target_endpoint)
                     or (e.source_endpoint, e.target_endpoint) == ("TAIL", "TAIL"))
    n_tp, n_pred, n_true = len(tp), len(pred), len(true_pairs)
    wrong_dir = sum(1 for pair in tp if (e := pred[pair]) and true_dir.get(pair) and not _exact(e, true_dir[pair])
                    and "CIRCLE" not in (e.source_endpoint, e.target_endpoint))
    div = lambda a, b: a / b if b else None
    p, r = div(n_tp, n_tp + len(fp)), div(n_tp, n_tp + len(fn))
    return {
        "edges": n_pred, "tp": n_tp, "fp": len(fp), "fn": len(fn),
        "precision": p, "recall": r, "fdr": div(len(fp), n_pred),
        "f1": div(2 * p * r, p + r) if p is not None and r is not None and p + r else (0.0 if n_tp == 0 and n_pred and n_true else None),
        "adjacency_accuracy": div(n_tp, len(true_pairs | set(pred))),  # Jaccard of adjacency sets
        "orientation_correct": correct, "orientation_accuracy": div(correct, n_tp),
        "orientation_correct_excluding_bk": correct_obs,
        "wrong_direction_edges": wrong_dir, "unresolved_edges": unresolved,
        "shd": len(fp) + len(fn) + (n_tp - correct),
    }


def _exact(e: DiscoveredEdge, t: tuple[str, str]) -> bool:
    return ((e.source, e.target) == t and (e.source_endpoint, e.target_endpoint) == ("TAIL", "ARROW")) or \
           ((e.source, e.target) == t[::-1] and (e.source_endpoint, e.target_endpoint) == ("ARROW", "TAIL"))


def _sim_config(base: SimulatorConfig, cell: Cell) -> SimulatorConfig:
    n = base.sensor_noise
    noise = replace(n, temperature_std=n.temperature_std * cell.noise_scale, vibration_std=n.vibration_std * cell.noise_scale,
                    pressure_std=n.pressure_std * cell.noise_scale,
                    coolant_flow_std=n.coolant_flow_std * cell.tracking_scale,
                    machine_load_std=n.machine_load_std * cell.tracking_scale)
    return replace(base, sensor_noise=noise)


def run_cell(base: SimulatorConfig, cell: Cell, truth: LatentProjectedGraph) -> list[dict[str, Any]]:
    """Run one cell; returns two rows (background knowledge off, on). Failures are recorded, not raised."""
    cfg = _sim_config(base, cell)
    obs = FactorySimulator(cfg, seed=BASE_SEED + cell.seed).run().iloc[: min(cell.n_rows, cfg.regime_shift_timestep)]
    setpoint_corr = {s: float(np.corrcoef(obs[s], obs[s.replace("_setpoint", "") if s != "coolant_setpoint" else "coolant_flow"])[0, 1])
                     for s in SETPOINT_COLUMNS}
    meta = {"ci_test": cell.ci_test, "n_rows": len(obs), "seed": cell.seed, "noise_scale": cell.noise_scale,
            "tracking_scale": cell.tracking_scale,
            "corr_load_setpoint": setpoint_corr["machine_load_setpoint"], "corr_coolant_setpoint": setpoint_corr["coolant_setpoint"]}
    t0 = time.perf_counter()
    try:
        # n_rows are in time order and max_samples == len(obs): no subsampling, so the sample size is the one named.
        report = CausalDiscoveryEngine(DiscoveryConfig(ci_test=cell.ci_test, max_samples=len(obs), seed=cell.seed,
                                                       enforce_setpoint_tiers=True)).discover(obs)
        err = None if report.status == "SUCCESS" else report.reason
    except Exception as exc:  # recorded as a failed cell
        report, err = None, f"{type(exc).__name__}: {exc}"
    runtime = time.perf_counter() - t0
    if report is None or err:
        return [{**meta, "background_knowledge": bk, "runtime_s": runtime, "failure": err} for bk in (False, True)]
    srcs = {frozenset((o.source, o.target)): o.orientation_source for o in report.edge_orientations}
    return [
        {**meta, "background_knowledge": False, "runtime_s": runtime, "failure": None,
         **score_edges(report.observational_edges, truth)},
        {**meta, "background_knowledge": True, "runtime_s": runtime, "failure": None,
         "bk_supplied_edges": sum(s == "background_knowledge" for s in srcs.values()),
         **score_edges(report.edges, truth, srcs)},
    ]  # runtime covers both searches (one engine call)


def run_sweep(base: SimulatorConfig, cells: Sequence[Cell]) -> list[dict[str, Any]]:
    truth = derive_latent_projected_edges(GroundTruthSpec.from_config(base), DISCOVERY_COLUMNS)
    return [row for cell in cells for row in run_cell(base, cell, truth)]


def grid(methods: Sequence[str], sizes: Sequence[int], seeds: Sequence[int], noise: Sequence[float], tracking: Sequence[float]) -> list[Cell]:
    return [Cell(m, n, s, nz, tr) for m, n, s, nz, tr in product(methods, sizes, seeds, noise, tracking)]


def write_outputs(rows: list[dict[str, Any]], out_dir: Path, stem: str = "discovery_sweep") -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with (out_dir / f"{stem}.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    (out_dir / f"{stem}.json").write_text(json.dumps(rows, indent=1, default=float), encoding="utf-8")


def summarize(rows: list[dict[str, Any]], by: Sequence[str] = ("ci_test", "background_knowledge", "n_rows")) -> list[dict[str, Any]]:
    """Mean of each metric over the rows sharing `by`. Cells that failed are counted, never averaged in."""
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault(tuple(r[k] for k in by), []).append(r)
    out = []
    for key, rs in sorted(groups.items(), key=lambda kv: tuple(map(str, kv[0]))):
        ok = [r for r in rs if not r.get("failure")]
        mean = lambda m: float(np.mean([r[m] for r in ok if r.get(m) is not None])) if any(r.get(m) is not None for r in ok) else None
        out.append({**dict(zip(by, key)), "runs": len(rs), "failed": len(rs) - len(ok),
                    **{m: mean(m) for m in ("edges", "tp", "fp", "fn", "precision", "recall", "fdr", "f1", "orientation_accuracy",
                                            "unresolved_edges", "shd", "runtime_s")}})
    return out
