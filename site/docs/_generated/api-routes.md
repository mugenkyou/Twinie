74 operations, extracted from the FastAPI OpenAPI schema (`apps/api/twinie_api/main.py`).

### `/api/health`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `GET` | `/api/health` | Health |  |

### `/api/datasets`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `GET` | `/api/datasets` | List Datasets |  |
| `GET` | `/api/datasets/{dataset_id}` | Get Dataset |  |
| `GET` | `/api/datasets/{dataset_id}/summary` | Describe Dataset |  |
| `POST` | `/api/datasets/simulator` | Load Simulator | `SimulatorRequest` |
| `POST` | `/api/datasets/upload` | Upload Csv | `Body_upload_csv_api_datasets_upload_post` |
| `POST` | `/api/datasets/{dataset_id}/windows` | Create Window | `WindowRequest` |
| `POST` | `/api/datasets/{dataset_id}/simulations` | Simulate Intervention | `SimulationRequest` |
| `POST` | `/api/datasets/{dataset_id}/specification` | Attach Specification | `DatasetSpec` |
| `GET` | `/api/datasets/{dataset_id}/specification` | Get Specification |  |
| `GET` | `/api/datasets/{dataset_id}/capabilities` | Capabilities |  |
| `POST` | `/api/datasets/{dataset_id}/events` | Ingest Events | `EventsRequest` |
| `GET` | `/api/datasets/{dataset_id}/events` | List Event Sets |  |
| `POST` | `/api/datasets/{dataset_id}/events/upload` | Upload Events | `Body_upload_events_api_datasets__dataset_id__events_upload_post` |
| `POST` | `/api/datasets/{dataset_id}/events/{event_set_id}/align` | Align Events |  |
| `POST` | `/api/datasets/{dataset_id}/snapshots` | Create Snapshot | `SnapshotRequest` |
| `GET` | `/api/datasets/{dataset_id}/snapshots` | List Snapshots |  |
| `POST` | `/api/datasets/{dataset_id}/recommendations` | Recommend | `RecommendationRequest` |
| `GET` | `/api/datasets/{dataset_id}/preview` | Preview |  |
| `POST` | `/api/datasets/{dataset_id}/quality` | Assess Quality | `QualityRequest` |
| `GET` | `/api/datasets/{dataset_id}/quality` | Latest Quality |  |
| `POST` | `/api/datasets/{dataset_id}/regime` | Assess Regime | `RegimeRequest` |
| `GET` | `/api/datasets/{dataset_id}/regime` | Latest Regime |  |
| `POST` | `/api/datasets/{dataset_id}/engineer-graphs` | Register Engineer Graph | `EngineerGraphRequest` |
| `GET` | `/api/datasets/{dataset_id}/engineer-graphs` | List Engineer Graphs |  |
| `POST` | `/api/datasets/{dataset_id}/engineer-graphs/{graph_id}/conditional-predictions` | Predict Conditional | `ConditionalPredictionRequest` |
| `GET` | `/api/datasets/{dataset_id}/conditional-predictions` | List Conditional Predictions |  |

### `/api/scenarios`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `GET` | `/api/scenarios/factory-cooling-failure` | Factory Scenario Card |  |
| `POST` | `/api/scenarios/factory-cooling-failure` | Load Factory Scenario | `ScenarioRequest` |

### `/api/hypotheses`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `POST` | `/api/hypotheses` | Hypotheses | `HypothesesRequest` |

### `/api/investigations`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `GET` | `/api/investigations/{investigation_id}/hypotheses` | Investigation Hypotheses |  |
| `POST` | `/api/investigations` | Save Investigation | `InvestigationRequest` |
| `GET` | `/api/investigations` | List Investigations |  |
| `POST` | `/api/investigations/compare` | Compare Investigations | `CompareRequest` |
| `GET` | `/api/investigations/{investigation_id}` | Get Investigation |  |

### `/api/events`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `GET` | `/api/events/{event_set_id}` | Get Event Set |  |

### `/api/snapshots`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `GET` | `/api/snapshots/{snapshot_id}` | Get Snapshot |  |
| `POST` | `/api/snapshots/{snapshot_id}/stability` | Snapshot Stability | `StabilityRequest` |
| `POST` | `/api/snapshots/compare` | Compare Snapshots | `SnapshotCompareRequest` |

### `/api/recommendations`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `GET` | `/api/recommendations/{recommendation_id}` | Get Recommendation |  |
| `POST` | `/api/recommendations/{recommendation_id}/decision` | Decide Recommendation | `RecommendationDecision` |

### `/api/routing`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `POST` | `/api/routing/discovery` | Route | `RoutingRequest` |
| `GET` | `/api/routing/decisions` | List Routing Decisions |  |
| `GET` | `/api/routing/decisions/{decision_id}` | Get Routing Decision |  |
| `POST` | `/api/routing/decisions/{decision_id}/accept` | Accept Routing Decision | `AcceptRouteRequest` |

### `/api/investigate`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `POST` | `/api/investigate` | Investigate | `InvestigateRequest` |
| `GET` | `/api/investigate/runs` | List Investigation Runs |  |
| `GET` | `/api/investigate/runs/{run_id}` | Get Investigation Run |  |

### `/api/executions`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `POST` | `/api/executions/start` | Start Execution | `InvestigateRequest` |
| `GET` | `/api/executions` | List Executions |  |
| `GET` | `/api/executions/{run_id}` | Get Execution |  |
| `GET` | `/api/executions/{run_id}/events` | Execution Events |  |
| `GET` | `/api/executions/{run_id}/stream` | Stream Execution |  |

### `/api/experiments`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `POST` | `/api/experiments` | Run Experiment | `ExperimentRequest` |
| `GET` | `/api/experiments` | List Experiments |  |
| `GET` | `/api/experiments/{experiment_id}` | Get Experiment |  |

### `/api/metrics`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `GET` | `/api/metrics/operations` | Operational Metrics |  |

### `/api/discovery`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `POST` | `/api/discovery` | Discover | `DiscoveryRequest` |

### `/api/reports`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `GET` | `/api/reports` | List Reports |  |
| `GET` | `/api/reports/{report_id}` | Get Report |  |

### `/api/models`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `POST` | `/api/models` | Build Model | `ModelRequest` |

### `/api/identifications`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `POST` | `/api/identifications` | Identify | `IdentificationRequest` |

### `/api/estimates`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `POST` | `/api/estimates` | Estimate | `EstimateRequest` |

### `/api/counterfactuals`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `POST` | `/api/counterfactuals` | Fit Counterfactual | `CounterfactualRequest` |
| `GET` | `/api/counterfactuals/{counterfactual_id}` | Get Counterfactual |  |

### `/api/memory`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `GET` | `/api/memory/claims` | Search Memory |  |
| `GET` | `/api/memory/claims/{claim_id}` | Get Claim |  |
| `POST` | `/api/memory/claims/{claim_id}/reviews` | Review Claim | `ClaimReviewRequest` |
| `GET` | `/api/memory/evidence` | List Evidence |  |
| `GET` | `/api/memory/contradictions` | List Contradictions |  |

### `/api/engineer-graphs`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `GET` | `/api/engineer-graphs/{graph_id}` | Get Engineer Graph |  |

### `/api/conditional-predictions`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `GET` | `/api/conditional-predictions/{prediction_id}` | Get Conditional Prediction |  |

### `/api/copilot`

| Method | Path | Summary | Request body schema |
|---|---|---|---|
| `GET` | `/api/copilot/status` | Copilot Status |  |
| `POST` | `/api/copilot/chat` | Copilot Chat | `CopilotChatRequest` |
