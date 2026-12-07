"""Twinie MCP server (stdio): a thin adapter over twinie.application.TwinieService."""

from __future__ import annotations

from contextlib import contextmanager
import io
import json
import logging
from pathlib import Path
import sys
import threading
from typing import TYPE_CHECKING, Any, Generator, Iterator, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ResourceError, ToolError
from pydantic import StrictBool, StrictFloat, StrictInt, StrictStr

if TYPE_CHECKING:
    from twinie.application.service import TwinieService
    from twinie.application.session import SessionRegistry

_stdout_route_lock = threading.RLock()
_active_discovery_threads: dict[int, int] = {}


class _ThreadRoutedStdout(io.TextIOBase):
    """Route discovery-thread writes to stderr without diverting protocol writes."""

    def __init__(self, original: Any) -> None:
        self._original = original
        self._route_lock = _stdout_route_lock
        self._active_threads = _active_discovery_threads

    @property
    def closed(self) -> bool:
        return self._original.closed

    @property
    def encoding(self) -> str | None:
        return self._original.encoding

    @property
    def errors(self) -> str | None:
        return self._original.errors

    @property
    def buffer(self) -> Any:
        return self._original.buffer

    def write(self, text: str) -> int:
        with self._route_lock:
            is_discovery_thread = threading.get_ident() in self._active_threads
        destination = sys.stderr if is_discovery_thread else self._original
        return destination.write(text)

    def flush(self) -> None:
        if self.closed:
            return
        with self._route_lock:
            is_discovery_thread = threading.get_ident() in self._active_threads
        destination = sys.stderr if is_discovery_thread else self._original
        destination.flush()

    def fileno(self) -> int:
        return self._original.fileno()

    def isatty(self) -> bool:
        if self.closed:
            return False
        return self._original.isatty()


_discovery_stdout_router: _ThreadRoutedStdout | None = None


@contextmanager
def _route_discovery_stdout_to_stderr() -> Generator[None, None, None]:
    global _discovery_stdout_router

    thread_id = threading.get_ident()
    with _stdout_route_lock:
        if _discovery_stdout_router is None:
            _discovery_stdout_router = _ThreadRoutedStdout(sys.stdout)
            sys.stdout = _discovery_stdout_router
        elif sys.stdout is not _discovery_stdout_router:
            raise RuntimeError("sys.stdout changed while discovery output routing was active.")
        _active_discovery_threads[thread_id] = (
            _active_discovery_threads.get(thread_id, 0) + 1
        )

    try:
        yield
    finally:
        with _stdout_route_lock:
            active_count = _active_discovery_threads[thread_id] - 1
            if active_count:
                _active_discovery_threads[thread_id] = active_count
            else:
                del _active_discovery_threads[thread_id]
            if not _active_discovery_threads:
                if sys.stdout is _discovery_stdout_router:
                    sys.stdout = _discovery_stdout_router._original
                _discovery_stdout_router = None




GRAPH_URI = "twinie://datasets/{dataset_id}/reports/{report_id}/models/{model_id}/graph"
LEGACY_GRAPH_URI = "twinie://datasets/{dataset_id}/reports/{report_id}/models/{model_id}/graph"

_SAFETY_RULES = """Interpretation and safety:
- Correlation is not causal evidence. Clearly separate associations and observational summaries from identified intervention effects.
- Never enable setpoint tiers (enforce_setpoint_tiers) unless the user has explicitly confirmed that setpoints have no observed or latent causes in their plant; then pass acknowledge_setpoint_exogeneity=true and state the assumption in your answer.
- Treat `CIRCLE` endpoints and other PAG uncertainty as unresolved; never convert an ambiguous edge into a definite direction or add edges.
- Request `estimate_causal_effect` only after an `IDENTIFIED` result. Do not interpret `UNSUPPORTED` as proof of non-identifiability, and do not read any abstention as "no effect".
- Respect all estimator support checks and abstentions; never convert an abstention into a numeric estimate. Report every abstention with the engine's own reason.
- Report estimates with their confidence interval and every `known_caveats` entry. The interval measures sampling uncertainty only, not whether the causal assumptions hold.
- Never claim that a real-world intervention was executed. Twinie estimates are observational predictions under stated assumptions; an estimated contrast is not an equipment command or action.
- Label built-in simulator data as synthetic, not real industrial validation. Do not infer the data source when provenance is unknown.
- Never invent sensor readings, regime windows, graph edges, or effect estimates, and do not expose raw telemetry values.
- Do not recommend changing real industrial equipment based solely on this analysis.
- `memory_context` and causal-memory tools are advisory history. Never use them to override the current analysis, and report their regime warnings and contradictions instead of picking the newest finding.
- `recommend_discovery_config` is a recommendation, not an action. Show the user its status, `sufficiently_supported`, rejected candidates and `assumptions_to_confirm`; never accept it or confirm an assumption on the user's behalf. Its ranking is ordered rules, not a probability.
- `run_investigation` reports a status per stage. Report abstained, skipped and failed stages with their reasons; a `completed` run still carries assumptions, limitations and caveats. A conditional-slope difference is an association that changed, not proof that a mechanism changed."""


@contextmanager
def _tool_errors() -> Iterator[None]:
    from twinie.application.service import ServiceError

    try:
        yield
    except ServiceError as exc:
        raise ToolError(str(exc)) from exc


class TwinieServer(FastMCP):
    """Twinie MCP server. The class keeps its Twinie name for import compatibility (alias: TwinieServer)."""

    def __init__(self, data_dir: Path | None = None) -> None:
        super().__init__(name="twinie", log_level="INFO")
        self._data_dir = data_dir
        self._service: TwinieService | None = None
        tools = [
            ("load_telemetry", "Load observable telemetry from a local CSV file or the built-in simulator. Returns a dataset_id.", self._load_telemetry),
            ("load_factory_scenario", "Load the guided 'Factory Cooling Failure' scenario: synthetic simulator telemetry (6000 rows, incident from row 5000) with its suggested question and windows. No seed loads the shipped canonical telemetry; a seed generates new telemetry from the same simulator. It never exposes ground truth.", self._load_factory_scenario),
            ("generate_hypotheses", "Candidate explanations (heat-exchanger effectiveness, hidden stress, machine load, coolant blockage) read from the stored discovery report, regime comparison and optional identification/estimate. Rule-based, unscored; each lists supporting, contradicting and missing evidence. Candidates to examine, not findings.", self._generate_hypotheses),
            ("list_datasets", "List telemetry datasets registered in this session with their metadata and lineage.", self._list_datasets),
            ("describe_dataset", "Dataset metadata plus per-column summary statistics (no raw rows).", self._describe_dataset),
            ("create_window", "Register rows [start, end) of a dataset as a new child dataset (an observation window). The label becomes the regime label used by discovery.", self._create_window),
            ("simulate_intervention", "Simulator-only what-if: compare a baseline run with one control (machine_load_setpoint or coolant_setpoint) set to a value, same seed and common random numbers. Needs a dataset loaded from the simulator. Returns measured synthetic outcomes with deltas; it is NOT an observational causal estimate, a real-world prediction or an equipment command.", self._simulate_intervention),
            ("assess_data_quality", "Assess the quality of a registered telemetry dataset without modifying it.", self._assess_data_quality),
            ("assess_regime_shift", "Compare two explicit, non-overlapping telemetry windows for statistical regime shifts.", self._assess_regime_shift),
            ("recommend_discovery_config", "Adaptive, deterministic recommendation of a supported discovery configuration from this dataset's quality, regime checks, rows, columns, confirmed assumptions, applicable evaluation evidence and earlier routing outcomes. Returns every candidate with its eligibility and reasons, the assumptions to confirm, limitations, whether the recommendation is sufficiently supported, and advisory causal-memory context. Stored as a routing decision; it runs nothing. Status is recommended, needs_input or abstained.", self._recommend_discovery_config),
            ("get_routing_decision", "One stored routing decision with its acceptances and recorded discovery outcomes.", self._get_routing_decision),
            ("list_routing_decisions", "Routing decision history, newest first, optionally for one dataset.", self._list_routing_decisions),
            ("accept_routing_decision", "Record that the user explicitly accepted a recommended configuration. Only call when the user asks. A setpoint-tier recommendation also needs acknowledge_setpoint_exogeneity=true, and discovery still needs its own acknowledgement.", self._accept_routing_decision),
            ("run_investigation", "Run the whole pipeline for one causal question in one call: data quality, regime fit, routing, discovery, PAG/partial SCM, identification, estimation only when identified, the conditional-slope diagnostic across operating windows, and advisory causal memory. Persisted with provenance. Without an ACCEPTED routing_decision_id it stops after routing with status needs_acceptance; accept only when the user asks. single_regime_confirmed and temporal_continuity_confirmed are the user's confirmations and are never set on their behalf. Status is completed, abstained, needs_acceptance or failed; every stage reports its own status and reason.", self._run_investigation),
            ("start_investigation", "Start the same unified investigation in the background. Returns a run_id immediately; poll get_execution for actual stage progress and use get_investigation_run for the completed result. Routing acceptance and user confirmations follow the same rules as run_investigation. Runs are process-local and cannot be cancelled.", self._start_investigation),
            ("get_execution", "Read a live or finished investigation execution by run_id, including stage statuses, measured durations and ordered events. A completed result is available through get_investigation_run with the same run_id.", self._get_execution),
            ("get_investigation_run", "One stored unified investigation result, with its integrity check.", self._get_investigation_run),
            ("list_investigation_runs", "Unified investigation history, newest first, optionally for one dataset.", self._list_investigation_runs),
            ("discover_causal_graph", "Discover a PAG/CPDAG from a registered dataset. Defaults: FCI/KCI, 400 rows, no setpoint tiers. enforce_setpoint_tiers requires acknowledge_setpoint_exogeneity=true. Optional routing_decision_id (an accepted decision) records the run's outcome against that decision. Optional known_boundary_positions: regime boundaries you know from an authorized source, as row offsets into this dataset (0..row_count, between rows; a boundary strictly inside is reported as crossed, one at an end is not). They are evidence only and are never inferred; omitting them reports the assessment as unavailable, which does not mean the data is homogeneous.", self._discover_causal_graph),
            ("get_discovery_report", "Return a discovery report (graph edges with endpoint marks, assumptions, limitations) and the full configuration used.", self._get_discovery_report),
            ("build_partial_scm", "Build a conservative PartialSCM from a registered dataset and discovery report.", self._build_partial_scm),
            ("identify_intervention", "Evaluate PAG-GAC identification for a treatment and outcome using registered artifacts.", self._identify_intervention),
            ("estimate_causal_effect", "Estimate a supported total causal contrast from registered artifacts, or return an abstention with its reason.", self._estimate_causal_effect),
            ("fit_counterfactual", "Evaluate one observed row using a supported registered continuous contrast whose baseline equals the row's treatment. Obtain explicit confirmation of independent same-regime fitting rows, valid pre-treatment adjustment, and an additive disturbance that is invariant for the reference unit. Report MODEL_BASED_COUNTERFACTUAL as a row-level scenario, its model-conditional interval and limitations, or the specific abstention reason.", self._fit_counterfactual),
            ("get_counterfactual", "Retrieve a saved observed-row counterfactual with assumptions, provenance, diagnostics and its evidence class.", self._get_counterfactual),
            ("save_investigation", "Save a write-once investigation record linking dataset, report, model, identification and optional estimate.", self._save_investigation),
            ("get_investigation", "Retrieve a saved investigation record (read-only).", self._get_investigation),
            ("list_investigations", "List saved investigations, newest first. Optionally search saved IDs, dataset labels, process context, variables, dates and notes with q.", self._list_investigations),
            ("compare_investigations", "Descriptive side-by-side comparison of two saved investigations (config, graph edges, identification, estimates). Performs no statistical test.", self._compare_investigations),
            ("search_causal_memory", "Search the causal memory ledger (evidence from saved investigations) by treatment, outcome, variables or claim status. Optional dataset_id compares each finding's operating regime with that dataset. Advisory; deterministic ranking.", self._search_causal_memory),
            ("get_causal_claim", "One causal claim with its status history, supporting evidence, assumptions, contradictions and warnings.", self._get_causal_claim),
            ("list_memory_contradictions", "Opposing effect directions recorded for the same treatment and outcome, each classified as genuine disagreement, regime difference, assumption difference or missing information.", self._list_memory_contradictions),
            ("review_causal_claim", "Record a person's explicit decision that a claim is superseded or invalidated, with a reason. Appended to history; evidence is never deleted. Only call when the user asks.", self._review_causal_claim),
            ("set_dataset_specification", "Declare what a dataset's variables are: ids, units, types, physical bounds, roles (observed, outcome, candidate_treatment, controllable), the time axis (row clock), missing-value policy, background knowledge with its source, and user-confirmed assumptions. Saved as a new version keyed to the data's fingerprint. A declaration, not evidence: roles are never inferred from names. Rejected when it does not match the data.", self._set_dataset_specification),
            ("get_dataset_capabilities", "What Twinie can and cannot run for this dataset given its saved specification (discovery, identification, estimation, event alignment, recommendations), with reasons. SUPPORTED means runnable, not identifiable.", self._get_dataset_capabilities),
            ("ingest_events", "Save operational events (maintenance, alarms, setpoint changes, shutdowns, ...) for a dataset, with their source. Normalised to UTC; unusable events, duplicates and out-of-order counts are reported, never dropped silently. Events are context: they never become causal edges.", self._ingest_events),
            ("align_events", "Place a saved event set on a dataset's declared row clock: row, possible row range given clock and event precision, events outside the data, rows with several events. Alignment is not evidence that an event caused a change.", self._align_events),
            ("create_graph_snapshot", "Freeze a discovery report as an immutable graph snapshot with dataset fingerprint, specification version, configuration, algorithm versions, regime window, endpoint marks, background assumptions and per-edge provenance.", self._create_graph_snapshot),
            ("compute_snapshot_stability", "Re-run discovery on a snapshot's data with other subsampling seeds and save how often each edge recurs (slow: one discovery run per seed; needs the dataset loaded). Recurrence is a diagnostic, not a causal probability; comparisons then show which changed edges are unstable.", self._compute_snapshot_stability),
            ("list_graph_snapshots", "Graph snapshots for a dataset and its windows, newest first.", self._list_graph_snapshots),
            ("compare_graph_snapshots", "Compare two graph snapshots: unchanged, added, removed, mark-changed and not-comparable edges, each flagged uncertain when an endpoint is unresolved and annotated with configuration differences that could explain it. A difference is not proof that a mechanism changed.", self._compare_graph_snapshots),
            ("recommend_intervention", "Screen up to 5 candidate settings for a controllable variable against bounds, direction and step limits, then rank them by evidence: IDENTIFIED (needs an identification_id whose effect is identified and a declared controllable variable; the goal must hold at the conservative end of the interval), SIMULATOR_ONLY (a labelled simulation experiment), else NOT_SUPPORTED. Executes nothing; a person must review and decide.", self._recommend_intervention),
            ("get_recommendation", "One saved recommendation with its candidates, evidence, limits and any recorded human decisions. Approval is deliberately not an MCP tool: a person decides in the web app or REST API.", self._get_recommendation),
        ]
        for name, description, fn in tools:
            self.tool(name=name, description=description, structured_output=True)(fn)
        graph_doc = ("Read-only JSON with the discovery report (nodes and PAG edges) and its PartialSCM. URI: " + GRAPH_URI)
        self.resource(GRAPH_URI, name="twinie_graph", description=graph_doc, mime_type="application/json")(self._read_graph_resource)
        self.resource(LEGACY_GRAPH_URI, name="twinie_graph", mime_type="application/json",
                      description="Deprecated alias of twinie_graph kept for Twinie clients; use " + GRAPH_URI)(self._read_graph_resource)
        self.resource("twinie://investigations", name="twinie_investigations", mime_type="application/json",
                      description="Summaries of all saved investigations (read-only).")(self._read_investigations_resource)
        self.resource("twinie://investigations/{investigation_id}", name="twinie_investigation", mime_type="application/json",
                      description="One saved investigation record (read-only).")(self._read_investigation_resource)
        self.prompt(name="investigate_industrial_failure", title="Investigate an Industrial Failure",
                    description="Guide an evidence-based failure investigation over registered Twinie telemetry, graph, SCM, identification and estimation artifacts.")(self._investigate_industrial_failure)
        self.prompt(name="investigate_causal_effect", title="Investigate a Causal Effect",
                    description="End-to-end workflow for one treatment -> outcome question on a dataset, preserving every assumption and abstention.")(self._investigate_causal_effect)
        self.prompt(name="review_investigation_comparison", title="Compare Two Investigations",
                    description="Compare two saved investigations without over-claiming differences.")(self._review_investigation_comparison)

    @property
    def service(self) -> TwinieService:
        if self._service is None:
            from twinie.application.service import TwinieService

            self._service = TwinieService(self._data_dir)
        return self._service

    @property
    def session_registry(self) -> SessionRegistry:
        """The service's registry (kept for compatibility with Twinie callers and tests)."""
        return self.service.registry

    # ------------------------------------------------------------------ telemetry
    def _load_telemetry(self, source: Literal["csv", "simulator"], path: StrictStr | None = None,
                        sample_count: StrictInt | None = None, seed: StrictInt | None = None,
                        time_column: StrictStr | None = None, timezone: StrictStr = "UTC",
                        generic: StrictBool = False) -> dict[str, Any]:
        if source == "csv":
            if path is None or not path:
                raise ToolError("path is required when source is 'csv'.")
            if sample_count is not None or seed is not None:
                raise ToolError("sample_count and seed are only valid when source is 'simulator'.")
            with _tool_errors():
                meta = self.service.load_csv_path(path, time_column, timezone, generic)
        elif source == "simulator":
            if time_column is not None or generic:
                raise ToolError("time_column and generic are only valid when source is 'csv'.")
            if path is not None:
                raise ToolError("path is only valid when source is 'csv'.")
            with _tool_errors():
                meta = self.service.load_simulator(sample_count, seed)
        else:
            raise ToolError("source must be either 'csv' or 'simulator'.")
        return {k: meta[k] for k in ("dataset_id", "row_count", "columns", "dtypes", "dataset_fingerprint")}

    def _load_factory_scenario(self, seed: StrictInt | None = None) -> dict[str, Any]:
        with _tool_errors():
            meta = self.service.load_factory_scenario(seed)
        return {k: meta[k] for k in ("dataset_id", "label", "row_count", "columns", "dataset_fingerprint", "synthetic", "scenario")}

    def _generate_hypotheses(self, dataset_id: StrictStr, report_id: StrictStr, outcome: StrictStr,
                             identification_id: StrictStr | None = None, estimate_id: StrictStr | None = None) -> dict[str, Any]:
        with _tool_errors():
            return self.service.hypotheses(dataset_id, report_id, outcome, identification_id, estimate_id)

    def _list_datasets(self) -> dict[str, Any]:
        return {"datasets": self.service.list_datasets()}

    def _describe_dataset(self, dataset_id: StrictStr) -> dict[str, Any]:
        with _tool_errors():
            return self.service.describe_dataset(dataset_id)

    def _create_window(self, dataset_id: StrictStr, start: StrictInt, end: StrictInt,
                       label: StrictStr | None = None) -> dict[str, Any]:
        with _tool_errors():
            return self.service.create_window(dataset_id, start, end, label)

    def _simulate_intervention(self, dataset_id: StrictStr, control_variable: StrictStr, intervention_value: StrictFloat,
                               sample_count: StrictInt | None = None, seed: StrictInt | None = None) -> dict[str, Any]:
        with _tool_errors():
            return self.service.simulate_intervention(dataset_id, control_variable, intervention_value, sample_count, seed)

    def _assess_data_quality(self, dataset_id: StrictStr, min_observations: StrictInt | None = None,
                             constant_window: StrictInt | None = None, stale_repeat_threshold: StrictInt | None = None,
                             max_example_indices: StrictInt | None = None) -> dict[str, Any]:
        with _tool_errors():
            return self.service.assess_quality(
                dataset_id, min_observations=min_observations, constant_window=constant_window,
                stale_repeat_threshold=stale_repeat_threshold, max_example_indices=max_example_indices)

    def _assess_regime_shift(self, dataset_id: StrictStr, reference_start: StrictInt, reference_end: StrictInt,
                             current_start: StrictInt, current_end: StrictInt, columns: list[StrictStr] | None = None,
                             min_observations: StrictInt | None = None, mean_shift_threshold: StrictFloat | None = None,
                             std_change_threshold: StrictFloat | None = None, ks_stat_threshold: StrictFloat | None = None,
                             correlation_change_threshold: StrictFloat | None = None) -> dict[str, Any]:
        with _tool_errors():
            return self.service.assess_regime(
                dataset_id, reference_start, reference_end, current_start, current_end, columns=columns,
                min_observations=min_observations, mean_shift_threshold=mean_shift_threshold,
                std_change_threshold=std_change_threshold, ks_stat_threshold=ks_stat_threshold,
                correlation_change_threshold=correlation_change_threshold)

    # ------------------------------------------------------------------ discovery
    def _recommend_discovery_config(self, dataset_id: StrictStr, setpoints_exogenous_confirmed: StrictBool = False,
                                    treatment: StrictStr | None = None, outcome: StrictStr | None = None) -> dict[str, Any]:
        with _tool_errors():
            return self.service.route(dataset_id, setpoints_exogenous_confirmed, treatment, outcome)

    def _get_routing_decision(self, decision_id: StrictStr) -> dict[str, Any]:
        with _tool_errors():
            return self.service.get_routing_decision(decision_id)

    def _list_routing_decisions(self, dataset_id: StrictStr | None = None, limit: StrictInt = 50) -> dict[str, Any]:
        with _tool_errors():
            return {"decisions": self.service.list_routing_decisions(dataset_id, limit)}

    def _accept_routing_decision(self, decision_id: StrictStr,
                                 acknowledge_setpoint_exogeneity: StrictBool = False) -> dict[str, Any]:
        with _tool_errors():
            return self.service.accept_routing_decision(decision_id, acknowledge_setpoint_exogeneity)

    def _discover_causal_graph(
        self, dataset_id: StrictStr, algorithm: Literal["fci", "pc"] | None = None,
        ci_test: Literal["kci", "fisherz", "fisherz_power"] | None = None, alpha: StrictFloat | None = None,
        max_samples: StrictInt | None = None, seed: StrictInt | None = None,
        enforce_setpoint_tiers: StrictBool | None = None, min_failure_events: StrictInt | None = None,
        subsampling_strategy: Literal["uniform_random"] | None = None,
        min_detectable_effect: StrictFloat | None = None, effective_sample_size: StrictBool | None = None,
        acknowledge_setpoint_exogeneity: StrictBool = False, routing_decision_id: StrictStr | None = None,
        known_boundary_positions: list[StrictInt] | None = None,
    ) -> dict[str, Any]:
        config = {"algorithm": algorithm, "ci_test": ci_test, "alpha": alpha, "max_samples": max_samples,
                  "seed": seed, "enforce_setpoint_tiers": enforce_setpoint_tiers,
                  "min_failure_events": min_failure_events, "subsampling_strategy": subsampling_strategy,
                  "min_detectable_effect": min_detectable_effect, "effective_sample_size": effective_sample_size}
        with _route_discovery_stdout_to_stderr(), _tool_errors():
            return self.service.discover(dataset_id, config, acknowledge_setpoint_exogeneity, routing_decision_id,
                                         known_boundary_positions=known_boundary_positions)

    def _run_investigation(
        self, dataset_id: StrictStr, treatment: StrictStr, outcome: StrictStr,
        routing_decision_id: StrictStr | None = None, setpoints_exogenous_confirmed: StrictBool = False,
        target_value: StrictFloat | None = None, baseline_value: StrictFloat | None = None,
        single_regime_confirmed: StrictBool = False, temporal_continuity_confirmed: StrictBool = False,
        diagnostic_controls: list[StrictStr] | None = None, diagnostic_windows: list[dict[str, Any]] | None = None,
        title: StrictStr | None = None,
    ) -> dict[str, Any]:
        with _route_discovery_stdout_to_stderr(), _tool_errors():
            return self.service.investigate(
                dataset_id, treatment, outcome, routing_decision_id=routing_decision_id,
                setpoints_exogenous_confirmed=setpoints_exogenous_confirmed, target_value=target_value,
                baseline_value=baseline_value, single_regime_confirmed=single_regime_confirmed,
                temporal_continuity_confirmed=temporal_continuity_confirmed, diagnostic_controls=diagnostic_controls,
                diagnostic_windows=diagnostic_windows, title=title)

    def _get_investigation_run(self, run_id: StrictStr) -> dict[str, Any]:
        with _tool_errors():
            return self.service.get_investigation_run(run_id)

    def _start_investigation(
        self, dataset_id: StrictStr, treatment: StrictStr, outcome: StrictStr,
        routing_decision_id: StrictStr | None = None, setpoints_exogenous_confirmed: StrictBool = False,
        target_value: StrictFloat | None = None, baseline_value: StrictFloat | None = None,
        single_regime_confirmed: StrictBool = False, temporal_continuity_confirmed: StrictBool = False,
        diagnostic_controls: list[StrictStr] | None = None, diagnostic_windows: list[dict[str, Any]] | None = None,
        title: StrictStr | None = None,
    ) -> dict[str, Any]:
        with _tool_errors():
            return self.service.start_execution(
                dataset_id, treatment, outcome, routing_decision_id=routing_decision_id,
                output_context=_route_discovery_stdout_to_stderr,
                setpoints_exogenous_confirmed=setpoints_exogenous_confirmed, target_value=target_value,
                baseline_value=baseline_value, single_regime_confirmed=single_regime_confirmed,
                temporal_continuity_confirmed=temporal_continuity_confirmed, diagnostic_controls=diagnostic_controls,
                diagnostic_windows=diagnostic_windows, title=title)

    def _get_execution(self, run_id: StrictStr) -> dict[str, Any]:
        with _tool_errors():
            return self.service.get_execution(run_id)

    def _list_investigation_runs(self, dataset_id: StrictStr | None = None, limit: StrictInt = 50) -> dict[str, Any]:
        with _tool_errors():
            return {"runs": self.service.list_investigation_runs(dataset_id, limit)}

    # Kept for in-process callers of the Phase 3 helper name.
    def _run_discovery(self, dataset_id: str, config: Any, regime_label: str | None = None) -> dict[str, Any]:
        from dataclasses import asdict

        with _route_discovery_stdout_to_stderr(), _tool_errors():
            return self.service.discover(dataset_id, asdict(config), acknowledge_setpoint_exogeneity=True)

    def _get_discovery_report(self, report_id: StrictStr) -> dict[str, Any]:
        with _tool_errors():
            return self.service.get_report(report_id)

    # ------------------------------------------------------------------ SCM, identification, estimation
    def _build_partial_scm(self, dataset_id: StrictStr, report_id: StrictStr, dataset_version: StrictStr | None = None,
                           assumed_exogenous_roots: list[StrictStr] | None = None) -> dict[str, Any]:
        with _tool_errors():
            return self.service.build_model(dataset_id, report_id, dataset_version, assumed_exogenous_roots)

    def _identify_intervention(self, dataset_id: StrictStr, report_id: StrictStr, model_id: StrictStr,
                               treatment: StrictStr, outcome: StrictStr) -> dict[str, Any]:
        with _tool_errors():
            return self.service.identify(dataset_id, report_id, model_id, treatment, outcome)

    def _estimate_causal_effect(self, dataset_id: StrictStr, report_id: StrictStr, model_id: StrictStr,
                                identification_id: StrictStr, target_value: StrictFloat,
                                baseline_value: StrictFloat | None = None, single_regime_confirmed: StrictBool = False,
                                temporal_continuity_confirmed: StrictBool = False) -> dict[str, Any]:
        with _tool_errors():
            return self.service.estimate(dataset_id, report_id, model_id, identification_id, target_value,
                                         baseline_value, single_regime_confirmed, temporal_continuity_confirmed)

    # ------------------------------------------------------------------ investigations
    def _fit_counterfactual(self, estimate_id: StrictStr, reference_row: StrictInt,
                            assumptions_confirmed: StrictBool = False) -> dict[str, Any]:
        with _tool_errors():
            return self.service.fit_counterfactual(estimate_id, reference_row, assumptions_confirmed)

    def _get_counterfactual(self, counterfactual_id: StrictStr) -> dict[str, Any]:
        with _tool_errors():
            return self.service.get_counterfactual(counterfactual_id)

    def _save_investigation(self, title: StrictStr, dataset_id: StrictStr, report_id: StrictStr, model_id: StrictStr,
                            identification_id: StrictStr, estimate_id: StrictStr | None = None,
                            notes: StrictStr | None = None) -> dict[str, Any]:
        with _tool_errors():
            return self.service.save_investigation(title, dataset_id, report_id, model_id, identification_id,
                                                   estimate_id, notes)

    def _get_investigation(self, investigation_id: StrictStr) -> dict[str, Any]:
        with _tool_errors():
            return self.service.get_investigation(investigation_id)

    def _list_investigations(self, q: StrictStr | None = None) -> dict[str, Any]:
        with _tool_errors():
            return {"investigations": self.service.list_investigations(q)}

    def _compare_investigations(self, investigation_a: StrictStr, investigation_b: StrictStr) -> dict[str, Any]:
        with _tool_errors():
            return self.service.compare_investigations(investigation_a, investigation_b)

    # ------------------------------------------------------------------ dataset context
    def _set_dataset_specification(self, dataset_id: StrictStr, specification: dict[str, Any]) -> dict[str, Any]:
        with _tool_errors():
            return self.service.context.attach_specification(dataset_id, specification)

    def _get_dataset_capabilities(self, dataset_id: StrictStr) -> dict[str, Any]:
        with _tool_errors():
            return self.service.context.assess(dataset_id)

    def _ingest_events(self, dataset_id: StrictStr, events: list[dict[str, Any]], source: StrictStr,
                       timezone: StrictStr | None = None) -> dict[str, Any]:
        with _tool_errors():
            return self.service.context.ingest_events(dataset_id, events, source, timezone)

    def _align_events(self, dataset_id: StrictStr, event_set_id: StrictStr) -> dict[str, Any]:
        with _tool_errors():
            return self.service.context.align_events(dataset_id, event_set_id)

    def _create_graph_snapshot(self, dataset_id: StrictStr, report_id: StrictStr, label: StrictStr | None = None,
                               investigation_id: StrictStr | None = None) -> dict[str, Any]:
        with _tool_errors():
            return self.service.context.create_snapshot(dataset_id, report_id, label, investigation_id)

    def _compute_snapshot_stability(self, snapshot_id: StrictStr, seeds: list[StrictInt] | None = None) -> dict[str, Any]:
        with _tool_errors():
            return self.service.context.compute_stability(snapshot_id, seeds)

    def _list_graph_snapshots(self, dataset_id: StrictStr) -> dict[str, Any]:
        with _tool_errors():
            return {"snapshots": self.service.context.list_snapshots(dataset_id)}

    def _compare_graph_snapshots(self, baseline_id: StrictStr, other_id: StrictStr) -> dict[str, Any]:
        with _tool_errors():
            return self.service.context.compare(baseline_id, other_id)

    def _recommend_intervention(self, dataset_id: StrictStr, treatment: StrictStr, outcome: StrictStr,
                                candidates: list[StrictFloat], goal: dict[str, Any],
                                constraints: dict[str, Any] | None = None, identification_id: StrictStr | None = None,
                                baseline_value: StrictFloat | None = None, single_regime_confirmed: StrictBool = False,
                                temporal_continuity_confirmed: StrictBool = False) -> dict[str, Any]:
        with _tool_errors():
            return self.service.context.recommend(dataset_id, treatment, outcome, candidates, goal, constraints,
                                                  identification_id, baseline_value, single_regime_confirmed,
                                                  temporal_continuity_confirmed)

    def _get_recommendation(self, recommendation_id: StrictStr) -> dict[str, Any]:
        with _tool_errors():
            return self.service.context.get_recommendation(recommendation_id)

    # ------------------------------------------------------------------ causal memory
    def _search_causal_memory(self, treatment: StrictStr | None = None, outcome: StrictStr | None = None,
                              variables: list[StrictStr] | None = None, status: StrictStr | None = None,
                              dataset_id: StrictStr | None = None, limit: StrictInt = 20) -> dict[str, Any]:
        with _tool_errors():
            return self.service.memory_search(treatment, outcome, variables, status, dataset_id, limit)

    def _get_causal_claim(self, claim_id: StrictStr, dataset_id: StrictStr | None = None) -> dict[str, Any]:
        with _tool_errors():
            return self.service.memory_claim(claim_id, dataset_id)

    def _list_memory_contradictions(self) -> dict[str, Any]:
        with _tool_errors():
            return {"contradictions": self.service.memory_contradictions()}

    def _review_causal_claim(self, claim_id: StrictStr, status: Literal["superseded", "invalidated"],
                             reason: StrictStr) -> dict[str, Any]:
        with _tool_errors():
            return self.service.review_claim(claim_id, status, reason)

    # ------------------------------------------------------------------ resources
    def _read_graph_resource(self, dataset_id: StrictStr, report_id: StrictStr, model_id: StrictStr) -> str:
        from twinie.application.service import ServiceError

        try:
            payload = self.service.graph(dataset_id, report_id, model_id)
        except ServiceError as exc:
            raise ResourceError(str(exc)) from exc
        return json.dumps(payload, allow_nan=False, separators=(",", ":"))

    def _read_investigations_resource(self) -> str:
        return json.dumps(self._list_investigations(), allow_nan=False, separators=(",", ":"))

    def _read_investigation_resource(self, investigation_id: StrictStr) -> str:
        from twinie.application.service import ServiceError

        try:
            return json.dumps(self.service.get_investigation(investigation_id), allow_nan=False, separators=(",", ":"))
        except ServiceError as exc:
            raise ResourceError(str(exc)) from exc

    # ------------------------------------------------------------------ prompts
    def _investigate_industrial_failure(self, dataset_id: StrictStr, report_id: StrictStr,
                                        model_id: StrictStr) -> dict[str, str]:
        """Render a disciplined investigation workflow without invoking tools."""
        graph_uri = GRAPH_URI.format(dataset_id=dataset_id, report_id=report_id, model_id=model_id)
        return {"role": "user", "content": f"""Investigate the reported industrial failure using these registered Twinie artifacts:
- dataset_id: {dataset_id}
- report_id: {report_id}
- model_id: {model_id}

Preserve this dataset/report/model lineage. Do not silently substitute artifact IDs. The core tools are `load_telemetry`, `assess_data_quality`, `assess_regime_shift`, `discover_causal_graph`, `build_partial_scm`, `identify_intervention`, and `estimate_causal_effect`; `save_investigation` records the result. Use the supplied artifacts by default; load new telemetry or rerun discovery only if explicitly requested, and clearly track any resulting new IDs.

Investigation workflow:
1. First call `assess_data_quality` with dataset_id `{dataset_id}`. Report its actual status and issues; qualify later conclusions if data quality is poor.
2. Assess regime stability with `assess_regime_shift` using explicit, zero-based half-open row windows `[start, end)`. Never invent window boundaries. If reference and current boundaries are not already supplied, ask the user for them before calling the tool.
3. Read the graph resource at `{graph_uri}`. Use its existing report and partial SCM serializations, including provenance and the discovery configuration.
4. If the matching SCM is unavailable and the user wants it built, use `build_partial_scm` with the supplied dataset_id and report_id, then continue only with the returned model_id and its matching lineage.
5. Choose treatment and outcome only when the available report/SCM variables and investigation context support them. If the choice is unclear, ask the user. Call `identify_intervention` with dataset_id `{dataset_id}`, report_id `{report_id}`, model_id `{model_id}`, and the selected treatment and outcome.
6. Preserve the identifier's exact status and explanation. Request `estimate_causal_effect` only after an `IDENTIFIED` result, using its returned identification_id and the same dataset/report/model IDs.
7. Do not invent target or baseline values. Ask for a supported target_value when it is not provided or justified. Keep `single_regime_confirmed` and `temporal_continuity_confirmed` false unless the regime analysis and other evidence justify explicitly confirming them.
8. Offer `save_investigation` so the result can be reopened and compared later.

{_SAFETY_RULES}

Present findings, assumptions, uncertainty, limitations, unsupported conclusions, and practical next investigative steps. Distinguish observed evidence from hypotheses."""}

    def _investigate_causal_effect(self, dataset_id: StrictStr, treatment: StrictStr, outcome: StrictStr) -> dict[str, str]:
        """Step-by-step workflow for one causal question."""
        return {"role": "user", "content": f"""Answer the causal question "what happens to `{outcome}` if `{treatment}` is set to a value?" using Twinie on dataset_id `{dataset_id}`.

1. `describe_dataset` and `assess_data_quality`. Stop and report if quality is FAIL.
2. Ask for an operating window if regimes may differ. Use `assess_regime_shift` and `create_window` only with boundaries supplied by the user or an authorized source; never invent them.
3. Call `run_investigation` for `{treatment}` -> `{outcome}` with setpoints_exogenous_confirmed=false unless the user explicitly confirmed that assumption. This first call normally returns needs_acceptance and a routing decision. Show its rationale, rejected candidates, assumptions and limitations.
4. Ask the user whether to accept that exact routing decision. Only after explicit acceptance, call `accept_routing_decision` with its decision_id. Set acknowledge_setpoint_exogeneity=true only if the user explicitly confirmed setpoint exogeneity and the selected configuration needs it. Never accept a route or confirm an assumption on the user's behalf.
5. Ask for target and baseline values within the observed treatment range and for the single-regime and temporal-continuity confirmations. Set single_regime_confirmed and temporal_continuity_confirmed only when the user actually confirms them. Rerun `run_investigation` with the accepted routing_decision_id and only the confirmed inputs. For long work, `start_investigation` runs the same workflow; poll `get_execution` for real stage progress, then read `get_investigation_run` with the returned run_id.
6. Report the actual identification status, adjustment set, estimate and interval if one exists, every abstention and failure, assumptions, limitations and known_caveats. Explain what evidence could reduce uncertainty. Do not turn an abstention into an effect claim.
7. The direct `discover_causal_graph`, `build_partial_scm`, `identify_intervention` and `estimate_causal_effect` tools are for advanced step-by-step analysis; use the accepted unified workflow for this question.

{_SAFETY_RULES}"""}

    def _review_investigation_comparison(self, investigation_a: StrictStr, investigation_b: StrictStr) -> dict[str, str]:
        """Guide a careful comparison of two saved investigations."""
        return {"role": "user", "content": f"""Compare saved investigations `{investigation_a}` and `{investigation_b}`.

1. Call `compare_investigations` with both ids. If either record's integrity is not "ok", say so first: the file was modified after it was saved.
2. Explain whether they ask the same question on the same data and model, and which configuration settings, graph edges or endpoint marks differ.
3. Compare identification status and adjustment sets before estimates. If one abstained, say why (use `get_investigation` for its reasoning); do not fill the gap with the other's number.
4. Compare estimates only as reported, with both intervals. Twinie performs no statistical test of the difference: do not call a difference significant, and note that different data, windows or assumptions make estimates not directly comparable.

{_SAFETY_RULES}"""}


TwinieServer = TwinieServer


def create_server(data_dir: Path | None = None) -> TwinieServer:
    """Construct a Twinie MCP server without starting its transport."""
    return TwinieServer(data_dir)


def main() -> None:
    """Run the Twinie MCP server over stdio."""
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    server = create_server()
    server.session_registry  # noqa: B018 - load native scientific dependencies before the stdio loop starts
    from twinie.engine.discovery.engine import CausalDiscoveryEngine as _DiscoveryEngine  # noqa: F401

    server.run(transport="stdio")


if __name__ == "__main__":
    main()
