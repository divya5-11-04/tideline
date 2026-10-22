---
title: Airflow DAG not scheduling or tasks stuck queued
service: airflow
category: failure
---
1. Run airflow dags list-import-errors. A DAG with a parse error silently stops scheduling.
2. Check the scheduler heartbeat on the health page.
3. Tasks stuck in queued usually mean the pool, concurrency or worker slots are exhausted.
4. Check start_date, catchup and the cron expression. A start_date in the future or a changed schedule can look like a missing run.
5. A failed task shows its traceback in the task log; attach the dag id, run id and try number.
