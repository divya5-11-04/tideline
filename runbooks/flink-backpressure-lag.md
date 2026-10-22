---
title: Flink consumer lag and backpressure
service: flink
category: performance
---
1. Find the first operator in the job graph that shows high backpressure; the bottleneck is the operator after it.
2. Common causes: slow sink, hot key, external lookup without async IO.
3. Watermark lag means a partition is idle or late. Set an idle timeout on the watermark strategy.
4. Increase parallelism only if the bottleneck operator is CPU bound and keys are evenly distributed.
