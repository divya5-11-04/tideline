---
title: Druid datasource stale or wrong
service: druid
category: data_quality
---
1. Compare the newest segment interval with the expected time. A gap means ingestion lag or a stuck supervisor.
2. Check late data handling; events older than the lateMessageRejectionPeriod are dropped.
3. Wrong counts after rollup usually come from the rollup granularity or dimension choices in the spec.
4. Confirm historicals have loaded the newest segments in the coordinator UI.
5. Compaction can change segment layout but not data; re-ingest if source data was corrected.
