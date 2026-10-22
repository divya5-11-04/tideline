---
title: Agent tool call and MCP errors
service: agents
category: failure
---
1. Check the tool call arguments against the tool schema. Most failures are missing required fields or wrong types.
2. For MCP servers, check the server logs and that the tool list is not empty after connect.
3. Return clear error text from the tool so the agent can retry with corrected input.
4. Retrying the same call more than twice rarely helps; escalate with the run id.
