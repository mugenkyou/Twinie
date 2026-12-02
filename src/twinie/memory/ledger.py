"""Causal memory ledger: evidence extracted from saved investigations, claims replayed from that evidence.

Storage reuses the write-once InvestigationStore (one JSON file per record, SHA-256 checked on load):
  <data>/memory/evidence/ev_<finding key>.json   one per distinct finding (the id is a content hash, so a finding
                                                 saved twice is stored once)
  <data>/memory/reviews/rv_<id>.json             a person's superseded/invalidated decision on a claim
Claims are not stored: they are rebuilt by replaying evidence and reviews in order (reasoning.replay_claim), so
their history cannot be overwritten and always matches the records on disk.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Iterable
import uuid

from pydantic import ValidationError

from twinie.application.investigations import InvestigationStore
from twinie.memory.models import (
    Claim, ClaimReview, ClaimView, Contradiction, Evidence, MemoryContext, RegimeMetadata, ReviewStatus, SyncReport,
)
from twinie.memory.reasoning import compare_regimes, contradiction, relevant_variables, replay_claim

log = logging.getLogger("twinie.memory")
_REGIME_RANK = {"compatible": 0, "unknown": 1, "different": 2}
_STORE_FIELDS = {"record_version", "integrity_sha256", "integrity"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _sha(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
                          .encode("utf-8")).hexdigest()


def claim_id_for(treatment: str, outcome: str) -> str:
    return "cl_" + _sha([treatment, outcome])[:12]


def extract_evidence(record: dict[str, Any], operating_summary: dict[str, Any] | None = None,
                     registered_at: str | None = None) -> Evidence:
    """Read one finding out of a saved investigation record. Absent fields stay None; nothing is inferred."""
    missing = [k for k in ("investigation_id", "treatment", "outcome", "identification_status", "model_id",
                           "dataset_id", "report_id", "created_at") if not record.get(k)]
    if missing:
        raise ValueError(f"investigation record lacks {missing}")
    ident = record.get("identification") or {}
    est = (record.get("estimate") or {}).get("estimate") or {}
    disc = record.get("discovery") or {}
    cfg = disc.get("config") or {}
    ds = record.get("dataset") or {}
    reg = record.get("regime") or {}
    assumptions: list[str] = []
    for a in [*(ident.get("assumptions") or []), *(est.get("assumptions") or [])]:
        if a not in assumptions:
            assumptions.append(a)
    regime = RegimeMetadata(
        regime_label=(disc.get("report") or {}).get("regime_label"), window=ds.get("window"),
        parent_dataset_id=ds.get("parent_dataset_id"), synthetic=ds.get("synthetic"),
        regime_assessment_status=(reg.get("report") or {}).get("status"),
        regime_affected_variables=list((reg.get("report") or {}).get("affected_variables") or []),
        operating_summary=operating_summary)
    finding = {
        "treatment": record["treatment"], "outcome": record["outcome"],
        "identification_status": record["identification_status"],
        "adjustment_set": ident.get("adjustment_set"), "implied_null_effect": ident.get("implied_null_effect"),
        "estimate_status": est.get("status"), "estimated_effect": est.get("estimated_effect"),
        "ci_lower": est.get("ci_lower"), "ci_upper": est.get("ci_upper"), "target_value": est.get("target_value"),
        "baseline_value": est.get("baseline_value"), "outcome_type": est.get("outcome_type"),
        "n_rows_used": est.get("n_rows_used"), "model_id": record["model_id"],
    }
    return Evidence(
        evidence_id="ev_" + _sha(finding)[:16], claim_id=claim_id_for(record["treatment"], record["outcome"]),
        created_at=registered_at or _now(), investigation_id=record["investigation_id"],
        investigation_created_at=record["created_at"],
        investigation_integrity=record.get("integrity") or "unverified", **finding,
        assumptions=assumptions, known_caveats=list((record.get("estimate") or {}).get("known_caveats") or []),
        algorithm=cfg.get("algorithm"), ci_test=record.get("ci_test") or cfg.get("ci_test"),
        setpoint_exogeneity_assumed=record.get("setpoint_exogeneity_assumed"),
        dataset_id=record["dataset_id"], report_id=record["report_id"],
        dataset_fingerprint=ds.get("dataset_fingerprint"), regime=regime)


class CausalMemory:
    """Persistent, append-only causal memory. Safe to share a directory between the API and MCP processes."""

    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)
        self._evidence = InvestigationStore(self.directory / "evidence", prefix="ev", id_field="evidence_id")
        self._reviews = InvestigationStore(self.directory / "reviews", prefix="rv", id_field="review_id")

    # ------------------------------------------------------------------ writes
    def register(self, record: dict[str, Any], operating_summary: dict[str, Any] | None = None) -> tuple[Evidence, bool]:
        """Store the finding of one saved investigation. Returns (evidence, is_new); a repeat is not stored twice."""
        if record.get("integrity") == "mismatch":
            raise ValueError(f"investigation {record.get('investigation_id')} failed its integrity check")
        ev = extract_evidence(record, operating_summary)
        existing = self._evidence.get(ev.evidence_id)
        if existing is not None:
            return Evidence(**existing), False
        try:
            stored = self._evidence.add(ev.model_dump(mode="json", exclude=_STORE_FIELDS))
        except FileExistsError:  # registered concurrently by the other process
            return Evidence(**self._evidence.get(ev.evidence_id)), False
        return Evidence(**stored), True

    def sync(self, investigations: Iterable[dict[str, Any]]) -> SyncReport:
        """Register every saved investigation not yet in memory (older records included). Idempotent."""
        known = {e.investigation_id for e in self.evidence()}
        report = SyncReport(registered=[], duplicates=[], skipped={})
        for rec in sorted(investigations, key=lambda r: (r.get("created_at") or "", r.get("investigation_id") or "")):
            inv = rec.get("investigation_id") or "?"
            if inv in known:
                continue
            try:
                ev, new = self.register(rec)
            except (ValueError, ValidationError) as exc:
                report.skipped[inv] = str(exc).splitlines()[0]
                continue
            if new:
                report.registered.append(ev.evidence_id)
            else:
                report.duplicates.append(inv)
        return report

    def review(self, claim_id: str, status: ReviewStatus, reason: str) -> ClaimReview:
        if not reason.strip():
            raise ValueError("A review needs a reason.")
        if not self.evidence(claim_id):
            raise KeyError(claim_id)
        rec = ClaimReview(review_id=f"rv_{uuid.uuid4().hex[:12]}", claim_id=claim_id, created_at=_now(),
                          status=status, reason=reason.strip())
        return ClaimReview(**self._reviews.add(rec.model_dump(mode="json", exclude=_STORE_FIELDS)))

    # ------------------------------------------------------------------ reads
    @staticmethod
    def _load(store: InvestigationStore, model: type) -> list:
        out = []
        for rec in store.list():
            try:
                out.append(model(**rec))
            except ValidationError as exc:  # an edited file that no longer parses is reported, not trusted
                log.warning("Skipping invalid memory record %s: %s", rec.get(store.id_field), exc)
        return sorted(out, key=lambda r: (r.created_at, getattr(r, store.id_field)))

    def evidence(self, claim_id: str | None = None) -> list[Evidence]:
        return [e for e in self._load(self._evidence, Evidence) if claim_id is None or e.claim_id == claim_id]

    def claims(self) -> list[Claim]:
        # shortcut: replays every claim from all records on each call; fine for hundreds of investigations,
        # add an index if memory grows to many thousands.
        ev, rv = self.evidence(), self._load(self._reviews, ClaimReview)
        ids = sorted({e.claim_id for e in ev})
        return [replay_claim(c, [e for e in ev if e.claim_id == c], [r for r in rv if r.claim_id == c]) for c in ids]

    def _view(self, claim: Claim, current: RegimeMetadata | None, relevance: list[Any] | None = None) -> ClaimView:
        ev = [e for e in self.evidence(claim.claim_id)]
        regime = {}
        if current is not None:
            regime = {e.evidence_id: compare_regimes(e.regime, current, relevant_variables(e)) for e in ev}
        return ClaimView(**claim.model_dump(), evidence=ev, regime_vs_current=regime, relevance=relevance or [])

    def claim(self, claim_id: str, current: RegimeMetadata | None = None) -> ClaimView:
        for c in self.claims():
            if c.claim_id == claim_id:
                return self._view(c, current)
        raise KeyError(claim_id)

    def contradictions(self) -> list[Contradiction]:
        return [x for c in self.claims() for x in c.contradictions]

    def search(self, treatment: str | None = None, outcome: str | None = None, variables: list[str] | None = None,
               current: RegimeMetadata | None = None, status: str | None = None, limit: int = 50) -> list[ClaimView]:
        """Deterministic filter, then rank by variable overlap, regime fit with `current`, recency, id."""
        wanted = set(variables or [])
        hits = []
        for c in self.claims():
            if (treatment and c.treatment != treatment) or (outcome and c.outcome != outcome) or (status and c.status != status):
                continue
            view = self._view(c, current)
            involved = set(relevant_variables(*view.evidence))
            overlap = len(wanted & involved)
            if wanted and not overlap:
                continue
            regime_rank = min((_REGIME_RANK[r.verdict] for r in view.regime_vs_current.values()), default=1)
            latest = max((e.created_at for e in view.evidence), default="")
            view.relevance = [-overlap, regime_rank, latest, c.claim_id]
            hits.append(view)
        # recency descending inside equal overlap/regime: sort ascending on the rest, then stable-sort by recency
        hits.sort(key=lambda v: v.relevance[3])
        hits.sort(key=lambda v: v.relevance[2], reverse=True)
        hits.sort(key=lambda v: (v.relevance[0], v.relevance[1]))
        return hits[:limit]

    def context(self, treatment: str, outcome: str, current: RegimeMetadata | None,
                finding: Evidence | None = None) -> MemoryContext:
        """Advisory history for a live (unsaved) result: matching claims, regime warnings, contradictions."""
        claims = self.search(treatment=treatment, outcome=outcome, current=current)
        ctx = MemoryContext(claims=claims)
        for view in claims:
            ctx.warnings += [f"Claim {view.claim_id} ({view.status}): {w}" for w in view.warnings]
            for e in view.evidence:
                r = view.regime_vs_current.get(e.evidence_id)
                if r is not None and r.verdict == "different":
                    ctx.warnings.append(f"{e.evidence_id} (investigation {e.investigation_id}) comes from different "
                                        f"operating conditions: {'; '.join(r.reasons)}. It is not invalidated by this.")
                if finding is None or e.integrity == "mismatch" or e.evidence_id == finding.evidence_id:
                    continue
                c = contradiction(e, finding, view.claim_id)
                if c is not None:
                    ctx.contradictions_with_current.append(c)
                if (e.identification_status == "IDENTIFIED") != (finding.identification_status == "IDENTIFIED"):
                    ctx.warnings.append(f"{e.evidence_id} has identification {e.identification_status}; "
                                        f"this analysis has {finding.identification_status}.")
        return ctx
