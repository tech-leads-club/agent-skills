#!/usr/bin/env bash
# Usage: sessions.sh SINCE_DATE (YYYY-MM-DD)
# Prints one JSON object per Claude Code / omp session active since SINCE_DATE:
# {tool, cwd, title, start, end, start_local, headless, prompts[], last, last_truncated, file}
# last = final agent reply, cut at 1500 chars (last_truncated); file = session JSONL for the full text.
# headless = Claude Code run via SDK/-p (entrypoint sdk-cli): delegated work, not noise.
set -euo pipefail
since="${1:?usage: sessions.sh YYYY-MM-DD}"

# Slash commands arrive as <command-name>/<command-args> tags: keep them as "/name args".
norm='def norm: (if test("<command-name>") then ((capture("<command-name>(?<n>[^<]*)</command-name>").n) + " " + ((capture("<command-args>(?<a>[^<]*)").a) // "")) else . end) | gsub("\\s+"; " ") | ltrimstr(" ");'

claude="$norm"'
  [ .[] | select(.timestamp? and .timestamp >= $since) ] as $r
  | select($r | length > 0)
  | {
      tool: "claude",
      cwd: ($r | map(.cwd // empty) | first),
      title: ([ .[] | select(.type=="ai-title") | .aiTitle ] | last),
      start: $r[0].timestamp, end: $r[-1].timestamp,
      start_local: ($r[0].timestamp | sub("\\.[0-9]+Z$"; "Z") | fromdateiso8601 | strflocaltime("%Y-%m-%d %H:%M")),
      headless: ([ .[] | .entrypoint // empty ] | first == "sdk-cli"),
      prompts: [ $r[] | select(.type=="user" and (.isMeta|not))
                 | .message.content
                 | if type=="string" then . else (map(select(.type=="text") | .text) | join(" ")) end
                 | norm | select(length > 0 and (startswith("<") | not))
                 | .[0:300] ],
      last: ([ $r[] | select(.type=="assistant") | .message.content[]? | select(.type=="text") | .text ] | last // "" | .[0:1500]),
      last_truncated: ([ $r[] | select(.type=="assistant") | .message.content[]? | select(.type=="text") | .text ] | last // "" | length > 1500),
      file: $file
    }
  | select(.prompts | length > 0)'

omp="$norm"'
  [ .[] | select(.timestamp? and .timestamp >= $since) ] as $r
  | select($r | length > 0)
  | {
      tool: "omp",
      cwd: ([ .[] | select(.type=="session") | .cwd ] | first),
      title: ([ .[] | select(.type=="title" or .type=="title_change") | .title ] | last),
      start: $r[0].timestamp, end: $r[-1].timestamp,
      start_local: ($r[0].timestamp | sub("\\.[0-9]+Z$"; "Z") | fromdateiso8601 | strflocaltime("%Y-%m-%d %H:%M")),
      headless: false,
      prompts: [ $r[] | select(.type=="message" and .message.role=="user" and .message.attribution=="user")
                 | .message.content
                 | if type=="string" then . else (map(select(.type=="text") | .text) | join(" ")) end
                 | norm | select(length > 0) | .[0:300] ],
      last: ([ $r[] | select(.type=="message" and .message.role=="assistant") | .message.content[]? | select(.type=="text") | .text ] | last // "" | .[0:1500]),
      last_truncated: ([ $r[] | select(.type=="message" and .message.role=="assistant") | .message.content[]? | select(.type=="text") | .text ] | last // "" | length > 1500),
      file: $file
    }
  | select(.prompts | length > 0)'

find "$HOME/.claude/projects" -maxdepth 2 -name '*.jsonl' -newermt "$since" 2>/dev/null |
  while read -r f; do jq -cs --arg since "$since" --arg file "$f" "$claude" "$f" 2>/dev/null || true; done
find "$HOME/.omp/agent/sessions" -maxdepth 2 -name '*.jsonl' -newermt "$since" 2>/dev/null |
  while read -r f; do jq -cs --arg since "$since" --arg file "$f" "$omp" "$f" 2>/dev/null || true; done
