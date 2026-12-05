# twinie-mcp

**Causal intelligence for your AI coding assistant.**

`twinie-mcp` connects MCP-compatible AI clients (such as OpenAI Codex, Claude Code, and other stdio MCP hosts) to [Twinie](https://github.com/mugenkyou/Twinie)'s Python causal discovery, identification, estimation, and investigation engine.

This npm package is a lightweight Node.js launcher and distribution wrapper. It does not reimplement causal algorithms or `TwinieService`; instead, it bundles the `twinie` and `twinie-mcp` Python wheels, manages an isolated Python runtime, and runs the existing Python MCP server (`twinie.integrations.mcp`) over stdio.

## Quick installation

Run directly with `npx` (no repository clone required):

```bash
npx -y twinie-mcp
```

Or install globally to use the `twinie-mcp` CLI command directly:

```bash
npm install -g twinie-mcp
twinie-mcp
```

Pre-warm the isolated Python runtime before connecting an MCP client:

```bash
npx -y twinie-mcp --setup
```

> On first launch, `twinie-mcp` creates an isolated Python virtual environment, installs the bundled `twinie` and `twinie-mcp` wheels along with their PyPI dependencies (`numpy`, `pandas`, `causal-learn`, `mcp`, `pydantic`, `PyYAML`, etc.), and caches the environment for fast subsequent startups.

## Key capabilities

- **Telemetry ingestion & monitoring**: Load local CSV files or Twinie's built-in factory simulator, inspect column summaries (without exposing raw rows), slice operating windows, declare variable specifications, align operational events, and check data quality or regime shifts.
- **Adaptive discovery & causal graphs**: Recommend discovery configurations deterministically, discover Partial Ancestral Graphs (PAGs/CPDAGs via FCI/KCI or PC/Fisher-Z) while preserving unresolved `CIRCLE` endpoints, freeze immutable graph snapshots, and measure edge recurrence across subsampling seeds.
- **Identification, estimation & abstention**: Build conservative partial structural causal models (`PartialSCM`), evaluate PAG-GAC identifiability, and estimate total causal contrasts—returning explicit abstentions and caveats rather than guessing when assumptions fail.
- **Counterfactuals & simulator what-ifs**: Fit model-based observed-row counterfactuals under explicit structural assumptions, run paired common-random-number simulations on the synthetic factory, and screen controllable intervention candidates against bounds.
- **Persisted investigations & causal memory**: Run end-to-end or background-tracked investigations, persist write-once investigation records with integrity checks, compare runs side by side, and query the causal memory ledger with regime and contradiction tracking.

## Requirements

- **Node.js** 18+
- **Python** 3.11+ (or [`uv`](https://docs.astral.sh/uv/) on `PATH`)
- **Internet access** on first launch to download Python dependencies from PyPI into the cached isolated environment

## Codex configuration

Add via the Codex CLI:

```bash
codex mcp add twinie -- npx -y twinie-mcp
```

Or add directly to `~/.codex/config.toml`:

```toml
[mcp_servers.twinie]
command = "npx"
args = ["-y", "twinie-mcp"]
```

To persist investigations, routing decisions, and causal memory in a custom directory:

```toml
[mcp_servers.twinie]
command = "npx"
args = ["-y", "twinie-mcp"]

[mcp_servers.twinie.env]
TWINIE_DATA_DIR = "/path/to/twinie-data"
```

## Claude Code configuration

Add via the Claude Code CLI:

```bash
claude mcp add --transport stdio twinie -- npx -y twinie-mcp
```

Or configure in `.mcp.json` / `~/.claude.json`:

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

## Generic MCP client configuration

Any MCP client that supports stdio servers can launch `twinie-mcp` via `npx`:

```json
{
  "mcpServers": {
    "twinie": {
      "command": "npx",
      "args": ["-y", "twinie-mcp"],
      "env": {
        "TWINIE_DATA_DIR": "/path/to/twinie-data"
      }
    }
  }
}
```

> **Windows note**: If an MCP host does not resolve `.cmd` shims automatically when spawning `npx`, configure `"command": "cmd"` with `"args": ["/c", "npx", "-y", "twinie-mcp"]`.

## Available MCP tools

The server exposes **41 tools** (plus 4 read-only resources and 3 workflow prompts) implemented in [`src/twinie/integrations/mcp/server.py`](https://github.com/mugenkyou/Twinie/blob/main/src/twinie/integrations/mcp/server.py).

### Data and telemetry

| Tool | Description |
|---|---|
| `load_telemetry` | Load observable telemetry from a local CSV file or the built-in simulator. Returns a `dataset_id`. |
| `list_datasets` | List telemetry datasets registered in this session with their metadata and lineage. |
| `describe_dataset` | Dataset metadata plus per-column summary statistics (no raw rows). |
| `create_window` | Register rows `[start, end)` of a dataset as a new child dataset (an observation window). The label becomes the regime label used by discovery. |
| `assess_data_quality` | Assess the quality of a registered telemetry dataset without modifying it. |
| `assess_regime_shift` | Compare two explicit, non-overlapping telemetry windows for statistical regime shifts. |
| `set_dataset_specification` | Declare variable ids, units, types, physical bounds, roles, row clock, missing-value policy, background knowledge, and user-confirmed assumptions. Versioned by data fingerprint. |
| `get_dataset_capabilities` | Report what Twinie can and cannot run for a dataset given its saved specification (`SUPPORTED` means runnable, not identifiable). |
| `ingest_events` | Save operational events (maintenance, alarms, setpoint changes, shutdowns) for a dataset with UTC normalisation; unusable events, duplicates, and out-of-order counts are reported. |
| `align_events` | Place a saved event set onto a dataset's declared row clock (alignment is context, not causal evidence). |

### Causal discovery and routing

| Tool | Description |
|---|---|
| `recommend_discovery_config` | Deterministically recommend a supported discovery configuration from data quality, regime checks, size, confirmed assumptions, evaluation evidence, and routing history. |
| `get_routing_decision` | Retrieve one stored routing decision with its acceptances and recorded discovery outcomes. |
| `list_routing_decisions` | List routing decision history, newest first, optionally filtered by dataset. |
| `accept_routing_decision` | Record explicit user acceptance of a recommended configuration (`acknowledge_setpoint_exogeneity=true` required for setpoint-tier routes). |
| `discover_causal_graph` | Discover a PAG/CPDAG from a registered dataset (defaults: FCI/KCI, 400 rows, no setpoint tiers; optional `known_boundary_positions` provenance). |
| `get_discovery_report` | Return a discovery report (graph edges with endpoint marks, assumptions, limitations) and the full configuration used. |

### Graph analysis and snapshots

| Tool | Description |
|---|---|
| `build_partial_scm` | Build a conservative `PartialSCM` from a registered dataset and discovery report. |
| `create_graph_snapshot` | Freeze a discovery report as an immutable graph snapshot with dataset fingerprint, specification version, algorithm versions, and per-edge provenance. |
| `compute_snapshot_stability` | Re-run discovery on a snapshot's data across multiple subsampling seeds and record how often each edge recurs. |
| `list_graph_snapshots` | List graph snapshots for a dataset and its windows, newest first. |
| `compare_graph_snapshots` | Compare two graph snapshots (unchanged, added, removed, mark-changed, not-comparable edges) with unresolved-endpoint and config-diff annotations. |

### Investigation and execution

| Tool | Description |
|---|---|
| `run_investigation` | Run the full pipeline for one causal question (quality, regime fit, routing, discovery, partial SCM, identification, estimation when identified, conditional-slope diagnostic, causal memory). Stops at `needs_acceptance` without an accepted `routing_decision_id`. |
| `start_investigation` | Start the same unified investigation in a process-local background thread and return a `run_id` immediately. |
| `get_execution` | Read a live or finished investigation execution by `run_id`, including stage statuses, measured durations, and ordered events. |
| `get_investigation_run` | Retrieve one stored unified investigation result with its integrity check. |
| `list_investigation_runs` | List unified investigation history, newest first, optionally filtered by dataset. |

### Identification, estimation, counterfactuals, and interventions

| Tool | Description |
|---|---|
| `identify_intervention` | Evaluate PAG-GAC identification for a treatment and outcome using registered artifacts. |
| `estimate_causal_effect` | Estimate a supported total causal contrast from registered artifacts, or return an abstention with its reason. |
| `fit_counterfactual` | Evaluate one observed row using a supported continuous contrast under explicit same-regime, pre-treatment, and invariant-disturbance confirmations (`MODEL_BASED_COUNTERFACTUAL` or abstention). |
| `get_counterfactual` | Retrieve a saved observed-row counterfactual with assumptions, provenance, diagnostics, and evidence class. |
| `simulate_intervention` | Simulator-only paired what-if using common random numbers for `machine_load_setpoint` or `coolant_setpoint` on a simulator dataset (`simulation_only: true`). |
| `recommend_intervention` | Screen up to 5 candidate settings for a controllable variable against bounds, direction, and step limits, ranking by evidence (`IDENTIFIED`, `SIMULATOR_ONLY`, or `NOT_SUPPORTED`). Does not execute or approve actions. |
| `get_recommendation` | Retrieve one saved recommendation with candidates, evidence, limits, and any recorded human decisions. |

### History, causal memory, and reporting

| Tool | Description |
|---|---|
| `save_investigation` | Save a write-once investigation record linking dataset, report, model, identification, and optional estimate. |
| `get_investigation` | Retrieve a saved investigation record (read-only). |
| `list_investigations` | List saved investigations, newest first, with optional search query `q`. |
| `compare_investigations` | Descriptive side-by-side comparison of two saved investigations (config, graph edges, identification, estimates; no statistical test). |
| `search_causal_memory` | Search the advisory causal memory ledger by treatment, outcome, variables, or claim status, optionally comparing operating regimes against a `dataset_id`. |
| `get_causal_claim` | Retrieve one causal claim with its status history, supporting evidence, assumptions, contradictions, and warnings. |
| `list_memory_contradictions` | List opposing effect directions for the same treatment and outcome, classified by disagreement or regime/assumption differences. |
| `review_causal_claim` | Append a user's explicit decision marking a claim `superseded` or `invalidated` with a reason (evidence is never deleted). |

### MCP resources and prompts

- **Resources**: `twinie://datasets/{dataset_id}/reports/{report_id}/models/{model_id}/graph` (and deprecated alias `twinie://...`), `twinie://investigations`, `twinie://investigations/{investigation_id}`.
- **Prompts**: `investigate_industrial_failure`, `investigate_causal_effect`, `review_investigation_comparison`.

## Example workflows

Ask your AI coding assistant using natural prompts backed directly by Twinie's MCP tools:

- **Load and inspect telemetry**:
  > "Load Twinie's built-in factory simulator (`load_telemetry` with `source="simulator"`), inspect column summaries with `describe_dataset`, and run `assess_data_quality`."
- **Investigate relationships between metrics**:
  > "Check for a regime shift between rows `[0, 5000)` and `[5000, 10000)` using `assess_regime_shift`, slice the pre-shift window with `create_window`, and run `run_investigation` for `coolant_setpoint` -> `temperature`. Show me the routing recommendation before accepting it."
- **Discover a causal graph**:
  > "Run `recommend_discovery_config` on my loaded dataset, let me review the eligible configurations, and after I accept, run `discover_causal_graph` and `build_partial_scm`."
- **Compare graph stability**:
  > "Create a snapshot with `create_graph_snapshot`, run `compute_snapshot_stability` across multiple seeds to check edge recurrence, and compare two windows with `compare_graph_snapshots`."
- **Simulate an intervention**:
  > "Using the simulator dataset, run `simulate_intervention` for `machine_load_setpoint` at `0.25` and compare the paired synthetic deltas against baseline."
- **Examine counterfactual outcomes**:
  > "After an `IDENTIFIED` estimate is produced, walk me through the structural assumptions for `fit_counterfactual` on row `12` and retrieve the saved scenario with `get_counterfactual`."
- **Review investigation evidence**:
  > "List saved runs with `list_investigations`, compare two runs with `compare_investigations`, and check `search_causal_memory` and `list_memory_contradictions` for prior findings on `coolant_setpoint` -> `temperature`."

## Architecture

```text
AI client (Codex, Claude Code, ...)
   │  MCP stdio (JSON-RPC on stdin/stdout; diagnostics on stderr)
   ▼
Node.js launcher (`npx -y twinie-mcp` / `bin/twinie-mcp.js`)
   │  Detects Python 3.11+ / uv, manages cached venv, installs bundled wheels
   ▼
Isolated Python runtime (`twinie_mcp` + `twinie`)
   │  Calls `twinie.integrations.mcp.server.main`
   ▼
Python MCP server (`TwinieServer` / `FastMCP`)
   │
   ▼
Shared `TwinieService` ──▶ Causal engine (simulator, discovery, PartialSCM, identification, estimation) & stores
```

Twinie's Python engine, `TwinieService`, and MCP tool definitions remain the single source of truth. The npm package only distributes the Node.js bootstrapper and prebuilt pure-Python wheels (`twinie` and `twinie-mcp`) so users can start the server without cloning the repository.

## Runtime caching and environment variables

On first run, `twinie-mcp` creates an isolated Python virtual environment in a platform cache directory and writes `.twinie-mcp-stamp.json` (keyed by package version and SHA-256 hashes of the bundled wheels). Subsequent runs verify the stamp and start the server without reinstalling dependencies. Concurrent startups are serialized via `.twinie-mcp-install.lock`.

| Platform | Default runtime directory |
|---|---|
| Windows | `%LOCALAPPDATA%\twinie-mcp\runtime` |
| macOS | `~/Library/Caches/twinie-mcp/runtime` |
| Linux | `${XDG_CACHE_HOME:-~/.cache}/twinie-mcp/runtime` |

Supported environment variables and CLI flags:

| Variable / Flag | Purpose |
|---|---|
| `TWINIE_DATA_DIR` | Directory where saved investigations, routing decisions, and causal memory are stored (defaults to `~/.twinie/data` when installed). |
| `TWINIE_PYTHON` | Path to a Python >= 3.11 interpreter used to create the isolated runtime. |
| `TWINIE_RUNTIME_DIR` | Override directory for the isolated Python virtual environment. |
| `TWINIE_MCP_HOME` | Base directory used as `<TWINIE_MCP_HOME>/runtime` when `TWINIE_RUNTIME_DIR` is not set. |
| `--setup` | Create/update the isolated Python runtime and verify imports without starting the stdio server. |
| `--version`, `-v` | Print package version and exit. |
| `--help`, `-h` | Print CLI usage and environment variables and exit. |

## Troubleshooting

- **First launch takes 15–60 seconds / client startup timeout**: First launch downloads and installs `numpy`, `scipy`, `pandas`, `causal-learn`, and `mcp` into the cached venv. Run `npx -y twinie-mcp --setup` once in your terminal beforehand so client connections start from the warm cache.
- **`Python 3.11 or newer is required`**: Install Python 3.11+ (from python.org or your OS package manager) or install `uv`, or point `TWINIE_PYTHON` at a valid Python 3.11+ binary.
- **Linux `ensurepip` / missing `pip` in `venv`**: Install your distribution's `python3-venv` package (e.g. `sudo apt install python3-venv`) or install `uv`.
- **Clean reinstall of the Python runtime**: Delete the runtime directory (`TWINIE_RUNTIME_DIR` or the platform default above) and re-run `npx -y twinie-mcp --setup`.
- **Stdio / protocol safety**: All Node.js diagnostics, `pip`/`uv` output, and Python logs (`logging` and `causal-learn` output) are routed to `stderr`; `stdout` is strictly reserved for MCP JSON-RPC frames.

## Development and local testing

From `packages/mcp` inside a Twinie repository checkout:

```bash
npm run build           # Build twinie & twinie-mcp wheels into dist/wheels/
npm test                # Run Node.js launcher unit tests
npm pack --dry-run      # Inspect exact tarball contents
```

To verify the CLI entrypoint locally without publishing:

```bash
node bin/twinie-mcp.js --help
node bin/twinie-mcp.js --setup
```

## License

All rights reserved. See [LICENSE](https://github.com/mugenkyou/Twinie/blob/main/LICENSE) in the Twinie repository (copied into the published npm tarball during `npm run build`).

## Links

- [Twinie Repository](https://github.com/mugenkyou/Twinie)
- [Root README](https://github.com/mugenkyou/Twinie/blob/main/README.md)
- [MCP Integration Architecture](https://github.com/mugenkyou/Twinie/blob/main/docs/architecture/MCP_INTEGRATION.md)
- [Python MCP Server Source](https://github.com/mugenkyou/Twinie/blob/main/src/twinie/integrations/mcp/server.py)
- [Dataset Context & Specifications](https://github.com/mugenkyou/Twinie/blob/main/docs/architecture/DATASET_CONTEXT.md)
- [Investigation Intelligence](https://github.com/mugenkyou/Twinie/blob/main/docs/architecture/INVESTIGATION_INTELLIGENCE.md)
- [Scientific Validation](https://github.com/mugenkyou/Twinie/blob/main/docs/experiments/SCIENTIFIC_VALIDATION.md)
