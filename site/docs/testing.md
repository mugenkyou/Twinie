---
description: How to run Twinie's Python, web and MCP launcher tests, and the results of the runs made for this documentation.
---
# Testing

Passing software tests say the code behaves as specified. They do not say the causal methods are accurate; those are separate measurements ([Benchmark results](benchmarks.md)).

## Commands

```powershell
# Python: engine, application service, API, MCP server (testpaths and pythonpath are set in pyproject.toml)
.\.venv\Scripts\python.exe -m pytest -q

# Web: type check, unit tests, end-to-end
cd apps/web
npm run typecheck
npm test              # vitest run
npm run e2e           # playwright test (needs browsers installed)

# MCP launcher
npm run test:mcp      # from the repository root; node --test
```

CI is defined in `.github/workflows/ci.yml`; `validation.yml` is a separate workflow for the validation runs.

## Results recorded for this site

Run on Windows, Python 3.13.5, Node 22.18, on the `demo-ui` branch with uncommitted changes, while the working tree was still being edited.

| Suite | Result |
|---|---|
| Python `pytest -q` | **472 passed, 2 failed** in 287 s |
| Web `npm test` (vitest) | 64 passed (10 files) |
| MCP launcher `npm run test:mcp` | 4 passed |
| Web type check, build, Playwright | Not run for this site |

The two Python failures are both in `tests/test_mcp_server.py`. `test_load_telemetry_csv_returns_registered_metadata` asserts an exact list of tool names that does not yet include the two tools added in the working tree (`load_factory_scenario`, `generate_hypotheses`). `test_stdio_client_end_to_end_mcp_workflow` failed with a task-group error that was not diagnosed. Treat both as open until the uncommitted work is finished.

`PROGRESS.md` records an earlier run of 461 passed and 1 failed, and 62 web tests; the numbers above supersede them for this site.

## What the tests protect

- The engine and MCP server never import `twinie.evaluation` or the simulator ground truth.
- The canonical scenario files match the generator (`scripts/generate_factory_scenario.py --check`, also tested in `tests/test_factory_scenario.py`).
- Benchmark result files exist and parse (`tests/test_validation_results.py`).
- Write-once stores and report/model consistency (`tests/test_scm_consistency.py`).
