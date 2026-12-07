"""Standalone causal discovery engine for Twinie observable telemetry."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

import numpy as np
import pandas as pd
from causallearn.graph.Endpoint import Endpoint
from causallearn.graph.GraphNode import GraphNode
from causallearn.search.ConstraintBased.FCI import fci
from causallearn.search.ConstraintBased.PC import pc
from causallearn.utils.PCUtils.BackgroundKnowledge import BackgroundKnowledge

from twinie.engine.discovery import ci_tests
from twinie.engine.discovery.config import SETPOINT_COLUMNS, DiscoveryConfig
from twinie.engine.discovery.windows import assess_row_window_boundaries
from twinie.engine.discovery.models import (
    DiscoveredEdge,
    DiscoveryReport,
    EdgeOrientation,
    EndpointMark,
    direction_status,
    format_edge_notation,
)
from twinie.engine.telemetry.schema import OBSERVABLE_COLUMNS, OperatingLimitsConfig
from twinie.engine.monitoring.data_quality import DataQualityConfig, TelemetryQualityMonitor

DISCOVERY_COLUMNS: tuple[str, ...] = OBSERVABLE_COLUMNS
CONTINUOUS_DISCOVERY_COLUMNS: tuple[str, ...] = tuple(
    col for col in OBSERVABLE_COLUMNS if col != "failure"
)

def _map_endpoint(ep: Endpoint) -> EndpointMark:
    """Convert a causal-learn Endpoint enum instance to EndpointMark."""
    if ep == Endpoint.TAIL:
        return "TAIL"
    if ep == Endpoint.ARROW:
        return "ARROW"
    if ep == Endpoint.CIRCLE:
        return "CIRCLE"
    raise ValueError(f"Unsupported causal-learn endpoint: {ep!r}.")


def map_causal_learn_edge(edge: Any) -> DiscoveredEdge:
    """Convert a causal-learn Edge into a DiscoveredEdge preserving both endpoints."""
    node1 = edge.get_node1().get_name()
    node2 = edge.get_node2().get_name()
    ep1 = _map_endpoint(edge.get_endpoint1())
    ep2 = _map_endpoint(edge.get_endpoint2())

    # Normalize ARROW--TAIL / ARROW--CIRCLE so directed/partially-directed edges read A --> B or A o-> B
    if ep1 == "ARROW" and ep2 in ("TAIL", "CIRCLE"):
        source, target, source_ep, target_ep = node2, node1, ep2, ep1
    elif ep1 == "CIRCLE" and ep2 == "TAIL":
        source, target, source_ep, target_ep = node2, node1, ep2, ep1
    else:
        source, target, source_ep, target_ep = node1, node2, ep1, ep2

    return DiscoveredEdge(
        source=source,
        target=target,
        source_endpoint=source_ep,
        target_endpoint=target_ep,
        notation=format_edge_notation(source, target, source_ep, target_ep),
    )


def _build_setpoint_background_knowledge(variables: tuple[str, ...], exogenous: tuple[str, ...] = ()) -> BackgroundKnowledge:
    """Forbid incoming edges into the exogenous variables (the factory setpoints unless others are named)."""
    bk = BackgroundKnowledge()
    nodes = {name: GraphNode(name) for name in variables}
    for setpoint in exogenous or SETPOINT_COLUMNS:
        if setpoint not in nodes:
            continue
        for other in variables:
            if other != setpoint:
                bk.add_forbidden_by_node(nodes[other], nodes[setpoint])
    return bk


def _unbounded_operating_limits() -> OperatingLimitsConfig:
    """Return unbounded operating limits so discovery validates finiteness without range clipping."""
    neg_inf = float("-inf")
    pos_inf = float("inf")
    return OperatingLimitsConfig(
        load_min=neg_inf,
        load_max=pos_inf,
        coolant_flow_min=neg_inf,
        coolant_flow_max=pos_inf,
        temperature_min=neg_inf,
        temperature_max=pos_inf,
        vibration_min=neg_inf,
        vibration_max=pos_inf,
        pressure_min=neg_inf,
        pressure_max=pos_inf,
    )


class CausalDiscoveryEngine:
    """Independent causal discovery engine producing PAG/CPDAG reports from telemetry."""

    def __init__(self, config: DiscoveryConfig | None = None, columns: Sequence[str] | None = None,
                 exogenous: Sequence[str] = ()) -> None:
        """`columns` names a non-factory dataset's variables (leave it out for the factory telemetry schema);
        `exogenous` is the user-confirmed exogenous set that replaces the factory setpoints when tiers are on."""
        self.config = config if config is not None else DiscoveryConfig()
        self._exogenous = tuple(exogenous)
        if self._exogenous and not self.config.enforce_setpoint_tiers:
            raise ValueError("exogenous variables only apply with enforce_setpoint_tiers=True.")
        self._factory = columns is None
        self._columns: tuple[str, ...] = DISCOVERY_COLUMNS if columns is None else tuple(columns)
        if not self._factory and len(self._columns) < 3:
            raise ValueError("a non-factory dataset needs at least 3 variables for discovery.")
        self._quality_monitor = TelemetryQualityMonitor(
            DataQualityConfig(
                operating_limits=_unbounded_operating_limits(),
                required_columns=self._columns,
                min_observations=20,
            )
        )

    def _binary_columns(self, data: pd.DataFrame) -> tuple[str, ...]:
        """0/1 columns. The factory's is fixed ('failure'); otherwise decided from the data, never from a name."""
        if self._factory:
            return ("failure",)
        return tuple(c for c in self._columns
                     if pd.api.types.is_integer_dtype(data[c].dtype) or pd.api.types.is_bool_dtype(data[c].dtype)
                     if set(pd.unique(data[c])) <= {0, 1, True, False})

    def _validate_input(self, data: pd.DataFrame) -> None:
        """Validate observable telemetry schema and value integrity without mutating data."""
        if not isinstance(data, pd.DataFrame):
            raise TypeError("data must be a pandas DataFrame.")

        unexpected = [str(col) for col in data.columns if col not in self._columns]
        if unexpected:
            raise ValueError(
                f"Unexpected columns in discovery input (ground-truth or unknown fields "
                f"are not permitted): {unexpected}."
            )

        quality = self._quality_monitor.assess(data)
        if quality.has_failures:
            details = "; ".join(issue.message for issue in quality.issues if issue.severity == "FAIL")
            raise ValueError(f"Telemetry failed data-quality validation: {details}")

    def _select_variables(self, binary: tuple[str, ...]) -> tuple[str, ...]:
        """Select variables appropriate for the configured CI test."""
        if self.config.ci_test == "fisherz":
            return tuple(c for c in self._columns if c not in binary)
        return self._columns

    def _subsample(self, data: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
        """Deterministically subsample rows without replacement when exceeding max_samples."""
        if len(data) <= self.config.max_samples:
            return data, False
        rng = np.random.default_rng(self.config.seed)
        chosen = np.sort(
            rng.choice(len(data), size=self.config.max_samples, replace=False)
        )
        return data.iloc[chosen], True

    def _power_settings(self) -> dict[str, Any]:
        if self.config.ci_test != ci_tests.FISHERZ_POWER:
            return {}
        return {"min_detectable_effect": float(self.config.min_detectable_effect),
                "effective_sample_size": self.config.effective_sample_size}

    def _build_assumptions_and_limitations(
        self, variables: tuple[str, ...], subsampled: bool, binary: tuple[str, ...] = ("failure",)
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        names = ", ".join(f"'{b}'" for b in binary)  # the factory's binary column is 'failure': its texts are unchanged
        isare = "is" if len(binary) == 1 else "are"
        no_binary = not binary
        assumptions: list[str] = [
            "Caller supplied a homogeneous single-regime observation window.",
        ]
        if self.config.algorithm == "fci":
            assumptions.append(
                "No causal sufficiency assumed; PAG permits latent confounding and uncertain orientations."
            )
        else:
            assumptions.append(
                "PC comparison baseline assumes causal sufficiency (no unmeasured confounders)."
            )
        if self.config.ci_test == "fisherz":
            assumptions.append(
                "Fisher-Z assumes linear-Gaussian relationships"
                + ("." if no_binary else f"; binary {names} {isare} excluded.")
            )
        elif self.config.ci_test == ci_tests.FISHERZ_POWER:
            assumptions.append(
                "Power-aware Fisher-Z tests linear partial correlation"
                + ("" if no_binary else f" (binary {names} as 0/1, a linear-probability approximation)")
                + f"; independence is accepted only when a standardised partial coefficient of "
                f"{self.config.min_detectable_effect} was detectable with 80% power, otherwise the edge is kept."
            )
        else:
            assumptions.append(
                "KCI is non-parametric over continuous/numeric variables"
                + ("." if no_binary else f"; binary {names} {isare} encoded as numeric 0/1.")
            )
        if self.config.enforce_setpoint_tiers and self._exogenous:
            assumptions.append(
                f"Background knowledge forbids incoming edges into {', '.join(self._exogenous)}: these variables "
                "were declared exogenous in the dataset specification (no observed or latent causes)."
            )
        elif self.config.enforce_setpoint_tiers:
            assumptions.append(
                "Background knowledge forbids incoming edges into machine_load_setpoint and coolant_setpoint: "
                "setpoints are exogenous (no observed or latent causes)."
            )

        limitations: list[str] = [
            ("Temporal dependence may remain because multiple sampled rows can belong to the same coolant-setpoint plateau."
             if self._factory else
             "Temporal dependence may remain because neighbouring rows are not independent samples."),
            "Finite-sample conditional independence tests are subject to Type I/II errors.",
            "No automatic regime detection or regime splitting is performed by discovery.",
            "Discovered edges represent ancestral/PAG relationships under assumptions, not verified industrial physical mechanisms.",
        ]
        if self.config.ci_test == "kci" and any(b in variables for b in binary):
            if self._factory:
                limitations.append(
                    "Binary 'failure' (0/1) is processed through KCI's default numeric kernel rather than a dedicated categorical kernel, which may lose calibration when failure events are rare."
                )
            else:
                limitations.append(
                    f"Binary {names} (0/1) {'is' if len(binary) == 1 else 'are'} processed through KCI's default numeric kernel "
                    "rather than a dedicated categorical kernel, which may lose calibration when one class is rare."
                )
        if self.config.ci_test == "fisherz" and binary:
            limitations.append(
                f"Reduced variable set: binary {names} {'was' if len(binary) == 1 else 'were'} excluded for Fisher-Z linear-Gaussian comparison."
            )
        if self.config.ci_test == ci_tests.FISHERZ_POWER:
            limitations.append(
                "Edges kept because no test was powered to remove them are reported like any other edge; they "
                "widen the PAG (more abstention), and some are not true adjacencies."
            )
            if self.config.effective_sample_size and subsampled:
                limitations.append(
                    "Effective-sample-size correction was computed on subsampled rows; it assumes rows are in time order."
                )
        if subsampled:
            limitations.append(
                f"Input was subsampled to {self.config.max_samples} rows via {self.config.subsampling_strategy}."
            )
        return tuple(assumptions), tuple(limitations)

    def discover(
        self, data: pd.DataFrame, regime_label: str | None = None,
        known_boundary_positions: Sequence[int] | None = None,
    ) -> DiscoveryReport:
        """Discover, then attach boundary evidence for caller-supplied known regime boundaries.

        Positions are row offsets into ``data`` (transitions between rows, 0..len). Evidence is provenance only:
        it never changes the discovered graph or the report's limitations (the SCM derives from them), and a window that crosses no supplied boundary is not proven
        homogeneous. Omitting the positions leaves the assessment "unavailable".
        """
        evidence = assess_row_window_boundaries(len(data), boundary_positions=known_boundary_positions)
        report = self._discover(data, regime_label)
        if not evidence.assessment_available:
            return report
        return replace(report, boundary_evidence=evidence)

    def _discover(
        self, data: pd.DataFrame, regime_label: str | None = None
    ) -> DiscoveryReport:
        """Run causal discovery on validated observable telemetry.

        Note: When ``enforce_setpoint_tiers=True``, ``causal-learn`` 0.1.4.8 may
        print background-knowledge orientation messages directly to stdout.
        """
        self._validate_input(data)

        n_rows_input = int(len(data))
        binary = self._binary_columns(data)
        variables = self._select_variables(binary)
        missing_exo = [c for c in self._exogenous if c not in variables]
        if missing_exo:
            raise ValueError(f"exogenous variables are not among the discovery variables: {missing_exo}.")
        sampled_df, subsampled = self._subsample(data)
        n_rows_used = int(len(sampled_df))

        assumptions, limitations = self._build_assumptions_and_limitations(
            variables, subsampled, binary
        )

        # Require sufficient observations for conditioning sets
        min_required = max(len(variables) + 2, 20)
        if n_rows_used < min_required:
            return DiscoveryReport(
                status="INSUFFICIENT_DATA",
                algorithm=self.config.algorithm,
                ci_test=self.config.ci_test,
                alpha=self.config.alpha,
                n_rows_input=n_rows_input,
                n_rows_used=n_rows_used,
                variables=variables,
                edges=(),
                sampling_strategy=self.config.subsampling_strategy,
                subsampled=subsampled,
                regime_label=regime_label,
                enforce_setpoint_tiers=self.config.enforce_setpoint_tiers,
            exogenous_variables=self._exogenous,
                assumptions=assumptions,
                limitations=limitations,
            **self._power_settings(),
                reason=f"Insufficient observations ({n_rows_used} < {min_required}).",
            )

        for bin_col in (b for b in binary if b in variables):
            failure_vals = sampled_df[bin_col].to_numpy(dtype=np.int64, copy=False)
            n_pos = int(np.sum(failure_vals == 1))
            n_neg = int(np.sum(failure_vals == 0))
            if (
                n_pos < self.config.min_failure_events
                or n_neg < self.config.min_failure_events
            ):
                return DiscoveryReport(
                    status="INSUFFICIENT_DATA",
                    algorithm=self.config.algorithm,
                    ci_test=self.config.ci_test,
                    alpha=self.config.alpha,
                    n_rows_input=n_rows_input,
                    n_rows_used=n_rows_used,
                    variables=variables,
                    edges=(),
                    sampling_strategy=self.config.subsampling_strategy,
                    subsampled=subsampled,
                    regime_label=regime_label,
                    enforce_setpoint_tiers=self.config.enforce_setpoint_tiers,
            exogenous_variables=self._exogenous,
                    assumptions=assumptions,
                    limitations=limitations,
            **self._power_settings(),
                    reason=(
                        f"Insufficient {bin_col} class balance for KCI: positive={n_pos}, "
                        f"negative={n_neg}, required>={self.config.min_failure_events}."
                    ),
                )

        matrix = sampled_df.loc[:, list(variables)].to_numpy(dtype=np.float64, copy=True)
        node_names = list(variables)
        bk = (
            _build_setpoint_background_knowledge(variables, self._exogenous)
            if self.config.enforce_setpoint_tiers
            else None
        )

        test_kwargs: dict[str, Any] = {}
        if self.config.ci_test == ci_tests.FISHERZ_POWER:
            test_kwargs = dict(significance=self.config.alpha,
                               min_detectable_effect=self.config.min_detectable_effect,
                               effective_sample_size=self.config.effective_sample_size)
        mapped_edges = self._search(matrix, node_names, bk, test_kwargs)
        observational_edges: tuple[DiscoveredEdge, ...] | None = None
        if bk is not None:
            # Same data, same test, no background knowledge: marks that differ were supplied, not learned.
            observational_edges = self._search(matrix, node_names, None, test_kwargs)
        edge_orientations = _edge_orientations(mapped_edges, observational_edges)

        return DiscoveryReport(
            status="SUCCESS",
            algorithm=self.config.algorithm,
            ci_test=self.config.ci_test,
            alpha=self.config.alpha,
            n_rows_input=n_rows_input,
            n_rows_used=n_rows_used,
            variables=variables,
            edges=mapped_edges,
            sampling_strategy=self.config.subsampling_strategy,
            subsampled=subsampled,
            regime_label=regime_label,
            enforce_setpoint_tiers=self.config.enforce_setpoint_tiers,
            exogenous_variables=self._exogenous,
            assumptions=assumptions,
            limitations=limitations,
            **self._power_settings(),
            reason=None,
            edge_orientations=edge_orientations,
            observational_edges=observational_edges,
        )

    def _search(self, matrix: np.ndarray, node_names: list[str], bk: BackgroundKnowledge | None,
                test_kwargs: dict[str, Any]) -> tuple[DiscoveredEdge, ...]:
        if self.config.algorithm == "fci":
            _, raw_edges = fci(
                matrix,
                independence_test_method=self.config.ci_test,
                alpha=self.config.alpha,
                background_knowledge=bk,
                verbose=False,
                show_progress=False,
                node_names=node_names,
                **test_kwargs,
            )
        else:
            cg = pc(
                matrix,
                alpha=self.config.alpha,
                indep_test=self.config.ci_test,
                background_knowledge=bk,
                verbose=False,
                show_progress=False,
                node_names=node_names,
            )
            raw_edges = cg.G.get_graph_edges()
        return tuple(sorted((map_causal_learn_edge(e) for e in raw_edges),
                            key=lambda item: (item.source, item.target, item.notation)))


def _marks_by_node(edge: DiscoveredEdge) -> dict[str, EndpointMark]:
    return {edge.source: edge.source_endpoint, edge.target: edge.target_endpoint}


def _edge_orientations(edges: tuple[DiscoveredEdge, ...],
                       observational: tuple[DiscoveredEdge, ...] | None) -> tuple[EdgeOrientation, ...]:
    """Label every edge's direction status and where its marks came from (see EdgeOrientation)."""
    obs_by_pair = {frozenset((e.source, e.target)): _marks_by_node(e) for e in observational or ()}
    out = []
    for e in edges:
        status = direction_status(e.source_endpoint, e.target_endpoint)
        differing: tuple[str, ...] = ()
        if observational is not None:
            ref = obs_by_pair.get(frozenset((e.source, e.target)))
            mine = _marks_by_node(e)
            # An edge absent from the observational run (skeleton changed) counts as fully supplied.
            differing = tuple(n for n in (e.source, e.target) if ref is None or ref[n] != mine[n])
        if differing:
            source = "background_knowledge"
        elif status == "undirected":
            source = "unresolved"
        else:
            source = "observational"
        out.append(EdgeOrientation(e.source, e.target, status, source,
                                   tuple("source" if n == e.source else "target" for n in differing)))
    return tuple(out)

