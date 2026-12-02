"""Structural Causal Model (SCM) representation, identification, and estimation package."""

from __future__ import annotations

from twinie.engine.causal_model.builder import SCMBuilder, compute_dataset_fingerprint
from twinie.engine.estimation.estimator import (
    CausalEffectEstimate,
    CausalEffectEstimator,
    EffectEstimatorConfig,
)
from twinie.engine.identification.identifier import (
    InterventionIdentificationResult,
    InterventionIdentifier,
    is_valid_adjustment_set,
)
from twinie.engine.causal_model.models import (
    AncestralSpec,
    DataProvenance,
    DiscoveryMetadata,
    ObservationalSummary,
    PartialSCM,
    VariableModel,
)

__all__ = [
    "AncestralSpec",
    "CausalEffectEstimate",
    "CausalEffectEstimator",
    "DataProvenance",
    "DiscoveryMetadata",
    "EffectEstimatorConfig",
    "InterventionIdentificationResult",
    "InterventionIdentifier",
    "ObservationalSummary",
    "PartialSCM",
    "SCMBuilder",
    "VariableModel",
    "compute_dataset_fingerprint",
    "is_valid_adjustment_set",
]
