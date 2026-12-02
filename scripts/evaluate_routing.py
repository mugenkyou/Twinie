"""Print the routing decision-quality evaluation (fixed vs adaptive) as Markdown.

    python scripts/evaluate_routing.py          # table
    python scripts/evaluate_routing.py --json   # raw results

Synthetic scenarios only; see src/twinie/evaluation/routing_decisions.py for what this does and does not measure.
"""
from __future__ import annotations

import json
import sys

from twinie.evaluation.routing_decisions import run_evaluation, to_markdown

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # the table uses check marks; Windows consoles default to cp1252
    result = run_evaluation()
    print(json.dumps(result, indent=1, default=str) if "--json" in sys.argv else to_markdown(result))
