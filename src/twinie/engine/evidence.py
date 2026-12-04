"""Evidence labels assigned by the method producing the result."""

from enum import StrEnum


class EvidenceClass(StrEnum):
    OBSERVATIONALLY_IDENTIFIED = "OBSERVATIONALLY_IDENTIFIED"
    MODEL_BASED_COUNTERFACTUAL = "MODEL_BASED_COUNTERFACTUAL"
    SIMULATOR_ONLY = "SIMULATOR_ONLY"
    UNSUPPORTED_EFFECT = "UNSUPPORTED_EFFECT"
