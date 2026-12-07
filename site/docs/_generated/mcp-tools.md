43 tools, generated from the live server by `site/scripts/generate-reference.py`. Every tool returns structured JSON; failures are raised as MCP tool errors.

### `load_telemetry`

Load observable telemetry from a local CSV file or the built-in simulator. Returns a dataset_id.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `source` | string | yes |  |
| `path` | null or string | no | `null` |
| `sample_count` | integer or null | no | `null` |
| `seed` | integer or null | no | `null` |
| `time_column` | null or string | no | `null` |
| `timezone` | string | no | `"UTC"` |
| `generic` | boolean | no | `false` |

### `load_factory_scenario`

Load the guided 'Factory Cooling Failure' scenario: synthetic simulator telemetry (6000 rows, incident from row 5000) with its suggested question and windows. No seed loads the shipped canonical telemetry; a seed generates new telemetry from the same simulator. It never exposes ground truth.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `seed` | integer or null | no | `null` |

### `generate_hypotheses`

Candidate explanations (heat-exchanger effectiveness, hidden stress, machine load, coolant blockage) read from the stored discovery report, regime comparison and optional identification/estimate. Rule-based, unscored; each lists supporting, contradicting and missing evidence. Candidates to examine, not findings.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `report_id` | string | yes |  |
| `outcome` | string | yes |  |
| `identification_id` | null or string | no | `null` |
| `estimate_id` | null or string | no | `null` |

### `list_datasets`

List telemetry datasets registered in this session with their metadata and lineage.

_No parameters._

### `describe_dataset`

Dataset metadata plus per-column summary statistics (no raw rows).

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |

### `create_window`

Register rows [start, end) of a dataset as a new child dataset (an observation window). The label becomes the regime label used by discovery.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `start` | integer | yes |  |
| `end` | integer | yes |  |
| `label` | null or string | no | `null` |

### `simulate_intervention`

Simulator-only what-if: compare a baseline run with one control (machine_load_setpoint or coolant_setpoint) set to a value, same seed and common random numbers. Needs a dataset loaded from the simulator. Returns measured synthetic outcomes with deltas; it is NOT an observational causal estimate, a real-world prediction or an equipment command.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `control_variable` | string | yes |  |
| `intervention_value` | number | yes |  |
| `sample_count` | integer or null | no | `null` |
| `seed` | integer or null | no | `null` |

### `assess_data_quality`

Assess the quality of a registered telemetry dataset without modifying it.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `min_observations` | integer or null | no | `null` |
| `constant_window` | integer or null | no | `null` |
| `stale_repeat_threshold` | integer or null | no | `null` |
| `max_example_indices` | integer or null | no | `null` |

### `assess_regime_shift`

Compare two explicit, non-overlapping telemetry windows for statistical regime shifts.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `reference_start` | integer | yes |  |
| `reference_end` | integer | yes |  |
| `current_start` | integer | yes |  |
| `current_end` | integer | yes |  |
| `columns` | array of string or null | no | `null` |
| `min_observations` | integer or null | no | `null` |
| `mean_shift_threshold` | null or number | no | `null` |
| `std_change_threshold` | null or number | no | `null` |
| `ks_stat_threshold` | null or number | no | `null` |
| `correlation_change_threshold` | null or number | no | `null` |

### `recommend_discovery_config`

Adaptive, deterministic recommendation of a supported discovery configuration from this dataset's quality, regime checks, rows, columns, confirmed assumptions, applicable evaluation evidence and earlier routing outcomes. Returns every candidate with its eligibility and reasons, the assumptions to confirm, limitations, whether the recommendation is sufficiently supported, and advisory causal-memory context. Stored as a routing decision; it runs nothing. Status is recommended, needs_input or abstained.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `setpoints_exogenous_confirmed` | boolean | no | `false` |
| `treatment` | null or string | no | `null` |
| `outcome` | null or string | no | `null` |

### `get_routing_decision`

One stored routing decision with its acceptances and recorded discovery outcomes.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `decision_id` | string | yes |  |

### `list_routing_decisions`

Routing decision history, newest first, optionally for one dataset.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | null or string | no | `null` |
| `limit` | integer | no | `50` |

### `accept_routing_decision`

Record that the user explicitly accepted a recommended configuration. Only call when the user asks. A setpoint-tier recommendation also needs acknowledge_setpoint_exogeneity=true, and discovery still needs its own acknowledgement.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `decision_id` | string | yes |  |
| `acknowledge_setpoint_exogeneity` | boolean | no | `false` |

### `run_investigation`

Run the whole pipeline for one causal question in one call: data quality, regime fit, routing, discovery, PAG/partial SCM, identification, estimation only when identified, the conditional-slope diagnostic across operating windows, and advisory causal memory. Persisted with provenance. Without an ACCEPTED routing_decision_id it stops after routing with status needs_acceptance; accept only when the user asks. single_regime_confirmed and temporal_continuity_confirmed are the user's confirmations and are never set on their behalf. Status is completed, abstained, needs_acceptance or failed; every stage reports its own status and reason.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `treatment` | string | yes |  |
| `outcome` | string | yes |  |
| `routing_decision_id` | null or string | no | `null` |
| `setpoints_exogenous_confirmed` | boolean | no | `false` |
| `target_value` | null or number | no | `null` |
| `baseline_value` | null or number | no | `null` |
| `single_regime_confirmed` | boolean | no | `false` |
| `temporal_continuity_confirmed` | boolean | no | `false` |
| `diagnostic_controls` | array of string or null | no | `null` |
| `diagnostic_windows` | array of object or null | no | `null` |
| `title` | null or string | no | `null` |

### `start_investigation`

Start the same unified investigation in the background. Returns a run_id immediately; poll get_execution for actual stage progress and use get_investigation_run for the completed result. Routing acceptance and user confirmations follow the same rules as run_investigation. Runs are process-local and cannot be cancelled.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `treatment` | string | yes |  |
| `outcome` | string | yes |  |
| `routing_decision_id` | null or string | no | `null` |
| `setpoints_exogenous_confirmed` | boolean | no | `false` |
| `target_value` | null or number | no | `null` |
| `baseline_value` | null or number | no | `null` |
| `single_regime_confirmed` | boolean | no | `false` |
| `temporal_continuity_confirmed` | boolean | no | `false` |
| `diagnostic_controls` | array of string or null | no | `null` |
| `diagnostic_windows` | array of object or null | no | `null` |
| `title` | null or string | no | `null` |

### `get_execution`

Read a live or finished investigation execution by run_id, including stage statuses, measured durations and ordered events. A completed result is available through get_investigation_run with the same run_id.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `run_id` | string | yes |  |

### `get_investigation_run`

One stored unified investigation result, with its integrity check.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `run_id` | string | yes |  |

### `list_investigation_runs`

Unified investigation history, newest first, optionally for one dataset.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | null or string | no | `null` |
| `limit` | integer | no | `50` |

### `discover_causal_graph`

Discover a PAG/CPDAG from a registered dataset. Defaults: FCI/KCI, 400 rows, no setpoint tiers. enforce_setpoint_tiers requires acknowledge_setpoint_exogeneity=true. Optional routing_decision_id (an accepted decision) records the run's outcome against that decision. Optional known_boundary_positions: regime boundaries you know from an authorized source, as row offsets into this dataset (0..row_count, between rows; a boundary strictly inside is reported as crossed, one at an end is not). They are evidence only and are never inferred; omitting them reports the assessment as unavailable, which does not mean the data is homogeneous.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `algorithm` | null or string | no | `null` |
| `ci_test` | null or string | no | `null` |
| `alpha` | null or number | no | `null` |
| `max_samples` | integer or null | no | `null` |
| `seed` | integer or null | no | `null` |
| `enforce_setpoint_tiers` | boolean or null | no | `null` |
| `min_failure_events` | integer or null | no | `null` |
| `subsampling_strategy` | null or string | no | `null` |
| `min_detectable_effect` | null or number | no | `null` |
| `effective_sample_size` | boolean or null | no | `null` |
| `acknowledge_setpoint_exogeneity` | boolean | no | `false` |
| `routing_decision_id` | null or string | no | `null` |
| `known_boundary_positions` | array of integer or null | no | `null` |

### `get_discovery_report`

Return a discovery report (graph edges with endpoint marks, assumptions, limitations) and the full configuration used.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `report_id` | string | yes |  |

### `build_partial_scm`

Build a conservative PartialSCM from a registered dataset and discovery report.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `report_id` | string | yes |  |
| `dataset_version` | null or string | no | `null` |
| `assumed_exogenous_roots` | array of string or null | no | `null` |

### `identify_intervention`

Evaluate PAG-GAC identification for a treatment and outcome using registered artifacts.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `report_id` | string | yes |  |
| `model_id` | string | yes |  |
| `treatment` | string | yes |  |
| `outcome` | string | yes |  |

### `estimate_causal_effect`

Estimate a supported total causal contrast from registered artifacts, or return an abstention with its reason.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `report_id` | string | yes |  |
| `model_id` | string | yes |  |
| `identification_id` | string | yes |  |
| `target_value` | number | yes |  |
| `baseline_value` | null or number | no | `null` |
| `single_regime_confirmed` | boolean | no | `false` |
| `temporal_continuity_confirmed` | boolean | no | `false` |

### `fit_counterfactual`

Evaluate one observed row using a supported registered continuous contrast whose baseline equals the row's treatment. Obtain explicit confirmation of independent same-regime fitting rows, valid pre-treatment adjustment, and an additive disturbance that is invariant for the reference unit. Report MODEL_BASED_COUNTERFACTUAL as a row-level scenario, its model-conditional interval and limitations, or the specific abstention reason.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `estimate_id` | string | yes |  |
| `reference_row` | integer | yes |  |
| `assumptions_confirmed` | boolean | no | `false` |

### `get_counterfactual`

Retrieve a saved observed-row counterfactual with assumptions, provenance, diagnostics and its evidence class.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `counterfactual_id` | string | yes |  |

### `save_investigation`

Save a write-once investigation record linking dataset, report, model, identification and optional estimate.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `title` | string | yes |  |
| `dataset_id` | string | yes |  |
| `report_id` | string | yes |  |
| `model_id` | string | yes |  |
| `identification_id` | string | yes |  |
| `estimate_id` | null or string | no | `null` |
| `notes` | null or string | no | `null` |

### `get_investigation`

Retrieve a saved investigation record (read-only).

| Parameter | Type | Required | Default |
|---|---|---|---|
| `investigation_id` | string | yes |  |

### `list_investigations`

List saved investigations, newest first. Optionally search saved IDs, dataset labels, process context, variables, dates and notes with q.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `q` | null or string | no | `null` |

### `compare_investigations`

Descriptive side-by-side comparison of two saved investigations (config, graph edges, identification, estimates). Performs no statistical test.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `investigation_a` | string | yes |  |
| `investigation_b` | string | yes |  |

### `search_causal_memory`

Search the causal memory ledger (evidence from saved investigations) by treatment, outcome, variables or claim status. Optional dataset_id compares each finding's operating regime with that dataset. Advisory; deterministic ranking.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `treatment` | null or string | no | `null` |
| `outcome` | null or string | no | `null` |
| `variables` | array of string or null | no | `null` |
| `status` | null or string | no | `null` |
| `dataset_id` | null or string | no | `null` |
| `limit` | integer | no | `20` |

### `get_causal_claim`

One causal claim with its status history, supporting evidence, assumptions, contradictions and warnings.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `claim_id` | string | yes |  |
| `dataset_id` | null or string | no | `null` |

### `list_memory_contradictions`

Opposing effect directions recorded for the same treatment and outcome, each classified as genuine disagreement, regime difference, assumption difference or missing information.

_No parameters._

### `review_causal_claim`

Record a person's explicit decision that a claim is superseded or invalidated, with a reason. Appended to history; evidence is never deleted. Only call when the user asks.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `claim_id` | string | yes |  |
| `status` | string | yes |  |
| `reason` | string | yes |  |

### `set_dataset_specification`

Declare what a dataset's variables are: ids, units, types, physical bounds, roles (observed, outcome, candidate_treatment, controllable), the time axis (row clock), missing-value policy, background knowledge with its source, and user-confirmed assumptions. Saved as a new version keyed to the data's fingerprint. A declaration, not evidence: roles are never inferred from names. Rejected when it does not match the data.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `specification` | object | yes |  |

### `get_dataset_capabilities`

What Twinie can and cannot run for this dataset given its saved specification (discovery, identification, estimation, event alignment, recommendations), with reasons. SUPPORTED means runnable, not identifiable.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |

### `ingest_events`

Save operational events (maintenance, alarms, setpoint changes, shutdowns, ...) for a dataset, with their source. Normalised to UTC; unusable events, duplicates and out-of-order counts are reported, never dropped silently. Events are context: they never become causal edges.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `events` | array of object | yes |  |
| `source` | string | yes |  |
| `timezone` | null or string | no | `null` |

### `align_events`

Place a saved event set on a dataset's declared row clock: row, possible row range given clock and event precision, events outside the data, rows with several events. Alignment is not evidence that an event caused a change.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `event_set_id` | string | yes |  |

### `create_graph_snapshot`

Freeze a discovery report as an immutable graph snapshot with dataset fingerprint, specification version, configuration, algorithm versions, regime window, endpoint marks, background assumptions and per-edge provenance.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `report_id` | string | yes |  |
| `label` | null or string | no | `null` |
| `investigation_id` | null or string | no | `null` |

### `compute_snapshot_stability`

Re-run discovery on a snapshot's data with other subsampling seeds and save how often each edge recurs (slow: one discovery run per seed; needs the dataset loaded). Recurrence is a diagnostic, not a causal probability; comparisons then show which changed edges are unstable.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `snapshot_id` | string | yes |  |
| `seeds` | array of integer or null | no | `null` |

### `list_graph_snapshots`

Graph snapshots for a dataset and its windows, newest first.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |

### `compare_graph_snapshots`

Compare two graph snapshots: unchanged, added, removed, mark-changed and not-comparable edges, each flagged uncertain when an endpoint is unresolved and annotated with configuration differences that could explain it. A difference is not proof that a mechanism changed.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `baseline_id` | string | yes |  |
| `other_id` | string | yes |  |

### `recommend_intervention`

Screen up to 5 candidate settings for a controllable variable against bounds, direction and step limits, then rank them by evidence: IDENTIFIED (needs an identification_id whose effect is identified and a declared controllable variable; the goal must hold at the conservative end of the interval), SIMULATOR_ONLY (a labelled simulation experiment), else NOT_SUPPORTED. Executes nothing; a person must review and decide.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `treatment` | string | yes |  |
| `outcome` | string | yes |  |
| `candidates` | array of number | yes |  |
| `goal` | object | yes |  |
| `constraints` | null or object | no | `null` |
| `identification_id` | null or string | no | `null` |
| `baseline_value` | null or number | no | `null` |
| `single_regime_confirmed` | boolean | no | `false` |
| `temporal_continuity_confirmed` | boolean | no | `false` |

### `get_recommendation`

One saved recommendation with its candidates, evidence, limits and any recorded human decisions. Approval is deliberately not an MCP tool: a person decides in the web app or REST API.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `recommendation_id` | string | yes |  |
