"""Synthetic support-request generator.

The messages are generated from hand-written phrases, so they are a regression and demo dataset,
not evidence of accuracy on real tickets. Everything is deterministic for a given seed.
"""
import random
from datetime import timedelta

from .db import SERVICES, insert_request, iso

NAMES = {"spark": "Spark", "flink": "Flink", "airflow": "Airflow", "trino": "Trino", "druid": "Druid",
         "notebooks": "the notebook service", "agents": "the agent platform"}
JOBS = ["daily_orders_etl", "clickstream_agg", "ml_features_v2", "billing_rollup", "session_enrichment"]
TABLES = ["orders_daily", "events_raw", "user_sessions", "billing_facts", "inventory_snapshot"]

PHRASES = {
 "spark": {
  "failure": ["{job} failed with a FetchFailedException and the stage retried three times",
              "the driver crashed with exit code 137 right after the broadcast join"],
  "performance": ["{job} used to take 20 minutes and now takes hours because one task in the last stage never finishes",
                  "a single stage with 2000 partitions is crawling and most executors sit idle"],
  "access": ["getting 403 forbidden when submitting with my service account",
             "permission denied reading {table} from my pyspark session"],
  "capacity": ["executors are pending for 40 minutes, we need more cores in our queue quota",
               "our namespace quota is exhausted so dynamic allocation cannot get executors"],
  "data_quality": ["row count for {table} is half of yesterday after the dataframe write, partitions are missing",
                   "duplicate rows appear in {table} after the retry of {job}"],
  "how_to": ["how do I tune executor memory and partitions for a 2TB join?",
             "is there a best practice for broadcast join thresholds?"]},
 "flink": {
  "failure": ["{job} fails every few hours because the checkpoint expired before completing",
              "the taskmanager keeps restarting with a rocksdb error and the job falls back to the last savepoint"],
  "performance": ["consumer lag keeps growing and the sink operator shows constant backpressure",
                  "watermarks are lagging by 30 minutes so windows fire late"],
  "access": ["403 when I try to trigger a savepoint from the REST endpoint",
             "permission denied on the state bucket when the jobmanager restores"],
  "capacity": ["we need more taskmanager slots, the job is pending on resources in our queue",
               "state size is near the disk limit on the taskmanagers and we need more storage"],
  "data_quality": ["duplicate events in the output topic after the job restarted, exactly once seems broken",
                   "late events are missing from the aggregated {table}"],
  "how_to": ["how do I do a stateful upgrade with a savepoint?",
             "what is the recommended way to configure the state backend?"]},
 "airflow": {
  "failure": ["the dag {job} failed on the last task and the traceback shows a connection error",
              "our dag runs are stuck in queued and the scheduler is not picking up task instances"],
  "performance": ["dag {job} is slow, tasks wait ages in queued before the scheduler starts them",
                  "sensor tasks timed out after waiting for the upstream file"],
  "access": ["unauthorized when calling the REST API with my token",
             "I cannot see my dag in the UI, I need the role to access our folder"],
  "capacity": ["all pool slots are used and our tasks are pending, can we increase the pool size?",
               "worker queue is full, we need more capacity for the backfill"],
  "data_quality": ["the xcom value passed to the next task is empty so {table} loads zero rows",
                   "the dag run succeeded but {table} is stale for today"],
  "how_to": ["how do I set up a backfill for the last 30 days of a dag?",
             "what is the best practice for trigger rules with skipped upstream tasks?"]},
 "trino": {
  "failure": ["query failed with an error: no nodes available to run the splits",
              "the catalog connector throws an exception when reading {table}"],
  "performance": ["the same sql query went from 10 seconds to 6 minutes, probably a bad join order",
                  "dashboard queries are timing out and splits queue for ages"],
  "access": ["access denied for my user on the hive catalog schema, I need a grant",
             "403 from the coordinator when running queries through the jdbc driver"],
  "capacity": ["query exceeded per node memory limit when joining two big tables",
               "queries are queueing because our resource group is full"],
  "data_quality": ["the iceberg table returns fewer rows than the source, the snapshot looks outdated",
                   "the cte output has duplicate rows compared with the base table"],
  "how_to": ["how do I read explain analyze output to find the slow stage?",
             "what is the recommended way to query iceberg time travel?"]},
 "druid": {
  "failure": ["the ingestion supervisor shows unhealthy and the tasks failed with a parse exception",
              "middlemanager tasks keep failing at segment publish"],
  "performance": ["timeseries queries on the datasource take 30 seconds, the broker is slow",
                  "historical nodes are lagging at loading segments and query latency is up"],
  "access": ["forbidden when submitting an ingestion spec, I need permission on the datasource",
             "unauthorized from the broker with my credentials"],
  "capacity": ["historical disk is almost full and segments cannot be loaded, we need more storage",
               "no free worker slots so ingestion tasks are pending"],
  "data_quality": ["rollup produced wrong counts for yesterday in the datasource",
                   "data in the datasource is stale, the newest segment is 6 hours old"],
  "how_to": ["how do I set segment granularity and compaction for a new datasource?",
             "what is the best practice for rollup with high cardinality dimensions?"]},
 "notebooks": {
  "failure": ["my kernel died when I ran the cell that loads the dataframe and now it keeps restarting",
              "the notebook server will not start, I get a spawn failed error"],
  "performance": ["notebook cells are extremely slow and the kernel hangs on simple pandas operations",
                  "jupyterhub is laggy, latency on every cell is huge"],
  "access": ["permission denied when my notebook reads from the shared bucket",
             "sso login to jupyterhub loops back to the sign in page"],
  "capacity": ["my kernel keeps getting killed, I think I need more memory for my notebook",
               "no free resources to spawn a notebook server, we need more quota"],
  "data_quality": ["the notebook shows old data for {table}, the cached environment is probably outdated",
                   "values in the notebook output do not match the dashboard, mismatch since morning"],
  "how_to": ["how do I pip install a custom package in the notebook environment?",
             "is there a way to schedule a notebook to run daily?"]},
 "agents": {
  "failure": ["the agent run failed with a tool call schema validation error",
              "our mcp server returns an exception and the agent gives up"],
  "performance": ["llm responses take over a minute and the agent times out",
                  "p99 latency of tool calling workflows doubled since yesterday"],
  "access": ["401 unauthorized from the llm gateway with my team key",
             "forbidden when the agent calls the model endpoint, we need access to the model"],
  "capacity": ["we hit the rate limit on tokens per minute and need a higher quota",
               "the context window is exceeded when the agent passes the full log"],
  "data_quality": ["agent hallucination: it cites runbooks that do not exist",
                   "the embeddings index returns outdated documents for recent questions"],
  "how_to": ["how do I write a prompt that makes the agent use a tool call correctly?",
             "what is the recommended way to evaluate agent answers?"]},
}

OPENERS = ["", "hi team, ", "hey, ", "quick one: ", "hello platform folks, ", "morning! "]
CLOSERS = ["", " any ideas?", " thanks!", " started happening since yesterday.", " can someone take a look?",
           " happy to share the job link."]
SEV2_OPENERS = ["urgent - ", "blocking our release: "]
SEV1_OPENERS = ["outage? ", "everything is down, "]
RESOLVE_MEDIAN_HOURS = {"sev1": 2.0, "sev2": 6.0, "sev3": 20.0}
FIRST_RESPONSE_MEDIAN_MIN = {"sev1": 8.0, "sev2": 35.0, "sev3": 120.0}
AUTHORS = ["asha", "ben", "chen", "dina", "emil", "farah", "gus", "hana", "ivan", "jo", "kai", "lena"]


def make_message(rng, service=None, category=None, direct=None):
    """Returns (text, service, category, severity)."""
    service = service or rng.choice(SERVICES)
    category = category or rng.choices(list(PHRASES[service]), weights=[3, 3, 1.5, 2, 2, 1.5])[0]
    direct = (rng.random() < 0.7) if direct is None else direct
    phrase = rng.choice(PHRASES[service][category]).format(job=rng.choice(JOBS), table=rng.choice(TABLES))
    if direct:
        phrase = f"{NAMES[service]}: {phrase}"
    severity, opener = "sev3", rng.choice(OPENERS)
    if category != "how_to":
        roll = rng.random()
        if roll < 0.04 and category in ("failure", "performance"):
            severity, opener = "sev1", rng.choice(SEV1_OPENERS)
        elif roll < 0.22:
            severity, opener = "sev2", rng.choice(SEV2_OPENERS)
    return opener + phrase + rng.choice(CLOSERS), service, category, severity


def _lognormal(rng, median):
    return median * rng.lognormvariate(0, 0.9)


def seed_database(conn, triage_fn, *, count=600, days=60, end, seed=7, incidents=24):
    """Fill the database with synthetic requests and incidents ending at `end` (a datetime)."""
    rng = random.Random(seed)
    start = end - timedelta(days=days)
    for _ in range(count):
        text, _svc, _cat, _sev = make_message(rng)
        t = triage_fn(text)
        day = start + timedelta(days=rng.random() * days)
        created = day.replace(hour=rng.choices(range(24), weights=[1] * 7 + [4] * 11 + [2] * 6)[0],
                              minute=rng.randrange(60), second=rng.randrange(60), microsecond=0)
        if created > end:
            created = end - timedelta(minutes=rng.randrange(1, 600))
        first = created + timedelta(minutes=_lognormal(rng, FIRST_RESPONSE_MEDIAN_MIN[t.severity]))
        resolved = first + timedelta(hours=_lognormal(rng, RESOLVE_MEDIAN_HOURS[t.severity]))
        if first > end:
            first, resolved, status = None, None, "open"
        elif resolved > end:
            resolved, status = None, "in_progress"
        else:
            status = "resolved"
        insert_request(conn, text=text, created_at=created, source="synthetic", author=rng.choice(AUTHORS),
                       triage=t, status=status, first_response_at=first, resolved_at=resolved)
    titles = ["elevated error rate", "degraded query latency", "scheduler unavailable", "ingestion delayed",
              "storage nearly full", "authentication failures"]
    for i in range(incidents):
        svc = rng.choice(SERVICES)
        sev = rng.choices(["sev1", "sev2", "sev3"], weights=[1, 3, 6])[0]
        started = start + timedelta(days=rng.random() * days)
        dur = timedelta(hours=_lognormal(rng, {"sev1": 1.5, "sev2": 3.0, "sev3": 5.0}[sev]))
        resolved = started + dur
        conn.execute("INSERT INTO incidents (service, severity, title, started_at, resolved_at) VALUES (?,?,?,?,?)",
                     (svc, sev, f"{svc}: {rng.choice(titles)}", iso(started),
                      iso(resolved) if resolved <= end else None))
    conn.commit()
