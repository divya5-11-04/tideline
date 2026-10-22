---
title: Druid ingestion tasks failing
service: druid
category: failure
---
1. Check the supervisor status and the latest failed task log in the overlord UI.
2. Parse exceptions: compare the ingestion spec timestamp format and column types with the data.
3. Failures at segment publish usually mean metadata store or deep storage trouble; report as an incident.
4. Pending tasks with no worker slots are a capacity problem on the middlemanagers.
