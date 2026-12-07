"""Generate the README SVGs into docs/assets/readme/ (deterministic, no dependencies).

    python scripts/generate_readme_assets.py

Fonts are named with system fallbacks only: GitHub renders SVGs inside <img>, which cannot load web fonts,
so Fraunces / Inter / JetBrains Mono show only where installed. Nothing here embeds a font file.
"""
from __future__ import annotations

from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "docs" / "assets" / "readme"
C = dict(char="#0B0D10", panel="#14171C", paper="#F5F7F4", ink="#14171C", muted="#59606A", dim="#8A929C",
         blue="#087BCB", sky="#29A9F5", yellow="#FFD34E", white="#FFFFFF", line="#2A2F37", rule="#D9DED8")
SERIF = "Fraunces, 'Iowan Old Style', Georgia, 'Times New Roman', serif"
SANS = "Inter, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "'JetBrains Mono', ui-monospace, Consolas, 'Courier New', monospace"


def svg(w: int, h: int, title: str, body: str, desc: str = "") -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
            f'aria-labelledby="t d"><title id="t">{escape(title)}</title><desc id="d">{escape(desc or title)}</desc>'
            f'<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M0 0L10 5L0 10z" fill="{C["sky"]}"/></marker></defs>{body}</svg>\n')


def text(x, y, s, size=14, fill=None, font=SANS, weight=400, anchor="start", spacing=0):
    return (f'<text x="{x}" y="{y}" font-family="{font}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill or C["ink"]}" text-anchor="{anchor}" letter-spacing="{spacing}">{escape(s)}</text>')


def rect(x, y, w, h, fill, stroke=None, r=14):
    s = f' stroke="{stroke}" stroke-width="1.5"' if stroke else ""
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}"{s}/>'


def node(x, y, label, w=None, hot=False):
    w = w or 14 + 8.4 * len(label)
    stroke = C["yellow"] if hot else C["line"]
    return (rect(x - w / 2, y - 15, w, 30, C["panel"], stroke, 8) + text(x, y + 4.5, label, 12.5, C["paper"], MONO, 400, "middle"))


def edge(p, q, definite=True):
    (x1, y1), (x2, y2) = p, q
    if definite:
        return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{C["sky"]}" stroke-width="2" marker-end="url(#a)"/>'
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{C["yellow"]}" stroke-width="2" stroke-dasharray="6 5"/>'
            f'<circle cx="{x1}" cy="{y1}" r="5" fill="{C["char"]}" stroke="{C["yellow"]}" stroke-width="2"/>'
            f'<circle cx="{x2}" cy="{y2}" r="5" fill="{C["char"]}" stroke="{C["yellow"]}" stroke-width="2"/>')


def hero() -> str:
    P = dict(ls=(760, 110), cs=(1010, 110), ml=(700, 230), cf=(1090, 230), tp=(890, 330), fl=(1090, 340))
    b = rect(0, 0, 1280, 440, C["char"], r=0)
    b += text(64, 78, "CAUSAL INTELLIGENCE FOR INDUSTRIAL TELEMETRY", 13, C["yellow"], MONO, 700, spacing=1.5)
    b += text(64, 150, "Understand what", 54, C["paper"], SERIF, 600)
    b += text(64, 212, "drives industrial", 54, C["paper"], SERIF, 600)
    b += text(64, 274, "behaviour.", 54, C["yellow"], SERIF, 600)
    for i, ln in enumerate(["Causal discovery, competing hypotheses and effect",
                            "estimation. Assumptions stay visible, uncertainty is",
                            "kept, and Twinie abstains when the evidence is thin."]):
        b += text(64, 322 + i * 24, ln, 16, "#B6BCC4", SANS)
    # illustrative PAG
    b += rect(640, 44, 596, 352, "#0F1217", C["line"], 18)
    b += edge(P["ls"], (P["ml"][0] + 10, P["ml"][1] - 16)) + edge(P["cs"], (P["cf"][0] - 20, P["cf"][1] - 16))
    b += edge((P["cs"][0] - 40, P["cs"][1] + 16), (P["tp"][0] + 30, P["tp"][1] - 18))
    b += edge((P["cf"][0] - 30, P["cf"][1] + 16), (P["tp"][0] + 50, P["tp"][1] - 6), False)
    b += edge((P["ml"][0] + 20, P["ml"][1] + 16), (P["tp"][0] - 50, P["tp"][1] - 8), False)
    b += edge((P["tp"][0] + 30, P["tp"][1] + 6), (P["fl"][0] - 40, P["fl"][1] - 2), False)
    for k, lab in [("ls", "machine_load_setpoint"), ("cs", "coolant_setpoint"), ("ml", "machine_load"),
                   ("cf", "coolant_flow"), ("tp", "temperature"), ("fl", "failure")]:
        b += node(*P[k], lab, hot=(k == "tp"))
    b += f'<line x1="668" y1="372" x2="708" y2="372" stroke="{C["sky"]}" stroke-width="2" marker-end="url(#a)"/>'
    b += text(716, 376, "resolved", 11, "#B6BCC4", MONO)
    b += f'<line x1="800" y1="372" x2="840" y2="372" stroke="{C["yellow"]}" stroke-width="2" stroke-dasharray="6 5"/>'
    b += text(848, 376, "unresolved", 11, "#B6BCC4", MONO)
    b += text(1216, 376, "illustration, not a live result", 11, C["dim"], MONO, 400, "end")
    return svg(1280, 440, "Twinie: understand what drives industrial behaviour", b,
               "Illustrative partial ancestral graph linking setpoints, machine load, coolant flow, temperature and failure, "
               "with resolved arrows and unresolved dashed circle-ended edges.")


def button(label: str, sub: str, dark: bool) -> str:
    bg, fg, accent = (C["char"], C["paper"], C["yellow"]) if dark else (C["paper"], C["ink"], C["blue"])
    b = rect(1, 1, 318, 74, bg, C["line"] if dark else C["rule"], 14)
    b += text(26, 34, sub.upper(), 11, accent, MONO, 700, spacing=1.4)
    b += text(26, 58, label, 20, fg, SERIF, 600) + text(292, 54, "↗", 22, accent, SANS, 600, "end")
    return svg(320, 76, label, b)


def workflow() -> str:
    steps = ["Load telemetry", "Data assessment", "Regime comparison", "NeuroRoute", "Human approval", "Causal discovery",
             "Partial causal model", "Hypothesis evaluation", "Effect identification", "Estimate or abstain", "Report and replay"]
    w, h, cols, bw, bh, gx, gy = 1200, 0, 4, 262, 64, 32, 44
    rows = -(-len(steps) // cols)
    h = 40 + rows * (bh + gy) + 120
    b = rect(0, 0, w, h, C["paper"], r=0)
    pos = []
    for i, s in enumerate(steps):
        r, c = divmod(i, cols)
        c = c if r % 2 == 0 else cols - 1 - c  # snake layout keeps arrows short
        x, y = 40 + c * (bw + gx), 40 + r * (bh + gy)
        pos.append((x, y))
        key = s in ("Human approval", "Estimate or abstain")
        b += rect(x, y, bw, bh, C["yellow"] if key else C["char"], None, 12)
        b += text(x + 18, y + 24, f"{i + 1:02d}", 11, C["ink"] if key else C["yellow"], MONO, 700)
        b += text(x + 18, y + 47, s, 16, C["ink"] if key else C["paper"], SANS, 600)
    for (x1, y1), (x2, y2) in zip(pos, pos[1:]):
        if y1 == y2:
            d = 1 if x2 > x1 else -1
            a, z = (x1 + bw, x2) if d == 1 else (x1, x2 + bw)
            b += f'<line x1="{a}" y1="{y1 + bh / 2}" x2="{z - d * 2}" y2="{y2 + bh / 2}" stroke="{C["blue"]}" stroke-width="2" marker-end="url(#a)"/>'
        else:
            b += f'<line x1="{x1 + bw / 2}" y1="{y1 + bh}" x2="{x2 + bw / 2}" y2="{y2 - 2}" stroke="{C["blue"]}" stroke-width="2" marker-end="url(#a)"/>'
    y0 = h - 100
    b += rect(40, y0, w - 80, 64, C["white"], C["rule"], 12)
    b += text(60, y0 + 27, "SIDE PATHS", 11, C["blue"], MONO, 700, spacing=1.4)
    b += text(60, y0 + 49, "Simulator interventions and observed-row counterfactuals branch from a saved investigation. "
              "Routing graph, execution DAG and causal PAG are different objects.", 13, C["muted"], SANS)
    return svg(w, h, "Twinie investigation workflow", b, "Eleven numbered stages from loading telemetry to report and replay.")


def architecture() -> str:
    boxes = [("MCP client", "Claude Code, Codex, others"), ("twinie-mcp", "npx launcher + Python env"),
             ("TwinieService", "shared with web app + API"), ("Causal engine", "discovery to estimation")]
    w, h, bw = 1200, 200, 240
    b = rect(0, 0, w, h, C["char"], r=0)
    for i, (t, s) in enumerate(boxes):
        x = 45 + i * (bw + 50)
        b += rect(x, 50, bw, 100, C["panel"], C["yellow"] if i == 1 else C["line"], 14)
        b += text(x + 20, 92, t, 18, C["paper"], SERIF, 600) + text(x + 20, 120, s, 12, "#B6BCC4", MONO)
        if i < 3:
            b += f'<line x1="{x + bw + 6}" y1="100" x2="{x + bw + 44}" y2="100" stroke="{C["sky"]}" stroke-width="2" marker-end="url(#a)"/>'
    return svg(w, h, "Twinie MCP architecture", b, "An MCP client calls the twinie-mcp server, which calls TwinieService and the causal engine.")


def card(title: str, body: str, tag: str) -> str:
    b = rect(1, 1, 378, 168, C["paper"], C["rule"], 16) + rect(1, 1, 8, 168, C["blue"], None, 4)
    b += text(30, 38, tag.upper(), 11, C["blue"], MONO, 700, spacing=1.4) + text(30, 72, title, 22, C["ink"], SERIF, 600)
    for i, ln in enumerate(body.split("|")):
        b += text(30, 102 + i * 22, ln, 13.5, C["muted"], SANS)
    return svg(380, 170, title, b, body.replace("|", " "))


CARDS = {
    "feature-discovery": ("Causal discovery", "FCI partial ancestral graphs.|Unresolved endpoints stay unresolved.|Every edge records its provenance.", "discovery"),
    "feature-hypotheses": ("Competing hypotheses", "Rule-based reading of graph and regime|change, with supporting, contradicting|and missing evidence. Not scored.", "hypotheses"),
    "feature-intervention": ("Effects and abstention", "Adjustment-set identification, then|g-computation with bootstrap intervals.|When it cannot answer, it says so.", "estimation"),
    "feature-simulator": ("Factory simulator", "Seeded synthetic telemetry, paired|intervention runs and a private oracle|used only for evaluation.", "simulator"),
    "feature-mcp": ("MCP for AI agents", "The same investigation service over|stdio for Claude Code, Codex and|any MCP host.", "integration"),
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    files = {"hero": hero(), "workflow": workflow(), "architecture": architecture(),
             "button-docs": button("Documentation", "read the docs", True),
             "button-mcp": button("Explore MCP", "npm package", False),
             "button-github": button("Source on GitHub", "repository", True)}
    files |= {k: card(*v) for k, v in CARDS.items()}
    for name, content in files.items():
        (OUT / f"{name}.svg").write_text(content, encoding="utf-8", newline="\n")
        print("wrote", OUT / f"{name}.svg")


if __name__ == "__main__":
    main()
