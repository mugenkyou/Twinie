<p align="center">
  <img src="docs/assets/twinie-logo.png" alt="Twinie" width="120" />
</p>

<h1 align="center">Twinie</h1>

<p align="center"><b>Causal intelligence for industrial telemetry, built to abstain when the evidence is not enough.</b></p>

Twinie takes sensor data from a plant and asks a cause-and-effect question of it: *if we change this setpoint, what happens to that outcome?* It checks that the data can be trusted, discovers a causal graph, decides whether the question is identifiable from that graph, and only then estimates an effect with an interval. At every stage it can stop and say why, and every run leaves a saved, replayable record.

Twinie is a **research prototype validated on synthetic factory data only**. Nothing here is evidence about a real plant. See [Limitations](#limitations).

![Twinie welcome page](docs/screenshots/00_welcome.png)

The landing page also lets visitors inspect [actual rows from the synthetic sample](docs/screenshots/00_sample_explorer.png) before entering the analysis portal. Its temperature chart shows observations, not a causal effect.

## Demo UI: before and now

| Before | Now | Why it helps a first-time judge |
| --- | --- | --- |
| Twinie opened directly to a sidebar dashboard. The purpose of the project was explained lower on that page. | A standalone landing page explains the synthetic factory, its settings, measurements, and failure flag before showing the portal. | The judge knows what data Twinie analyzes and what question it tries to answer. |
| The sample was reached through Telemetry, then the visitor had to find the investigation flow. | **Enter analysis portal → Load sample and investigate** leads directly to the main question. | The presenter spends less time navigating. |
| The investigation form started with technical selectors and confirmations. | A short guide defines treatment and outcome; **Use example question** fills the coolant-to-temperature pair. Confirmations remain unchecked. | The question is clear without pretending that scientific assumptions were verified. |
| The first view showed metrics but no data values to inspect. | An interactive chart reads the first 120 rows of the bundled CSV and shows temperature, coolant target, actual flow, and failure flag. | The judge can see real sample observations while the page makes clear they are not a causal estimate. |

Compare the [earlier investigation screen](docs/screenshots/01_investigation_entry.png) with the [new landing page](docs/screenshots/00_welcome.png), [sample explorer](docs/screenshots/00_sample_explorer.png), and [guided investigation form](docs/screenshots/11_demo_investigate_after.png). A fuller walkthrough is in [UI_DEMO_REVIEW.md](docs/engineering/UI_DEMO_REVIEW.md).

## What it does

One investigation takes a treatment and an outcome through eleven recorded stages:

`dataset → quality → regime → routing → discovery → partial SCM → identification → estimation → diagnostics → memory → saved`

- **Data quality and regime checks** stop analysis on unusable data and flag windows that mix operating regimes.
- **Adaptive routing** recommends a discovery configuration and shows its reasons, the candidates it rejected and the evidence it relied on. Nothing runs until you accept it and confirm the assumptions it needs (for example that setpoints have no causes inside the plant).
- **Causal discovery** (FCI) returns a partial ancestral graph. Circle endpoints stay unresolved; they are never drawn as arrows.
- **Identification** (PAG-based generalized adjustment) reports a valid adjustment set, or refuses. A graph with no possibly-directed path implies a zero effect and is reported as such, not estimated.
- **Estimation** (g-computation with a block bootstrap) reports an effect only when the data supports the contrast, with its diagnostics and known caveats.
- **Diagnostics** compare the conditional slope across operating windows, as evidence of a changed relationship, not proof of one.
- **Causal memory** adds advisory context from earlier saved investigations. It never changes a result.
- **Execution Studio** shows every stage live and afterwards: status, measured duration, dependencies, inputs, outputs and events.
- **Replay lab** replays a saved run, re-executes it, or compares two runs. Ground-truth scores appear only for simulator data.
- **Paired simulation** (simulator data only) runs a baseline and an intervention with common random numbers. It is labelled simulation, and never mixed with observational estimates.

## Workflow

| | |
|---|---|
| **1. Load and check.** Load the simulator or upload a CSV, assess quality, and compare operating windows. A window dataset keeps one regime. | ![Regime evidence](docs/screenshots/07_regime_evidence.png) |
| **2. Ask and route.** Pick a treatment and outcome, confirm what you know, and read the router's reasons before accepting. | ![Routing inspector](docs/screenshots/03_routing_inspector.png) |
| **3. Watch it run.** Each stage is recorded as it executes, including stages that were skipped or abstained. | ![Execution Studio](docs/screenshots/02_execution_studio.png) |
| **4. Read the graph.** The PAG keeps uncertainty visible, with the setpoint-exogeneity assumption stated beside it. | ![Causal graph](docs/screenshots/04_causal_graph.png) |
| **5. Identification and estimate.** The contrast, its interval, and the diagnostics behind it. | ![Identification and estimate](docs/screenshots/05_identification_estimate.png) |
| **6. Check regime evidence.** Does the relationship differ between windows, and what would explain it? | ![Conditional slope](docs/screenshots/06_diagnostics_slope.png) |
| **7. Keep and replay.** Saved reports are read-only; the Replay lab reproduces or compares them. | ![Replay lab](docs/screenshots/08_replay_lab.png) |

The saved report for a finished investigation:

![Saved investigation report](docs/screenshots/09_investigation_report.png)

## Methodology and safeguards

- **Discovery is conservative.** FCI/KCI is the default; PC/Fisher-Z is kept only as a comparison baseline because it assumes no hidden causes, which Twinie cannot confirm. Optional setpoint tiers are applied only on a confirmed assumption.
- **Estimation needs permission.** The estimator requires explicit confirmation that the data is a single regime and abstains when the contrast lies outside the observed treatment range or the conditional support is thin.
- **Abstention is a result.** Abstentions and failures are listed with the stage and reason in the run, the report and the MCP output.
- **Observational, simulated and ground-truth results stay separate.** Estimates come from observational data. Paired simulation is a simulator experiment. Ground-truth scoring is offline evaluation: `twinie.evaluation` is never imported by the service or the MCP server. The REST API loads it for the replay lab, where ground truth appears only in compare-mode scores of simulator-generated runs, never in an estimate.
- **Saved records are integrity-checked.** Reports, models, identifications and estimates are linked by id and fingerprint, and a model is rejected if it does not match the report it claims to come from.
- **Boundary evidence is provenance.** A discovery window that crosses a caller-supplied regime boundary says so; with no boundary supplied, the report says it is unavailable, not that the window is homogeneous.

## Quick start

Tested with Python 3.13 and Node 22 on Windows. The package needs Python 3.11 or newer.

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev,api]"        # macOS/Linux: .venv/bin/pip
.venv/Scripts/python -m uvicorn twinie_api.main:app --app-dir apps/api --host 127.0.0.1 --port 8000

cd apps/web
npm install
npm run dev                                       # http://127.0.0.1:5173
```

In the app: read the standalone landing page, select **Enter analysis portal**, then **Load sample and investigate** for a guided introduction. For a manual workflow, open **Telemetry** to load simulator data or upload a CSV, then open **Investigate**.

For an observed-row scenario, register a supported continuous contrast with the row's observed treatment as its baseline. Open **Results** and expand **Observed-row counterfactual**. Enter the row's zero-based position in the registered dataset or window and confirm the structural assumptions. Twinie compares linear, hinge, and quadratic treatment responses on held-out rows. A saved result shows the exact contrast, data lineage, diagnostics, and model-conditional uncertainty or the reason for abstaining. See the [counterfactual API contract](apps/README.md#observed-row-counterfactuals).

Optional environment variables: `TWINIE_DATA_DIR` (where saved investigations, experiments and memory live; default `data/` in a checkout, `~/.twinie/data` for an installed package) and `TWINIE_MAX_UPLOAD_MB` (CSV upload limit, default 25).

A CSV needs the observable sensor columns the simulator produces; see `apps/web/public/sample-telemetry.csv`. Files with missing columns or hidden simulator columns are rejected.

## Data context

Around the engine, Twinie keeps what was declared and observed about a dataset, separate from any causal result: a **dataset specification** (units, bounds, declared roles, time, background knowledge; never inferred from names), **operational events** aligned to the telemetry clock (context only, never graph edges), **append-only graph snapshots** with qualified comparison, and **evidence-tiered intervention recommendations** that need an identified effect, are screened against declared bounds, and only record a named person's decision. Nothing is executed. Design, data contracts, the integration matrix and known gaps: [`docs/architecture/DATASET_CONTEXT.md`](docs/architecture/DATASET_CONTEXT.md).

## MCP integration

Twinie ships an MCP server (stdio) that uses the same application service code as the web app. Each server process has its own in-memory datasets and active runs: a dataset loaded in the browser is not automatically available to an MCP client, and vice versa. Point both processes at the same `TWINIE_DATA_DIR` to share saved routing decisions, investigations, counterfactuals and causal memory; each process still needs its own dataset loaded for analysis. The server exposes 41 tools, resource templates for graphs and saved investigations, and three prompts.

`twinie` is not published on PyPI, so install it and the launcher together from a checkout:

```bash
pip install . ./packages/twinie-mcp        # run from the repository root
twinie-mcp                                 # stdio server; also: python -m twinie_mcp
```

Client configuration:

```json
{ "mcpServers": { "twinie": { "type": "stdio", "command": "twinie-mcp", "args": [] } } }
```

`scripts/mcp_demo.py` drives the server with a real MCP client through one investigation: tools, prompts and resources, dataset load, quality and regime checks, routing, live stage progress, identification, estimation, paired simulation, report retrieval and error and abstention cases. It prints assumptions, limitations and abstention reasons beside the result. Its output is in [`docs/architecture/mcp_demo_transcript.txt`](docs/architecture/mcp_demo_transcript.txt). Details: [`docs/architecture/MCP_INTEGRATION.md`](docs/architecture/MCP_INTEGRATION.md).

### MCP changes: before and now

| Before | Now | Why it helps |
| --- | --- | --- |
| The README implied that the API and MCP server shared active datasets. | Documentation explains that active datasets and runs belong to each process; saved records can share `TWINIE_DATA_DIR`. | A presenter knows why a browser dataset id cannot be pasted into a separate MCP session. |
| The causal-effect prompt recommended low-level discovery and estimation calls. | It starts with `run_investigation`, shows routing evidence, waits for explicit acceptance, and reruns only with user-confirmed assumptions. | An MCP client follows the same safeguards as the portal. |
| A long MCP investigation returned only when finished. | `start_investigation` returns a run id; `get_execution` exposes measured stage progress and events, and `get_investigation_run` retrieves the result. | The judge can see which stage is running or where the analysis stopped. |
| The demo emphasized the numeric estimate. | It displays the route's reasons, assumptions, limitations and abstention reasons with the result. | A number is presented with the evidence and caveats needed to interpret it. |

## Example

The simulator's plant has a coolant setpoint that lowers temperature. On a single-regime window of 5,000 rows, with setpoint exogeneity confirmed, Twinie routes to FCI with a Fisher-Z power guard and setpoint tiers, discovers the graph, identifies an adjustment set and estimates the effect:

```
coolant_setpoint → temperature   effect -3.054   95% CI [-3.066, -3.044]   (oracle: -3.06)
```

If the single-regime confirmation is withheld, the estimator abstains instead of returning a number, and the run records which stage stopped and why (`scripts/mcp_demo.py` shows this case).

## Evaluation results

All evaluation is on the built-in synthetic factory, scored against its known ground truth. It is regenerated from the current code by `scripts/reproduce_validation.sh`. Methodology, seeds, baselines, failure cases and per-stage attribution are in [`docs/experiments/SCIENTIFIC_VALIDATION.md`](docs/experiments/SCIENTIFIC_VALIDATION.md).

| Question | Result (synthetic, seeds 42–44, held-out 45–49, independent 200–204) |
|---|---|
| Discovery, default FCI/KCI on 400 rows | skeleton precision 0.93–0.94 but recall 0.41; no orientation without setpoint tiers (0.32–0.36 with them) |
| Discovery, recommended route (Fisher-Z power guard, tiers) | recall 1.00, precision about 0.50; 0 invalid adjustment sets in 26 default-scenario windows (2 in 12 noisier-sensor windows); recovers 182 of 312 identifiable effects |
| FCI/KCI against PC/Fisher-Z (400 rows) | PC recovers more adjacencies (recall 0.67–0.72 against 0.41–0.48); neither orients an edge; FCI keeps 3.7–4.3 true edges unresolved, PC none |
| Effect error when an effect is reported | median absolute relative error 0.3–0.6% (1.6–2.1% with noisier sensors) |
| Interval coverage against the oracle | 64–68% for a nominal 95% (31% with noisier sensors): estimates are accurate but over-confident |
| False causal claims on truly null pairs | 9–43 of 252 ungated; 0 of 252 with the implied-null gate |
| Invalid adjustment sets | 26–31% of identifications on the default routes use a set that is invalid in the true graph |
| End-to-end effect evaluation, default route (one seed) | 0 of 8 estimated; 8 refusals, each attributed to a stage (identification, estimator support, implied-null gate) |
| Block bootstrap | covers 0.885–0.890 on autocorrelated data against 0.34 for an iid bootstrap |

These are the main failure cases: the default route abstains on most identifiable effects, intervals are too narrow, and invalid adjustment sets can still reach estimates. They are listed with their stage in the report.

**These numbers describe a simulator, not a plant.** They show how the safeguards behave when the truth is known; they do not show that Twinie's conclusions hold on real equipment.

## Architecture

```
apps/web  (React + TypeScript)  ──HTTP/SSE──▶  apps/api (FastAPI)  ─┐
MCP client ──stdio──▶ twinie.integrations.mcp                      ─┴▶ twinie.application.TwinieService
                                                                         ├─ engine: simulator, monitoring, discovery,
                                                                         │          SCM, identification, estimation, diagnostics
                                                                         ├─ intelligence: routing
                                                                         └─ memory: causal memory ledger
twinie.evaluation  (offline scoring against ground truth; never imported by the service or MCP server)
```

| Path | Contents |
|---|---|
| `src/twinie/engine/` | simulator, discovery, identification, estimation, diagnostics |
| `src/twinie/application/` | service, unified investigation workflow, execution records |
| `src/twinie/intelligence/`, `src/twinie/memory/` | adaptive routing, causal memory |
| `src/twinie/evaluation/` | offline evaluation and the replay lab |
| `src/twinie/integrations/mcp/` | MCP server over the same service |
| `packages/twinie-mcp/` | the installable `twinie-mcp` launcher |
| `apps/api/`, `apps/web/` | FastAPI adapter and the desktop web interface |
| `scripts/` | evaluation, reproduction and MCP demo scripts |
| `results/` | evaluation outputs regenerated from the current code |

## Limitations

- **Synthetic data only.** No real industrial data has been used. Results are not evidence about physical mechanisms.
- **The default FCI/KCI route rarely estimates.** On 400-row subsamples it keeps most edges unresolved, so most identifiable effects are abstained on. The higher-power routes recover more but depend on the exogeneity assumption you supply.
- **Valid adjustment is not guaranteed.** Some identifications use an adjustment set that is invalid in the true graph; the implied-null gate catches the null-effect cases but not every one (see the validation report).
- **Intervals are approximate.** Block-bootstrap coverage is below nominal in some settings.
- **Treatment range.** Contrasts outside the observed range are refused, so a what-if beyond the data needs the simulator.
- **Single user, in memory sessions.** Datasets in a session are lost when the API restarts; saved investigations, experiments and execution records are files. There is no authentication, and runs cannot be cancelled.
- **Desktop only.**

## Development and testing

```bash
.venv/Scripts/python -m pytest -q            # backend
cd apps/web && npx tsc -b                    # type check
cd apps/web && npx vitest run                # frontend unit tests
cd apps/web && npx playwright test           # end-to-end against the real API and Vite
```

CI (`.github/workflows/ci.yml`) runs the backend suite, the frontend tests and the production build on every push and
pull request. The backend suite includes a fast scientific check (`tests/test_validation_results.py`): the report's
tables must match `results/`, and the gate-isolation track must reproduce its committed JSON. The full evaluation runs
only on demand (`validation.yml`, manual trigger) and uploads its results without committing them. Playwright is not run
in CI.

Playwright reuses an API already on port 8000, so stop a stale one first; `TWINIE_E2E_DATA_DIR` chooses its data directory. Screenshots are regenerated with `TWINIE_SHOWCASE=1 npx playwright test e2e/showcase.spec.ts`. The full evaluation takes about two hours: `bash scripts/reproduce_validation.sh`.

## Documentation

- [`docs/experiments/SCIENTIFIC_VALIDATION.md`](docs/experiments/SCIENTIFIC_VALIDATION.md): validation methodology, results and failure analysis
- [`docs/architecture/MCP_INTEGRATION.md`](docs/architecture/MCP_INTEGRATION.md): MCP package, tools, paired simulation, boundary evidence
- [`docs/architecture/INVESTIGATION_INTELLIGENCE.md`](docs/architecture/INVESTIGATION_INTELLIGENCE.md): execution model, live runs, routing inspector, metrics
- [`docs/experiments/REPLAY_LABORATORY.md`](docs/experiments/REPLAY_LABORATORY.md): replay modes and ground-truth rules
- [`docs/engineering/FULL_APPLICATION_AUDIT.md`](docs/engineering/FULL_APPLICATION_AUDIT.md): application audit
