"""Estimator gate-isolation track (constructed PAG fixtures, not discovery) -> results/gate_isolation_evaluation.json.

    python scripts/evaluate_gate_isolation.py [--seed 42] [--oracle-repeats 10]

Offline and synthetic. Keep it apart from the end-to-end evaluation: these graphs are hand-built.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from twinie.engine.simulator.simulator import load_simulator_config
from twinie.evaluation import run_gate_isolation_evaluation

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--oracle-repeats", type=int, default=10)
    parser.add_argument("--output", type=Path, default=ROOT / "results" / "gate_isolation_evaluation.json")
    args = parser.parse_args()
    report = run_gate_isolation_evaluation(load_simulator_config(ROOT / "config" / "simulator.yaml"),
                                           seed=args.seed, oracle_repeats=args.oracle_repeats)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, allow_nan=False, indent=2, sort_keys=True), encoding="utf-8")
    for case in report["cases"]:
        print(f"{case['case_id']}: {case['pipeline_outcome']} error={case['absolute_estimation_error']}")
    print(f"Saved {args.output}")
