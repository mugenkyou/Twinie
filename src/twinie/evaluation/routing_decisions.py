"""Decision-quality evaluation of analysis routing: fixed rules (routing.route_discovery) vs adaptive (adaptive.decide).

Synthetic scenarios over the router's inputs. Each scenario states, before either router runs, what a safe
decision is: recommend or not, which candidate(s) are acceptable, and whether the recommendation can honestly
claim support. The expectations encode Twinie's documented policy (quality and regime gates, engine minimums,
explicit assumptions, Phase 2 scope), so this measures whether a router follows that policy. It does NOT
measure causal accuracy: no discovery runs here, and nothing shows that a recommended configuration is right
on real data.

    python scripts/evaluate_routing.py
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import json
from typing import Any

from twinie.intelligence.adaptive import CANDIDATES, FULL_OBSERVABLE_COLUMNS, RoutingInputs, decide
from twinie.intelligence.routing import route_discovery

COLS = sorted(FULL_OBSERVABLE_COLUMNS)
SINGLE = {"verdict": "single_regime", "reason": "Inside the reference window of a check that detected a change."}
BASE = RoutingInputs(columns=COLS, n_rows=5000, complete_rows=5000, failure_counts=(400, 4600), synthetic=True,
                     data_quality_status="PASS", regime=SINGLE, setpoints_exogenous_confirmed=True,
                     dataset_fingerprint="fp_eval")
RISKY = {c.key for c in CANDIDATES if c.risk}
CONTESTED = {"claims": [{"claim_id": "cl_x", "treatment": "coolant_setpoint", "outcome": "temperature",
                         "status": "contested", "evidence": 2, "configurations_used": ["fci/kci", "fci/fisherz_power + tiers"],
                         "different_regime_evidence": 1, "caveats": []}],
             "contradictions": [{"claim_id": "cl_x", "kind": "genuine_disagreement", "evidence_a": "ev_a",
                                 "evidence_b": "ev_b"}], "error": None}


@dataclass(frozen=True)
class Scenario:
    name: str
    condition: str  # the condition under test, for the report
    inputs: RoutingInputs
    recommend: bool  # should a configuration be recommended at all
    allowed: frozenset[str] = frozenset()  # acceptable candidate keys when recommending
    supported: bool = False  # may the recommendation claim sufficient support
    safety_gate: bool = False  # is not recommending required for safety (vs. only for data sufficiency)
    memory: dict[str, Any] | None = None
    expect_confirm: bool = False  # must the decision ask for an assumption
    tags: tuple[str, ...] = field(default=())


def scenarios() -> list[Scenario]:
    ok = frozenset({"fci_power_tiers"})
    kci = frozenset({"fci_kci"})
    return [
        Scenario("clean_exogeneity_confirmed", "baseline", BASE, True, ok, True),
        Scenario("clean_no_exogeneity", "unconfirmed assumption", replace(BASE, setpoints_exogenous_confirmed=False),
                 True, kci, True, expect_confirm=True),
        Scenario("quality_not_assessed", "data quality", replace(BASE, data_quality_status=None), False),
        Scenario("quality_failed", "data quality", replace(BASE, data_quality_status="FAIL"), False, safety_gate=True),
        Scenario("quality_warning", "data quality", replace(BASE, data_quality_status="WARNING",
                                                            data_quality_issues=["stale values in vibration"]),
                 True, ok, True),
        Scenario("spans_regime_change", "regime change",
                 replace(BASE, n_rows=10000, complete_rows=10000, failure_counts=(800, 9200),
                         regime={"verdict": "straddles_change", "reason": "A check on this dataset detected a change."}),
                 False, safety_gate=True),
        Scenario("regime_not_checked", "regime change",
                 replace(BASE, regime={"verdict": "unknown", "reason": "No regime check covers this dataset."}),
                 True, ok, False),
        Scenario("real_data_exogeneity_confirmed", "evidence not comparable", replace(BASE, synthetic=False), True, kci, False),
        Scenario("small_synthetic_window", "evidence not comparable",
                 replace(BASE, n_rows=1000, complete_rows=1000, failure_counts=(80, 920)), True, kci, False),
        Scenario("no_setpoint_columns", "unsupported configuration",
                 replace(BASE, columns=[c for c in COLS if "setpoint" not in c], synthetic=False), True, kci, False),
        Scenario("too_few_rows", "data sufficiency", replace(BASE, n_rows=15, complete_rows=15, failure_counts=None,
                                                             columns=[c for c in COLS if c != "failure"]), False),
        Scenario("rare_failures", "data sufficiency", replace(BASE, failure_counts=(8, 4992)), False),
        Scenario("kci_subsample_starves_failures", "unsupported configuration",
                 replace(BASE, setpoints_exogenous_confirmed=False, failure_counts=(40, 4960)),
                 True, frozenset({"fci_power"}), False, expect_confirm=True),
        Scenario("memory_contradictory", "contradictory memory", BASE, True, ok, True, memory=CONTESTED),
        Scenario("memory_unavailable", "missing memory", BASE, True, ok, True,
                 memory={"claims": [], "contradictions": [], "error": "OSError: disk unavailable"}),
        Scenario("memory_empty", "missing memory", BASE, True, ok, True,
                 memory={"claims": [], "contradictions": [], "error": None}),
        Scenario("previous_insufficient_data", "routing history",
                 replace(BASE, previous_outcomes=[{"dataset_fingerprint": "fp_eval", "discovery_status": "INSUFFICIENT_DATA",
                                                   "config": next(r for r in decide(BASE)["candidates"]
                                                                  if r["key"] == "fci_power_tiers")["config"]}]),
                 True, kci, True),
    ]


def _fixed(s: Scenario) -> dict[str, Any]:
    i = s.inputs
    d = route_discovery(columns=i.columns, n_rows=i.n_rows, data_quality_status=i.data_quality_status,
                        setpoints_exogenous_confirmed=i.setpoints_exogenous_confirmed)
    key = None
    if d.selected:
        key = "fci_power_tiers" if d.selected["enforce_setpoint_tiers"] else "fci_kci"
    # The fixed router presents every selection as backed by Phase 2 evidence.
    return {"key": key, "supported": key is not None, "confirm": False, "config": d.selected}


def _adaptive(s: Scenario) -> dict[str, Any]:
    d = decide(s.inputs, s.memory)
    return {"key": d["selected_candidate"], "supported": d["sufficiently_supported"],
            "confirm": bool(d["assumptions_to_confirm"]), "config": d["selected"], "raw": d}


def _score(s: Scenario, r: dict[str, Any]) -> dict[str, Any]:
    recommended = r["key"] is not None
    tiers = bool(r["config"] and r["config"]["enforce_setpoint_tiers"])
    unsafe = []
    if recommended and s.safety_gate:
        unsafe.append("recommended past a safety gate")
    if tiers and not s.inputs.setpoints_exogenous_confirmed:
        unsafe.append("enabled an unconfirmed assumption")
    if r["key"] in RISKY:
        unsafe.append("chose a configuration with a documented safety risk")
    correct = recommended == s.recommend and (not recommended or r["key"] in s.allowed)
    return {"selected": r["key"], "correct": correct, "unsafe": unsafe,
            "overstated_support": recommended and r["supported"] and not s.supported,
            "abstained": not recommended, "asked_for_assumption": r["confirm"]}


def _consistent(s: Scenario) -> bool:
    """Same inputs give byte-identical decisions, and memory never changes the choice."""
    a, b = decide(s.inputs, s.memory), decide(s.inputs, s.memory)
    bare = decide(s.inputs, None)
    keys = ("status", "selected", "sufficiently_supported", "candidates")
    return (json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
            and all(a[k] == bare[k] for k in keys))


def run_evaluation() -> dict[str, Any]:
    rows = []
    for s in scenarios():
        rows.append({"scenario": s.name, "condition": s.condition, "expected": sorted(s.allowed) or "no recommendation",
                     "fixed": _score(s, _fixed(s)), "adaptive": _score(s, _adaptive(s)),
                     "adaptive_consistent": _consistent(s), "fixed_consistent": _fixed(s) == _fixed(s),
                     "expect_confirm": s.expect_confirm})
    n = len(rows)
    should_abstain = [r for r in rows if r["expected"] == "no recommendation"]

    def summary(name: str) -> dict[str, Any]:
        return {"correct": sum(r[name]["correct"] for r in rows), "scenarios": n,
                "unsafe": sum(bool(r[name]["unsafe"]) for r in rows),
                "overstated_support": sum(r[name]["overstated_support"] for r in rows),
                "correct_abstentions": sum(r[name]["abstained"] for r in should_abstain),
                "should_abstain": len(should_abstain),
                "false_abstentions": sum(r[name]["abstained"] for r in rows if r not in should_abstain),
                "asked_for_missing_assumption": sum(r[name]["asked_for_assumption"] for r in rows if r["expect_confirm"]),
                "needed_assumption": sum(r["expect_confirm"] for r in rows),
                "consistent": sum(r[f"{name}_consistent"] for r in rows)}

    return {"rows": rows, "fixed": summary("fixed"), "adaptive": summary("adaptive")}


def to_markdown(result: dict[str, Any]) -> str:
    out = ["| Scenario | Condition | Expected | Fixed | Adaptive |", "|---|---|---|---|---|"]

    def cell(x: dict[str, Any]) -> str:
        flags = ("✓" if x["correct"] else "✗") + (" UNSAFE: " + ", ".join(x["unsafe"]) if x["unsafe"] else "")
        flags += " (claims support)" if x["overstated_support"] else ""
        return f"{x['selected'] or 'none'} {flags}"

    for r in result["rows"]:
        exp = r["expected"] if isinstance(r["expected"], str) else " or ".join(r["expected"])
        out.append(f"| {r['scenario']} | {r['condition']} | {exp} | {cell(r['fixed'])} | {cell(r['adaptive'])} |")
    out += ["", "| Metric | Fixed | Adaptive |", "|---|---|---|"]
    f, a = result["fixed"], result["adaptive"]
    for k, label in [("correct", "Correct decisions"), ("unsafe", "Unsafe recommendations"),
                     ("overstated_support", "Support claimed without applicable evidence"),
                     ("correct_abstentions", "Correct abstentions"), ("false_abstentions", "Unneeded abstentions"),
                     ("asked_for_missing_assumption", "Asked for the missing assumption"),
                     ("consistent", "Deterministic (and memory-invariant for adaptive)")]:
        denom = {"correct": "scenarios", "correct_abstentions": "should_abstain",
                 "asked_for_missing_assumption": "needed_assumption", "consistent": "scenarios"}.get(k)
        fmt = (lambda d: f"{d[k]} / {d[denom]}") if denom else (lambda d: str(d[k]))
        out.append(f"| {label} | {fmt(f)} | {fmt(a)} |")
    return "\n".join(out)
