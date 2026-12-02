"""One-off migration: copy causaltwin-ai-main into the Twinie layout.

Copies (never moves) every source, test, script, config and result file, then
rewrites dotted ``causaltwin.*`` module names to their new ``twinie.*`` homes.
Nothing else in the code is changed. The MCP protocol names (server name
``causaltwin``, the ``causaltwin://`` URI scheme, the ``causaltwin_graph``
template) are left alone on purpose so existing MCP clients keep working.

Usage:  python scripts/migrate_from_causaltwin.py <path-to-causaltwin-ai-main> [--dry-run]
Refuses to overwrite any existing destination file.
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

TWINIE = Path(__file__).resolve().parents[1]

# source path (relative to causaltwin-ai-main) -> destination (relative to twinie/)
FILES = {
    # engine
    "src/causaltwin/__init__.py": "src/twinie/__init__.py",
    "src/causaltwin/_telemetry.py": "src/twinie/engine/telemetry/schema.py",
    "src/causaltwin/engine/__init__.py": "src/twinie/engine/simulator/__init__.py",
    "src/causaltwin/engine/simulator.py": "src/twinie/engine/simulator/simulator.py",
    "src/causaltwin/engine/ground_truth.py": "src/twinie/engine/simulator/ground_truth.py",
    "src/causaltwin/discovery/__init__.py": "src/twinie/engine/discovery/__init__.py",
    "src/causaltwin/discovery/config.py": "src/twinie/engine/discovery/config.py",
    "src/causaltwin/discovery/engine.py": "src/twinie/engine/discovery/engine.py",
    "src/causaltwin/discovery/models.py": "src/twinie/engine/discovery/models.py",
    "src/causaltwin/monitoring/__init__.py": "src/twinie/engine/monitoring/__init__.py",
    "src/causaltwin/monitoring/data_quality.py": "src/twinie/engine/monitoring/data_quality.py",
    "src/causaltwin/monitoring/regime_monitor.py": "src/twinie/engine/monitoring/regime_monitor.py",
    "src/causaltwin/scm/__init__.py": "src/twinie/engine/scm.py",  # re-export facade, same names
    "src/causaltwin/scm/models.py": "src/twinie/engine/causal_model/models.py",
    "src/causaltwin/scm/builder.py": "src/twinie/engine/causal_model/builder.py",
    "src/causaltwin/scm/identifier.py": "src/twinie/engine/identification/identifier.py",
    "src/causaltwin/scm/estimator.py": "src/twinie/engine/estimation/estimator.py",
    "src/causaltwin/configs/simulator.yaml": "src/twinie/configs/simulator.yaml",
    # evaluation
    "src/causaltwin/evaluation/__init__.py": "src/twinie/evaluation/__init__.py",
    "src/causaltwin/evaluation/benchmark.py": "src/twinie/evaluation/discovery/benchmark.py",
    "src/causaltwin/evaluation/effect_evaluation.py": "src/twinie/evaluation/estimation/effect_evaluation.py",
    # integrations
    "src/causaltwin/mcp/__init__.py": "src/twinie/integrations/mcp/__init__.py",
    "src/causaltwin/mcp/server.py": "src/twinie/integrations/mcp/server.py",
    "src/causaltwin/mcp/session.py": "src/twinie/integrations/mcp/session.py",
    # repo-level
    "configs/simulator.yaml": "config/simulator.yaml",
    "datasets/.gitkeep": "data/.gitkeep",
    "results/discovery_benchmark.json": "results/discovery_benchmark.json",
    "results/effect_evaluation.json": "results/effect_evaluation.json",
    "scripts/benchmark_discovery.py": "scripts/benchmark_discovery.py",
    "scripts/verify_m1.py": "scripts/verify_m1.py",
    "README.md": "docs/research/CAUSALTWIN_README.md",
}
for t in ("data_quality", "discovery", "effect_evaluation", "estimator", "evaluation_harness",
          "identifier", "mcp_server", "mcp_session", "regime_monitor", "scm", "simulator"):
    FILES[f"tests/test_{t}.py"] = f"tests/test_{t}.py"

# New package markers with no code: one docstring line each.
NEW_INITS = {
    "src/twinie/engine/__init__.py": "Causal engine: simulator, telemetry, monitoring, discovery, causal model, identification, estimation.",
    "src/twinie/engine/telemetry/__init__.py": "Observable telemetry schema and operating limits.",
    "src/twinie/engine/causal_model/__init__.py": "Partial structural causal model (PAG-preserving) and its builder.",
    "src/twinie/engine/identification/__init__.py": "Intervention identification (PAG Generalized Adjustment Criterion).",
    "src/twinie/engine/estimation/__init__.py": "G-computation effect estimation with block-bootstrap intervals and abstention.",
    "src/twinie/evaluation/discovery/__init__.py": "Offline discovery benchmark against the simulator's latent-projected graph.",
    "src/twinie/evaluation/estimation/__init__.py": "Oracle effect evaluation: estimates versus simulator do() ground truth.",
    "src/twinie/integrations/__init__.py": "Adapters that expose the engine to external clients.",
}

# Longest prefix wins. Old dotted module -> new dotted module.
MODULES = {
    "causaltwin.engine.simulator": "twinie.engine.simulator.simulator",
    "causaltwin.engine.ground_truth": "twinie.engine.simulator.ground_truth",
    "causaltwin.engine": "twinie.engine.simulator",
    "causaltwin._telemetry": "twinie.engine.telemetry.schema",
    "causaltwin.discovery": "twinie.engine.discovery",
    "causaltwin.monitoring": "twinie.engine.monitoring",
    "causaltwin.scm.models": "twinie.engine.causal_model.models",
    "causaltwin.scm.builder": "twinie.engine.causal_model.builder",
    "causaltwin.scm.identifier": "twinie.engine.identification.identifier",
    "causaltwin.scm.estimator": "twinie.engine.estimation.estimator",
    "causaltwin.scm": "twinie.engine.scm",
    "causaltwin.evaluation.benchmark": "twinie.evaluation.discovery.benchmark",
    "causaltwin.evaluation.effect_evaluation": "twinie.evaluation.estimation.effect_evaluation",
    "causaltwin.evaluation": "twinie.evaluation",
    "causaltwin.mcp": "twinie.integrations.mcp",
    "causaltwin": "twinie",
}
DOTTED = re.compile(r"\bcausaltwin(?:\.[A-Za-z_]\w*)+")
# The only non-dotted references that name the Python package (not the MCP protocol).
BARE = [(re.compile(r"^(\s*)import causaltwin$", re.M), r"\1import twinie"),
        (re.compile(r'resources\.files\("causaltwin"\)'), 'resources.files("twinie")')]


def rewrite_name(m: re.Match) -> str:
    name = m.group(0)
    for old in sorted(MODULES, key=len, reverse=True):
        if name == old or name.startswith(old + "."):
            return MODULES[old] + name[len(old):]
    return name


def rewrite(text: str, log: list[str]) -> str:
    def sub(m: re.Match) -> str:
        new = rewrite_name(m)
        if new != m.group(0):
            log.append(f"{m.group(0)} -> {new}")
        return new
    text = DOTTED.sub(sub, text)
    for pat, repl in BARE:
        text, n = pat.subn(repl, text)
        if n:
            log.append(f"{pat.pattern} x{n}")
    return text


def main(src_root: Path, dry: bool) -> None:
    planned = {TWINIE / d for d in FILES.values()} | {TWINIE / d for d in NEW_INITS}
    clashes = sorted(str(p) for p in planned if p.exists())
    if clashes:
        sys.exit("refusing to overwrite existing files:\n  " + "\n  ".join(clashes))
    for rel_src, rel_dst in FILES.items():
        src, dst = src_root / rel_src, TWINIE / rel_dst
        if not src.is_file():
            sys.exit(f"missing source file: {src}")
        log: list[str] = []
        print(f"COPY {rel_src} -> twinie/{rel_dst}")
        if dry:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.suffix == ".py":
            dst.write_text(rewrite(src.read_text(encoding="utf-8"), log), encoding="utf-8", newline="")
            for line in sorted(set(log)):
                print(f"    rewrote {line}")
        else:
            shutil.copy2(src, dst)
    for rel, doc in NEW_INITS.items():
        print(f"NEW  twinie/{rel}")
        if not dry:
            (TWINIE / rel).parent.mkdir(parents=True, exist_ok=True)
            (TWINIE / rel).write_text(f'"""{doc}"""\n', encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]).resolve(), "--dry-run" in sys.argv)
