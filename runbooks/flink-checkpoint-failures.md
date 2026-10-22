---
title: Flink checkpoints expiring or failing
service: flink
category: failure
---
1. Open the checkpoint tab in the Flink UI and find the operator with the longest alignment or sync time.
2. Backpressure delays barriers. Fix backpressure first (see the backpressure runbook).
3. With RocksDB, enable incremental checkpoints and check state size growth.
4. Raise execution.checkpointing.timeout only after the cause is known.
5. If a taskmanager keeps restarting, check its logs for RocksDB or disk errors and restore from the last savepoint.
