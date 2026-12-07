"""Extract the MCP tool/resource/prompt catalogue and the FastAPI OpenAPI schema from the live code.

Run from the repository root with the project venv:
    .venv/Scripts/python.exe site/scripts/generate-reference.py
Writes site/data/mcp.json and site/data/openapi.json (the single source for the reference pages).
"""
import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "site" / "data"
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "apps" / "api")]


async def mcp_catalogue() -> dict:
    from twinie.integrations.mcp.server import create_server

    server = create_server(Path(tempfile.mkdtemp()))
    tools = [t.model_dump(mode="json", exclude_none=True) for t in await server.list_tools()]
    res = [r.model_dump(mode="json", exclude_none=True) for r in await server.list_resources()]
    tpl = [r.model_dump(mode="json", exclude_none=True) for r in await server.list_resource_templates()]
    prompts = [p.model_dump(mode="json", exclude_none=True) for p in await server.list_prompts()]
    return {"tools": tools, "resources": res, "resource_templates": tpl, "prompts": prompts}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    cat = asyncio.run(mcp_catalogue())
    (OUT / "mcp.json").write_text(json.dumps(cat, indent=1), encoding="utf-8")
    from twinie_api.main import app

    (OUT / "openapi.json").write_text(json.dumps(app.openapi(), indent=1), encoding="utf-8")
    ops = sum(len(v) for v in app.openapi()["paths"].values())
    print(f"tools={len(cat['tools'])} resources={len(cat['resources'])} templates={len(cat['resource_templates'])} "
          f"prompts={len(cat['prompts'])} api_operations={ops}")


if __name__ == "__main__":
    main()


# ---- markdown fragments (included by docs pages through <!-- include: ... -->) ----
def _type(s: dict) -> str:
    if "anyOf" in s:
        return " or ".join(sorted({_type(x) for x in s["anyOf"]}))
    if s.get("type") == "array":
        return f"array of {_type(s.get('items', {}))}"
    return s.get("type") or ("enum: " + ", ".join(map(str, s["enum"])) if "enum" in s else "any")


def _params(schema: dict) -> str:
    props, req = schema.get("properties", {}), set(schema.get("required", []))
    if not props:
        return "_No parameters._\n"
    rows = ["| Parameter | Type | Required | Default |", "|---|---|---|---|"]
    for n, s in props.items():
        d = s.get("default", "")
        rows.append(f"| `{n}` | {_type(s)} | {'yes' if n in req else 'no'} | {'`' + json.dumps(d) + '`' if n not in req else ''} |")
    return "\n".join(rows) + "\n"


def write_markdown() -> None:
    gen = ROOT / "site" / "docs" / "_generated"
    gen.mkdir(parents=True, exist_ok=True)
    cat = json.loads((OUT / "mcp.json").read_text("utf-8"))
    out = [f"{len(cat['tools'])} tools, generated from the live server by `site/scripts/generate-reference.py`. "
           "Every tool returns structured JSON; failures are raised as MCP tool errors.\n"]
    for t in cat["tools"]:
        out.append(f"### `{t['name']}`\n\n{t.get('description', '')}\n\n{_params(t.get('inputSchema', {}))}")
    (gen / "mcp-tools.md").write_text("\n".join(out), "utf-8")

    out = ["| Name | URI | Description |", "|---|---|---|"]
    for r in cat["resources"]:
        out.append(f"| `{r['name']}` | `{r['uri']}` | {r.get('description', '')} |")
    for r in cat["resource_templates"]:
        out.append(f"| `{r['name']}` | `{r['uriTemplate']}` | {r.get('description', '')} |")
    out += ["", "Prompts:", ""]
    for p in cat["prompts"]:
        args = ", ".join(f"`{a['name']}`" for a in p.get("arguments", []))
        out.append(f"- **`{p['name']}`** ({p.get('title', '')}): {p.get('description', '')} Arguments: {args or 'none'}.")
    (gen / "mcp-resources-prompts.md").write_text("\n".join(out) + "\n", "utf-8")

    api = json.loads((OUT / "openapi.json").read_text("utf-8"))
    groups: dict[str, list] = {}
    for path, ops in api["paths"].items():
        for method, op in ops.items():
            g = path.split("/")[2] if path.count("/") >= 2 else "health"
            body = ""
            rb = op.get("requestBody", {}).get("content", {})
            for ct, v in rb.items():
                ref = v.get("schema", {}).get("$ref", "")
                body = ref.rsplit("/", 1)[-1] or ct
            groups.setdefault(g, []).append(
                f"| `{method.upper()}` | `{path}` | {op.get('summary', '')} | {('`' + body + '`') if body else ''} |")
    out = [f"{sum(len(v) for v in groups.values())} operations, extracted from the FastAPI OpenAPI schema "
           "(`apps/api/twinie_api/main.py`).\n"]
    for g, rows in groups.items():
        out += [f"### `/api/{g}`\n", "| Method | Path | Summary | Request body schema |", "|---|---|---|---|", *rows, ""]
    (gen / "api-routes.md").write_text("\n".join(out), "utf-8")
    print("markdown fragments written")


if __name__ == "__main__":
    write_markdown()
