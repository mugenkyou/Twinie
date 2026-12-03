"""Known-boundary evidence on discovery reports: attached as provenance, never part of the graph or model identity."""
from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient
import pytest

from twinie.application.service import ServiceError, TwinieService
from twinie.integrations.mcp.server import create_server
from twinie_api.main import create_app

CFG = {"algorithm": "fci", "ci_test": "fisherz_power", "max_samples": 400}


def _edges(result: dict) -> list:
    return [(e["source"], e["source_endpoint"], e["target"], e["target_endpoint"]) for e in result["report"]["edges"]]


def test_unavailable_when_no_boundaries_are_supplied(tmp_path) -> None:
    service = TwinieService(tmp_path)
    ds = service.load_simulator(1000, 5)["dataset_id"]
    ev = service.discover(ds, CFG)["report"]["boundary_evidence"]
    assert ev["assessment_available"] is False and ev["crosses_known_boundary"] is None and ev["boundary_positions"] == []
    assert "does not imply" in ev["explanation"]


def test_crossing_endpoint_and_invalid_positions_follow_half_open_semantics(tmp_path) -> None:
    service = TwinieService(tmp_path)
    ds = service.load_simulator(1000, 5)["dataset_id"]
    crossed = service.discover(ds, CFG, known_boundary_positions=[500])
    ev = crossed["report"]["boundary_evidence"]
    assert ev["crosses_known_boundary"] is True and ev["boundary_positions"] == [500]
    assert "evidence only" in ev["explanation"]
    # A boundary at either end of the dataset is not strictly inside it.
    for edge in (0, 1000):
        ev = service.discover(ds, CFG, known_boundary_positions=[edge])["report"]["boundary_evidence"]
        assert ev["assessment_available"] is True and ev["crosses_known_boundary"] is False and ev["boundary_positions"] == []
    for bad in ([-1], [1001], [5, 5]):
        with pytest.raises(ServiceError, match="validation failed"):
            service.discover(ds, CFG, known_boundary_positions=bad)


def test_boundary_evidence_never_changes_the_graph_or_the_model_id(tmp_path) -> None:
    service = TwinieService(tmp_path)
    ds = service.load_simulator(1000, 5)["dataset_id"]
    plain = service.discover(ds, CFG)
    flagged = service.discover(ds, CFG, known_boundary_positions=[500])
    assert plain["report_id"] != flagged["report_id"]
    assert _edges(plain) == _edges(flagged)
    m1 = service.build_model(ds, plain["report_id"])["model_id"]
    m2 = service.build_model(ds, flagged["report_id"])["model_id"]
    assert m1 == m2  # provenance is excluded from identity


def test_rest_and_mcp_accept_the_same_positions(tmp_path) -> None:
    client = TestClient(create_app(tmp_path))
    server = create_server(tmp_path)
    ds = client.post("/api/datasets/simulator", json={"sample_count": 1000, "seed": 5}).json()["dataset_id"]
    rest = client.post("/api/discovery", json={"dataset_id": ds, **CFG, "known_boundary_positions": [500]})
    assert rest.status_code == 200, rest.text
    mds = asyncio.run(server.call_tool("load_telemetry", {"source": "simulator", "sample_count": 1000, "seed": 5}))[1]["dataset_id"]
    mcp = asyncio.run(server.call_tool("discover_causal_graph", {"dataset_id": mds, **CFG, "known_boundary_positions": [500]}))[1]
    assert rest.json()["report"]["boundary_evidence"] == mcp["report"]["boundary_evidence"]
    assert client.post("/api/discovery", json={"dataset_id": ds, **CFG, "known_boundary_positions": [-3]}).status_code in (400, 422)
