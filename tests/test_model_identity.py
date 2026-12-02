"""PartialSCM model identity (Phase 3.5). Design: docs/architecture/MODEL_IDENTITY.md."""
from __future__ import annotations

import contextlib
from dataclasses import replace
import io

import numpy as np
import pandas as pd
import pytest

from twinie.engine.causal_model.builder import SCMBuilder, canonical_edges
from twinie.engine.discovery import CausalDiscoveryEngine, DiscoveryConfig
from twinie.engine.discovery.models import DiscoveredEdge, DiscoveryReport
from twinie.engine.identification.identifier import InterventionIdentifier
from twinie.integrations.mcp.session import SessionRegistry


def _df(seed: int = 0, n: int = 300) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    m = 0.8 * x + rng.normal(size=n)
    y = 0.5 * m + rng.normal(size=n)
    return pd.DataFrame({"X": x, "M": m, "Y": y})


def _factory(n: int = 600) -> pd.DataFrame:
    from pathlib import Path
    from twinie.engine.simulator import FactorySimulator, load_simulator_config
    cfg = load_simulator_config(Path(__file__).resolve().parents[1] / "config" / "simulator.yaml")
    return FactorySimulator(cfg, seed=3).run(n_samples=n)


def _e(s: str, t: str, ms: str, mt: str) -> DiscoveredEdge:
    return DiscoveredEdge(s, t, ms, mt, f"{s} {ms}-{mt} {t}")  # type: ignore[arg-type]


CHAIN = (_e("X", "M", "TAIL", "ARROW"), _e("M", "Y", "TAIL", "ARROW"))


def _report(df: pd.DataFrame, edges=CHAIN, **kw) -> DiscoveryReport:
    base = dict(status="SUCCESS", algorithm="fci", ci_test="fisherz_power", alpha=0.05, n_rows_input=len(df),
                n_rows_used=len(df), variables=tuple(df.columns), edges=tuple(edges), sampling_strategy="uniform_random",
                subsampled=False, regime_label="r", enforce_setpoint_tiers=False, assumptions=("a",),
                limitations=("l",), min_detectable_effect=0.05, effective_sample_size=True)
    return DiscoveryReport(**{**base, **kw})


def _id(df, report, **kw) -> str:
    return SCMBuilder().fit(df, report, **kw).model_id


def test_identical_inputs_give_identical_ids() -> None:
    df = _df()
    assert _id(df, _report(df)) == _id(df.copy(deep=True), _report(df))
    assert len(_id(df, _report(df))) == 32


def test_different_graph_structure_changes_the_id() -> None:
    df = _df()
    fork = (_e("X", "M", "TAIL", "ARROW"), _e("X", "Y", "TAIL", "ARROW"))
    assert _id(df, _report(df)) != _id(df, _report(df, edges=fork))
    assert _id(df, _report(df)) != _id(df, _report(df, edges=CHAIN[:1]))


@pytest.mark.parametrize("marks", [("CIRCLE", "ARROW"), ("CIRCLE", "CIRCLE"), ("ARROW", "ARROW")])
def test_different_endpoint_marks_change_the_id(marks) -> None:
    df = _df()
    other = (_e("X", "M", *marks), CHAIN[1])
    assert _id(df, _report(df)) != _id(df, _report(df, edges=other))


def test_power_aware_delta_and_ess_change_the_id() -> None:
    df = _df()
    base = _id(df, _report(df))
    assert base != _id(df, _report(df, min_detectable_effect=0.1))
    assert base != _id(df, _report(df, effective_sample_size=False))


def test_other_discovery_settings_change_the_id() -> None:
    df = _df()
    base = _id(df, _report(df))
    assert base != _id(df, _report(df, enforce_setpoint_tiers=True))
    assert base != _id(df, _report(df, alpha=0.01))
    assert base != _id(df, _report(df, ci_test="kci", min_detectable_effect=None, effective_sample_size=None))
    assert base != _id(df, _report(df), assumed_exogenous_roots=("X",))


def test_dataset_content_and_version_change_the_id() -> None:
    df = _df()
    assert _id(df, _report(df)) != _id(_df(seed=1), _report(_df(seed=1)))
    assert _id(df, _report(df), dataset_version="v1") != _id(df, _report(df), dataset_version="v2")


def test_reordered_or_reversed_edge_listing_keeps_the_id() -> None:
    df = _df()
    flipped = (_e("Y", "M", "ARROW", "TAIL"), _e("M", "X", "ARROW", "TAIL"))  # same PAG, listed backwards
    assert canonical_edges(flipped) == canonical_edges(CHAIN)
    assert _id(df, _report(df)) == _id(df, _report(df, edges=tuple(reversed(flipped))))


def test_provenance_only_fields_do_not_change_the_id() -> None:
    df = _df()
    # Assumption/limitation texts are derived from the config; they are not identity.
    assert _id(df, _report(df)) == _id(df, _report(df, assumptions=("other wording",), limitations=()))


def test_repeated_discovery_runs_share_one_model_without_registration_errors() -> None:
    df = _factory()
    cfg = DiscoveryConfig(ci_test="fisherz_power", max_samples=len(df))
    reg = SessionRegistry()
    ids, lineages = set(), []
    for _ in range(2):
        ds = reg.register_dataset(df)  # identical data loaded twice
        for _ in range(2):  # and discovery repeated on each
            with contextlib.redirect_stdout(io.StringIO()):
                rep = CausalDiscoveryEngine(cfg).discover(df)
            rep_id = reg.register_report(rep, dataset_id=ds)
            scm = SCMBuilder().fit(df, rep)
            ids.add(reg.register_scm(scm, dataset_id=ds, report_id=rep_id))
            lineages.append((ds, rep_id))
    assert len(ids) == 1
    model_id = ids.pop()
    for ds, rep_id in lineages:  # every lineage can identify against the shared model
        report = reg.get_report(rep_id, dataset_id=ds)
        scm = reg.get_scm(model_id, dataset_id=ds, report_id=rep_id)
        ident = InterventionIdentifier().identify(scm, report, "coolant_setpoint", "temperature")
        ident_id = reg.register_identification(ident, model_id=model_id, report_id=rep_id)
        reg.get_identification(ident_id, model_id=model_id, report_id=rep_id, dataset_id=ds)


def test_different_content_can_never_alias_an_existing_model_id() -> None:
    reg = SessionRegistry()
    df = _df()
    ds = reg.register_dataset(df)
    rep_a = reg.register_report(_report(df), dataset_id=ds)
    rep_b = reg.register_report(_report(df, edges=CHAIN[:1]), dataset_id=ds)
    scm_a = SCMBuilder().fit(df, _report(df))
    reg.register_scm(scm_a, dataset_id=ds, report_id=rep_a)
    forged = replace(SCMBuilder().fit(df, _report(df, edges=CHAIN[:1])), model_id=scm_a.model_id)
    with pytest.raises(ValueError, match="different content"):
        reg.register_scm(forged, dataset_id=ds, report_id=rep_b)


def test_fisherz_power_settings_are_recorded_on_report_and_scm() -> None:
    df = _factory()
    with contextlib.redirect_stdout(io.StringIO()):
        rep = CausalDiscoveryEngine(DiscoveryConfig(ci_test="fisherz_power", min_detectable_effect=0.1,
                                                    effective_sample_size=False, max_samples=len(df))).discover(df)
        kci = CausalDiscoveryEngine(DiscoveryConfig(algorithm="pc", ci_test="fisherz", max_samples=100)).discover(df)
    assert (rep.min_detectable_effect, rep.effective_sample_size) == (0.1, False)
    meta = SCMBuilder().fit(df, rep).discovery_metadata
    assert (meta.min_detectable_effect, meta.effective_sample_size) == (0.1, False)
    assert (kci.min_detectable_effect, kci.effective_sample_size) == (None, None)  # defaults unchanged
