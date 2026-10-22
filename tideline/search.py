"""Small BM25 index and runbook loader (no external dependencies)."""
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

TOKEN = re.compile(r"[a-z0-9_]+")
STOP = frozenset("a an and are as at be but by for from has have i if in is it its my of on or our so that the "
                 "their then there this to was we were what when which with you your".split())


def tokenize(text: str) -> list:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOP]


class BM25:
    def __init__(self, docs, k1=1.5, b=0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(tokenize(d)) for d in docs]
        self.len = [sum(c.values()) for c in self.tf]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 0.0
        df = Counter()
        for c in self.tf:
            df.update(c.keys())
        n = len(self.tf)
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def scores(self, query: str) -> list:
        q = set(tokenize(query))
        out = []
        for tf, ln in zip(self.tf, self.len):
            s = 0.0
            for t in q:
                f = tf.get(t)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * ln / (self.avg or 1)))
            out.append(s)
        return out

    def top(self, query: str, k: int = 3) -> list:
        ranked = sorted(enumerate(self.scores(query)), key=lambda p: -p[1])
        return [(i, s) for i, s in ranked[:k] if s > 0]


@dataclass(frozen=True)
class Runbook:
    id: str
    title: str
    service: str
    category: str
    body: str


@dataclass(frozen=True)
class RunbookHit:
    id: str
    title: str
    service: str
    category: str
    score: float

    def as_dict(self):
        return {"id": self.id, "title": self.title, "service": self.service,
                "category": self.category, "score": round(self.score, 3)}


def load_runbooks(directory: str) -> list:
    books = []
    for path in sorted(Path(directory).glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        meta, body = {}, raw
        if raw.startswith("---"):
            _, header, body = raw.split("---", 2)
            for line in header.strip().splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip()
        missing = {"title", "service", "category"} - meta.keys()
        if missing:
            raise ValueError(f"{path.name}: missing front matter {sorted(missing)}")
        books.append(Runbook(path.stem, meta["title"], meta["service"], meta["category"], body.strip()))
    return books


class RunbookIndex:
    def __init__(self, runbooks):
        self.runbooks = list(runbooks)
        self.by_id = {r.id: r for r in self.runbooks}
        # title and service are repeated so they weigh more than body text
        self.bm25 = BM25([f"{r.title} {r.title} {r.service} {r.category} {r.body}" for r in self.runbooks])

    def search(self, query: str, k: int = 3) -> list:
        return [RunbookHit(self.runbooks[i].id, self.runbooks[i].title, self.runbooks[i].service,
                           self.runbooks[i].category, s) for i, s in self.bm25.top(query, k)]
