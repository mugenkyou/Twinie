---
description: Environment variables and configuration files for Twinie.
---
# Configuration

Copy `.env.example` to `.env` (git-ignored) for local overrides. The engine and the MCP server read **no** environment variables other than the optional `TWINIE_DATA_DIR`, and need no API keys.

| Variable | Used by | Default | Purpose |
|---|---|---|---|
| `TWINIE_DATA_DIR` | API, MCP | `data/` in a checkout, `~/.twinie/data` when installed | Where saved investigations, runs, counterfactuals, routing decisions, experiments and causal memory are written |
| `TWINIE_MAX_UPLOAD_MB` | API | `25` | Largest accepted CSV upload |
| `TWINIE_CORS_ORIGINS` | API | local Vite origins | Comma-separated allowed browser origins |
| `TWINIE_CORS_ORIGIN_REGEX` | API | unset | Regex for dynamic origins such as preview deployments |
| `TWINIE_API_URL` | Dashboard dev server | `http://127.0.0.1:8000` | Proxy target for `/api` |
| `VITE_API_BASE_URL` | Dashboard build | empty | Production API origin; inlined at build time |
| `GEMINI_API_KEY` | API only | unset | Enables the Investigation Copilot. **Server-side only; never prefix with `VITE_`.** |
| `TWINIE_GEMINI_MODEL` | API only | `gemini-2.5-flash` | Copilot model |
| `TWINIE_PYTHON`, `TWINIE_RUNTIME_DIR`, `TWINIE_MCP_HOME` | `twinie-mcp` launcher | auto-detected | Python interpreter and runtime location ([MCP installation](mcp/installation.md)) |

## Files

| File | Purpose |
|---|---|
| `config/simulator.yaml` | Simulator noise, limits, coefficients, regime shift step |
| `config/scenarios/noisier_sensors.yaml` | Alternative simulator parameterisation used by scenario B evaluations |
| `requirements-lock.txt` | Exact tested Python versions |
| `render.yaml` | Render backend blueprint |
| `apps/web/vercel.json` | Vercel SPA settings |

Discovery behaviour is configured per request through `DiscoveryConfig` (`engine/discovery/config.py`): `algorithm` (`fci`, `pc`), `ci_test` (`kci`, `fisherz`, `fisherz_power`), `max_samples`, `min_detectable_effect`, `enforce_setpoint_tiers`, `min_failure_events` and others. NeuroRoute proposes a configuration; see [NeuroRoute](neuroroute.md).

## Keeping keys safe

Put `GEMINI_API_KEY` only in the API server's environment (a shell variable, a `.env` file that is not committed, or the hosting provider's secret store). Do not place it in source files, the dashboard build, or an MCP client configuration committed to a repository.
