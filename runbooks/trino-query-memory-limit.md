---
title: Trino query exceeded memory limit
service: trino
category: capacity
---
1. The error names the limit: per node, total or local memory. Per node limits are query.max-memory-per-node.
2. Reduce the join size: filter early, select only needed columns, put the smaller table on the right side.
3. Check EXPLAIN for a repartitioned join where a broadcast would fit, or the reverse.
4. For queued queries, check the resource group; the team may be at its concurrency limit.
5. Spilling can help for aggregations but is slower. Ask the platform team to enable it for your group.
