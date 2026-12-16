# Tideline

Support triage, runbook suggestions and a health dashboard for an internal data platform team. It reads support requests from Slack (or an HTTP API), tags each one with a service, category and severity, suggests runbooks, and shows how the support experience is going: response times, backlog, incidents and per-service health.

![Demo: dashboard, a new request triaged with runbook suggestions, request list (synthetic data)](docs/media/demo.gif)

*Recorded from the app running locally with `python -m tideline seed` data.*

## The problem

Platform teams answer the same questions in chat all day: "my Spark job was killed", "why is this Trino query slow", "I get 403 on this schema". Requests arrive without a service name, wait for a human to notice them, and nobody can easily answer "are we responding fast enough, and where is it getting worse?" Tideline keeps one record per request, points people to the right runbook right away, and turns the timestamps into metrics.

## What is implemented

- **Triage** (`tideline/triage.py`): keyword lexicon plus BM25 search over the runbooks gives service, category (failure, performance, access, capacity, data quality, how-to), severity (sev1-sev3), a confidence score and the top three runbooks.
- **Slack integration** (`tideline/slack.py`): request signature verification, message events (stored, triaged, answered in a thread), duplicate delivery protection, `/tideline status [service]` and `/tideline ask <question>`.
- **Agent** (`tideline/agent.py`): tool-calling loop over four tools (runbook search, service health, recent incidents, similar past requests). Uses the Anthropic Messages API when `ANTHROPIC_API_KEY` is set and falls back to a deterministic local answer otherwise or on any error.
- **Dashboard** (`/`): median and p90 first response, median resolution time, share of requests answered within the severity SLA, daily volume, breakdown by service and category, incidents, and green/amber/red health per service. Requests list with search, filters, pagination, and status updates.
- **API**: `POST/GET/PATCH /api/requests`, `GET /api/metrics`, `POST /api/triage`, `POST /api/ask`, `GET /healthz`, and `GET /metrics` in Prometheus text format.
- **Synthetic data generator** for demos and tests (`python -m tideline seed`). The data is synthetic and labelled `source = synthetic`.

## Quick start

Requires Python 3.11 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # optional; defaults work without it
python -m tideline seed --count 600 --days 60
python -m tideline serve        # http://127.0.0.1:5000
```

The app reads environment variables directly (`.env` is not loaded automatically). Export them or use your process manager, for example `export $(grep -v '^#' .env | xargs)`.

Create a request:

```bash
curl -s -X POST localhost:5000/api/requests -H 'content-type: application/json' \
  -d '{"text": "Flink consumer lag keeps growing and the sink shows backpressure", "author": "dee"}'
```

Ask the agent (local mode unless `ANTHROPIC_API_KEY` is set):

```bash
curl -s -X POST localhost:5000/api/ask -H 'content-type: application/json' \
  -d '{"question": "trino query exceeded per node memory limit"}'
```

## Tests and evaluation

```bash
python -m unittest discover -s tests -t . -v     # 42 tests
python -m tideline evaluate                      # triage accuracy table
```

Results and their limits are in [docs/evaluation.md](docs/evaluation.md). In short: on 24 hand-written messages, service accuracy is 100% and category accuracy 95.8%, but on 24 harder messages that rarely name the service it drops to 75% and 50%; on synthetic data the numbers are similar but not independent evidence, because the generator and the rules share an author.

## Docker

```bash
docker build -t tideline .
docker run -p 8000:8000 -v tideline-data:/data --env-file .env tideline
```

## Architecture

Component diagram and request flow: [docs/architecture.md](docs/architecture.md).

## Project layout

```
tideline/        application package (app, triage, search, agent, slack, metrics, charts, datagen, cli)
runbooks/        markdown runbooks with front matter (title, service, category)
tests/           unit and HTTP tests, plus tests/data/heldout.csv
docs/            architecture, Slack setup, evaluation
```

Add a runbook by dropping a `.md` file into `runbooks/` with `title`, `service` and `category` in the front matter. Use `service: general` for runbooks that apply to every service.

## Limitations

- Triage is rules and keyword search. It will miss unusual wording and has not been tested on real tickets.
- Dashboard pages have no login; run behind your own network controls or an SSO proxy.
- SQLite is fine for one instance; use PostgreSQL for several.
- The LLM path and the Slack calls to `chat.postMessage` and `response_url` are implemented but have not been exercised against the live services in this repository's tests. See [docs/slack-setup.md](docs/slack-setup.md).
- Health thresholds are defaults, not tuned to any team.
- Response and resolution times for real requests come from status changes in the UI or API (first move to "in progress" counts as the first response). In Slack, a human reply in the thread is not yet detected automatically.

## Ideas for next steps

- Detect the first human reply in a Slack thread to set `first_response_at` automatically.
- Ingest real alerts and incidents from an on-call or monitoring system instead of manual rows.
- Export a Grafana dashboard JSON built on `/metrics`.
- Expose the agent tools through an MCP server.
