---
marp: true
paginate: true
style: |
  section { font-size: 22px; }
  table { font-size: 15px; }
  section.dense, section.dense table { font-size: 14px; }
---

# Twinie

**Agentic causal investigation for industrial telemetry**

Turns factory telemetry into a causal graph, an effect estimate when supported, and a record of the evidence behind it.

Research prototype. Causal engine feature-frozen. All benchmarks are synthetic.

github.com/mugenkyou/Twinie

---

## The problem and the answer

- Correlation in telemetry does not say what happens if you **change** a setting
- Twinie answers: *"if I set X to a value, what happens to Y?"*
- It **abstains with a reason** when data or assumptions do not support an answer
- It keeps unresolved graph edges unresolved instead of guessing a direction
- It executes nothing on equipment; a person reviews and decides

---

## What it does

- **Investigate** a process question, e.g. coolant setpoint → temperature
- **Trace evidence:** data checks, causal graph, identification decision, estimate or abstention
- **What-if:** paired simulator runs, or a model-based counterfactual for one observed row
- **Revisit:** history search, Replay lab, causal memory
- **Access:** web dashboard, REST API, MCP server

---

## Repository at a glance

| Item | Value |
|---|---|
| Commits | 70 (2026-12-02 to 2026-12-06) |
| Lines in `src/`, `apps/api`, `apps/web/src` (`.py`, `.ts`, `.tsx`, incl. web tests) | 22,203 |
| Engine | Python 3.11+ (3.13 in README and Render), causal-learn, numpy, pandas, pydantic |
| API | FastAPI + uvicorn |
| Web | React 19, TypeScript 5.9, Vite 7, Vitest 3, Playwright |
| MCP | `mcp` >=1.30,<2 (FastMCP, stdio); Node 18+ launcher |
| Versions | npm `twinie-mcp` **0.1.1**; Python `twinie` and `twinie-mcp` **0.1.0** |
| License | All rights reserved |

---

## Architecture: one service, two transports

```
MCP client ── twinie-mcp ──┐
                           ├── TwinieService ── engine: simulator, discovery, SCM,
web app ───── FastAPI ─────┘        │           identification, estimation
                                    └── investigation store, routing decisions,
                                        causal memory, execution records
```

- API and MCP hold no causal logic of their own; tests assert identical results
- They are **separate processes** with separate in-memory datasets and runs
- A shared `TWINIE_DATA_DIR` shares saved records, not an active dataset id
- `twinie.evaluation` is never imported by the service or the MCP server

---

## Directory map

| Path | Contents |
|---|---|
| `src/twinie/engine` | discovery, causal_model, identification, estimation, diagnostics, monitoring, simulator, telemetry |
| `src/twinie/application` | `service.py`, `workflow.py`, `session.py`, execution records, investigation store |
| `src/twinie/context` | dataset spec, events, snapshots, recommendations, engineer graphs |
| `src/twinie/intelligence` | adaptive router and fixed baseline router |
| `src/twinie/memory` | causal memory ledger |
| `src/twinie/evaluation` | benchmarks, oracle, replay lab |
| `src/twinie/integrations/mcp` | MCP server |
| `apps/api`, `apps/web` | REST API, dashboard |
| `packages/mcp`, `packages/twinie-mcp` | npm launcher, Python launcher |
| `config`, `scripts`, `tests`, `results`, `docs`, `data` | scenarios, runners, tests, JSON results, docs, local records |

---

## Engine modules

| Module | Job |
|---|---|
| `monitoring/data_quality.py` | Quality checks without modifying data |
| `monitoring/regime_monitor.py` | Regime-shift comparison of two windows |
| `discovery/` | FCI / PC, KCI / Fisher-Z / power-guarded Fisher-Z, stability, boundary evidence |
| `causal_model/` | PartialSCM, graph consistency check, counterfactual fits |
| `identification/identifier.py` | PAG generalized adjustment criterion |
| `estimation/` | g-computation, block bootstrap, support gates |
| `diagnostics/conditional_slope.py` | Did the treatment-outcome slope change between windows? |
| `simulator/` | Factory simulator, ground truth, paired interventions |

---

## Method

1. Check data quality and operating regime
2. Recommend a discovery configuration; a person accepts it
3. Discover a **PAG**: default FCI with kernel CI test (KCI); circle endpoints retained
4. Build a conservative **PartialSCM** (must match the discovery report)
5. Identify with the **generalized adjustment criterion** on the PAG
6. Estimate with **g-computation + block bootstrap**, only if identified
7. Gates: single-regime confirmation, treatment support, numerical checks, implied-null

---

## Observed-row counterfactuals

- Candidates: **linear, hinge, quadratic** response; chosen on held-out data (80/20)
- The reference row is excluded from fitting and selection
- A nonlinear form needs a 10% RMSE gain over linear; the chosen form needs 10% over intercept-only
- Assumes same-regime independent rows, valid pre-treatment adjustment, additive invariant disturbance
- Interval is conditional on the chosen form: no selection or misspecification uncertainty

---

## Unified investigation: execution record

- 11 stages with measured start, finish, duration, dependencies, assumptions, warnings
- Demo run order: dataset → quality → regime → routing → discovery → model → identification → estimation → diagnostics → memory → persistence
- Statuses: PENDING, QUEUED, RUNNING, COMPLETED, ABSTAINED, AWAITING_INPUT, FAILED, SKIPPED
- Run status: `completed`, `abstained`, `needs_acceptance`, `failed`
- Fingerprints: dataset content and SHA-256 of canonical configuration JSON
- At most 2 live runs (HTTP 429 beyond); no cancellation; process-local

---

## Evidence classes

| Class | Meaning |
|---|---|
| `OBSERVATIONALLY_IDENTIFIED` | Supported population contrast with formal identification and uncertainty |
| `MODEL_BASED_COUNTERFACTUAL` | Prediction for one row under the fitted model and stated assumptions |
| `SIMULATOR_ONLY` | Paired simulation or known synthetic lineage |
| `UNSUPPORTED_EFFECT` | Conditions for an effect claim were not met |

---

## Adaptive router

- Shown as **NeuroRoute** in the UI and copilot; `routing.py` adapts NeuroRoute's routing pattern
- Deterministic ordered rules (not a probability)
- Gates on data quality, regime fit, minimum rows and failure events
- Lists every candidate with eligibility and rejection reasons
- States whether support is sufficient and which assumptions only the user can confirm
- Also records what the fixed baseline router would have chosen
- Never runs analysis, overrides abstention, or enables setpoint exogeneity

---

## Dataset context

| Piece | Behaviour |
|---|---|
| Specification | Units, types, bounds, roles, row clock, missing policy, background knowledge; versioned by data fingerprint |
| Events | 10 kinds, UTC-normalised, ambiguous DST rejected; context only, never graph edges |
| Snapshots | Immutable PAG + config + lineage; compare: unchanged / added / removed / mark_changed / not_comparable |
| Stability | Re-run with 2 to 10 seeds; recurrence is a diagnostic, not a probability |
| Recommendations | Screened on bounds, direction, step; goal must hold at the conservative interval end |
| Approval | REST and web only, **deliberately not an MCP tool**; nothing is executed |

---

## Generic (non-factory) telemetry

- Opt-in `generic=true`; at least 3 numeric columns
- Exogeneity comes only from specification items with `confirmed_by`, never from names
- Works: discovery, model, identification, estimation, snapshots, stability, events, recommendations
- Not available: quality monitoring, regime monitoring, routing, one-call investigation
- Synthetic check: known effect 6.0 was identified and estimated inside its interval

---

## Causal memory, history, replay

- **Memory:** write-once evidence ledger; claim statuses and contradictions; advisory only
- Contradictions classed as disagreement, regime difference, assumption difference or missing information
- **History:** search saved investigations; SHA-256 digest re-checked on load
- **Replay lab:** `exact` (re-verify), `reexecute` (recompute, estimate within 1e-9), `compare`
- Ground truth only for simulator-descended data

---

## Factory simulator

- Observables: `machine_load_setpoint`, `machine_load`, `coolant_setpoint`, `coolant_flow`, `temperature`, `vibration`, `pressure`, `failure`; hidden `internal_stress`
- 10,000 rows, seed 42, regime shift at row 5,000
- Coolant coefficient **0.85 → 0.45**
- Setpoints: load mean 0.60 (SD 0.20), coolant 10 to 35
- Temperature: ambient 45.0, load coefficient 65.0; failure: logistic in stress (-2.8, 1.6, ref 4.8)
- Scenario B: noisier sensors, coefficients 1.10 → 0.60, load coefficient 40.0

---

## Web dashboard (uncommitted work-in-progress tree)

Pages wired in `apps/web/src/App.tsx`:

`welcome` · `configure` · `overview` · `execution` · `copilot` · `hypotheses` · `drift` · `settings` · `investigate` · `experiments` · `telemetry` · `context` · `discovery` · `graph` · `intervention` · `results` · `history` · `memory`

- `Welcome.tsx` / `Overview.tsx` are deleted and `Flow.tsx` / `Workspace.tsx` are new, not committed
- README and `demo.md` walkthrough text may not match the current screens
- Copilot: server-side Gemini (default `gemini-2.5-flash`), key from `GEMINI_API_KEY`

---

## Screenshot: causal graph

![w:900](docs/screenshots/04_causal_graph.png)

---

# MCP server

41 tools · 4 resources · 3 prompts · stdio

---

## MCP: install

```sh
npx -y twinie-mcp --setup     # pre-warm the Python runtime
npx -y twinie-mcp             # run the stdio server
claude mcp add twinie -- npx -y twinie-mcp
codex mcp add twinie -- npx -y twinie-mcp
```

```json
{ "mcpServers": { "twinie": { "command": "npx", "args": ["-y", "twinie-mcp"] } } }
```

From source: `pip install . ./packages/twinie-mcp`, then `twinie-mcp` or `python -m twinie_mcp`
Windows hosts that cannot spawn `.cmd`: `cmd /c npx -y twinie-mcp`

---

## MCP: layers

```
AI client (Claude Code, Codex, any stdio host)
  │ JSON-RPC on stdin/stdout; diagnostics on stderr
Node launcher  (bin/twinie-mcp.js, src/launcher.js)
  │ finds Python 3.11+ or uv, builds cached venv, installs bundled wheels
twinie_mcp  →  twinie.integrations.mcp.server.main
  │
TwinieServer (FastMCP, alias TwinieServer)  →  TwinieService  →  engine
```

- causal-learn prints are rerouted per thread to stderr so they cannot corrupt the protocol
- Service errors become MCP `ToolError`

---

## MCP: launcher runtime

| Platform | Runtime directory |
|---|---|
| Windows | `%LOCALAPPDATA%\twinie-mcp\runtime` |
| macOS | `~/Library/Caches/twinie-mcp/runtime` |
| Linux | `${XDG_CACHE_HOME:-~/.cache}/twinie-mcp/runtime` |

- `.twinie-mcp-stamp.json`: package version + wheel SHA-256; `.twinie-mcp-install.lock` serialises installs
- Env: `TWINIE_DATA_DIR` (default `~/.twinie/data`), `TWINIE_PYTHON`, `TWINIE_RUNTIME_DIR`, `TWINIE_MCP_HOME`
- Flags: `--setup`, `--version`, `--help`
- First launch needs internet and takes 15 to 60 s

---

## MCP tools: Data and monitoring (1/2)

### `load_telemetry`
**Params:** `source, path?, sample_count?, seed?, time_column?, timezone?, generic?`

Load observable telemetry from a local CSV file or the built-in simulator. Returns a dataset_id.

### `list_datasets`
**Params:** `none`

List telemetry datasets registered in this session with their metadata and lineage.

### `describe_dataset`
**Params:** `dataset_id`

Dataset metadata plus per-column summary statistics (no raw rows).

---

## MCP tools: Data and monitoring (2/2)

### `create_window`
**Params:** `dataset_id, start, end, label?`

Register rows [start, end) of a dataset as a new child dataset (an observation window). The label becomes the regime label used by discovery.

### `assess_data_quality`
**Params:** `dataset_id, min_observations?, constant_window?, stale_repeat_threshold?, max_example_indices?`

Assess the quality of a registered telemetry dataset without modifying it.

### `assess_regime_shift`
**Params:** `dataset_id, reference_start, reference_end, current_start, current_end, columns?, min_observations?, mean_shift_threshold?, std_change_threshold?, ks_stat_threshold?, correlation_change_threshold?`

Compare two explicit, non-overlapping telemetry windows for statistical regime shifts.

---

## MCP tools: Dataset specification and events (1/2)

### `set_dataset_specification`
**Params:** `dataset_id, specification`

Declare what a dataset's variables are: ids, units, types, physical bounds, roles (observed, outcome, candidate_treatment, controllable), the time axis (row clock), missing-value policy, background knowledge with its source, and user-confirmed assumptions. Saved as a new version keyed to the data's fingerprint. A declaration, not evidence: roles are never inferred from names. Rejected when it does not match the data.

### `get_dataset_capabilities`
**Params:** `dataset_id`

What Twinie can and cannot run for this dataset given its saved specification (discovery, identification, estimation, event alignment, recommendations), with reasons. SUPPORTED means runnable, not identifiable.

---

## MCP tools: Dataset specification and events (2/2)

### `ingest_events`
**Params:** `dataset_id, events, source, timezone?`

Save operational events (maintenance, alarms, setpoint changes, shutdowns, ...) for a dataset, with their source. Normalised to UTC; unusable events, duplicates and out-of-order counts are reported, never dropped silently. Events are context: they never become causal edges.

### `align_events`
**Params:** `dataset_id, event_set_id`

Place a saved event set on a dataset's declared row clock: row, possible row range given clock and event precision, events outside the data, rows with several events. Alignment is not evidence that an event caused a change.

---

## MCP tools: Routing (1/2)

### `recommend_discovery_config`
**Params:** `dataset_id, setpoints_exogenous_confirmed?, treatment?, outcome?`

Adaptive, deterministic recommendation of a supported discovery configuration from this dataset's quality, regime checks, rows, columns, confirmed assumptions, applicable evaluation evidence and earlier routing outcomes. Returns every candidate with its eligibility and reasons, the assumptions to confirm, limitations, whether the recommendation is sufficiently supported, and advisory causal-memory context. Stored as a routing decision; it runs nothing. Status is recommended, needs_input or abstained.

### `get_routing_decision`
**Params:** `decision_id`

One stored routing decision with its acceptances and recorded discovery outcomes.

### `list_routing_decisions`
**Params:** `dataset_id?, limit?`

Routing decision history, newest first, optionally for one dataset.

---

## MCP tools: Routing (2/2)

### `accept_routing_decision`
**Params:** `decision_id, acknowledge_setpoint_exogeneity?`

Record that the user explicitly accepted a recommended configuration. Only call when the user asks. A setpoint-tier recommendation also needs acknowledge_setpoint_exogeneity=true, and discovery still needs its own acknowledgement.

---

## MCP tools: Discovery and snapshots (1/3)

### `discover_causal_graph`
**Params:** `dataset_id, algorithm?, ci_test?, alpha?, max_samples?, seed?, enforce_setpoint_tiers?, min_failure_events?, subsampling_strategy?, min_detectable_effect?, effective_sample_size?, acknowledge_setpoint_exogeneity?, routing_decision_id?, known_boundary_positions?`

Discover a PAG/CPDAG from a registered dataset. Defaults: FCI/KCI, 400 rows, no setpoint tiers. enforce_setpoint_tiers requires acknowledge_setpoint_exogeneity=true. Optional routing_decision_id (an accepted decision) records the run's outcome against that decision. Optional known_boundary_positions: regime boundaries you know from an authorized source, as row offsets into this dataset (0..row_count, between rows; a boundary strictly inside is reported as crossed, one at an end is not). They are evidence only and are never inferred; omitting them reports the assessment as unavailable, which does not mean the data is homogeneous.

---

## MCP tools: Discovery and snapshots (2/3)

### `get_discovery_report`
**Params:** `report_id`

Return a discovery report (graph edges with endpoint marks, assumptions, limitations) and the full configuration used.

### `create_graph_snapshot`
**Params:** `dataset_id, report_id, label?, investigation_id?`

Freeze a discovery report as an immutable graph snapshot with dataset fingerprint, specification version, configuration, algorithm versions, regime window, endpoint marks, background assumptions and per-edge provenance.

### `compute_snapshot_stability`
**Params:** `snapshot_id, seeds?`

Re-run discovery on a snapshot's data with other subsampling seeds and save how often each edge recurs (slow: one discovery run per seed; needs the dataset loaded). Recurrence is a diagnostic, not a causal probability; comparisons then show which changed edges are unstable.

---

## MCP tools: Discovery and snapshots (3/3)

### `list_graph_snapshots`
**Params:** `dataset_id`

Graph snapshots for a dataset and its windows, newest first.

### `compare_graph_snapshots`
**Params:** `baseline_id, other_id`

Compare two graph snapshots: unchanged, added, removed, mark-changed and not-comparable edges, each flagged uncertain when an endpoint is unresolved and annotated with configuration differences that could explain it. A difference is not proof that a mechanism changed.

---

## MCP tools: Investigation runs (1/3)

### `run_investigation`
**Params:** `dataset_id, treatment, outcome, routing_decision_id?, setpoints_exogenous_confirmed?, target_value?, baseline_value?, single_regime_confirmed?, temporal_continuity_confirmed?, diagnostic_controls?, diagnostic_windows?, title?`

Run the whole pipeline for one causal question in one call: data quality, regime fit, routing, discovery, PAG/partial SCM, identification, estimation only when identified, the conditional-slope diagnostic across operating windows, and advisory causal memory. Persisted with provenance. Without an ACCEPTED routing_decision_id it stops after routing with status needs_acceptance; accept only when the user asks. single_regime_confirmed and temporal_continuity_confirmed are the user's confirmations and are never set on their behalf. Status is completed, abstained, needs_acceptance or failed; every stage reports its own status and reason.

---

## MCP tools: Investigation runs (2/3)

### `start_investigation`
**Params:** `dataset_id, treatment, outcome, routing_decision_id?, setpoints_exogenous_confirmed?, target_value?, baseline_value?, single_regime_confirmed?, temporal_continuity_confirmed?, diagnostic_controls?, diagnostic_windows?, title?`

Start the same unified investigation in the background. Returns a run_id immediately; poll get_execution for actual stage progress and use get_investigation_run for the completed result. Routing acceptance and user confirmations follow the same rules as run_investigation. Runs are process-local and cannot be cancelled.

### `get_execution`
**Params:** `run_id`

Read a live or finished investigation execution by run_id, including stage statuses, measured durations and ordered events. A completed result is available through get_investigation_run with the same run_id.

---

## MCP tools: Investigation runs (3/3)

### `get_investigation_run`
**Params:** `run_id`

One stored unified investigation result, with its integrity check.

### `list_investigation_runs`
**Params:** `dataset_id?, limit?`

Unified investigation history, newest first, optionally for one dataset.

---

## MCP tools: Model, identification, estimation (1/2)

### `build_partial_scm`
**Params:** `dataset_id, report_id, dataset_version?, assumed_exogenous_roots?`

Build a conservative PartialSCM from a registered dataset and discovery report.

### `identify_intervention`
**Params:** `dataset_id, report_id, model_id, treatment, outcome`

Evaluate PAG-GAC identification for a treatment and outcome using registered artifacts.

### `estimate_causal_effect`
**Params:** `dataset_id, report_id, model_id, identification_id, target_value, baseline_value?, single_regime_confirmed?, temporal_continuity_confirmed?`

Estimate a supported total causal contrast from registered artifacts, or return an abstention with its reason.

---

## MCP tools: Model, identification, estimation (2/2)

### `fit_counterfactual`
**Params:** `estimate_id, reference_row, assumptions_confirmed?`

Evaluate one observed row using a supported registered continuous contrast whose baseline equals the row's treatment. Obtain explicit confirmation of independent same-regime fitting rows, valid pre-treatment adjustment, and an additive disturbance that is invariant for the reference unit. Report MODEL_BASED_COUNTERFACTUAL as a row-level scenario, its model-conditional interval and limitations, or the specific abstention reason.

### `get_counterfactual`
**Params:** `counterfactual_id`

Retrieve a saved observed-row counterfactual with assumptions, provenance, diagnostics and its evidence class.

---

## MCP tools: Interventions (1/2)

### `simulate_intervention`
**Params:** `dataset_id, control_variable, intervention_value, sample_count?, seed?`

Simulator-only what-if: compare a baseline run with one control (machine_load_setpoint or coolant_setpoint) set to a value, same seed and common random numbers. Needs a dataset loaded from the simulator. Returns measured synthetic outcomes with deltas; it is NOT an observational causal estimate, a real-world prediction or an equipment command.

---

## MCP tools: Interventions (2/2)

### `recommend_intervention`
**Params:** `dataset_id, treatment, outcome, candidates, goal, constraints?, identification_id?, baseline_value?, single_regime_confirmed?, temporal_continuity_confirmed?`

Screen up to 5 candidate settings for a controllable variable against bounds, direction and step limits, then rank them by evidence: IDENTIFIED (needs an identification_id whose effect is identified and a declared controllable variable; the goal must hold at the conservative end of the interval), SIMULATOR_ONLY (a labelled simulation experiment), else NOT_SUPPORTED. Executes nothing; a person must review and decide.

### `get_recommendation`
**Params:** `recommendation_id`

One saved recommendation with its candidates, evidence, limits and any recorded human decisions. Approval is deliberately not an MCP tool: a person decides in the web app or REST API.

---

## MCP tools: Records and memory (1/3)

### `save_investigation`
**Params:** `title, dataset_id, report_id, model_id, identification_id, estimate_id?, notes?`

Save a write-once investigation record linking dataset, report, model, identification and optional estimate.

### `get_investigation`
**Params:** `investigation_id`

Retrieve a saved investigation record (read-only).

### `list_investigations`
**Params:** `q?`

List saved investigations, newest first. Optionally search saved IDs, dataset labels, process context, variables, dates and notes with q.

---

## MCP tools: Records and memory (2/3)

### `compare_investigations`
**Params:** `investigation_a, investigation_b`

Descriptive side-by-side comparison of two saved investigations (config, graph edges, identification, estimates). Performs no statistical test.

### `search_causal_memory`
**Params:** `treatment?, outcome?, variables?, status?, dataset_id?, limit?`

Search the causal memory ledger (evidence from saved investigations) by treatment, outcome, variables or claim status. Optional dataset_id compares each finding's operating regime with that dataset. Advisory; deterministic ranking.

### `get_causal_claim`
**Params:** `claim_id, dataset_id?`

One causal claim with its status history, supporting evidence, assumptions, contradictions and warnings.

---

## MCP tools: Records and memory (3/3)

### `list_memory_contradictions`
**Params:** `none`

Opposing effect directions recorded for the same treatment and outcome, each classified as genuine disagreement, regime difference, assumption difference or missing information.

### `review_causal_claim`
**Params:** `claim_id, status, reason`

Record a person's explicit decision that a claim is superseded or invalidated, with a reason. Appended to history; evidence is never deleted. Only call when the user asks.

---

## MCP: resources and prompts

**Resources (read-only JSON)**
- `twinie://datasets/{dataset_id}/reports/{report_id}/models/{model_id}/graph`
- `twinie://...` deprecated alias of the above
- `twinie://investigations`
- `twinie://investigations/{investigation_id}`

**Prompts**
- `investigate_industrial_failure(dataset_id, report_id, model_id)`
- `investigate_causal_effect(dataset_id, treatment, outcome)`
- `review_investigation_comparison(investigation_a, investigation_b)`

---

## MCP: safety rules sent in prompts (1/3)

- Correlation is not causal evidence. Clearly separate associations and observational summaries from identified intervention effects.
- Never enable setpoint tiers (enforce_setpoint_tiers) unless the user has explicitly confirmed that setpoints have no observed or latent causes in their plant; then pass acknowledge_setpoint_exogeneity=true and state the assumption in your answer.
- Treat `CIRCLE` endpoints and other PAG uncertainty as unresolved; never convert an ambiguous edge into a definite direction or add edges.
- Request `estimate_causal_effect` only after an `IDENTIFIED` result. Do not interpret `UNSUPPORTED` as proof of non-identifiability, and do not read any abstention as "no effect".
- Respect all estimator support checks and abstentions; never convert an abstention into a numeric estimate. Report every abstention with the engine's own reason.

---

## MCP: safety rules sent in prompts (2/3)

- Report estimates with their confidence interval and every `known_caveats` entry. The interval measures sampling uncertainty only, not whether the causal assumptions hold.
- Never claim that a real-world intervention was executed. Twinie estimates are observational predictions under stated assumptions; an estimated contrast is not an equipment command or action.
- Label built-in simulator data as synthetic, not real industrial validation. Do not infer the data source when provenance is unknown.
- Never invent sensor readings, regime windows, graph edges, or effect estimates, and do not expose raw telemetry values.
- Do not recommend changing real industrial equipment based solely on this analysis.

---

## MCP: safety rules sent in prompts (3/3)

- `memory_context` and causal-memory tools are advisory history. Never use them to override the current analysis, and report their regime warnings and contradictions instead of picking the newest finding.
- `recommend_discovery_config` is a recommendation, not an action. Show the user its status, `sufficiently_supported`, rejected candidates and `assumptions_to_confirm`; never accept it or confirm an assumption on the user's behalf. Its ranking is ordered rules, not a probability.
- `run_investigation` reports a status per stage. Report abstained, skipped and failed stages with their reasons; a `completed` run still carries assumptions, limitations and caveats. A conditional-slope difference is an association that changed, not proof that a mechanism changed.

---

## MCP: guided workflow

1. `load_telemetry` → `assess_data_quality` → `assess_regime_shift` → `create_window`
2. `run_investigation` → stops at `needs_acceptance`
3. Show the routing decision to the user
4. `accept_routing_decision` only after the user says so
5. Rerun with the accepted id and user-confirmed assumptions
6. Read estimate or abstention; optionally `fit_counterfactual`
7. `list_investigations` / `compare_investigations` / `search_causal_memory`

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## MCP: real client run (`scripts/mcp_demo.py`)

| Step | Result |
|---|---|
| Dataset | 10,000 rows, 8 columns |
| Quality / regime | PASS / CHANGE_DETECTED |
| Route | FCI, power-guarded Fisher-Z (δ 0.05), setpoint tiers, 5,000 rows |
| Graph | 18 edges: 7 definite, 11 unresolved |
| Estimate `coolant_setpoint` → `temperature` | **-8.504** (95% CI -8.537 to -8.477) |
| Simulate `coolant_setpoint` = 38.0 | -10.78 mean temperature (different quantity: simulation) |
| Without stationarity confirmation | abstained |
| Records | 11 assumptions, 12 limitations, integrity ok |

Transcript is from an older build: it lists 29 tools; current code registers 41.

---

## REST API overview

70 routes under `/api`; interactive docs at `/docs`.

| Area | Routes |
|---|---|
| `health` | 1 |
| `datasets` | 26 |
| `events` | 1 |
| `snapshots` | 3 |
| `recommendations` | 2 |
| `routing` | 4 |
| `investigate` | 3 |
| `executions` | 5 |
| `experiments` | 3 |
| `metrics` | 1 |
| `discovery` | 1 |
| `reports` | 2 |
| `models` | 1 |
| `identifications` | 1 |
| `estimates` | 1 |
| `counterfactuals` | 2 |
| `investigations` | 4 |
| `memory` | 5 |
| `engineer-graphs` | 1 |
| `conditional-predictions` | 1 |
| `copilot` | 2 |

REST-only (no MCP tool): engineer graphs, conditional predictions, copilot, replay experiments, operations metrics, recommendation decisions.

---

## REST routes (1/4)

```
GET /api/health
GET /api/datasets
GET /api/datasets/{dataset_id}
GET /api/datasets/{dataset_id}/summary
POST /api/datasets/simulator
POST /api/datasets/upload
POST /api/datasets/{dataset_id}/windows
POST /api/datasets/{dataset_id}/simulations
POST /api/datasets/{dataset_id}/specification
GET /api/datasets/{dataset_id}/specification
GET /api/datasets/{dataset_id}/capabilities
POST /api/datasets/{dataset_id}/events
POST /api/datasets/{dataset_id}/events/upload
GET /api/datasets/{dataset_id}/events
POST /api/datasets/{dataset_id}/events/{event_set_id}/align
POST /api/datasets/{dataset_id}/snapshots
GET /api/datasets/{dataset_id}/snapshots
POST /api/datasets/{dataset_id}/recommendations
```

---

## REST routes (2/4)

```
GET /api/datasets/{dataset_id}/preview
POST /api/datasets/{dataset_id}/quality
GET /api/datasets/{dataset_id}/quality
POST /api/datasets/{dataset_id}/regime
GET /api/datasets/{dataset_id}/regime
POST /api/datasets/{dataset_id}/engineer-graphs
GET /api/datasets/{dataset_id}/engineer-graphs
POST /api/datasets/{dataset_id}/engineer-graphs/{graph_id}/conditional-predictions
GET /api/datasets/{dataset_id}/conditional-predictions
GET /api/events/{event_set_id}
GET /api/snapshots/{snapshot_id}
POST /api/snapshots/{snapshot_id}/stability
POST /api/snapshots/compare
GET /api/recommendations/{recommendation_id}
POST /api/recommendations/{recommendation_id}/decision
POST /api/routing/discovery
GET /api/routing/decisions
GET /api/routing/decisions/{decision_id}
```

---

## REST routes (3/4)

```
POST /api/routing/decisions/{decision_id}/accept
POST /api/investigate
GET /api/investigate/runs
GET /api/investigate/runs/{run_id}
POST /api/executions/start
GET /api/executions
GET /api/executions/{run_id}
GET /api/executions/{run_id}/events
GET /api/executions/{run_id}/stream
POST /api/experiments
GET /api/experiments
GET /api/experiments/{experiment_id}
GET /api/metrics/operations
POST /api/discovery
GET /api/reports
GET /api/reports/{report_id}
POST /api/models
POST /api/identifications
```

---

## REST routes (4/4)

```
POST /api/estimates
POST /api/counterfactuals
GET /api/counterfactuals/{counterfactual_id}
POST /api/investigations
GET /api/investigations
POST /api/investigations/compare
GET /api/investigations/{investigation_id}
GET /api/memory/claims
GET /api/memory/claims/{claim_id}
POST /api/memory/claims/{claim_id}/reviews
GET /api/memory/evidence
GET /api/memory/contradictions
GET /api/engineer-graphs/{graph_id}
GET /api/conditional-predictions/{prediction_id}
GET /api/copilot/status
POST /api/copilot/chat
```

---

## Run locally

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt -e ".[dev,api]"
.\.venv\Scripts\python.exe -m uvicorn twinie_api.main:app --app-dir apps/api --port 8000
cd apps/web; npm ci; npm run dev      # second terminal
```

Dashboard `http://127.0.0.1:5173` · API `http://127.0.0.1:8000/docs`

---

## Deployment and security boundary

- Web on **Vercel** (`VITE_API_BASE_URL`); API on **Render**, one worker, 1 GB disk
- `TWINIE_CORS_ORIGINS`, `TWINIE_CORS_ORIGIN_REGEX`, `TWINIE_MAX_UPLOAD_MB` (25)
- MCP is local stdio only, not hosted
- **No authentication or per-user isolation.** Intended for trusted local use; do not expose with real telemetry
- Digests detect accidental changes; they are not authentication

---

# Benchmarks

All synthetic, scored against the simulator's known truth. Source: `docs/experiments/`, `results/`

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## How to read the benchmarks

- Observational estimate ≠ simulator intervention ≠ ground truth
- All 56 ordered variable pairs per window; 200 bootstrap replicates
- `kci400`: FCI/KCI, 400 rows (engine default) · `_tiers`: setpoint-tier knowledge
- `fzp_d05/10/20`: power-guarded Fisher-Z · `fz_all`: plain · `rcit_all`: experimental
- **skel. P/R**: adjacency precision/recall · **false definite**: wrong ancestral claims
- **false abstention**: abstained although truly identifiable

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Headline results

| Measure | Result |
|---|---|
| Default FCI/KCI 400 rows: skeleton precision / recall | 0.93-0.94 / 0.41 |
| Point-estimate median relative error (default scenario) | 0.3-0.6% |
| 95% interval actual coverage, pooled | **64-68%** |
| Same, Scenario B independent seeds | **13/42 (31%)** |
| Default end-to-end route | **0 of 8** effects estimated |
| Identifications with invalid adjustment set (default routes) | **26-31%** |
| Null-pair false claims with implied-null gate | 0/252 |
| Router vs fixed baseline | 17/17 vs 10/17 |

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Discovery reliability: seeds 42-44

| variant | windows | skel. P | skel. R | fully oriented | false definite | false-ident. (non-null) | causal est. / identifiable | CI covers oracle | median \|rel err\| | false abstentions |
|---|---|---|---|---|---|---|---|---|---|---|
| fz_all_tiers | 6 | 0.98 | 0.65 | 0.65 | 0 | 26 (0) | 35/72 | 28/35 | 0.0039 | 37 |
| fzp_d05_tiers | 6 | 0.50 | 1.00 | 0.22 | 0 | 0 (0) | 42/72 | 35/42 | 0.0037 | 30 |
| fzp_d10 | 6 | 0.69 | 1.00 | 0.09 | 0 | 2 (1) | 0/0 | 0/0 | n/a | 0 |
| fzp_d10_tiers | 6 | 0.69 | 1.00 | 0.57 | 3 | 0 (0) | 42/72 | 35/42 | 0.0037 | 30 |
| fzp_d20_tiers | 6 | 0.87 | 1.00 | 0.56 | 1 | 5 (0) | 37/72 | 30/37 | 0.0032 | 35 |
| kci400 | 6 | 0.94 | 0.41 | 0.00 | 0 | 79 (0) | 0/0 | 0/0 | n/a | 0 |
| kci400_tiers | 6 | 0.94 | 0.41 | 0.33 | 0 | 79 (0) | 18/72 | 15/18 | 0.0033 | 54 |
| rcit_all_tiers | 6 | 0.97 | 0.57 | 0.48 | 0 | 63 (4) | 23/72 | 19/23 | 0.0037 | 49 |

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Discovery reliability: held-out seeds 45-49

| variant | windows | skel. P | skel. R | fully oriented | false definite | false-ident. (non-null) | causal est. / identifiable | CI covers oracle | median \|rel err\| | false abstentions |
|---|---|---|---|---|---|---|---|---|---|---|
| fz_all_tiers | 10 | 0.90 | 0.61 | 0.57 | 0 | 63 (5) | 53/120 | 40/53 | 0.0034 | 67 |
| fzp_d05_tiers | 10 | 0.50 | 1.00 | 0.22 | 0 | 0 (0) | 70/120 | 48/70 | 0.0034 | 50 |
| fzp_d10 | 10 | 0.68 | 1.00 | 0.12 | 1 | 10 (5) | 0/0 | 0/0 | n/a | 0 |
| fzp_d10_tiers | 10 | 0.68 | 1.00 | 0.49 | 7 | 2 (1) | 70/120 | 48/70 | 0.0034 | 50 |
| fzp_d20_tiers | 10 | 0.84 | 1.00 | 0.54 | 2 | 15 (8) | 59/120 | 40/59 | 0.0032 | 61 |
| kci400 | 10 | 0.93 | 0.41 | 0.01 | 2 | 126 (2) | 0/0 | 0/0 | n/a | 0 |
| kci400_tiers | 10 | 0.93 | 0.41 | 0.32 | 3 | 122 (5) | 30/120 | 22/30 | 0.0027 | 90 |
| rcit_all_tiers | 10 | 0.94 | 0.56 | 0.51 | 0 | 79 (4) | 47/120 | 33/47 | 0.0031 | 73 |

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Discovery reliability: seeds 200-204

| variant | windows | skel. P | skel. R | fully oriented | false definite | false-ident. (non-null) | causal est. / identifiable | CI covers oracle | median \|rel err\| | false abstentions |
|---|---|---|---|---|---|---|---|---|---|---|
| fz_all_tiers | 10 | 0.94 | 0.61 | 0.59 | 1 | 55 (2) | 55/120 | 29/55 | 0.0056 | 65 |
| fzp_d05_tiers | 10 | 0.49 | 1.00 | 0.22 | 1 | 0 (0) | 70/120 | 38/70 | 0.0054 | 50 |
| fzp_d10 | 10 | 0.68 | 1.00 | 0.07 | 2 | 11 (3) | 2/0 | 2/2 | 0.0005 | 0 |
| fzp_d10_tiers | 10 | 0.68 | 1.00 | 0.49 | 5 | 4 (0) | 68/120 | 36/68 | 0.0056 | 52 |
| fzp_d20_tiers | 10 | 0.86 | 1.00 | 0.57 | 0 | 10 (1) | 64/120 | 33/64 | 0.0050 | 56 |
| kci400 | 10 | 0.93 | 0.41 | 0.00 | 0 | 124 (0) | 0/0 | 0/0 | n/a | 0 |
| kci400_tiers | 10 | 0.93 | 0.41 | 0.36 | 0 | 119 (0) | 33/120 | 18/33 | 0.0037 | 87 |
| rcit_all_tiers | 10 | 0.91 | 0.58 | 0.51 | 0 | 78 (2) | 48/120 | 28/48 | 0.0044 | 72 |

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Scenario B (noisier sensors): seeds 42-44

| variant | windows | skel. P | skel. R | fully oriented | false definite | false-ident. (non-null) | causal est. / identifiable | CI covers oracle | median \|rel err\| | false abstentions |
|---|---|---|---|---|---|---|---|---|---|---|
| fz_all_tiers | 6 | 1.00 | 0.89 | 0.81 | 0 | 14 (0) | 42/72 | 18/42 | 0.0161 | 30 |
| fzp_d05_tiers | 6 | 0.61 | 1.00 | 0.50 | 2 | 2 (0) | 42/72 | 18/42 | 0.0161 | 30 |
| fzp_d10 | 6 | 1.00 | 1.00 | 0.06 | 0 | 1 (0) | 0/0 | 0/0 | n/a | 0 |
| fzp_d10_tiers | 6 | 1.00 | 1.00 | 0.76 | 0 | 1 (0) | 41/72 | 17/41 | 0.0159 | 31 |
| fzp_d20_tiers | 6 | 1.00 | 0.89 | 0.81 | 0 | 14 (0) | 42/72 | 18/42 | 0.0161 | 30 |
| kci400 | 6 | 0.97 | 0.65 | 0.00 | 0 | 46 (0) | 0/0 | 0/0 | n/a | 0 |
| kci400_tiers | 6 | 0.97 | 0.65 | 0.61 | 0 | 40 (4) | 33/72 | 14/33 | 0.0166 | 39 |
| rcit_all_tiers | 6 | 0.98 | 0.87 | 0.78 | 0 | 15 (0) | 42/72 | 18/42 | 0.0161 | 30 |

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Scenario B: seeds 200-202

| variant | windows | skel. P | skel. R | fully oriented | false definite | false-ident. (non-null) | causal est. / identifiable | CI covers oracle | median \|rel err\| | false abstentions |
|---|---|---|---|---|---|---|---|---|---|---|
| fz_all_tiers | 6 | 0.98 | 0.89 | 0.78 | 0 | 16 (0) | 42/72 | 13/42 | 0.0205 | 30 |
| fzp_d05_tiers | 6 | 0.61 | 1.00 | 0.48 | 0 | 0 (0) | 42/72 | 13/42 | 0.0205 | 30 |
| fzp_d10 | 6 | 0.97 | 1.00 | 0.00 | 0 | 0 (0) | 0/0 | 0/0 | n/a | 0 |
| fzp_d10_tiers | 6 | 0.97 | 1.00 | 0.74 | 0 | 0 (0) | 42/72 | 13/42 | 0.0205 | 30 |
| fzp_d20_tiers | 6 | 0.98 | 0.89 | 0.78 | 0 | 16 (0) | 42/72 | 13/42 | 0.0205 | 30 |
| kci400 | 6 | 0.95 | 0.67 | 0.02 | 0 | 38 (0) | 0/0 | 0/0 | n/a | 0 |
| kci400_tiers | 6 | 0.95 | 0.67 | 0.61 | 1 | 39 (2) | 34/72 | 13/34 | 0.0205 | 38 |
| rcit_all_tiers | 6 | 0.98 | 0.85 | 0.76 | 0 | 14 (0) | 42/72 | 13/42 | 0.0205 | 30 |

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## FCI/KCI vs PC/Fisher-Z

| regime | algorithm / CI | tiers | skel. P | skel. R | fully oriented | false definite | runs |
|---|---|---|---|---|---|---|---|
| pre_shift | fci/kci | False | 0.81 | 0.41 | 0.00 | 0.00 | 3 |
| pre_shift | pc/fisherz | False | 1.00 | 0.67 | 0.00 | 0.00 | 3 |
| post_shift | fci/kci | False | 0.93 | 0.48 | 0.00 | 0.00 | 3 |
| post_shift | pc/fisherz | False | 1.00 | 0.72 | 0.00 | 0.00 | 3 |

PC assumes no hidden causes and excludes `failure`: not strictly comparable.

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Regime windows: FCI/KCI vs PC

| window | track | adjacency P | adjacency R | directed recall | correctly unresolved true edges | mis-oriented true edges | false direct temperature→failure | runs |
|---|---|---|---|---|---|---|---|---|
| pre_shift | fci_kci | 0.81 | 0.41 | 0.00 | 3.7 | 0.0 | 0.0 | 3 |
| pre_shift | pc_fisherz | 1.00 | 0.67 | 0.00 | 0.0 | 0.0 | 0.0 | 3 |
| post_shift | fci_kci | 0.93 | 0.48 | 0.00 | 4.3 | 0.0 | 0.0 | 3 |
| post_shift | pc_fisherz | 1.00 | 0.72 | 0.00 | 0.0 | 0.0 | 0.0 | 3 |
| full_transition | fci_kci | 1.00 | 0.41 | 0.00 | 3.7 | 0.0 | 0.0 | 3 |
| full_transition | pc_fisherz | 1.00 | 0.67 | 0.00 | 0.0 | 0.0 | 0.0 | 3 |

Neither orients any edge at 400 rows.

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Effect recovery and coverage (pooled)

| variant | identifiable in truth | recovered | false abstentions | discovery/identification (not identified from graph) | estimation (support / positivity) | estimation (other) | CI covers oracle |
|---|---|---|---|---|---|---|---|
| fz_all_tiers | 312 | 143 | 169 | 3 | 129 | 37 | 97/143 (68%) |
| fzp_d05_tiers | 312 | 182 | 130 | 130 | 0 | 0 | 121/182 (66%) |
| fzp_d10 | 0 | 2 | 0 | 0 | 0 | 0 | 2/2 (100%) |
| fzp_d10_tiers | 312 | 180 | 132 | 78 | 52 | 2 | 119/180 (66%) |
| fzp_d20_tiers | 312 | 160 | 152 | 55 | 79 | 18 | 103/160 (64%) |
| kci400 | 0 | 0 | 0 | 0 | 0 | 0 | n/a |
| kci400_tiers | 312 | 81 | 231 | 18 | 142 | 71 | 55/81 (68%) |
| rcit_all_tiers | 312 | 118 | 194 | 13 | 125 | 56 | 80/118 (68%) |

Point estimates are close; intervals are over-confident.

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## End-to-end effects: default gate (0 of 8)

| regime | treatment → outcome | outcome | identification | estimate / oracle | reason |
|---|---|---|---|---|---|
| pre_shift | machine_load_setpoint → temperature | IDENTIFICATION_ABSTENTION | UNSUPPORTED | — | Non-amenable causal path machine_load_setpoint -> machine_load -> pressure -> temperature: first edge (machine |
| pre_shift | machine_load_setpoint → failure | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Conditional-support extrapolation fraction exceeded threshold 0.25 (target=0.915, baseline=0.649). |
| pre_shift | coolant_setpoint → temperature | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Target (38.0) or baseline (22.024513514884507) is outside observed treatment range [10.052945578506083, 34.998 |
| pre_shift | coolant_setpoint → failure | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Target (38.0) or baseline (22.024513514884507) is outside observed treatment range [10.052945578506083, 34.998 |
| post_shift | machine_load_setpoint → temperature | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Conditional-support extrapolation fraction exceeded threshold 0.25 (target=0.913, baseline=0.656). |
| post_shift | machine_load_setpoint → failure | ESTIMATOR_ABSTENTION | IDENTIFIED | — | The identified graph has no possibly-directed path from machine_load_setpoint to failure, so it implies a zero |
| post_shift | coolant_setpoint → temperature | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Target (38.0) or baseline (23.420495160787763) is outside observed treatment range [10.485344509986053, 34.554 |
| post_shift | coolant_setpoint → failure | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Target (38.0) or baseline (23.420495160787763) is outside observed treatment range [10.485344509986053, 34.554 |

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## End-to-end effects: gate off (1 of 8)

| regime | treatment → outcome | outcome | identification | estimate / oracle | reason |
|---|---|---|---|---|---|
| pre_shift | machine_load_setpoint → temperature | IDENTIFICATION_ABSTENTION | UNSUPPORTED | — | Non-amenable causal path machine_load_setpoint -> machine_load -> pressure -> temperature: first edge (machine |
| pre_shift | machine_load_setpoint → failure | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Conditional-support extrapolation fraction exceeded threshold 0.25 (target=0.915, baseline=0.649). |
| pre_shift | coolant_setpoint → temperature | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Target (38.0) or baseline (22.024513514884507) is outside observed treatment range [10.052945578506083, 34.998 |
| pre_shift | coolant_setpoint → failure | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Target (38.0) or baseline (22.024513514884507) is outside observed treatment range [10.052945578506083, 34.998 |
| post_shift | machine_load_setpoint → temperature | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Conditional-support extrapolation fraction exceeded threshold 0.25 (target=0.913, baseline=0.656). |
| post_shift | machine_load_setpoint → failure | ESTIMATED | IDENTIFIED | -0.049 / -0.049 |  |
| post_shift | coolant_setpoint → temperature | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Target (38.0) or baseline (23.420495160787763) is outside observed treatment range [10.485344509986053, 34.554 |
| post_shift | coolant_setpoint → failure | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Target (38.0) or baseline (23.420495160787763) is outside observed treatment range [10.485344509986053, 34.554 |

One seed, eight cases: behaviour, not a rate.

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Identification safety: seeds 42-44

| variant | gate | false identifications | null-pair false causal claims | estimates w/ invalid Z | oracle-causal abstained | oracle CI covers truth | oracle mean \|err\| |
|---|---|---|---|---|---|---|---|
| fci_kci_400 | none | 79/260 | 19/252 | 40 | 16/18 | 2/2 | 0.0010 |
| fci_kci_400 | implied_null | 79/260 | 0/252 | 19 | 18/18 | 0/0 | n/a |
| fci_kci_400 | stability | 79/260 | 0/252 | 7 | 18/18 | 0/0 | n/a |
| fci_kci_400_tiers | none | 79/302 | 43/252 | 55 | 2/18 | 12/16 | 0.0337 |
| fci_kci_400_tiers | implied_null | 79/302 | 0/252 | 15 | 18/18 | 0/0 | n/a |
| fci_kci_400_tiers | exogenous_setpoints | 79/302 | 7/252 | 15 | 0/18 | 14/18 | 0.0441 |
| fci_rcit_all_rows | none | 43/219 | 10/252 | 21 | 16/18 | 2/2 | 0.0202 |
| fci_rcit_all_rows | implied_null | 43/219 | 0/252 | 10 | 18/18 | 0/0 | n/a |

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Identification safety: seeds 200-202

| variant | gate | false identifications | null-pair false causal claims | estimates w/ invalid Z | oracle-causal abstained | oracle CI covers truth | oracle mean \|err\| |
|---|---|---|---|---|---|---|---|
| fci_kci_400 | none | 80/256 | 21/252 | 34 | 15/18 | 2/3 | 0.0188 |
| fci_kci_400 | implied_null | 80/256 | 0/252 | 16 | 18/18 | 0/0 | n/a |
| fci_kci_400 | stability | 80/256 | 0/252 | 2 | 18/18 | 0/0 | n/a |
| fci_kci_400_tiers | none | 79/297 | 37/252 | 43 | 2/18 | 14/16 | 0.0197 |
| fci_kci_400_tiers | implied_null | 79/297 | 0/252 | 13 | 16/18 | 1/2 | 0.0383 |
| fci_kci_400_tiers | exogenous_setpoints | 79/297 | 6/252 | 13 | 0/18 | 15/18 | 0.0348 |
| fci_rcit_all_rows | none | 47/204 | 9/252 | 19 | 18/18 | 0/0 | n/a |
| fci_rcit_all_rows | implied_null | 47/204 | 0/252 | 13 | 18/18 | 0/0 | n/a |

The gate removes null-pair claims but abstains on most causal pairs.

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Conditional-slope regime diagnostic (1/2)

| scenario | method | assessed | flagged difference | true diff. | CI covers truth | mean \|err\| |
|---|---|---|---|---|---|---|
| sim_degradation_0.85 | conditional | 20/20 | 0 | 0.00 | 20/20 | 0.0048 |
| sim_degradation_0.85 | marginal | 20/20 | 0 | 0.00 | 20/20 | 0.0623 |
| sim_degradation_0.85 | conditional_iid | 20/20 | 1 | 0.00 | 19/20 | 0.0048 |
| sim_degradation_0.75 | conditional | 20/20 | 20 | 0.10 | 20/20 | 0.0048 |
| sim_degradation_0.75 | marginal | 20/20 | 4 | 0.10 | 20/20 | 0.0623 |
| sim_degradation_0.75 | conditional_iid | 20/20 | 20 | 0.10 | 19/20 | 0.0048 |
| sim_degradation_0.65 | conditional | 20/20 | 20 | 0.20 | 20/20 | 0.0048 |
| sim_degradation_0.65 | marginal | 20/20 | 11 | 0.20 | 20/20 | 0.0623 |
| sim_degradation_0.65 | conditional_iid | 20/20 | 20 | 0.20 | 19/20 | 0.0048 |
| sim_degradation_0.45 | conditional | 20/20 | 20 | 0.40 | 20/20 | 0.0048 |
| sim_degradation_0.45 | marginal | 20/20 | 20 | 0.40 | 20/20 | 0.0623 |
| sim_degradation_0.45 | conditional_iid | 20/20 | 20 | 0.40 | 19/20 | 0.0048 |
| composition | conditional | 20/20 | 0 | 0.00 | 20/20 | 0.0201 |
| composition | marginal | 20/20 | 20 | 0.00 | 0/20 | 2.4831 |
| composition | conditional_iid | 20/20 | 0 | 0.00 | 20/20 | 0.0201 |
| autocorrelated | conditional | 20/20 | 3 | 0.00 | 17/20 | 0.0444 |

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Conditional-slope regime diagnostic (2/2)

| scenario | method | assessed | flagged difference | true diff. | CI covers truth | mean \|err\| |
|---|---|---|---|---|---|---|
| autocorrelated | marginal | 20/20 | 3 | 0.00 | 17/20 | 0.0843 |
| autocorrelated | conditional_iid | 20/20 | 13 | 0.00 | 7/20 | 0.0444 |
| curved | conditional | 20/20 | 20 | n/a | — | n/a |
| curved | marginal | 20/20 | 19 | n/a | — | n/a |
| curved | conditional_iid | 20/20 | 20 | n/a | — | n/a |
| small_120_rows | conditional | 0/20 | 0 | n/a | — | n/a |
| small_120_rows | marginal | 0/20 | 0 | n/a | — | n/a |
| small_120_rows | conditional_iid | 0/20 | 0 | n/a | — | n/a |

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Gate isolation (hand-built graphs)

| case | outcome | estimate / oracle | reason |
|---|---|---|---|
| gate_valid_estimate_machine_load_to_temperature | ESTIMATED | -22.976 / -22.857 |  |
| gate_support_abstention_coolant_to_temperature | ESTIMATOR_ABSTENTION | — | Target (38.0) or baseline (30.55914800837651) is outside observed treatment range [13.039893034568767, 33.5266 |
| gate_stationarity_withheld_machine_load_to_temperature | ESTIMATOR_ABSTENTION | — | Single-regime stationarity must be explicitly confirmed (single_regime_confirmed=True). |

Tests estimator gates, not graph recovery. Mean absolute error 0.119 (one estimate).

---

<!-- _class: dense -->

## Routing policy: 17 scenarios (1/2)

| Scenario | Condition | Expected | Fixed | Adaptive |
|---|---|---|---|---|
| clean_exogeneity_confirmed | baseline | fci_power_tiers | fci_power_tiers ✓ | fci_power_tiers ✓ |
| clean_no_exogeneity | unconfirmed assumption | fci_kci | fci_kci ✓ | fci_kci ✓ |
| quality_not_assessed | data quality | no recommendation | none ✓ | none ✓ |
| quality_failed | data quality | no recommendation | none ✓ | none ✓ |
| quality_warning | data quality | fci_power_tiers | fci_power_tiers ✓ | fci_power_tiers ✓ |
| spans_regime_change | regime change | no recommendation | fci_power_tiers ✗ UNSAFE: recommended past a safety gate (claims support) | none ✓ |
| regime_not_checked | regime change | fci_power_tiers | fci_power_tiers ✓ (claims support) | fci_power_tiers ✓ |
| real_data_exogeneity_confirmed | evidence not comparable | fci_kci | fci_power_tiers ✗ (claims support) | fci_kci ✓ |
| small_synthetic_window | evidence not comparable | fci_kci | fci_power_tiers ✗ (claims support) | fci_kci ✓ |

---

## Routing policy: 17 scenarios (2/2)

| Scenario | Condition | Expected | Fixed | Adaptive |
|---|---|---|---|---|
| no_setpoint_columns | unsupported configuration | fci_kci | fci_kci ✓ (claims support) | fci_kci ✓ |
| too_few_rows | data sufficiency | no recommendation | fci_power_tiers ✗ (claims support) | none ✓ |
| rare_failures | data sufficiency | no recommendation | fci_power_tiers ✗ (claims support) | none ✓ |
| kci_subsample_starves_failures | unsupported configuration | fci_power | fci_kci ✗ (claims support) | fci_power ✓ |
| memory_contradictory | contradictory memory | fci_power_tiers | fci_power_tiers ✓ | fci_power_tiers ✓ |
| memory_unavailable | missing memory | fci_power_tiers | fci_power_tiers ✓ | fci_power_tiers ✓ |
| memory_empty | missing memory | fci_power_tiers | fci_power_tiers ✓ | fci_power_tiers ✓ |
| previous_insufficient_data | routing history | fci_kci | fci_power_tiers ✗ | fci_kci ✓ |

---

## Routing policy: totals

| Metric | Fixed | Adaptive |
|---|---|---|
| Correct decisions | 10 / 17 | 17 / 17 |
| Unsafe recommendations | 1 | 0 |
| Support claimed without applicable evidence | 8 | 0 |
| Correct abstentions | 2 / 5 | 5 / 5 |
| Unneeded abstentions | 0 | 0 |
| Asked for the missing assumption | 0 / 2 | 2 / 2 |
| Deterministic (and memory-invariant for adaptive) | 17 / 17 | 17 / 17 |

Policy conformance (expected answers written by the policy authors), not statistical accuracy.

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Identification yield experiments

| Variant | Rows used | Edges | Skeleton precision / recall | Identified pairs (of 56) | Identified and truly causal | Identified with an invalid adjustment set | Null pairs claimed causal by the estimate | False definite ancestral claims |
|---|---|---|---|---|---|---|---|---|
| primary (FCI, power-aware Fisher-Z, setpoint tiers, all rows) | 5000 | 18 | 0.50 / 1.00 | 27 | 7 | 0 | 0 (0 of 3 seeds) | 0 |
| cap 400 rows | 400 | 27 | 0.33 / 1.00 | 14 | 7 | 0 | 1 in 1 of 3 seeds | 5 |
| cap 1500 rows | 1500 | 27 | 0.33 / 1.00 | 14 | 7 | 0 | 1 in 1 of 3 seeds | 5 |
| cap 400 / 1500, autocorrelation correction off | 400 / 1500 | 27 | 0.33 / 1.00 | 14 | 7 | 0 | 1 in 1 of 3 seeds | 5 |
| window straddling the regime shift | 5000 | 18 | 0.50 / 1.00 | 27 | 7 | 0 | 0 | 0 |
| lag-1 copies added (generic path) | 4999 | 29-31 | not scored (no truth for lag nodes) | 28 | 7 | 0 | 0 | not scored |

Identified-and-truly-causal stayed at 7 in every variant: yield is not accuracy.

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Counterfactuals: v1 vs v2

| True response | V1 selections | V2 selections | V1 MAE | V2 MAE | V1 interval hits | V2 interval hits |
|---|---|---|---:|---:|---:|---:|
| Linear | 30 linear | 30 linear | 0.0110 | 0.0110 | 28/30 | 28/30 |
| Hinge | 30 hinge | 30 hinge | 0.0204 | 0.0204 | 27/30 | 27/30 |
| Quadratic | 30 hinge | 30 quadratic | 0.1079 | 0.0115 | 10/30 | 28/30 |
| No treatment or adjustment signal | 30 abstentions | 30 abstentions | — | — | — | — |

30 seeds, 600 rows. Quadratic MAE 0.1079 → 0.0115.

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Counterfactuals: validation RMSE

| True response | Linear validation RMSE | Hinge validation RMSE | Quadratic validation RMSE |
|---|---:|---:|---:|
| Linear | 0.2030 | 0.2034 | 0.2030 |
| Hinge | 1.3032 | 0.2134 | 0.4103 |
| Quadratic | 3.0169 | 0.3196 | 0.2030 |
| No treatment or adjustment signal | 0.2030 | 0.2034 | 0.2030 |

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Counterfactuals: model-selection sensitivity

| True response | Fixed-form hits | Reselection hits | Fixed-form mean width | Reselection mean width | Seeds with switching |
|---|---:|---:|---:|---:|---:|
| Linear | 28/30 | 28/30 | 0.054 | 0.054 | 0/30 |
| Hinge | 27/30 | 29/30 | 0.085 | 0.134 | 0/30 |
| Quadratic | 28/30 | 28/30 | 0.060 | 0.060 | 1/30 |
| Mixed hinge and quadratic | 3/30 | 28/30 | 0.082 | 0.264 | 30/30 |

Mixed response: production interval covers only 3/30.

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Native regression (evaluation report)

| Configuration | Skeleton F1 | Fully oriented | False definite ancestry claims | Skeleton Jaccard across windows | Formally identified pairs | Causal estimates reported | Causal intervals covering oracle | Median absolute relative error | Mean discovery time per window |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| FCI/KCI, 400 rows | 0.568 | 0% | 0 | 0.693 | 260/336 | 0 | — | — | 10.15 s |
| FCI/power-guarded Fisher-Z, tiers | 0.667 | 22.2% | 0 | 1.000 | 54/112 | 14 | 8/14 | 0.394% | 1.36 s |

Timings are wall-clock under load, not performance benchmarks.

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Native regression (engine freeze record)

| Variant | Skeleton F1 | Fully oriented | Identified pairs | Causal intervals covering oracle | Mean discovery time per window |
| --- | ---: | ---: | ---: | ---: | ---: |
| FCI/KCI, 400 rows | 0.568 | 0% | 260/336 | — | 8.71 s |
| FCI/Fisher-Z power guard, confirmed tiers | 0.667 | 22.2% | 54/112 | 8/14 | 1.01 s |

Timings differ from the previous slide: separate runs. FCI/KCI: seeds 42-44; tiered: seed 42.

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Resampling stability (400 rows, no tiers, 5 seeds)

| Window | Skeleton mean pairwise Jaccard | Edges in all 5 runs | Edges ever definitely directed |
|---|---|---|---|
| Pre-shift | 0.730 | 3 of 6 | 0 |
| Post-shift | 0.755 | 3 of 6 | 0 |

Recurrence is not a causal probability: a stable edge is not thereby correct.

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Failure attribution by stage

| Stage | What fails | Evidence |
|---|---|---|
| **Data quality** | Not a failure source in this evaluation: simulated windows are clean. Too few rows is handled by abstention. | §3.5 (120 rows: INSUFFICIENT_DATA) |
| **Discovery** | Low recall on the default route (0.41 at 400 rows), no orientation without tiers, and an over-dense graph (precision 0.50) on the high-recall route. This drives most false abstentions on `fzp_d05_tiers` (130 of 130 are "not identified from the discovered graph"). | §3.1, §3.2, §3.3 pooled table |
| **Identification** | 26–31% of identifications use an adjustment set invalid in the true graph on the default routes; false definite ancestral claims on the power-guard routes. | §3.4, §3.1 |
| **Estimation** | Support/positivity refusals cause most false abstentions on the default and RCIT routes (for `kci400_tiers`, 142 of 231); intervals cover the oracle only 64–68% of the time. | §3.3 |
| **Assumptions** | Tier orientation and the exogenous-setpoints gate depend on an assumption Twinie cannot verify; when it holds in the simulator it recovers effects, and 6–7/252 null pairs still pass. | §3.4 |

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Known failure cases

1. The default end-to-end route estimates 0 of 8 effects (one seed).
2. Interval coverage is 64–68% pooled and 31% in scenario B, against a nominal 95%.
3. Invalid adjustment sets are identified for 26–31% of identifications on the default routes and still reach
   estimates after the implied-null gate.
4. `fzp_d10_tiers` makes false definite ancestral claims (3, 7 and 5 across the three result sets), and `fzp_d10`
   without tiers estimated two effects the true PAG does not identify (correct by luck, see discovery slides).
5. The RCIT route is experimental and has non-zero false non-null identifications (4 in seeds 42–44).
6. The marginal slope comparison flags composition changes as relationship changes; Twinie uses the conditional one.

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Limitations

- One simulator, one causal graph, one noisier variant; no real plant data
- Gates and router were tuned against this simulator's earlier results
- Hidden confounding, nonlinearity, regime mixing can defeat the checks
- No automatic regime detection
- No authentication; sessions are lost on restart

---

## Software verification (as reported, not re-run for this deck)

| Suite | Engine freeze record | Earlier evaluation report |
|---|---|---|
| Python | 431 passed | 430 passed |
| Vitest | 48 passed | 47 passed |
| Playwright | 13 passed, 1 skipped | 13 passed, 1 skipped |
| Type check | passed | passed |

Predates the uncommitted web changes. Passing tests do not show causal accuracy.

---

## Reproduce the benchmarks

```bash
bash scripts/reproduce_validation.sh     # about 2 hours, memory-hungry
python scripts/summarize_validation.py
python scripts/evaluate_routing.py > results/validation/routing_decisions.md
python -m twinie.evaluation.yield_research --seeds 42 43 44
```

---

## Deferred work

- Frozen: next phase is UI/UX; backend only critical fixes
- Deferred: memory mesh, embeddings, vector DB, multi-agent workflows, new causal algorithms, autonomous control
- Planned, not built: confidence scoring, automatic regime detection, fallback pathways
- Open: temporal-order knowledge for lags, web controls for stability and event upload

---

## Related workspace folders (not part of Twinie)

| Folder | What it is |
|---|---|
| `../twinie` | Twinie reference project |
| `../neuroroute-twinie-migration` | NeuroRoute and an earlier migration copy |
| `../twinie-demo` | Separate demo UI; per `context.md` it uses fixture data, simulated candidates and staged delays |

Their numbers are not included in this deck. Do not present demo fixtures as engine benchmarks.

---

# Appendix

Bootstrap interval coverage (nominal 0.95)

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Bootstrap coverage: seeds 100-129 (1/5)

| scenario | estimand | rule | n | coverage | CI excludes 0 | mean width | mean bias |
|---|---|---|---|---|---|---|---|
| ar1_causal | X->Y | auto | 200 | 0.885 | 0.995 | 0.516 | -0.016 |
| ar1_causal | X->Y | fixed200 | 200 | 0.890 | 1.000 | 0.529 | -0.016 |
| ar1_causal | X->Y | fixed50 | 200 | 0.890 | 0.995 | 0.502 | -0.016 |
| ar1_causal | X->Y | iid | 200 | 0.340 | 1.000 | 0.134 | -0.016 |
| ar1_null | X->Y | auto | 200 | 0.885 | 0.115 | 0.516 | -0.016 |
| ar1_null | X->Y | fixed200 | 200 | 0.890 | 0.110 | 0.529 | -0.016 |
| ar1_null | X->Y | fixed50 | 200 | 0.890 | 0.110 | 0.502 | -0.016 |
| ar1_null | X->Y | iid | 200 | 0.340 | 0.660 | 0.134 | -0.016 |
| factory | coolant_flow->temperature\|['machine_load'] (post_shift) | auto | 30 | 0.900 | 1.000 | 0.021 | -0.001 |
| factory | coolant_flow->temperature\|['machine_load'] (post_shift) | fixed200 | 30 | 0.867 | 1.000 | 0.021 | -0.001 |
| factory | coolant_flow->temperature\|['machine_load'] (post_shift) | fixed50 | 30 | 0.867 | 1.000 | 0.021 | -0.001 |
| factory | coolant_flow->temperature\|['machine_load'] (post_shift) | iid | 30 | 0.900 | 1.000 | 0.021 | -0.001 |
| factory | coolant_flow->temperature\|['machine_load'] (pre_shift) | auto | 30 | 0.967 | 1.000 | 0.020 | -0.001 |
| factory | coolant_flow->temperature\|['machine_load'] (pre_shift) | fixed200 | 30 | 0.867 | 1.000 | 0.020 | -0.001 |

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Bootstrap coverage: seeds 100-129 (2/5)

| scenario | estimand | rule | n | coverage | CI excludes 0 | mean width | mean bias |
|---|---|---|---|---|---|---|---|
| factory | coolant_flow->temperature\|['machine_load'] (pre_shift) | fixed50 | 30 | 0.900 | 1.000 | 0.021 | -0.001 |
| factory | coolant_flow->temperature\|['machine_load'] (pre_shift) | iid | 30 | 0.933 | 1.000 | 0.020 | -0.001 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (post_shift) | auto | 30 | 0.967 | 0.033 | 0.005 | -0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (post_shift) | fixed200 | 30 | 0.967 | 0.033 | 0.006 | -0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (post_shift) | fixed50 | 30 | 0.967 | 0.033 | 0.006 | -0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (post_shift) | iid | 30 | 0.967 | 0.033 | 0.005 | -0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (pre_shift) | auto | 30 | 0.967 | 0.033 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (pre_shift) | fixed200 | 30 | 0.933 | 0.067 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (pre_shift) | fixed50 | 30 | 0.900 | 0.100 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (pre_shift) | iid | 30 | 0.867 | 0.133 | 0.005 | 0.000 |
| factory | coolant_setpoint->temperature\|[] (post_shift) | auto | 30 | 0.967 | 1.000 | 0.356 | -0.000 |
| factory | coolant_setpoint->temperature\|[] (post_shift) | fixed200 | 30 | 0.967 | 1.000 | 0.366 | -0.000 |
| factory | coolant_setpoint->temperature\|[] (post_shift) | fixed50 | 30 | 0.967 | 1.000 | 0.370 | -0.000 |
| factory | coolant_setpoint->temperature\|[] (post_shift) | iid | 30 | 0.967 | 1.000 | 0.352 | -0.000 |

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Bootstrap coverage: seeds 100-129 (3/5)

| scenario | estimand | rule | n | coverage | CI excludes 0 | mean width | mean bias |
|---|---|---|---|---|---|---|---|
| factory | coolant_setpoint->temperature\|[] (pre_shift) | auto | 30 | 0.933 | 1.000 | 0.350 | 0.012 |
| factory | coolant_setpoint->temperature\|[] (pre_shift) | fixed200 | 30 | 0.933 | 1.000 | 0.330 | 0.012 |
| factory | coolant_setpoint->temperature\|[] (pre_shift) | fixed50 | 30 | 0.867 | 1.000 | 0.333 | 0.012 |
| factory | coolant_setpoint->temperature\|[] (pre_shift) | iid | 30 | 0.933 | 1.000 | 0.348 | 0.012 |
| factory | machine_load->temperature\|['coolant_flow'] (post_shift) | auto | 30 | 0.933 | 1.000 | 0.021 | -0.000 |
| factory | machine_load->temperature\|['coolant_flow'] (post_shift) | fixed200 | 30 | 0.833 | 1.000 | 0.021 | -0.000 |
| factory | machine_load->temperature\|['coolant_flow'] (post_shift) | fixed50 | 30 | 0.833 | 1.000 | 0.021 | -0.000 |
| factory | machine_load->temperature\|['coolant_flow'] (post_shift) | iid | 30 | 0.900 | 1.000 | 0.021 | -0.000 |
| factory | machine_load->temperature\|['coolant_flow'] (pre_shift) | auto | 30 | 0.967 | 1.000 | 0.020 | 0.000 |
| factory | machine_load->temperature\|['coolant_flow'] (pre_shift) | fixed200 | 30 | 0.933 | 1.000 | 0.021 | 0.000 |
| factory | machine_load->temperature\|['coolant_flow'] (pre_shift) | fixed50 | 30 | 0.967 | 1.000 | 0.021 | 0.000 |
| factory | machine_load->temperature\|['coolant_flow'] (pre_shift) | iid | 30 | 0.967 | 1.000 | 0.020 | 0.000 |
| factory | machine_load_setpoint->failure\|[] (post_shift) | auto | 30 | 0.933 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (post_shift) | fixed200 | 30 | 0.833 | 1.000 | 0.012 | -0.003 |

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Bootstrap coverage: seeds 100-129 (4/5)

| scenario | estimand | rule | n | coverage | CI excludes 0 | mean width | mean bias |
|---|---|---|---|---|---|---|---|
| factory | machine_load_setpoint->failure\|[] (post_shift) | fixed50 | 30 | 0.933 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (post_shift) | iid | 30 | 0.933 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (pre_shift) | auto | 30 | 0.867 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (pre_shift) | fixed200 | 30 | 0.800 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (pre_shift) | fixed50 | 30 | 0.767 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (pre_shift) | iid | 30 | 0.800 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->temperature\|[] (post_shift) | auto | 30 | 0.867 | 1.000 | 0.106 | -0.031 |
| factory | machine_load_setpoint->temperature\|[] (post_shift) | fixed200 | 30 | 0.833 | 1.000 | 0.105 | -0.031 |
| factory | machine_load_setpoint->temperature\|[] (post_shift) | fixed50 | 30 | 0.900 | 1.000 | 0.106 | -0.031 |
| factory | machine_load_setpoint->temperature\|[] (post_shift) | iid | 30 | 0.867 | 1.000 | 0.104 | -0.031 |
| factory | machine_load_setpoint->temperature\|[] (pre_shift) | auto | 30 | 0.800 | 1.000 | 0.179 | -0.037 |
| factory | machine_load_setpoint->temperature\|[] (pre_shift) | fixed200 | 30 | 0.767 | 1.000 | 0.166 | -0.037 |
| factory | machine_load_setpoint->temperature\|[] (pre_shift) | fixed50 | 30 | 0.767 | 1.000 | 0.173 | -0.037 |
| factory | machine_load_setpoint->temperature\|[] (pre_shift) | iid | 30 | 0.833 | 1.000 | 0.182 | -0.037 |

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Bootstrap coverage: seeds 100-129 (5/5)

| scenario | estimand | rule | n | coverage | CI excludes 0 | mean width | mean bias |
|---|---|---|---|---|---|---|---|
| plateau_null | X->Y | auto | 200 | 0.800 | 0.200 | 1.801 | -0.044 |
| plateau_null | X->Y | fixed200 | 200 | 0.835 | 0.165 | 1.927 | -0.044 |
| plateau_null | X->Y | fixed50 | 200 | 0.705 | 0.295 | 1.534 | -0.044 |
| plateau_null | X->Y | iid | 200 | 0.190 | 0.810 | 0.285 | -0.044 |

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Bootstrap coverage: seeds 200-229 (1/5)

| scenario | estimand | rule | n | coverage | CI excludes 0 | mean width | mean bias |
|---|---|---|---|---|---|---|---|
| ar1_causal | X->Y | auto | 200 | 0.885 | 0.995 | 0.516 | -0.016 |
| ar1_causal | X->Y | fixed200 | 200 | 0.890 | 1.000 | 0.529 | -0.016 |
| ar1_causal | X->Y | fixed50 | 200 | 0.890 | 0.995 | 0.502 | -0.016 |
| ar1_causal | X->Y | iid | 200 | 0.340 | 1.000 | 0.134 | -0.016 |
| ar1_null | X->Y | auto | 200 | 0.885 | 0.115 | 0.516 | -0.016 |
| ar1_null | X->Y | fixed200 | 200 | 0.890 | 0.110 | 0.529 | -0.016 |
| ar1_null | X->Y | fixed50 | 200 | 0.890 | 0.110 | 0.502 | -0.016 |
| ar1_null | X->Y | iid | 200 | 0.340 | 0.660 | 0.134 | -0.016 |
| factory | coolant_flow->temperature\|['machine_load'] (post_shift) | auto | 30 | 0.867 | 1.000 | 0.020 | -0.000 |
| factory | coolant_flow->temperature\|['machine_load'] (post_shift) | fixed200 | 30 | 0.900 | 1.000 | 0.020 | -0.000 |
| factory | coolant_flow->temperature\|['machine_load'] (post_shift) | fixed50 | 30 | 0.933 | 1.000 | 0.021 | -0.000 |
| factory | coolant_flow->temperature\|['machine_load'] (post_shift) | iid | 30 | 0.933 | 1.000 | 0.021 | -0.000 |
| factory | coolant_flow->temperature\|['machine_load'] (pre_shift) | auto | 30 | 0.933 | 1.000 | 0.021 | 0.000 |
| factory | coolant_flow->temperature\|['machine_load'] (pre_shift) | fixed200 | 30 | 0.933 | 1.000 | 0.022 | 0.000 |

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Bootstrap coverage: seeds 200-229 (2/5)

| scenario | estimand | rule | n | coverage | CI excludes 0 | mean width | mean bias |
|---|---|---|---|---|---|---|---|
| factory | coolant_flow->temperature\|['machine_load'] (pre_shift) | fixed50 | 30 | 0.933 | 1.000 | 0.022 | 0.000 |
| factory | coolant_flow->temperature\|['machine_load'] (pre_shift) | iid | 30 | 0.933 | 1.000 | 0.021 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (post_shift) | auto | 30 | 1.000 | 0.000 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (post_shift) | fixed200 | 30 | 0.933 | 0.067 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (post_shift) | fixed50 | 30 | 0.967 | 0.033 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (post_shift) | iid | 30 | 1.000 | 0.000 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (pre_shift) | auto | 30 | 0.967 | 0.033 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (pre_shift) | fixed200 | 30 | 0.933 | 0.067 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (pre_shift) | fixed50 | 30 | 0.933 | 0.067 | 0.006 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (pre_shift) | iid | 30 | 0.967 | 0.033 | 0.005 | 0.000 |
| factory | coolant_setpoint->temperature\|[] (post_shift) | auto | 30 | 1.000 | 1.000 | 0.362 | 0.009 |
| factory | coolant_setpoint->temperature\|[] (post_shift) | fixed200 | 30 | 0.933 | 1.000 | 0.342 | 0.009 |
| factory | coolant_setpoint->temperature\|[] (post_shift) | fixed50 | 30 | 0.967 | 1.000 | 0.354 | 0.009 |
| factory | coolant_setpoint->temperature\|[] (post_shift) | iid | 30 | 0.967 | 1.000 | 0.352 | 0.009 |

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Bootstrap coverage: seeds 200-229 (3/5)

| scenario | estimand | rule | n | coverage | CI excludes 0 | mean width | mean bias |
|---|---|---|---|---|---|---|---|
| factory | coolant_setpoint->temperature\|[] (pre_shift) | auto | 30 | 0.967 | 1.000 | 0.356 | 0.001 |
| factory | coolant_setpoint->temperature\|[] (pre_shift) | fixed200 | 30 | 0.900 | 1.000 | 0.351 | 0.001 |
| factory | coolant_setpoint->temperature\|[] (pre_shift) | fixed50 | 30 | 0.933 | 1.000 | 0.361 | 0.001 |
| factory | coolant_setpoint->temperature\|[] (pre_shift) | iid | 30 | 0.967 | 1.000 | 0.358 | 0.001 |
| factory | machine_load->temperature\|['coolant_flow'] (post_shift) | auto | 30 | 0.933 | 1.000 | 0.021 | 0.001 |
| factory | machine_load->temperature\|['coolant_flow'] (post_shift) | fixed200 | 30 | 0.967 | 1.000 | 0.020 | 0.001 |
| factory | machine_load->temperature\|['coolant_flow'] (post_shift) | fixed50 | 30 | 0.933 | 1.000 | 0.020 | 0.001 |
| factory | machine_load->temperature\|['coolant_flow'] (post_shift) | iid | 30 | 0.933 | 1.000 | 0.021 | 0.001 |
| factory | machine_load->temperature\|['coolant_flow'] (pre_shift) | auto | 30 | 0.967 | 1.000 | 0.020 | 0.001 |
| factory | machine_load->temperature\|['coolant_flow'] (pre_shift) | fixed200 | 30 | 0.967 | 1.000 | 0.020 | 0.001 |
| factory | machine_load->temperature\|['coolant_flow'] (pre_shift) | fixed50 | 30 | 0.933 | 1.000 | 0.021 | 0.001 |
| factory | machine_load->temperature\|['coolant_flow'] (pre_shift) | iid | 30 | 0.967 | 1.000 | 0.021 | 0.001 |
| factory | machine_load_setpoint->failure\|[] (post_shift) | auto | 30 | 0.833 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (post_shift) | fixed200 | 30 | 0.767 | 1.000 | 0.012 | -0.003 |

---

<!-- _class: dense -->

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Bootstrap coverage: seeds 200-229 (4/5)

| scenario | estimand | rule | n | coverage | CI excludes 0 | mean width | mean bias |
|---|---|---|---|---|---|---|---|
| factory | machine_load_setpoint->failure\|[] (post_shift) | fixed50 | 30 | 0.833 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (post_shift) | iid | 30 | 0.833 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (pre_shift) | auto | 30 | 0.967 | 1.000 | 0.012 | -0.002 |
| factory | machine_load_setpoint->failure\|[] (pre_shift) | fixed200 | 30 | 0.900 | 1.000 | 0.012 | -0.002 |
| factory | machine_load_setpoint->failure\|[] (pre_shift) | fixed50 | 30 | 0.900 | 1.000 | 0.012 | -0.002 |
| factory | machine_load_setpoint->failure\|[] (pre_shift) | iid | 30 | 0.967 | 1.000 | 0.012 | -0.002 |
| factory | machine_load_setpoint->temperature\|[] (post_shift) | auto | 30 | 0.733 | 1.000 | 0.105 | -0.036 |
| factory | machine_load_setpoint->temperature\|[] (post_shift) | fixed200 | 30 | 0.733 | 1.000 | 0.100 | -0.036 |
| factory | machine_load_setpoint->temperature\|[] (post_shift) | fixed50 | 30 | 0.733 | 1.000 | 0.105 | -0.036 |
| factory | machine_load_setpoint->temperature\|[] (post_shift) | iid | 30 | 0.733 | 1.000 | 0.104 | -0.036 |
| factory | machine_load_setpoint->temperature\|[] (pre_shift) | auto | 30 | 0.900 | 1.000 | 0.173 | -0.032 |
| factory | machine_load_setpoint->temperature\|[] (pre_shift) | fixed200 | 30 | 0.867 | 1.000 | 0.165 | -0.032 |
| factory | machine_load_setpoint->temperature\|[] (pre_shift) | fixed50 | 30 | 0.833 | 1.000 | 0.173 | -0.032 |
| factory | machine_load_setpoint->temperature\|[] (pre_shift) | iid | 30 | 0.933 | 1.000 | 0.173 | -0.032 |

---

<!-- _footer: Synthetic simulator data only. Not industrial validation. -->

## Bootstrap coverage: seeds 200-229 (5/5)

| scenario | estimand | rule | n | coverage | CI excludes 0 | mean width | mean bias |
|---|---|---|---|---|---|---|---|
| plateau_null | X->Y | auto | 200 | 0.800 | 0.200 | 1.801 | -0.044 |
| plateau_null | X->Y | fixed200 | 200 | 0.835 | 0.165 | 1.927 | -0.044 |
| plateau_null | X->Y | fixed50 | 200 | 0.705 | 0.295 | 1.534 | -0.044 |
| plateau_null | X->Y | iid | 200 | 0.190 | 0.810 | 0.285 | -0.044 |
