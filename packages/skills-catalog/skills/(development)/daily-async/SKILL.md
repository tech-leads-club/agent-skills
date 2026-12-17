---
name: daily-async
description: Builds an async standup or status update (Yesterday/Today) from Claude Code and omp agent sessions, GitHub PRs, issue tracker cards (Jira, GitHub Issues, Linear) and messenger messages (Slack, Teams, Discord); triages what was and was not done, finds forgotten follow-ups and proposes an action for each. Writes daily.json and a local HTML page with status and links. Use when the user asks for a "daily", "daily async", "standup", "scrum update", "status update", "sync update", "check-in", "what did I do yesterday", "what did I forget", "o que eu fiz ontem", "resumo de ontem e hoje" or "o que eu esqueci". Do NOT use for team-wide or sprint reports about other people, release notes, or summarizing a single Slack channel.
license: CC-BY-4.0
metadata:
  author: github.com/manoel-freitas
  version: 1.0.0
---

# Daily async

Output: `~/daily/<TODAY>/daily.json` + `index.html` served on localhost, and the standup text in the terminal. Write in the user's language, first person: the text is pasted as-is. Needs bash, `jq` and `python3`; on Windows run it from Git Bash or WSL (`scripts/validate-daily.bat` covers only the validator).

## NEVER

- **NEVER run a proposal before the user picks it.** Proposals close PRs and move cards that other teams watch; a wrong guess is public and hard to undo.
- **NEVER write `daily.json` with a heredoc or a throwaway script.** Quotes and `\n` inside `markdown` break the JSON, and the failure shows up as a bare `exit 1`. Use the file-write tool.
- **NEVER pass a guessed Jira transition name.** Names vary per workflow and language, and the API rejects them; only `transitionId` is stable.
- **NEVER list review requests to me** (GitHub reminders, `review-requested:@me`, "can you review" mentions). They flood the follow-ups with other people's work.
- **NEVER invent an outcome.** Without evidence the status is `not_done`, or the item is dropped.
- **NEVER quote a DM verbatim** in the standup; summarize it. The standup is pasted in public channels.
- **NEVER read a person's name in notes as a fact about them** (role, team, who did what). Notes mix nicknames and namesakes, and the error lands in a public text; check GitHub/messenger or ask.

## Configuration

Config lives in `~/.agents/daily/config.json`:

```json
{
  "issue_tracker": "jira",
  "jira_site": "yourco.atlassian.net",
  "jira_done_transition": "Resolved",
  "messenger": "slack",
  "window": "last_business_day",
  "timezone": "America/Sao_Paulo",
  "ignore_topics": ["games", "side projects"],
  "noise_prompts": ["Reply only OK", "Responda apenas OK"]
}
```

**First run.** If the file is missing, or lacks `issue_tracker`, `messenger` or `window`, ask before collecting. Use a single AskUserQuestion call with only the missing questions:
- **Issue tracker:** `jira`, `github` (GitHub Issues), `linear` or `none`.
- **Messenger:** `slack`, `teams`, `discord` or `none`.
- **Window:** `last_business_day` (Monday looks at Friday), `last_24h` or `since_last_daily` (since the newest folder in `~/daily/`).

An "Other" answer is valid as given: store the text in lowercase. If the tracker is `jira` and `jira_site` is missing, call `getAccessibleAtlassianResources`. With one site, use it; with several, ask which one. Create `~/.agents/daily/` and write the config with the answers, keeping any fields already there. Do not ask again on later runs. To change a value, the user asks ("change the daily messenger") or edits the file.

Other fields:
- No `timezone`: use the machine's local timezone.
- A source with no tool available (no `gh`, no tracker or messenger MCP): skip it, say so in one line, and leave it out of `sources`. No `gh` removes both GitHub PRs and the `github` tracker.

## Window

- `TODAY` = local date in `timezone`.
- `START` = start of the window, per `window`:
  - `last_business_day`: 00:00 of the last business day before `TODAY`. Monday, Saturday and Sunday → Friday.
  - `last_24h`: now minus 24 h.
  - `since_last_daily`: 00:00 of the newest folder date in `~/daily/` before `TODAY`. No earlier folder → `last_business_day`.
- `YESTERDAY` = the local date of `START`. Activity queries take `YESTERDAY`, which is a date; drop their results whose timestamp is before `START` (for `last_24h` this cut matters). Open/stale queries (open PRs, stale cards and issues) skip the cut: old items are exactly what Forgotten needs.
- A window longer than one business day (`since_last_daily` after a break): keep the project grouping from Triage, not one block per day, and one bullet per project.
- Source timestamps are UTC. Convert `START` to UTC before comparing.

## 1. Collect (run in parallel)

**Agent sessions.** `scripts/sessions.sh <YESTERDAY>` prints one JSON line per Claude Code and omp session: `tool, cwd, title, start, end, start_local, headless, prompts[], last, last_truncated, file`. Use `start_local` to split yesterday from today.
- `prompts` = what the user asked. `last` = the agent's final reply, the best hint of the outcome. If `last_truncated` is true and the outcome is unclear, read the tail of `file`.
- `headless: true` = delegated work (`claude -p`, SDK, orchestrators, parallel slices). Do not list them one by one: group by prompt theme and use each `last` to count opened PRs and find blockers.
- Drop noise: test prompts ("Reply only OK", "Without using tools", "Use the Agent tool exactly once") and anything in `noise_prompts`.
- Drop sessions about `ignore_topics` and personal sessions unrelated to work.
- For each repo in `cwd`, also read `.remember/now.md` and `.remember/today-<YESTERDAY>*.md` if they exist (`remember` plugin). These notes carry each session's "pend:" items.

**GitHub.**
```bash
gh search prs --author @me --updated ">=<YESTERDAY>" --json repository,number,title,state,url,createdAt,closedAt --limit 100
gh search prs --author @me --state open --json repository,number,title,url,createdAt,updatedAt --limit 100
```
Keep only PRs created, merged or closed after `START` from the first query. For every PR from the open query, run `gh pr view <url> --json reviewDecision,statusCheckRollup,mergeable` (`gh search` cannot return these fields; the URL avoids splitting repo and number).

**Issue tracker** (per `issue_tracker`; `none` skips):
- `jira`: cloudId = `jira_site`, tool `searchJiraIssuesUsingJql`, fields `summary,status,updated`.
  - `(assignee = currentUser() OR reporter = currentUser()) AND updated >= "<YESTERDAY>"`
  - `assignee = currentUser() AND statusCategory != Done AND updated < -5d`, to find stale cards.
  - Extract `[A-Z][A-Z0-9]+-\d+` keys from PR titles and sessions, and match them to cards.
- `github`, with `STALE` = `TODAY` minus 5 days as `YYYY-MM-DD`:
  - `gh search issues --involves @me --updated ">=<YESTERDAY>" --json repository,number,title,state,url,updatedAt --limit 100`
  - `gh search issues --assignee @me --state open --updated "<<STALE>" --json repository,number,title,state,url,updatedAt --limit 100` (e.g. `--updated "<2026-11-13"`)
  - Match `#n` and `Closes #n` in PRs to the issues.
- `linear` or other: load the tracker's MCP with ToolSearch (search by name). Run the same two queries: updated in the window, and mine open with no update for over 5 days.

**Messenger** (per `messenger`; `none` skips). **MANDATORY: read `references/messenger.md`** for the exact search parameters. Do NOT load it when `messenger` is `none`. Use messages to find work that never became a PR: decisions, help given, alignments.

## 2. Triage

For every item, ask one question: is there evidence of delivery (merged, resolved, a `last` that shows the result), or only intent (a prompt, a plan, a "will do")? Intent alone is never `done`.

Give each item a status:
- `done`: PR merged, card resolved, or `last` confirms delivery with evidence.
- `wip`: started, with a worktree, branch or open PR, not delivered.
- `blocked`: waits on something external (human review, approval, another person, permission). Say what is missing.
- `not_done`: asked in a session with no sign of execution.

Group by project/repo; small PRs on the same change share one line.

"Yesterday" = items with activity between `START` and `TODAY` 00:00. "Today" = sessions started today, every `wip` and `blocked` item, and the follow-ups the user picks to run.

A card with a merged PR but an open tracker status becomes a follow-up with the proposal "move to done".

## 3. Forgotten

A forgotten follow-up is any of these with no activity in the window. `age_days` = whole days from the timestamp its rule uses (PR `createdAt`, card or issue `updated`, mention time, note date) to now. `source` = the collector it came from: `github`, the tracker name, the messenger name, or `notes` for `.remember`.
- "pend:", "pending", "todo", "missing" in `.remember` notes or a session's `last`, with no sign it was done later.
- A PR of mine open for over 2 days, or with red CI, `REVIEW_REQUIRED` or `CHANGES_REQUESTED`.
- A card of mine outside Done with no update for over 5 days, or with a status out of sync with its PR.
- A messenger mention I never answered. It goes only in the `slack` array (`answered: false`, with a `proposal`), never also in `forgotten`, and does not count in `stats.forgotten`.

For each, write `proposal`: a concrete, runnable action, preferably a command. Examples: `gh pr checks <url>`, "move PROJ-543 to done", "reply to Jane in the thread", "ask for review in #team".

## 4. Generate and serve

**MANDATORY: read `assets/daily.example.json`** before writing. Write `~/daily/<TODAY>/daily.json` in that shape; `scripts/validate-daily.jq` is the contract.

- `status`: `done`, `wip`, `blocked`, `not_done`. Every `forgotten` item has a `proposal`.
- Link `kind`: `pr`, `jira`, `issue`, `slack`, `doc`, `commit`. URLs always absolute. Every card and PR mentioned has a link.
- `markdown` follows the template below.

Validate before serving:
```bash
"<this skill's dir>/scripts/validate-daily.sh" ~/daily/<TODAY>/daily.json     # Windows: scripts\validate-daily.bat
```
It prints `ok` and exits 0, or prints one `path: problem` line per error and exits 1. Fix every error and run it again. Do not serve until it prints `ok`.

Then serve on a free port, starting at 8765. Before starting a server, check whether one already serves `$d`; reuse it instead of starting a second one:
```bash
d=~/daily/<TODAY>; cp "<this skill's dir>/assets/index.html" "$d/"
lsof -tiTCP:<PORT> -sTCP:LISTEN   # PID of the listener, empty if free; no lsof (Linux): ss -ltnp "sport = :<PORT>"
ps -p <PID> -o args=               # contains http.server and $d → skip to open; anything else → PORT+1 and check again
python3 -m http.server <PORT> --bind 127.0.0.1 --directory "$d"   # run_in_background
open http://127.0.0.1:<PORT>   # Linux: xdg-open
```

## Text template (`markdown` and terminal reply)

Two sections only. Short bullets, one per theme, a link on every card/PR. Blockers go under "Today" as "Pending: ...".

```
**Yesterday**
- **api:** merged 5 PRs.
  - [PROJ-537](https://example.atlassian.net/browse/PROJ-537) and [PROJ-538](...) resolved.
- **web:** ...

**Today**
- Opened PR #597 for #464.
- Pending: review of the web PRs.
```

After the text, show the local URL.

## 5. Pick and run follow-ups

Ask which follow-ups to run with AskUserQuestion, `multiSelect: true`. It takes at most 4 options per question and 4 questions per call: split the follow-ups into questions of up to 4, so one call covers 16. Over 16, list them numbered in text and ask for the numbers.

Run the picked ones one at a time, in the order shown. Stop at the first failure (non-zero exit, API error, blocked by a hook) and report the exact error; do not work around it.

To move a Jira card, get the card's available transitions, then call `transitionJiraIssue` with the `transitionId`. Pick the transition named in `jira_done_transition`. If that field is missing, use the one transition whose target status category is Done. If none or several match, ask the user which one with AskUserQuestion, listing the names, and save the answer as `jira_done_transition`.

After the last one, set each run item's `status` from its result, add the runs to the "Today" part of `markdown`, run the validator again and re-open the URL (the page fetches `daily.json` with `no-store`).

## Examples

### Example 1: Monday standup

User says: "daily"
Actions: config exists with `window: last_business_day`, so `START` = Friday 00:00. Collect sessions, PRs, Jira and Slack in parallel; triage; write and validate `daily.json`; serve on 8765; ask which follow-ups to run.
Result: "Yesterday" lists Friday's merged PRs grouped by repo, "Today" lists open PRs and today's sessions, and the page shows one forgotten PR with the proposal `gh pr checks <url>`.

### Example 2: First run, no tracker

User says: "what did I do yesterday?"
Actions: no `~/.agents/daily/config.json`, so ask the three questions in one AskUserQuestion call. The user picks `github`, `none`, `last_24h`. Save the config, skip messenger collection and say so in one line.
Result: standup built from sessions, PRs and GitHub Issues only; `sources` is `["claude", "github"]`.

### Example 3: Running a follow-up

User picks "move PROJ-543 to done" and "ask for review in #team".
Actions: fetch PROJ-543 transitions, call `transitionJiraIssue` with the `transitionId` that matches `jira_done_transition`, then post the review request. Update both items' `status`, add them under "Today", validate again, re-open the page.

## Troubleshooting

### `validate-daily.sh` prints `path: problem` lines and exits 1

Cause: `daily.json` breaks the contract in `scripts/validate-daily.jq` (missing `proposal`, relative URL, unknown `status`). Solution: fix each listed path and run the validator again.

### `validate-daily.sh` exits 2

Cause: invalid JSON (often a raw newline or quote inside `markdown`) or `jq` not installed. Solution: rewrite the file with the file-write tool, not a heredoc; install `jq` if the error says so.

### `sessions.sh` prints nothing

Cause: no sessions modified since `YESTERDAY`, or the agent stores sessions outside `~/.claude/projects` / `~/.omp/agent/sessions`. Solution: say there are no agent sessions in the window and continue with the other sources.

### Jira rejects the transition

Cause: a transition name was passed, or `jira_done_transition` no longer exists in that workflow. Solution: list the card's transitions, ask the user which one, and save the new value.
