# apps/

| App | Path |
|---|---|
| HTTP API (FastAPI) | `api/twinie_api/` |
| Dashboard (React + TypeScript + Vite) | `web/` |

The API and the MCP server (`src/twinie/integrations/mcp/`) are thin adapters over one application service,
`src/twinie/application/service.py` (`TwinieService`). Neither holds causal logic of its own, and
`tests/test_application.py` asserts that they return identical results.

Install, run and test commands are in the repository [README](../README.md). API docs while running:
http://127.0.0.1:8000/docs. Configuration: `../.env.example` and `web/.env.example`. Deployment guide (Vercel + Render): [docs/DEPLOYMENT.md](../docs/DEPLOYMENT.md).

## Persistence

Saved investigations, investigation runs, counterfactuals, execution records, routing decisions, replay experiments and causal memory
are files under `$TWINIE_DATA_DIR` (default `data/` in a checkout). Point the API and the MCP server at the same
directory to share them. Loaded datasets and their discovery reports, models, identifications and estimates are held
in memory and are lost when the process restarts.

## Observed-row counterfactuals

`POST /api/counterfactuals` accepts `estimate_id`, the zero-based `reference_row` within its registered dataset or window,
and `assumptions_confirmed`. A requester confirms that fitting rows are independent within one regime, that adjustment
variables are valid pre-treatment inputs, and that the unit's disturbance is additive and invariant under the treatment
change. The registered estimate must be formally identified, supported, continuous-outcome, and accompanied by an interval.
The baseline must equal the treatment observed in the reference row, and the target must be distinct and locally supported.

Use `GET /api/counterfactuals/{counterfactual_id}` to reload the write-once result after a restart. The saved record preserves
the reference row, contrast, dataset fingerprint, parent window when applicable, upstream graph/model/estimate identifiers,
adjustment set, assumptions, disturbance handling, and fit diagnostics. Older v1 records may omit the expanded fitting-data
metadata, limitations and interval interpretation fields.

The evidence class is `MODEL_BASED_COUNTERFACTUAL` for a fitted scenario. Its 95% interval is a percentile pairs bootstrap
conditional on the chosen form and preparation. It excludes selection uncertainty, structural misspecification, and hidden
confounding. The result describes one observed row under a fitted model. Formal identification of a population estimand is
a separate operation. An unsupported request with valid types returns `UNSUPPORTED_EFFECT`, a specific reason, and no
predicted outcome or interval. Malformed input and unknown records use the usual HTTP errors. Known simulator lineage is
labelled synthetic.

## Browser tests

`npx playwright test` starts the API with `TWINIE_DATA_DIR=apps/web/test-results/e2e-data` unless a server is already
on port 8000, and drives the installed Chrome (`channel: "chrome"`). Product screenshots are not part of the normal
run; `TWINIE_SHOWCASE=1 npx playwright test e2e/showcase.spec.ts` regenerates `docs/screenshots/`.
