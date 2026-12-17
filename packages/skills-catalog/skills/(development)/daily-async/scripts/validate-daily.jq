# Contract for daily.json. Usage: jq -r -f validate-daily.jq daily.json
# Prints "ok" (exit 0) or one "path: problem" line per error on stderr (exit 1).
# Extra fields are allowed; listed fields must match.

def e($p; $m): "\($p): \($m)";
def nestr($p): if type == "string" and length > 0 then empty else e($p; "expected non-empty string") end;
def oneof($p; $set): if IN($set[]) then empty else e($p; "expected one of: \($set | join(", "))") end;
def url($p): if type == "string" and test("^https?://") then empty else e($p; "expected absolute http(s) URL") end;
def arr($p): if type == "array" then empty else e($p; "expected array") end;
# Emits [path, value] per element: `items($p) as [$q, $v] | $v | check($q)`.
def items($p): if type == "array" then to_entries[] | ["\($p)[\(.key)]", .value] else empty end;
def obj($p; f): if type != "object" then e($p; "expected object") else f end;

def link($p): obj($p;
  (.label | nestr("\($p).label")),
  (.url | url("\($p).url")),
  (.kind | oneof("\($p).kind"; ["pr", "jira", "issue", "slack", "doc", "commit"])));

def item($p): obj($p;
  (.text | nestr("\($p).text")),
  (.status | oneof("\($p).status"; ["done", "wip", "blocked", "not_done"])),
  (if .proposal == null then empty else .proposal | nestr("\($p).proposal") end),
  (if .links == null then empty else .links | arr("\($p).links"), (items("\($p).links") as [$q, $v] | $v | link($q)) end));

def group($p): obj($p;
  (.project | nestr("\($p).project")),
  (.items | arr("\($p).items"), (items("\($p).items") as [$q, $v] | $v | item($q))));

def forgotten($p): item($p), obj($p;
  (.proposal | nestr("\($p).proposal")),
  (.source | nestr("\($p).source")),
  (.age_days | if . == null or (type == "number" and . >= 0) then empty
               else e("\($p).age_days"; "expected non-negative number or null") end));

def message($p): obj($p;
  (.kind | oneof("\($p).kind"; ["mention", "message"])),
  (.channel | nestr("\($p).channel")),
  (.text | nestr("\($p).text")),
  (if .kind == "mention" and (.answered | type) != "boolean" then e("\($p).answered"; "expected boolean on a mention") else empty end),
  (if .url == null then empty else .url | url("\($p).url") end));

def check: obj("$";
  (.date | if type == "string" and test("^[0-9]{4}-[0-9]{2}-[0-9]{2}$") then empty else e(".date"; "expected YYYY-MM-DD") end),
  (.generated_at | nestr(".generated_at")),
  (.sources | arr(".sources"), (items(".sources") as [$q, $v] | $v | nestr($q))),
  (.stats | obj(".stats"; to_entries[]
    | select((.value | type) != "number" or .value < 0 or (.value | floor) != .value)
    | e(".stats.\(.key)"; "expected non-negative integer"))),
  (.yesterday | arr(".yesterday"), (items(".yesterday") as [$q, $v] | $v | group($q))),
  (.today | arr(".today"), (items(".today") as [$q, $v] | $v | group($q))),
  (.forgotten // [] | arr(".forgotten"), (items(".forgotten") as [$q, $v] | $v | forgotten($q))),
  (.slack // [] | arr(".slack"), (items(".slack") as [$q, $v] | $v | message($q))),
  (.markdown | nestr(".markdown")));

[check] | unique as $errors
| if $errors == [] then "ok" else $errors | join("\n") + "\n" | halt_error(1) end
