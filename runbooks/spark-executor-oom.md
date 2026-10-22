---
title: Spark executors killed for memory
service: spark
category: capacity
---
1. Check the executor exit reason in the Spark UI. Exit code 137 or OOMKilled means the container exceeded its memory limit, not the JVM heap.
2. Raise spark.executor.memoryOverhead before raising spark.executor.memory, especially for PySpark and large shuffles.
3. Lower partition size: increase spark.sql.shuffle.partitions so each task handles less data.
4. Look for a skewed key in the largest stage; one huge partition can kill one executor repeatedly.
5. If the job needs more memory than the team queue allows, file a quota request with job id and peak memory.
