"""The shipped guided scenario. Telemetry only: ground truth lives in twinie/evaluation/oracle and is never read here."""
from __future__ import annotations

import hashlib
import io
import json
from importlib import resources
from typing import Any

import pandas as pd

SCENARIO_ID = "factory_cooling_failure"


def _file(name: str):
    return resources.files("twinie").joinpath("scenarios", SCENARIO_ID, name)


def scenario_metadata() -> dict[str, Any]:
    return json.loads(_file("scenario.json").read_text(encoding="utf-8"))


def load_canonical_frame() -> pd.DataFrame:
    """The pre-generated telemetry, verified against the hash recorded when the simulator generated it."""
    raw = _file("telemetry.csv").read_bytes()
    meta = scenario_metadata()
    if hashlib.sha256(raw).hexdigest() != meta["csv_sha256"]:
        raise RuntimeError("Shipped scenario telemetry does not match its recorded hash; regenerate it with "
                           "scripts/generate_factory_scenario.py.")
    frame = pd.read_csv(io.BytesIO(raw))
    frame.index.name = "timestamp"  # the simulator names its row index; keep the loaded frame identical to a fresh run
    return frame
