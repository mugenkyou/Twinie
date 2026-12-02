# Investigation intelligence and observability

## Execution model (`execution_v1`)
Every investigation carries an execution record built by `twinie.application.execution`:
- **Run**: id, dataset id and content fingerprint, question, workflow version, configuration fingerprint plus its canonical JSON, start/finish times, duration, overall status, warnings, abstentions, failures.
- **Stage** (11, in `STAGE_ORDER`): status, measured start/finish/duration, dependencies, summary, configuration, input/output references, assumptions, warnings, error or skip reason.
- **Event**: ordered (`sequence` from 1), typed (`RUN_CREATED`, `STAGE_STARTED/COMPLETED/ABSTAINED/AWAITING_INPUT/FAILED/SKIPPED`, `ROUTING_DECISION_CREATED/ACCEPTED`, `ASSUMPTION_ACKNOWLEDGED`, `WARNING_RAISED`, `RUN_*`).
- **Statuses**: PENDING, QUEUED, RUNNING, COMPLETED, ABSTAINED, AWAITING_INPUT, FAILED, SKIPPED. AWAITING_INPUT is added to the usual set: the run is waiting for a person to accept a routing decision. It is neither an abstention nor a failure. SKIPPED means a dependency stopped the run, not that the stage failed.
- **Dependency graph** (`DEPENDENCIES`) mirrors `workflow.run_investigation` exactly; the UI draws it from the record.

Timestamps are taken when a stage actually begins and ends. The final record is embedded in the write-once investigation run (`execution` field); the live record is rewritten atomically to `data/executions/exec_<run_id>.json` after every event.

## Fingerprints
- Dataset: `compute_dataset_fingerprint` (all rows, columns, dtypes, index).
- Configuration: SHA-256 of canonical JSON (sorted keys, no whitespace, NaN rejected) of workflow version, dataset fingerprint, question, router, accepted routing decision and configuration, exogeneity acknowledgement, and options. The canonical text is stored with the hash.

## Live execution
`POST /api/executions/start` validates, starts the investigation in a background thread and returns `run_id`. `GET /api/executions/{id}` (full record), `/events?after=N`, and `/stream` (Server-Sent Events; `Last-Event-ID` resumes without duplicates). At most 2 runs execute at once (HTTP 429 beyond). The browser keeps the run id for the tab, so a refresh resumes the real record. `POST /api/investigate` (synchronous) and the MCP tools are unchanged.

**Limits**: execution is process-local. A run in progress when the API stops is reported as *interrupted* on reload. Cancellation is not offered because the engine calls cannot be interrupted safely. Identity of the person who acknowledged an assumption is "not available": this is a single-user prototype with no authentication.

## Routing inspector
Read-only view of the existing adaptive router's decision: ranked and rejected candidates with the router's own reasons, evidence applicability, comparison with the fixed baseline router, inputs, assumptions, memory used, and what happened after acceptance. It computes no new score.

## Operational metrics
`GET /api/metrics/operations`: counts by status, per-stage and whole-run duration (min/mean/max) from recorded executions. p50/p95 only when at least 20 runs were timed. Discovery served from the seeded cache is flagged and counted separately.
