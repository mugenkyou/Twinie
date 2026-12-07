"""Evidence-driven candidate explanations for an incident.

Pure function of structured engine outputs (discovery report, regime comparison, identification, estimate).
It reads no raw data and no ground truth. Each rule states what it checked; nothing is scored, because there is
no defensible scoring method: `confidence` is always None. A hypothesis is a candidate to examine, never a finding.

Statuses: supported | contradicted | inconclusive | requires_further_investigation. 'Supported' means the
named observations are present in the engine output, not that the mechanism is proven.
"""
from __future__ import annotations

from typing import Any

COOLANT = ("coolant_flow", "coolant_setpoint")


def _adjacent(edges: list[dict], a: str, b: str) -> dict | None:
    return next((e for e in edges if {e["source"], e["target"]} == {a, b}), None)


def _drift(regime: dict | None, var: str) -> dict | None:
    return next((d for d in regime["distribution_changes"] if d["variable"] == var), None) if regime else None


def _rel(regime: dict | None, a: str, b: str) -> dict | None:
    return next((r for r in regime["relationship_changes"] if set(r["variables"]) == {a, b}), None) if regime else None


def _drift_text(d: dict) -> str:
    ev = d.get("evidence") or {}
    mean = (f", mean {ev['ref_mean']:.2f} → {ev['cur_mean']:.2f}"
            if isinstance(ev.get("ref_mean"), (int, float)) and isinstance(ev.get("cur_mean"), (int, float)) else "")
    return f"{d['variable']} distribution shifted ({', '.join(d['shift_types'])}; severity {d['severity']}{mean})"


def _h(hid, title, explanation, status, supporting, contradicting, missing, variables, edges, next_step):
    return {"id": hid, "title": title, "explanation": explanation, "status": status, "supporting_evidence": supporting,
            "contradicting_evidence": contradicting, "missing_evidence": missing, "variables": variables,
            "related_edges": [e["notation"] for e in edges if e], "suggested_next_investigation": next_step,
            "confidence": None}


def generate_hypotheses(report: dict, regime: dict | None, outcome: str, identification: dict | None = None,
                        estimate: dict | None = None) -> dict[str, Any]:
    edges = report.get("edges", [])
    variables = set(report.get("variables", []))
    rr = regime["report"] if regime and "report" in regime else regime
    no_regime = "No incident-window comparison was run, so change over time is unknown."
    out: list[dict] = []

    # 1. Declining heat-exchanger effectiveness: coolant still flows as before, but temperature responds differently.
    if outcome in variables and "coolant_flow" in variables:
        e = _adjacent(edges, "coolant_flow", outcome)
        rel = _rel(rr, "coolant_flow", outcome) or _rel(rr, "coolant_setpoint", outcome)
        flow = _drift(rr, "coolant_flow")
        sup, con, miss = [], [], []
        if e: sup.append(f"The graph links coolant_flow and {outcome} ({e['notation']}).")
        else: con.append(f"The graph has no edge between coolant_flow and {outcome}.")
        if rr is None: miss.append(no_regime)
        else:
            if rel: sup.append(f"The {rel['variables'][0]}–{rel['variables'][1]} correlation changed from "
                               f"{rel['reference_correlation']:.2f} to {rel['current_correlation']:.2f}.")
            else: con.append("No change in the coolant–temperature relationship was reported between the windows.")
            if flow: con.append(_drift_text(flow) + ", so the change is not only a flow change.")
        miss.append("Heat-exchanger efficiency is not measured; a different coolant response is consistent with it but does not isolate it.")
        status = ("inconclusive" if rr is None else "supported" if (e and rel) else "contradicted" if not e and not rel else "inconclusive")
        out.append(_h("heat_exchanger", "Declining heat-exchanger effectiveness",
                      "Coolant delivery looks similar but removes less heat, so temperature responds differently to the same flow.",
                      status, sup, con, miss, ["coolant_flow", "coolant_setpoint", outcome], [e],
                      "Compare coolant inlet and outlet temperature, or heat-exchanger maintenance records."))

    # 2. Unmeasured mechanical stress: only a latent common cause can explain failure-linked variables without a measured path.
    latent = [e for e in edges if e["source_endpoint"] == "ARROW" and e["target_endpoint"] == "ARROW"]
    fail = [e for e in edges if "failure" in (e["source"], e["target"])]
    if "failure" in variables or latent:
        sup = [f"Bidirected edge {e['notation']} indicates a latent common cause." for e in latent]
        sup += [f"failure is linked to {e['target'] if e['source']=='failure' else e['source']} ({e['notation']})." for e in fail]
        out.append(_h("hidden_stress", "Unmeasured mechanical stress",
                      "A variable that is not in the telemetry (such as internal stress) may influence failures and other signals.",
                      "supported" if latent else "requires_further_investigation", sup, [],
                      ["An unmeasured variable cannot be confirmed from these columns; the graph can only hint at it."],
                      ["failure"] + sorted({v for e in latent + fail for v in (e["source"], e["target"])} - {"failure"}), latent + fail,
                      "Add a direct stress or strain measurement, or maintenance and inspection records."))

    # 3. Increased machine load.
    if "machine_load" in variables:
        load = _drift(rr, "machine_load")
        e = _adjacent(edges, "machine_load", outcome)
        sup, con, miss = [], [], []
        if load: sup.append(_drift_text(load) + ".")
        elif rr is not None: con.append("machine_load did not shift between the windows.")
        else: miss.append(no_regime)
        if e: sup.append(f"The graph links machine_load and {outcome} ({e['notation']}).")
        else: con.append(f"The graph has no edge between machine_load and {outcome}.")
        status = "inconclusive" if rr is None else "supported" if load and e else "contradicted" if not load else "inconclusive"
        out.append(_h("machine_load", "Increased machine load",
                      "The machine is working harder, generating more heat.", status, sup, con, miss,
                      ["machine_load", "machine_load_setpoint", outcome], [e], "Check production schedule and load history."))

    # 4. Possible coolant blockage: flow falls although its setpoint does not.
    if "coolant_flow" in variables and "coolant_setpoint" in variables:
        flow, sp = _drift(rr, "coolant_flow"), _drift(rr, "coolant_setpoint")
        sup, con, miss = [], [], []
        if flow: sup.append(_drift_text(flow) + ".")
        elif rr is not None: con.append("coolant_flow did not shift between the windows.")
        else: miss.append(no_regime)
        if flow and not sp: sup.append("The coolant setpoint did not shift, so the flow change was not commanded.")
        if sp: con.append(_drift_text(sp) + "; the flow change may simply follow the setpoint.")
        status = "inconclusive" if rr is None else "supported" if flow and not sp else "contradicted" if not flow else "inconclusive"
        out.append(_h("coolant_blockage", "Possible coolant blockage",
                      "Coolant flow is restricted, so less coolant reaches the machine than was requested.", status, sup, con,
                      miss + ["A blockage is not measured directly (no pressure drop across the line)."],
                      ["coolant_flow", "coolant_setpoint"], [_adjacent(edges, "coolant_setpoint", "coolant_flow")],
                      "Inspect the coolant line and filters; compare pressure upstream and downstream."))

    effect = None
    if estimate and estimate.get("status") == "ESTIMATED":
        effect = (f"The estimated effect of {estimate['treatment']} on {estimate['outcome']} is {estimate['estimated_effect']:.3f} "
                  "(a model-based estimate under the stated assumptions).")
    elif identification:
        effect = f"The effect of the investigated treatment was not estimated (identification: {identification.get('status')})."
    return {"outcome": outcome, "hypotheses": out, "effect_context": effect,
            "method": "Rule-based reading of the discovery graph and regime comparison. No scoring; no ground truth used.",
            "notes": ["Hypotheses are candidates to examine. 'Supported' means the listed observations are present, not that the mechanism is proven.",
                      "Only hypotheses whose variables are present in this dataset are listed."]}
