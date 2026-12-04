"""Dataset specification and capability assessment (twinie.context.spec, ContextService)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from twinie.application.service import ServiceError, TwinieService
from twinie.context.spec import DatasetSpec, assess_capabilities
from twinie.engine.telemetry.schema import OBSERVABLE_COLUMNS
from twinie_api.main import create_app


def spec(**over) -> dict:
    roles = {"machine_load_setpoint": ["observed", "candidate_treatment"], "coolant_setpoint": ["observed", "controllable"],
             "temperature": ["observed", "outcome"], "failure": ["observed", "outcome"]}
    variables = [{"id": c, "description": f"{c} sensor", "unit": "x", "roles": roles.get(c, ["observed"]),
                  **({"minimum": -1e6, "maximum": 1e6} if c == "coolant_setpoint" else {})} for c in OBSERVABLE_COLUMNS]
    variables[-1].update(dtype="binary")
    return {"name": "plant A", "variables": variables,
            "time": {"start": "2026-01-01T00:00:00", "timezone": "Asia/Kolkata", "cadence_seconds": 60}, **over}


@pytest.fixture
def svc(tmp_path):
    s = TwinieService(tmp_path)
    return s, s.load_simulator(sample_count=600, seed=3)["dataset_id"]


def test_attach_versions_and_persists_across_restart(svc, tmp_path):
    s, ds = svc
    a = s.context.attach_specification(ds, spec())
    b = s.context.attach_specification(ds, spec(name="plant A v2"))
    assert (a["spec_version"], b["spec_version"]) == (1, 2)
    assert s.context.get_specification(ds)["spec_id"] == b["spec_id"]
    s2 = TwinieService(tmp_path)  # new process: dataset ids are gone, the fingerprint still matches
    ds2 = s2.load_simulator(sample_count=600, seed=3)["dataset_id"]
    assert s2.context.get_specification(ds2)["spec_id"] == b["spec_id"]
    assert s2.context.specs.get(a["spec_id"])["integrity"] == "ok"


def test_window_shares_parent_specification(svc):
    s, ds = svc
    rec = s.context.attach_specification(ds, spec())
    win = s.create_window(ds, 0, 300)["dataset_id"]
    assert s.context.get_specification(win)["spec_id"] == rec["spec_id"]


@pytest.mark.parametrize("mutate,message", [
    (lambda d: d["variables"].append(dict(d["variables"][0])), "unique"),
    (lambda d: d["variables"][2].pop("minimum"), "minimum and maximum"),
    (lambda d: d["variables"][2].update(roles=["outcome"]), "also be 'observed'"),
    (lambda d: d.update(background=[{"kind": "exogenous", "variables": ["nope"], "source": "x"}]), "undeclared"),
    (lambda d: d["time"].update(timezone="Mars/Base"), "timezone"),
    (lambda d: d.update(time={"timezone": "UTC"}), "row clock"),
    (lambda d: d.update(background=[{"kind": "exogenous", "variables": ["temperature", "failure"], "source": "x"}]), "one variable"),
])
def test_invalid_specifications_are_rejected(svc, mutate, message):
    s, ds = svc
    d = spec()
    mutate(d)
    with pytest.raises(ServiceError, match=message):
        s.context.attach_specification(ds, d)
    assert s.context.get_specification(ds) is None  # nothing saved


def test_spec_must_match_the_data(svc):
    s, ds = svc
    d = spec()
    d["variables"][4].update(maximum=1.0, minimum=0.0)  # real values exceed this
    with pytest.raises(ServiceError, match="violate the declared physical maximum"):
        s.context.attach_specification(ds, d)
    d = spec()
    d["variables"][0]["id"] = "not_a_column"
    with pytest.raises(ServiceError, match="not in the data"):
        s.context.attach_specification(ds, d)
    d = spec(time={"time_column": "ts"})
    with pytest.raises(ServiceError, match="was not given when the data was loaded"):
        s.context.attach_specification(ds, d)


def test_capabilities_follow_the_declaration_not_the_names(svc):
    s, ds = svc
    none = s.context.assess(ds)["capabilities"]
    assert none["discovery"]["status"] == "SUPPORTED" and none["identification"]["status"] == "UNSUPPORTED"
    d = spec()
    for v in d["variables"]:  # declare nothing as controllable, even though 'coolant_setpoint' sounds like a knob
        v["roles"] = [r for r in v["roles"] if r != "controllable"]
        v.pop("minimum", None), v.pop("maximum", None)
    s.context.attach_specification(ds, d)
    caps = s.context.assess(ds)["capabilities"]
    assert caps["intervention_recommendation"]["status"] == "UNSUPPORTED"
    assert caps["identification"]["status"] == "REQUIRES_EVIDENCE"  # runnable, never "supported" = identified
    s.context.attach_specification(ds, spec())
    assert s.context.assess(ds)["capabilities"]["intervention_recommendation"]["status"] == "REQUIRES_EVIDENCE"
    assert s.context.assess(ds)["capabilities"]["event_alignment"]["status"] == "SUPPORTED"


def test_unconfirmed_exogeneity_is_flagged_not_trusted(svc):
    s, ds = svc
    bg = [{"kind": "exogenous", "variables": ["coolant_setpoint"], "source": "plant engineer"}]
    s.context.attach_specification(ds, spec(background=bg))
    assert any("not confirmed" in a for a in s.context.assess(ds)["advisory"])


def test_non_factory_columns_are_reported_unsupported_for_the_engine():
    d = DatasetSpec.model_validate({"name": "x", "variables": [{"id": "rpm", "description": "shaft speed"}]})
    caps = assess_capabilities(d, ["rpm", "bearing_temp"])["capabilities"]
    assert caps["discovery"]["status"] == caps["identification"]["status"] == "UNSUPPORTED"
    assert "factory telemetry schema" in caps["discovery"]["reasons"][0]


def test_rest_round_trip_and_errors(tmp_path):
    c = TestClient(create_app(data_dir=tmp_path))
    ds = c.post("/api/datasets/simulator", json={"sample_count": 600, "seed": 3}).json()["dataset_id"]
    assert c.get(f"/api/datasets/{ds}/specification").status_code == 404
    r = c.post(f"/api/datasets/{ds}/specification", json=spec())
    assert r.status_code == 200 and r.json()["spec_version"] == 1
    assert c.get(f"/api/datasets/{ds}/capabilities").json()["spec_version"] == 1
    assert c.post(f"/api/datasets/{ds}/specification", json={"name": "x", "variables": []}).status_code == 422
    bad = spec()
    bad["variables"][0]["id"] = "ghost"
    assert c.post(f"/api/datasets/{ds}/specification", json=bad).status_code == 400
