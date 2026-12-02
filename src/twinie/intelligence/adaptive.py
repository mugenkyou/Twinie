"""Adaptive analysis routing: pick a supported discovery configuration from the evidence that applies to *this* dataset.

`route_discovery` (routing.py) applies fixed rules and always cites Phase 2. This module decides from the
dataset's own evidence instead:

1. Gates (abstain or ask): data quality, regime fit of the window, rows and failure events the engine needs.
2. Eligibility: every supported configuration is a candidate. Each is rejected with a reason when it needs an
   assumption the user has not confirmed, has a documented safety risk, cannot meet the engine's minimums on this
   data, or already returned INSUFFICIENT_DATA for this exact data and configuration.
3. Ranking: ordered rules (a sort key, NOT a probability or a calibrated score):
   a. documented evaluation evidence that applies to this dataset (Phase 2: synthetic simulator data, full
      observable column set, windows of at least 5000 rows), with no gated false claims;
   b. fewer non-null false identifications in that evidence;
   c. more effects recovered in that evidence;
   d. fewer assumptions;
   e. a fixed candidate order (engine default first) as the final tie-break.
   Without applicable evidence (real data, other columns, smaller windows) only d and e apply, so the engine
   default wins: the existing conservative behaviour. The decision then says it is not sufficiently supported.

Causal memory and earlier decisions are context: memory never changes eligibility or ranking (historical
findings are not evidence that a configuration is reliable), and only one recorded outcome is used, an
INSUFFICIENT_DATA result for the identical data fingerprint and configuration, because discovery is
deterministic. Nothing here runs an analysis or enables an assumption.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from twinie.engine.discovery.config import SETPOINT_COLUMNS, DiscoveryConfig
from twinie.intelligence.routing import EVIDENCE, known_estimate_caveats, route_discovery

ROUTER = "adaptive_rules_v1"
FULL_OBSERVABLE_COLUMNS = frozenset({
    "machine_load_setpoint", "machine_load", "coolant_setpoint", "coolant_flow",
    "temperature", "vibration", "pressure", "failure",
})
EVALUATED_MIN_ROWS = 5000  # Phase 2 evaluated pre/post-shift windows of the 10000-row simulator run
KCI_ROWS = 400  # engine default sample budget; KCI cost grows quickly with n
SCORE_NOTE = ("Candidates are ordered by explicit rules (applicable evidence, then false identifications, then "
              "recovered effects, then fewer assumptions). The ranking is not a probability and is not calibrated.")

_BASE_ASSUMPTIONS = ("The window is one homogeneous operating regime (discovery does not split regimes).",)
_EXOGENEITY = ("Setpoints (machine_load_setpoint, coolant_setpoint) have NO observed or latent causes. "
               "This is user-confirmed background knowledge, not something the data established.")
_LINEAR = ("Approximately linear relationships (Fisher-Z partial correlation).",
           "Rows are in time order (the effective-sample-size correction uses autocorrelation).")
_KCI = ("KCI is non-parametric; binary failure is encoded as 0/1.",)


@dataclass(frozen=True)
class Candidate:
    key: str
    label: str
    overrides: dict[str, Any]  # DiscoveryConfig fields; max_samples is filled per dataset
    all_rows: bool
    assumptions: tuple[str, ...]
    needs_exogeneity: bool = False
    risk: str | None = None  # documented safety problem: always rejected
    # Phase 2 held-out evidence (seeds 45-49, 120 identifiable pairs) or None when it was not evaluated
    evidence: dict[str, Any] | None = None


CANDIDATES: tuple[Candidate, ...] = (
    Candidate("fci_kci", "fci / kci, 400 rows (engine default)", {}, False, _BASE_ASSUMPTIONS + _KCI,
              evidence={"gated_false_claims": 0, "nonnull_false_identifications": 2, "recovered": 0,
                        "of": 120, "source": f"{EVIDENCE} §4.4 (KCI 400 baseline)"}),
    Candidate("fci_power", "fci / fisherz_power δ 0.05, all rows, no tiers", {"ci_test": "fisherz_power"}, True,
              _BASE_ASSUMPTIONS + _LINEAR),
    Candidate("fci_power_tiers", "fci / fisherz_power δ 0.05, all rows, setpoint tiers",
              {"ci_test": "fisherz_power", "enforce_setpoint_tiers": True}, True,
              _BASE_ASSUMPTIONS + _LINEAR + (_EXOGENEITY,), needs_exogeneity=True,
              evidence={"gated_false_claims": 0, "nonnull_false_identifications": 0, "recovered": 70,
                        "of": 120, "source": f"{EVIDENCE} §4.4 (power-aware δ 0.05, tiers)"}),
    Candidate("fci_kci_tiers", "fci / kci, 400 rows, setpoint tiers", {"enforce_setpoint_tiers": True}, False,
              _BASE_ASSUMPTIONS + _KCI + (_EXOGENEITY,), needs_exogeneity=True,
              risk="Made 5 non-null false identifications on held-out seeds and 4 in scenario B (Phase 2 §4.4)."),
    Candidate("fci_power_tiers_d020", "fci / fisherz_power δ 0.20, all rows, setpoint tiers",
              {"ci_test": "fisherz_power", "enforce_setpoint_tiers": True, "min_detectable_effect": 0.2}, True,
              _BASE_ASSUMPTIONS + _LINEAR + (_EXOGENEITY,), needs_exogeneity=True,
              risk="Adjusted for a descendant and made 8 non-null false identifications on held-out seeds (Phase 2 §4.4)."),
    Candidate("pc_fisherz", "pc / fisherz", {"algorithm": "pc", "ci_test": "fisherz"}, False,
              _BASE_ASSUMPTIONS + ("No latent confounders (causal sufficiency).",),
              risk="PC assumes causal sufficiency, which Twinie cannot confirm (the simulated factory has a latent "
                   "cause); it is a comparison baseline only."),
)
_ORDER = {c.key: i for i, c in enumerate(CANDIDATES)}


@dataclass(frozen=True)
class RoutingInputs:
    """Everything the router may look at. Built by the application service from observable evidence only."""

    columns: list[str]
    n_rows: int
    complete_rows: int  # rows with no missing value in any column
    failure_counts: tuple[int, int] | None  # (failures, non-failures) when a failure column is present
    synthetic: bool
    data_quality_status: str | None
    data_quality_issues: list[str] = field(default_factory=list)
    regime: dict[str, Any] = field(default_factory=lambda: {"verdict": "unknown", "reason": "No regime check."})
    setpoints_exogenous_confirmed: bool = False
    treatment: str | None = None
    outcome: str | None = None
    dataset_fingerprint: str | None = None
    previous_outcomes: list[dict[str, Any]] = field(default_factory=list)


def regime_fit(meta: dict[str, Any], own: dict[str, Any] | None, parent: dict[str, Any] | None) -> dict[str, Any]:
    """Does this dataset lie inside one operating regime, according to recorded regime checks?

    verdict: single_regime (a check found no change, or the window lies inside one compared window of a check
    that found a change), straddles_change (the data spans a detected change), or unknown.
    """
    if own:
        status = own["report"]["status"]
        if status == "CHANGE_DETECTED":
            return {"verdict": "straddles_change", "reason": "A regime check on this dataset detected a change "
                    f"in {', '.join(own['report'].get('affected_variables') or []) or 'some variables'}."}
        if status == "STABLE":
            return {"verdict": "single_regime", "reason": "A regime check on this dataset found no change."}
    window = meta.get("window")
    if parent and window:
        status = parent["report"]["status"]
        a, b = window["start"], window["end"]
        inside = [w for w in ("reference_window", "current_window")
                  if parent[w]["start"] <= a and b <= parent[w]["end"]]
        overlaps = [w for w in ("reference_window", "current_window")
                    if a < parent[w]["end"] and parent[w]["start"] < b]
        if status == "CHANGE_DETECTED":
            if inside:
                return {"verdict": "single_regime", "reason": f"Rows [{a}, {b}) lie inside the {inside[0].replace('_', ' ')} "
                        "of the parent's regime check, which detected a change between its windows."}
            if len(overlaps) == 2:
                return {"verdict": "straddles_change", "reason": f"Rows [{a}, {b}) span both windows of a parent "
                        "regime check that detected a change."}
            return {"verdict": "unknown", "reason": f"Rows [{a}, {b}) extend outside the windows the parent's "
                    "regime check compared, and that check detected a change."}
        if status == "STABLE" and (inside or len(overlaps) == 2):
            return {"verdict": "single_regime", "reason": "The parent's regime check found no change across "
                    "the windows this one lies in."}
    if own or parent:
        return {"verdict": "unknown", "reason": "The recorded regime check was inconclusive for these rows."}
    return {"verdict": "unknown", "reason": "No regime check covers this dataset."}


def _config(c: Candidate, n_rows: int) -> dict[str, Any]:
    rows = max(10, n_rows) if c.all_rows else max(10, min(KCI_ROWS, n_rows))
    return asdict(DiscoveryConfig(**c.overrides, max_samples=rows))  # validates the combination


def _memory_notes(memory: dict[str, Any] | None) -> list[str]:
    if not memory:
        return []
    if memory.get("error"):
        return [f"Causal memory was not available ({memory['error']}); the decision does not depend on it."]
    notes = []
    for c in memory.get("claims", []):
        if c["status"] == "contested":
            notes.append(f"Memory: {c['treatment']} → {c['outcome']} is contested in earlier investigations; "
                         "check the contradictions before relying on a new result.")
        if c.get("different_regime_evidence"):
            notes.append(f"Memory: {c['different_regime_evidence']} earlier finding(s) on {c['treatment']} → "
                         f"{c['outcome']} come from different operating conditions.")
    for k in memory.get("contradictions", []):
        notes.append(f"Memory: contradiction ({k['kind']}) between {k['evidence_a']} and {k['evidence_b']}.")
    return notes


def decide(inp: RoutingInputs, memory: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return a JSON-safe routing decision. Deterministic: the same inputs always give the same decision."""
    rationale: list[str] = []
    warnings: list[str] = []
    missing: list[str] = []
    to_confirm: list[str] = []
    verdict = inp.regime.get("verdict", "unknown")
    fixed = route_discovery(columns=inp.columns, n_rows=inp.n_rows, data_quality_status=inp.data_quality_status,
                            setpoints_exogenous_confirmed=inp.setpoints_exogenous_confirmed).selected

    def out(status: str, selected: Candidate | None, candidates: list[dict[str, Any]], supported: bool,
            support_reasons: list[str]) -> dict[str, Any]:
        limitations = [
            "Phase 2 evidence covers one simulated causal structure (two parameterisations, 16 windows); it does "
            "not establish reliability on real equipment.",
            "Only one estimation pathway exists (g-computation with block bootstrap); it runs only after IDENTIFIED "
            "and may still abstain.",
            "Causal memory and earlier decisions are context only: they never choose a configuration.",
        ]
        if selected and inp.treatment:
            cfg = _config(selected, inp.n_rows)
            limitations += known_estimate_caveats(treatment=inp.treatment, ci_test=cfg["ci_test"],
                                                  enforce_setpoint_tiers=cfg["enforce_setpoint_tiers"])
        return {
            "router": ROUTER, "adaptive": True, "status": status,
            "selected": _config(selected, inp.n_rows) if selected else None,
            "selected_candidate": selected.key if selected else None,
            "sufficiently_supported": supported, "support_reasons": support_reasons,
            "rationale": rationale, "candidates": candidates,
            "rejected": [{"config": c["label"], "reason": "; ".join(c["reasons"])} for c in candidates if not c["eligible"]],
            "assumptions": list(selected.assumptions) if selected else [],
            "assumptions_to_confirm": to_confirm, "missing_inputs": missing,
            "limitations": limitations, "warnings": warnings + _memory_notes(memory),
            "estimation_pathway": "g_computation_block_bootstrap (after IDENTIFIED only)" if selected else None,
            "evidence": EVIDENCE, "score_note": SCORE_NOTE,
            "fixed_router_selected": fixed,
            "inputs": {**asdict(inp), "failure_counts": list(inp.failure_counts) if inp.failure_counts else None},
            "memory": memory or {"claims": [], "contradictions": [], "error": None},
        }

    # 1. gates ----------------------------------------------------------------------------------------------
    if inp.data_quality_status is None:
        missing.append("Assess data quality for this dataset before routing.")
        rationale.append("Data quality has not been assessed; no configuration is recommended yet.")
        return out("needs_input", None, [], False, ["data quality not assessed"])
    if inp.data_quality_status == "FAIL":
        rationale.append("Data quality FAILED. Any graph learned from this window would rest on data the quality "
                         "monitor rejected, so no configuration is recommended.")
        return out("abstained", None, [], False, ["data quality failed"])
    if inp.data_quality_status == "WARNING":
        warnings.append("Data quality has WARNINGS: " + ("; ".join(inp.data_quality_issues) or "see the quality report") + ".")
    if verdict == "straddles_change":
        rationale.append(f"The data spans a detected regime change: {inp.regime['reason']} Discovery assumes one "
                         "regime: create a window inside one regime and route that instead.")
        return out("abstained", None, [], False, ["data spans a detected regime change"])
    minimum = max(len(inp.columns) + 2, 20)
    if inp.complete_rows < minimum:
        rationale.append(f"Only {inp.complete_rows} complete rows; the discovery engine needs at least {minimum}.")
        return out("abstained", None, [], False, ["too few complete rows"])
    if inp.failure_counts and min(inp.failure_counts) < DiscoveryConfig.min_failure_events:
        rationale.append(f"failure has {inp.failure_counts[0]} events and {inp.failure_counts[1]} non-events; the engine "
                         f"needs at least {DiscoveryConfig.min_failure_events} of each, so every configuration would "
                         "return INSUFFICIENT_DATA.")
        return out("abstained", None, [], False, ["too few failure events"])
    if verdict == "unknown":
        missing.append("Run a regime check that covers this dataset (or create a window inside one compared window).")

    # 2. eligibility ------------------------------------------------------------------------------------------
    has_setpoints = all(c in inp.columns for c in SETPOINT_COLUMNS)
    applicable = inp.synthetic and set(inp.columns) == FULL_OBSERVABLE_COLUMNS and inp.n_rows >= EVALUATED_MIN_ROWS
    failed_before = {(o.get("dataset_fingerprint"), _key(o.get("config") or {})) for o in inp.previous_outcomes
                     if o.get("discovery_status") == "INSUFFICIENT_DATA"}
    rows: list[dict[str, Any]] = []
    for c in CANDIDATES:
        cfg = _config(c, inp.n_rows)
        reasons = []
        if c.risk:
            reasons.append(c.risk)
        if c.needs_exogeneity and not inp.setpoints_exogenous_confirmed:
            reasons.append("Requires the setpoint-exogeneity assumption, which was not confirmed.")
        if c.needs_exogeneity and not has_setpoints:
            reasons.append("Setpoint tiers need both setpoint columns, which this dataset lacks.")
        if inp.failure_counts and not c.all_rows and inp.n_rows > KCI_ROWS:
            expected = min(inp.failure_counts) * KCI_ROWS / inp.n_rows
            if expected < DiscoveryConfig.min_failure_events:
                reasons.append(f"A {KCI_ROWS}-row subsample would hold about {expected:.0f} of the rarer failure "
                               f"class; the engine needs {DiscoveryConfig.min_failure_events}.")
        if (inp.dataset_fingerprint, _key(cfg)) in failed_before:
            reasons.append("Returned INSUFFICIENT_DATA earlier for this exact data and configuration "
                           "(recorded routing outcome; discovery is deterministic).")
        ev = c.evidence if applicable else None
        rows.append({"key": c.key, "label": c.label, "config": cfg, "eligible": not reasons, "reasons": reasons,
                     "assumptions": list(c.assumptions), "evidence": c.evidence, "evidence_applies": ev is not None,
                     "rank": None, "rank_key": None})

    # 3. ranking ----------------------------------------------------------------------------------------------
    eligible = [r for r in rows if r["eligible"]]
    for r in eligible:
        ev = r["evidence"] if r["evidence_applies"] else None
        safe = ev is not None and ev["gated_false_claims"] == 0
        r["rank_key"] = [0 if safe else 1, ev["nonnull_false_identifications"] if safe else 0,
                         -ev["recovered"] if safe else 0, len(r["assumptions"]), _ORDER[r["key"]]]
    eligible.sort(key=lambda r: r["rank_key"])
    for i, r in enumerate(eligible, 1):
        r["rank"] = i
        if i > 1:
            r["reasons"] = [f"Eligible, ranked {i}: " + _why_lower(r, eligible[0])]
    if not eligible:
        rationale.append("Every supported configuration was rejected for this dataset; see the reasons below.")
        return out("abstained", None, rows, False, ["no eligible configuration"])
    best = next(c for c in CANDIDATES if c.key == eligible[0]["key"])

    support_reasons = []
    if eligible[0]["evidence_applies"]:
        ev = best.evidence
        rationale.append(f"{best.label}: Phase 2 evidence applies to this dataset (synthetic simulator data, full "
                         f"observable columns, {inp.n_rows} ≥ {EVALUATED_MIN_ROWS} rows). On held-out seeds it made "
                         f"{ev['gated_false_claims']} gated false claims and recovered {ev['recovered']} of {ev['of']} "
                         "identifiable effects.")
    elif applicable:
        rationale.append(f"{best.label} is the best eligible configuration, but Phase 2 did not evaluate it, so no "
                         "documented evidence supports it.")
        support_reasons.append("no comparable evaluation evidence")
    else:
        why = ("the data is not synthetic simulator data" if not inp.synthetic else
               "the columns differ from the evaluated set" if set(inp.columns) != FULL_OBSERVABLE_COLUMNS else
               f"it has fewer rows than the evaluated windows ({inp.n_rows} < {EVALUATED_MIN_ROWS})")
        rationale.append(f"No documented evaluation applies to this dataset because {why}. Twinie falls back to the "
                         f"configuration with the fewest assumptions: {best.label}.")
        support_reasons.append("no comparable evaluation evidence")
    rationale.append(f"Regime: {inp.regime['reason']}")
    if verdict != "single_regime":
        support_reasons.append("regime not verified")
    if not inp.setpoints_exogenous_confirmed and has_setpoints:
        to_confirm.append("Setpoint exogeneity: confirm only if nothing in the plant (operators, control loops, other "
                          "variables) sets the setpoints in response to the process. It makes setpoint-tier "
                          "configurations eligible; without it Phase 2 found no non-zero effect identifiable.")
    if best.needs_exogeneity:
        to_confirm.append("Acknowledge setpoint exogeneity again when you run discovery (acknowledge_setpoint_exogeneity).")
    if best.key == "fci_kci" and applicable:
        rationale.append("Expect identification to abstain for most pairs: without background knowledge Phase 2 "
                         "identified no non-zero effect on this structure.")
    return out("recommended", best, rows, not support_reasons, support_reasons)


def _key(cfg: dict[str, Any]) -> str:
    return repr(sorted(cfg.items()))


def _why_lower(r: dict[str, Any], top: dict[str, Any]) -> str:
    a, b = r["rank_key"], top["rank_key"]
    if a[0] != b[0]:
        return "no applicable evaluation evidence for this configuration."
    if a[1] != b[1]:
        return f"more non-null false identifications in its evidence ({a[1]} vs {b[1]})."
    if a[2] != b[2]:
        return f"recovered fewer effects in its evidence ({-a[2]} vs {-b[2]})."
    if a[3] != b[3]:
        return f"needs more assumptions ({a[3]} vs {b[3]})."
    return "later in the fixed tie-break order."
