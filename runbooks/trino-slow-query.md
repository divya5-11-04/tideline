---
title: Trino query slow or timing out
service: trino
category: performance
---
1. Run EXPLAIN ANALYZE and find the stage with the most wall time.
2. Check that partition filters are pushed down to the connector.
3. A bad join order is common on tables without statistics. Run ANALYZE on the tables.
4. Many small files in the table make split scheduling slow; compact them.
5. If even trivial queries hang, check coordinator health and report it as an incident.
