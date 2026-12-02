# memory/ — planned, not implemented

No code here yet, and no `__init__.py`.

Goal: a causal knowledge ledger that records what was concluded, from which dataset, under which assumptions, and when that conclusion was superseded.

| Planned module | Purpose |
|---|---|
| `ledger/` | Append-only record of discovery reports, SCMs, identifications and estimates |
| `provenance/` | Links each claim to `dataset_id` / fingerprint / `report_id` / `model_id` (the lineage IDs that `integrations/mcp/session.py` already issues) |
| `temporal/` | Validity intervals per regime |
| `conflicts/` | Flags contradictory claims (for example an edge found in one regime and absent in another) and never overwrites them silently |
| `retrieval/` | Look up earlier conclusions for a variable pair or regime |
| `schemas/` | Typed records (pydantic, already a dependency) |

Design reference: Edgelore (MIT, `refrence/edgelore`). It uses fact nodes with a closed state machine (`tentative / accepted / conflict / superseded / rejected`), mandatory provenance on every write, and conflict flagging instead of overwrite. Twinie will reimplement these ideas in Python. No Edgelore code or Node.js runtime will be included.
