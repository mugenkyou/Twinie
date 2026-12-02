"""Typed records of the causal memory ledger. Everything here is data; the rules live in ledger.py and reasoning.py."""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

ClaimStatus = Literal["proposed", "supported", "contested", "superseded", "invalidated", "unidentified"]
ReviewStatus = Literal["superseded", "invalidated"]  # the only statuses a person sets; never set automatically
RegimeVerdict = Literal["compatible", "different", "unknown"]
Direction = Literal["positive", "negative", "inconclusive", "not_estimated", "not_comparable"]
ContradictionKind = Literal["genuine_disagreement", "regime_difference", "assumption_difference", "missing_information"]
Integrity = Literal["ok", "mismatch", "unverified"]


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ColumnStats(_Record):
    count: Optional[int] = None
    missing: Optional[int] = None
    mean: Optional[float] = None
    std: Optional[float] = None
    min: Optional[float] = None
    max: Optional[float] = None


class RegimeMetadata(_Record):
    """Operating conditions of the data behind a finding. Any field may be None: Twinie never fills in a guess."""

    regime_label: Optional[str] = None  # a window's label; None for whole datasets
    window: Optional[dict[str, int]] = None
    parent_dataset_id: Optional[str] = None
    synthetic: Optional[bool] = None
    regime_assessment_status: Optional[str] = None  # the investigation's own RegimeMonitor result, if one was run
    regime_affected_variables: list[str] = Field(default_factory=list)
    operating_summary: Optional[dict[str, ColumnStats]] = None  # per-column stats; recorded only at save time


class Evidence(_Record):
    """One finding extracted from one saved investigation. Write-once; stored as memory/evidence/ev_<key>.json."""

    evidence_id: str
    claim_id: str
    created_at: str  # when the ledger registered it
    investigation_id: str
    investigation_created_at: str
    investigation_integrity: Integrity
    treatment: str
    outcome: str
    identification_status: str
    adjustment_set: Optional[list[str]] = None
    implied_null_effect: Optional[bool] = None
    estimate_status: Optional[str] = None  # None: no estimate was run
    estimated_effect: Optional[float] = None
    ci_lower: Optional[float] = None
    ci_upper: Optional[float] = None
    target_value: Optional[float] = None
    baseline_value: Optional[float] = None
    outcome_type: Optional[str] = None
    n_rows_used: Optional[int] = None
    assumptions: list[str] = Field(default_factory=list)
    known_caveats: list[str] = Field(default_factory=list)
    algorithm: Optional[str] = None
    ci_test: Optional[str] = None
    setpoint_exogeneity_assumed: Optional[bool] = None
    model_id: str
    dataset_id: str
    report_id: str
    dataset_fingerprint: Optional[str] = None
    regime: RegimeMetadata
    # added by the store when written/loaded
    record_version: Optional[int] = None
    integrity_sha256: Optional[str] = None
    integrity: Optional[Integrity] = None


class ClaimReview(_Record):
    """A person's explicit status decision on a claim. Write-once; stored as memory/reviews/rv_<id>.json."""

    review_id: str
    claim_id: str
    created_at: str
    status: ReviewStatus
    reason: str
    record_version: Optional[int] = None
    integrity_sha256: Optional[str] = None
    integrity: Optional[Integrity] = None


class StatusChange(_Record):
    at: str
    from_status: Optional[ClaimStatus]
    to_status: ClaimStatus
    reason: str
    trigger: str  # evidence_id or review_id


class RegimeComparison(_Record):
    verdict: RegimeVerdict
    reasons: list[str]


class Contradiction(_Record):
    claim_id: str
    evidence_a: str
    evidence_b: str
    directions: list[Direction]
    kind: ContradictionKind
    explanation: str
    regime: RegimeComparison


class Claim(_Record):
    """'<treatment> has a total causal effect on <outcome>'. Derived by replaying evidence and reviews in order."""

    claim_id: str
    treatment: str
    outcome: str
    status: ClaimStatus
    status_reason: str
    directions: list[Direction]  # one per supporting estimated evidence, in evidence order
    evidence_ids: list[str]
    excluded_evidence_ids: list[str]  # integrity mismatch: kept for audit, never counted
    history: list[StatusChange]
    contradictions: list[Contradiction]
    warnings: list[str]


class ClaimView(Claim):
    """A claim with its evidence, and each evidence's regime compared with the current data when one is given."""

    evidence: list[Evidence]
    regime_vs_current: dict[str, RegimeComparison] = Field(default_factory=dict)
    relevance: list[Any] = Field(default_factory=list)  # the deterministic sort key, for transparency


class MemoryContext(_Record):
    """Advisory history attached to a live result. Never an input to discovery, identification or estimation."""

    advisory: Literal[True] = True
    note: str = ("Advisory only: historical evidence from saved investigations. It did not change this analysis's "
                 "graph, configuration, identification or estimate.")
    claims: list[ClaimView] = Field(default_factory=list)
    contradictions_with_current: list[Contradiction] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: Optional[str] = None  # set when memory failed; the analysis itself is unaffected


class SyncReport(_Record):
    registered: list[str]
    duplicates: list[str]
    skipped: dict[str, str]  # investigation_id -> reason
