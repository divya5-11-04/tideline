import json
import sqlite3
from datetime import datetime, timezone

SERVICES = ["spark", "flink", "airflow", "trino", "druid", "notebooks", "agents"]
CATEGORIES = ["failure", "performance", "access", "capacity", "data_quality", "how_to", "other"]
SEVERITIES = ["sev1", "sev2", "sev3"]
STATUSES = ["open", "in_progress", "resolved"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL DEFAULT 'api',
    channel TEXT,
    slack_ts TEXT,
    author TEXT NOT NULL DEFAULT 'unknown',
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    first_response_at TEXT,
    resolved_at TEXT,
    service TEXT NOT NULL DEFAULT 'unknown',
    category TEXT NOT NULL DEFAULT 'other',
    severity TEXT NOT NULL DEFAULT 'sev3' CHECK (severity IN ('sev1','sev2','sev3')),
    confidence REAL NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','resolved')),
    suggested_runbooks TEXT NOT NULL DEFAULT '[]',
    UNIQUE (channel, slack_ts)
);
CREATE INDEX IF NOT EXISTS idx_requests_created ON requests (created_at);
CREATE INDEX IF NOT EXISTS idx_requests_service ON requests (service, status);
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    service TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('sev1','sev2','sev3')),
    title TEXT NOT NULL,
    started_at TEXT NOT NULL,
    resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_incidents_started ON incidents (started_at);
"""


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def insert_request(conn, *, text, created_at, source="api", channel=None, slack_ts=None,
                   author="unknown", triage=None, status="open", first_response_at=None,
                   resolved_at=None):
    """Insert a request. Returns the new id, or None if (channel, slack_ts) already exists."""
    t = triage
    cur = conn.execute(
        """INSERT OR IGNORE INTO requests
           (source, channel, slack_ts, author, text, created_at, first_response_at, resolved_at,
            service, category, severity, confidence, status, suggested_runbooks)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (source, channel, slack_ts, author, text, iso(created_at),
         iso(first_response_at) if first_response_at else None,
         iso(resolved_at) if resolved_at else None,
         t.service if t else "unknown", t.category if t else "other",
         t.severity if t else "sev3", t.confidence if t else 0.0, status,
         json.dumps([r.as_dict() for r in t.runbooks]) if t else "[]"),
    )
    conn.commit()
    return cur.lastrowid if cur.rowcount else None
