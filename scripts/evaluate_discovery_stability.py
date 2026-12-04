"""Discovery resampling-stability diagnostic on a simulator dataset. Writes results/discovery_stability.json."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from twinie.engine.discovery import DiscoveryConfig
from twinie.engine.simulator import FactorySimulator, load_simulator_config
from twinie.evaluation.discovery_stability import regime_stability

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--runs", type=int, default=5)
    p.add_argument("--samples", type=int, default=400)
    p.add_argument("--tiers", action="store_true", help="enable setpoint-tier background knowledge")
    p.add_argument("--out", type=Path, default=ROOT / "results" / "discovery_stability.json")
    a = p.parse_args()
    cfg = load_simulator_config(ROOT / "config" / "simulator.yaml")
    data = FactorySimulator(cfg, seed=a.seed).run()
    res = regime_stability(data, cfg.regime_shift_timestep, DiscoveryConfig(max_samples=a.samples, enforce_setpoint_tiers=a.tiers),
                           tuple(range(100, 100 + a.runs)))
    res["metadata"] = {"dataset_seed": a.seed, "rows": len(data), "max_samples": a.samples, "enforce_setpoint_tiers": a.tiers}
    a.out.parent.mkdir(exist_ok=True)
    a.out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    for k in ("pre", "post"):
        r = res[k]
        print(f"{k}: skeleton Jaccard {r['skeleton_mean_pairwise_jaccard']:.3f}; "
              f"edges in all runs {sum(e['adjacency_frequency'] == 1 for e in r['edges'])}/{len(r['edges'])}; "
              f"ever directed {sum(e['definitely_directed_runs'] > 0 for e in r['edges'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
