#!/usr/bin/env bash
# Regenerates every result file cited in docs/experiments/SCIENTIFIC_VALIDATION.md. Run from the repository root.
# Sequential on purpose (each step is CPU- and memory-heavy); about two hours on a laptop.
#   PY=.venv/bin/python bash scripts/reproduce_validation.sh     (default PY is the Windows venv)
set -eu
PY=${PY:-.venv/Scripts/python}
export PYTHONPATH=src
V=results/validation
$PY scripts/evaluate_effects.py                                                    # gate ON (default)
$PY scripts/evaluate_effects.py --no-implied-null-gate --output results/effect_evaluation.json
$PY -m twinie.evaluation.conditional_slope --out $V/conditional_slope.json
$PY -m twinie.evaluation.discovery_reliability --seeds 42 43 44 --out results/discovery_reliability.json
$PY -m twinie.evaluation.identification_safety --seeds 42 43 44 --stability-seeds 43 44 45 46 --out results/identification_safety.json
$PY -m twinie.evaluation.discovery_reliability --seeds 42 43 44 --config config/scenarios/noisier_sensors.yaml --out results/discovery_reliability_scenario_b.json
$PY -m twinie.evaluation.discovery_reliability --seeds 45 46 47 48 49 --out results/discovery_reliability_heldout.json
$PY -m twinie.evaluation.bootstrap_coverage --seeds $(seq 100 129) --reps 200 --out results/bootstrap_coverage.json
$PY scripts/benchmark_discovery.py --repeats 3 --samples 400
$PY scripts/evaluate_regime_discovery.py --seeds 42 43 44 --samples 400
$PY scripts/evaluate_gate_isolation.py
$PY -m twinie.evaluation.discovery_reliability --seeds 200 201 202 203 204 --out $V/discovery_reliability_s200.json
$PY -m twinie.evaluation.discovery_reliability --seeds 200 201 202 --config config/scenarios/noisier_sensors.yaml --out $V/discovery_reliability_scenario_b_s200.json
$PY -m twinie.evaluation.identification_safety --seeds 200 201 202 --stability-seeds 203 204 205 206 --out $V/identification_safety_s200.json
$PY -m twinie.evaluation.bootstrap_coverage --seeds $(seq 200 229) --reps 200 --out $V/bootstrap_coverage_s200.json
$PY scripts/summarize_validation.py > /dev/null   # fails loudly if any result file is missing or malformed
