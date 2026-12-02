"""Validation of the conditional slope diagnostic (twinie.engine.diagnostics.conditional_slope).

Scenarios, each with a known true slope difference:
* sim_degradation - the factory simulator with the coolant coefficient changed from 0.85 to 0.85 (no change),
  0.75, 0.65 or 0.45 at the regime shift. Windows of `--rows` rows on each side of the shift.
  Truth: temperature = ... - coefficient * coolant_flow, so the true difference is 0.85 - degraded
  (operating-limit clipping of temperature is rare at these settings and ignored).
* composition - synthetic. Same true slope in both windows, but in the second window coolant follows load
  (operators raise cooling under load), so load confounds the marginal coolant-temperature relationship.
* autocorrelated - synthetic. Same true slope; coolant moves in long plateaus and the noise is AR(1), phi 0.9.
  Tests whether the interval is honest when rows are dependent.
* curved - synthetic. temperature depends on coolant quadratically, and the windows cover different coolant
  ranges. The true *mechanism* is unchanged, yet the linear slopes differ: the diagnostic should warn.
* small - the simulator with 120-row windows: the diagnostic should report INSUFFICIENT_DATA.

Methods: `conditional` (controls = machine_load, block bootstrap, automatic length), the baseline `marginal`
(no controls) and `conditional_iid` (controls, block length 1, i.e. an ordinary row bootstrap).

Usage: python -m twinie.evaluation.conditional_slope [--reps 20] [--rows 1000] [--out results/...json]
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
import time
from typing import Any

import numpy as np
import pandas as pd

from twinie.engine.diagnostics.conditional_slope import ConditionalSlopeConfig, conditional_slope
from twinie.engine.simulator import FactorySimulator, load_simulator_config

METHODS = {
    "conditional": {"controls": ("machine_load",), "block_length": None},
    "marginal": {"controls": (), "block_length": None},
    "conditional_iid": {"controls": ("machine_load",), "block_length": 1},
}


def _sim_windows(cfg_path: Path, degraded: float, seed: int, rows: int) -> list[tuple[str, pd.DataFrame]]:
    cfg = load_simulator_config(cfg_path)
    cfg = replace(cfg, coolant_coefficients=replace(cfg.coolant_coefficients, degraded=degraded))
    df = FactorySimulator(cfg, seed=seed).run()
    t = cfg.regime_shift_timestep
    return [("before", df.iloc[t - rows:t]), ("after", df.iloc[t:t + rows])]


def _plateaus(rng: np.random.Generator, n: int, lo: float, hi: float, p: float = 0.015) -> np.ndarray:
    jumps = rng.random(n) < p
    levels = rng.uniform(lo, hi, size=int(jumps.sum()) + 1)
    return levels[np.cumsum(jumps)]


def _synthetic(kind: str, rng: np.random.Generator, rows: int) -> list[tuple[str, pd.DataFrame]]:
    out = []
    for w in ("before", "after"):
        load = np.clip(rng.normal(0.6, 0.2, rows), 0.1, 1.0)
        noise = rng.normal(0, 0.75, rows)
        if kind == "composition":
            coolant = (np.clip(10 + 25 * load + rng.normal(0, 1.0, rows), 5, 40) if w == "after"
                       else _plateaus(rng, rows, 10, 35))
        elif kind == "autocorrelated":
            coolant = _plateaus(rng, rows, 10, 35)
            e = np.empty(rows)
            e[0] = noise[0]
            for i in range(1, rows):
                e[i] = 0.9 * e[i - 1] + noise[i] * np.sqrt(1 - 0.81)
            noise = e * 3.0
        elif kind == "curved":
            coolant = _plateaus(rng, rows, 10, 20) if w == "before" else _plateaus(rng, rows, 25, 35)
        else:
            raise ValueError(kind)
        coolant = coolant + rng.normal(0, 0.25, rows)
        effect = -0.02 * coolant ** 2 if kind == "curved" else -0.85 * coolant
        temp = 45 + 65 * load + effect + noise
        out.append((w, pd.DataFrame({"machine_load": load, "coolant_flow": coolant, "temperature": temp})))
    return out


def _run_methods(windows, truth: float | None, n_boot: int, seed: int) -> list[dict[str, Any]]:
    recs = []
    for name, m in METHODS.items():
        cfg = ConditionalSlopeConfig(treatment="coolant_flow", outcome="temperature", n_bootstrap=n_boot,
                                     seed=seed, **m)
        r = conditional_slope(windows, cfg)
        c = r["comparisons"][0]
        recs.append({"method": name, "status": r["status"], "verdict": c["verdict"], "difference": c["difference"],
                     "ci": c["ci"], "truth": truth, "warnings": c["warnings"],
                     "block_lengths": [w["block_length"] for w in r["windows"]]})
    return recs


def run(reps: int, rows: int, n_boot: int, cfg_path: Path, log=print) -> dict[str, Any]:
    records = []
    for degraded in (0.85, 0.75, 0.65, 0.45):
        for i in range(reps):
            seed = 300 + i
            for r in _run_methods(_sim_windows(cfg_path, degraded, seed, rows), 0.85 - degraded, n_boot, seed):
                records.append({"scenario": f"sim_degradation_{degraded}", "seed": seed, **r})
        log(f"sim_degradation {degraded} done")
    for kind, truth in (("composition", 0.0), ("autocorrelated", 0.0), ("curved", None)):
        for i in range(reps):
            seed = 400 + i
            for r in _run_methods(_synthetic(kind, np.random.default_rng(seed), rows), truth, n_boot, seed):
                records.append({"scenario": kind, "seed": seed, **r})
        log(f"{kind} done")
    for i in range(reps):
        seed = 500 + i
        for r in _run_methods(_sim_windows(cfg_path, 0.45, seed, 120), 0.40, n_boot, seed):
            records.append({"scenario": "small_120_rows", "seed": seed, **r})
    return {"meta": {"reps": reps, "rows_per_window": rows, "n_bootstrap": n_boot, "config": str(cfg_path),
                     "seeds": {"simulator": [300, 300 + reps - 1], "synthetic": [400, 400 + reps - 1],
                               "small": [500, 500 + reps - 1]}},
            "summary": summarise(records), "records": records}


def summarise(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for (scenario, method), g in pd.DataFrame(records).groupby(["scenario", "method"], sort=False):
        assessed = g[g["ci"].notna()]
        row: dict[str, Any] = {"scenario": scenario, "method": method, "runs": len(g),
                               "assessed": len(assessed), "status_counts": g["status"].value_counts().to_dict(),
                               "flagged_difference": int((g["verdict"] == "slope_differs").sum()),
                               "runs_with_warnings": int(g["warnings"].map(bool).sum())}
        truth = g["truth"].iloc[0]
        if truth is not None and not pd.isna(truth) and len(assessed):
            lo = assessed["ci"].map(lambda c: c[0])
            hi = assessed["ci"].map(lambda c: c[1])
            row["true_difference"] = float(truth)
            row["covered"] = int(((lo <= truth) & (truth <= hi)).sum())
            row["mean_abs_error"] = float((assessed["difference"] - truth).abs().mean())
        rows.append(row)
    return rows


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--reps", type=int, default=20)
    ap.add_argument("--rows", type=int, default=1000, help="rows per window")
    ap.add_argument("--n-bootstrap", type=int, default=300)
    ap.add_argument("--config", type=Path, default=Path("config/simulator.yaml"))
    ap.add_argument("--out", type=Path, default=Path("results/conditional_slope.json"))
    a = ap.parse_args(argv)
    t0 = time.time()
    result = run(a.reps, a.rows, a.n_bootstrap, a.config, log=lambda m: print(m, file=sys.stderr, flush=True))
    result["meta"]["seconds"] = round(time.time() - t0)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    for row in result["summary"]:
        print(json.dumps(row))


if __name__ == "__main__":
    main()
