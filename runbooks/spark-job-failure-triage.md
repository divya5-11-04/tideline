---
title: Spark job failed or driver crashed
service: spark
category: failure
---
1. Read the first error in the driver log, not the last. FetchFailedException usually means an executor was lost earlier.
2. Exit code 137 from the driver means it ran out of memory, often from collect() or a large broadcast.
3. Check whether the broadcast threshold (spark.sql.autoBroadcastJoinThreshold) is too high for the table size.
4. Retry once with the same inputs. If it fails the same way, attach the application id and driver log to the request.
