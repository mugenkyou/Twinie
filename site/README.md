# Twinie documentation site

A static documentation site for Twinie. It is independent of the Twinie web app: separate `package.json`, separate build, separate deployment.

## Build

Requires Node 18+ (the only dependency is `marked`).

```powershell
cd site
npm install
npm run build        # landing/ template + docs/*.md + nav.json -> dist/index.html and dist/docs/*.html (old flat URLs redirect)
npm run validate     # link, image, nav and evidence checks (Python 3)
```

The landing page is `landing/index.tpl.html`; documentation lives under `/docs/`. Open `dist/index.html` in a browser, or serve `dist/` with any static server. All links are relative, so it also works from a sub-path.

## Regenerating data-driven pages

Reference pages and figures are generated from the repository, not written by hand. From the **repository root** with the project virtual environment:

```powershell
.\.venv\Scripts\python.exe site/scripts/generate-reference.py          # MCP tools/resources/prompts and REST routes
.\.venv\Scripts\python.exe site/scripts/generate-benchmark-figures.py  # figures and tables from results/
.\.venv\Scripts\python.exe site/scripts/make-diagrams.py               # SVG diagrams
```

| Script | Reads | Writes |
|---|---|---|
| `generate-reference.py` | live `create_server()` and FastAPI `app` | `data/mcp.json`, `data/openapi.json`, `docs/_generated/mcp-*.md`, `api-routes.md` |
| `generate-benchmark-figures.py` | `results/discovery_reliability.json`, `results/sweep/sweep_fisherz_full.csv` | `public/benchmarks/*.png`, `docs/_generated/bench-*.md`, `data/benchmarks.json` |
| `make-diagrams.py` | none | `public/diagrams/*.svg` |
| `make-landing-assets.py` | simulator telemetry CSV, scenario and oracle files | `landing/hero-visual.html`, `landing/edge-types.html` |
| `validate-docs.py` | everything above | exit code |

Counts such as the number of MCP tools appear in prose as `{{mcp_tools}}`, `{{mcp_resources}}`, `{{mcp_prompts}}` and `{{api_operations}}`; the build fills them from `data/`. Tables are pulled in with `<!-- include: _generated/... -->`.

## Adding a page

1. Create `docs/<slug>.md` with a front-matter block containing `description:`.
2. Add `["<slug>", "Title"]` to `nav.json`.
3. Link between pages with relative `.md` paths; the build rewrites them to `.html`.

## Deployment

No hosting is configured in the repository. Publish `site/dist/` to any static host.

## Evidence policy

Every benchmark number comes from a file in `results/`. Anything taken from prose notes (`PROGRESS.md`) is labelled as an engineering observation. All data are synthetic.
