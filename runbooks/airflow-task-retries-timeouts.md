---
title: Airflow sensors timing out and slow task starts
service: airflow
category: performance
---
1. Sensors in poke mode hold a worker slot. Use mode=reschedule for long waits.
2. Check the sensor timeout against the real upstream delay.
3. Slow starts after queued: look at pool slots, max_active_tasks and scheduler parse time.
4. Set retries with exponential backoff instead of a fixed short delay.
