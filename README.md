# Twinie

**Causal analysis for industrial telemetry.**

Twinie is a research prototype for investigating how a change in a process setting could affect an outcome. It checks telemetry and operating regimes, learns a causal graph, and estimates a contrast when the graph, data, and stated assumptions support it. Each investigation records the evidence behind its result, including the reason when a stage abstains.

**Validation to date uses synthetic factory data.** The [scientific validation report](docs/experiments/SCIENTIFIC_VALIDATION.md) documents recovery rates, interval undercoverage, and failure cases.

![Twinie dashboard welcome screen with a guided synthetic factory demo](docs/screenshots/00_welcome.png)

## Quick start

Use Python 3.13 and Node.js 22 for the setup below. Run the API and dashboard in separate terminals from the root of this checkout.

**Terminal 1 — API (Windows PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt -e ".[dev,api]"
.\.venv\Scripts\python.exe -m uvicorn twinie_api.main:app --app-dir apps/api --host 127.0.0.1 --port 8000
```

On macOS or Linux, use `.venv/bin/python` in both commands that call the virtual environment.

**Terminal 2 — dashboard**

```sh
cd apps/web
npm ci
npm run dev
```

Open the [dashboard](http://127.0.0.1:5173/) or browse the [API reference](http://127.0.0.1:8000/docs).

### Run the sample investigation

1. Select **Enter analysis portal** and then **Load sample and investigate**.
2. Select **Use example question** to investigate the effect of the coolant setpoint on temperature in the synthetic factory.
3. Select **Run investigation** to request a discovery configuration. Review its rationale, confirm the assumptions that apply, then select **Accept recommendation and run**.
4. Follow the stages in **Live execution**. Read the graph, the identification decision, and the estimate or abstention. Use **Replay lab** to inspect or compare saved runs.

For your own data, the dashboard accepts CSVs with the [factory telemetry schema](apps/web/public/sample-telemetry.csv). The REST API and MCP also support [generic numeric telemetry](docs/architecture/DATASET_CONTEXT.md#generic-telemetry) through an explicit opt-in and the step-by-step analysis tools.

## How results are produced

Twinie checks data quality and regime boundaries before recommending a discovery configuration. Its default discovery method is FCI with a kernel conditional independence test. The resulting partial ancestral graph (PAG) retains unresolved edge endpoints. Twinie uses the generalized adjustment criterion for PAGs to check identification, then uses g-computation and bootstrap uncertainty for supported contrasts. The estimator requires a confirmed single regime and checks treatment support before fitting.

| Evidence class | Meaning |
| --- | --- |
| `OBSERVATIONALLY_IDENTIFIED` | A population contrast estimated from observational data under the stated identification, support, and modelling assumptions. |
| `MODEL_BASED_COUNTERFACTUAL` | A prediction for one observed row under a fitted outcome model. The interval is conditional on the selected model and excludes model-selection uncertainty. |
| `SIMULATOR_ONLY` | Evidence from known synthetic lineage, such as a paired simulator experiment. |
| `UNSUPPORTED_EFFECT` | The evidence is insufficient for a supported effect claim. The recorded reason explains where validation stopped. |

For a row-level scenario, register a supported continuous contrast whose baseline matches the treatment observed in the reference row. Open **Results → Observed-row counterfactual** to confirm the assumptions and compare linear, hinge, and quadratic response models. The saved result records the fitting lineage, diagnostics, and the assumption that the row’s additive disturbance stays fixed. [Counterfactual API contract](apps/README.md#observed-row-counterfactuals)

Dataset specifications, aligned operational events, and graph snapshots preserve context around an investigation. Intervention screening evaluates supplied candidates against declared controls, bounds, and uncertainty. A human can record a decision through Twinie. [Dataset context](docs/architecture/DATASET_CONTEXT.md)

## MCP

Install the stdio launcher in the same environment as Twinie from the repository root.

```sh
python -m pip install . ./packages/twinie-mcp
```

Point your MCP client to the installed `twinie-mcp` executable. If the client does not inherit the virtual environment’s PATH, use the executable’s absolute path.

```json
{
  "mcpServers": {
    "twinie": {
      "type": "stdio",
      "command": "twinie-mcp",
      "args": []
    }
  }
}
```

The dashboard and MCP use the same application service. Each process owns its active datasets and runs. Set `TWINIE_DATA_DIR` to the same directory to share saved investigations, counterfactuals, and other persisted records. The checkout defaults to `data/`. [MCP tools and examples](docs/architecture/MCP_INTEGRATION.md)

## Architecture and documentation

| Component | Where to start |
| --- | --- |
| React dashboard and FastAPI adapter | [Applications](apps/README.md) |
| Shared service, investigation pipeline, and causal engine | [Application source](src/twinie/application/) · [Engine source](src/twinie/engine/) · [Investigation architecture](docs/architecture/INVESTIGATION_INTELLIGENCE.md) |
| Replay and comparison | [Replay Lab](docs/experiments/REPLAY_LABORATORY.md) |
| Validation methods, baselines, and limitations | [Scientific validation](docs/experiments/SCIENTIFIC_VALIDATION.md) |

Twinie is designed for local, single-user research. Uploads and active analysis artifacts live in memory. Saved records persist on disk. The default discovery route often leaves orientations unresolved, and some synthetic scenarios show below-nominal interval coverage. See the [validation limitations](docs/experiments/SCIENTIFIC_VALIDATION.md#6-limitations) before interpreting an effect.

## Development

Run the backend tests from the repository root with the virtual environment active.

```sh
python -m pip install ./packages/twinie-mcp
python -m pytest -q
```

Run the frontend checks from `apps/web` after installing dependencies. The Playwright suite uses installed Chrome and starts the local API and dashboard.

```sh
npm run typecheck
npm test
npm run build
npm run e2e
```

Run the full synthetic evaluation separately with `bash scripts/reproduce_validation.sh`.

## License

All rights reserved. See [LICENSE](LICENSE).
