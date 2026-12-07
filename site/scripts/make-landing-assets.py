"""Build the landing-page SVG fragments from real repository data (site/landing/*.html).

Telemetry paths come from src/twinie/scenarios/factory_cooling_failure/telemetry.csv (synthetic, seed 42).
The graph is the simulator's ground-truth structure from the oracle file, NOT a discovered result.
"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "site" / "landing"
OUT.mkdir(exist_ok=True)
rows = list(csv.DictReader(open(ROOT / "src/twinie/scenarios/factory_cooling_failure/telemetry.csv", encoding="utf-8")))
scn = json.loads((ROOT / "src/twinie/scenarios/factory_cooling_failure/scenario.json").read_text("utf-8"))
oracle = json.loads((ROOT / "src/twinie/evaluation/oracle/factory_cooling_failure.oracle.json").read_text("utf-8"))
inc = scn["windows"]["incident"]["start"]
N = len(rows)


def series(col, w=520, h=70, step=12):
    vals = [float(r[col]) for r in rows]
    # smooth by block mean so the line is readable; raw rows are 6000
    pts = [sum(vals[i:i + step]) / len(vals[i:i + step]) for i in range(0, N, step)]
    lo, hi = min(pts), max(pts)
    xy = [(i * step / N * w, h - 6 - (v - lo) / (hi - lo) * (h - 12)) for i, v in enumerate(pts)]
    d = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in xy)
    return d, lo, hi


def chart(col, label, unit, cls):
    d, lo, hi = series(col)
    bx = inc / N * 520
    return (f'<div class="tl-row"><div class="tl-lab"><span>{label}</span><em>{lo:.0f}–{hi:.0f} {unit}</em></div>'
            f'<svg viewBox="0 0 520 70" preserveAspectRatio="none" role="img" aria-label="{label} over {N} rows, incident from row {inc}">'
            f'<rect x="{bx:.1f}" y="0" width="{520 - bx:.1f}" height="70" class="incident"/>'
            f'<line x1="{bx:.1f}" y1="0" x2="{bx:.1f}" y2="70" class="boundary"/>'
            f'<path d="{d}" class="line {cls}" pathLength="1"/></svg></div>')


nodes = {"machine_load_setpoint": (70, 40), "machine_load": (215, 40), "coolant_setpoint": (70, 195), "coolant_flow": (215, 195),
         "temperature": (375, 135), "vibration": (375, 22), "pressure": (375, 68), "failure": (375, 225)}
parents = oracle["causal_graph_parents"]
edges = []
for child, ps in parents.items():
    for p in ps:
        if "internal_stress" in (child, p):
            continue
        edges.append((p, child, False))
# hidden stress folded into failure: ml, vib, press -> failure through internal_stress
for p in ("machine_load", "vibration", "pressure"):
    edges.append((p, "failure", True))
W, H = 124, 24


def anchor(a, b):
    ax, ay = nodes[a]; bx, by = nodes[b]
    dx, dy = bx - ax, by - ay
    sx = (W / 2) / abs(dx) if dx else 1e9
    sy = (H / 2 + 2) / abs(dy) if dy else 1e9
    t = min(sx, sy)
    return ax + dx * t, ay + dy * t


HIDDEN = {("machine_load", "failure"): "M240 52 C 300 120 300 190 330 213", ("vibration", "failure"): "M437 22 C 515 22 515 225 437 225",
          ("pressure", "failure"): "M437 68 C 490 68 490 225 437 225"}


def graph(w=540, h=250):
    s = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Simulator ground-truth causal structure among eight observed variables">',
         '<defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L10 5L0 10z" fill="currentColor"/></marker></defs>']
    for a, b, hidden in edges:
        if hidden:
            s.append(f'<g class="edge hidden"><title>{a} → {b} (through hidden internal_stress)</title><path d="{HIDDEN[(a, b)]}" fill="none" marker-end="url(#ar)"/></g>')
            continue
        ax, ay = anchor(a, b)
        bx, by = anchor(b, a)
        s.append(f'<g class="edge{" hidden" if hidden else ""}"><title>{a} → {b}{" (through hidden internal_stress)" if hidden else ""}</title>'
                 f'<line x1="{ax:.1f}" y1="{ay:.1f}" x2="{bx:.1f}" y2="{by:.1f}" marker-end="url(#ar)"/></g>')
    for n, (x, y) in nodes.items():
        sp = n.endswith("setpoint")
        key = n == "temperature"
        s.append(f'<g class="node{" sp" if sp else ""}{" key" if key else ""}"><rect x="{x - W / 2}" y="{y - H / 2}" width="{W}" height="{H}" rx="3"/>'
                 f'<text x="{x}" y="{y + 3.6}" text-anchor="middle">{n}</text></g>')
    s.append("</svg>")
    return "".join(s)


hero = (f'<div class="panel" id="hero-panel"><div class="panel-bar"><i></i><i></i><i></i><span>factory_cooling_failure · synthetic · seed {scn["seed"]} · {N:,} rows</span></div>'
        f'<div class="panel-body"><div class="tl">{chart("temperature", "temperature", "°C", "hot")}{chart("coolant_flow", "coolant_flow", "L/min", "cool")}'
        f'<div class="tl-axis"><span>row 0</span><span class="inc">incident · row {inc}</span><span>row {N}</span></div></div>'
        f'<div class="gwrap">{graph()}<p class="gcap">Simulator ground-truth structure (synthetic). Dashed: via hidden <code>internal_stress</code>. This is the known answer, not a discovered graph.</p></div>'
        f'<div class="status"><div><b>Question</b><span>{scn["suggested_question"]["text"]}</span></div>'
        f'<div><b>Boundary</b><span class="chip">awaiting human approval</span></div></div></div></div>')
(OUT / "hero-visual.html").write_text(hero, "utf-8")

# edge-type legend for the science section
def edge(y, kind, a, b, label, note):
    x1, x2 = 60, 250
    dec = {"dir": ('', ' marker-end="url(#ar)"'), "part": ('', ' marker-end="url(#ar)"'), "unres": ('', ''), "bk": ('', ' marker-end="url(#ar)"')}[kind][1]
    circ = ""
    if kind in ("part", "unres"):
        circ += f'<circle cx="{x1 + 2}" cy="{y}" r="3.2" class="circ"/>'
    if kind == "unres":
        circ += f'<circle cx="{x2 - 2}" cy="{y}" r="3.2" class="circ"/>'
    bk = f'<text x="{(x1 + x2) / 2}" y="{y - 8}" text-anchor="middle" class="bk">BK</text>' if kind == "bk" else ""
    return (f'<g class="et et-{kind}" tabindex="0"><title>{label}: {note}</title>'
            f'<text x="0" y="{y + 4}" class="n">{a}</text><line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}"{dec}/>{circ}{bk}'
            f'<text x="{x2 + 12}" y="{y + 4}" class="n">{b}</text>'
            f'<text x="330" y="{y - 3}" class="lab">{label}</text><text x="330" y="{y + 11}" class="note">{note}</text></g>')


types = ('<svg viewBox="0 0 640 230" role="img" aria-label="Edge types in a partial ancestral graph"><defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L10 5L0 10z" fill="currentColor"/></marker></defs>'
         + edge(30, "dir", "A", "B", "Directed  A --&gt; B", "A is an ancestor of B")
         + edge(88, "part", "A", "B", "Partially directed  A o-&gt; B", "B is not an ancestor of A; rest unresolved")
         + edge(146, "unres", "A", "B", "Unresolved  A o-o B", "Direction not settled by the data")
         + edge(204, "bk", "A", "B", "Background knowledge", "Direction set by a confirmed assumption")
         + "</svg>")
(OUT / "edge-types.html").write_text(types, "utf-8")
print("landing assets written")
