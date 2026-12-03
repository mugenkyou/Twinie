"""Render markdown tables from the committed evaluation JSONs (nothing is typed by hand).

    python scripts/summarize_validation.py > /tmp/tables.md

Run after `scripts/reproduce_validation.sh`. Reads results/*.json and results/validation/*.json only.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1] / "results"


def load(name: str):
    return json.loads((R / name).read_text(encoding="utf-8"))


def f(x, nd=3):
    return "n/a" if x is None else (f"{x:.{nd}f}" if isinstance(x, float) else str(x))


def table(head, rows):
    esc = lambda c: str(c).replace("|", "\\|")  # noqa: E731  a pipe inside a cell would split the column
    out = ["| " + " | ".join(esc(h) for h in head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(esc(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def ratio(a, b):
    return f"{a}/{b}"


def discovery(name: str) -> str:
    d = load(name)
    m = d["meta"]
    head = ["variant", "windows", "skel. P", "skel. R", "fully oriented", "false definite", "false-ident. (non-null)",
            "causal est. / identifiable", "CI covers oracle", "median |rel err|", "false abstentions"]
    rows = []
    for s in d["summary"]:
        rows.append([s["variant"], s["windows"], f(s["skeleton_precision"], 2), f(s["skeleton_recall"], 2),
                     f(s["fully_oriented_rate"], 2), s["false_definite_ancestral_claims"],
                     f"{s['false_identification']} ({s['false_identification_non_null']})",
                     ratio(s["causal_effects_estimated"], s["identifiable_in_truth"]),
                     ratio(s["causal_ci_covers_oracle"], s["causal_with_ci"]),
                     f(s["causal_median_abs_relative_error"], 4), s["false_abstention"]])
    return f"Seeds {m['seeds']}, config `{m['config']}`.\n\n" + table(head, rows)


def pooled_attribution(names: list[str]) -> str:
    """False abstentions by the stage that caused them, and CI coverage, pooled over several result files."""
    acc: dict[str, dict] = {}
    for n in names:
        for s in load(n)["summary"]:
            a = acc.setdefault(s["variant"], {"truth": 0, "est": 0, "cov": 0, "ci": 0, "false_abs": 0, "by": {}})
            a["truth"] += s["identifiable_in_truth"]; a["est"] += s["causal_effects_estimated"]
            a["cov"] += s["causal_ci_covers_oracle"]; a["ci"] += s["causal_with_ci"]; a["false_abs"] += s["false_abstention"]
            for k, v in s["false_abstention_by_reason"].items():
                a["by"][k] = a["by"].get(k, 0) + v
    head = ["variant", "identifiable in truth", "recovered", "false abstentions", "discovery/identification (not identified from graph)",
            "estimation (support / positivity)", "estimation (other)", "CI covers oracle"]
    rows = [[v, a["truth"], a["est"], a["false_abs"], a["by"].get("not_identified_from_discovered_graph", 0),
             a["by"].get("support_positivity_check", 0), a["by"].get("other_estimator_abstention", 0),
             f"{a['cov']}/{a['ci']} ({a['cov'] / a['ci']:.0%})" if a["ci"] else "n/a"] for v, a in acc.items()]
    return "Pooled over " + ", ".join(f"`{n}`" for n in names) + ".\n\n" + table(head, rows)


def identification(name: str) -> str:
    d = load(name)
    head = ["variant", "gate", "false identifications", "null-pair false causal claims", "estimates w/ invalid Z",
            "oracle-causal abstained", "oracle CI covers truth", "oracle mean |err|"]
    rows = []
    for s in d["summary"]:
        rows.append([s["variant"], s["gate"], f"{s['false_identification']}/{s['identified']}",
                     ratio(s["null_false_causal_claims"], s["null_pairs"]), s["estimates_with_invalid_Z"],
                     ratio(s["oracle_causal_abstained"], s["oracle_causal_pairs"]),
                     ratio(s["oracle_causal_ci_covers_truth"], s["oracle_causal_with_ci"]), f(s["oracle_mean_abs_error"], 4)])
    return f"Seeds {d['meta']['seeds']}, stability seeds {d['meta']['stability_seeds']}.\n\n" + table(head, rows)


def effects(name: str) -> str:
    d = load(name)
    md, c = d["evaluation_metadata"], d["summary_counts"]
    head = ["regime", "treatment → outcome", "outcome", "identification", "estimate / oracle", "reason"]
    rows = []
    for e in d["evaluations"]:
        est = "—" if e["estimated_effect"] is None else f"{e['estimated_effect']:.3f} / {e['oracle_effect']:.3f}"
        why = (e["abstention_reason"] or [""])[0][:110]
        rows.append([e["regime_label"], f"{e['treatment']} → {e['outcome']}", e["pipeline_outcome"],
                     e["identification_status"], est, why])
    return (f"{md['discovery_algorithm']}/{md['ci_test']}, obs seed {md['obs_seed']}, {md['oracle_repeats']} oracle repeats. "
            f"Counts: {c}.\n\n" + table(head, rows))


def coverage(name: str) -> str:
    d = load(name)
    head = ["scenario", "estimand", "rule", "n", "coverage", "CI excludes 0", "mean width", "mean bias"]
    rows = [[s["scenario"], s["estimand"] + (f" ({s['regime']})" if s["regime"] != "-" else ""), s["rule"], s["n"],
             f(s["coverage"], 3), f(s["ci_excludes_0_rate"], 3), f(s["mean_width"], 3), f(s["mean_bias"], 3)]
            for s in d["summary"]]
    return f"Seeds {d['meta']['seeds'][0]}–{d['meta']['seeds'][-1]}, {d['meta']['synthetic_reps']} synthetic reps, " \
           f"{d['meta']['n_bootstrap']} bootstrap replicates.\n\n" + table(head, rows)


def slope(name: str) -> str:
    d = load(name)
    head = ["scenario", "method", "assessed", "flagged difference", "true diff.", "CI covers truth", "mean |err|"]
    rows = [[s["scenario"], s["method"], ratio(s["assessed"], s["runs"]), s["flagged_difference"], f(s.get("true_difference"), 2),
             "—" if s.get("covered") is None else ratio(s["covered"], s["assessed"]), f(s.get("mean_abs_error"), 4)]
            for s in d["summary"]]
    return table(head, rows)


def benchmark() -> str:
    d = load("discovery_benchmark.json")
    head = ["regime", "algorithm / CI", "tiers", "skel. P", "skel. R", "fully oriented", "false definite", "runs"]
    rows = [[a["regime_label"], f"{a['algorithm']}/{a['ci_test']}", a["enforce_setpoint_tiers"], f(a["mean_skeleton_precision"], 2),
             f(a["mean_skeleton_recall"], 2), f(a["mean_fully_oriented_rate"], 2),
             f(a["mean_false_definite_ancestral_claims"], 2), a["n_runs"]] for a in d["aggregated_results"]]
    return table(head, rows)


def regime() -> str:
    d = load("regime_discovery_evaluation.json")
    head = ["window", "track", "adjacency P", "adjacency R", "directed recall", "correctly unresolved true edges",
            "mis-oriented true edges", "false direct temperature→failure", "runs"]
    rows = [[a["scenario"], a["track"], f(a["mean_adjacency_precision"], 2), f(a["mean_adjacency_recall"], 2),
             f(a["mean_directed_edge_recall"], 2), f(a["mean_correctly_unresolved_true_edges"], 1),
             f(a["mean_incorrectly_oriented_true_edges"], 1), f(a["mean_false_direct_temperature_failure_claim_count"], 1),
             a["n_runs"]] for a in d["aggregated_results"]]
    return table(head, rows)


def gate_isolation() -> str:
    d = load("gate_isolation_evaluation.json")
    head = ["case", "outcome", "estimate / oracle", "reason"]
    rows = []
    for c in d["cases"]:
        est = "—" if c["estimated_effect"] is None else f"{c['estimated_effect']:.3f} / {c['oracle_effect']:.3f}"
        rows.append([c["case_id"], c["pipeline_outcome"], est, (c["abstention_reason"] or [""])[0][:110]])
    return f"Summary {d['summary']}.\n\n" + table(head, rows)


SECTIONS = [
    ("Effect evaluation, implied-null gate ON (default)", lambda: effects("effect_evaluation_implied_null_gate.json")),
    ("Effect evaluation, implied-null gate OFF (ablation)", lambda: effects("effect_evaluation.json")),
    ("Discovery reliability, seeds 42-44", lambda: discovery("discovery_reliability.json")),
    ("Discovery reliability, held-out seeds 45-49", lambda: discovery("discovery_reliability_heldout.json")),
    ("Discovery reliability, scenario B (noisier sensors)", lambda: discovery("discovery_reliability_scenario_b.json")),
    ("Discovery reliability, independent seeds 200-204", lambda: discovery("validation/discovery_reliability_s200.json")),
    ("Discovery reliability, scenario B, independent seeds 200-202",
     lambda: discovery("validation/discovery_reliability_scenario_b_s200.json")),
    ("False abstentions by stage and CI coverage, pooled over three independent seed sets",
     lambda: pooled_attribution(["discovery_reliability.json", "discovery_reliability_heldout.json",
                                 "validation/discovery_reliability_s200.json"])),
    ("Identification safety, seeds 42-44", lambda: identification("identification_safety.json")),
    ("Identification safety, independent seeds 200-202", lambda: identification("validation/identification_safety_s200.json")),
    ("Bootstrap interval coverage, seeds 100-129", lambda: coverage("bootstrap_coverage.json")),
    ("Bootstrap interval coverage, independent seeds 200-229", lambda: coverage("validation/bootstrap_coverage_s200.json")),
    ("Conditional-slope diagnostic", lambda: slope("validation/conditional_slope.json")),
    ("Discovery benchmark, FCI/KCI vs PC/Fisher-Z (400 rows)", benchmark),
    ("Regime evaluation, FCI/KCI vs PC/Fisher-Z", regime),
    ("Gate isolation (constructed PAGs)", gate_isolation),
]

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for title, fn in SECTIONS:
        print(f"### {title}\n\n{fn()}\n")
