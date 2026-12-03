"""Fast checks that the committed evaluation results and the validation report still match the code.

The full evaluation takes about two hours (scripts/reproduce_validation.sh, .github/workflows/validation.yml).
These run in seconds: every rendered table must appear verbatim in the report, and the deterministic gate-isolation
track must reproduce its committed JSON.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
import subprocess
import sys

from twinie.engine.simulator.simulator import load_simulator_config
from twinie.evaluation import run_gate_isolation_evaluation

ROOT = Path(__file__).resolve().parents[1]


def test_validation_report_tables_match_the_committed_results() -> None:
    rendered = subprocess.run([sys.executable, str(ROOT / "scripts" / "summarize_validation.py")], check=True,
                              capture_output=True, text=True, encoding="utf-8").stdout
    report = (ROOT / "docs" / "experiments" / "SCIENTIFIC_VALIDATION.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\|.*\|$", rendered, re.M)
    assert rows, "summarize_validation.py rendered no tables"
    stale = [r for r in rows if r not in report]
    assert not stale, f"{len(stale)} table rows differ from the JSON in results/; re-render them. First: {stale[0]}"


def _same(fresh, committed, path: str = "") -> None:
    if isinstance(committed, dict):
        assert fresh.keys() == committed.keys(), path
        for k in committed:
            if "seconds" not in k and "time" not in k:
                _same(fresh[k], committed[k], f"{path}.{k}")
    elif isinstance(committed, list):
        assert len(fresh) == len(committed), path
        for i, (a, b) in enumerate(zip(fresh, committed)):
            _same(a, b, f"{path}[{i}]")
    elif isinstance(committed, float) and not isinstance(fresh, bool):
        # bootstrap percentiles can move in the last digits across BLAS builds
        assert math.isclose(fresh, committed, rel_tol=1e-6, abs_tol=1e-9), f"{path}: {fresh} != {committed}"
    else:
        assert fresh == committed, f"{path}: {fresh!r} != {committed!r}"


def test_gate_isolation_reproduces_its_committed_result() -> None:
    committed = json.loads((ROOT / "results" / "gate_isolation_evaluation.json").read_text(encoding="utf-8"))
    fresh = run_gate_isolation_evaluation(load_simulator_config(ROOT / "config" / "simulator.yaml"),
                                          seed=committed["metadata"]["seed"],
                                          oracle_repeats=committed["metadata"]["oracle_repeats"])
    _same(json.loads(json.dumps(fresh)), committed)

