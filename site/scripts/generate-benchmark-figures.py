"""Render benchmark figures and markdown tables from the machine-readable files in results/.

    .venv/Scripts/python.exe site/scripts/generate-benchmark-figures.py

Nothing is typed in by hand: every plotted number is read from
  results/discovery_reliability.json   (FCI variants, seeds 42-44, pre/post-shift windows)
  results/sweep/sweep_fisherz_full.csv (power-aware Fisher-Z grid, 360 rows)
and every figure is written to site/public/benchmarks/. Outputs: site/data/benchmarks.json and
site/docs/_generated/bench-*.md (tables included by the benchmark pages).
"""
import csv
import json
import statistics as st
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
FIG = ROOT / "site" / "public" / "benchmarks"
GEN = ROOT / "site" / "docs" / "_generated"
FIG.mkdir(parents=True, exist_ok=True)
GEN.mkdir(parents=True, exist_ok=True)
N_TRUE = 9  # true skeleton edges of the simulator's latent projection (matches recall = tp/9 in the artifact)

AMBER, CHAR, GREY, BLUE, RED = "#F4C542", "#E9E6DC", "#7C8174", "#5AA2E0", "#E5736A"  # dark theme; amber = Twinie sun yellow
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
                     "grid.color": "#2A2D25", "figure.facecolor": "#12130F", "axes.facecolor": "#12130F", "savefig.facecolor": "#12130F", "text.color": "#D9D6CC", "axes.labelcolor": "#BDBAAE", "axes.edgecolor": "#3A3D33", "xtick.color": "#A8A596", "ytick.color": "#A8A596", "legend.labelcolor": "#D9D6CC", "grid.linewidth": .7, "axes.axisbelow": True, "figure.dpi": 150,
                     "savefig.bbox": "tight", "font.family": "DejaVu Sans"})

rel = json.loads((ROOT / "results" / "discovery_reliability.json").read_text("utf-8"))
LABEL = {"kci400": "FCI + KCI\n(400 rows)", "rcit_all_tiers": "FCI + RCIT\n(setpoint tiers)",
         "fz_all_tiers": "FCI + Fisher-Z\n(no power gate)", "fzp_d05_tiers": "power-aware\nFisher-Z δ=0.05\n(tiers)",
         "fzp_d10_tiers": "power-aware\nFisher-Z δ=0.10\n(tiers)", "fzp_d20_tiers": "power-aware\nFisher-Z δ=0.20\n(tiers)"}
ORDER = list(LABEL)
V = {s["variant"]: s for s in rel["summary"]}

# per-window edge counts from the discovery records (skeleton vs. 9 true links), mean over the 6 windows
counts = {}
for var in ORDER:
    tps, fps = [], []
    for w in rel["discovery"].values():
        sk, rc = w[var]["skeleton"], w[var]["skeleton_recall"]
        tp = round(rc * N_TRUE)
        tps.append(tp)
        fps.append(len(sk) - tp)
    counts[var] = (st.mean(tps), st.mean(fps), len(tps))


def save(name):
    plt.savefig(FIG / name)
    plt.close()


# A. true vs extra edges
fig, ax = plt.subplots(figsize=(8, 4))
x = range(len(ORDER))
ax.bar(x, [counts[v][0] for v in ORDER], color=AMBER, label="True links found (of 9)")
ax.bar(x, [counts[v][1] for v in ORDER], bottom=[counts[v][0] for v in ORDER], color=GREY, label="Extra links (not in true skeleton)")
ax.axhline(N_TRUE, color=CHAR, lw=1, ls="--")
ax.text(len(ORDER) - .5, N_TRUE + .3, "9 true links", ha="right", fontsize=8)
ax.set_xticks(list(x), [LABEL[v] for v in ORDER], fontsize=7.5)
ax.set_ylabel("Edges per discovered graph (mean of 6 windows)")
ax.set_title("A. True versus extra edges by discovery configuration")
ax.legend(frameon=False, loc="upper left", fontsize=8)
save("a_true_vs_extra_edges.png")

# B. precision / recall
fig, ax = plt.subplots(figsize=(6, 4.6))
for v in ORDER:
    s = V[v]
    ax.scatter(s["skeleton_recall"], s["skeleton_precision"], s=70, color=BLUE if "kci" in v or "rcit" in v else AMBER, edgecolor=CHAR, zorder=3)
    ax.annotate(LABEL[v].replace("\n", " "), (s["skeleton_recall"], s["skeleton_precision"]), xytext=(-6, -14) if v == "rcit_all_tiers" else (6, 5), ha="right" if v == "rcit_all_tiers" else "left", textcoords="offset points", fontsize=7)
ax.set_xlim(.3, 1.12); ax.set_ylim(.4, 1.05)
ax.set_xlabel("Skeleton recall (true links found / 9)"); ax.set_ylabel("Skeleton precision (true / found)")
ax.set_title("B. Precision versus recall of the adjacency skeleton")
save("b_precision_recall.png")

# C/E from the Fisher-Z sweep
rows = list(csv.DictReader(open(ROOT / "results" / "sweep" / "sweep_fisherz_full.csv", encoding="utf-8")))
g = defaultdict(list)
for r in rows:
    g[(r["background_knowledge"] == "True", int(r["n_rows"]))].append(r)
ns = sorted({k[1] for k in g})
mean = lambda bk, n, f: st.mean(float(r[f]) for r in g[(bk, n)])
fig, ax = plt.subplots(figsize=(6.4, 4))
ax.plot(ns, [mean(False, n, "edges") for n in ns], "o-", color=CHAR, label="Edges returned")
ax.plot(ns, [mean(False, n, "fp") for n in ns], "s-", color=GREY, label="Extra links (false positives)")
ax.plot(ns, [mean(False, n, "tp") for n in ns], "^-", color=AMBER, label="True links found")
ax.axhline(28, color=RED, ls=":", lw=1); ax.text(ns[-1], 28.5, "28 = every possible adjacency", ha="right", fontsize=8, color=RED)
ax.set_xscale("log"); ax.set_xticks(ns, [str(n) for n in ns]); ax.minorticks_off()
ax.set_xlabel("Rows used (samples)"); ax.set_ylabel("Mean edges per graph (45 runs per point)")
ax.set_title("C. Sample-size sensitivity, power-aware Fisher-Z"); ax.legend(frameon=False, fontsize=8, loc="center right")
save("c_sample_size.png")

# D. threshold sensitivity (tiers on)
ds = [("fzp_d05_tiers", .05), ("fzp_d10_tiers", .10), ("fzp_d20_tiers", .20)]
fig, ax = plt.subplots(figsize=(6.4, 4))
for key, lab, c, m in [("skeleton_precision", "Precision", BLUE, "o"), ("skeleton_recall", "Recall", AMBER, "s"), ("skeleton_f1", "F1", CHAR, "^")]:
    ax.plot([d for _, d in ds], [V[v][key] for v, _ in ds], marker=m, color=c, label=lab)
ax.set_xticks([d for _, d in ds]); ax.set_ylim(.4, 1.05)
ax.set_xlabel("min_detectable_effect δ (smallest standardised partial coefficient the test must detect)")
ax.set_ylabel("Skeleton metric (6 windows, seeds 42-44)"); ax.set_title("D. Threshold sensitivity, power-aware Fisher-Z with setpoint tiers")
ax.legend(frameon=False, fontsize=8); ax.xaxis.label.set_size(8)
save("d_threshold.png")

# E. orientation
fig, axs = plt.subplots(1, 2, figsize=(9, 3.8))
for ax, f, yl in [(axs[0], "orientation_accuracy", "Orientation accuracy (fraction)"), (axs[1], "unresolved_edges", "Unresolved edges per graph")]:
    w = .38
    ax.bar([i - w / 2 for i in range(len(ns))], [mean(False, n, f) for n in ns], w, color=GREY, label="Observational only")
    ax.bar([i + w / 2 for i in range(len(ns))], [mean(True, n, f) for n in ns], w, color=AMBER, label="With setpoint background knowledge")
    ax.set_xticks(range(len(ns)), [str(n) for n in ns]); ax.set_xlabel("Rows used"); ax.set_ylabel(yl)
axs[0].legend(frameon=False, fontsize=8, loc="upper left")
fig.suptitle("E. Orientation with and without setpoint background knowledge (power-aware Fisher-Z sweep)", fontsize=10)
save("e_orientation.png")

# F. estimate vs oracle (fzp_d05_tiers, gate on, causal pairs with an estimate)
pts = [(r["oracle_effect"], r["gate_on"]["effect"], r["gate_on"]["ci"]) for r in rel["records"]
       if r["variant"] == "fzp_d05_tiers" and r["truth"] == "causal" and "gate_on" in r and r["gate_on"]["status"] == "ESTIMATED" and r["gate_on"]["ci"]]
cover = sum(1 for o, e, ci in pts if ci[0] <= o <= ci[1])
fig, ax = plt.subplots(figsize=(5.6, 5))
lim = max(abs(o) for o, _, _ in pts) * 1.2
ax.plot([-lim, lim], [-lim, lim], color=CHAR, lw=1, label="estimate = oracle")
ax.scatter([o for o, _, _ in pts], [e for _, e, _ in pts], s=22, color=AMBER, edgecolor=CHAR, linewidth=.5, zorder=3, label=f"{len(pts)} estimates")
ax.set_xscale("symlog", linthresh=.1); ax.set_yscale("symlog", linthresh=.1)
ax.set_xlabel("Oracle effect (structural Monte Carlo, units of outcome per contrast)"); ax.set_ylabel("Estimated effect (g-computation)")
ax.set_title("F. Estimated versus oracle effect"); ax.legend(frameon=False, fontsize=8); ax.xaxis.label.set_size(8)
save("f_effect_validation.png")

# H. runtime (same run, same machine)
fig, ax = plt.subplots(figsize=(8, 3.8))
ax.bar(range(len(ORDER)), [V[v]["discovery_seconds_mean"] for v in ORDER], color=[BLUE if "kci" in v or "rcit" in v else AMBER for v in ORDER])
ax.set_yscale("log"); ax.set_xticks(range(len(ORDER)), [LABEL[v] for v in ORDER], fontsize=7.5)
ax.set_ylabel("Mean discovery time per window (s, log scale)"); ax.set_title("H. Discovery runtime by configuration (one run, one machine)")
save("h_runtime.png")

# tables (single source for the pages)
def fmt(x, d=3):
    return "n/a" if x is None else f"{x:.{d}f}"

t = ["| Configuration | Mean edges | True links (of 9) | Extra links | Precision | Recall | F1 | Fully oriented | False definite claims | Mean seconds/window |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
for v in ORDER:
    s = V[v]; tp, fp, _ = counts[v]
    t.append(f"| `{v}` | {tp + fp:.1f} | {tp:.1f} | {fp:.1f} | {fmt(s['skeleton_precision'])} | {fmt(s['skeleton_recall'])} | {fmt(s['skeleton_f1'])} | {fmt(s['fully_oriented_rate'])} | {s['false_definite_ancestral_claims']} | {fmt(s['discovery_seconds_mean'], 2)} |")
(GEN / "bench-reliability.md").write_text("\n".join(t) + "\n", "utf-8")

t = ["| Rows | Background knowledge | Runs | Mean edges | True | Extra | Precision | Recall | Orientation accuracy | Unresolved edges |", "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
for n in ns:
    for bk in (False, True):
        t.append(f"| {n} | {'setpoint' if bk else 'none'} | {len(g[(bk, n)])} | {mean(bk, n, 'edges'):.2f} | {mean(bk, n, 'tp'):.2f} | {mean(bk, n, 'fp'):.2f} | {mean(bk, n, 'precision'):.3f} | {mean(bk, n, 'recall'):.3f} | {mean(bk, n, 'orientation_accuracy'):.3f} | {mean(bk, n, 'unresolved_edges'):.2f} |")
(GEN / "bench-sweep.md").write_text("\n".join(t) + "\n", "utf-8")

kc = V["kci400"]
summary = {"n_effect_estimates_fzp_d05_tiers": len(pts), "ci_covers_oracle": cover,
           "sweep_runs": len(rows), "sweep_cells": len(rows) // 2, "reliability_seeds": rel["meta"]["seeds"],
           "kci400": {"precision": kc["skeleton_precision"], "recall": kc["skeleton_recall"]}}
(ROOT / "site" / "data" / "benchmarks.json").write_text(json.dumps(summary, indent=1))
print("figures:", sorted(p.name for p in FIG.glob("*.png")), summary)
