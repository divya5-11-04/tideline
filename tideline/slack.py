"""Slack integration without an SDK: signature check, slash command, message events."""
import hashlib
import hmac
import logging
import threading
import time
from datetime import datetime, timezone

import requests

from .agent import Context, answer_question
from .db import insert_request, SERVICES
from .metrics import service_health
from .triage import triage

log = logging.getLogger(__name__)
HELP = ("Commands:\n`/tideline status [service]` - platform health\n"
        "`/tideline ask <question>` - triage and runbook suggestions\n"
        f"Services: {', '.join(SERVICES)}")


def verify_signature(secret, timestamp, body: bytes, signature, now=None, tolerance=300) -> bool:
    if not (secret and timestamp and signature):
        return False
    try:
        age = abs((now or time.time()) - int(timestamp))
    except ValueError:
        return False
    if age > tolerance:
        return False
    base = b"v0:" + timestamp.encode() + b":" + body
    expected = "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def sign(secret, timestamp, body: bytes) -> str:
    """Helper used by tests and the local smoke script to build a valid Slack signature."""
    return "v0=" + hmac.new(secret.encode(), b"v0:" + str(timestamp).encode() + b":" + body, hashlib.sha256).hexdigest()


class Poster:
    """Posts replies with chat.postMessage. Without a bot token it logs and returns False."""

    def __init__(self, token, session=requests):
        self.token, self.session = token, session

    def post(self, channel, thread_ts, text) -> bool:
        if not self.token:
            log.info("no SLACK_BOT_TOKEN set; reply not sent")
            return False
        r = self.session.post("https://slack.com/api/chat.postMessage", timeout=10,
                              headers={"Authorization": f"Bearer {self.token}"},
                              json={"channel": channel, "thread_ts": thread_ts, "text": text})
        ok = r.ok and r.json().get("ok", False)
        if not ok:
            log.warning("chat.postMessage failed: %s", r.text[:200])
        return ok


def _status_text(ctx, service=None):
    health = service_health(ctx.conn, ctx.now)
    if service:
        if service not in health:
            return f"Unknown service `{service}`. Services: {', '.join(SERVICES)}"
        h = health[service]
        return f"{service}: {h['status']} ({h['active_incidents']} active incidents, {h['open_requests']} open requests)"
    icon = {"green": ":large_green_circle:", "amber": ":large_yellow_circle:", "red": ":red_circle:"}
    return "\n".join(f"{icon[h['status']]} {s}: {h['status']}, {h['open_requests']} open requests" for s, h in health.items())


def handle_command(text, ctx: Context, response_url=None, async_post=None):
    parts = (text or "").strip().split(None, 1)
    cmd = parts[0].lower() if parts else "help"
    arg = parts[1].strip() if len(parts) > 1 else ""
    if cmd == "status":
        return {"response_type": "ephemeral", "text": _status_text(ctx, arg.lower() or None)}
    if cmd == "ask" and arg:
        if ctx.cfg.anthropic_api_key and response_url:
            # Slack requires an answer within 3 seconds; the LLM can be slower, so answer later.
            def work():
                res = answer_question(arg, ctx)
                (async_post or (lambda u, p: requests.post(u, json=p, timeout=10)))(
                    response_url, {"response_type": "ephemeral", "text": res.answer})
            threading.Thread(target=work, daemon=True).start()
            return {"response_type": "ephemeral", "text": "Looking into it..."}
        return {"response_type": "ephemeral", "text": answer_question(arg, ctx).answer}
    return {"response_type": "ephemeral", "text": HELP}


def handle_event(payload, ctx: Context, poster: Poster):
    """Process an Events API payload. Returns a dict describing what happened (used by tests and logs)."""
    if payload.get("type") == "url_verification":
        return {"challenge": payload.get("challenge", "")}
    ev = payload.get("event", {})
    if ev.get("type") != "message" or ev.get("subtype") or ev.get("bot_id") or ev.get("thread_ts"):
        return {"action": "ignored"}
    channel, text = ev.get("channel"), (ev.get("text") or "").strip()
    if not text or (ctx.cfg.slack_channels and channel not in ctx.cfg.slack_channels):
        return {"action": "ignored"}
    created = datetime.fromtimestamp(float(ev["ts"]), tz=timezone.utc).replace(microsecond=0)
    t = triage(text, ctx.index)
    rid = insert_request(ctx.conn, text=text, created_at=created, source="slack", channel=channel,
                         slack_ts=ev["ts"], author=ev.get("user", "unknown"), triage=t)
    if rid is None:
        return {"action": "duplicate"}
    replied = False
    if t.confidence >= ctx.cfg.reply_threshold and t.runbooks:
        reply = (f"Thanks, this looks like a {t.category.replace('_', ' ')} issue on {t.service}. "
                 "These runbooks may help while the team picks it up:\n" +
                 "\n".join(f"- {r.title} (`{r.id}`)" for r in t.runbooks))
        replied = poster.post(channel, ev["ts"], reply)
    return {"action": "stored", "request_id": rid, "replied": replied, "triage": t.as_dict()}
