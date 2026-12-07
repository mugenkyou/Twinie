| Name | URI | Description |
|---|---|---|
| `twinie_investigations` | `twinie://investigations` | Summaries of all saved investigations (read-only). |
| `twinie_graph` | `twinie://datasets/{dataset_id}/reports/{report_id}/models/{model_id}/graph` | Read-only JSON with the discovery report (nodes and PAG edges) and its PartialSCM. URI: twinie://datasets/{dataset_id}/reports/{report_id}/models/{model_id}/graph |
| `twinie_graph` | `twinie://datasets/{dataset_id}/reports/{report_id}/models/{model_id}/graph` | Deprecated alias of twinie_graph kept for Twinie clients; use twinie://datasets/{dataset_id}/reports/{report_id}/models/{model_id}/graph |
| `twinie_investigation` | `twinie://investigations/{investigation_id}` | One saved investigation record (read-only). |

Prompts:

- **`investigate_industrial_failure`** (Investigate an Industrial Failure): Guide an evidence-based failure investigation over registered Twinie telemetry, graph, SCM, identification and estimation artifacts. Arguments: `dataset_id`, `report_id`, `model_id`.
- **`investigate_causal_effect`** (Investigate a Causal Effect): End-to-end workflow for one treatment -> outcome question on a dataset, preserving every assumption and abstention. Arguments: `dataset_id`, `treatment`, `outcome`.
- **`review_investigation_comparison`** (Compare Two Investigations): Compare two saved investigations without over-claiming differences. Arguments: `investigation_a`, `investigation_b`.
