---
description: Local development commands for contributors: API, web app, MCP server, simulator and benchmarks.
---
# Development

All commands run from the repository root unless stated. Windows PowerShell shown.

## Layout

| Path | Contents |
|---|---|
| `src/twinie/` | Python engine, application service, MCP server, evaluation harness |
| `apps/api/twinie_api/` | FastAPI adapter and the Gemini Copilot |
| `apps/web/` | React + Vite + TypeScript dashboard |
| `packages/mcp/` | npm launcher `twinie-mcp` (Node) |
| `packages/twinie-mcp/` | Python distribution that installs the `twinie-mcp` command |
| `scripts/` | Scenario generator, benchmark and evaluation scripts |
| `config/` | Simulator parameters |
| `results/` | Benchmark output files |
| `site/` | This documentation site (independent of the app) |

## Run the pieces

```powershell
# API
.\.venv\Scripts\python.exe -m uvicorn twinie_api.main:app --app-dir apps/api --host 127.0.0.1 --port 8000

# Dashboard (second terminal)
npm run dev:web            # root convenience script; or: cd apps/web; npm run dev

# MCP server from a source checkout (stdio)
.\.venv\Scripts\python.exe -m twinie_mcp   # after: pip install . ./packages/twinie-mcp
```

The MCP server speaks JSON-RPC on stdout and logs to stderr, so run it from an MCP client, not interactively.

## Simulator and dataset

```powershell
.\.venv\Scripts\python.exe scripts/generate_factory_scenario.py --check
```

See [Synthetic dataset](synthetic-dataset.md) to regenerate the canonical file.

## Benchmarks

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe scripts/benchmark_sweep.py            # quick sweep
.\.venv\Scripts\python.exe scripts/benchmark_sweep.py --full     # long; the KCI grid was stopped in the stored run
.\.venv\Scripts\python.exe -m twinie.evaluation.discovery_reliability --seeds 42 43 44 --out results/discovery_reliability.json
```

`scripts/reproduce_validation.sh` regenerates every cited result (about two hours). Then rebuild the figures: `python site/scripts/generate-benchmark-figures.py`.

## Build the dashboard

```powershell
npm run build:web          # tsc -b && vite build, output apps/web/dist
```

## Extending

- **A new discovery configuration:** add it to `DiscoveryConfig` validation (`engine/discovery/config.py`), then to NeuroRoute's candidate list in `intelligence/adaptive.py`. NeuroRoute must be able to cite evidence for it or it will rank by assumptions only.
- **A new MCP tool:** add a method on the service, register it in `TwinieServer.__init__` (`integrations/mcp/server.py`), then run `site/scripts/generate-reference.py` to refresh these docs.
- **A new API route:** add it in `apps/api/twinie_api/main.py` with a model in `schemas.py`; it appears in [REST API](api-reference.md) after regeneration.
- Keep `twinie.evaluation` out of the service and MCP imports; a test enforces it.
