"""Support agent with tool calling.

Two modes share the same tools:
  * LLM mode: Anthropic Messages API tool-use loop (needs ANTHROPIC_API_KEY and network access).
  * Local mode: deterministic answer built from triage, runbook search, health and incident data.
If the LLM call fails for any reason, the local answer is returned and the mode says so.
"""
import json
import logging
from dataclasses import dataclass, field
from datetime import timedelta

import requests

from .db import SERVICES, iso
from .metrics import service_health
from .search import BM25
from .triage import triage

log = logging.getLogger(__name__)
API_URL = "https://api.anthropic.com/v1/messages"
MAX_STEPS = 5
SYSTEM = ("You are a support assistant for an internal data platform team. Use the tools to look up runbooks, "
          "service health, recent incidents and similar past requests before answering. Answer briefly, name the "
          "runbook ids you relied on, and say so when the tools returned nothing relevant. Never invent runbooks.")

TOOLS = [
    {"name": "search_runbooks", "description": "Search the runbook library. Returns ids, titles and the first steps.",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
                      "required": ["query"]}},
    {"name": "get_service_health", "description": "Current health status (green/amber/red) for one service or all.",
     "input_schema": {"type": "object", "properties": {"service": {"type": "string", "enum": SERVICES}}}},
    {"name": "list_recent_incidents", "description": "Incidents from the last N days, optionally for one service.",
     "input_schema": {"type": "object", "properties": {"service": {"type": "string", "enum": SERVICES},
                                                       "days": {"type": "integer"}}}},
    {"name": "find_similar_requests", "description": "Past support requests similar to a text, with their status.",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
                      "required": ["query"]}},
]


@dataclass
class Context:
    conn: object
    index: object
    cfg: object
    now: object


@dataclass
class AgentResult:
    answer: str
    mode: str
    tool_calls: list = field(default_factory=list)


class ToolBox:
    def __init__(self, ctx: Context):
        self.ctx = ctx

    def run(self, name, args):
        fn = getattr(self, f"_{name}", None) if name in {t["name"] for t in TOOLS} else None
        if fn is None:
            return {"error": f"unknown tool {name!r}"}
        try:
            return fn(**(args or {}))
        except TypeError as exc:
            return {"error": f"bad arguments: {exc}"}

    @staticmethod
    def _limit(v, default=3):
        return max(1, min(int(v), 10)) if isinstance(v, int) else default

    def _search_runbooks(self, query, limit=3):
        hits = self.ctx.index.search(str(query), self._limit(limit))
        return {"results": [{**h.as_dict(), "steps": self.ctx.index.by_id[h.id].body[:600]} for h in hits]}

    def _get_service_health(self, service=None):
        health = service_health(self.ctx.conn, self.ctx.now)
        if service:
            return {service: health[service]} if service in health else {"error": f"unknown service {service!r}"}
        return health

    def _list_recent_incidents(self, service=None, days=7):
        since = iso(self.ctx.now - timedelta(days=max(1, min(int(days), 90))))
        sql, params = "SELECT * FROM incidents WHERE started_at >= ?", [since]
        if service:
            sql += " AND service = ?"
            params.append(service)
        rows = self.ctx.conn.execute(sql + " ORDER BY started_at DESC LIMIT 10", params).fetchall()
        return {"incidents": [{k: r[k] for k in ("service", "severity", "title", "started_at", "resolved_at")} for r in rows]}

    def _find_similar_requests(self, query, limit=3):
        rows = self.ctx.conn.execute("SELECT id, text, service, category, status FROM requests "
                                     "ORDER BY created_at DESC LIMIT 2000").fetchall()
        if not rows:
            return {"results": []}
        bm = BM25([r["text"] for r in rows])
        return {"results": [{"id": rows[i]["id"], "text": rows[i]["text"][:200], "service": rows[i]["service"],
                             "category": rows[i]["category"], "status": rows[i]["status"], "score": round(s, 2)}
                            for i, s in bm.top(str(query), self._limit(limit))]}


def call_anthropic(cfg, messages, session=requests):
    resp = session.post(API_URL, timeout=30, headers={
        "x-api-key": cfg.anthropic_api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json={"model": cfg.llm_model, "max_tokens": 1024, "system": SYSTEM, "tools": TOOLS, "messages": messages})
    resp.raise_for_status()
    return resp.json()


def run_llm_agent(question, toolbox, cfg, call=call_anthropic):
    messages, log_calls = [{"role": "user", "content": question}], []
    for _ in range(MAX_STEPS):
        data = call(cfg, messages)
        content = data.get("content", [])
        if data.get("stop_reason") != "tool_use":
            text = "\n".join(b.get("text", "") for b in content if b.get("type") == "text").strip()
            return AgentResult(text or "(empty answer)", "llm", log_calls)
        messages.append({"role": "assistant", "content": content})
        results = []
        for b in content:
            if b.get("type") == "tool_use":
                out = toolbox.run(b["name"], b.get("input"))
                log_calls.append({"tool": b["name"], "input": b.get("input"), "ok": "error" not in out})
                results.append({"type": "tool_result", "tool_use_id": b["id"], "content": json.dumps(out)[:6000]})
        messages.append({"role": "user", "content": results})
    raise RuntimeError("agent exceeded the maximum number of tool steps")


def local_answer(question, ctx: Context) -> AgentResult:
    box, calls = ToolBox(ctx), []
    t = triage(question, ctx.index)
    lines = [f"Looks like a {t.category.replace('_', ' ')} issue on {t.service} ({t.severity}, confidence {t.confidence:.0%})."]
    rb = box.run("search_runbooks", {"query": question, "limit": 3})
    calls.append({"tool": "search_runbooks", "ok": True})
    if rb["results"]:
        lines.append("Runbooks to check:")
        lines += [f"- {r['title']} ({r['id']})" for r in rb["results"]]
    else:
        lines.append("No matching runbook found.")
    if t.service in SERVICES:
        h = box.run("get_service_health", {"service": t.service})[t.service]
        calls.append({"tool": "get_service_health", "ok": True})
        lines.append(f"{t.service} is {h['status']} right now ({h['active_incidents']} active incidents, "
                     f"{h['open_requests']} open requests).")
        inc = box.run("list_recent_incidents", {"service": t.service, "days": 7})["incidents"]
        calls.append({"tool": "list_recent_incidents", "ok": True})
        if inc:
            lines.append(f"Latest incident: {inc[0]['title']} ({inc[0]['severity']}, started {inc[0]['started_at']}).")
    return AgentResult("\n".join(lines), "local", calls)


def answer_question(question, ctx: Context, call=call_anthropic) -> AgentResult:
    if ctx.cfg.anthropic_api_key:
        try:
            return run_llm_agent(question, ToolBox(ctx), ctx.cfg, call)
        except Exception as exc:  # network, auth, rate limit, malformed response
            log.warning("LLM agent failed, using local answer: %s", exc)
            res = local_answer(question, ctx)
            res.mode = "local-fallback"
            return res
    return local_answer(question, ctx)
