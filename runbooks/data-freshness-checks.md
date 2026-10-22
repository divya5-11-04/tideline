---
title: Checking data freshness and row counts
service: general
category: data_quality
---
1. Compare the latest partition or snapshot time with the expected schedule.
2. Compare row counts with the same period a week earlier; day over day is noisy.
3. Check the upstream job for a silent success with zero rows.
4. Duplicates after a retry mean the write was not idempotent; use merge or overwrite by partition.
5. Report the table name, expected time and observed time.
