# Architecture

```mermaid
flowchart LR
    Slack[Slack channel] -- Events API --> Events[/slack/events/]
    User[Slack user] -- /tideline --> Cmd[/slack/commands/]
    Client[HTTP client] --> API[/api/requests/]
    Events --> Triage
    API --> Triage
    Triage[Triage: lexicon + BM25 runbook search] --> DB[(SQLite)]
    Cmd --> Agent
    Agent[Agent: tool calling] --> Tools[search_runbooks / get_service_health / list_recent_incidents / find_similar_requests]
    Tools --> DB
    Tools --> RB[(runbooks/*.md)]
    DB --> Metrics[metrics.py]
    Metrics --> Dash[Dashboard + /metrics]
    Triage --> RB
```

## Decisions and trade-offs

- **SQLite, Flask, no ORM.** One process, one file, easy to run and test. Concurrent writers are limited; for several app instances move to PostgreSQL and replace `INSERT OR IGNORE` with `ON CONFLICT DO NOTHING`.
- **Triage is rules plus BM25, not a model.** It is explainable, instant and testable, and it works without an API key. Its limits are listed in `evaluation.md`. The LLM agent is for answering questions, not for routing every message.
- **Agent has two modes behind one interface.** The LLM loop and the local answer use the same four tools. The LLM path falls back to the local answer on any error so a Slack command never fails because of an upstream outage.
- **Dashboard charts are server-side SVG.** No JavaScript, no CDN, easy to test. The `/metrics` endpoint exposes the main signals in Prometheus text format for Grafana or alerting, and the same numbers are available as JSON at `/api/metrics`.
- **Health is a simple rule** (see `metrics.service_health`). It is a starting point that a team should tune against how its own incidents are declared.
- **Slack signature verification** uses HMAC-SHA256 over `v0:<timestamp>:<body>` with a 5 minute window and constant-time comparison.
- **No authentication on dashboard pages.** Put it behind your network or SSO proxy. Write endpoints can require a bearer token.
