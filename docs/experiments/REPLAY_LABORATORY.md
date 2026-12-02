# Replay laboratory

`POST /api/experiments` with `mode`:
- **exact**: reads a saved run back and re-verifies its integrity. Nothing is recomputed.
- **reexecute**: recomputes the saved question with the saved accepted configuration on the same dataset. The dataset must still be loaded in the session and its fingerprint must match. Discovery is forced to recompute (the seeded cache is bypassed). The result lists checks (dataset fingerprint, configuration fingerprint, status, discovery edges, estimate within 1e-9) and edge differences. Any difference reported is real.
- **compare**: two saved runs side by side, with comparability warnings (different data, question, workflow, router; incomplete runs; identical configuration fingerprints), accepted-configuration differences and edge differences.

**Ground truth** (skeleton precision/recall, false definite ancestral claims) is computed only when the dataset descends from the simulator, using the existing evaluation scorer. It does not exist for uploaded data, and none is implied there. Effect-size truth is not reported by the lab.

Experiments are saved write-once under `data/experiments/` and listed at `GET /api/experiments`. UI: **Replay lab** in the sidebar.

Limits: sessions are in memory, so re-execution needs the dataset reloaded after an API restart; runs saved before execution records existed can be replayed exactly but not compared by fingerprint.
