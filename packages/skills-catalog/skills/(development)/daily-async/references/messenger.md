# Messenger collection

Goal: my messages in the window, mentions of me, and whether I replied after each mention.

## Slack (slack plugin; load with ToolSearch)

- The user id is in the `slack_search_public_and_private` tool description ("Current logged in user's user_id is …"). Call `slack_read_user_profile` only if it is not there.
- My messages: `filters: from:<@ID> after:<day before YESTERDAY>`, `response_format: concise`, `sort: timestamp`. Page with `cursor` until you leave the window.
- Mentions: `keywords: ["<@ID>"]`, same date filter, `response_format: detailed`. Concise omits `channel_id` and `ts`, and without them you cannot read the thread. Ignore results I wrote. For each remaining mention, read the thread with `slack_read_thread` and set `answered` if I replied after it.
- Review reminders from GitHub look like "Pending review … Waiting on <@ID>". Drop them (see NEVER in SKILL.md).

## Teams, Discord or other

Load the MCP by name with ToolSearch. Apply the same four steps: find my user id, search my messages in the window, search mentions with enough fields to open the thread, check whether I replied after each mention. If the MCP cannot read threads, set `answered` to `false` and say so in one line.

## Output

Write messenger items to the `slack` array of `daily.json`, whatever the messenger: `kind` is `mention` (with `answered`) or `message`. An unanswered mention also gets a `proposal` (e.g. "reply in the thread") and stays out of `forgotten`.
