"""Customer-experience metrics computed from the requests and incidents tables."""
import statistics
from datetime import timedelta

from .db import SERVICES, iso, parse

SLA_MINUTES = {"sev1": 15, "sev2": 60, "sev3": 240}


def percentile(values, p):
    """Linear-interpolated percentile, p in [0, 100]. Returns None for empty input."""
    if not values:
        return None
    v = sorted(values)
    k = (len(v) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def _minutes(a, b):
    return (parse(b) - parse(a)).total_seconds() / 60


def service_health(conn, now):
    """green / amber / red per service.

    red: an unresolved sev1 or sev2 incident. amber: an unresolved sev3 incident, or 5+ open
    requests that have waited longer than the sev3 first-response SLA with no response.
    """
    out = {}
    for svc in SERVICES:
        inc = conn.execute("SELECT severity, title FROM incidents WHERE service=? AND resolved_at IS NULL", (svc,)).fetchall()
        cutoff = iso(now - timedelta(minutes=SLA_MINUTES["sev3"]))
        waiting = conn.execute("SELECT COUNT(*) FROM requests WHERE service=? AND status='open' "
                               "AND first_response_at IS NULL AND created_at < ?", (svc, cutoff)).fetchone()[0]
        open_n = conn.execute("SELECT COUNT(*) FROM requests WHERE service=? AND status!='resolved'", (svc,)).fetchone()[0]
        if any(i["severity"] in ("sev1", "sev2") for i in inc):
            status = "red"
        elif inc or waiting >= 5:
            status = "amber"
        else:
            status = "green"
        out[svc] = {"status": status, "open_requests": open_n, "active_incidents": len(inc), "waiting_over_sla": waiting}
    return out


def summary(conn, now, days=30):
    since = now - timedelta(days=days)
    rows = conn.execute("SELECT * FROM requests WHERE created_at >= ? AND created_at <= ?", (iso(since), iso(now))).fetchall()
    first = [_minutes(r["created_at"], r["first_response_at"]) for r in rows if r["first_response_at"]]
    resolve = [_minutes(r["created_at"], r["resolved_at"]) / 60 for r in rows if r["resolved_at"]]
    within = [r for r in rows if r["first_response_at"] and
              _minutes(r["created_at"], r["first_response_at"]) <= SLA_MINUTES[r["severity"]]]
    responded = len(first)
    by_service = {s: 0 for s in SERVICES}
    by_category, daily = {}, {}
    for i in range(days + 1):
        daily[(since + timedelta(days=i)).strftime("%Y-%m-%d")] = 0
    for r in rows:
        by_service[r["service"]] = by_service.get(r["service"], 0) + 1
        by_category[r["category"]] = by_category.get(r["category"], 0) + 1
        d = r["created_at"][:10]
        if d in daily:
            daily[d] += 1
    incs = conn.execute("SELECT * FROM incidents WHERE started_at >= ? AND started_at <= ?", (iso(since), iso(now))).fetchall()
    mttr = [_minutes(i["started_at"], i["resolved_at"]) / 60 for i in incs if i["resolved_at"]]
    return {
        "days": days,
        "total": len(rows),
        "open": sum(r["status"] != "resolved" for r in rows),
        "resolved": sum(r["status"] == "resolved" for r in rows),
        "first_response_p50_min": percentile(first, 50),
        "first_response_p90_min": percentile(first, 90),
        "resolution_p50_hours": percentile(resolve, 50),
        "sla_met_pct": (100 * len(within) / responded) if responded else None,
        "unanswered": sum(r["first_response_at"] is None for r in rows),
        "by_service": by_service,
        "by_category": dict(sorted(by_category.items(), key=lambda p: -p[1])),
        "daily": daily,
        "incident_count": len(incs),
        "incident_mttr_hours": statistics.mean(mttr) if mttr else None,
        "health": service_health(conn, now),
    }
