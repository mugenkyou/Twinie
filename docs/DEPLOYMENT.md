# Deploying Twinie

Twinie deploys as two independent web services sharing no hosted state with the local stdio MCP package:

```text
Browser ──▶ Vercel (apps/web, static Vite SPA)
               │  HTTPS (VITE_API_BASE_URL + CORS)
               ▼
            Render (apps/api, FastAPI + uvicorn --workers 1)
               │
               ├── In-memory session datasets & live executions
               └── Persistent disk ($TWINIE_DATA_DIR, saved investigations & causal memory)
```

> **MCP note**: `packages/mcp` (`npx -y twinie-mcp`) and `packages/twinie-mcp` are local stdio MCP launchers for AI coding assistants (Codex, Claude Code). They are **not** deployed as a hosted HTTP service on Render or Vercel.

## Environment variables

| Variable | Where | Default | Purpose |
|---|---|---|---|
| `VITE_API_BASE_URL` | Vercel (`apps/web`) | `""` (uses `/api` Vite proxy locally) | Origin of the deployed FastAPI API, e.g. `https://twinie-api.onrender.com`. |
| `TWINIE_API_URL` | Local `apps/web` dev/preview | `http://127.0.0.1:8000` | Proxy target for `/api` in `apps/web/vite.config.ts`. |
| `TWINIE_CORS_ORIGINS` | Render (`apps/api`) | Local Vite origins (`127.0.0.1`/`localhost` `:5173`, `:4173`) | Comma-separated allowed browser origins, e.g. `https://twinie.vercel.app`. |
| `TWINIE_CORS_ORIGIN_REGEX` | Render (`apps/api`) | unset | Optional regex for dynamic origins such as Vercel previews, e.g. `https://twinie-.*\.vercel\.app`. |
| `TWINIE_DATA_DIR` | Render (`apps/api`) | `data/` in checkout or `~/.twinie/data` | Directory for write-once saved investigations, runs, counterfactuals, routing decisions, experiments, and causal memory. |
| `TWINIE_MAX_UPLOAD_MB` | Render (`apps/api`) | `25` | Maximum CSV upload size in MiB. |

## 1. Backend deployment on Render

The repository includes [render.yaml](../render.yaml) at the root:

- **Runtime**: Python (`3.13.5` via `PYTHON_VERSION`)
- **Build command**: `pip install -r requirements-lock.txt -e ".[api]"`
- **Start command**: `uvicorn twinie_api.main:app --app-dir apps/api --host 0.0.0.0 --port $PORT --workers 1`
- **Health check path**: `/api/health`
- **Persistent disk**: mounted at `/var/data/twinie` with `TWINIE_DATA_DIR=/var/data/twinie`

### Steps

1. In Render, create a new **Blueprint** (or **Web Service**) from this GitHub repository.
2. Confirm the build/start commands and `/api/health` health check from `render.yaml`.
3. Set `TWINIE_CORS_ORIGINS` to your deployed Vercel URL (for example `https://your-app.vercel.app`), and optionally `TWINIE_CORS_ORIGIN_REGEX` if you use Vercel preview URLs.
4. Keep `--workers 1`: `TwinieService` stores loaded session datasets and background investigation executions in process memory, so running multiple Uvicorn workers would split session state across processes.
5. **Storage note**: Render persistent disks require a paid plan (`starter` in `render.yaml`). If testing on Render's free plan, remove the `disk:` block and `plan: starter` and set `TWINIE_DATA_DIR=/tmp/twinie-data`; saved records will then reset whenever the free instance spins down or redeploys.

Verify the deployed backend directly:

```bash
curl https://<your-render-service>.onrender.com/api/health
```

## 2. Frontend deployment on Vercel

The frontend includes [apps/web/vercel.json](../apps/web/vercel.json) with Vite build settings and an SPA rewrite (`/(.*) -> /index.html`) so refreshing pages such as `/overview`, `/investigate`, or `/history` loads the application cleanly.

### Steps

1. In Vercel, import this GitHub repository and set **Root Directory** to `apps/web`.
2. Vercel reads `apps/web/vercel.json` (`npm run build`, output directory `dist`).
3. Add environment variable `VITE_API_BASE_URL` set to your Render backend URL (for example `https://<your-render-service>.onrender.com`).
4. Deploy (or redeploy after updating `VITE_API_BASE_URL`, since Vite inlines `VITE_*` variables at build time).
5. Ensure your Render service's `TWINIE_CORS_ORIGINS` matches the exact Vercel URL (without a trailing slash, though the backend strips trailing slashes automatically).

## 3. Local development

Run the API and Vite dashboard in two terminals using the local `/api` proxy (leave `VITE_API_BASE_URL` unset locally):

```powershell
# Terminal 1 (API)
.\.venv\Scripts\python.exe -m uvicorn twinie_api.main:app --app-dir apps/api --host 127.0.0.1 --port 8000

# Terminal 2 (Dashboard)
npm run dev:web
```
