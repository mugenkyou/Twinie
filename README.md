<p align="center">
  <img src="docs/assets/twinie-logo.png" alt="Twinie logo" width="132" />
</p>

<h1 align="center">Twinie</h1>

<p align="center">
  <b>Causal intelligence for industrial telemetry, built to abstain when the evidence is not enough.</b>
</p>

<p align="center">
  Twinie investigates industrial telemetry through causal discovery, competing hypotheses, and effect estimation.<br />
  It exposes assumptions, preserves uncertainty, and abstains when the available evidence cannot support an answer.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13-087BCB?style=flat-square" alt="Python 3.13" />
  <img src="https://img.shields.io/badge/Node.js-22-087BCB?style=flat-square" alt="Node.js 22" />
  <img src="https://img.shields.io/badge/data-synthetic%20benchmarks-FFD34E?style=flat-square&labelColor=14171C" alt="Benchmarks use synthetic data" />
  <img src="https://img.shields.io/badge/license-MIT%20(permission%20required)-59606A?style=flat-square" alt="License: MIT (permission required from Sachin Patel or Project Twinie)" />
</p>

<p align="center">
  <a href="https://twinie-document.vercel.app/"><img src="docs/assets/readme/button-docs.svg" alt="Documentation" height="56" /></a>
  <a href="https://www.npmjs.com/package/twinie-mcp"><img src="docs/assets/readme/button-mcp.svg" alt="Explore MCP on npm" height="56" /></a>
  <a href="https://github.com/mugenkyou/Twinie"><img src="docs/assets/readme/button-github.svg" alt="Source on GitHub" height="56" /></a>
</p>

<p align="center">
  <img src="docs/assets/readme/hero.svg" alt="Twinie: understand what drives industrial behaviour. An illustrative causal graph links setpoints, machine load, coolant flow, temperature and failure." width="100%" />
</p>

## Contents

- [Demo video](#demo-video)
- [Project overview](#project-overview)
- [Why causal investigation](#why-causal-investigation)
- [Architecture and workflow](#architecture-and-workflow)
- [MCP capabilities](#mcp-capabilities)
- [Installation and local web app](#installation-and-local-web-app)
- [MCP setup](#mcp-setup)
- [Causal methodology and evidence](#causal-methodology-and-evidence)
- [Synthetic factory simulator](#synthetic-factory-simulator)
- [Testing and evaluation](#testing-and-evaluation)
- [Local web application details](#local-web-application-details)
- [Repository layout and license](#repository-layout-and-license)

## Demo video

<p align="center">
  <a href="https://www.youtube.com/watch?v=x_I_bgxQJSI" title="Watch the Twinie demo video on YouTube">
    <img src="https://img.youtube.com/vi/x_I_bgxQJSI/maxresdefault.jpg" alt="Watch the Twinie demo video on YouTube" width="100%" />
  </a>
</p>

<p align="center">
  Watch inline on the <a href="https://twinie-document.vercel.app/docs/video-demo">documentation site</a>, open on <a href="https://www.youtube.com/watch?v=x_I_bgxQJSI">YouTube</a>, or view <a href="site/public/video/Twinie_Demo_Video.mp4"><code>Twinie_Demo_Video.mp4</code></a> directly in the repository.
</p>

## Project overview

Twinie is an industrial causal intelligence platform built to turn raw or simulated plant telemetry into auditable, replayable causal investigations:

- **Quality and regime checks**: validates uploaded or simulated telemetry before discovery and flags operating-window regime shifts.
- **Human-approved routing (NeuroRoute)**: deterministically recommends an eligible discovery configuration with explicit reasons, rejected alternatives, and assumptions to confirm.
- **Causal discovery and partial SCM**: discovers a Partial Ancestral Graph (PAG) with endpoint provenance and constructs a conservative `PartialSCM`.
- **Competing hypotheses and effect estimation**: evaluates candidate explanations against evidence, applies generalized adjustment identification, and reports either a bootstrap effect estimate or an explicit abstention.
- **Unified access**: the same `TwinieService` powers the React web dashboard, the FastAPI REST API, and the `twinie-mcp` stdio MCP server.

<p align="center">
  <a href="https://twinie-document.vercel.app/docs/causal-discovery.html"><img src="docs/assets/readme/feature-discovery.svg" alt="Causal discovery: FCI partial ancestral graphs with edge provenance" width="32%" /></a>
  <a href="https://twinie-document.vercel.app/docs/hypotheses.html"><img src="docs/assets/readme/feature-hypotheses.svg" alt="Competing hypotheses with supporting, contradicting and missing evidence" width="32%" /></a>
  <a href="https://twinie-document.vercel.app/docs/effect-estimation.html"><img src="docs/assets/readme/feature-intervention.svg" alt="Effect identification, estimation and abstention" width="32%" /></a>
</p>
<p align="center">
  <a href="https://twinie-document.vercel.app/docs/factory-simulator.html"><img src="docs/assets/readme/feature-simulator.svg" alt="Factory simulator with paired intervention runs" width="32%" /></a>
  <a href="https://twinie-document.vercel.app/docs/mcp/overview.html"><img src="docs/assets/readme/feature-mcp.svg" alt="MCP integration for AI agents" width="32%" /></a>
</p>

## Why causal investigation

A conventional monitoring dashboard shows that temperature, coolant flow, and machine load changed together. It cannot determine which variable drove the incident, and multiple competing explanations often fit the same time-series plot.

> **Monitoring tells you what changed. Twinie helps you investigate what the available evidence can establish.**

Rather than forcing a complete DAG or silently outputting a regression slope as a causal effect, Twinie separates observational discovery from identification, keeps ambiguous edge endpoints unresolved (`CIRCLE`), and abstains with a concrete reason whenever identification or support checks fail.

## Architecture and workflow

Every investigation progresses through explicit, recorded stages backed by `TwinieService`:

`dataset -> quality -> regime -> routing -> discovery -> partial SCM -> identification -> estimation -> diagnostics -> memory -> saved`

<p align="center">
  <img src="docs/assets/readme/workflow.svg" alt="Twinie workflow: load telemetry, data assessment, regime comparison, NeuroRoute, human approval, causal discovery, partial causal model, hypothesis evaluation, effect identification, estimate or abstain, report and replay." width="100%" />
</p>

- **Single shared engine**: `src/twinie/application/service.py` orchestrates discovery, SCM construction, identification, estimation, hypotheses, conditional-slope diagnostics, graph snapshots, causal memory, and replay.
- **Persistent vs. session state**: active datasets and live background executions live in process memory (`SessionRegistry`), while saved investigations, runs, routing decisions, counterfactuals, graph snapshots, and causal memory persist to `TWINIE_DATA_DIR` with SHA-256 integrity records.
- **Documentation site**: [twinie-document.vercel.app](https://twinie-document.vercel.app/) documents the full architecture, methodology, API reference, and MCP reference (source in [`site/`](site/)).

## MCP capabilities

AI coding assistants connect to Twinie's investigation engine over stdio through [`twinie-mcp`](https://www.npmjs.com/package/twinie-mcp), backed by `TwinieServer` (`FastMCP`) in [`src/twinie/integrations/mcp/server.py`](src/twinie/integrations/mcp/server.py):

<p align="center">
  <img src="docs/assets/readme/architecture.svg" alt="An MCP client calls twinie-mcp, which calls TwinieService and the causal engine." width="100%" />
</p>

- **43 structured MCP tools**: telemetry ingestion (`load_telemetry`, `load_factory_scenario`, `create_window`), quality and drift checks (`assess_data_quality`, `assess_regime_shift`), adaptive routing (`recommend_discovery_config`, `accept_routing_decision`), causal pipeline (`discover_causal_graph`, `build_partial_scm`, `identify_intervention`, `estimate_causal_effect`, `generate_hypotheses`), full investigations (`run_investigation`, `start_investigation`, `get_execution`), counterfactuals & simulator (`fit_counterfactual`, `simulate_intervention`, `recommend_intervention`), graph snapshots & stability, dataset specs & event alignment, and causal memory (`search_causal_memory`, `list_memory_contradictions`).
- **Resources & prompts**: read-only `twinie://` graph and investigation resources, plus guided prompts (`investigate_industrial_failure`, `investigate_causal_effect`, `review_investigation_comparison`).
- **Built-in guardrails**: routing recommendations require explicit user acceptance, setpoint exogeneity requires `acknowledge_setpoint_exogeneity=true`, and intervention approvals remain restricted to the web app or REST API.

Full tool and protocol reference: [packages/mcp/README.md](packages/mcp/README.md) and [MCP docs](https://twinie-document.vercel.app/docs/mcp/overview.html).

## Installation and local web app

Requires **Python 3.13** and **Node.js 22**. Run from the repository root in two terminals:

```powershell
# Terminal 1: FastAPI backend (Windows PowerShell)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt -e ".[dev,api]"
.\.venv\Scripts\python.exe -m uvicorn twinie_api.main:app --app-dir apps/api --host 127.0.0.1 --port 8000
```

On macOS or Linux, replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`.

```sh
# Terminal 2: React dashboard
cd apps/web && npm ci && npm run dev -- --port 5173 --strictPort
```

Open the [dashboard](http://127.0.0.1:5173/) or the [REST API docs](http://127.0.0.1:8000/docs), then load **Factory Cooling Failure** or upload your own CSV telemetry. For hosted Vercel + Render deployment, see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## MCP setup

Launch the stdio MCP server directly with `npx` (requires Node.js 18+ and Python 3.11+ or `uv`):

```sh
npx -y twinie-mcp            # start the MCP stdio server
npx -y twinie-mcp --setup    # optional: pre-warm the isolated Python runtime
```

| Client | Setup |
|---|---|
| Claude Code | `claude mcp add --transport stdio twinie -- npx -y twinie-mcp` |
| Codex | `codex mcp add twinie -- npx -y twinie-mcp` |
| Any stdio client | `{"mcpServers": {"twinie": {"command": "npx", "args": ["-y", "twinie-mcp"]}}}` |

Set `TWINIE_DATA_DIR` to persist saved investigations and causal memory across sessions.

## Causal methodology and evidence

| Stage | What Twinie does |
|---|---|
| Discovery | **FCI** with **KCI** kernel independence testing (default) or **power-aware Fisher-Z**. Fisher-Z deletes an edge only when the test has 80% power to detect a standardized partial correlation of 0.05. |
| Graph representation | A Partial Ancestral Graph (PAG) preserves unresolved endpoints as `CIRCLE` marks rather than guessing arrowheads. |
| Edge provenance | Each edge records whether its endpoint marks came from data, background knowledge, or remain unresolved. |
| Background knowledge | Declaring setpoints exogenous (`enforce_setpoint_tiers`) orients edges from those setpoints as an explicit user-confirmed assumption. |
| Identification | PAG Generalized Adjustment Criterion (`identify_intervention`) checks whether a valid adjustment set exists for the requested contrast. |
| Estimation | G-computation with block-bootstrap confidence intervals; abstains with a structured reason if identification or support checks fail. |

Further reading: [causal discovery](https://twinie-document.vercel.app/docs/causal-discovery.html), [effect estimation](https://twinie-document.vercel.app/docs/effect-estimation.html), and [`SCIENTIFIC_VALIDATION.md`](docs/experiments/SCIENTIFIC_VALIDATION.md).

## Synthetic factory simulator

**Factory Cooling Failure** is shipped as a pre-generated synthetic dataset produced by Twinie's structural factory simulator (`src/twinie/engine/simulator/`):

| Property | Value |
|---|---|
| Observations | 6,000 rows (`seed=42`) |
| Baseline / incident | rows `0–4999` / rows `5000–5999` |
| Regime shift | cooling coefficient drops (`0.85 -> 0.45`) at row `5000`, raising temperature for the same coolant flow |
| Observable columns | `machine_load_setpoint`, `machine_load`, `coolant_setpoint`, `coolant_flow`, `temperature`, `vibration`, `pressure`, `failure` |

Verify or regenerate the shipped CSV with `python scripts/generate_factory_scenario.py` (or `--check`). Ground-truth specifications live exclusively in `twinie/evaluation/` and are never imported by discovery, routing, hypotheses, the API, or the MCP server. Dataset details: [`docs/datasets/factory_cooling_failure.md`](docs/datasets/factory_cooling_failure.md).

## Testing and evaluation

Run the automated test suites from the repository root:

```sh
python -m pytest                      # Python engine, API, and MCP tests
npm --prefix apps/web test            # Web unit tests (Vitest)
npm --prefix apps/web run build       # Web production build
npm --prefix packages/mcp test        # MCP launcher tests
```

All benchmark figures below are generated from synthetic simulator runs (`results/`) and reported per configuration:

**Discovery on the baseline window (power-aware Fisher-Z, setpoints exogenous, seed 42)**

| Sample budget | Edges | True links found |
|---:|---:|---:|
| 400 (default) | 27 | not established by this run |
| 5,000 | 18 (7 definite, 11 uncertain) | 9 of 9, plus 9 extra links |

- The recommended Fisher-Z route sets the sample budget to the window's row count (`src/twinie/intelligence/routing.py`).
- Raising the minimum detectable effect to `0.5` yielded 8 edges (8 of 9 true, 0 extra).
- Effect validation: the analytic true effect of `coolant_setpoint` on `temperature` is `-3.026`; estimates for seeds 1–3 were within `0.3`.

<p align="center">
  <a href="https://twinie-document.vercel.app/docs/benchmarks.html"><img src="site/public/benchmarks/a_true_vs_extra_edges.png" alt="Mean true and extra edges per discovery configuration, three simulator seeds" width="49%" /></a>
  <a href="https://twinie-document.vercel.app/docs/benchmarks.html"><img src="site/public/benchmarks/f_effect_validation.png" alt="Estimated versus oracle effect for 42 pair-windows" width="49%" /></a>
</p>

Methodology and raw artifacts: [benchmark methodology](https://twinie-document.vercel.app/docs/benchmark-methodology.html) and [`results/`](results/).

## Local web application details

The React + TypeScript frontend (`apps/web/`, Vite 7 + React 19) proxies `/api` requests to the local FastAPI server (`http://127.0.0.1:8000` by default, configurable via `TWINIE_API_URL` or `VITE_API_BASE_URL`) and organizes the investigation workspace into:

- **Workspace**: `Overview`, `Execution Timeline` (live SSE stage progress and dependencies), `Investigation Copilot` (optional Gemini-assisted explanation when `GEMINI_API_KEY` is configured on the API server), and `Investigation Setup` (guided and manual workflows).
- **Causal Investigation**: `Data Context` (telemetry windows, dataset specifications, event alignment), `Causal Discovery` (interactive PAG explorer and method reruns), `Hypothesis Analysis`, and `Intervention & Drift` (effect results, simulator runs, and regime drift).
- **Records & Configuration**: `Memory & Report` (saved investigations and causal memory ledger) and `Settings` (`Engine` status, `Replay lab`, and `One-question run`).

## Repository layout and license

```text
src/twinie/           engine, application service, intelligence (NeuroRoute), MCP server, scenarios
apps/api/             FastAPI service (twinie_api)
apps/web/             React dashboard, Vitest and Playwright tests
packages/mcp/         npm launcher for twinie-mcp
packages/twinie-mcp/  Python package installed by the npm launcher
scripts/              scenario generator, benchmarks, evaluation, README asset generator
tests/                Python unit, API, and MCP test suite
docs/                 experiments, dataset notes, deployment guide, screenshots
results/              benchmark and validation artifacts
site/                 static documentation website source
```

### License

MIT License with prior permission requirement: to use, copy, modify, or distribute this software, prior permission is required from **Sachin Patel** or **Project Twinie**. See [LICENSE](LICENSE).
