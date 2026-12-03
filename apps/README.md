# apps/

| App | Path |
|---|---|
| HTTP API (FastAPI) | `api/twinie_api/` |
| Dashboard (React + TypeScript + Vite) | `web/` |

The API and the MCP server (`src/twinie/integrations/mcp/`) are thin adapters over one application service,
`src/twinie/application/service.py` (`TwinieService`). Neither holds causal logic of its own, and
`tests/test_application.py` asserts that they return identical results.

Install, run and test commands are in the repository [README](../README.md). API docs while running:
http://127.0.0.1:8000/docs. Configuration: `../.env.example` and `web/.env.example`.

## Persistence

Saved investigations, investigation runs, execution records, routing decisions, replay experiments and causal memory
are files under `$TWINIE_DATA_DIR` (default `data/` in a checkout). Point the API and the MCP server at the same
directory to share them. Loaded datasets and their discovery reports, models, identifications and estimates are held
in memory and are lost when the process restarts.

## Browser tests

`npx playwright test` starts the API with `TWINIE_DATA_DIR=apps/web/test-results/e2e-data` unless a server is already
on port 8000, and drives the installed Chrome (`channel: "chrome"`). Product screenshots are not part of the normal
run; `TWINIE_SHOWCASE=1 npx playwright test e2e/showcase.spec.ts` regenerates `docs/screenshots/`.
