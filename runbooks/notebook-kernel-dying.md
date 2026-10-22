---
title: Notebook kernel dying or server not starting
service: notebooks
category: failure
---
1. A kernel that dies on a big load almost always hit the memory limit of the notebook container. Check the size of the data in memory.
2. Read in chunks or push the work to a cluster job.
3. If the server will not spawn, check the quota for your team and retry later.
4. Idle culling shuts down servers after the idle timeout; save work to persistent storage.
