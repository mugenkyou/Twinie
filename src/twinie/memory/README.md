# memory/ — causal memory ledger

| File | Purpose |
|---|---|
| `models.py` | Typed pydantic records: `Evidence`, `ClaimReview`, `Claim`, `Contradiction`, `RegimeComparison`, `MemoryContext` |
| `ledger.py` | `CausalMemory`: write-once evidence and review storage (reuses `InvestigationStore`), sync from saved investigations, retrieval, advisory context |
| `reasoning.py` | Pure rules: effect direction, regime compatibility, contradiction classification, claim replay |

Memory is advisory: it is read after an analysis step and written after a save, and never feeds discovery,
identification or estimation (see `src/twinie/application/service.py`).
Design reference: Edgelore (MIT): closed status set, mandatory provenance, conflicts flagged instead of overwritten. No Edgelore code is included.
