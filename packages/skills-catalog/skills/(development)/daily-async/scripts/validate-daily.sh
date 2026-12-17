#!/usr/bin/env bash
# Usage: validate-daily.sh daily.json
# Prints "ok" (exit 0) or one "path: problem" line per error (exit 1). Bad JSON or missing jq: exit 2.
set -uo pipefail
f="${1:?usage: validate-daily.sh daily.json}"
command -v jq >/dev/null || { echo "jq not found: https://jqlang.org/download/" >&2; exit 2; }
jq -r -f "$(dirname "$0")/validate-daily.jq" "$f"; code=$?
# jq parse-error codes differ by version (2 or 5): fold every non-validation failure into 2.
(( code <= 1 )) && exit "$code" || exit 2
