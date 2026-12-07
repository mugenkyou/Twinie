---
description: The Twinie REST API, generated from the FastAPI OpenAPI schema.
---
# REST API

The API is the FastAPI application in `apps/api/twinie_api/main.py`. A running server exposes the live schema at `/docs` (Swagger UI) and `/openapi.json`; this page is regenerated from it by `site/scripts/generate-reference.py`, so it should not drift from the code.

- **Authentication:** none is implemented. Run it on a trusted network.
- **Errors:** unknown ids return `404` with `{"detail": "Unknown dataset_id 'nope'."}`; invalid bodies return `422` with a `detail` list of validation errors; the Copilot returns `503` when unavailable.
- **State:** datasets and live executions are in process memory; run a single worker ([Deployment](deployment.md)).

## Example requests

```bash
curl http://127.0.0.1:8000/api/health
# {"status":"ok","service":"twinie-api","version":"0.1.0","datasets":0,"investigations":54,"investigation_runs":68}

curl -X POST http://127.0.0.1:8000/api/datasets/simulator \
  -H "Content-Type: application/json" -d '{"sample_count": 1000, "seed": 42}'
# {"dataset_id":"ds_…","source":"simulator","label":"simulator seed=42","row_count":1000,"columns":[…], …}

curl http://127.0.0.1:8000/api/datasets/nope
# 404 {"detail":"Unknown dataset_id 'nope'."}
```

The first two responses above were captured from the current code with the test client; counts depend on the local `data/` directory.

## Routes ({{api_operations}} operations)

<!-- include: _generated/api-routes.md -->

Request bodies are Pydantic models in `apps/api/twinie_api/schemas.py`; their full field lists are in the live `/openapi.json` under `components.schemas`.
