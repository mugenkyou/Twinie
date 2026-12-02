#!/usr/bin/env bash
# Reproduces the validation-report measurements. Run from the repository root.
set -u
PY=${PY:-.venv/Scripts/python}
export PYTHONPATH="src"
out=results/validation
$PY -m twinie.evaluation.discovery_reliability --seeds 200 201 202 203 204 --out $out/discovery_reliability_s200.json > $out/discovery_reliability_s200.log 2>&1 &
$PY -m twinie.evaluation.discovery_reliability --seeds 200 201 202 --config config/scenarios/noisier_sensors.yaml --variants kci400 fzp_d05_tiers fzp_d10_tiers fzp_d20_tiers --out $out/discovery_reliability_scenario_b_s200.json > $out/discovery_reliability_scenario_b_s200.log 2>&1 &
$PY -m twinie.evaluation.identification_safety --seeds 200 201 202 --stability-seeds 203 204 205 206 --out $out/identification_safety_s200.json > $out/identification_safety_s200.log 2>&1 &
$PY -m twinie.evaluation.bootstrap_coverage --seeds $(seq 200 229) --out $out/bootstrap_coverage_s200.json > $out/bootstrap_coverage_s200.log 2>&1 &
wait
PYTHONPATH=src $PY -m twinie.evaluation.conditional_slope --reps 20 --out results/validation/conditional_slope.json > results/validation/conditional_slope.log 2>&1
