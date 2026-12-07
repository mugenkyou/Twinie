<p align="center">
  <img src="docs/assets/twinie-logo.png" alt="Twinie logo" width="132" />
</p>

<p align="center">
  <img src="docs/assets/readme/hero.svg" alt="Twinie: understand what drives industrial behaviour. An illustrative causal graph links setpoints, machine load, coolant flow, temperature and failure." width="100%" />
</p>

<p align="center">
  Twinie investigates industrial telemetry through causal discovery, competing hypotheses and effect estimation.<br />
  It exposes assumptions, preserves uncertainty and abstains when the available evidence cannot support an answer.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13-087BCB?style=flat-square" alt="Python 3.13" />
  <img src="https://img.shields.io/badge/Node.js-22-087BCB?style=flat-square" alt="Node.js 22" />
  <img src="https://img.shields.io/badge/data-synthetic%20benchmarks-FFD34E?style=flat-square&labelColor=14171C" alt="Benchmarks use synthetic data" />
  <img src="https://img.shields.io/badge/license-all%20rights%20reserved-59606A?style=flat-square" alt="License: all rights reserved, no open-source licence chosen" />
</p>

<p align="center">
  <a href="https://twinie-document.vercel.app/"><img src="docs/assets/readme/button-docs.svg" alt="Documentation" height="56" /></a>
  <a href="https://www.npmjs.com/package/twinie-mcp"><img src="docs/assets/readme/button-mcp.svg" alt="Explore MCP on npm" height="56" /></a>
  <a href="https://github.com/mugenkyou/Twinie"><img src="docs/assets/readme/button-github.svg" alt="Source on GitHub" height="56" /></a>
</p>

## What Twinie is

Twinie is an industrial causal intelligence platform. You give it telemetry; it supports an investigation from the first data check to a saved report:

- data quality and regime assessment, then a **human-approved** discovery configuration
- causal discovery that returns a partial ancestral graph (PAG), and a partial causal model built from it
- competing hypotheses, effect identification, and an effect estimate **or an explicit abstention**
- simulator interventions, investigation history, replay, and MCP access for AI agents

## The problem

A dashboard shows that temperature, coolant flow and machine load changed together. It cannot say which of them caused the incident, and several explanations usually fit the same plot.

> **Monitoring tells you what changed. Twinie helps you investigate what the available evidence can establish.**

## The investigation workflow

<p align="center">
  <img src="docs/assets/readme/workflow.svg" alt="Twinie workflow: load telemetry, data assessment, regime comparison, NeuroRoute, human approval, causal discovery, partial causal model, hypothesis evaluation, effect identification, estimate or abstain, report and replay." width="100%" />
</p>

## What is included

<p align="center">
  <a href="https://twinie-document.vercel.app/docs/causal-discovery.html"><img src="docs/assets/readme/feature-discovery.svg" alt="Causal discovery: FCI partial ancestral graphs with edge provenance" width="32%" /></a>
  <a href="https://twinie-document.vercel.app/docs/hypotheses.html"><img src="docs/assets/readme/feature-hypotheses.svg" alt="Competing hypotheses with supporting, contradicting and missing evidence" width="32%" /></a>
  <a href="https://twinie-document.vercel.app/docs/effect-estimation.html"><img src="docs/assets/readme/feature-intervention.svg" alt="Effect identification, estimation and abstention" width="32%" /></a>
</p>
<p align="center">
  <a href="https://twinie-document.vercel.app/docs/factory-simulator.html"><img src="docs/assets/readme/feature-simulator.svg" alt="Factory simulator with paired intervention runs" width="32%" /></a>
  <a href="https://twinie-document.vercel.app/docs/mcp/overview.html"><img src="docs/assets/readme/feature-mcp.svg" alt="MCP integration for AI agents" width="32%" /></a>
</p>

Also: **NeuroRoute** (deterministic discovery-configuration recommendation, see the [docs](https://twinie-document.vercel.app/docs/neuroroute.html)), drift and regime comparison, replay and causal memory.

## Scientific method

| Step | What Twinie does |
|---|---|
| Discovery | **FCI** with a **KCI** kernel test (default) or **power-aware Fisher-Z**. Fisher-Z deletes an edge only if its test could have detected a standardised partial coefficient of 0.05 at 80% power. |
| Graph | A PAG keeps unresolved endpoints as circles. Twinie never draws an unresolved end as an arrow. |
| Provenance | Each edge records whether its marks came from the data, from background knowledge, or are unresolved. |
| Background knowledge | Declaring the two setpoints exogenous orients some edges. That orientation is an assumption you supplied, not independent discovery. |
| Identification | The generalized adjustment criterion decides whether a contrast is identified. |
| Estimation | G-computation with bootstrap intervals. If identification fails, Twinie abstains and says why. |

A discovered adjacency is not proof of a direct causal effect. Full detail: [causal discovery](https://twinie-document.vercel.app/docs/causal-discovery.html), [effect estimation](https://twinie-document.vercel.app/docs/effect-estimation.html), [`SCIENTIFIC_VALIDATION.md`](docs/experiments/SCIENTIFIC_VALIDATION.md).

## Synthetic factory scenario

**Factory Cooling Failure** is pre-generated by Twinie's own simulator. It is synthetic, not plant data.

| | |
|---|---|
| Observations | 6,000, seed 42 |
| Baseline / incident | rows 0–4999 / rows 5000–5999 |
| Incident | the cooling coefficient drops (0.85 to 0.45) at row 5000, so temperature rises for the same coolant flow |
| Columns | `machine_load_setpoint`, `machine_load`, `coolant_setpoint`, `coolant_flow`, `temperature`, `vibration`, `pressure`, `failure` |

Regenerate or verify it with `python scripts/generate_factory_scenario.py` (add `--check` to verify only). The simulator's ground truth lives in a private oracle used for evaluation; discovery, routing, hypotheses, the API and MCP never read it. Details: [`docs/datasets/factory_cooling_failure.md`](docs/datasets/factory_cooling_failure.md).

## Benchmarks and results

All results are synthetic, from this simulator, and reported per configuration. They are not real-plant validation.

**Discovery on the baseline window, power-aware Fisher-Z, setpoints exogenous, seed 42**

| Sample budget | Edges | True links found |
|---:|---:|---:|
| 400 (default) | 27 | not established by this run |
| 5,000 | 18 (7 definite, 11 uncertain) | 9 of 9, plus 9 extra links |

The 400-row graph is near-complete and uninformative. The recommended Fisher-Z route sets the budget to the window's row count (`src/twinie/intelligence/routing.py`), so a 5,000-row baseline uses 5,000 rows.

- Raising the minimum detectable effect to 0.5 gave 8 edges, 8 of 9 true, 0 extra.
- Effect check: the analytic true effect of `coolant_setpoint` on `temperature` is -3.026. Estimates for seeds 1–3 were within 0.3.
- The **KCI sweep was stopped and has no completed grid**. KCI and Fisher-Z have not been compared comprehensively.

<p align="center">
  <a href="https://twinie-document.vercel.app/docs/benchmarks.html"><img src="site/public/benchmarks/a_true_vs_extra_edges.png" alt="Mean true and extra edges per discovery configuration, three simulator seeds" width="49%" /></a>
  <a href="https://twinie-document.vercel.app/docs/benchmarks.html"><img src="site/public/benchmarks/f_effect_validation.png" alt="Estimated versus oracle effect for 42 pair-windows" width="49%" /></a>
</p>

Charts: seeds 42–44, several configurations. Methodology and limits: [benchmark methodology](https://twinie-document.vercel.app/docs/benchmark-methodology.html), [limitations](https://twinie-document.vercel.app/docs/benchmark-limitations.html). Raw artifacts: [`results/`](results/).

## MCP integration

AI assistants reach the same investigation service through the [`twinie-mcp`](https://www.npmjs.com/package/twinie-mcp) stdio server.

<p align="center">
  <img src="docs/assets/readme/architecture.svg" alt="An MCP client calls twinie-mcp, which calls TwinieService and the causal engine." width="100%" />
</p>

```sh
npx -y twinie-mcp            # run the server
npx -y twinie-mcp --setup    # optional: pre-warm the isolated Python runtime
```

| Client | Setup |
|---|---|
| Claude Code | `claude mcp add --transport stdio twinie -- npx -y twinie-mcp` |
| Codex | `codex mcp add twinie -- npx -y twinie-mcp` |
| Any stdio client | `{"mcpServers": {"twinie": {"command": "npx", "args": ["-y", "twinie-mcp"]}}}` |

Needs Node.js 18+ and Python 3.11+ (or `uv`), and internet access on first launch to install dependencies. Set `TWINIE_DATA_DIR` to persist investigations. Recommended discovery configurations need explicit human acceptance, and setpoint routes need `acknowledge_setpoint_exogeneity=true`. Guides: [packages/mcp/README.md](packages/mcp/README.md), [MCP docs](https://twinie-document.vercel.app/docs/mcp/overview.html).

## Quick start

Python 3.13 and Node.js 22. Run from the repository root, in two terminals.

```powershell
# Terminal 1: API (Windows PowerShell)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt -e ".[dev,api]"
.\.venv\Scripts\python.exe -m uvicorn twinie_api.main:app --app-dir apps/api --host 127.0.0.1 --port 8000
```

On macOS or Linux use `.venv/bin/python`.

```sh
# Terminal 2: dashboard
cd apps/web && npm ci && npm run dev -- --port 5173 --strictPort
```

Open the [dashboard](http://127.0.0.1:5173/) and the [REST API docs](http://127.0.0.1:8000/docs). Start with **Factory Cooling Failure**, or upload your own CSV. Deployment (Vercel + Render): [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Documentation

[twinie-document.vercel.app](https://twinie-document.vercel.app/) covers architecture, the investigation workflow, causal methodology, the synthetic dataset, benchmarks, MCP, the REST API, development, deployment and limitations. Its source is in [`site/`](site/).

## Repository structure

```text
src/twinie/        engine, application service, intelligence (NeuroRoute), MCP server, scenarios
apps/api/          FastAPI service (twinie_api)
apps/web/          React dashboard, Vitest and Playwright tests
packages/mcp/      npm launcher for twinie-mcp
packages/twinie-mcp/  Python package the launcher installs
scripts/           scenario generator, benchmarks, evaluation, README asset generator
tests/             Python tests
docs/              architecture, experiments, dataset notes, screenshots
results/           benchmark and validation artifacts
site/              documentation website source
```

## Testing

```sh
python -m pytest                      # Python
npm --prefix apps/web test            # web unit tests
npm --prefix apps/web run build       # web build
npm --prefix packages/mcp test        # MCP launcher
```

Last verified run (2026-12-09, `demo-ui` working tree): Python **474 passed**; web **64 passed**; web build passed; MCP launcher **4 passed**. Browser end-to-end tests (`npm --prefix apps/web run e2e`) were not re-run.

## Limitations

- Benchmark evidence is synthetic; it is not real-world validation.
- The KCI sweep is incomplete. Graph recovery depends on sample count and method: default KCI at 400 rows found 4 of 9 true links.
- Background knowledge orients some edges; those orientations are assumptions, not findings.
- The Copilot is off unless `GEMINI_API_KEY` is set on the API server.
- The factory scenario and background-knowledge tiers use the eight factory column names. The API has a `generic` upload mode that the dashboard does not use.
- A page refresh clears the dashboard workspace; upload the CSV again.

## License and attribution

No open-source licence has been chosen. All rights reserved: no permission is granted to use, copy, modify or distribute this code. See [LICENSE](LICENSE). Third-party notices: [docs/architecture/SOURCE_ATTRIBUTION.md](docs/architecture/SOURCE_ATTRIBUTION.md).
