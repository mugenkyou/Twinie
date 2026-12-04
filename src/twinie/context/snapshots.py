"""Comparison of two causal graph snapshots (PAGs), with every difference qualified.

A structural difference between two discovered graphs is not evidence that a physical mechanism changed: it can
come from a different discovery configuration, different background knowledge, or plain sampling variation.
This module reports what differs and why it cannot yet be read as a real change; it never claims a mechanism.
"""
from __future__ import annotations

from typing import Any

from twinie.engine.discovery.config import SETPOINT_COLUMNS

INTERPRETATION = ("Structural differences between discovered graphs are descriptive. They are not proof that a "
                  "physical mechanism changed: configuration, background knowledge and sampling variation can all "
                  "change a graph. Stability diagnostics, when absent, mean sampling variation is unmeasured.")


def _edges(snapshot: dict[str, Any]) -> dict[tuple[str, str], tuple[str, str]]:
    out = {}
    for e in snapshot["edges"]:
        a, ma, b, mb = e["source"], e["source_endpoint"], e["target"], e["target_endpoint"]
        if b < a:
            a, ma, b, mb = b, mb, a, ma
        out[(a, b)] = (ma, mb)
    return out


def _notation(pair: tuple[str, str], marks: tuple[str, str]) -> str:
    from twinie.engine.discovery.models import format_edge_notation

    return format_edge_notation(pair[0], pair[1], marks[0], marks[1])


def compare_snapshots(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Compare two snapshots. `a` is the baseline, `b` the one being checked against it."""
    reasons = [f"snapshot {s['snapshot_id']} has discovery status {s['status']}; there is no graph to compare."
               for s in (a, b) if s["status"] != "SUCCESS"]
    base = {"snapshots": [a["snapshot_id"], b["snapshot_id"]], "interpretation": INTERPRETATION}
    if reasons:
        return {**base, "status": "NOT_COMPARABLE", "reasons": reasons, "changes": [], "counts": {}}

    cfg_a, cfg_b = a["discovery_config"], b["discovery_config"]
    cfg_diff = {k: [cfg_a.get(k), cfg_b.get(k)] for k in sorted(set(cfg_a) | set(cfg_b)) if cfg_a.get(k) != cfg_b.get(k)}
    va, vb = set(a["variables"]), set(b["variables"])
    like_for_like = not cfg_diff and va == vb
    notes: list[str] = []
    if cfg_diff:
        notes.append(f"discovery configuration differs ({sorted(cfg_diff)}); differences may reflect configuration, not data.")
    if va != vb:
        notes.append(f"variable sets differ (only in baseline: {sorted(va - vb)}; only in other: {sorted(vb - va)}); "
                     "edges on those variables are not comparable.")
    if a["dataset_fingerprint"] == b["dataset_fingerprint"]:
        notes.append("same data: any difference comes from configuration or algorithm randomness, not from the data.")
    sa, sb = a.get("stability"), b.get("stability")
    if sa is None or sb is None:
        notes.append("no stability diagnostic on at least one snapshot: sampling variation is unmeasured.")
    else:
        notes.append("stability diagnostics present: recurrence under row subsampling is empirical, not a causal probability.")
    freq = [{tuple(e["pair"]): e["adjacency_frequency"] for e in (s or {}).get("edges", [])} for s in (sa, sb)]
    tiers_differ = "enforce_setpoint_tiers" in cfg_diff
    ea, eb = _edges(a), _edges(b)
    shared = va & vb
    changes, counts = [], {"unchanged": 0, "added": 0, "removed": 0, "mark_changed": 0, "not_comparable": 0}
    for pair in sorted(set(ea) | set(eb)):
        ma, mb = ea.get(pair), eb.get(pair)
        if not set(pair) <= shared:
            kind = "not_comparable"
        elif ma is None:
            kind = "added"
        elif mb is None:
            kind = "removed"
        else:
            kind = "unchanged" if ma == mb else "mark_changed"
        counts[kind] += 1
        why = []
        if kind != "unchanged":
            if cfg_diff:
                why.append("configuration differs")
            if tiers_differ and set(pair) & set(SETPOINT_COLUMNS):
                why.append("setpoint-tier background knowledge differs; it orients setpoint edges by assumption")
        for side, f, n in (("baseline", freq[0], sa), ("other", freq[1], sb)):
            if kind != "unchanged" and n is not None and pair in f and f[pair] < 1.0:
                why.append(f"{side}: this adjacency recurs in only {f[pair]:.0%} of {n['n_runs']} resampled runs")
        item = {"variables": list(pair), "change": kind,
                "baseline": _notation(pair, ma) if ma else None, "other": _notation(pair, mb) if mb else None,
                # an edge with a circle endpoint is unresolved on that side, so reading it as settled would overreach
                "uncertain": any("CIRCLE" in m for m in (ma, mb) if m), "possible_explanations": why}
        if kind == "mark_changed":
            ca, cb = ma.count("CIRCLE"), mb.count("CIRCLE")
            item["resolution"] = "refined" if cb < ca else "less_resolved" if cb > ca else "reoriented"
        changes.append(item)
    return {**base, "status": "LIKE_FOR_LIKE" if like_for_like else "CONFIGURATION_OR_VARIABLES_DIFFER",
            "config_differences": cfg_diff, "notes": notes, "counts": counts, "changes": changes,
            "unresolved_edges": sum(c["uncertain"] for c in changes)}
