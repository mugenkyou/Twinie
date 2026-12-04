"""Dataset specification: what the user declares about a dataset, and what Twinie can do with it.

A specification is a declaration, not evidence. Roles, exogeneity and controllability come only from what the
user states here; variable names are never used to infer them. A capability assessment says what the engine
can and cannot run given the declaration. It is not a statement that any causal question is identifiable.
"""
from __future__ import annotations

import re
from typing import Any, Literal, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from twinie.engine.telemetry.schema import OBSERVABLE_COLUMNS

Role = Literal["observed", "outcome", "candidate_treatment", "controllable", "ignored"]
_ID = r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$"
SPEC_VERSION = 1


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VariableSpec(_Strict):
    id: str = Field(pattern=_ID)
    description: str = Field(min_length=1, max_length=200)
    dtype: Literal["continuous", "binary", "categorical", "count"] = "continuous"
    unit: Optional[str] = Field(default=None, min_length=1, max_length=32)
    roles: list[Role] = Field(default_factory=lambda: ["observed"], min_length=1)
    minimum: Optional[float] = None  # physical bounds, in `unit`
    maximum: Optional[float] = None

    @model_validator(mode="after")
    def _consistent(self) -> "VariableSpec":
        roles = set(self.roles)
        if len(roles) != len(self.roles):
            raise ValueError(f"{self.id}: roles must not repeat.")
        if "ignored" in roles and len(roles) > 1:
            raise ValueError(f"{self.id}: 'ignored' cannot be combined with another role.")
        if roles & {"outcome", "candidate_treatment", "controllable"} and "observed" not in roles:
            raise ValueError(f"{self.id}: outcome, candidate_treatment and controllable variables must also be 'observed'.")
        if "controllable" in roles and (self.minimum is None or self.maximum is None):
            raise ValueError(f"{self.id}: a controllable variable needs physical minimum and maximum.")
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError(f"{self.id}: minimum exceeds maximum.")
        if self.dtype == "categorical" and (self.minimum is not None or self.maximum is not None):
            raise ValueError(f"{self.id}: categorical variables cannot have numeric bounds.")
        return self


class TimeSpec(_Strict):
    """Either a time column, or a row clock (`start` plus `cadence_seconds`) for data without one."""
    time_column: Optional[str] = Field(default=None, pattern=_ID)
    start: Optional[str] = None  # ISO-8601; row i is at start + i * cadence_seconds
    timezone: str = "UTC"  # applied to naive timestamps only
    cadence_seconds: Optional[float] = Field(default=None, gt=0)
    clock_uncertainty_seconds: float = Field(default=0.0, ge=0)

    @field_validator("timezone")
    @classmethod
    def _zone(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown timezone {v!r}") from exc
        return v

    @model_validator(mode="after")
    def _clock(self) -> "TimeSpec":
        if self.time_column is None and (self.start is None or self.cadence_seconds is None):
            raise ValueError("declare a time_column, or both start and cadence_seconds for a row clock.")
        if self.start is not None:
            try:
                pd.Timestamp(self.start)
            except (ValueError, TypeError) as exc:
                raise ValueError(f"start is not a valid timestamp: {self.start!r}") from exc
        return self


class BackgroundItem(_Strict):
    """Prior knowledge, kept with its source so a graph can show where each constraint came from."""
    kind: Literal["exogenous", "no_edge", "precedes"]
    variables: list[str] = Field(min_length=1, max_length=2)
    source: str = Field(min_length=1, max_length=200)  # who or what asserts this
    confirmed_by: Optional[str] = Field(default=None, min_length=1, max_length=80)  # a person, never inferred

    @model_validator(mode="after")
    def _arity(self) -> "BackgroundItem":
        if (self.kind == "exogenous") != (len(self.variables) == 1):
            raise ValueError("'exogenous' takes one variable; 'no_edge' and 'precedes' take two.")
        return self


class DatasetSpec(_Strict):
    name: str = Field(min_length=1, max_length=80)
    variables: list[VariableSpec] = Field(min_length=1, max_length=200)
    time: Optional[TimeSpec] = None
    missing_policy: Literal["reject", "report"] = "reject"  # Twinie never imputes
    background: list[BackgroundItem] = Field(default_factory=list, max_length=100)
    assumptions: list[str] = Field(default_factory=list, max_length=50)  # user-confirmed, free text

    @model_validator(mode="after")
    def _refs(self) -> "DatasetSpec":
        ids = [v.id for v in self.variables]
        if len(ids) != len(set(ids)):
            raise ValueError("variable ids must be unique.")
        unknown = sorted({n for b in self.background for n in b.variables} - set(ids))
        if unknown:
            raise ValueError(f"background knowledge names undeclared variables: {unknown}.")
        return self

    def with_role(self, role: str) -> list[str]:
        return [v.id for v in self.variables if role in v.roles]


def check_against_frame(spec: DatasetSpec, data: pd.DataFrame, time_axis: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Compare a specification with real data. Returns {errors, warnings}; errors make the spec unusable."""
    errors: list[str] = []
    warnings: list[str] = []
    cols = [str(c) for c in data.columns]
    declared = {v.id: v for v in spec.variables}
    missing_cols = sorted(set(declared) - set(cols))
    if missing_cols:
        errors.append(f"declared variables not in the data: {missing_cols}.")
    undeclared = sorted(set(cols) - set(declared))
    if undeclared:
        warnings.append(f"data columns with no declaration (treated as undeclared, never as inferred roles): {undeclared}.")
    for vid, v in declared.items():
        if vid not in data.columns:
            continue
        col = data[vid]
        n_missing = int(col.isna().sum())
        if n_missing:
            (errors if spec.missing_policy == "reject" else warnings).append(
                f"{vid}: {n_missing} missing value(s) (policy '{spec.missing_policy}'; no imputation is applied).")
        if v.dtype != "categorical" and not pd.api.types.is_numeric_dtype(col):
            errors.append(f"{vid}: declared {v.dtype} but the column is not numeric.")
            continue
        if v.dtype == "binary" and not set(col.dropna().unique()) <= {0, 1}:
            errors.append(f"{vid}: declared binary but contains values other than 0 and 1.")
        if v.dtype == "count" and (col.dropna() < 0).any():
            errors.append(f"{vid}: declared count but contains negative values.")
        if v.dtype in ("continuous", "count"):
            for bound, bad in (("minimum", col < v.minimum if v.minimum is not None else None),
                               ("maximum", col > v.maximum if v.maximum is not None else None)):
                if bad is not None and int(bad.sum()):
                    errors.append(f"{vid}: {int(bad.sum())} value(s) violate the declared physical {bound}.")
    if spec.time is not None and spec.time.time_column is not None and (time_axis or {}).get("source_column") != spec.time.time_column:
        errors.append(f"time_column {spec.time.time_column!r} was not given when the data was loaded (load it with that time "
                      "column), or declare a row clock (start and cadence_seconds) instead.")
    return {"errors": errors, "warnings": warnings}


def _cap(status: str, *reasons: str) -> dict[str, Any]:
    return {"status": status, "reasons": list(reasons)}


def assess_capabilities(spec: Optional[DatasetSpec], columns: list[str], schema_kind: str = "factory") -> dict[str, Any]:
    """What Twinie can and cannot do with this dataset. Advisory: SUPPORTED means runnable, not identifiable."""
    # a generic dataset (explicit opt-in at load) runs through the same engine with its own column set
    engine_ready = schema_kind == "generic" or (set(OBSERVABLE_COLUMNS) <= set(columns) and set(columns) <= set(OBSERVABLE_COLUMNS))
    schema_reason = ("the discovery, monitoring and estimation engine currently accepts only the factory telemetry "
                     f"schema {list(OBSERVABLE_COLUMNS)} unless the dataset is loaded with the explicit generic option.")
    caps: dict[str, Any] = {}
    caps["discovery"] = _cap("SUPPORTED") if engine_ready else _cap("UNSUPPORTED", schema_reason)
    if spec is None:
        for op in ("identification", "estimation", "intervention_recommendation", "event_alignment"):
            caps[op] = _cap("UNSUPPORTED", "no dataset specification: roles, bounds and the time axis are undeclared.")
        return {"capabilities": caps, "advisory": ["Attach a specification to declare roles, bounds and time."]}
    outcomes, treatments = spec.with_role("outcome"), spec.with_role("candidate_treatment")
    for op in ("identification", "estimation"):
        if not engine_ready:
            caps[op] = _cap("UNSUPPORTED", schema_reason)
        elif not outcomes or not treatments:
            caps[op] = _cap("UNSUPPORTED", "declare at least one outcome and one candidate_treatment variable.")
        else:
            caps[op] = _cap("REQUIRES_EVIDENCE", "runnable, but identifiability depends on the discovered graph; "
                            "Twinie abstains when it cannot be established.")
    controllable = spec.with_role("controllable")
    if not controllable:
        caps["intervention_recommendation"] = _cap("UNSUPPORTED", "no controllable variable (with physical bounds) declared.")
    else:
        caps["intervention_recommendation"] = _cap(
            "REQUIRES_EVIDENCE", "needs an identified, estimated effect of a controllable variable; never executed by Twinie.")
    caps["event_alignment"] = (_cap("SUPPORTED") if spec.time is not None
                               else _cap("UNSUPPORTED", "no time axis declared; events cannot be placed on the telemetry."))
    exo = [b for b in spec.background if b.kind == "exogenous" and b.confirmed_by]
    advisory = [f"{len(spec.background)} background item(s) declared; {len(exo)} exogeneity claim(s) confirmed by a named person."]
    unconfirmed = [b.variables[0] for b in spec.background if b.kind == "exogenous" and not b.confirmed_by]
    if unconfirmed:
        advisory.append(f"exogeneity of {unconfirmed} is declared but not confirmed by anyone; Twinie will not rely on it.")
    advisory.append("Roles were taken only from the declaration, not inferred from variable names.")
    return {"capabilities": caps, "advisory": advisory}
