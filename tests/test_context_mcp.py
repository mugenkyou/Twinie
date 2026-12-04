"""REST and MCP expose the same dataset-context behaviour through one service."""
from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient
from mcp.server.fastmcp.exceptions import ToolError

from twinie.integrations.mcp.server import create_server
from twinie_api.main import create_app
from test_context_spec import spec


def mcp(server, tool, args):
    return asyncio.run(server.call_tool(tool, args))[1]


@pytest.fixture
def both(tmp_path):
    """Two processes sharing one data dir; each loads the same simulator data, so fingerprints match."""
    client, server = TestClient(create_app(data_dir=tmp_path)), create_server(tmp_path)
    r_ds = client.post("/api/datasets/simulator", json={"sample_count": 600, "seed": 3}).json()["dataset_id"]
    m_ds = mcp(server, "load_telemetry", {"source": "simulator", "sample_count": 600, "seed": 3})["dataset_id"]
    return client, server, r_ds, m_ds


def test_specification_and_capabilities_agree(both):
    client, server, r_ds, m_ds = both
    saved = mcp(server, "set_dataset_specification", {"dataset_id": m_ds, "specification": spec()})
    rest_caps = client.get(f"/api/datasets/{r_ds}/capabilities").json()
    mcp_caps = mcp(server, "get_dataset_capabilities", {"dataset_id": m_ds})
    assert rest_caps["spec_id"] == mcp_caps["spec_id"] == saved["spec_id"]  # written by MCP, read by REST
    assert rest_caps["capabilities"] == mcp_caps["capabilities"]
    assert client.get(f"/api/datasets/{r_ds}/specification").json()["spec"] == saved["spec"]


def test_events_ingested_over_rest_align_identically_over_mcp(both):
    client, server, r_ds, m_ds = both
    client.post(f"/api/datasets/{r_ds}/specification", json=spec())
    events = [{"timestamp": "2026-01-01T05:31:00", "kind": "restart"}, {"timestamp": "2026-01-01T05:31:20", "kind": "alarm"},
              {"timestamp": "junk", "kind": "alarm"}]
    eid = client.post(f"/api/datasets/{r_ds}/events", json={"source": "log", "events": events}).json()["event_set_id"]
    via_rest = client.post(f"/api/datasets/{r_ds}/events/{eid}/align").json()
    via_mcp = mcp(server, "align_events", {"dataset_id": m_ds, "event_set_id": eid})
    assert via_rest["placed"] == via_mcp["placed"] and via_rest["rejected_count"] == via_mcp["rejected_count"] == 1
    assert via_rest["rows_with_multiple_events"] == via_mcp["rows_with_multiple_events"] == [331]


def test_snapshot_comparison_agrees(both):
    client, server, r_ds, m_ds = both
    rep = client.post("/api/discovery", json={"dataset_id": r_ds, "algorithm": "fci", "ci_test": "fisherz_power", "max_samples": 500}).json()["report_id"]
    a = client.post(f"/api/datasets/{r_ds}/snapshots", json={"report_id": rep}).json()
    b = client.post(f"/api/datasets/{r_ds}/snapshots", json={"report_id": rep}).json()
    rest = client.post("/api/snapshots/compare", json={"baseline_id": a["snapshot_id"], "other_id": b["snapshot_id"]}).json()
    mcp_out = mcp(server, "compare_graph_snapshots", {"baseline_id": a["snapshot_id"], "other_id": b["snapshot_id"]})
    assert rest == mcp_out
    assert len(mcp(server, "list_graph_snapshots", {"dataset_id": m_ds})["snapshots"]) == 2  # same data, found by fingerprint


def test_recommendations_agree_and_approval_stays_with_people(both):
    client, server, r_ds, m_ds = both
    body = {"treatment": "coolant_setpoint", "outcome": "temperature", "candidates": [28.0], "goal": {"direction": "decrease", "min_change": 1.0}}
    rest = client.post(f"/api/datasets/{r_ds}/recommendations", json=body).json()
    via = mcp(server, "recommend_intervention", {"dataset_id": m_ds, **body})
    assert (rest["tier"], rest["status"]) == (via["tier"], via["status"]) == ("SIMULATOR_ONLY", "SIMULATION_FINDING")
    assert rest["candidates"][0]["evidence"]["outcome_change"] == via["candidates"][0]["evidence"]["outcome_change"]
    assert mcp(server, "get_recommendation", {"recommendation_id": rest["recommendation_id"]})["approval"]["executes_anything"] is False
    tools = {t.name for t in asyncio.run(server.list_tools())}
    assert not {t for t in tools if "approve" in t or "decide" in t}, "an MCP client must not approve its own recommendations"


def test_mcp_errors_surface_as_tool_errors(both):
    _, server, _, m_ds = both
    with pytest.raises(ToolError, match="Invalid dataset specification"):
        mcp(server, "set_dataset_specification", {"dataset_id": m_ds, "specification": {"name": "x", "variables": []}})
    with pytest.raises(ToolError, match="Unknown snapshot_id"):
        mcp(server, "compare_graph_snapshots", {"baseline_id": "snap_x", "other_id": "snap_y"})
