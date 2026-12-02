"""Run the seeded end-to-end pipeline against `causaltwin` or `twinie` and print canonical JSON.

Run it once per package and diff the outputs to prove the migration changed no behaviour:

    # Set PYTHONPATH and the config path to a separately checked-out source tree.
    PYTHONPATH=/path/to/causaltwin-source/src python -B scripts/check_parity.py causaltwin /path/to/causaltwin-source/configs/simulator.yaml > a.json
    python -B scripts/check_parity.py twinie config/simulator.yaml > b.json
    diff a.json b.json

The former CausalTwin source is not included in this repository.

Covers: simulator dataset, data quality, regime shift, FCI/KCI discovery (PAG), partial SCM,
identification, g-computation + block bootstrap CIs, abstention, the oracle effect evaluation,
and the correlation trap (temperature -> failure, which is not causal in the simulator).
"""
from __future__ import annotations

import hashlib
import importlib
import json
import sys

MODULES = {
    "causaltwin": {"sim": "causaltwin.engine", "disc": "causaltwin.discovery", "scm": "causaltwin.scm",
                   "mon": "causaltwin.monitoring", "eval": "causaltwin.evaluation"},
    "twinie": {"sim": "twinie.engine.simulator", "disc": "twinie.engine.discovery", "scm": "twinie.engine.scm",
               "mon": "twinie.engine.monitoring", "eval": "twinie.evaluation"},
}
SEED = 42


def main(pkg: str, config_path: str) -> dict:
    m = {k: importlib.import_module(v) for k, v in MODULES[pkg].items()}
    config = m["sim"].load_simulator_config(config_path)
    df = m["sim"].FactorySimulator(config, seed=SEED).run()
    shift = config.regime_shift_timestep
    pre = df.iloc[:shift]

    quality = m["mon"].TelemetryQualityMonitor().assess(df)
    regime = m["mon"].RegimeMonitor().assess(df.iloc[:shift], df.iloc[shift:])

    # Correlation trap: temperature and failure are associated, but temperature does not cause failure.
    report = m["disc"].CausalDiscoveryEngine(m["disc"].DiscoveryConfig()).discover(pre, regime_label="pre_shift")
    scm = m["scm"].SCMBuilder().fit(pre, report)
    ident = m["scm"].InterventionIdentifier().identify(scm, report, "temperature", "failure", effect_type="total")
    target = float(pre["temperature"].mean() + pre["temperature"].std())
    est = m["scm"].CausalEffectEstimator().estimate(
        pre, ident, scm, target_value=target, baseline_value=None,
        single_regime_confirmed=True, temporal_continuity_confirmed=True)

    evaluation = m["eval"].run_effect_evaluation(config, obs_seed=SEED)
    evaluation["evaluation_metadata"].pop("generated_at_utc", None)

    return {
        "dataset_sha256": hashlib.sha256(df.to_csv(index=False).encode()).hexdigest(),
        "dataset_shape": list(df.shape),
        "columns": list(df.columns),
        "temperature_failure_corr_pre_shift": round(float(pre["temperature"].corr(pre["failure"])), 12),
        "data_quality_status": quality.status,
        "regime_status": regime.status,
        "trap": {
            "discovery_status": report.status,
            "edges": sorted(m["disc"].format_edge_notation(e.source, e.target, e.source_endpoint, e.target_endpoint)
                            for e in report.edges),
            "scm_status": scm.status,
            "identification": ident.to_dict(),
            "estimate": est.to_dict(),
        },
        "effect_evaluation": evaluation,
    }


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1], sys.argv[2]), indent=1, sort_keys=True, default=str))
