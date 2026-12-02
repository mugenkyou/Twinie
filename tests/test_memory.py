"""Phase 4 causal memory ledger: unit tests on hand-built investigation records (fast, no discovery)."""
from __future__ import annotations

import json

import pytest

from twinie.application.investigations import InvestigationStore
from twinie.memory import CausalMemory, RegimeMetadata, claim_id_for, extract_evidence
from twinie.memory.models import ColumnStats
from twinie.memory.reasoning import compare_regimes, direction

T, O = "coolant_setpoint", "temperature"


def stats(mean: float, std: float = 1.0, lo: float | None = None, hi: float | None = None) -> dict:
    return {"count": 100, "missing": 0, "mean": mean, "std": std,
            "min": mean - 3 * std if lo is None else lo, "max": mean + 3 * std if hi is None else hi}


def summary(shift: float = 0.0) -> dict:
    return {T: stats(25 + shift), O: stats(70 + shift), "machine_load": stats(0.6, 0.1)}


def rec(inv: str, *, ident: str = "IDENTIFIED", est: str | None = "ESTIMATED", ci=(1.0, 2.0), target=26.0,
        baseline=22.0, model: str = "m1", ci_test: str = "fisherz_power", exo: bool | None = True,
        created: str = "2026-01-01T00:00:00+00:00", integrity: str = "ok", treatment: str = T, outcome: str = O) -> dict:
    estimate = None
    if est is not None:
        effect = None if est != "ESTIMATED" else (ci[0] + ci[1]) / 2
        estimate = {"estimate": {"status": est, "estimated_effect": effect,
                                 "ci_lower": ci[0] if effect is not None else None,
                                 "ci_upper": ci[1] if effect is not None else None, "target_value": target,
                                 "baseline_value": baseline, "outcome_type": "continuous", "n_rows_used": 500,
                                 "assumptions": ["estimator assumption"]},
                    "known_caveats": ["caveat"]}
    return {"investigation_id": inv, "created_at": created, "dataset_id": "ds_1", "report_id": "rep_1",
            "model_id": model, "treatment": treatment, "outcome": outcome, "identification_status": ident,
            "ci_test": ci_test, "setpoint_exogeneity_assumed": exo, "integrity": integrity,
            "identification": {"status": ident, "adjustment_set": ["machine_load"] if ident == "IDENTIFIED" else None,
                               "assumptions": ["graph assumption"], "implied_null_effect": False},
            "estimate": estimate,
            "discovery": {"config": {"algorithm": "fci", "ci_test": ci_test}, "report": {"regime_label": "pre_shift"}},
            "dataset": {"dataset_fingerprint": "fp1", "window": {"start": 0, "end": 500}, "parent_dataset_id": "ds_0",
                        "synthetic": True}}


@pytest.fixture
def mem(tmp_path) -> CausalMemory:
    return CausalMemory(tmp_path / "memory")


# ------------------------------------------------------------------ evidence storage
def test_evidence_preserves_provenance_and_never_invents(mem) -> None:
    ev, new = mem.register(rec("inv_a"), operating_summary=summary())
    assert new and ev.integrity == "ok" and ev.integrity_sha256
    assert (ev.investigation_id, ev.model_id, ev.dataset_fingerprint, ev.report_id) == ("inv_a", "m1", "fp1", "rep_1")
    assert ev.claim_id == claim_id_for(T, O) and ev.adjustment_set == ["machine_load"]
    assert (ev.estimated_effect, ev.ci_lower, ev.ci_upper) == (1.5, 1.0, 2.0)
    assert ev.assumptions == ["graph assumption", "estimator assumption"] and ev.known_caveats == ["caveat"]
    assert ev.regime.regime_label == "pre_shift" and ev.regime.operating_summary[T].mean == 25

    bare = extract_evidence({k: v for k, v in rec("inv_b", est=None).items()
                             if k not in ("discovery", "dataset", "ci_test", "setpoint_exogeneity_assumed", "integrity")})
    assert bare.estimate_status is None and bare.estimated_effect is None and bare.algorithm is None
    assert bare.dataset_fingerprint is None and bare.regime.synthetic is None and bare.regime.operating_summary is None
    assert bare.setpoint_exogeneity_assumed is None and bare.investigation_integrity == "unverified"
    with pytest.raises(ValueError, match="lacks"):
        extract_evidence({"investigation_id": "inv_c"})


def test_evidence_survives_restart(tmp_path) -> None:
    first = CausalMemory(tmp_path / "memory")
    ev, _ = first.register(rec("inv_a"), summary())
    path = tmp_path / "memory" / "evidence" / f"{ev.evidence_id}.json"
    before = path.read_bytes()
    reopened = CausalMemory(tmp_path / "memory")
    assert [e.model_dump() for e in reopened.evidence()] == [ev.model_dump()]
    assert reopened.claims() == first.claims() and reopened.claims()[0].status == "supported"
    assert path.read_bytes() == before  # reading never rewrites


def test_duplicates_are_not_stored_twice(mem) -> None:
    ev, new = mem.register(rec("inv_a"))
    again, new2 = mem.register(rec("inv_a"))
    same_finding, new3 = mem.register(rec("inv_b"))  # the same analysis saved as a second investigation
    assert new and not new2 and not new3 and again.evidence_id == same_finding.evidence_id == ev.evidence_id
    assert same_finding.investigation_id == "inv_a"  # the first provenance is kept, not overwritten
    assert len(mem.evidence()) == 1
    report = mem.sync([rec("inv_a"), rec("inv_b"), rec("inv_c", model="m2")])
    assert len(report.registered) == 1 and report.duplicates == ["inv_b"]
    assert mem.sync([rec("inv_c", model="m2")]).registered == []  # idempotent


def test_integrity_failures_are_flagged_and_not_counted(tmp_path) -> None:
    mem = CausalMemory(tmp_path / "memory")
    ev, _ = mem.register(rec("inv_a"))
    with pytest.raises(ValueError, match="integrity"):
        mem.register(rec("inv_x", model="m9", integrity="mismatch"))
    assert mem.sync([rec("inv_y", model="m8", integrity="mismatch")]).skipped == {
        "inv_y": "investigation inv_y failed its integrity check"}
    path = tmp_path / "memory" / "evidence" / f"{ev.evidence_id}.json"
    path.write_text(path.read_text(encoding="utf-8").replace('"ci_upper": 2.0', '"ci_upper": 9.0'), encoding="utf-8")
    (tmp_path / "memory" / "evidence" / "ev_garbage.json").write_text("{nope", encoding="utf-8")
    claim = CausalMemory(tmp_path / "memory").claims()[0]
    assert claim.excluded_evidence_ids == [ev.evidence_id] and claim.evidence_ids == []
    assert claim.status == "proposed" and any("digest" in w for w in claim.warnings)


# ------------------------------------------------------------------ claims
def test_claim_history_records_every_status_change_with_reason(mem) -> None:
    mem.register(rec("inv_1", est=None, created="2026-01-01T00:00:00+00:00"))
    assert mem.claims()[0].status == "proposed"
    mem.register(rec("inv_2", model="m2", ci=(-0.5, 0.5), created="2026-01-02T00:00:00+00:00"))
    assert mem.claims()[0].status == "proposed"  # estimated, but the interval includes zero
    mem.register(rec("inv_3", model="m3", created="2026-01-03T00:00:00+00:00"))
    claim = mem.claims()[0]
    assert claim.status == "supported" and len(claim.evidence_ids) == 3
    assert [(h.from_status, h.to_status) for h in claim.history] == [(None, "proposed"), ("proposed", "supported")]
    assert all(h.reason and h.trigger.startswith("ev_") for h in claim.history)

    with pytest.raises(ValueError, match="reason"):
        mem.review(claim.claim_id, "invalidated", "  ")
    with pytest.raises(KeyError):
        mem.review("cl_missing", "invalidated", "x")
    mem.review(claim.claim_id, "invalidated", "sensor was miscalibrated")
    mem.register(rec("inv_4", model="m4", created="2099-01-01T00:00:00+00:00"))
    claim = mem.claims()[0]
    assert claim.status == "invalidated"  # a person's decision is never overturned automatically
    assert [h.to_status for h in claim.history] == ["proposed", "supported", "invalidated", "invalidated"]
    assert "held by review" in claim.history[-1].reason and len(claim.evidence_ids) == 4  # evidence still kept


def test_unidentified_effects_never_become_supported(mem) -> None:
    mem.register(rec("inv_1", ident="UNSUPPORTED", est=None))
    assert mem.claims()[0].status == "unidentified"
    # even a malformed record claiming an estimate cannot promote an unidentified effect
    mem.register(rec("inv_2", ident="INSUFFICIENT_INFORMATION", model="m2"))
    claim = mem.claims()[0]
    assert claim.status == "unidentified" and "No saved investigation identified" in claim.status_reason
    mem.register(rec("inv_3", model="m3"))
    claim = mem.claims()[0]
    assert claim.status == "supported" and any("disagree on identifiability" in w for w in claim.warnings)


# ------------------------------------------------------------------ regimes
def test_regime_compatibility() -> None:
    a = RegimeMetadata(synthetic=True, operating_summary={k: ColumnStats(**v) for k, v in summary().items()})
    same = RegimeMetadata(synthetic=True, operating_summary={k: ColumnStats(**v) for k, v in summary(0.2).items()})
    shifted = RegimeMetadata(synthetic=True, operating_summary={k: ColumnStats(**v) for k, v in summary(2.0).items()})
    disjoint = RegimeMetadata(synthetic=True, operating_summary={T: ColumnStats(**stats(25, 1, 10, 11))})
    assert compare_regimes(a, same, [T, O]).verdict == "compatible"
    diff = compare_regimes(a, shifted, [T, O])
    assert diff.verdict == "different" and "standardized difference" in diff.reasons[0]
    assert "do not overlap" in compare_regimes(disjoint, a, [T]).reasons[0]
    assert compare_regimes(a, RegimeMetadata(), [T]).verdict == "unknown"
    assert compare_regimes(a, same, ["pressure"]).verdict == "unknown"
    real = same.model_copy(update={"synthetic": False})
    assert compare_regimes(a, real, [T]).verdict == "different"
    flagged = same.model_copy(update={"regime_assessment_status": "CHANGE_DETECTED", "regime_affected_variables": [T]})
    assert any("shift" in r for r in compare_regimes(a, flagged, [T]).reasons)


def test_regime_change_warns_but_never_invalidates(mem) -> None:
    mem.register(rec("inv_a"), summary())
    current = RegimeMetadata(synthetic=True, operating_summary={k: ColumnStats(**v) for k, v in summary(3).items()})
    ctx = mem.context(T, O, current)
    assert ctx.claims[0].status == "supported" and ctx.advisory
    assert ctx.claims[0].regime_vs_current[ctx.claims[0].evidence_ids[0]].verdict == "different"
    assert any("different operating conditions" in w and "not invalidated" in w for w in ctx.warnings)


# ------------------------------------------------------------------ contradictions
def test_direction_is_normalised_by_contrast() -> None:
    up = extract_evidence(rec("i", ci=(1, 2), target=26, baseline=22))
    down = extract_evidence(rec("i", ci=(1, 2), target=22, baseline=26))
    assert direction(up) == "positive" and direction(down) == "negative"
    assert direction(extract_evidence(rec("i", ci=(-1, 2)))) == "inconclusive"
    assert direction(extract_evidence(rec("i", baseline=None))) == "not_comparable"
    assert direction(extract_evidence(rec("i", est="UNSUPPORTED"))) == "not_estimated"


@pytest.mark.parametrize("second, kind, status", [
    (dict(), "genuine_disagreement", "contested"),
    (dict(shift=3.0), "regime_difference", "supported"),
    (dict(ci_test="kci"), "assumption_difference", "supported"),
    (dict(no_summary=True), "missing_information", "contested"),
])
def test_contradictions_are_classified_and_both_findings_kept(mem, second, kind, status) -> None:
    first, _ = mem.register(rec("inv_a", created="2026-01-01T00:00:00+00:00"), summary())
    opp = rec("inv_b", model="m2", ci=(-2.0, -1.0), ci_test=second.get("ci_test", "fisherz_power"),
              created="2026-02-01T00:00:00+00:00")
    other, _ = mem.register(opp, None if second.get("no_summary") else summary(second.get("shift", 0.0)))
    claim = mem.claims()[0]
    assert claim.evidence_ids == [first.evidence_id, other.evidence_id]  # newest never silently wins
    (c,) = mem.contradictions()
    assert c.kind == kind and c.directions == ["positive", "negative"] and c.explanation
    assert claim.status == status
    if status == "supported":
        assert any(kind.split("_")[0] in w or "operating" in w for w in claim.warnings)


def test_overlapping_estimates_are_not_contradictions(mem) -> None:
    mem.register(rec("inv_a"), summary())
    mem.register(rec("inv_b", model="m2", ci=(-0.5, 0.5)), summary())
    assert mem.contradictions() == [] and mem.claims()[0].status == "supported"


# ------------------------------------------------------------------ retrieval
def test_retrieval_filters_ranks_and_keeps_provenance(mem) -> None:
    mem.register(rec("inv_a"), summary())
    mem.register(rec("inv_b", treatment="machine_load", outcome="failure", model="m2"), {"machine_load": stats(5.0, 0.1)})
    mem.register(rec("inv_c", treatment="pressure", outcome="failure", model="m3", ident="UNSUPPORTED", est=None))
    assert [c.treatment for c in mem.search(treatment=T)] == [T]
    assert {c.treatment for c in mem.search(outcome="failure")} == {"machine_load", "pressure"}
    assert [c.status for c in mem.search(outcome="failure", status="unidentified")] == ["unidentified"]
    # machine_load is the adjustment variable of the first claim and the treatment of the second
    assert {c.treatment for c in mem.search(variables=["machine_load"])} == {T, "machine_load"}
    assert mem.search(variables=["vibration"]) == []
    current = RegimeMetadata(synthetic=True, operating_summary={k: ColumnStats(**v) for k, v in summary().items()})
    ranked = mem.search(variables=["machine_load"], current=current)
    assert [c.treatment for c in ranked] == [T, "machine_load"]  # compatible regime ranks first
    ev = ranked[0].evidence[0]
    assert (ev.investigation_id, ev.model_id, ev.assumptions) == ("inv_a", "m1", ["graph assumption", "estimator assumption"])
    assert mem.search(variables=["machine_load"], current=current) == ranked  # deterministic


def test_legacy_investigation_records_are_read(tmp_path) -> None:
    inv_dir = tmp_path / "investigations"
    inv_dir.mkdir()
    legacy = {k: v for k, v in rec("inv_old000000a").items() if k != "integrity"}
    (inv_dir / "inv_old000000a.json").write_text(json.dumps(legacy), encoding="utf-8")
    store = InvestigationStore(inv_dir)
    mem = CausalMemory(tmp_path / "memory")
    assert len(mem.sync(store.list()).registered) == 1
    (ev,) = mem.evidence()
    assert ev.investigation_integrity == "unverified" and ev.regime.operating_summary is None
    assert any("before integrity digests" in w for w in mem.claims()[0].warnings)
