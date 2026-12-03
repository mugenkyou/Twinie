# Twinie

Causal intelligence for industrial telemetry. Twinie takes sensor data, checks whether it can be trusted, discovers a causal graph, decides whether a cause-and-effect question is identifiable, and only then estimates an effect. When the evidence is not enough, it abstains and says why.

Twinie is a research prototype. It is validated on synthetic factory data only; its results are not proof of physical mechanisms.

## What it does

One investigation runs a question (treatment → outcome) through eleven stages:

`dataset → quality → regime → routing → discovery → partial SCM → identification → estimation → diagnostics → memory → saved`

- **Data quality and regime checks** stop analysis on unusable or mixed-regime data.
- **Adaptive routing** recommends a discovery configuration with its reasons. Nothing runs until you accept it and confirm the assumptions it needs (for example, that setpoints are exogenous).
- **Causal discovery** (FCI) returns a partial ancestral graph. Circle endpoints are shown as unresolved, never as arrows.
- **Identification and estimation** report an effect only when the graph supports it, with a bootstrap interval and diagnostics.
- **Causal memory** adds advisory context from earlier saved investigations.
- **Execution Studio** shows each stage live (status, measured duration, dependencies, events).
- **Replay lab** replays, re-executes and compares saved runs; ground-truth scores appear only for simulator data.

## Quick start

Requires Python 3.11+ and Node 20+.

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"      # Windows; use .venv/bin/pip on macOS/Linux
.venv/Scripts/python -m uvicorn twinie_api.main:app --app-dir apps/api --host 127.0.0.1 --port 8000

cd apps/web
npm install
npm run dev                                 # http://127.0.0.1:5173
```

In the app: **Telemetry → Load sample data** (or upload a CSV), then **Investigate**.

### CSV format
Columns must be the observable sensor columns the simulator produces (see `apps/web/public/sample-telemetry.csv`). Files with missing required columns or hidden simulator columns are rejected. Upload limit: 25 MB.

## Layout

| Path | Contents |
|---|---|
| `src/twinie/engine/` | simulator, discovery, identification, estimation, diagnostics |
| `src/twinie/application/` | service, unified investigation workflow, execution records |
| `src/twinie/evaluation/` | evaluation and replay lab (never imported by the service) |
| `src/twinie/integrations/mcp/` | MCP server over the same service |
| `packages/twinie-mcp/` | installable `twinie-mcp` launcher for MCP clients |
| `apps/api/` | FastAPI adapter |
| `apps/web/` | React + TypeScript interface (desktop) |
| `docs/` | architecture notes, audit, screenshots |

## MCP server

```bash
.venv/Scripts/pip install ./packages/twinie-mcp   # adds the twinie-mcp command (stdio)
.venv/Scripts/python scripts/mcp_demo.py          # a real MCP client runs one investigation end to end
```

27 tools, a graph resource and three prompts, all calling the same application service as the web app. See
`docs/architecture/MCP_INTEGRATION.md` for the tool list, configuration and what was added.

## Tests

```bash
.venv/Scripts/python -m pytest -q           # backend
cd apps/web && npx vitest run               # frontend unit
cd apps/web && npx playwright test          # end-to-end against the real API
```

## Documentation

- `docs/architecture/MCP_INTEGRATION.md`: MCP package, paired simulation, boundary evidence, artifact checks, evaluation
- `docs/architecture/INVESTIGATION_INTELLIGENCE.md`: execution model, live runs, routing inspector, metrics
- `docs/experiments/REPLAY_LABORATORY.md`: replay modes and ground-truth rules
- `docs/engineering/FULL_APPLICATION_AUDIT.md`: audit of the application

## Limits

- Sessions are in memory; saved investigations, experiments and execution records are files under `data/`.
- Runs are process-local and are reported as interrupted if the API stops mid-run. There is no cancellation.
- Single-user, no authentication, and no CORS headers.
