"""Deterministic rules of the causal memory: effect direction, regime compatibility, contradictions, claim status.

Pure functions over the typed records; no I/O. Nothing here changes a stored record or a live analysis.
"""
from __future__ import annotations

from itertools import combinations
import math

from twinie.memory.models import (
    Claim, ClaimReview, ClaimStatus, Contradiction, Direction, Evidence, RegimeComparison, RegimeMetadata, StatusChange,
)

# Heuristic, not a statistical test: a standardized mean difference above this, or disjoint ranges, counts as a
# different operating regime for that variable.
SMD_THRESHOLD = 0.5
COMPARED_ANALYSIS_CHOICES = ("setpoint_exogeneity_assumed", "algorithm", "ci_test")


def direction(e: Evidence) -> Direction:
    """Sign of the effect of raising the treatment, read from the confidence interval (not the point estimate)."""
    if e.estimate_status != "ESTIMATED":
        return "not_estimated"
    if None in (e.ci_lower, e.ci_upper, e.target_value, e.baseline_value) or e.target_value == e.baseline_value:
        return "not_comparable"  # no explicit contrast, so the sign cannot be put on a common scale
    s = 1.0 if e.target_value > e.baseline_value else -1.0
    lo, hi = sorted((e.ci_lower * s, e.ci_upper * s))
    return "positive" if lo > 0 else "negative" if hi < 0 else "inconclusive"


def excludes_zero(e: Evidence) -> bool:
    return (e.estimate_status == "ESTIMATED" and e.ci_lower is not None and e.ci_upper is not None
            and (e.ci_lower > 0 or e.ci_upper < 0))


def relevant_variables(*evidence: Evidence) -> list[str]:
    out: list[str] = []
    for e in evidence:
        for v in [e.treatment, e.outcome, *(e.adjustment_set or [])]:
            if v not in out:
                out.append(v)
    return out


def compare_regimes(a: RegimeMetadata, b: RegimeMetadata, variables: list[str]) -> RegimeComparison:
    """compatible / different / unknown. Missing metadata gives unknown, never a guess."""
    different: list[str] = []
    notes: list[str] = []
    if a.synthetic is not None and b.synthetic is not None and a.synthetic != b.synthetic:
        different.append("one finding comes from simulated data and the other from uploaded data")
    for side, r in (("historical", a), ("current", b)):
        hit = sorted(set(r.regime_affected_variables) & set(variables))
        if r.regime_assessment_status == "CHANGE_DETECTED" and hit:
            notes.append(f"the {side} investigation's own regime check detected a shift in {', '.join(hit)}")
    if a.operating_summary is None or b.operating_summary is None:
        if different:
            return RegimeComparison(verdict="different", reasons=different + notes)
        return RegimeComparison(verdict="unknown",
                                reasons=["operating summary not recorded for at least one finding "
                                         "(investigations saved before Phase 4 have none)"] + notes)
    checked = []
    for v in variables:
        x, y = a.operating_summary.get(v), b.operating_summary.get(v)
        if x is None or y is None or None in (x.mean, y.mean, x.std, y.std, x.min, x.max, y.min, y.max):
            continue
        checked.append(v)
        if x.max < y.min or y.max < x.min:
            different.append(f"{v} ranges do not overlap ([{x.min:.4g}, {x.max:.4g}] vs [{y.min:.4g}, {y.max:.4g}])")
            continue
        pooled = math.sqrt((x.std ** 2 + y.std ** 2) / 2)
        smd = abs(x.mean - y.mean) / pooled if pooled > 0 else (0.0 if x.mean == y.mean else math.inf)
        if smd > SMD_THRESHOLD:
            different.append(f"{v} mean {x.mean:.4g} vs {y.mean:.4g} (standardized difference {smd:.2f} > {SMD_THRESHOLD})")
    if different:
        return RegimeComparison(verdict="different", reasons=different + notes)
    if not checked:
        return RegimeComparison(verdict="unknown", reasons=[f"no recorded statistics for {', '.join(variables)}"] + notes)
    return RegimeComparison(verdict="compatible", reasons=[
        f"ranges of {', '.join(checked)} overlap with standardized mean differences <= {SMD_THRESHOLD}"] + notes)


def contradiction(a: Evidence, b: Evidence, claim_id: str) -> Contradiction | None:
    """A contradiction exists only when both CIs exclude zero with opposite signs; then explain why it may arise."""
    da, db = direction(a), direction(b)
    if {da, db} != {"positive", "negative"}:
        return None
    regime = compare_regimes(a.regime, b.regime, relevant_variables(a, b))
    choices = {k: (getattr(a, k), getattr(b, k)) for k in COMPARED_ANALYSIS_CHOICES}
    missing = sorted(k for k, (x, y) in choices.items() if x is None or y is None)
    differs = sorted(k for k, (x, y) in choices.items() if x is not None and y is not None and x != y)
    head = f"{a.evidence_id} finds a {da} effect and {b.evidence_id} a {db} effect (both intervals exclude zero)"
    if regime.verdict == "different":
        kind, why = "regime_difference", "the data come from different operating conditions: " + "; ".join(regime.reasons)
    elif differs:
        kind, why = "assumption_difference", f"the analyses used different assumptions or methods: {', '.join(differs)}"
    elif regime.verdict == "unknown" or missing:
        kind, why = "missing_information", ("the disagreement cannot be explained from recorded metadata "
                                            f"(regime: {regime.verdict}; unrecorded analysis choices: {', '.join(missing) or 'none'})")
    else:
        kind, why = "genuine_disagreement", "regimes are compatible and the same assumptions were used"
    if differs and kind != "assumption_difference":
        why += f"; analysis choices also differ: {', '.join(differs)}"
    return Contradiction(claim_id=claim_id, evidence_a=a.evidence_id, evidence_b=b.evidence_id,
                         directions=[da, db], kind=kind, explanation=f"{head}; {why}.", regime=regime)


def _auto_status(evidence: list[Evidence], contradictions: list[Contradiction]) -> tuple[ClaimStatus, str]:
    if not evidence:
        return "proposed", "No intact evidence: every linked record failed its integrity check."
    identified = [e for e in evidence if e.identification_status == "IDENTIFIED"]
    if not identified:
        statuses = sorted({e.identification_status for e in evidence})
        return "unidentified", f"No saved investigation identified this effect (identification: {', '.join(statuses)})."
    unresolved = [c for c in contradictions if c.kind in ("genuine_disagreement", "missing_information")]
    if unresolved:
        return "contested", "Opposing effect directions that recorded metadata does not explain: " + \
            "; ".join(f"{c.evidence_a} vs {c.evidence_b} ({c.kind})" for c in unresolved)
    supporting = [e.evidence_id for e in identified if excludes_zero(e)]
    if supporting:
        return "supported", f"Identified and estimated with a confidence interval excluding zero in {', '.join(supporting)}."
    if any(e.estimate_status == "ESTIMATED" for e in identified):
        return "proposed", "Identified and estimated, but every confidence interval includes zero."
    return "proposed", "Identified, but no estimate has been recorded (not run, or the estimator abstained)."


def replay_claim(claim_id: str, evidence: list[Evidence], reviews: list[ClaimReview]) -> Claim:
    """Rebuild a claim by replaying its evidence and reviews in registration order. Nothing is overwritten:
    the history is the sequence of status changes this replay produces, each with its reason."""
    events = sorted([(e.created_at, e.evidence_id, e) for e in evidence] + [(r.created_at, r.review_id, r) for r in reviews],
                    key=lambda t: (t[0], t[1]))
    counted: list[Evidence] = []
    excluded: list[str] = []
    history: list[StatusChange] = []
    status: ClaimStatus | None = None
    reason = ""
    reviewed = False
    contradictions: list[Contradiction] = []
    for at, trigger, item in events:
        if isinstance(item, ClaimReview):
            if item.integrity == "mismatch":
                continue  # an edited review is ignored, and reported in warnings below
            history.append(StatusChange(at=at, from_status=status, to_status=item.status,
                                        reason=f"Review: {item.reason}", trigger=trigger))
            status, reason, reviewed = item.status, f"Set by review {trigger}: {item.reason}", True
            continue
        if item.integrity == "mismatch":
            excluded.append(item.evidence_id)
            continue
        counted.append(item)
        contradictions = [c for a, b in combinations(counted, 2) if (c := contradiction(a, b, claim_id))]
        new, new_reason = _auto_status(counted, contradictions)
        if reviewed:  # a person's superseded/invalidated decision is never overturned automatically
            history.append(StatusChange(at=at, from_status=status, to_status=status, trigger=trigger,
                                        reason=f"New evidence added; status held by review (would otherwise be {new})."))
        elif new != status:
            history.append(StatusChange(at=at, from_status=status, to_status=new, reason=new_reason, trigger=trigger))
            status, reason = new, new_reason
        else:
            reason = new_reason
    first = (evidence or [None])[0]
    warnings = []
    if excluded:
        warnings.append(f"Evidence {', '.join(excluded)} does not match its stored digest and is not counted.")
    if any(r.integrity == "mismatch" for r in reviews):
        warnings.append("A review record does not match its stored digest and is ignored.")
    unverified = [e.evidence_id for e in counted if e.investigation_integrity == "unverified"]
    if unverified:
        warnings.append(f"Evidence {', '.join(unverified)} comes from investigations saved before integrity digests existed.")
    ident = {e.identification_status for e in counted}
    if "IDENTIFIED" in ident and len(ident) > 1:
        warnings.append(f"Investigations disagree on identifiability ({', '.join(sorted(ident))}); "
                        "the claim rests only on those that identified the effect.")
    warnings += [f"{c.evidence_a} vs {c.evidence_b}: {c.explanation}" for c in contradictions
                 if c.kind in ("regime_difference", "assumption_difference")]
    return Claim(
        claim_id=claim_id, treatment=first.treatment if first else "", outcome=first.outcome if first else "",
        status=status or "proposed", status_reason=reason, evidence_ids=[e.evidence_id for e in counted],
        directions=[direction(e) for e in counted if e.estimate_status == "ESTIMATED"],
        excluded_evidence_ids=excluded, history=history, contradictions=contradictions, warnings=warnings)
