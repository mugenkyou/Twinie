<p align="center">
  <img src="docs/assets/twinie-logo.png" alt="Twinie logo" width="120" />
</p>

<h1 align="center">Twinie</h1>

<p align="center">
  Turn factory telemetry into a causal investigation with a graph, an effect estimate when supported, and a record of the evidence behind it.
</p>

<p align="center">
  <a href="#quick-start"><img src="https://img.shields.io/badge/Python-3.13-3776AB" alt="Python 3.13" /></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/Node.js-22-339933" alt="Node.js 22" /></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/Runs-locally-0F766E" alt="Runs locally" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-All%20rights%20reserved-475569" alt="License: All rights reserved" /></a>
  <a href="https://github.com/mugenkyou/Twinie/stargazers"><img src="https://img.shields.io/github/stars/mugenkyou/Twinie?style=flat&amp;color=EAB308" alt="GitHub stars" /></a>
</p>

<p align="center">
  <a href="#what-it-does">What it does</a> ·
  <a href="#workflow">Workflow</a> ·
  <a href="#method">Method</a> ·
  <a href="#quick-start">Quick start</a>
</p>

## What it does

- **Investigate a process question.** Explore how a setting such as the coolant setpoint could affect an outcome such as temperature.
- **Trace the evidence.** Review telemetry checks, the causal graph, and the identification decision. Twinie reports an estimate with an interval when supported or explains why it abstained.
- **Explore what-if scenarios.** Compare paired runs in the synthetic factory or fit a model-based counterfactual for a specific observed row.
- **Revisit an investigation.** Follow stages in the dashboard, compare saved runs in Replay lab, or use the same investigation service through REST and MCP.

## Workflow

1. **Load telemetry.** In the dashboard, select **Enter analysis portal** and then **Load sample and investigate** to open the synthetic factory demo.
2. **Choose a question.** Select **Use example question** to investigate how the coolant setpoint affects temperature.
3. **Review the recommendation.** Select **Run investigation**, review the proposed discovery configuration, confirm the assumptions that apply, and select **Accept recommendation and run**.
4. **Inspect the result.** Follow **Live execution**, then review the graph and the estimate or abstention. Open **Replay lab** to revisit or compare saved runs.

![Twinie causal graph showing resolved and unresolved edge endpoints](docs/screenshots/04_causal_graph.png)

## Method

Twinie checks data quality and operating regimes before recommending a discovery configuration. By default, it uses Fast Causal Inference (FCI) with a kernel conditional independence test. The resulting partial ancestral graph retains unresolved endpoints. Twinie applies the generalized adjustment criterion to identify a population contrast, then uses g-computation and bootstrap intervals when the data support that contrast.

For observed-row counterfactuals, Twinie compares linear, hinge, and quadratic response models on held-out data. The prediction and interval are conditional on the selected model and the assumption that the row’s additive disturbance stays fixed. Twinie labels these scenarios separately from observational estimates and paired simulator runs.

## Quick start

Install Python 3.13 and Node.js 22. From the repository root, start the API and dashboard in separate terminals.

**Terminal 1 · API (Windows PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt -e ".[dev,api]"
.\.venv\Scripts\python.exe -m uvicorn twinie_api.main:app --app-dir apps/api --host 127.0.0.1 --port 8000
```

On macOS or Linux, use `.venv/bin/python` in both commands that call the virtual environment.

**Terminal 2 · Dashboard**

```sh
cd apps/web
npm ci
npm run dev
```

Open the [dashboard](http://127.0.0.1:5173/) or the [REST API](http://127.0.0.1:8000/docs).

## Deployment

- **Frontend (Vercel)**: `apps/web` includes [vercel.json](apps/web/vercel.json) with SPA rewrites and reads `VITE_API_BASE_URL`.
- **Backend (Render)**: root [render.yaml](render.yaml) configures `apps/api` with `/api/health`, single-worker `uvicorn`, persistent disk storage (`TWINIE_DATA_DIR`), and `TWINIE_CORS_ORIGINS`.

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for step-by-step Vercel and Render instructions and environment variables.

## MCP server

Launch Twinie's stdio MCP server without cloning the repository (requires Node.js 18+ and Python 3.11+):

```sh
npx -y twinie-mcp
```

Pre-warm the isolated Python runtime before connecting a client:

```sh
npx -y twinie-mcp --setup
```

**Claude Code** (`claude mcp add twinie -- npx -y twinie-mcp` or `.mcp.json`):

```json
{
  "mcpServers": {
    "twinie": {
      "command": "npx",
      "args": ["-y", "twinie-mcp"]
    }
  }
}
```

**Codex** (`codex mcp add twinie -- npx -y twinie-mcp` or `~/.codex/config.toml`):

```toml
[mcp_servers.twinie]
command = "npx"
args = ["-y", "twinie-mcp"]
```

See [packages/mcp/README.md](packages/mcp/README.md) for environment variables (`TWINIE_DATA_DIR`, `TWINIE_PYTHON`, `TWINIE_RUNTIME_DIR`) and [docs/architecture/MCP_INTEGRATION.md](docs/architecture/MCP_INTEGRATION.md) for the tool list.
