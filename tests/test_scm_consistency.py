"""An SCM must carry exactly the graph of the discovery report it is registered against."""
from __future__ import annotations

from dataclasses import replace

import pytest

from twinie.application.service import TwinieService
from twinie.engine.causal_model.builder import canonical_edges
from twinie.engine.causal_model.consistency import scm_edges

CFG = {"algorithm": "fci", "ci_test": "fisherz_power", "max_samples": 400, "enforce_setpoint_tiers": True}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    service = TwinieService(tmp_path_factory.mktemp("scm_consistency"))
    ds = service.load_simulator(2000, 3)["dataset_id"]
    report_id = service.discover(ds, CFG, acknowledge_setpoint_exogeneity=True)["report_id"]
    model_id = service.build_model(ds, report_id)["model_id"]
    return service, ds, report_id, service.registry.get_scm(model_id)


def test_projection_matches_the_report_for_a_built_model(built) -> None:
    service, _, report_id, scm = built
    assert scm_edges(scm) == canonical_edges(service.registry.get_report(report_id).edges) != []


def _drop_one_ancestor(scm):
    for name, model in scm.variable_models.items():
        if model.ancestral_spec.definite_ancestors:
            spec = replace(model.ancestral_spec, definite_ancestors=model.ancestral_spec.definite_ancestors[1:])
            return replace(scm, variable_models={**scm.variable_models, name: replace(model, ancestral_spec=spec)})
    raise AssertionError("expected at least one directed edge")


def test_registering_an_scm_with_a_tampered_graph_fails_closed(built) -> None:
    service, ds, report_id, scm = built
    with pytest.raises(ValueError, match="do not match the discovery report"):
        service.registry.register_scm(_drop_one_ancestor(scm), dataset_id=ds, report_id=report_id)


def test_an_scm_for_a_different_report_is_refused(built) -> None:
    service, ds, _, scm = built
    other = service.discover(ds, {**CFG, "enforce_setpoint_tiers": False, "seed": 9}, acknowledge_setpoint_exogeneity=False)["report_id"]
    if canonical_edges(service.registry.get_report(other).edges) == scm_edges(scm):
        pytest.skip("both discoveries recovered the same graph")
    with pytest.raises(ValueError):
        service.registry.register_scm(scm, dataset_id=ds, report_id=other)
