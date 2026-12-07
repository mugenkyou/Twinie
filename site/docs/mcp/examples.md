---
description: Six agent workflows using real Twinie MCP tools and parameter names.
---
# Example workflows

Each example gives the request you would make in plain language and the tool calls an agent should issue. Parameter names are from the live tool schemas ([Tools](tools.md)); ids such as `ds_…` are returned by earlier calls. All data are synthetic.

## 1. Start an investigation

> Load the Factory Cooling Failure scenario, check data quality, compare the baseline and incident windows, and propose a method. Don't accept it.

```text
load_factory_scenario {}                                   -> dataset_id, windows, suggested question
assess_data_quality   {"dataset_id": "ds_…"}               -> PASS / WARNING / FAIL
assess_regime_shift   {"dataset_id": "ds_…", "reference_start": 0, "reference_end": 5000,
                       "current_start": 5000, "current_end": 6000}
recommend_discovery_config {"dataset_id": "ds_…", "treatment": "coolant_setpoint", "outcome": "temperature"}
```

The last call returns a routing decision with `rationale`, `rejected` candidates and `assumptions`. The agent stops and reports them.

## 2. Investigate overheating

> Does the coolant setpoint affect temperature? Use the recommended method if I approve it.

After you approve:

```text
accept_routing_decision {"decision_id": "rd_…", "acknowledge_setpoint_exogeneity": true}
run_investigation {"dataset_id": "ds_…", "treatment": "coolant_setpoint", "outcome": "temperature",
                   "routing_decision_id": "rd_…", "setpoints_exogenous_confirmed": true,
                   "single_regime_confirmed": true, "temporal_continuity_confirmed": true}
```

Only set the confirmations to `true` when you have actually confirmed them. Without an accepted decision the result is `needs_acceptance`. For a long run use `start_investigation` with the same arguments, then poll `get_execution {"run_id": "run_…"}`.

## 3. Review a graph

> Explain the discovered relationships and which directions are unresolved.

```text
get_discovery_report {"report_id": "…"}
```

The agent should group edges by `direction_status` and `orientation_source` ([Causal discovery](../causal-discovery.md)), say which arrows came from the setpoint assumption, and avoid writing "X causes Y" for edges with circle endpoints. The graph is also readable as a resource: `twinie://datasets/{dataset_id}/reports/{report_id}/models/{model_id}/graph`.

## 4. Estimate an effect

> Is the effect of setting coolant_setpoint to 24.76 identifiable? Give the estimate or the reason it abstained.

```text
build_partial_scm      {"dataset_id": "ds_…", "report_id": "…"}                 -> model_id
identify_intervention  {"dataset_id": "ds_…", "report_id": "…", "model_id": "…",
                        "treatment": "coolant_setpoint", "outcome": "temperature"}   -> identification_id, adjustment set
estimate_causal_effect {"dataset_id": "ds_…", "report_id": "…", "model_id": "…",
                        "identification_id": "…", "target_value": 24.76, "baseline_value": 21.2,
                        "single_regime_confirmed": true, "temporal_continuity_confirmed": true}
```

The result is `ESTIMATED` with an interval, or `INSUFFICIENT_DATA` / `UNSUPPORTED` with a reason. Report the adjustment set, the contrast (21.2 to 24.76) and the reason when it abstains. See [Effect estimation](../effect-estimation.md).

## 5. Run an intervention

> What happens in the simulator if the coolant setpoint is set to 30?

```text
simulate_intervention {"dataset_id": "ds_…", "control_variable": "coolant_setpoint", "intervention_value": 30, "seed": 42}
```

Works only on a dataset loaded from the simulator, within 5 to 40 L/min. The result has `simulation_only: true`. It is a simulator experiment, not an estimate from observational data ([Interventions](../interventions.md)).

## 6. Retrieve a previous investigation

> Find my last run on this dataset and explain its evidence.

```text
list_investigation_runs {"dataset_id": "ds_…", "limit": 5}
get_investigation_run   {"run_id": "run_…"}
search_causal_memory    {"treatment": "coolant_setpoint", "outcome": "temperature"}
```

Saved investigations: `list_investigations`, `get_investigation`, `compare_investigations {"investigation_a": "…", "investigation_b": "…"}` (descriptive, no statistical test).

> A recorded run of a real client against an older build is in `docs/architecture/mcp_demo_transcript.txt`. It shows 29 tools and a different configuration from the current code, so use it for the shape of the interaction, not for numbers.
