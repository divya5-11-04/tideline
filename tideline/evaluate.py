"""Evaluate triage on (a) a hand-written held-out CSV and (b) freshly generated synthetic messages."""
import csv
import random
from pathlib import Path

from .datagen import make_message
from .triage import triage

VARIANTS = {
    "lexicon only": dict(use_lexicon=True, use_retrieval=False),
    "retrieval only": dict(use_lexicon=False, use_retrieval=True),
    "lexicon + retrieval": dict(use_lexicon=True, use_retrieval=True),
}


def load_heldout(path):
    with open(path, newline="", encoding="utf-8") as f:
        return [(r["text"], r["service"], r["category"], r["severity"]) for r in csv.DictReader(f)]


def synthetic_set(n=500, seed=2024, direct=None):
    rng = random.Random(seed)
    return [make_message(rng, direct=direct) for _ in range(n)]


def score(rows, index, **kw):
    """Runbook hit@3 is only counted for rows where the library has a matching runbook
    (same category, and same service or a general runbook)."""
    n = len(rows)
    svc = cat = sev = hit = eligible = 0
    for text, s, c, v in rows:
        r = triage(text, index, **kw)
        svc += r.service == s
        cat += r.category == c
        sev += r.severity == v
        if any(b.category == c and b.service in (s, "general") for b in index.runbooks):
            eligible += 1
            hit += any(h.category == c and h.service in (s, "general") for h in r.runbooks)
    return {"n": n, "service": svc / n, "category": cat / n, "severity": sev / n,
            "runbook_hit@3": (hit / eligible) if (eligible and kw.get("use_retrieval", True)) else None,
            "eligible": eligible}


def errors(rows, index, **kw):
    """Misclassified rows for one method: (text, field, expected, got)."""
    out = []
    for text, s, c, v in rows:
        r = triage(text, index, **kw)
        for field, want, got in (("service", s, r.service), ("category", c, r.category), ("severity", v, r.severity)):
            if want != got:
                out.append((text, field, want, got))
    return out


def run_all(index, heldout_path):
    hard = Path(heldout_path).with_name("heldout_hard.csv")
    sets = {
        "hand-written held-out": load_heldout(heldout_path),
        **({"hand-written, service rarely named": load_heldout(hard)} if hard.exists() else {}),
        "synthetic, service named": synthetic_set(direct=True),
        "synthetic, service not named": synthetic_set(direct=False, seed=2025),
    }
    return {name: {v: score(rows, index, **kw) for v, kw in VARIANTS.items()} for name, rows in sets.items()}


def to_markdown(results):
    out = ["| Dataset (n) | Method | Service | Category | Severity | Runbook hit@3 (eligible rows) |", "|---|---|---|---|---|---|"]
    for ds, variants in results.items():
        for v, m in variants.items():
            out.append(f"| {ds} ({m['n']}) | {v} | {m['service']:.1%} | {m['category']:.1%} | "
                       f"{m['severity']:.1%} | {('n/a' if m['runbook_hit@3'] is None else format(m['runbook_hit@3'], '.1%'))} |")
    return "\n".join(out)
