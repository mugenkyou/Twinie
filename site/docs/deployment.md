---
description: Deploying the Twinie API (Render), dashboard (Vercel), MCP package (npm) and this documentation site.
---
# Deployment

Twinie deploys as two independent web services. The MCP package is a local stdio launcher and is **not** hosted. This documentation site is a third, separate static deployment. Source: `docs/DEPLOYMENT.md`, `render.yaml`, `apps/web/vercel.json`.

```text
Browser -> Vercel (apps/web, static Vite SPA)
             | HTTPS (VITE_API_BASE_URL + CORS)
             v
          Render (apps/api, FastAPI + uvicorn --workers 1)
             |- in-memory datasets and live executions
             '- persistent disk ($TWINIE_DATA_DIR)
```

## API on Render (`render.yaml`)

| Setting | Value |
|---|---|
| Runtime / Python | Python, `PYTHON_VERSION=3.13.5` |
| Plan | `starter` (needed for the persistent disk) |
| Build | `pip install -r requirements-lock.txt -e ".[api]"` |
| Start | `uvicorn twinie_api.main:app --app-dir apps/api --host 0.0.0.0 --port $PORT --workers 1` |
| Health check | `/api/health` |
| Disk | `twinie-data`, 1 GB at `/var/data/twinie` (`TWINIE_DATA_DIR`) |
| Secrets to set | `TWINIE_CORS_ORIGINS` (your frontend origin), optionally `TWINIE_CORS_ORIGIN_REGEX`, `GEMINI_API_KEY` |

Keep `--workers 1`: datasets and live executions live in process memory, so several workers would split state. On a free plan, remove the `disk:` block and set `TWINIE_DATA_DIR=/tmp/twinie-data`; saved records then vanish when the instance restarts.

## Dashboard on Vercel (`apps/web/vercel.json`)

Set the project root to `apps/web`. It builds with `npm run build` into `dist` and rewrites every path to `/index.html` (SPA). Set `VITE_API_BASE_URL` to the Render URL and redeploy after changing it, because Vite inlines it at build time.

## Verify

```bash
curl https://<your-render-service>.onrender.com/api/health
```

Then load the dashboard and upload `telemetry.csv`; a CORS error means `TWINIE_CORS_ORIGINS` does not match the dashboard origin exactly.

## MCP package

`packages/mcp` publishes to npm as `twinie-mcp` (version 0.1.1 at the time of writing; `npm view twinie-mcp` confirmed it is published). The package bundles Python wheels in `dist/wheels/` and the launcher creates a virtual environment on first run ([MCP installation](mcp/installation.md)). Build and test: `npm run build:mcp`, `npm run test:mcp`.

## This documentation site

`site/` is independent of the app. It builds to static HTML (`npm run build` in `site/`, output `site/dist/`) and can be hosted on any static host. No hosting for it is configured in the repository; `site/README.md` explains the build.

## Known hosting constraints

- Single-worker API; no horizontal scaling without moving session state out of memory.
- KCI discovery is slow (seconds to minutes) and runs in a background thread per execution.
- No authentication on the API.
