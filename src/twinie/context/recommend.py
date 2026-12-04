"""Candidate screening and selection for intervention recommendations.

Twinie never executes an intervention and never recommends one whose effect is not identified. Three tiers:

  IDENTIFIED      the effect passed Twinie's identification gate and was estimated; a candidate must meet the goal
                  at the conservative end of its interval.
  SIMULATOR_ONLY  a simulation experiment on the synthetic factory. A finding about the simulator, not a plant.
  UNSUPPORTED     everything else, including effects that are only model-based. Twinie declines.

Excluded by design: ranking candidates from a fitted DAG treated as causal. A discovered graph is not an
identified effect, so that tier would recommend on assumptions the identification gate exists to check.
"""
from __future__ import annotations

import math
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

MAX_CANDIDATES = 5
SIM_METRIC = {"temperature": "mean_temperature", "failure": "failure_rate", "vibration": "mean_vibration",
              "pressure": "mean_pressure", "machine_load": "mean_machine_load"}
POLICY = ("Twinie does not execute interventions. This is investigative guidance: a person must review the "
          "assumptions and limits below and approve it, and Twinie cannot verify who approves or that it is safe.")


class Goal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    direction: Literal["increase", "decrease"]
    min_change: float = Field(gt=0, allow_inf_nan=False)  # smallest change in the outcome that is worth acting on


class Constraints(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allowed_direction: Literal["increase", "decrease", "either"] = "either"
    max_step: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)  # largest change from the baseline
    cost_per_unit: float = Field(default=1.0, gt=0, allow_inf_nan=False)  # relative effort; not money or safety risk
    reversible: Optional[bool] = None  # stated by the requester; Twinie does not know


def screen(candidate: float, baseline: float, c: Constraints, lo: Optional[float], hi: Optional[float]) -> list[str]:
    """Reasons a candidate is not allowed, before any effect is looked at. Empty means allowed."""
    why = []
    if lo is not None and candidate < lo or hi is not None and candidate > hi:
        why.append(f"outside the declared physical bounds [{lo}, {hi}].")
    step = candidate - baseline
    if c.max_step is not None and abs(step) > c.max_step:
        why.append(f"step {abs(step):.4g} exceeds the allowed maximum {c.max_step:.4g}.")
    if (c.allowed_direction == "increase" and step < 0) or (c.allowed_direction == "decrease" and step > 0):
        why.append(f"moves {'down' if step < 0 else 'up'} but only '{c.allowed_direction}' is allowed.")
    if step == 0:
        why.append("equals the baseline; nothing would change.")
    return why


def meets(goal: Goal, effect: float, lower: Optional[float], upper: Optional[float]) -> str:
    """'conservative' if the whole interval satisfies the goal, 'point_only' if just the estimate does, else 'no'."""
    sign = -1.0 if goal.direction == "decrease" else 1.0
    edge = upper if goal.direction == "decrease" else lower  # the interval end closest to doing nothing
    if edge is not None and sign * edge >= goal.min_change:
        return "conservative"
    return "point_only" if sign * effect >= goal.min_change else "no"


def select(rows: list[dict[str, Any]], baseline: float, accept: tuple[str, ...]) -> Optional[dict[str, Any]]:
    """Smallest-step candidate among those whose evidence level is accepted (one variable, so effort ranks by step)."""
    ok = [r for r in rows if r.get("meets_goal") in accept]
    return min(ok, key=lambda r: (abs(r["candidate"] - baseline), r["candidate"])) if ok else None


def finite(values: list[float]) -> None:
    if not values or len(values) > MAX_CANDIDATES or any(not math.isfinite(v) for v in values) or len(set(values)) != len(values):
        raise ValueError(f"candidates must be 1 to {MAX_CANDIDATES} distinct finite numbers.")
