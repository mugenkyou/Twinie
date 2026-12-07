"""Draw the architecture, workflow and MCP-path diagrams as static SVG (site/public/diagrams/)."""
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "public" / "diagrams"
OUT.mkdir(parents=True, exist_ok=True)
CH, AM, LN, BG = "#F2EFE6", "#F4C542", "#3A3D33", "#1F1C0E"  # dark theme: CH=text/arrows, AM=Twinie sun yellow


def box(x, y, w, h, title, sub="", kind="n"):
    fill = {"n": "#161811", "d": "#2A2410", "a": BG, "h": AM}[kind]
    col = "#1A1508" if kind == "h" else CH
    s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="{fill}" stroke="{AM if kind in ("d","a","h") else LN}" stroke-width="1.2"/>'
    ty = y + (h / 2 - (6 if sub else -4))
    s += f'<text x="{x + w / 2}" y="{ty}" text-anchor="middle" font-size="12.5" font-weight="600" fill="{col}">{title}</text>'
    if sub:
        s += f'<text x="{x + w / 2}" y="{ty + 15}" text-anchor="middle" font-size="9.5" fill="{"#3a2f08" if kind == "h" else "#A9A699"}" font-family="Consolas,monospace">{sub}</text>'
    return s


def arrow(x1, y1, x2, y2, dash=False):
    d = ' stroke-dasharray="5 4"' if dash else ""
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#AAA79B" stroke-width="1.3"{d} marker-end="url(#a)"/>'


def svg(w, h, body, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" role="img" aria-label="{title}" '
            f'font-family="-apple-system,Segoe UI,Roboto,sans-serif"><defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" '
            f'markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#AAA79B"/></marker></defs>'
            f'<rect width="{w}" height="{h}" fill="#0C0D0B"/>{body}</svg>')


# 1. architecture
b = ""
b += box(20, 20, 170, 46, "Engineer", "browser", "n") + box(230, 20, 190, 46, "React dashboard", "apps/web", "n") + box(460, 20, 190, 46, "FastAPI", "apps/api/twinie_api", "n")
b += box(20, 100, 170, 46, "AI client", "Claude / Codex / MCP", "n") + box(230, 100, 190, 46, "twinie-mcp launcher", "packages/mcp", "n") + box(460, 100, 190, 46, "MCP server (stdio)", "integrations/mcp/server.py", "n")
b += arrow(190, 43, 230, 43) + arrow(420, 43, 460, 43) + arrow(190, 123, 230, 123) + arrow(420, 123, 460, 123)
b += box(250, 185, 400, 50, "TwinieService", "src/twinie/application/service.py: one service layer", "d")
b += arrow(555, 66, 480, 185) + arrow(555, 146, 560, 185)
cols = [("Data assessment", "engine/monitoring", 20), ("NeuroRoute", "intelligence/", 205), ("Causal discovery", "engine/discovery", 390), ("Partial causal model", "engine/causal_model", 575)]
for t, s, x in cols:
    b += box(x, 290, 170, 46, t, s, "a" if t == "NeuroRoute" else "n")
b += box(205, 355, 170, 32, "Human approval", "", "h") + arrow(290, 336, 290, 355) + arrow(375, 371, 475, 336)
b += arrow(190, 313, 205, 313) + arrow(375, 313, 390, 313) + arrow(560, 313, 575, 313)
b += arrow(450, 235, 105, 290, True) + arrow(450, 235, 290, 290, True)
b += box(575, 365, 170, 40, "Identification (GAC)", "engine/identification") + box(575, 430, 170, 40, "Effect estimation", "engine/estimation") + box(390, 365, 170, 40, "Hypotheses", "engine/hypotheses.py") + box(390, 430, 170, 40, "Diagnostics", "engine/diagnostics")
b += arrow(660, 336, 660, 365) + arrow(660, 405, 660, 430) + arrow(660, 336, 560, 385) + arrow(575, 450, 560, 450)
b += box(20, 520, 210, 50, "Investigation report", "application/investigations.py", "n") + box(255, 520, 210, 50, "Replay lab", "evaluation/replay/lab.py", "n") + box(490, 520, 255, 50, "Causal memory", "memory/ledger.py", "n")
b += arrow(575, 450, 230, 540) + arrow(230, 545, 255, 545) + arrow(465, 545, 490, 545)
b += f'<text x="20" y="160" font-size="10" fill="#A9A699">Same service layer behind both entry points.</text>'
(OUT / "architecture.svg").write_text(svg(780, 590, b, "Twinie architecture"), "utf-8")

# 2. workflow (two rows)
steps = ["Load telemetry", "Assess quality", "Compare regimes", "Ask question", "Route method", "Human approves", "Run discovery", "Build partial model",
         "Hypotheses", "Identify effect", "Estimate or abstain", "Save report", "Replay"]
b = ""
per = 5
for i, s in enumerate(steps):
    r, c = divmod(i, per)
    x, y = 20 + c * 175, 25 + r * 85
    kind = "h" if s == "Human approves" else ("a" if "abstain" in s else "n")
    b += box(x, y, 155, 46, f"{i + 1}. {s}", "", kind)
    if c < per - 1 and i < len(steps) - 1:
        b += arrow(x + 155, y + 23, x + 175, y + 23)
    elif c == per - 1 and i < len(steps) - 1:
        b += f'<path d="M{x + 77} {y + 46} V{y + 65} H97 V{y + 85}" fill="none" stroke="#AAA79B" stroke-width="1.3" marker-end="url(#a)"/>'
(OUT / "workflow.svg").write_text(svg(900, 280, b, "Investigation workflow"), "utf-8")

# 3. MCP path
b = box(20, 30, 200, 50, "MCP client", "Claude / Codex / other", "n") + box(270, 30, 200, 50, "twinie-mcp", "npx launcher, stdio", "n") + box(520, 30, 200, 50, "MCP server", "tools / resources / prompts", "n")
b += arrow(220, 55, 270, 55) + arrow(470, 55, 520, 55) + box(260, 130, 220, 50, "TwinieService", "same layer as the REST API", "d") + arrow(620, 80, 420, 130)
b += box(260, 225, 220, 50, "Python causal engine", "discovery, SCM, estimation", "n") + arrow(370, 180, 370, 225)
b += box(20, 130, 200, 50, "FastAPI + dashboard", "separate process", "n") + arrow(220, 155, 260, 155)
(OUT / "mcp-path.svg").write_text(svg(760, 300, b, "MCP access path"), "utf-8")
print("ok")
