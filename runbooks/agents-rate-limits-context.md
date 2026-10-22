---
title: Agent rate limits and context window
service: agents
category: capacity
---
1. 429 responses: back off with jitter and respect the retry-after header.
2. Request a higher tokens-per-minute quota with expected peak traffic.
3. Context window exceeded: summarize or truncate long tool outputs before passing them back to the model.
4. Cache stable prompt prefixes when the platform supports it.
