"""Rule and retrieval based triage: service, category, severity, suggested runbooks."""
from dataclasses import dataclass, field

from .search import RunbookIndex, tokenize

SERVICE_TERMS = {
    "spark": {"spark": 3, "pyspark": 3, "executor": 2, "executors": 2, "driver": 1, "shuffle": 2, "rdd": 2,
              "dataframe": 1, "submit": 1, "skew": 1, "broadcast join": 2, "partitions": 1, "oomkilled": 1,
              "fetchfailedexception": 3, "stage": 1},
    "flink": {"flink": 3, "checkpoint": 2, "checkpoints": 2, "savepoint": 3, "savepoints": 3, "watermark": 2,
              "watermarks": 2, "backpressure": 2, "taskmanager": 3, "taskmanagers": 3, "jobmanager": 3,
              "rocksdb": 2, "state backend": 2, "streaming": 1, "sink": 1, "exactly once": 1},
    "airflow": {"airflow": 3, "dag": 3, "dags": 3, "scheduler": 2, "task instance": 2, "task instances": 2,
                "sensor": 1, "backfill": 2, "trigger rule": 2, "trigger rules": 2, "xcom": 2, "dag run": 2,
                "pool": 1, "cron": 1, "upstream": 1},
    "trino": {"trino": 3, "presto": 2, "coordinator": 1, "catalog": 1, "per node": 2, "splits": 1,
              "connector": 1, "hive": 1, "iceberg": 1, "cte": 1, "sql": 1, "jdbc": 1, "resource group": 2,
              "exceeded_local_memory_limit": 3, "explain analyze": 2, "query": 1},
    "druid": {"druid": 3, "segment": 2, "segments": 2, "historical": 2, "historicals": 2, "broker": 2,
              "overlord": 2, "ingestion": 2, "supervisor": 2, "datasource": 2, "rollup": 2, "compaction": 2,
              "middlemanager": 3, "timeseries": 1, "granularity": 1},
    "notebooks": {"notebook": 3, "notebooks": 3, "kernel": 3, "jupyter": 3, "jupyterhub": 3, "cell": 1,
                  "cells": 1, "culling": 2, "pip install": 2, "spawn": 2, "csv": 1, "pandas": 1},
    "agents": {"agent": 2, "agents": 2, "llm": 3, "prompt": 2, "tool call": 3, "tool calling": 3, "mcp": 3,
               "token": 1, "tokens": 1, "context window": 3, "model": 1, "hallucination": 2, "embedding": 2,
               "embeddings": 2, "vector": 2, "guardrail": 2, "gateway": 1},
}

CATEGORY_TERMS = {
    "failure": {"failed": 2, "failing": 2, "fails": 2, "failure": 2, "crash": 2, "crashed": 2, "crashing": 2,
                "error": 1, "exception": 2, "killed": 1, "stuck": 1, "dead": 2, "died": 2, "dying": 2,
                "restarting": 2, "traceback": 2, "exit code": 2, "down": 1, "not starting": 2, "won": 0},
    "performance": {"slow": 2, "slower": 2, "latency": 2, "timeout": 2, "timeouts": 2, "timing out": 2,
                    "timed out": 2, "lag": 2, "lagging": 2, "backpressure": 2, "p99": 2, "hanging": 2,
                    "hangs": 2, "hang": 2, "degraded": 2, "throughput": 2, "crawling": 2, "laggy": 2,
                    "hours": 1, "queueing": 1, "queued": 1},
    "access": {"permission": 2, "permissions": 2, "denied": 3, "access": 2, "forbidden": 3, "403": 3,
               "unauthorized": 3, "401": 3, "grant": 2, "acl": 2, "credentials": 2, "login": 2, "sso": 2,
               "role": 1, "entitlement": 2, "sign in": 2},
    "capacity": {"quota": 3, "capacity": 3, "oom": 2, "memory": 2, "disk": 2, "storage": 2, "cores": 2,
                 "resources": 2, "pending": 1, "increase": 1, "autoscaling": 2, "slots": 2, "exceeded": 2,
                 "rate limit": 3, "limit": 1, "full": 1, "bigger": 1, "more": 0.5},
    "data_quality": {"missing": 2, "duplicate": 2, "duplicates": 2, "wrong": 2, "stale": 3, "incorrect": 2,
                     "null": 2, "nulls": 2, "mismatch": 2, "outdated": 2, "inconsistent": 2, "freshness": 3,
                     "row count": 3, "rows": 1, "corrupt": 2, "old data": 2, "yesterday": 1, "late": 1},
    "how_to": {"how do": 4, "how to": 4, "how can": 4, "best practice": 3, "is there a way": 4, "what is": 3,
               "recommended way": 3, "difference": 2, "documentation": 2, "docs": 2, "guide": 1,
               "should": 1, "set up": 2, "how": 1, "reprocess": 1},
}

SEV1_TERMS = ("outage", "all jobs", "everything is down", "down for everyone", "data loss", "sev1", "p0", "every query")
SEV2_TERMS = ("urgent", "blocking", "blocked", "production", "prod ", "deadline", "asap", "sla")

# Weights for mixing retrieval votes into the lexicon scores (kept small so names still dominate).
RETRIEVAL_TOP_WEIGHT = 1.5
RETRIEVAL_REST_WEIGHT = 0.75


@dataclass
class TriageResult:
    service: str = "unknown"
    category: str = "other"
    severity: str = "sev3"
    confidence: float = 0.0
    runbooks: list = field(default_factory=list)

    def as_dict(self):
        return {"service": self.service, "category": self.category, "severity": self.severity,
                "confidence": round(self.confidence, 2), "runbooks": [r.as_dict() for r in self.runbooks]}


def _features(text: str) -> set:
    toks = tokenize(text)
    feats = set(toks)
    feats.update(f"{a} {b}" for a, b in zip(toks, toks[1:]))
    feats.update(f"{a} {b} {c}" for a, b, c in zip(toks, toks[1:], toks[2:]))
    return feats


def _score(feats: set, lexicon: dict) -> dict:
    return {label: sum(w for term, w in terms.items() if term in feats) for label, terms in lexicon.items()}


def _severity(text: str, category: str) -> str:
    low = text.lower() + " "
    if category == "how_to":
        return "sev3"
    if any(t in low for t in SEV1_TERMS):
        return "sev1"
    if any(t in low for t in SEV2_TERMS):
        return "sev2"
    return "sev3"


def triage(text: str, index: RunbookIndex = None, use_lexicon: bool = True, use_retrieval: bool = True) -> TriageResult:
    feats = _features(text)
    svc = _score(feats, SERVICE_TERMS) if use_lexicon else {s: 0.0 for s in SERVICE_TERMS}
    cat = _score(feats, CATEGORY_TERMS) if use_lexicon else {c: 0.0 for c in CATEGORY_TERMS}
    hits = index.search(text, 3) if (index and use_retrieval) else []
    for rank, hit in enumerate(hits):
        w = (hit.score / hits[0].score) * (RETRIEVAL_TOP_WEIGHT if rank == 0 else RETRIEVAL_REST_WEIGHT)
        if hit.service in svc:
            svc[hit.service] += w
        if hit.category in cat:
            cat[hit.category] += w

    best_svc, svc_top = max(svc.items(), key=lambda p: p[1])
    best_cat, cat_top = max(cat.items(), key=lambda p: p[1])
    total = sum(svc.values())
    service = best_svc if svc_top > 0 else "unknown"
    category = best_cat if cat_top > 0 else "other"
    confidence = (svc_top / total) * min(1.0, svc_top / 4.0) if total > 0 else 0.0
    return TriageResult(service, category, _severity(text, category), confidence, hits)
