"""Evaluation-only ground truth: do()-contrasts for any observable and the oracle PAG.

``structural_do_contrast`` evaluates E[Y | do(X=target)] - E[Y | do(X=baseline)] by Monte Carlo through
the simulator's structural equations (common random numbers for both arms, failure as its probability).
The simulator's own ``intervene`` only accepts setpoints; this covers machine_load, coolant_flow and the
sensors too. It mirrors simulator.py; ``tests/test_discovery_reliability.py`` checks it against the
simulator's paired do() runs for the setpoints.

``oracle_pag`` runs FCI with a d-separation oracle on the true DAG (hidden internal_stress marginalised),
i.e. the PAG that perfect discovery would return, so "identifiable in truth" is well defined.

Never import this module from twinie.engine.
"""
from __future__ import annotations

import numpy as np
from causallearn.search.ConstraintBased.FCI import fci
from causallearn.utils.cit import CIT_Base, register_ci_test

from twinie.engine.discovery.engine import DISCOVERY_COLUMNS, _build_setpoint_background_knowledge, map_causal_learn_edge
from twinie.engine.discovery.models import DiscoveredEdge
from twinie.engine.simulator import GroundTruthSpec
from twinie.engine.simulator.simulator import SimulatorConfig
from twinie.evaluation.identification_safety import d_separated

OBSERVABLES = tuple(DISCOVERY_COLUMNS)


def _sigmoid(v: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-v))


def structural_means(cfg: SimulatorConfig, regime: str, do: dict[str, float], n: int = 200_000,
                     seed: int = 0) -> dict[str, float]:
    """E[each observable | do(...)] in one regime (failure: mean failure probability)."""
    rng = np.random.default_rng(seed)
    eq, nz, lim = cfg.structural_equations, cfg.sensor_noise, cfg.operating_limits
    c = cfg.coolant_coefficients.initial if regime == "pre_shift" else cfg.coolant_coefficients.degraded
    e = {k: rng.normal(size=n) for k in ("ls", "l", "cf", "t", "v", "p", "s")}
    u = rng.uniform(eq.coolant_setpoint_min, eq.coolant_setpoint_max, size=n)

    def pick(name: str, value: np.ndarray) -> np.ndarray:
        return np.full(n, float(do[name])) if name in do else value

    ls = pick("machine_load_setpoint", np.clip(eq.load_setpoint_mean + eq.load_setpoint_std * e["ls"], lim.load_min, lim.load_max))
    cs = pick("coolant_setpoint", np.clip(u, lim.coolant_flow_min, lim.coolant_flow_max))
    load = pick("machine_load", np.clip(eq.load_tracking_gain * ls + nz.machine_load_std * e["l"], lim.load_min, lim.load_max))
    cf = pick("coolant_flow", np.clip(eq.coolant_tracking_gain * cs + nz.coolant_flow_std * e["cf"], lim.coolant_flow_min, lim.coolant_flow_max))
    temp = pick("temperature", np.clip(eq.temperature_ambient + eq.temperature_load_coeff * load - c * cf + nz.temperature_std * e["t"],
                                       lim.temperature_min, lim.temperature_max))
    vib = pick("vibration", np.clip(eq.vibration_base + eq.vibration_load_coeff * load + nz.vibration_std * e["v"], lim.vibration_min, lim.vibration_max))
    pres = pick("pressure", np.clip(eq.pressure_base + eq.pressure_load_coeff * load + nz.pressure_std * e["p"], lim.pressure_min, lim.pressure_max))
    stress = np.maximum(0.0, eq.stress_load_coeff * load + eq.stress_vibration_coeff * vib + eq.stress_pressure_coeff * (pres / 100.0)
                        + nz.internal_stress_std * e["s"])
    fm = cfg.failure_model
    fail = pick("failure", _sigmoid(fm.stress_intercept + fm.stress_slope * (stress - fm.stress_reference)))
    vals = {"machine_load_setpoint": ls, "machine_load": load, "coolant_setpoint": cs, "coolant_flow": cf,
            "temperature": temp, "vibration": vib, "pressure": pres, "failure": fail}
    return {k: float(np.mean(v)) for k, v in vals.items()}


def structural_do_contrast(cfg: SimulatorConfig, regime: str, treatment: str, target: float, baseline: float,
                           n: int = 200_000, seed: int = 0) -> dict[str, float]:
    """Contrast for every observable outcome; same seed in both arms (common random numbers)."""
    t = structural_means(cfg, regime, {treatment: target}, n, seed)
    b = structural_means(cfg, regime, {treatment: baseline}, n, seed)
    return {k: t[k] - b[k] for k in OBSERVABLES if k != treatment}


def true_dag(cfg: SimulatorConfig) -> dict[str, tuple[str, ...]]:
    return {k: tuple(v) for k, v in GroundTruthSpec.from_config(cfg).causal_graph.items()}


def oracle_pag(cfg: SimulatorConfig, tiers: bool) -> tuple[DiscoveredEdge, ...]:
    dag = true_dag(cfg)
    names = list(OBSERVABLES)

    class _DSep(CIT_Base):
        def __init__(self, data, **kwargs):
            super().__init__(data, **kwargs)
            self.method = "d_sep_oracle"

        def __call__(self, X, Y, condition_set=None):
            return 1.0 if d_separated(dag, names[X], names[Y], {names[i] for i in (condition_set or [])}) else 0.0

    register_ci_test("d_sep_oracle", _DSep)
    bk = _build_setpoint_background_knowledge(tuple(names)) if tiers else None
    dummy = np.random.default_rng(0).normal(size=(50, len(names)))
    _, edges = fci(dummy, independence_test_method="d_sep_oracle", alpha=0.5, background_knowledge=bk,
                   verbose=False, show_progress=False, node_names=names)
    return tuple(sorted((map_causal_learn_edge(e) for e in edges), key=lambda e: (e.source, e.target)))
