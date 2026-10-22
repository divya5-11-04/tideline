---
title: Spark stage slow because of skew or idle executors
service: spark
category: performance
---
1. In the Spark UI, open the slow stage and compare the max task duration with the median. A large gap means data skew.
2. Enable adaptive execution: spark.sql.adaptive.enabled and spark.sql.adaptive.skewJoin.enabled.
3. For a hot key, salt the key or broadcast the smaller side of the join.
4. If most executors are idle, the stage has too few partitions. Repartition before the expensive step.
5. Check for small files on read; compact them upstream.
