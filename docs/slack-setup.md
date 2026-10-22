# Slack setup

Tideline talks to Slack over plain HTTPS. It needs a public URL (use a tunnel such as ngrok or cloudflared while developing).

1. Create a Slack app (api.slack.com/apps, "From scratch").
2. **Basic Information**: copy the *Signing Secret* into `SLACK_SIGNING_SECRET`.
3. **OAuth & Permissions**: add bot scopes `chat:write`, `channels:history` (and `groups:history` for private channels), `commands`. Install the app and copy the *Bot User OAuth Token* into `SLACK_BOT_TOKEN`.
4. **Event Subscriptions**: enable, set the Request URL to `https://<your-host>/slack/events` (Slack sends a challenge; Tideline answers it once the signing secret is set), and subscribe to the bot event `message.channels` (and `message.groups`).
5. **Slash Commands**: create `/tideline` with Request URL `https://<your-host>/slack/commands`.
6. Invite the bot to your support channel and put the channel id in `SLACK_SUPPORT_CHANNELS`.

## Behaviour

- Top-level messages in watched channels are stored, triaged and, if confidence is at least `TIDELINE_REPLY_THRESHOLD`, answered in a thread with runbook suggestions.
- Thread replies, bot messages and edited messages are ignored. Slack retries events when it does not get a response in 3 seconds; duplicates are dropped using the (channel, message timestamp) unique key.
- `/tideline status [service]` and `/tideline ask <question>`. When `ANTHROPIC_API_KEY` is set, `ask` returns "Looking into it..." immediately and posts the answer to Slack's `response_url` from a background thread, because the model call can exceed Slack's 3 second limit.

## Verified here and not verified here

Signature checking, event handling, de-duplication and the command handlers are covered by automated tests that send correctly signed requests to the Flask app. Calls to `chat.postMessage` and to `response_url` have not been exercised against a real Slack workspace.
