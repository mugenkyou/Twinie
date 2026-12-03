"""The installable `twinie-mcp` launcher, driven by a real MCP client over stdio."""
from __future__ import annotations

import asyncio
from datetime import timedelta
import os
import sys
import tempfile

import pytest

pytest.importorskip("twinie_mcp", reason="install ./packages/twinie-mcp to run the launcher test")

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


def test_launcher_serves_the_one_service_over_stdio(tmp_path) -> None:
    params = StdioServerParameters(command=sys.executable, args=["-m", "twinie_mcp"],
                                   env={**os.environ, "TWINIE_DATA_DIR": str(tmp_path)})

    async def scenario() -> dict:
        with tempfile.TemporaryFile(mode="w+t", encoding="utf-8") as stderr:
            async with stdio_client(params, errlog=stderr) as (read, write):
                async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=120)) as client:
                    info = await client.initialize()
                    names = {t.name for t in (await client.list_tools()).tools}
                    ds = (await client.call_tool("load_telemetry", {"source": "simulator", "sample_count": 800, "seed": 3})).structuredContent
                    sim = (await client.call_tool("simulate_intervention", {
                        "dataset_id": ds["dataset_id"], "control_variable": "machine_load_setpoint",
                        "intervention_value": 0.25})).structuredContent
                    bad = await client.call_tool("simulate_intervention", {
                        "dataset_id": ds["dataset_id"], "control_variable": "temperature", "intervention_value": 50.0})
                    return {"server": info.serverInfo.name, "names": names, "sim": sim, "bad": bad}

    out = asyncio.run(scenario())
    assert out["server"] == "twinie"
    assert {"load_telemetry", "run_investigation", "simulate_intervention", "discover_causal_graph"} <= out["names"]
    assert out["sim"]["simulation_only"] is True and out["sim"]["n_observations"] == 800
    assert out["bad"].isError is True  # an unsupported control is an error the client can read, not a result
