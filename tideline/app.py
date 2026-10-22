import json
import logging

from flask import Flask, abort, g, jsonify, redirect, render_template, request, url_for

from . import metrics
from .agent import Context, answer_question
from .charts import bar_chart, line_chart
from .config import Config
from .db import CATEGORIES, SERVICES, SEVERITIES, STATUSES, connect, init_db, insert_request, iso, now_utc
from .search import RunbookIndex, load_runbooks
from .slack import Poster, handle_command, handle_event, verify_signature
from .triage import triage

PAGE_SIZE = 25
MAX_TEXT = 4000


def create_app(cfg: Config = None, now_fn=now_utc) -> Flask:
    cfg = cfg or Config.from_env()
    app = Flask(__name__)
    app.config["CFG"] = cfg
    index = RunbookIndex(load_runbooks(cfg.runbook_dir))
    boot = connect(cfg.db_path)
    init_db(boot)
    boot.close()
    poster = Poster(cfg.slack_bot_token)

    def db():
        if "db" not in g:
            g.db = connect(cfg.db_path)
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    def ctx():
        return Context(db(), index, cfg, now_fn())

    def require_token():
        if cfg.api_token and request.headers.get("Authorization") != f"Bearer {cfg.api_token}":
            abort(401)

    @app.template_filter("mins")
    def fmt_minutes(v):
        if v is None:
            return "n/a"
        return f"{v:.0f} min" if v < 120 else f"{v / 60:.1f} h"

    @app.template_filter("hours")
    def fmt_hours(v):
        return "n/a" if v is None else f"{v:.1f} h"

    @app.get("/healthz")
    def healthz():
        db().execute("SELECT 1")
        return {"status": "ok", "runbooks": len(index.runbooks)}

    # ---- dashboard and pages -------------------------------------------------------------------
    @app.get("/")
    def dashboard():
        days = request.args.get("days", 30, type=int)
        days = days if days in (7, 30, 90) else 30
        m = metrics.summary(db(), now_fn(), days)
        recent = db().execute("SELECT * FROM incidents ORDER BY started_at DESC LIMIT 6").fetchall()
        charts = {
            "daily": line_chart(list(m["daily"].keys()), list(m["daily"].values())),
            "service": bar_chart(list(m["by_service"].keys()), list(m["by_service"].values())),
            "category": bar_chart([c.replace("_", " ") for c in m["by_category"]], list(m["by_category"].values())),
        }
        return render_template("dashboard.html", m=m, charts=charts, recent=recent, days=days)

    @app.get("/requests")
    def requests_list():
        page = max(request.args.get("page", 1, type=int), 1)
        where, params = [], []
        for key, allowed in (("service", SERVICES + ["unknown"]), ("status", STATUSES), ("severity", SEVERITIES)):
            v = request.args.get(key)
            if v in allowed:
                where.append(f"{key} = ?")
                params.append(v)
        q = request.args.get("q", "").strip()
        if q:
            where.append("text LIKE ?")
            params.append(f"%{q}%")
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        total = db().execute(f"SELECT COUNT(*) FROM requests{clause}", params).fetchone()[0]
        rows = db().execute(f"SELECT * FROM requests{clause} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                            params + [PAGE_SIZE, (page - 1) * PAGE_SIZE]).fetchall()
        return render_template("requests.html", rows=rows, total=total, page=page, pages=max(1, -(-total // PAGE_SIZE)),
                               services=SERVICES, statuses=STATUSES, severities=SEVERITIES, args=request.args,
                               qs={k: v for k, v in request.args.items() if k != "page" and v})

    @app.get("/requests/<int:rid>")
    def request_detail(rid):
        row = db().execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
        if row is None:
            abort(404)
        return render_template("request_detail.html", r=row, runbooks=json.loads(row["suggested_runbooks"]),
                               statuses=STATUSES)

    def set_status(rid, status):
        row = db().execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
        if row is None:
            abort(404)
        now = iso(now_fn())
        first = row["first_response_at"] or (now if status in ("in_progress", "resolved") else None)
        resolved = now if status == "resolved" else None
        db().execute("UPDATE requests SET status=?, first_response_at=?, resolved_at=? WHERE id=?",
                     (status, first, resolved, rid))
        db().commit()

    @app.post("/requests/<int:rid>/status")
    def request_status_form(rid):
        status = request.form.get("status")
        if status not in STATUSES:
            abort(400)
        set_status(rid, status)
        return redirect(url_for("request_detail", rid=rid))

    # ---- JSON API ------------------------------------------------------------------------------
    @app.post("/api/requests")
    def api_create():
        require_token()
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify(error="body must be a JSON object"), 400
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            return jsonify(error="'text' is required and must be a non-empty string"), 400
        if len(text) > MAX_TEXT:
            return jsonify(error=f"'text' must be at most {MAX_TEXT} characters"), 400
        author = body.get("author", "unknown")
        if not isinstance(author, str) or len(author) > 100:
            return jsonify(error="'author' must be a string of at most 100 characters"), 400
        t = triage(text, index)
        rid = insert_request(db(), text=text.strip(), created_at=now_fn(), author=author, triage=t)
        return jsonify(id=rid, triage=t.as_dict()), 201

    @app.get("/api/requests/<int:rid>")
    def api_get(rid):
        row = db().execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
        if row is None:
            return jsonify(error="not found"), 404
        d = dict(row)
        d["suggested_runbooks"] = json.loads(d["suggested_runbooks"])
        return jsonify(d)

    @app.patch("/api/requests/<int:rid>")
    def api_patch(rid):
        require_token()
        body = request.get_json(silent=True) or {}
        if body.get("status") not in STATUSES:
            return jsonify(error=f"'status' must be one of {STATUSES}"), 400
        set_status(rid, body["status"])
        return api_get(rid)

    @app.get("/api/metrics")
    def api_metrics():
        days = request.args.get("days", 30, type=int)
        if not 1 <= days <= 365:
            return jsonify(error="days must be between 1 and 365"), 400
        return jsonify(metrics.summary(db(), now_fn(), days))

    @app.post("/api/triage")
    def api_triage():
        body = request.get_json(silent=True) or {}
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            return jsonify(error="'text' is required"), 400
        return jsonify(triage(text, index).as_dict())

    @app.get("/metrics")
    def prometheus():
        """Prometheus text exposition so the same signals can feed Grafana or alerting."""
        m = metrics.summary(db(), now_fn(), 30)
        level = {"green": 0, "amber": 1, "red": 2}
        lines = ["# TYPE tideline_requests_open gauge", "# TYPE tideline_service_health gauge",
                 "# TYPE tideline_first_response_minutes_p50 gauge", "# TYPE tideline_requests_total gauge"]
        for s, h in m["health"].items():
            lines.append(f'tideline_requests_open{{service="{s}"}} {h["open_requests"]}')
            lines.append(f'tideline_service_health{{service="{s}"}} {level[h["status"]]}')
        if m["first_response_p50_min"] is not None:
            lines.append(f'tideline_first_response_minutes_p50 {m["first_response_p50_min"]:.2f}')
        lines.append(f'tideline_requests_total {m["total"]}')
        return "\n".join(lines) + "\n", 200, {"Content-Type": "text/plain; version=0.0.4"}

    # ---- Slack ---------------------------------------------------------------------------------
    def verified_body():
        ok = verify_signature(cfg.slack_signing_secret, request.headers.get("X-Slack-Request-Timestamp", ""),
                              request.get_data(), request.headers.get("X-Slack-Signature", ""))
        if not ok:
            abort(401)

    @app.post("/slack/commands")
    def slack_commands():
        verified_body()
        return jsonify(handle_command(request.form.get("text", ""), ctx(), request.form.get("response_url")))

    @app.post("/slack/events")
    def slack_events():
        verified_body()
        result = handle_event(request.get_json(silent=True) or {}, ctx(), poster)
        if "challenge" in result:
            return jsonify(challenge=result["challenge"])
        logging.getLogger(__name__).info("slack event: %s", result.get("action"))
        return "", 200

    @app.post("/api/ask")
    def api_ask():
        body = request.get_json(silent=True) or {}
        q = body.get("question")
        if not isinstance(q, str) or not q.strip():
            return jsonify(error="'question' is required"), 400
        res = answer_question(q, ctx())
        return jsonify(answer=res.answer, mode=res.mode, tool_calls=res.tool_calls)

    return app
