"""Validate the built site: nav pages exist, internal links and images resolve, referenced repo files exist,
generated tool/route names match the data, and no placeholder text remains.  Run after `npm run build`."""
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urldefrag

SITE = Path(__file__).resolve().parents[1]
REPO = SITE.parent
DIST = SITE / "dist"
errors: list[str] = []

nav = json.loads((SITE / "nav.json").read_text("utf-8"))
slugs = [s for sec in nav for s, _ in sec["pages"]]
if len(slugs) != len(set(slugs)):
    errors.append("duplicate slug in nav.json")
for s in slugs:
    for p in (SITE / "docs" / f"{s}.md", DIST / "docs" / f"{s}.html"):
        if not p.exists():
            errors.append(f"missing {p.relative_to(SITE)}")
unlisted = {p.relative_to(SITE / "docs").with_suffix("").as_posix() for p in (SITE / "docs").rglob("*.md") if "_generated" not in p.parts} - set(slugs)
errors += [f"page not in nav: {u}" for u in sorted(unlisted)]

link = re.compile(r'(?:href|src)="([^"]+)"')
for html in DIST.rglob("*.html"):
    text = html.read_text("utf-8")
    for ref in link.findall(text):
        if re.match(r"(https?:|mailto:|#|data:)", ref):
            continue
        target, frag = urldefrag(unquote(ref))
        t = (html.parent / target).resolve()
        if not t.exists():
            errors.append(f"{html.relative_to(DIST)}: broken link {ref}")
        elif frag and t.suffix == ".html" and f'id="{frag}"' not in t.read_text("utf-8"):
            errors.append(f"{html.relative_to(DIST)}: missing anchor {ref}")
    text = re.sub(r"placeholder=\"[^\"]*\"", "", text)
    for bad in ("TODO", "TBD", "lorem ipsum", "PLACEHOLDER", "{{", "<!-- include"):
        if bad.lower() in text.lower():
            errors.append(f"{html.relative_to(DIST)}: contains {bad!r}")

# repo paths named in backticks must exist (only obvious repo-relative file paths)
roots = ("src/", "apps/", "scripts/", "results/", "docs/", "config/", "packages/", "tests/", "data/")
for md in (SITE / "docs").rglob("*.md"):
    for m in re.findall(r"`([^`\s]+)`", md.read_text("utf-8")):
        m = m.split(":")[0].rstrip(",.")
        if m.startswith(roots) and "*" not in m and "{" not in m and "<" not in m and "..." not in m and "…" not in m:
            cand = REPO / m
            if not cand.exists() and not (REPO / "src" / "twinie" / m).exists():
                errors.append(f"{md.relative_to(SITE)}: repo path not found: {m}")

# every real tool is named somewhere in the tool pages; every grouped name is real
mcp = json.loads((SITE / "data" / "mcp.json").read_text("utf-8"))
real = {t["name"] for t in mcp["tools"]}
tools_md = (SITE / "docs" / "mcp" / "tools.md").read_text("utf-8")
grouped = set(re.findall(r"`([a-z_]+)`", tools_md.split("## Conventions")[0]))
grouped = {g for g in grouped if "_" in g}
errors += [f"tools.md names unknown tool {g}" for g in sorted(grouped - real)]
errors += [f"tools.md group list omits {g}" for g in sorted(real - grouped)]

figs = SITE / "public" / "benchmarks"
for n in ("a_true_vs_extra_edges", "b_precision_recall", "c_sample_size", "d_threshold", "e_orientation", "f_effect_validation", "h_runtime"):
    if not (figs / f"{n}.png").exists():
        errors.append(f"missing figure {n}")
for src in ("results/discovery_reliability.json", "results/sweep/sweep_fisherz_full.csv", "results/effect_evaluation.json"):
    if not (REPO / src).exists():
        errors.append(f"benchmark source missing: {src}")

print(f"checked {len(slugs)} pages, {len(real)} tools")
if errors:
    print("\n".join(errors))
    sys.exit(1)
print("OK")
