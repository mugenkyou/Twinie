"""End-to-end effect evaluation: discovery -> SCM -> identification -> estimation, scored against simulator do() contrasts.

    python scripts/evaluate_effects.py                       # implied-null gate ON (the estimator default)
    python scripts/evaluate_effects.py --no-implied-null-gate --output results/effect_evaluation.json

Offline and synthetic. The oracle never reaches the pipeline. Abstentions contribute no error figure.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

from twinie.engine.discovery import DiscoveryConfig
from twinie.engine.estimation.estimator import EffectEstimatorConfig
from twinie.engine.simulator.simulator import load_simulator_config
from twinie.evaluation import run_effect_evaluation, write_effect_evaluation_json

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--obs-seed", type=int, default=42)
    p.add_argument("--oracle-repeats", type=int, default=10)
    p.add_argument("--no-implied-null-gate", action="store_true", help="ablation: disable the estimator's implied-null test")
    p.add_argument("--output", type=Path, default=ROOT / "results" / "effect_evaluation_implied_null_gate.json")
    a = p.parse_args()
    cfg = load_simulator_config(ROOT / "config" / "simulator.yaml")
    est = replace(EffectEstimatorConfig(), test_implied_null=not a.no_implied_null_gate)
    report = run_effect_evaluation(cfg, discovery_config=DiscoveryConfig(algorithm="fci", ci_test="kci", seed=a.obs_seed + 100),
                                   estimator_config=est, oracle_repeats=a.oracle_repeats, obs_seed=a.obs_seed)
    write_effect_evaluation_json(report, a.output)
    print(report["summary_counts"], "->", a.output)
