---
description: Install and run Twinie locally: API, dashboard and a first investigation.
---
# Installation

## Prerequisites

| Tool | Version | Source |
|---|---|---|
| Python | 3.13 recommended; `requires-python >= 3.11` | `pyproject.toml`, `README.md` |
| Node.js | 22 for the dashboard; 18 or later for the MCP launcher | `README.md`, `packages/mcp/package.json` |

The repository is developed and tested on Windows as well as macOS and Linux. Commands below use Windows PowerShell; on macOS or Linux use `.venv/bin/python`.

## Install and start the API

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt -e ".[dev,api]"
.\.venv\Scripts\python.exe -m uvicorn twinie_api.main:app --app-dir apps/api --host 127.0.0.1 --port 8000
```

Check it:

```powershell
curl http://127.0.0.1:8000/api/health
```

The response has `status`, `service`, `version`, and counts of datasets, investigations and runs. Interactive OpenAPI docs are at <http://127.0.0.1:8000/docs>.

## Start the dashboard

```powershell
cd apps/web
npm ci
npm run dev
```

Open <http://127.0.0.1:5173/>. The Vite dev server proxies `/api` to `http://127.0.0.1:8000` (override with `TWINIE_API_URL`).

## First investigation

The dashboard flow on the `demo-ui` branch is: upload a CSV, set up the investigation, review the NeuroRoute recommendation, accept it, then follow the live execution to the graph and the estimate or abstention. `PROGRESS.md` gives a setting that reproduces the 18-edge graph: baseline end row `5000`, CI test *Power-aware Fisher-Z*, sample budget `5000`, setpoint box ticked, both estimator assumptions ticked.

The app accepts the eight factory column names only; the API has a `generic` upload mode the app does not use. Use `src/twinie/scenarios/factory_cooling_failure/telemetry.csv` as the sample file ([Synthetic dataset](synthetic-dataset.md)).

## Connect an AI agent

See [MCP installation](mcp/installation.md). No API server is needed for MCP.
