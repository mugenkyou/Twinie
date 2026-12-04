"""Paired simulator interventions through the one service, the MCP tool and the REST route."""
from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient
from mcp.server.fastmcp.exceptions import ToolError
import pytest

from twinie.application.service import ServiceError, TwinieService
from twinie.integrations.mcp.server import create_server
from twinie_api.main import create_app

ARGS = {"control_variable": "coolant_setpoint", "intervention_value": 38.0, "sample_count": 600, "seed": 7}


def _strip(result: dict) -> dict:
    return {k: v for k, v in result.items() if k not in {"simulation_id", "scenario_id"}}


def test_service_simulation_is_reproducible_and_labelled(tmp_path) -> None:
    service = TwinieService(tmp_path)
    ds = service.load_simulator(600, 7)["dataset_id"]
    a = service.simulate_intervention(ds, "coolant_setpoint", 38.0)
    b = service.simulate_intervention(ds, "coolant_setpoint", 38.0)
    assert _strip(a) == _strip(b)  # same seed, same scenario: identical measured outcomes
    assert a["simulation_only"] is True and a["comparison_method"] == "common_random_numbers_by_simulator_stage"
    assert a["evidence_class"] == "SIMULATOR_ONLY" and a["simulator"] == "FactorySimulator" and a["simulator_version"]
    assert a["simulator_configuration"]["structural_equations"]
    assert a["seed"] == 7 and a["n_observations"] == 600 and a["scenario_id"] == ds
    assert a["metric_deltas"]["mean_temperature"]["absolute_change"] < 0  # more coolant flow cools the machine
    assert any("not an observationally estimated causal effect" in s for s in a["limitations"])


def test_service_simulation_rejects_unsupported_datasets_and_values(tmp_path) -> None:
    service = TwinieService(tmp_path)
    ds = service.load_simulator(600, 7)["dataset_id"]
    window = service.create_window(ds, 0, 300)["dataset_id"]
    with pytest.raises(ServiceError, match="loaded from the simulator"):
        service.simulate_intervention(window, "coolant_setpoint", 38.0)
    with pytest.raises(ServiceError, match="not permitted"):
        service.simulate_intervention(ds, "temperature", 50.0)
    with pytest.raises(ServiceError, match="outside permitted range"):
        service.simulate_intervention(ds, "coolant_setpoint", 500.0)
    with pytest.raises(ServiceError, match="number"):
        service.simulate_intervention(ds, "coolant_setpoint", True)
    with pytest.raises(ServiceError):
        service.simulate_intervention("ds_unknown", "coolant_setpoint", 38.0)


def test_mcp_and_rest_share_one_service_and_agree(tmp_path) -> None:
    server = create_server(tmp_path)
    client = TestClient(create_app(tmp_path))
    ds = client.post("/api/datasets/simulator", json={"sample_count": 600, "seed": 7}).json()["dataset_id"]
    rest = client.post(f"/api/datasets/{ds}/simulations", json={k: v for k, v in ARGS.items() if k != "sample_count" and k != "seed"})
    assert rest.status_code == 200, rest.text
    mcp_ds = asyncio.run(server.call_tool("load_telemetry", {"source": "simulator", "sample_count": 600, "seed": 7}))[1]["dataset_id"]
    mcp = asyncio.run(server.call_tool("simulate_intervention", {"dataset_id": mcp_ds, **{k: v for k, v in ARGS.items() if k not in {"sample_count", "seed"}}}))[1]
    assert _strip(rest.json()) == _strip(mcp)

    bad = client.post(f"/api/datasets/{ds}/simulations", json={**ARGS, "control_variable": "temperature"})
    assert bad.status_code in (400, 422)
    with pytest.raises(ToolError, match="not permitted"):
        asyncio.run(server.call_tool("simulate_intervention", {"dataset_id": mcp_ds, **ARGS, "control_variable": "temperature"}))
