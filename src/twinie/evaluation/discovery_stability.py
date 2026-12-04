"""Resampling stability of discovery on a fixed dataset (a diagnostic, separate from the discovery result).

Re-runs discovery on the same window with different subsampling seeds and reports how often each adjacency and
each edge state recurs. Frequencies are empirical recurrence counts under row subsampling: they are NOT causal
probabilities, are not calibrated, and do not account for temporal dependence. Needs no ground truth.
"""
from __future__ import annotations

import itertools
import statistics
from dataclasses import replace
from typing import Any

import pandas as pd

from twinie.engine.discovery import CausalDiscoveryEngine, DiscoveryConfig

from twinie.engine.discovery.stability import NOTE, _mean_jaccard, window_stability  # noqa: F401


def regime_stability(
    data: pd.DataFrame, boundary: int, config: DiscoveryConfig | None = None,
    seeds: tuple[int, ...] = (100, 101, 102, 103, 104),
) -> dict[str, Any]:
    """Stability within the pre- and post-boundary windows, kept separate so regimes are never mixed."""
    if not 0 < boundary < len(data):
        raise ValueError("boundary must lie strictly inside the data.")
    return {
        "boundary": boundary,
        "pre": window_stability(data.iloc[:boundary], config, seeds, "pre"),
        "post": window_stability(data.iloc[boundary:], config, seeds, "post"),
    }
