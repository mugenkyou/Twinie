"""Controlled discovery sweep CLI. Quick mode is cheap and KCI-free of large rows; --full is an explicit opt-in.

  python scripts/benchmark_sweep.py                      # quick: seconds to minutes
  python scripts/benchmark_sweep.py --full               # Fisher-Z grid + bounded KCI grid; long (see report)
Outputs results/sweep/<name>.csv|json and <name>.md (summary tables). Deterministic for a given grid and seeds.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from twinie.engine.simulator.simulator import load_simulator_config
from twinie.evaluation.discovery.sweep import grid, run_sweep, summarize, write_outputs

ROOT = Path(__file__).resolve().parents[1]


def _md(rows, title, by):
    head = list(summarize(rows, by)[0])
    f = lambda v: "—" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v))
    lines = [f"### {title}", "", "| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(f(r[h]) for h in head) + " |" for r in summarize(rows, by)]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--name", default=None)
    ap.add_argument("--methods", nargs="+", default=None)
    ap.add_argument("--sizes", nargs="+", type=int, default=None)
    ap.add_argument("--seeds", type=int, default=None)
    ap.add_argument("--noise", nargs="+", type=float, default=None)
    ap.add_argument("--tracking", nargs="+", type=float, default=None)
    a = ap.parse_args()
    base = load_simulator_config(ROOT / "config" / "simulator.yaml")
    if a.full and a.methods is None:
        # KCI cost grows steeply with rows, so it gets a smaller grid (documented in the report).
        cells = grid(["fisherz_power"], [400, 1000, 2000, 5000], range(5), [0.5, 1.0, 2.0], [0.5, 1.0, 2.0]) \
              + grid(["kci"], [400, 1000], range(3), [1.0], [0.5, 1.0, 2.0])
    else:
        cells = grid(a.methods or ["fisherz_power"], a.sizes or [400, 1000], range(a.seeds or 3), a.noise or [1.0], a.tracking or [1.0])
    name = a.name or ("sweep_full" if a.full else "sweep_quick")
    rows = run_sweep(base, cells)
    out = ROOT / "results" / "sweep"
    write_outputs(rows, out, name)
    md = [f"## Discovery sweep: {name}", f"{len(cells)} cells, {len(rows)} rows (background knowledge off/on per cell). "
          "Synthetic simulator data only; these numbers do not transfer to real plants.\n",
          _md(rows, "By method, background knowledge, rows", ("ci_test", "background_knowledge", "n_rows")),
          _md(rows, "By setpoint-tracking noise", ("ci_test", "background_knowledge", "tracking_scale")),
          _md(rows, "By noise", ("ci_test", "background_knowledge", "noise_scale"))]
    (out / f"{name}.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
