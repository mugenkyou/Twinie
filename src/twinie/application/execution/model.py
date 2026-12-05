"""The execution model: stage names, the real dependency graph, statuses and event types.

The dependency graph mirrors what `workflow.run_investigation` really does, edge by edge:
  quality needs the dataset; regime needs quality; routing needs quality and regime; discovery runs the accepted
  routing decision; the model is built from the discovery report; identification needs the model; estimation
  needs an identified effect; the diagnostic needs the regime windows and the identification's adjustment set;
  memory is read after the analytical result; persistence records everything before it.
"""
from __future__ import annotations

EXECUTION_VERSION = "execution_v1"

STAGE_ORDER = ("dataset", "quality", "regime", "routing", "discovery", "model", "identification", "estimation",
               "diagnostics", "simulation", "memory", "persistence")
DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "dataset": (), "quality": ("dataset",), "regime": ("quality",), "routing": ("quality", "regime"),
    "discovery": ("routing",), "model": ("discovery",), "identification": ("model",), "estimation": ("identification",),
    "diagnostics": ("identification", "regime"),
    "simulation": ("identification", "estimation"),
    "memory": ("identification", "estimation"),
    "persistence": ("identification", "estimation", "diagnostics", "simulation", "memory"),
}
assert tuple(DEPENDENCIES) == STAGE_ORDER

# PENDING -> RUNNING -> one of COMPLETED / ABSTAINED / AWAITING_INPUT / FAILED, or PENDING -> SKIPPED.
# AWAITING_INPUT is an addition to the usual set: the run stopped because a person must accept a routing decision.
# It is neither an abstention nor a failure. QUEUED applies only to a run that has been accepted but not started.
STATUSES = ("PENDING", "QUEUED", "RUNNING", "COMPLETED", "ABSTAINED", "AWAITING_INPUT", "FAILED", "SKIPPED")
STATUS_FROM_WORKFLOW = {"ok": "COMPLETED", "warning": "COMPLETED", "needs_input": "AWAITING_INPUT",
                        "abstained": "ABSTAINED", "failed": "FAILED", "skipped": "SKIPPED"}
TERMINAL = {"COMPLETED", "ABSTAINED", "AWAITING_INPUT", "FAILED", "SKIPPED"}

EVENT_TYPES = ("RUN_CREATED", "STAGE_STARTED", "STAGE_COMPLETED", "STAGE_ABSTAINED", "STAGE_AWAITING_INPUT",
               "STAGE_FAILED", "STAGE_SKIPPED", "ROUTING_DECISION_CREATED", "ROUTING_DECISION_ACCEPTED",
               "ASSUMPTION_ACKNOWLEDGED", "WARNING_RAISED", "RUN_COMPLETED", "RUN_ABSTAINED", "RUN_FAILED",
               "RUN_AWAITING_INPUT")
OVERALL_FROM_WORKFLOW = {"completed": "COMPLETED", "abstained": "ABSTAINED", "needs_acceptance": "AWAITING_INPUT",
                         "failed": "FAILED"}


def execution_graph() -> dict[str, list]:
    """Nodes and edges of the dependency graph, in the form the UI draws."""
    return {"nodes": list(STAGE_ORDER), "edges": [[d, s] for s in STAGE_ORDER for d in DEPENDENCIES[s]]}
