"""Explicit engineer-declared DAGs and compatibility validation.

Declarations record provenance and domain assumptions (`origin = "ENGINEER_DECLARED"`).
They are kept strictly separate from discovered PAG/CPDAG graphs and never establish
observational causal identification on their own.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any, Literal

import numpy as np
import pandas as pd

from twinie.context.spec import DatasetSpec
from twinie.engine.causal_model.builder import compute_dataset_fingerprint

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$")
EngineerGraphOrigin = Literal["ENGINEER_DECLARED"]


def _require_identifier(value: object, label: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError(f"{label} must be a stable identifier using letters, digits, '_', '.', or '-'.")
    return value


def _require_text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{label} must be a non-empty string without surrounding whitespace.")
    return value


def _ordered_tuple(value: object, label: str) -> tuple[Any, ...]:
    if isinstance(value, (str, bytes, bytearray, Mapping)) or not isinstance(value, Sequence):
        raise TypeError(f"{label} must be an ordered sequence (for example, a list or tuple).")
    return tuple(value)


@dataclass(frozen=True)
class EngineerDeclaredEdge:
    """One explicit directed edge; endpoint-mark graphs are not accepted here."""

    source: str
    target: str

    def __post_init__(self) -> None:
        _require_identifier(self.source, "edge source")
        _require_identifier(self.target, "edge target")

    def to_dict(self) -> dict[str, str]:
        return {"source": self.source, "target": self.target}


@dataclass(frozen=True)
class EngineerDeclaredDAG:
    """Immutable, provenance-bearing engineering assumption about a directed DAG."""

    graph_id: str
    version: str
    dataset_id: str
    variables: tuple[str, ...]
    edges: tuple[EngineerDeclaredEdge, ...]
    dataset_fingerprint: str
    spec_id: str
    spec_version: int
    author: str
    source_reference: str
    declared_at: datetime
    assumptions: tuple[str, ...]
    origin: EngineerGraphOrigin = field(default="ENGINEER_DECLARED", init=False)

    def __post_init__(self) -> None:
        _require_identifier(self.graph_id, "graph_id")
        _require_text(self.version, "version")
        _require_text(self.dataset_id, "dataset_id")
        _require_text(self.spec_id, "spec_id")
        if isinstance(self.spec_version, bool) or not isinstance(self.spec_version, int) or self.spec_version < 1:
            raise ValueError("spec_version must be a positive integer.")
        _require_text(self.author, "author")
        _require_text(self.source_reference, "source_reference")
        if not isinstance(self.dataset_fingerprint, str) or re.fullmatch(r"[0-9a-f]{64}", self.dataset_fingerprint) is None:
            raise ValueError("dataset_fingerprint must be a lowercase SHA-256 hex digest.")

        variables = _ordered_tuple(self.variables, "variables")
        if not variables:
            raise ValueError("variables must contain at least one variable identifier.")
        for v in variables:
            _require_identifier(v, "variable identifier")
        if len(set(variables)) != len(variables):
            raise ValueError("variables must not contain duplicate identifiers.")

        edges = tuple(self.edges)
        if any(not isinstance(edge, EngineerDeclaredEdge) for edge in edges):
            raise TypeError("edges must contain EngineerDeclaredEdge values.")
        pairs = [(edge.source, edge.target) for edge in edges]
        if len(set(pairs)) != len(pairs):
            raise ValueError("edges must not contain duplicates.")
        var_set = set(variables)
        for edge in edges:
            if edge.source == edge.target:
                raise ValueError(f"Self-loops are not allowed ({edge.source!r}).")
            if edge.source not in var_set or edge.target not in var_set:
                raise ValueError(f"Edge {edge.source!r} -> {edge.target!r} references an undeclared variable.")
        self._validate_acyclic(variables, edges)

        assumptions = _ordered_tuple(self.assumptions, "assumptions")
        if not assumptions:
            raise ValueError("assumptions must explicitly list at least one assumption.")
        for item in assumptions:
            _require_text(item, "assumption")

        if not isinstance(self.declared_at, datetime) or self.declared_at.utcoffset() is None:
            raise ValueError("declared_at must be a timezone-aware datetime.")

        object.__setattr__(self, "variables", variables)
        object.__setattr__(self, "edges", tuple(sorted(edges, key=lambda e: (e.source, e.target))))
        object.__setattr__(self, "assumptions", assumptions)
        object.__setattr__(self, "declared_at", self.declared_at.astimezone(timezone.utc))

    @staticmethod
    def _validate_acyclic(variables: tuple[str, ...], edges: tuple[EngineerDeclaredEdge, ...]) -> None:
        indegree = {v: 0 for v in variables}
        children: dict[str, list[str]] = {v: [] for v in variables}
        for edge in edges:
            children[edge.source].append(edge.target)
            indegree[edge.target] += 1
        ready = [v for v in variables if indegree[v] == 0]
        visited = 0
        while ready:
            node = ready.pop()
            visited += 1
            for child in children[node]:
                indegree[child] -= 1
                if indegree[child] == 0:
                    ready.append(child)
        if visited != len(variables):
            raise ValueError("edges must form an acyclic directed graph.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "graph_id": self.graph_id,
            "version": self.version,
            "origin": self.origin,
            "dataset_id": self.dataset_id,
            "variables": list(self.variables),
            "edges": [edge.to_dict() for edge in self.edges],
            "dataset_fingerprint": self.dataset_fingerprint,
            "spec_id": self.spec_id,
            "spec_version": self.spec_version,
            "author": self.author,
            "source_reference": self.source_reference,
            "declared_at": self.declared_at.isoformat(),
            "assumptions": list(self.assumptions),
        }

    @property
    def graph_fingerprint(self) -> str:
        encoded = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "EngineerDeclaredDAG":
        return cls(
            graph_id=payload["graph_id"],
            version=payload["version"],
            dataset_id=payload["dataset_id"],
            variables=tuple(payload["variables"]),
            edges=tuple(EngineerDeclaredEdge(e["source"], e["target"]) for e in payload["edges"]),
            dataset_fingerprint=payload["dataset_fingerprint"],
            spec_id=payload["spec_id"],
            spec_version=int(payload["spec_version"]),
            author=payload["author"],
            source_reference=payload["source_reference"],
            declared_at=datetime.fromisoformat(payload["declared_at"]),
            assumptions=tuple(payload["assumptions"]),
        )


@dataclass(frozen=True)
class CompatibilityIssue:
    code: str
    message: str
    variable: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "variable": self.variable, "details": dict(self.details)}


@dataclass(frozen=True)
class CompatibilityReport:
    compatible: bool
    dataset_id: str | None
    graph_id: str | None
    checked_variables: tuple[str, ...]
    issues: tuple[CompatibilityIssue, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "compatible": self.compatible,
            "dataset_id": self.dataset_id,
            "graph_id": self.graph_id,
            "checked_variables": list(self.checked_variables),
            "issues": [item.to_dict() for item in self.issues],
        }


def validate_engineer_dag_compatibility(
    graph: EngineerDeclaredDAG,
    *,
    dataset_id: str,
    data: pd.DataFrame,
    spec: DatasetSpec,
    spec_id: str,
    spec_version: int,
    treatment: str | None = None,
    outcome: str | None = None,
) -> CompatibilityReport:
    """Validate declaration lineage, Twinie DatasetSpec roles/bounds, and observed values."""
    issues: list[CompatibilityIssue] = []

    def add(code: str, message: str, variable: str | None = None, **details: Any) -> None:
        issues.append(CompatibilityIssue(code, message, variable, details))

    try:
        actual_fingerprint = compute_dataset_fingerprint(data)
    except (TypeError, ValueError) as exc:
        add("dataset_fingerprint_unavailable", "Dataset contents could not be fingerprinted.", error_type=type(exc).__name__)
    else:
        if actual_fingerprint != graph.dataset_fingerprint:
            add("dataset_fingerprint_mismatch", "Dataset contents do not match the declaration fingerprint.",
                expected=graph.dataset_fingerprint, actual=actual_fingerprint)

    if graph.spec_id != spec_id:
        add("specification_id_mismatch", "Dataset specification ID does not match the declaration.",
            expected=graph.spec_id, actual=spec_id)
    if graph.spec_version != spec_version:
        add("specification_version_mismatch", "Dataset specification version does not match the declaration.",
            expected=graph.spec_version, actual=spec_version)

    declared = {v.id: v for v in spec.variables}
    columns = set(data.columns)
    col_names = list(data.columns)
    for name in graph.variables:
        var = declared.get(name)
        if var is None:
            add("variable_not_in_specification", "Graph variable is not declared by the dataset specification.", name)
        if name not in columns:
            add("variable_missing_from_data", "Graph variable is not present in the observed dataset.", name)
        elif col_names.count(name) > 1:
            add("duplicate_data_column", "Graph variable has duplicate DataFrame columns.", name)
        if var is None:
            continue
        roles = set(var.roles)
        if "observed" not in roles:
            add("variable_not_observed", "Graph variables must have the 'observed' role.", name)
        if "ignored" in roles:
            add("variable_ignored", "Ignored variables cannot be used by the declared graph.", name)
        if var.dtype not in {"continuous", "binary"}:
            add("unsupported_variable_type", "Only continuous and binary variables are supported by fitted-DAG mechanisms.",
                name, dtype=var.dtype)
        if name not in columns or col_names.count(name) > 1:
            continue
        series = data[name]
        if pd.api.types.is_bool_dtype(series.dtype) or not pd.api.types.is_numeric_dtype(series.dtype):
            add("variable_not_numeric", "Variable must use a numeric, non-boolean dtype; values are not coerced.",
                name, dtype=str(series.dtype))
            continue
        if bool(series.isna().any()):
            add("null_values", "Variable contains missing values; values are not imputed.", name,
                count=int(series.isna().sum()))
            continue
        values = series.to_numpy(dtype=np.float64, copy=False)
        finite = np.isfinite(values)
        if not finite.all():
            add("non_finite_values", "Variable contains non-finite values.", name, count=int((~finite).sum()))
            continue
        if var.dtype == "binary" and not np.isin(values, (0.0, 1.0)).all():
            add("invalid_binary_values", "Binary variables must contain only 0 or 1.", name)
            continue
        if var.minimum is not None and np.any(values < var.minimum):
            add("below_declared_minimum", "Observed values fall below declared minimum.", name, minimum=var.minimum)
        if var.maximum is not None and np.any(values > var.maximum):
            add("above_declared_maximum", "Observed values exceed declared maximum.", name, maximum=var.maximum)

    for selected, valid_roles, label in (
        (treatment, {"candidate_treatment", "controllable"}, "treatment"),
        (outcome, {"outcome"}, "outcome"),
    ):
        if selected is None:
            continue
        if selected not in graph.variables:
            add(f"{label}_not_in_graph", f"Selected {label} must be included in the declared graph.", selected)
        var = declared.get(selected)
        if var is None:
            add(f"{label}_not_in_specification", f"Selected {label} is not declared by the dataset specification.", selected)
            continue
        if not (set(var.roles) & valid_roles):
            add(f"{label}_role_missing", f"Selected {label} lacks the required role ({sorted(valid_roles)}).", selected)

    return CompatibilityReport(
        compatible=not issues,
        dataset_id=dataset_id,
        graph_id=graph.graph_id,
        checked_variables=graph.variables,
        issues=tuple(issues),
    )
