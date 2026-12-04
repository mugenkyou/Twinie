"""Drive the installed `twinie-mcp` server with a real MCP client (stdio) through one industrial failure investigation.

    python scripts/mcp_demo.py            # prints each step; uses a throw-away TWINIE_DATA_DIR

It starts the `twinie-mcp` command, so install it first (pip install ./packages/twinie-mcp). The acceptance step
stands in for the user's explicit choice: in a real session a person decides whether to accept the recommendation.
"""
from __future__ import annotations

import asyncio
from datetime import timedelta
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from pydantic import AnyUrl

CUT = 5000  # the simulator's default regime shift row


def _command() -> str:
    found = shutil.which("twinie-mcp", path=str(Path(sys.executable).parent)) or shutil.which("twinie-mcp")
    if not found:
        raise SystemExit("twinie-mcp is not installed; run: pip install . ./packages/twinie-mcp")
    return found


async def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # stage summaries contain symbols; Windows consoles default to cp1252
    data_dir = tempfile.mkdtemp(prefix="twinie_mcp_demo_")
    params = StdioServerParameters(command=_command(), args=[], env={**os.environ, "TWINIE_DATA_DIR": data_dir})
    with tempfile.TemporaryFile(mode="w+t", encoding="utf-8") as stderr:
        async with stdio_client(params, errlog=stderr) as (read, write):
            async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=300)) as client:
                async def call(tool: str, args: dict) -> dict:
                    result = await client.call_tool(tool, args)
                    assert not result.isError, f"{tool}: {result.content}"
                    return result.structuredContent

                def show(step: str, text: str) -> None:
                    print(f"\n[{step}] {text}")

                info = await client.initialize()
                show("connect", f"server={info.serverInfo.name} protocol={info.protocolVersion}")
                tools = [t.name for t in (await client.list_tools()).tools]
                resources = [str(t.uriTemplate) for t in (await client.list_resource_templates()).resourceTemplates]
                prompts = [p.name for p in (await client.list_prompts()).prompts]
                show("discover", f"{len(tools)} tools, resource templates {resources}, prompts {prompts}")
                assert {"load_telemetry", "run_investigation", "simulate_intervention"} <= set(tools)

                sim = await call("load_telemetry", {"source": "simulator", "seed": 42})
                ds = sim["dataset_id"]
                show("register", f"dataset {ds}: {sim['row_count']} rows, columns {sim['columns']}")
                quality = await call("assess_data_quality", {"dataset_id": ds})
                show("quality", f"status={quality['status']}")
                regime = await call("assess_regime_shift", {"dataset_id": ds, "reference_start": 0, "reference_end": CUT,
                                                            "current_start": CUT, "current_end": 2 * CUT})
                show("regime", f"status={regime['report']['status']}")
                pre = (await call("create_window", {"dataset_id": ds, "start": 0, "end": CUT, "label": "pre_shift"}))["dataset_id"]

                question = {"dataset_id": pre, "treatment": "coolant_setpoint", "outcome": "temperature"}
                ask = await call("run_investigation", {**question, "setpoints_exogenous_confirmed": True})
                show("route", f"status={ask['status']}; recommended {ask['routing']['selected']}")
                for reason in ask["routing"].get("rationale", []):
                    print(f"    reason: {reason}")
                for assumption in ask["routing"].get("assumptions_to_confirm", []):
                    print(f"    requires confirmation: {assumption}")
                await call("accept_routing_decision", {"decision_id": ask["routing"]["decision_id"],
                                                       "acknowledge_setpoint_exogeneity": True})  # stands in for the user
                started = await call("start_investigation", {
                    **question, "routing_decision_id": ask["routing"]["decision_id"],
                    "single_regime_confirmed": True, "temporal_continuity_confirmed": True,
                    "target_value": 30.0, "baseline_value": 20.0})
                show("progress", f"started {started['run_id']}; polling actual recorded stages")
                seen: dict[str, str] = {}
                while True:
                    execution = await call("get_execution", {"run_id": started["run_id"]})
                    for stage in execution["stages"]:
                        name, status = stage["stage_name"], stage["status"]
                        if status != "PENDING" and seen.get(name) != status:
                            print(f"    {name:<22} {status:<15} {stage.get('summary') or ''}".rstrip())
                            seen[name] = status
                    if execution["overall_status"] != "RUNNING":
                        break
                    await asyncio.sleep(0.25)
                run = await call("get_investigation_run", {"run_id": started["run_id"]})
                show("investigate", f"run {run['run_id']} status={run['status']}: {run['headline']}")
                ident = (run.get("identification") or {}).get("identification")
                est = (run.get("estimate") or {}).get("estimate")
                show("identify", f"{ident['status'] if ident else 'not run'}; adjustment set {ident and ident.get('adjustment_set')}")
                show("estimate", json.dumps({k: est[k] for k in ("status", "estimated_effect", "ci_lower", "ci_upper")}) if est else "no estimate (abstained)")
                for label in ("assumptions", "limitations"):
                    show(label, f"{len(run.get(label, []))} recorded")
                    for item in run.get(label, []):
                        print(f"    - {item}")
                for item in run.get("abstentions", []):
                    print(f"    abstention: {item['stage']}: {item['reason']}")
                for item in run.get("failures", []):
                    print(f"    failure: {item['stage']}: {item['reason']}")

                sim_ds = ds  # the full simulator dataset has the scenario; the window does not
                what_if = await call("simulate_intervention", {"dataset_id": sim_ds, "control_variable": "coolant_setpoint",
                                                               "intervention_value": 38.0, "sample_count": 2000})
                delta = what_if["metric_deltas"]["mean_temperature"]["absolute_change"]
                show("simulate", f"coolant_setpoint -> 38.0: mean temperature change {delta:+.2f} "
                                 f"(simulation_only={what_if['simulation_only']}, {what_if['comparison_method']})")

                # Honest failure modes: an unsupported what-if is an error, and withheld confirmations abstain.
                bad = await client.call_tool("simulate_intervention", {"dataset_id": pre, "control_variable": "coolant_setpoint",
                                                                       "intervention_value": 38.0})
                show("error", f"simulate on a window dataset -> isError={bad.isError}: {bad.content[0].text[:90]}")
                unconfirmed = await call("run_investigation", {**question, "routing_decision_id": ask["routing"]["decision_id"],
                                                               "target_value": 30.0, "baseline_value": 20.0})
                show("abstain", f"stationarity not confirmed -> status={unconfirmed['status']}; "
                                f"estimate={(unconfirmed.get('estimate') or {}).get('estimate', {}).get('status')}")
                for item in unconfirmed.get("abstentions", []):
                    print(f"    reason: {item['stage']}: {item['reason']}")
                disc = run["discovery"]
                prompt = await client.get_prompt("investigate_industrial_failure", {
                    "dataset_id": pre, "report_id": disc["report_id"], "model_id": run["model_id"]})
                show("prompt", f"investigate_industrial_failure -> {len(prompt.messages)} message(s), "
                               f"{len(prompt.messages[0].content.text)} chars")

                final = await call("get_investigation_run", {"run_id": run["run_id"]})
                show("report", f"integrity={final['integrity']}; assumptions={len(final.get('assumptions', []))}; "
                               f"limitations={len(final.get('limitations', []))}")
                uri = f"twinie://investigations"
                listing = await client.read_resource(AnyUrl(uri))
                show("resource", f"{uri} readable ({len(listing.contents)} content item)")
    shutil.rmtree(data_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
