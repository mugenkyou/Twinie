"""Engineer-declared causal DAG validation & conditional prediction."""
from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from twinie.application.service import ServiceError, TwinieService
from twinie.engine.telemetry.schema import OBSERVABLE_COLUMNS
from twinie_api.main import create_app


def _spec_payload(**over) -> dict:
    roles = {
        "machine_load_setpoint": ["observed", "candidate_treatment", "controllable"],
        "coolant_setpoint": ["observed", "candidate_treatment", "controllable"],
        "temperature": ["observed", "outcome"],
        "failure": ["observed", "outcome"],
    }
    variables = [
        {
            "id": col,
            "description": f"{col} sensor",
            "unit": "u",
            "dtype": "binary" if col == "failure" else "continuous",
            "roles": roles.get(col, ["observed"]),
            **({"minimum": -1e6, "maximum": 1e6} if "controllable" in roles.get(col, []) else {}),
        }
        for col in OBSERVABLE_COLUMNS
    ]
    return {
        "name": "factory_spec",
        "variables": variables,
        "time": {"start": "2026-01-01T00:00:00", "timezone": "UTC", "cadence_seconds": 60},
        **over,
    }


def _edges() -> list[dict[str, str]]:
    return [
        {"source": "coolant_setpoint", "target": "coolant_flow"},
        {"source": "coolant_flow", "target": "temperature"},
        {"source": "machine_load_setpoint", "target": "machine_load"},
        {"source": "machine_load", "target": "temperature"},
        {"source": "temperature", "target": "failure"},
    ]


def test_engineer_dag_rejects_cycles_and_predicts_strictly_conditional(tmp_path) -> None:
    svc = TwinieService(tmp_path)
    ds = svc.load_simulator(sample_count=600, seed=42)
    # 600-row simulator has a midpoint regime shift (~row 300), so [0, 500) spans it cleanly.
    straddling = svc.create_window(ds["dataset_id"], 0, 500, "straddling")
    pre = svc.create_window(ds["dataset_id"], 0, 240, "pre_shift")
    did = pre["dataset_id"]

    with pytest.raises(ServiceError, match="Attach a DatasetSpec"):
        svc.context.register_engineer_graph(
            did, version="1.0.0", variables=list(OBSERVABLE_COLUMNS), edges=_edges(),
            author="Dr. Rao", source_reference="SOP-12", assumptions=["Linear mechanisms"],
        )

    svc.context.attach_specification(did, _spec_payload())

    # Cyclic graph is rejected before persistence.
    cyclic_edges = [*_edges(), {"source": "temperature", "target": "coolant_setpoint"}]
    with pytest.raises(ServiceError, match="acyclic"):
        svc.context.register_engineer_graph(
            did, version="1.0.0", variables=list(OBSERVABLE_COLUMNS), edges=cyclic_edges,
            author="Dr. Rao", source_reference="SOP-12", assumptions=["Linear mechanisms"],
        )

    graph = svc.context.register_engineer_graph(
        did, version="1.0.0", variables=list(OBSERVABLE_COLUMNS), edges=_edges(),
        author="Dr. Rao", source_reference="SOP-12", assumptions=["Engineer-declared cooling path"],
    )
    assert graph["origin"] == "ENGINEER_DECLARED"
    assert graph["integrity"] == "ok"

    # Abstains if single_regime_confirmed or temporal_continuity_confirmed is False.
    abstained = svc.context.predict_conditional(
        did, graph["graph_id"], treatment="coolant_setpoint", outcome="temperature",
        baseline_value=21.0, target_value=24.0, single_regime_confirmed=False, temporal_continuity_confirmed=False,
    )
    assert abstained["status"] == "ABSTAINED"
    assert abstained["paired_difference"] is None
    assert abstained["reasons"][0]["code"] == "single_regime_not_confirmed"

    # Also abstains cleanly when data straddles a detected regime shift.
    straddle_graph = svc.context.register_engineer_graph(
        straddling["dataset_id"], version="1.0.0", variables=list(OBSERVABLE_COLUMNS), edges=_edges(),
        author="Dr. Rao", source_reference="SOP-12", assumptions=["Engineer-declared cooling path"],
    )
    straddle_pred = svc.context.predict_conditional(
        straddling["dataset_id"], straddle_graph["graph_id"], treatment="coolant_setpoint", outcome="temperature",
        baseline_value=21.0, target_value=22.0, single_regime_confirmed=True, temporal_continuity_confirmed=True,
    )
    assert straddle_pred["status"] == "ABSTAINED"
    assert straddle_pred["reasons"][0]["code"] == "regime_change_detected"

    # Succeeds cleanly on a genuinely stationary single-regime generic dataset.
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(7)
    n = 300
    valve = rng.uniform(0.0, 10.0, n)
    flow = 2.0 * valve + rng.normal(0.0, 0.5, n)
    pressure = -1.5 * flow + rng.normal(0.0, 0.4, n)
    gen_csv = pd.DataFrame({"valve": valve, "flow": flow, "pressure": pressure}).to_csv(index=False).encode()
    g_ds = svc.load_csv_bytes("stationary.csv", gen_csv, 10_000_000, generic=True)
    gid = g_ds["dataset_id"]
    svc.context.attach_specification(gid, {
        "name": "stationary_valve_line",
        "variables": [
            {"id": "valve", "description": "valve", "unit": "u", "dtype": "continuous",
             "roles": ["observed", "candidate_treatment", "controllable"], "minimum": 0.0, "maximum": 10.0},
            {"id": "flow", "description": "flow", "unit": "u", "dtype": "continuous", "roles": ["observed"]},
            {"id": "pressure", "description": "pressure", "unit": "u", "dtype": "continuous", "roles": ["observed", "outcome"]},
        ],
        "time": {"start": "2026-01-01T00:00:00", "timezone": "UTC", "cadence_seconds": 60},
    })
    g_graph = svc.context.register_engineer_graph(
        gid, version="1.0.0", variables=["valve", "flow", "pressure"],
        edges=[{"source": "valve", "target": "flow"}, {"source": "flow", "target": "pressure"}],
        author="Dr. Rao", source_reference="SOP-14", assumptions=["Linear stationary valve -> flow -> pressure"],
    )
    pred = svc.context.predict_conditional(
        gid, g_graph["graph_id"], treatment="valve", outcome="pressure",
        baseline_value=4.0, target_value=6.0,
        single_regime_confirmed=True, temporal_continuity_confirmed=True,
    )
    assert pred["status"] == "CONDITIONALLY_PREDICTED", pred["reasons"]
    assert pred["provenance"]["graph_origin"] == "ENGINEER_DECLARED"
    assert pred["actual_intervention_executed"] is False
    assert pred["uncertainty"]["residual_spread_is_confidence_interval"] is False
    assert pred["paired_difference"] == pytest.approx(-6.0, abs=0.4)
    assert pred["integrity"] == "ok"


def test_engineer_dag_and_prediction_http_endpoints(tmp_path) -> None:
    app = create_app(data_dir=tmp_path)
    client = TestClient(app)
    sim = client.post("/api/datasets/simulator", json={"sample_count": 400, "seed": 7}).json()
    did = sim["dataset_id"]
    assert client.post(f"/api/datasets/{did}/specification", json=_spec_payload()).status_code == 200

    res = client.post(
        f"/api/datasets/{did}/engineer-graphs",
        json={
            "version": "1.0.0",
            "variables": list(OBSERVABLE_COLUMNS),
            "edges": _edges(),
            "author": "Plant Control Lead",
            "source_reference": "P&ID-204",
            "assumptions": ["Coolant drives coolant flow which cools temperature."],
        },
    )
    assert res.status_code == 200, res.text
    gid = res.json()["graph_id"]
    assert len(client.get(f"/api/datasets/{did}/engineer-graphs").json()) == 1
    assert client.get(f"/api/engineer-graphs/{gid}").json()["graph_id"] == gid

    p_res = client.post(
        f"/api/datasets/{did}/engineer-graphs/{gid}/conditional-predictions",
        json={
            "treatment": "coolant_setpoint",
            "outcome": "temperature",
            "baseline_value": 21.0,
            "target_value": 23.0,
            "single_regime_confirmed": True,
            "temporal_continuity_confirmed": True,
        },
    )
    assert p_res.status_code == 200, p_res.text
    pred = p_res.json()
    assert pred["prediction_id"].startswith("cp_")
    assert pred["status"] in {"CONDITIONALLY_PREDICTED", "ABSTAINED"}
    assert len(client.get(f"/api/datasets/{did}/conditional-predictions").json()) == 1
    assert client.get(f"/api/conditional-predictions/{pred['prediction_id']}").json()["prediction_id"] == pred["prediction_id"]
