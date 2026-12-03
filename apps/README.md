# apps/

| App | Path | State |
|---|---|---|
| HTTP API (FastAPI) | `api/twinie_api/` | Working |
| Dashboard (React + TypeScript + Vite) | `web/` | Working |

The API and the MCP server (`src/twinie/integrations/mcp/`) are thin adapters over one application service, `src/twinie/application/service.py` (`TwinieService`). Neither holds causal logic of its own, and a test asserts that they return identical results.

Docs:
- `docs/architecture/PHASE3_5_ARCHITECTURE.md`: current architecture, persistence and test report.
- `docs/architecture/PHASE3_ARCHITECTURE.md`: endpoints and routing.
- `docs/architecture/MODEL_IDENTITY.md`.
- `docs/api/MCP.md`: MCP and Claude Desktop setup.

Saved investigations go to `$TWINIE_DATA_DIR/investigations/` (default `twinie/data/`). Point the API and the MCP server at the same directory to share them. Everything else is in memory and is lost on restart.

## Run

From `twinie/`:

```bash
# 1. API (Python env from the main README, plus the api extra)
.venv\Scripts\python -m pip install -e ".[dev,api]"          # macOS/Linux: .venv/bin/python
.venv\Scripts\python -m uvicorn twinie_api.main:app --app-dir apps/api --host 127.0.0.1 --port 8000

# 2. Dashboard (Node 20+), second terminal
cd apps/web
npm install
npm run dev            # http://127.0.0.1:5173, proxies /api to TWINIE_API_URL (default http://127.0.0.1:8000)
```

API docs while running: http://127.0.0.1:8000/docs. Configuration: `../.env.example` and `web/.env.example`.

## Test

```bash
.venv\Scripts\python -m pytest tests/api tests/test_application.py -q   # API, cross-interface (REST vs MCP), real restart
cd apps/web
npm test                                            # component + API-client tests (Vitest, jsdom)
npm run build                                       # type check + production build
npx playwright test                                 # full stack in the installed Chrome; starts both servers if needed
```

The Playwright run starts the API with `TWINIE_DATA_DIR=apps/web/test-results/e2e-data` unless a server is already on port 8000. Product screenshots are not part of the normal run; `TWINIE_SHOWCASE=1 npx playwright test e2e/showcase.spec.ts` regenerates `docs/screenshots/`.
