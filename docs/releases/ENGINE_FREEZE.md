# Twinie causal engine feature freeze

This release closes planned causal-engine feature development. The next development phase is frontend UI and UX. Backend work is limited to critical bugs, security vulnerabilities, data corruption, incorrect scientific results, UI-blocking API defects, and essential reliability fixes.

## Final architecture

React uses the FastAPI adapter, and the stdio MCP adapter uses the same `TwinieService`. The service owns the in-session artifact registry and coordinates quality checks, regime assessment, discovery, identification, estimation, diagnostics, and write-once records. The history UI and both adapters read the existing investigation store. Evaluation code scores the synthetic experiments separately from the estimation workflow.

| Area | Supported behavior |
| --- | --- |
| Causal discovery | FCI with KCI by default. Adaptive routing can select other supported configurations after review. Partial ancestral graphs preserve tail, arrow, and circle endpoints, and the partial SCM checks consistency with the discovery report. |
| Identification | Formal generalized adjustment on a PAG for total effects. Unsupported and insufficient cases carry explicit reasons. A graph-implied null is recorded as an assumption of the graph. The estimator tests its compatibility with the data before reporting an estimate. |
| Estimation | G-computation for supported continuous or binary outcomes with single-regime confirmation, empirical support, numerical checks, and bootstrap diagnostics. A failed gate yields an abstention with its reason. |
| Observed-row counterfactual | Held-out selection among linear, hinge, and quadratic treatment responses. The reference row is excluded from fitting and selection. The fit assumes valid pre-treatment adjustment, independent same-regime fitting rows, an additive disturbance, and an invariant outcome equation and disturbance for the reference unit. The bootstrap interval holds the selected form, preprocessing, and knots fixed. |
| Simulation and interventions | Paired factory simulation uses common random numbers and retains simulator provenance. Screening checks declared controls, bounds, and constraints. Decisions are recorded for human review. |
| Dataset context and snapshots | Versioned specifications preserve declared roles and assumptions. Operational events align to a declared telemetry clock and supply context only. Append-only graph snapshots preserve endpoint marks, configuration, lineage, and uncertainty. |

## Evidence classifications

| Class | Meaning |
| --- | --- |
| `OBSERVATIONALLY_IDENTIFIED` | Supported population contrast from observational data with formal identification and reported uncertainty. |
| `MODEL_BASED_COUNTERFACTUAL` | Prediction for a particular row under the fitted model and stated structural assumptions. |
| `SIMULATOR_ONLY` | Paired simulation or evidence from known synthetic telemetry lineage. |
| `UNSUPPORTED_EFFECT` | The conditions for a supported effect claim were not met. Any diagnostic point already emitted by the native estimator retains its caveats and this evidence class. |

## Investigation history

- **History** lists each saved investigation with its ID, date, dataset, available process context, status, and recorded evidence class. Opening an entry reads the stored graph, estimate or abstention, original assumptions, provenance, and integrity status.
- `GET /api/investigations?q=...` and MCP `list_investigations` with optional `q` share a case-insensitive, all-words metadata search. It covers IDs, dataset or parent labels, process names, variable names, dates in the stored timestamp, and saved notes. Equipment names or tags are searchable when recorded in those fields. The result list omits notes and raw telemetry.
- New records capture the dataset specification ID and declared process name available at save time. Legacy records remain readable and can lack a saved process name or evidence class. History preserves those unknowns, and the original files stay intact.
- Earlier runs open read-only. The current result keeps its own live artifacts and routing controls. Advisory findings link back to their saved source reports. History has no role in identifying effects, orienting a PAG, upgrading a classification, or calculating an estimate.

## Reliability and deployment boundaries

REST exposes file uploads and uses typed requests and size limits. Oversized operational-event CSVs are rejected as a whole. MCP file loading is for local paths under the rights of the local process. The write-once store checks the saved digest on load and skips malformed records, including records with missing timestamp metadata or non-finite JSON. Digests detect ordinary changes and provide no authentication. The service is intended for trusted local use and binds to loopback in the documented setup. It has no per-user authentication or isolation. The store scans local records for search. Active session datasets remain process-local. Reopening a report after restart uses its stored artifacts, and re-execution may require the original dataset.

## Benchmarks and scientific limits

### Factory discovery reliability

Both variants used the packaged factory scenario, both regimes, a fixed bootstrap block rule and 40 draws. FCI/KCI used seeds 42–44, and the tiered variant used seed 42. These runs reproduce each variant’s earlier scientific metrics. They have different seed counts.

| Variant | Skeleton F1 | Fully oriented | Identified pairs | Causal intervals covering oracle | Mean discovery time per window |
| --- | ---: | ---: | ---: | ---: | ---: |
| FCI/KCI, 400 rows | 0.568 | 0% | 260/336 | — | 8.71 s |
| FCI/Fisher-Z power guard, confirmed tiers | 0.667 | 22.2% | 54/112 | 8/14 | 1.01 s |

The FCI/KCI run identified 260 graph-implied nulls, produced 46 estimates, and used invalid adjustment sets in 17 of those estimates under simulator truth. Its null gate suppressed the 21 interval-excluding-zero null claims seen with that gate disabled. The tiered run recovered 14 of 24 oracle-identifiable effects. Neither run made a false definite ancestry claim. The broader [scientific validation report](../experiments/SCIENTIFIC_VALIDATION.md) documents additional regimes, seeds, and failure analysis.

### Observed-row counterfactual regression

The rerun used 600 rows per synthetic scenario and seeds 40–69. Each active form was selected in 30 of 30 matching runs.

| Synthetic response | Selected form | MAE | Nominal 95% interval hits |
| --- | --- | ---: | ---: |
| Linear | Linear | 0.0110 | 28/30 |
| Hinge | Hinge | 0.0204 | 27/30 |
| Quadratic | Quadratic | 0.0115 | 28/30 |
| No treatment or adjustment signal | Abstained in all 30 | — | — |

The earlier mixed-form stress test found that the production interval covered 3 of 30 cases. That interval omits model-selection uncertainty, functional-form bias, and uncertainty about the structural assumptions. Graph discovery, background knowledge, and support checks can still miss hidden causes, invalid adjustment, or regime differences. The benchmarks are synthetic and provide no industrial validation.

## Verification

| Check | Final result |
| --- | --- |
| Complete Python suite | 431 passed, 0 failed, 0 skipped. |
| TypeScript | Type checking passed. An initial check caught a test selector option unsupported by Testing Library. The test was corrected before the final run. |
| Complete Vitest suite | 48 passed, 0 failed, 0 skipped. |
| Complete Playwright suite | 13 passed, 0 failed, 1 skipped. The skipped scenario is the opt-in product walkthrough screenshot capture. |
| Persisted-record compatibility | Validated all 27 existing local investigation records against the REST schemas without rewriting them. All matched their saved digests. The suite also reopens a digest-less legacy fixture and preserves its original assumptions. |
| Scientific experiments | Both discovery variants and all four 30-seed counterfactual scenarios completed. |

The Python suite emitted Starlette’s `httpx` test-client deprecation warning. Playwright’s Node processes reported that `FORCE_COLOR` took precedence over `NO_COLOR`.

## Deferred work

Memory Mesh, knowledge graphs for memory, embeddings, vector databases, memory consolidation, contradiction-resolution agents, autonomous or multi-agent workflows, additional causal engines and algorithms, new intervention optimization, and autonomous industrial control are deferred. Current work ends with searchable, read-only investigation history and the existing causal workflow.

## Files changed in this freeze

- Service and persistence: `src/twinie/application/investigations.py`, `src/twinie/application/service.py`.
- REST and MCP: `apps/api/twinie_api/main.py`, `apps/api/twinie_api/schemas.py`, `src/twinie/integrations/mcp/server.py`.
- Web client: `apps/web/src/App.tsx`, `apps/web/src/api/client.ts`, `apps/web/src/api/types.ts`, `apps/web/src/pages/History.tsx`, `apps/web/src/pages/Investigate.tsx`, `apps/web/src/pages/Memory.tsx`, `apps/web/src/pages/Results.tsx`.
- Regression coverage: `apps/web/e2e/investigation.spec.ts`, `apps/web/src/pages/Investigate.test.tsx`, `tests/test_application.py`, `tests/test_context_events.py`, `tests/test_mcp_server.py`.
- Release record: `docs/releases/ENGINE_FREEZE.md`.
