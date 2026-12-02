# memory/ — causal memory ledger (Phase 4)

| File | Purpose |
|---|---|
| `models.py` | Typed pydantic records: `Evidence`, `ClaimReview`, `Claim`, `Contradiction`, `RegimeComparison`, `MemoryContext` |
| `ledger.py` | `CausalMemory`: write-once evidence and review storage (reuses `InvestigationStore`), sync from saved investigations, retrieval, advisory context |
| `reasoning.py` | Pure rules: effect direction, regime compatibility, contradiction classification, claim replay |

Design, data model and limitations: `docs/architecture/PHASE4_CAUSAL_MEMORY.md`.
Design reference: Edgelore (MIT): closed status set, mandatory provenance, conflicts flagged instead of overwritten. No Edgelore code is included.
