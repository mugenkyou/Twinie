"""Canonical configuration fingerprints.

A fingerprint is the SHA-256 of canonical JSON (sorted keys, no whitespace, floats via repr, NaN rejected), so
the same configuration always hashes the same. The canonical text is stored next to the hash. Dataset content
fingerprints come from `compute_dataset_fingerprint`, which hashes every row, not a sample.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

FINGERPRINT_VERSION = "config_fp_v1"


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False, default=str)


def configuration_fingerprint(config: dict[str, Any]) -> tuple[str, str]:
    """(sha256 hex, canonical JSON) of the whole analytical configuration."""
    text = canonical_json({"fingerprint_version": FINGERPRINT_VERSION, **config})
    return hashlib.sha256(text.encode("utf-8")).hexdigest(), text
