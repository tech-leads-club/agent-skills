#!/usr/bin/env python3
"""
selftest.py - mutation testing against this skill's own gates, plus a smoke run of its tooling.

The gates in validate_plan.py, validate_checks.py and validate_verification.py are only
worth their invocation if they FAIL when the artifact is wrong. A validator that exits 0
on everything is decoration, and nothing about running it would reveal that. So the same
discipline the skill demands of a feature applies to the skill: mutate the artifact, run
the gate, and require the mutant to be killed.

Run this after editing any validator, and after editing the templates in references/ -
a template change that drifts from what a validator parses shows up here as a broken
baseline rather than as a silent pass in six months.

Fixtures live in scripts/fixtures/ as a complete, filled-in worked example (a real feature
shape, not placeholders). They double as the reference for what a passing artifact looks like.

Usage:
  python3 <skill-dir>/scripts/selftest.py [-v]

Exit codes: 0 all mutants killed and the baseline is clean, 1 otherwise.
"""

import json
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")
FEATURE = "billing"


def shipped(script):
    """The plan and implement skills ship part of these scripts; a case for one they lack is skipped."""
    return os.path.isfile(os.path.join(HERE, script if script.endswith(".py") else script + ".py"))

# (validator, artifact, description, mutation, expected exit, expected message fragment)
CASES = [
    ("validate_checks", "checks.md", "no Build line",
     lambda s: s.replace("Build: `bin/rubocop app/billing`\n", "", 1),
     1, "no `Build:` line"),
    ("validate_checks", "checks.md", "drop one member from a size-5 set",
     lambda s: s.replace(" · `trial_will_end` C10 | - |", " | - |", 1),
     1, "declares 5 members but only 4"),
    ("validate_checks", "checks.md", "remove a check's Proof line",
     lambda s: re.sub(r"\nProof: `bin/rails test test/billing/access_test\.rb[^\n]*\n", "\n", s),
     1, "C4 has no `Proof:` line"),
    ("validate_checks", "checks.md", "delete the concurrency sweep line",
     lambda s: s.replace("- concurrency: C7\n", ""),
     1, "dimension 'concurrency' has no line"),
    ("validate_checks", "checks.md", "bare n/a with no reason",
     lambda s: re.sub(r"- data lifecycle: n/a[^\n]*", "- data lifecycle: n/a", s),
     1, "`n/a` with no reason"),
    ("validate_checks", "checks.md", "a run proof with no Run line",
     lambda s: re.sub(r"^Run billing: [^\n]*\n", "", s, flags=re.M),
     1, "no `Run billing: <command>` line defines it"),
    ("validate_checks", "checks.md", "a run proof with no expected line",
     lambda s: s.replace("Proof: run billing | test_failed_charge_suspends = .", "Proof: run billing"),
     1, "names no line after `|`"),
    ("validate_checks", "checks.md", "a run proof with an empty expected line",
     lambda s: s.replace("Proof: run billing | test_failed_charge_suspends = .", "Proof: run billing |"),
     1, "names no line after `|`"),
    ("validate_checks", "checks.md", "a Run line no proof reads (warn)",
     lambda s: s.replace("Build: `bin/rubocop app/billing`\n", "Build: `bin/rubocop app/billing`\nRun e2e: `npx playwright test`\n"),
     0, "`Run e2e` is read by no proof"),
    ("validate_checks", "checks.md", "reference an undefined check",
     lambda s: s.replace("into it C1 ·", "into it C99 ·"),
     1, "C99 is referenced in Coverage"),
    ("validate_checks", "checks.md", "duplicate check id",
     lambda s: s.replace("**C6** - A `Suspended` subscription returns", "**C5** - A `Suspended` subscription returns"),
     1, "duplicate check id C5"),
    ("validate_checks", "checks.md", "non-empty Unproven cell",
     lambda s: s.replace("| C2, table-driven over all 9 | - |", "| C2, table-driven over all 9 | `paused` |"),
     1, "Unproven is '`paused`'"),
    ("validate_checks", "checks.md", "proof with no test selector (warn)",
     lambda s: s.replace('Proof: `bin/rails test test/billing/access_test.rb -n "/suspended_denies_paid_groups/"`',
                         "Proof: `bin/rails test`"),
     0, "names no test selector"),
    ("validate_checks", "checks.md", "vague claim (warn)",
     lambda s: s.replace("denies access to paid access groups", "handles access gracefully"),
     0, "instead of a concrete value"),

    ("validate_plan", "plan.md", "missing Shape section",
     lambda s: s.replace("## Shape", "## How it hangs together"),
     1, "missing required section: ## Shape"),
    ("validate_plan", "plan.md", "empty Shape section",
     lambda s: re.sub(r"## Shape\n.*?\n## Surface", "## Shape\n\n## Surface", s, flags=re.S),
     1, "Shape section is empty"),
    ("validate_plan", "plan.md", "a Shape with no Changes underneath",
     lambda s: s.replace("**Changes underneath**", "**What moves**"),
     1, "no `Changes underneath` part"),
    ("validate_plan", "plan.md", "empty Surface section",
     lambda s: re.sub(r"## Surface\n.*?\n## Landing", "## Surface\n\n## Landing", s, flags=re.S),
     1, "Surface section is empty"),
    ("validate_plan", "plan.md", "empty Landing section",
     lambda s: re.sub(r"## Landing\n.*?\n## Criteria", "## Landing\n\n## Criteria", s, flags=re.S),
     1, "Landing section is empty"),
    ("validate_plan", "plan.md", "Landing door with no rejected alternative",
     lambda s: s.replace("| a boolean `is_suspended` - cannot express the next state |", "|  |"),
     1, "no rejected alternative"),
    ("validate_plan", "plan.md", "Landing door with no literal shape",
     lambda s: s.replace("| enum value, not null, existing rows backfilled to `active` |", "|  |"),
     1, "no literal shape"),
    ("validate_plan", "plan.md", "columns and types creep into the stored shape",
     lambda s: s.replace(
         "    Subscription ||--o{ WebhookDelivery : \"reported by\"",
         "    Subscription {\n        string status\n        datetime suspended_at\n    }\n"
         "    Subscription ||--o{ WebhookDelivery : \"reported by\""),
     1, "carries an attribute block"),
    ("validate_plan", "plan.md", "a Surface route with no statuses",
     lambda s: s.replace("| `200`, `401`, `409`, `422` |", "|  |"),
     1, "names no status code"),
    ("validate_plan", "plan.md", "check ids written into Surface before checks exist",
     lambda s: s.replace("anything else gets `401` |", "anything else gets `401` | C7, C8, C9 |"),
     1, "does not exist yet"),
    ("validate_plan", "plan.md", "a restricted Surface route with no status for the callers it refuses",
     lambda s: s.replace("| `200`, `401`, `409`, `422` |", "| `200`, `409`, `422` |"),
     1, "names no code for the rest"),
    ("validate_plan", "plan.md", "a Surface table with no Who column",
     lambda s: s.replace("| Status | Who |\n| --- | --- | --- | --- | --- |", "| Status |\n| --- | --- | --- | --- |")
                .replace(" | the provider, with a valid signature; anything else gets `401` |", " |"),
     1, "no Who column"),
    ("validate_plan", "plan.md", "a Flow hop naming a module that neither exists nor is a door (warn)",
     lambda s: s.replace(
         "3. `Billing::StatusMap` (new) - provider status -> local status",
         "3. `Billing::StatusMapFactory` - provider status -> local status"),
     0, "without marking it as existing or as a"),
    ("validate_checks", "plan.md", "a route reviewed in the plan that no check mentions (warn)",
     lambda s: s.replace("`POST /webhooks/provider`", "`POST /webhooks/provider/v2`"),
     0, "owe a Coverage row, or the route is dead"),

    ("validate_plan", "plan.md", "acceptance criterion with no SHALL",
     lambda s: s.replace("THEN the system SHALL set the subscription status", "THEN we set the subscription status"),
     1, "has no SHALL"),
    ("validate_plan", "plan.md", "a criterion after a rule's indented examples is still read",
     lambda s: s.replace("THEN the system SHALL leave the status unchanged", "THEN we leave the status unchanged"),
     1, "has no SHALL"),
    ("validate_plan", "plan.md", "assumption with no rationale",
     lambda s: s.replace("| the provider already retried 3 times before it reports a failure |", "|  |"),
     1, "empty 'Rationale'"),
    ("validate_plan", "plan.md", "missing required section",
     lambda s: s.replace("## Assumptions", "## Open Decisions"),
     1, "missing required section: ## Assumptions"),
    ("validate_plan", "plan.md", "out hop naming a slug in backticks is not an unresolved module",
     lambda s: s.replace(
         "5. out: `200` `{}`, and `AccessPolicy` (exists) reads `status` on the next request - no call from here",
         "5. out: `200` `{}`; `completo` stays"),
     0, "0 warning"),
    ("validate_plan", "plan.md", "flowchart node neither existing nor a door (warn)",
     lambda s: s.replace(
         "3. `Billing::StatusMap` (new) - provider status -> local status",
         "```mermaid\nflowchart TD\n    A[\"Billing::StatusMap\"] --> B[\"Billing::Ledger\"]\n```"),
     0, "belongs in the diff"),
    ("validate_plan", "plan.md", "a path with no drawing",
     lambda s: re.sub(r"```mermaid\nsequenceDiagram\n.*?```\n", "", s, flags=re.S),
     1, "does not draw it"),
    ("validate_plan", "plan.md", "a module on the path missing from its drawing",
     lambda s: s.replace("    participant M as Billing::StatusMap\n", "").replace("I->>M", "I->>S").replace("M->>S", "S->>S"),
     1, "`Billing::StatusMap` is on the path but not in its drawing"),
    ("validate_plan", "plan.md", "no data drawing and no `Data: none`",
     lambda s: re.sub(r"```mermaid\nerDiagram\n.*?```\n", "", s, flags=re.S),
     1, "no `erDiagram` of the data"),
    ("validate_plan", "plan.md", "a data drawing with no `New:` line",
     lambda s: s.replace("New: `WebhookDelivery` and its link to `Subscription`. ", ""),
     1, "has no `New:` line"),
    ("validate_plan", "plan.md", "a capture the plan does not show as an image",
     lambda s: s.replace("![card form](captures/billing--card-form.png) ", ""),
     1, "is not shown in the plan"),
    ("validate_plan", "plan.md", "a single-module path owes no drawing",
     lambda s: re.sub(r"```mermaid\nsequenceDiagram\n.*?```\n", "single module - `Billing::Subscription`\n", s, flags=re.S),
     0, "0 error"),
    ("validate_plan", "plan.md", "open question left unresolved (warn)",
     lambda s: s.replace("**Open questions:** none - all resolved or logged above.",
                         "**Open questions:** what happens on a chargeback?"),
     0, "do not read as resolved"),

    ("validate_verification", "verification.md", "self-verified report (warn)",
     lambda s: s.replace("independent sub-agent (author != verifier)", "self-verified (degraded - no sub-agent)"),
     0, "self-verified"),
]

LAST_AC = "7. IF a delivery carries no valid provider signature THEN the system SHALL return `401` and persist nothing\n"
SHOW_AC = "9. WHEN a member opens Billing THEN the system SHALL show `Card declined` above the plans\n"


def write_artifact(path, content):
    """Text artifacts are written as UTF-8; a picture is bytes."""
    if isinstance(content, bytes):
        with open(path, "wb") as f:
            f.write(content)
    else:
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)


def read_artifact(path):
    """The artifact's text, or "" when it does not exist."""
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def png(width, height):
    """The header of a PNG of that size - all the size gate reads."""
    return (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR"
            + width.to_bytes(4, "big") + height.to_bytes(4, "big") + b"\x08\x02\x00\x00\x00")



def with_screen(s):
    return s.replace(LAST_AC, LAST_AC + SHOW_AC, 1)


def with_binding_bare(s):
    return s.replace("- provider webhook reference - the 9 statuses",
                     "- design `03` - **binding for the interface** - the 9 statuses")


# The capture sits in the feature folder, where the scaffold always writes it.
CAPTURE = ".specs/features/billing/captures/billing--card-form.png"
DIFFERENCES = (
    "## Differences from the source\n\n| Source shows | Product shows | Confirmed |\n| --- | --- | --- |\n"
    "| Update card | Atualizar cartão | y - AD-002 |\n"
    "| invoice download link | nothing | y - AD-003 |\n\n"
)
STATE = (
    "# Project state\n\n## Decisions\n\n| ID | Decision | Rationale | Status | Date |\n| --- | --- | --- | --- | --- |\n"
    "| AD-002 | Billing copy is Portuguese, not the design's English | asked \"Which language?\", answered Portuguese | active | 2026-10-23 |\n"
    "| AD-003 | Billing ships without the invoice link | asked \"Invoice link now?\", answered TLC-420 | active | 2026-10-23 |\n"
    "| AD-004 | Billing shows a download link | superseded by AD-003 | superseded by AD-003 | 2026-10-22 |\n"
)
SCREEN_AC = f"8. WHEN a member opens Billing THEN the system SHALL show the screen in `{CAPTURE}`\n"
SCREEN_CHECK = (f"\n**C99** - A member opening Billing sees the screen in `{CAPTURE}` (AC 8)\n"
                "Proof: `bin/rails test test/system/billing_test.rb -n \"/billing screen matches capture/\"`\n")


def with_screen_check(s):
    return s.replace("\n## Coverage", SCREEN_CHECK + "\n## Coverage", 1)


def with_binding(s):
    return (with_binding_bare(s).replace("## Sources", DIFFERENCES + "## Sources", 1)
            .replace(LAST_AC, LAST_AC + SCREEN_AC, 1))


def with_diff(old, new):
    return lambda s: with_binding(s).replace(old, new)


RUNNING = "screens/billing.running.png"


def screens_md(verdict, round_line="**Round**: 1\n"):
    return lambda s: (
        "# Billing screens\n\n**Verifier**: independent sub-agent (author != verifier)\n" + round_line + "\n"
        "| Screen | Compared with | Verdict | Finding |\n| --- | --- | --- | --- |\n"
        f"| `{RUNNING}` | AC 9 | {verdict} | - |\n")


def with_browser_shot(rel):
    return lambda s: s.replace(
        "\n## Coverage", f"\nProof: browser - save `{rel}`\n\n## Coverage", 1)


def with_walk_proof(s):
    return s.replace("\n## Coverage", "\nProof: walk - open Items from the nav\n\n## Coverage", 1)


def with_walked(s):
    return s.replace("## Handoff\n", "## Handoff\n\n- **Walked:** opened Items from the nav, the list showed\n", 1)


# Mutants that need more than one artifact edited: the screen rules read plan.md and judge
# another file. (validator, description, {artifact: edit}, expected exit, expected fragment)
MULTI_CASES = [
    ("validate_verification", "a browser proof and no screens.md",
     {"plan.md": with_screen, "checks.md": with_browser_shot(RUNNING), RUNNING: lambda s: "png"},
     1, "no `screens.md`"),
    ("validate_verification", "a screen that diverges in screens.md next to PASS",
     {"plan.md": with_screen, "screens.md": screens_md("diverges - the card form sits below the plan list"),
      "checks.md": with_browser_shot(RUNNING), RUNNING: lambda s: "png"},
     1, "reads 'diverges"),
    ("validate_verification", "a plan citing a capture and no running screenshot",
     {"plan.md": lambda s: with_screen(with_binding(s)), "screens.md": screens_md("matches")},
     1, "no `*.running.png`"),
    ("validate_verification", "a cited capture with no running screenshot beside it",
     {"plan.md": lambda s: with_screen(with_binding(s)), "screens.md": screens_md("matches"),
      "screens/other.running.png": lambda s: "png"},
     1, "has no `billing--card-form.running.png`"),
    ("validate_verification", "a browser proof names a screenshot that is not on disk",
     {"plan.md": with_screen, "screens.md": screens_md("matches"),
      "checks.md": with_browser_shot("screens/missing.running.png"), RUNNING: lambda s: "png"},
     1, "which is not under the feature folder"),
    ("validate_verification", "a browser proof names no screenshot",
     {"plan.md": with_screen, "screens.md": screens_md("matches"),
      "checks.md": lambda s: s.replace("\n## Coverage", "\nProof: browser - click the button\n\n## Coverage", 1),
      RUNNING: lambda s: "png"},
     1, "names no `.running.png`"),
    ("validate_verification", "a browser proof alone makes a screen, and there is no screens.md",
     {"checks.md": with_browser_shot(RUNNING), RUNNING: lambda s: "png"},
     1, "no `screens.md`"),
    ("validate_verification", "a picture taken at another size than its capture",
     {"plan.md": lambda s: with_screen(with_binding(s)), "screens.md": screens_md("matches"),
      "captures/billing--card-form.png": lambda s: png(1024, 839),
      "captures/billing--card-form.running.png": lambda s: png(1440, 1200)},
     1, "take the picture at the capture's size"),
    ("validate_verification", "proofs.md with a failing proof",
     {"proofs.md": lambda s: re.sub(r"^(\| C5 \|.*\| )pass \|$", r"\1**no test ran** |", s, flags=re.M)},
     1, "C5 reads"),
    ("validate_verification", "proofs.md with no row for a check",
     {"proofs.md": lambda s: re.sub(r"^\| C12 \|[^\n]*\n", "", s, flags=re.M)},
     1, "has no row for C12"),
    ("validate_verification", "proofs.md where a run group failed",
     {"proofs.md": lambda s: s.replace("| Build |", "| Run billing | `bin/rails test test/billing -v` | **fail** - exit 1 |\n| Build |")},
     1, "Run billing reads"),
    ("validate_verification", "a screen that diverges and the user accepted it passes",
     {"plan.md": with_screen, "screens.md": screens_md('diverges - user: "keep the card form below the list"'),
      "checks.md": with_browser_shot(RUNNING), RUNNING: lambda s: "png"},
     0, "0 error(s)"),
    ("validate_verification", "a finding closed by the user's quoted decision passes",
     {"verification.md": lambda s: s.replace("| e4f5a6b C4 |", '| user: "ship it as it is" |')},
     0, "0 error(s)"),
    ("validate_verification", "a finding closed by an unquoted decision fails",
     {"verification.md": lambda s: s.replace("| e4f5a6b C4 |", "| accepted by the user |")},
     1, "is not closed"),
    ("validate_verification", "a finding with no commit in Closed",
     {"verification.md": lambda s: s.replace("| e4f5a6b C4 |", "|  |")},
     1, "is not closed"),
    ("validate_verification", "a report with no Findings section",
     {"verification.md": lambda s: s.split("## Findings")[0]},
     1, "no `## Findings` section"),
    ("validate_verification", "proofs.md where the build failed",
     {"proofs.md": lambda s: s.replace("| Build | `bin/rubocop app/billing` | pass |", "| Build | `bin/rubocop app/billing` | **fail** - 2 offenses |")},
     1, "Build reads"),
    ("validate_verification", "proofs.md with no Build row while checks.md names a build",
     {"proofs.md": lambda s: s.replace("| Build | `bin/rubocop app/billing` | pass |\n", "")},
     1, "has no Build row"),
    ("validate_verification", "proofs.md written over uncommitted changes",
     {"proofs.md": lambda s: s.replace("**Tree**: clean", "**Tree**: dirty - apps/x.ts")},
     1, "ran on uncommitted changes"),
    ("validate_verification", "a .jpg capture with no running picture beside it",
     {"plan.md": lambda s: with_screen(with_binding(s)).replace("billing--card-form.png", "billing--card-form.jpg"),
      "captures/billing--card-form.jpg": lambda s: "jpg", "screens.md": screens_md("matches")},
     1, "has no `billing--card-form.running.png`"),
    ("validate_verification", "a walk proof with no Walked line in the Handoff",
     {"checks.md": with_walk_proof},
     1, "no `**Walked:**` line"),
    ("validate_verification", "screens.md with no Round line",
     {"plan.md": with_binding, "screens.md": screens_md("matches", ""),
      "captures/billing--card-form.running.png": lambda s: "png"},
     1, "no `**Round**:` line"),
    ("validate_verification", "screens.md in a third round",
     {"plan.md": with_binding, "screens.md": screens_md("matches", "**Round**: 3\n"),
      "captures/billing--card-form.running.png": lambda s: "png"},
     1, "there is no third round"),
    ("validate_plan", "a binding source with no Differences section",
     {"plan.md": lambda s: with_binding(s).replace(DIFFERENCES, "")},
     1, "no `## Differences from the source` section"),
    ("validate_plan", "a difference the user never confirmed",
     {"plan.md": with_diff("| y - AD-003 |", "| n - the agent decided |")},
     1, "is the user's call"),
    ("validate_plan", "a difference with a blank Confirmed cell",
     {"plan.md": with_diff("| y - AD-002 |", "|  |")},
     1, "is the user's call"),
    ("validate_plan", "a confirmed difference that cites no decision",
     {"plan.md": with_diff("| y - AD-002 |", "| y - existing fields, 2026-10-23 |")},
     1, "cites no decision"),
    ("validate_plan", "a difference citing a decision STATE.md does not hold",
     {"plan.md": with_diff("| y - AD-002 |", "| y - AD-009 |")},
     1, "does not hold as active"),
    ("validate_plan", "a difference citing a superseded decision",
     {"plan.md": with_diff("| y - AD-003 |", "| y - AD-004 |")},
     1, "does not hold as active"),
    ("validate_plan", "a Differences section with no rows and no None",
     {"plan.md": lambda s: re.sub(r"## Differences from the source\n.*?\n## Sources",
                                  "## Differences from the source\n\nsee chat\n\n## Sources",
                                  with_binding(s), flags=re.S)},
     1, "has no rows"),
    ("validate_plan", "a capture a criterion cites that does not exist",
     {"plan.md": with_diff(f"`{CAPTURE}`", "`.specs/features/billing/captures/nope.png`")},
     1, "does not exist"),
    ("validate_plan", "a design-file link where an exported capture belongs",
     {"plan.md": with_diff(f"`{CAPTURE}`", "`https://design.example.com/file/abc?node-id=12-34`")},
     1, "is a link, not a capture"),
    ("validate_plan", "a capture under captures/ that no criterion cites",
     {"plan.md": lambda s: with_binding(s).replace(SCREEN_AC, "")},
     1, "no criterion cites the capture"),
    ("validate_plan", "a capture the planner made non-binding without the user's words",
     {"plan.md": lambda s: s.replace(' - user: "only the tone, the layout is ours"', "")},
     1, "no line quotes the user"),
    ("validate_plan", "a capture in captures/ that Sources never mentions and nothing binds",
     {"plan.md": lambda s: s.replace(
         '- ![card form](captures/billing--card-form.png) `captures/billing--card-form.png` - non-binding - user: "only the tone, the layout is ours" - the card form\'s wording\n', "")},
     1, "no line quotes the user"),
    ("validate_checks", "a screen criterion cites a capture and no check cites it",
     {"plan.md": with_binding},
     1, "no check proving AC 8 does"),
]

# Negative controls: a gate that fires where it should not is the same bug as one that never
# fires - it just fails loudly instead of silently.
NEGATIVE_CONTROLS = [
    ("validate_checks", "a run proof needs no test selector - its expected line is one",
     {"checks.md": lambda s: s.replace("test_failed_charge_suspends = .", "test_failed_charge_suspends PASS")},
     "names no test selector"),
    ("validate_checks", "an old checks.md with a Mutations line is still read",
     {"checks.md": lambda s: s.replace("Build: `bin/rubocop", "Mutations: 3\nBuild: `bin/rubocop")}),
    ("validate_verification", "an old checks.md with a Mutations line owes nothing",
     {"checks.md": lambda s: s.replace("Build: `bin/rubocop", "Mutations: 3\nBuild: `bin/rubocop")}),
    ("validate_plan", "a binding source with confirmed differences is accepted",
     {"plan.md": with_binding}),
    ("validate_plan", "a binding source that matches with no differences is accepted",
     {"plan.md": lambda s: with_binding(s).replace(
         DIFFERENCES, "## Differences from the source\n\nNone - the product matches the source\n\n")}),
    ("validate_plan", "a capture the Sources line binds needs no quote",
     {"plan.md": lambda s: with_binding(s).replace(
         '- ![card form](captures/billing--card-form.png) `captures/billing--card-form.png` - non-binding - user: "only the tone, the layout is ours" - the card form\'s wording',
         "- ![card form](captures/billing--card-form.png) `captures/billing--card-form.png` - binding - the card form")}),
    ("validate_plan", "a Surface route anyone may call owes no refusal status",
     {"plan.md": lambda s: s.replace(
         "| `200`, `401`, `409`, `422` | the provider, with a valid signature; anything else gets `401` |",
         "| `200`, `409`, `422` | anyone |")}),
    ("validate_checks", "a screen check citing the criterion's capture is accepted",
     {"plan.md": with_binding, "checks.md": with_screen_check}),
    ("validate_verification", "a plan with a binding source and matching pictures is accepted",
     {"plan.md": with_binding,
      "screens.md": screens_md("matches"),
      "captures/billing--card-form.running.png": lambda s: "png"}),
    ("validate_verification", "a picture at twice its capture's size is the same layout",
     {"plan.md": lambda s: with_screen(with_binding(s)), "screens.md": screens_md("matches"),
      "captures/billing--card-form.png": lambda s: png(1024, 839),
      "captures/billing--card-form.running.png": lambda s: png(2048, 1678),
      RUNNING: lambda s: png(1024, 839)}),
    ("validate_verification", "a screen no capture draws owes no picture and no screens.md",
     {"plan.md": with_screen}),
    ("validate_verification", "a report with no Checks table and a Notes section is accepted",
     {"verification.md": lambda s: re.sub(r"## Checks\n.*?\n## Findings", "## Findings", s, flags=re.S) + "\n## Notes\n\n- C7's test is loose; the probe behaved\n"}),
    ("validate_verification", "proofs.md green and no finding is accepted",
     {"verification.md": lambda s: s.split("## Findings")[0] + "## Findings\n\nNone - every rule probed held\n"}),
    ("validate_verification", "a browser proof whose screenshot exists is accepted",
     {"plan.md": with_screen, "screens.md": screens_md("matches"),
      "checks.md": with_browser_shot("screens/billing.running.png"), RUNNING: lambda s: "png"}),
    ("validate_verification", "a screen judged in screens.md is accepted",
     {"plan.md": with_screen, "screens.md": screens_md("matches"), RUNNING: lambda s: "png"}),
    ("validate_verification", "a capture judged again in round 2 is accepted",
     {"plan.md": with_binding, "screens.md": screens_md("matches", "**Round**: 2\n"),
      "captures/billing--card-form.running.png": lambda s: "png"}),
    ("validate_checks", "a walk proof needs no test selector and no picture",
     {"checks.md": with_walk_proof}, "names no test selector"),
    ("validate_verification", "a walk proof with its visit in the Walked line is accepted",
     {"checks.md": lambda s: with_walked(with_walk_proof(s))}),
]


def scaffold():
    root = tempfile.mkdtemp(prefix="tlc-selftest-")
    fdir = os.path.join(root, ".specs", "features", FEATURE)
    os.makedirs(fdir)
    for name in ("plan.md", "checks.md", "verification.md", "proofs.md"):
        if os.path.isfile(os.path.join(FIXTURES, name)):
            shutil.copyfile(os.path.join(FIXTURES, name), os.path.join(fdir, name))
    # A capture the binding cases cite; the gates check that it exists, never its format.
    os.makedirs(os.path.join(fdir, "captures"))
    open(os.path.join(fdir, "captures", "billing--card-form.png"), "wb").close()
    with open(os.path.join(root, ".specs", "STATE.md"), "w", encoding="utf-8") as f:
        f.write(STATE)
    return root


def run(validator, root):
    p = subprocess.run(
        [sys.executable, os.path.join(HERE, f"{validator}.py"), FEATURE, "--root", root],
        capture_output=True, encoding="utf-8", errors="replace",
    )
    return p.returncode, p.stdout + p.stderr


def run_script(name, *args, cwd=None, env=None, here=HERE):
    """Run a shipped script directly and return (exit code, combined output)."""
    proc = subprocess.run(
        [sys.executable, os.path.join(here, name), *args],
        capture_output=True, encoding="utf-8", errors="replace", cwd=cwd,
        env=None if env is None else {**os.environ, **env},
    )
    return proc.returncode, proc.stdout + proc.stderr


# A path that does not exist: check_commit's diff checks do not run there, whatever repo holds the skill.
NO_REPO = os.path.join(tempfile.gettempdir(), "selftest-no-such-repo")

# (script, description, argv, expected exit, expected output fragment)
TOOLING = [
    ("check_commit.py", "a conventional message passes",
     ["feat: suspend the subscription on a failed charge", "--root", NO_REPO], 0, "OK"),
    ("check_commit.py", "a non-conventional message fails",
     ["Updated stuff.", "--root", NO_REPO], 1, "does not match"),
    ("check_commit.py", "a capitalized description fails",
     ["feat: Suspend the subscription", "--root", NO_REPO], 1, "start lowercase"),
    ("check_commit.py", "an unknown type fails",
     ["wip: suspend the subscription", "--root", NO_REPO], 1, "is not one of"),
    ("lessons.py", "normalization regressions pass", ["selftest"], 0, "ok"),
    ("lessons.py", "--root before the subcommand is the documented form",
     ["--root", tempfile.gettempdir(), "list", "--status", "confirmed"], 0, ""),
]


TASKS = """# Billing Tasks

{approval}**Slice gate**: `npx vitest run src/billing`
**Build**: `exit 0`
Run unit: `npx vitest run src/billing --reporter=verbose`

## Slices

- [ ] **S1** Suspend on a failed charge - BILL-02
  Where: `src/billing.ts`, `src/billing.test.ts`

## Checks

**C1** - A failed charge suspends the subscription (AC 1)
Proof: run unit | ✓ billing > suspends on a failed charge
"""


def run_tooling():
    """Exercise the scripts the skill ships beyond the validators.

    A shipped script nothing ever calls is where a crash hides: check_commit.py once raised a
    traceback on the message form of its own argument, and no gate noticed because no gate ran it.
    """
    print("\ntooling - every shipped script must run, not just parse")
    ok = True
    for script, desc, argv, want_code, want_frag in TOOLING:
        if not shipped(script):
            continue
        code, out = run_script(script, *argv)
        if code == want_code and want_frag.lower() in out.lower():
            print(f"  ok      {script}: {desc}")
            continue
        ok = False
        print(f"  BROKEN  {script}: {desc} - expected exit={want_code} and {want_frag!r}, "
              f"got exit={code}")
        print("          " + out.strip().replace("\n", "\n          "))

    # A passing commit names what follows the build of a feature whose verification is still owed.
    root = tempfile.mkdtemp(prefix="commit-")
    try:
        fdir = os.path.join(root, ".specs", "features", FEATURE)
        os.makedirs(fdir)
        write_artifact(os.path.join(fdir, "tasks.md"), "# Billing Tasks\n\n## Checks\n")
        for desc, verified, want in [
            ("an unverified feature is told what follows its last slice", False, True),
            ("a verified feature is not", True, False),
        ]:
            if verified:
                write_artifact(os.path.join(fdir, "verification.md"), "# Billing verification\n")
            code, out = run_script("check_commit.py", "feat: suspend the subscription", "--root", root)
            if code == 0 and ("check_proofs.py billing" in out) == want:
                print(f"  ok      check_commit.py: {desc}")
            else:
                ok = False
                print(f"  BROKEN  check_commit.py: {desc} - exit {code}: {out.strip()[:300]}")
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # A test is never weakened to pass: the commit check refuses a skip, a lost assertion and a deleted test.
    repo = tempfile.mkdtemp(prefix="anticheat-")
    try:
        def sh(*a):
            subprocess.run(["git", *a], cwd=repo, capture_output=True, check=True)
        os.makedirs(os.path.join(repo, "test"))
        test = os.path.join(repo, "test", "billing.test.ts")
        body = 'test("BILL-01 suspends", () => {\n  expect(1).toBe(1)\n  expect(2).toBe(2)\n})\n'
        write_artifact(test, body)
        sh("init", "-q")
        sh("add", "-A")
        sh("-c", "user.email=s@t", "-c", "user.name=s", "commit", "-qm", "init")
        for desc, edit, msg, want_code, want in [
            ("an untouched test passes", lambda: None, "feat: x", 0, "OK"),
            ("a skip marker fails", lambda: write_artifact(test, body.replace("test(", "test.skip(")), "feat: x", 1, "skip or only"),
            ("a parameterized skip fails", lambda: write_artifact(test, body.replace("test(", "test.skip.each([1])(")),
                "feat: x", 1, "skip or only"),
            ("two assertions joined on one line pass", lambda: write_artifact(test, body.replace(
                "  expect(1).toBe(1)\n  expect(2).toBe(2)\n", "  expect(1).toBe(1); expect(2).toBe(2)\n")), "feat: x", 0, "OK"),
            ("a lost assertion fails", lambda: write_artifact(test, body.replace("  expect(2).toBe(2)\n", "")), "feat: x", 1, "lose 1 assertion"),
            ("an assertion moved to another file passes", lambda: (write_artifact(test, body.replace("  expect(2).toBe(2)\n", "")),
                write_artifact(os.path.join(repo, "test", "more.test.ts"), 'test("BILL-01 b", () => { expect(2).toBe(2) })\n')), "feat: x", 0, "OK"),
            ("a deleted test fails", lambda: os.remove(test), "feat: x", 1, "deletes it"),
            ("a deleted test named in the body passes", lambda: os.remove(test),
                "refactor: drop billing\n\nTest deleted: test/billing.test.ts - BILL-01 left the spec", 0, "OK"),
        ]:
            sh("reset", "-q", "--hard")
            sh("clean", "-qfd")
            edit()
            code, out = run_script("check_commit.py", "--message", msg, "--root", repo)
            if code == want_code and want.lower() in out.lower():
                print(f"  ok      check_commit.py: {desc}")
            else:
                ok = False
                print(f"  BROKEN  check_commit.py: {desc} - exit {code}: {out.strip()[:300]}")
        # As the commit-msg hook, git passes a message file and records the index, not the tree.
        msgfile = os.path.join(tempfile.mkdtemp(prefix="msg-"), "COMMIT_EDITMSG")
        write_artifact(msgfile, "feat: x\n")
        for desc, staged, want_code in [("as the hook, a skip staged and undone in the tree fails", True, 1),
                                        ("as the hook, a skip left unstaged passes", False, 0)]:
            sh("reset", "-q", "--hard")
            write_artifact(test, body.replace("test(", "test.skip("))
            if staged:
                sh("add", "-A")
                write_artifact(test, body)
            code, out = run_script("check_commit.py", msgfile, "--root", repo)
            if code == want_code:
                print(f"  ok      check_commit.py: {desc}")
            else:
                ok = False
                print(f"  BROKEN  check_commit.py: {desc} - exit {code}: {out.strip()[:300]}")
        shutil.rmtree(os.path.dirname(msgfile), ignore_errors=True)
    finally:
        shutil.rmtree(repo, ignore_errors=True)

    # The completion gate must not go green on an empty run. This is a control, not a mutant:
    # "no report found" once exited 0, which reads as a pass to anything checking exit codes.
    empty = tempfile.mkdtemp(prefix="empty-root-")
    try:
        for argv, want, desc in [] if not shipped("validate_verification") else [
            (["--root", empty], 2, "gating nothing exits 2, not 0"),
            (["--root", empty, "--allow-empty"], 0, "an explicit empty sweep is allowed"),
            (["missing-feature", "--root", empty], 2, "an unresolvable feature exits 2"),
        ]:
            code, out = run_script("validate_verification.py", *argv)
            if code == want:
                print(f"  ok      validate_verification.py: {desc}")
            else:
                ok = False
                print(f"  BROKEN  validate_verification.py: {desc} - expected exit={want}, "
                      f"got {code}: {out.strip()}")
    finally:
        shutil.rmtree(empty, ignore_errors=True)

    # The spec-driven flow keeps its checks in tasks.md and its criteria in spec.md: the same gate
    # has to read them there, and still fail when a proof does.
    if shipped("validate_verification"):
        def spec_driven_layout():
            root = scaffold()
            fdir = os.path.join(root, ".specs", "features", FEATURE)
            for old, new in (("checks.md", "tasks.md"), ("plan.md", "spec.md")):
                text = read_artifact(os.path.join(fdir, old))
                os.remove(os.path.join(fdir, old))
                title, rest = text.split("\n", 1)
                write_artifact(os.path.join(fdir, new),
                               f"{title}\n\n**Approved**: 2026-10-25 - user: \"Aprovado, pode seguir.\"\n{rest}")
            return root, fdir

        def edit(path, old, new):
            text = read_artifact(path)
            write_artifact(path, text.replace(old, new, 1))
            return text != text.replace(old, new, 1)

        approval = '**Approved**: 2026-10-25 - user: "Aprovado, pode seguir."'
        for desc, file, old, new, want_code, want_frag in [
            ("reads tasks.md and spec.md approved by the user", None, None, None, 0, ""),
            ("fails a missing proof in that layout", "proofs.md", "| C3 |", "| C3x |", 1, "C3"),
            ("fails a spec with no approval line", "spec.md", approval, "", 1, "spec.md has no `**Approved**"),
            ("fails tasks approved without the user's words", "tasks.md", approval,
             "**Approved**: 2026-10-25 - agent, the plan is complete", 1, "tasks.md has no `**Approved**"),
            ("fails an approval with no date", "spec.md", approval,
             '**Approved**: yes - user: "ok"', 1, "spec.md has no `**Approved**"),
        ]:
            root, fdir = spec_driven_layout()
            applied = file is None or edit(os.path.join(fdir, file), old, new)
            code, out = run("validate_verification", root)
            shutil.rmtree(root)
            if applied and code == want_code and want_frag in out:
                print(f"  ok      validate_verification.py: spec-driven layout {desc}")
            else:
                ok = False
                print(f"  BROKEN  validate_verification.py: spec-driven layout {desc} - applied={applied} "
                      f"exit {code}: {out.strip()[:300]}")

    if shipped("validate_tasks"):
        approval = '**Approved**: 2026-10-25 - user: "Aprovado, pode seguir."\n'
        for desc, spec, tasks, argv, want_code, want_frag in [
            ("--execute passes with both approvals", approval, approval, ["--execute"], 0, ""),
            ("--execute fails with the spec unapproved", "", approval, ["--execute"], 1, "spec.md has no"),
            ("--execute fails with the tasks unapproved", approval, "**Status**: Approved\n", ["--execute"], 1,
             "tasks.md has no"),
            ("--execute fails a Build line red before the first slice", approval, approval, ["--execute"], 1,
             "Build is red before the first slice: `exit 3` exit 3"),
            ("a Build line red before approval is not run", "", "", [], 0, "0 error"),
            ("before approval the tasks are validated without one", "", "", [], 0, ""),
            ("a run proof with no Run line fails", "", "", [], 1, "no `Run unit: <command>` line defines it"),
            ("a run proof with no expected line fails", "", "", [], 1, "names no line after `|`"),
            ("a tasks.md with no Run line fails", "", "", [], 1, "no `Run <name>: <command>` line"),
            ("a tasks.md with no Checks section is accepted", "", "", [], 0, "0 error"),
            ("an old tasks.md with a Mutations line is accepted", "", "", [], 0, "0 error"),
            ("a slice with no IDs fails", "", "", [], 1, "S1: names no requirement ID"),
            ("a tasks.md with no slice fails", "", "", [], 1, "no slices"),
            ("a tasks.md with no Slice gate line fails", "", "", [], 1, "no `Slice gate:` line"),
            ("a requirement no slice closes fails", "", "", [], 1, "BILL-01: no slice closes it"),
            ("a slice closing an ID the spec lacks fails", "", "", [], 1, "S1: closes BILL-02, which no criterion"),
            ("an old tasks.md with ### S1 and Closes is accepted", "", "", [], 0, "0 error"),
            ("a Must never row with no mechanism in design.md fails", "", "", [], 1, "Must never N1: design.md names no mechanism"),
            ("a Must never row with its mechanism in design.md passes", "", "", [], 0, "0 error"),
            ("review: a design with no Reviewed line fails", "", "", [], 1, "no `**Reviewed**:` line"),
            ("review: a plan reviewer still dispatched fails", "", "", [], 1, "`dispatched`"),
            ("review: a finding left open fails", "", "", [], 1, "R1 is open"),
            ("review: a finding escalated with no user's words fails", "", "", [], 1, "escalated with no answer"),
            ("review: a finding contested with no file fails", "", "", [], 1, "contested with no file"),
            ("review: a review written by the author fails", "", "", [], 1, "not an independent sub-agent"),
            ("review: every finding resolved passes", "", "", [], 0, "0 error"),
            ("review: not run with a reason warns", "", "", [], 0, "did not run"),
            ("review: no Reviewed line when a capture binds passes", "", "", [], 0, "0 error"),
        ]:
            root = tempfile.mkdtemp(prefix="tasks-")
            fdir = os.path.join(root, ".specs", "features", FEATURE)
            os.makedirs(fdir)
            tasks_md = TASKS.replace("{approval}", tasks)
            if "no Run line" in desc:
                tasks_md = tasks_md.replace("Run unit: `npx vitest run src/billing --reporter=verbose`\n", "")
            elif "no expected line" in desc:
                tasks_md = tasks_md.replace(" | ✓ billing > suspends on a failed charge", "")
            elif "no Run line" in desc and "tasks.md" in desc:
                tasks_md = tasks_md.split("## Checks")[0].replace("Run unit: `npx vitest run src/billing --reporter=verbose`\n", "")
            elif "no Checks section" in desc:
                tasks_md = tasks_md.split("## Checks")[0]
            elif "Mutations" in desc:
                tasks_md = tasks_md.replace("**Build**:", "**Mutations**: 3\n**Build**:")
            elif "no slice fails" in desc:
                tasks_md = tasks_md.replace("- [ ] **S1** Suspend on a failed charge - BILL-02\n", "")
            elif "no IDs" in desc:
                tasks_md = tasks_md.replace(" - BILL-02\n", "\n")
            elif "no Slice gate" in desc:
                tasks_md = tasks_md.replace("**Slice gate**: `npx vitest run src/billing`\n", "")
            elif "old tasks.md" in desc:
                tasks_md = tasks_md.replace("- [ ] **S1** Suspend on a failed charge - BILL-02\n",
                                            "### S1: Suspend on a failed charge\n\n**Closes**: BILL-02\n")
            elif "Build line red" in desc:
                tasks_md = tasks_md.replace("**Build**: `exit 0`", "**Build**: `exit 3`")
            crit = ""
            if "no slice closes" in desc:
                crit = ("\n## User Stories\n\n**Acceptance Criteria**:\n\n1. **BILL-01** WHEN a charge fails THEN the "
                        "system SHALL suspend\n2. **BILL-02** WHEN it is paid THEN the system SHALL resume\n")
            elif "the spec lacks" in desc:
                crit = "\n## User Stories\n\n**Acceptance Criteria**:\n\n1. **BILL-01** WHEN a charge fails THEN the system SHALL suspend\n"
            if "Must never row" in desc:
                crit += ("\n## Must never\n\n| # | Must never | Criterion |\n| --- | --- | --- |\n"
                         "| N1 | An account stays active after a failed charge | BILL-02 |\n")
                mech = "| N1 | the charge handler suspends in the same transaction |\n" if "passes" in desc else ""
                write_artifact(os.path.join(fdir, "design.md"), "# Billing Design\n\n**Reviewed**: review.md\n\n"
                               "## Must never\n\n| # | Mechanism |\n"
                               "| --- | --- |\n" + mech + "\n## Risks & Concerns\n\nNone found\n")
                write_artifact(os.path.join(fdir, "review.md"), "# Billing Plan Review\n\n**Reviewer**: independent "
                               "sub-agent (author != reviewer)\n\n## Findings\n\nNone - read every cited path\n")
            if desc.startswith("review:"):
                mark = {"no Reviewed": "", "dispatched": "**Reviewed**: dispatched\n",
                        "not run": "**Reviewed**: not run - no sub-agent in this harness\n"}
                line = next((v for k, v in mark.items() if k in desc), "**Reviewed**: review.md\n")
                write_artifact(os.path.join(fdir, "design.md"), "# Billing Design\n\n" + line + "\n## Components\n")
                res = {"left open": "", "no user's": "escalated - the user decides",
                       "contested with no file": "contested - intentional",
                       "resolved": "fixed - design.md Components names the retry queue"}
                resolution = next((v for k, v in res.items() if k in desc), "fixed - design.md Components")
                who = "the author" if "by the author" in desc else "independent sub-agent (author != reviewer)"
                write_artifact(os.path.join(fdir, "review.md"),
                               f"# Billing Plan Review\n\n**Reviewer**: {who}\n\n## What this builds\n\nx\n\n## Findings\n\n"
                               "| ID | Severity | Where | Finding | Evidence | Smallest fix | Resolution |\n"
                               "| --- | --- | --- | --- | --- | --- | --- |\n"
                               f"| R1 | Major | design.md Components | no retry on a failed charge | src/billing.ts:42 | add one | {resolution} |\n")
            if "capture binds" in desc:
                crit += "\n## Sources\n\n- ![card](captures/card.png) - binding - the card form\n"
            write_artifact(os.path.join(fdir, "spec.md"), "# Billing Specification\n\n" + spec + crit)
            write_artifact(os.path.join(fdir, "tasks.md"), tasks_md)
            code, out = run_script("validate_tasks.py", FEATURE, "--root", root, *argv)
            shutil.rmtree(root, ignore_errors=True)
            if code == want_code and want_frag in out:
                print(f"  ok      validate_tasks.py: {desc}")
            else:
                ok = False
                print(f"  BROKEN  validate_tasks.py: {desc} - expected exit={want_code} and {want_frag!r}, "
                      f"got exit={code}: {out.strip()[:300]}")

    # the lessons store has to survive a real round-trip on disk, not only its unit checks
    if not shipped("lessons"):
        return ok
    root = tempfile.mkdtemp(prefix="lessons-")
    try:
        steps = [
            (["--root", root, "init"], "Initialized"),
            (["--root", root, "add", "--feature", FEATURE, "--signal", "weak_test",
              "--source", "app/billing/x.rb:31", "--text", "assert the dedup path returns the row"],
             "ADDED"),
            (["--root", root, "status"], "1 total"),
            (["status", "--root", root], "1 total"),
        ]
        for argv, frag in steps:
            code, out = run_script("lessons.py", *argv)
            if code != 0 or frag.lower() not in out.lower():
                ok = False
                print(f"  BROKEN  lessons.py: round-trip step {' '.join(argv)!r} - expected {frag!r}, "
                      f"got exit={code}: {out.strip()}")
                break
        else:
            for artifact in ("lessons.json", "LESSONS.md"):
                if not os.path.isfile(os.path.join(root, ".specs", artifact)):
                    ok = False
                    print(f"  BROKEN  lessons.py: round-trip wrote no .specs/{artifact}")
                    break
            else:
                print("  ok      lessons.py: init - add - status round-trip writes both artifacts")
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # a store written before the signal was renamed reads as the new signal, and its lesson recurs
    root = tempfile.mkdtemp(prefix="lessons-")
    try:
        text = "assert the dedup path returns the row"
        old = {"schema": 1, "next_id": 2, "lessons": [{
            "id": "L-001", "key": "surviving_mutant::" + text, "text": text, "signal": "surviving_mutant",
            "scope": "", "status": "candidate", "features": ["older"], "recurrence": 1, "harmful": 0,
            "evidence": ["app/billing/x.rb:31"], "created": "2026-10-01", "last_seen": "2099-01-01"}]}
        os.makedirs(os.path.join(root, ".specs"))
        write_artifact(os.path.join(root, ".specs", "lessons.json"), json.dumps(old))
        code, out = run_script("lessons.py", "--root", root, "add", "--feature", FEATURE, "--signal", "weak_test",
                               "--source", "app/billing/x.rb:31", "--text", text)
        stored = read_artifact(os.path.join(root, ".specs", "lessons.json"))
        if code == 0 and "UPDATED L-001" in out and "surviving_mutant" not in stored:
            print("  ok      lessons.py: a surviving_mutant lesson loads as weak_test and recurs")
        else:
            ok = False
            print(f"  BROKEN  lessons.py: surviving_mutant migration - exit={code}: {out.strip()}")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return ok


# A test runner nothing has to install: prints each argument after the exit code as a line,
# logs that it ran, and exits with that code. `{esc}` stands for the escape byte of a colour code.
RUNNER = ('import sys\n'
          'open("ran.log", "a").write(" ".join(sys.argv[1:]) + "\\n")\n'
          'for line in sys.argv[2:]:\n'
          '    print(line.replace("{esc}", "\\x1b"))\n'
          'sys.exit(int(sys.argv[1]))\n')


def proofs_md(runs, proofs, build="none - fixture", head=""):
    text = f"# Billing checks\n\n{head}Build: {build}\n"
    text += "".join(f"Run {name}: `{cmd}`\n" for name, cmd in runs.items())
    text += "\n## Checks\n\n"
    return text + "".join(f"**C{i}** - claim {i} (AC {i})\nProof: {p}\n\n" for i, p in enumerate(proofs, 1))


def result_rows(text):
    """{first cell: result cell} of proofs.md's table."""
    rows = {}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("| ") and len(cells) == 3 and cells[0] not in ("Check", "---"):
            rows[cells[0]] = cells[2]
    return rows


SPEC = """# Billing Specification

{approval}
## Problem Statement

A failed charge leaves the account active.

## Out of Scope

| Feature | Reason |
| --- | --- |
| Dunning emails | Another feature |

## Must never

| # | Must never | Criterion |
| --- | --- | --- |
| N1 | An account stays active after a failed charge | BILL-01 |

## External behavior

| Behavior relied on | Verified by | Evidence |
| --- | --- | --- |
| The provider retries a failed webhook | doc | https://example.com/webhooks#retries |

## Assumptions & Open Questions

| Assumption / decision | Chosen default | Rationale | Confirmed? |
| --- | --- | --- | --- |
| Replayed delivery | Suspend once | The provider retries | {confirmed} |

**Open questions:** {open}

## Answers

{answers}

## User Stories

### P1: Suspend on a failed charge

**Acceptance Criteria**:

1. **BILL-01** WHEN a charge fails THEN the system SHALL suspend the subscription
"""


def run_proof_reuse():
    """validate_verification.py: proofs hold across commits that touch only the report, not across
    code, spec.md or tasks.md, nor from a commit HEAD does not descend from. The project sits in a
    subfolder of its repo, as in a monorepo."""
    import shutil
    repo = tempfile.mkdtemp(prefix="reuse-")
    root = os.path.join(repo, "packages", "api")
    fdir = os.path.join(root, ".specs", "features", FEATURE)
    os.makedirs(fdir)
    os.makedirs(os.path.join(root, "src"))
    os.makedirs(os.path.join(repo, "web"))
    git = lambda *a: subprocess.run(["git", *a], cwd=repo, capture_output=True, encoding="utf-8")
    git("init", "-q"); git("config", "user.email", "t@t"); git("config", "user.name", "t")
    files = {"report": os.path.join(fdir, "verification.md"), "tasks": os.path.join(fdir, "tasks.md"),
             "spec": os.path.join(fdir, "spec.md"), "code": os.path.join(root, "src", "billing.ts"),
             "other package": os.path.join(repo, "web", "app.ts")}
    for path in files.values():
        write_artifact(path, "v1\n")
    git("add", "-A"); git("commit", "-qm", "proofs")
    base = git("rev-parse", "--short", "HEAD").stdout.strip()
    ok = True
    try:
        spec = importlib.util.spec_from_file_location("vv_reuse", os.path.join(HERE, "validate_verification.py"))
        vv = importlib.util.module_from_spec(spec); sys.path.insert(0, HERE); spec.loader.exec_module(vv)
        cases = [("a commit of the report only keeps the proofs", "report", None),
                 ("a commit to tasks.md owes a rerun", "tasks", "tasks.md"),
                 ("a commit to spec.md owes a rerun", "spec", "spec.md"),
                 ("a code commit owes a rerun", "code", "src/billing.ts"),
                 ("a commit in another package owes a rerun", "other package", "../web/app.ts"),
                 ("proofs from another branch do not hold", "side", "not an ancestor")]
        for desc, what, want in cases:
            git("checkout", "-q", "--detach", base)
            sha = base
            if what == "side":
                write_artifact(files["code"], "side\n"); git("commit", "-qam", "side")
                sha = git("rev-parse", "--short", "HEAD").stdout.strip()
                git("checkout", "-q", "--detach", base)
                write_artifact(files["report"], "v2\n"); git("commit", "-qam", "report")
            else:
                write_artifact(files[what], "v2\n"); git("commit", "-qam", what)
            got = vv._proofs_stale(root, fdir, sha)
            if (got is None) if want is None else (got is not None and want in got):
                print(f"  ok      validate_verification.py: {desc}")
            else:
                ok = False
                print(f"  BROKEN  validate_verification.py: {desc} - expected {want!r}, got {got!r}")
    finally:
        shutil.rmtree(repo, ignore_errors=True)
    return ok


def run_verifier_history():
    """validate_verification.py: a second Verifier shows in verification.md's history as a second
    `**Proofs**` commit, and is warned about; fixes that keep the Verifier's line are not."""
    import shutil
    root = tempfile.mkdtemp(prefix="verifiers-")
    fdir = os.path.join(root, ".specs", "features", FEATURE)
    os.makedirs(fdir)
    git = lambda *a: subprocess.run(["git", *a], cwd=root, capture_output=True, text=True)
    git("init", "-q"); git("config", "user.email", "t@t"); git("config", "user.name", "t")
    report = "# F verification\n\n**Verdict**: FAIL\n**Proofs**: `proofs.md` at {sha}\n\n## Findings\n\n{body}\n"
    path = os.path.join(fdir, "verification.md")
    ok = True
    try:
        for i, (sha, body) in enumerate([("aaaa111", "None - first"), ("aaaa111", 'None - closed by a fix, user: "Á vista, não"')]):
            write_artifact(path, report.format(sha=sha, body=body))
            git("add", "-A"); git("commit", "-qm", f"r{i}")
        spec = importlib.util.spec_from_file_location("vv", os.path.join(HERE, "validate_verification.py"))
        vv = importlib.util.module_from_spec(spec); sys.path.insert(0, HERE); spec.loader.exec_module(vv)
        one = vv._verifiers_run(root, fdir)
        write_artifact(path, report.format(sha="bbbb222", body="None - a second Verifier"))
        git("add", "-A"); git("commit", "-qm", "r2")
        two = vv._verifiers_run(root, fdir)
        for desc, got, want in [("one Verifier, its report fixed twice, counts once (a non-ASCII report reads on Windows too)", one, ["aaaa111"]),
                                ("a second Verifier's report counts twice", two, ["aaaa111", "bbbb222"])]:
            if got == want:
                print(f"  ok      validate_verification.py: {desc}")
            else:
                ok = False
                print(f"  BROKEN  validate_verification.py: {desc} - expected {want}, got {got}")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return ok


def run_spec_tooling():
    """validate_spec.py: replies quoted with what carries them, and no Confirmed n row left unasked."""
    root = tempfile.mkdtemp(prefix="spec-")
    fdir = os.path.join(root, ".specs", "features", FEATURE)
    os.makedirs(fdir)
    quoted = '- Q1 replayed delivery: "Suspend once; a replay changes nothing." - criteria BILL-01'
    approved = '**Approved**: 2026-01-02 - user: "ok"\n'
    cases = [
        ("a clean spec passes", dict(approval="", confirmed="y", open="none", answers=quoted), 0, "0 error"),
        ("no Answers section", dict(approval="", confirmed="y", open="none", answers=quoted), 1, "## Answers", True),
        ("an Answers line that paraphrases instead of quoting",
         dict(approval="", confirmed="y", open="none", answers="- Q1 replayed delivery: suspend once - criteria BILL-01"), 1, "no quoted reply"),
        ("an Answers line that names nothing carrying it",
         dict(approval="", confirmed="y", open="none", answers='- Q1 replayed delivery: "Suspend once."'), 1, "names nothing that carries it"),
        ("an n row while Open questions reads none",
         dict(approval="", confirmed="n", open="none", answers=quoted), 1, "name it there and ask it"),
        ("an n row named on Open questions before the approval passes",
         dict(approval="", confirmed="n", open="replayed delivery - suspend once?", answers=quoted), 0, "0 error"),
        ("an n row after the approval",
         dict(approval=approved, confirmed="n", open="replayed delivery - suspend once?", answers=quoted), 1, "never asked"),
        ("no question asked, yet a row is Confirmed y",
         dict(approval="", confirmed="y", open="none", answers="- none - no question was asked"), 1, "Confirmed y and ## Answers quotes no reply"),
        ("a criterion that does not start with its ID",
         dict(approval="", confirmed="y", open="none", answers=quoted), 1, "does not start with its requirement ID", "noid"),
        ("a Must never row citing no requirement",
         dict(approval="", confirmed="y", open="none", answers=quoted), 1, "cites no requirement ID", "mn-nocrit"),
        ("a Must never row citing an ID the spec lacks",
         dict(approval="", confirmed="y", open="none", answers=quoted), 1, "which no criterion starts with", "mn-badid"),
        ("an empty Must never with no user quote",
         dict(approval="", confirmed="y", open="none", answers=quoted), 1, "Must never has no rows", "mn-empty"),
        ("an empty Must never the user cleared passes",
         dict(approval="", confirmed="y", open="none", answers=quoted), 0, "0 error", "mn-none"),
        ("an External behavior row verified by a hunch",
         dict(approval="", confirmed="y", open="none", answers=quoted), 1, "Verified by is", "eb-bad"),
        ("an assumed External behavior with no blocks question",
         dict(approval="", confirmed="y", open="none", answers=quoted), 1, "no open question is marked `blocks`", "eb-assumed"),
        ("an empty External behavior with no reason",
         dict(approval="", confirmed="y", open="none", answers=quoted), 1, "External behavior has no rows", "eb-empty"),
        ("External behavior: None with a reason passes",
         dict(approval="", confirmed="y", open="none", answers=quoted), 0, "0 error", "eb-none"),
    ]
    ok = True
    try:
        for desc, fields, want_code, want_msg, *drop in cases:
            text = SPEC.format(**fields)
            MN = "| N1 | An account stays active after a failed charge | BILL-01 |\n"
            EB = "| The provider retries a failed webhook | doc | https://example.com/webhooks#retries |\n"
            edits = {"mn-nocrit": (MN, MN.replace("BILL-01", "always")),
                     "mn-badid": (MN, MN.replace("BILL-01", "BILL-09")),
                     "mn-empty": (MN, ""),
                     "mn-none": (MN, "\nNone - user: \"Nada pode dar errado aqui.\"\n"),
                     "eb-bad": (EB, EB.replace("| doc |", "| pretty sure |")),
                     "eb-assumed": (EB, EB.replace("| doc |", "| assumed |")),
                     "eb-empty": (EB, ""),
                     "eb-none": (EB, "\nNone - no third party is called\n")}
            if drop and drop[0] in edits:
                old, new = edits[drop[0]]
                text = text.replace(old, new, 1)
            elif drop == ["noid"]:
                text = text.replace("**BILL-01** ", "", 1)
            elif drop:
                text = text.replace("## Answers\n", "", 1)
            write_artifact(os.path.join(fdir, "spec.md"), text)
            code, out = run_script("validate_spec.py", FEATURE, "--root", root)
            if code == want_code and want_msg in out:
                print(f"  ok      validate_spec.py: {desc}")
            else:
                ok = False
                print(f"  BROKEN  validate_spec.py: {desc} - expected exit={want_code} and {want_msg!r}, got {code}")
                print("          " + out.strip().replace("\n", "\n          "))
        write_artifact(os.path.join(fdir, "spec.md"),
                       SPEC.format(approval=approved, confirmed="n", open="none", answers=quoted))
        write_artifact(os.path.join(fdir, "tasks.md"), TASKS.format(approval=approved))
        code, out = run_script("validate_tasks.py", FEATURE, "--root", root, "--execute")
        if code == 1 and "never asked" in out:
            print("  ok      validate_tasks.py --execute: an n row left in an approved spec")
        else:
            ok = False
            print(f"  BROKEN  validate_tasks.py --execute: an n row left in an approved spec - got {code}")
            print("          " + out.strip().replace("\n", "\n          "))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return ok


def run_proofs_tooling():
    """check_proofs.py runs the project's own commands, so it is checked with a fake runner: a
    group runs once, each check reads its line from the group's output, and a line that is not
    there is never a pass."""
    root = tempfile.mkdtemp(prefix="proofs-")
    fdir = os.path.join(root, ".specs", "features", FEATURE)
    os.makedirs(fdir)
    write_artifact(os.path.join(root, "runner.py"), RUNNER)
    r = '"' + sys.executable.replace("\\", "/") + '" runner.py'
    unit = {"unit": f'{r} 0 "PASS billing suspends on a failed charge (3 ms)" "PASS billing keeps a paid account"'}
    cases = [
        ("a group runs once and each check reads its line",
         proofs_md(unit, ["run unit | PASS suspends", "run unit | PASS keeps a paid account"]),
         0, {"C1": "pass", "C2": "pass"}, 1),
        ("a line the group never printed is no test ran",
         proofs_md(unit, ["run unit | PASS renamed test"]), 1, {"C1": "**no test ran**"}, None),
        ("a failed group: its passing line passes, the missing one fails, the group gets a fail row",
         proofs_md({"unit": f'{r} 1 "PASS billing suspends" "FAIL billing keeps a paid account"'},
                   ["run unit | PASS suspends", "run unit | PASS keeps a paid account"]),
         1, {"C1": "pass", "C2": "**fail**", "Run unit": "**fail** - exit 1"}, None),
        ("a proof naming a group no Run line defines",
         proofs_md(unit, ["run unit | PASS suspends", "run e2e | PASS checkout"]),
         1, {"C2": "**no such run**"}, None),
        ("a lone proof is judged by its exit code",
         proofs_md({}, [f"`{r} 0 ok`", f"`{r} 3 boom`"]), 1, {"C1": "pass", "C2": "**fail**"}, None),
        ("a lone proof two checks name runs once",
         proofs_md({}, [f"`{r} 0 ok`", f"`{r} 0 ok`"]), 0, {"C1": "pass", "C2": "pass"}, 1),
        ("a coloured line still matches",
         proofs_md({"unit": f'{r} 0 "{{esc}}[32mPASS{{esc}}[0m billing suspends"'}, ["run unit | PASS billing suspends"]),
         0, {"C1": "pass"}, None),
        ("the expected words must come in order",
         proofs_md(unit, ["run unit | PASS suspends charge", "run unit | charge suspends PASS"]),
         1, {"C1": "pass", "C2": "**no test ran**"}, None),
        ("a POSIX shell proof runs as written, on Windows through Git Bash",
         proofs_md({}, ["`printf a | tr a b | grep -q b`"]), 0, {"C1": "pass"}, None),
        ("a command that fails before a pipe fails the proof (pipefail)",
         proofs_md({}, [f"`{r} 3 boom | cat`"]), 1, {"C1": "**fail**"}, None),
        ("a failing build command is a fail row",
         proofs_md(unit, ["run unit | PASS suspends"], build=f'`{r} 2 "error: 2 offenses"`'),
         1, {"C1": "pass", "Build": "**fail** - error: 2 offenses"}, None),
        ("an old checks.md with a Mutations line still runs",
         proofs_md(unit, ["run unit | PASS suspends"], head="Mutations: 3\n"), 0, {"C1": "pass"}, None),
    ]
    ok = True
    try:
        for desc, checks, want_code, want_rows, want_runs in cases:
            write_artifact(os.path.join(fdir, "checks.md"), checks)
            log = os.path.join(root, "ran.log")
            if os.path.exists(log):
                os.remove(log)
            code, out = run_script("check_proofs.py", FEATURE, "--root", root)
            written = read_artifact(os.path.join(fdir, "proofs.md"))
            rows = result_rows(written)
            runs = len(read_artifact(log).splitlines())
            if (code == want_code and all(rows.get(k, "").startswith(v) for k, v in want_rows.items())
                    and (want_runs is None or runs == want_runs) and "## Output" in written):
                print(f"  ok      check_proofs.py: {desc}")
            else:
                ok = False
                print(f"  BROKEN  check_proofs.py: {desc} - expected exit={want_code}, rows {want_rows}"
                      f"{'' if want_runs is None else f', {want_runs} run(s)'}; got exit={code}, {runs} run(s)")
                print("          " + (out + written).strip().replace("\n", "\n          "))
        # With no bash, a pipe is refused - its exit code would be the last command's - and the rest runs.
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        spec = importlib.util.spec_from_file_location("check_proofs", os.path.join(HERE, "check_proofs.py"))
        cp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cp)
        piped = cp.run(root, f"{r} 3 boom | {r} 0 ok", None)
        quoted = cp.run(root, f'{r} 0 "a|b"', None)
        if piped[0] != 0 and "refused" in piped[1] and quoted[0] == 0:
            print("  ok      check_proofs.py: with no bash a pipe is refused, a quoted | runs")
        else:
            ok = False
            print(f"  BROKEN  check_proofs.py: with no bash - got piped={piped}, quoted={quoted}")
        spec_of = lambda ids: ("# Billing Specification\n\n## User Stories\n\n**Acceptance Criteria**:\n\n"
                               + "".join(f"{n}. **{i}** WHEN x THEN the system SHALL y\n" for n, i in enumerate(ids, 1)))
        lone_check = f"\n## Checks\n\n**C1** - the picture of the paid state (BILL-02)\nProof: `{r} 0 ok`\n"
        req_cases = [
            ("a requirement a passing test names passes; one no test names fails",
             ["BILL-01", "BILL-02"], {"unit": f'{r} 0 "PASS BILL-01 suspends on a failed charge"'}, "",
             1, {"BILL-01": "pass", "BILL-02": "**no test names it**"}),
            ("a requirement named only on a skipped line fails",
             ["BILL-01"], {"unit": f'{r} 0 "SKIPPED BILL-01 suspends" "PASS billing keeps a paid account"'}, "",
             1, {"BILL-01": "**no test names it**"}),
            ("BILL-1 is not BILL-10",
             ["BILL-1"], {"unit": f'{r} 0 "PASS BILL-10 suspends"'}, "", 1, {"BILL-1": "**no test names it**"}),
            ("a requirement named only in a red run fails",
             ["BILL-01"], {"unit": f'{r} 1 "FAIL BILL-01 suspends"'}, "", 1, {"BILL-01": "**fail** - its run is red"}),
            ("a check that names a requirement covers it",
             ["BILL-01", "BILL-02"], {"unit": f'{r} 0 "PASS BILL-01 suspends"'}, lone_check,
             0, {"BILL-01": "pass", "BILL-02": "pass", "C1": "pass"}),
        ]
        for desc, ids, runs_, extra, want_code, want_rows in req_cases:
            write_artifact(os.path.join(fdir, "spec.md"), spec_of(ids))
            body = "# Billing tasks\n\nBuild: none - fixture\n" + "".join(f"Run {n}: `{c}`\n" for n, c in runs_.items()) + extra
            write_artifact(os.path.join(fdir, "checks.md"), body)
            code, out = run_script("check_proofs.py", FEATURE, "--root", root)
            rows = result_rows(read_artifact(os.path.join(fdir, "proofs.md")))
            if code == want_code and all(rows.get(k, "").startswith(v) for k, v in want_rows.items()):
                print(f"  ok      check_proofs.py: {desc}")
            else:
                ok = False
                print(f"  BROKEN  check_proofs.py: {desc} - expected exit={want_code}, rows {want_rows}; got exit={code}, {rows}")
        # A screen row that diverges passes only when it quotes the user accepting what differs.
        os.makedirs(os.path.join(fdir, "captures"), exist_ok=True)
        for n in ("a", "b"):
            write_artifact(os.path.join(fdir, "captures", f"{n}.running.png"), "png")
        write_artifact(os.path.join(fdir, "screens.md"),
                       "# Billing screens\n\n**Round**: 2\n\n| Screen | Compared with | Verdict | Finding |\n| --- | --- | --- | --- |\n"
                       '| `captures/a.running.png` | a.png | diverges | button left-aligned - user: "aceito como está" |\n'
                       "| `captures/b.running.png` | b.png | diverges | nav wraps |\n")
        write_artifact(os.path.join(fdir, "checks.md"), "# Billing tasks\n\nBuild: none - fixture\n\n## Checks\n\n"
                       "**C1** - the picture a\nProof: browser captures/a.running.png\n\n"
                       "**C2** - the picture b\nProof: browser captures/b.running.png\n")
        code, out = run_script("check_proofs.py", FEATURE, "--root", root)
        rows = result_rows(read_artifact(os.path.join(fdir, "proofs.md")))
        if code == 1 and rows.get("C1", "").startswith("pass") and not rows.get("C2", "").startswith("pass"):
            print("  ok      check_proofs.py: a diverging screen the user accepted passes; one nobody accepted fails")
        else:
            ok = False
            print(f"  BROKEN  check_proofs.py: a screen the user accepted - got exit={code}, {rows}")
        os.remove(os.path.join(fdir, "spec.md"))
        code, out = run_script("check_proofs.py", FEATURE, "--root", root, "--mutations", "spec.json")
        if code == 2:
            print("  ok      check_proofs.py: --mutations is gone and exits 2")
        else:
            ok = False
            print(f"  BROKEN  check_proofs.py: --mutations - expected exit=2, got {code}: {out.strip()[:200]}")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return ok


def main(argv=None):
    verbose = "-v" in (argv or sys.argv[1:])
    if not os.path.isdir(FIXTURES):
        print(f"selftest: fixtures directory missing: {FIXTURES}", file=sys.stderr)
        return 1

    base = scaffold()
    print("baseline - a clean artifact set must pass every gate")
    baseline_ok = True
    for validator in [v for v in ("validate_plan", "validate_checks", "validate_verification") if shipped(v)]:
        code, out = run(validator, base)
        if code != 0:
            baseline_ok = False
            print(f"  BROKEN  {validator} exit={code}")
            print("          " + out.strip().replace("\n", "\n          "))
        else:
            print(f"  ok      {validator}")
    shutil.rmtree(base)

    print("\ngate mutants - every mutant must be killed")
    killed = survived = 0
    for validator, artifact, desc, mutate, want_code, want_msg in CASES:
        if not shipped(validator):
            continue
        root = scaffold()
        path = os.path.join(root, ".specs", "features", FEATURE, artifact)
        with open(path, encoding="utf-8") as f:
            original = f.read()
        mutated = mutate(original)
        if mutated == original:
            survived += 1
            print(f"  VACUOUS {validator}: {desc} - the mutation did not apply, so the case proves nothing")
            shutil.rmtree(root)
            continue
        with open(path, "w", encoding="utf-8") as f:
            f.write(mutated)
        code, out = run(validator, root)
        if code == want_code and want_msg in out:
            killed += 1
            if verbose:
                print(f"  killed  {validator}: {desc}")
        else:
            survived += 1
            print(f"  SURVIVED {validator}: {desc}")
            print(f"           expected exit={want_code} and {want_msg!r}, got exit={code}")
            print("           " + out.strip().replace("\n", "\n           "))
        shutil.rmtree(root)

    for validator, desc, edits, want_code, want_msg in MULTI_CASES:
        if not shipped(validator):
            continue
        root = scaffold()
        applied = True
        for artifact, edit in edits.items():
            path = os.path.join(root, ".specs", "features", FEATURE, artifact)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            original = read_artifact(path)
            mutated = edit(original)
            if mutated == original:
                applied = False
            write_artifact(path, mutated)
        if not applied:
            survived += 1
            print(f"  VACUOUS {validator}: {desc} - an edit did not apply, so the case proves nothing")
            shutil.rmtree(root)
            continue
        code, out = run(validator, root)
        if code == want_code and want_msg in out:
            killed += 1
            if verbose:
                print(f"  killed  {validator}: {desc}")
        else:
            survived += 1
            print(f"  SURVIVED {validator}: {desc}")
            print(f"           expected exit={want_code} and {want_msg!r}, got exit={code}")
            print("           " + out.strip().replace("\n", "\n           "))
        shutil.rmtree(root)

    if not verbose and survived == 0:
        print(f"  all {killed} killed (-v to list them)")

    print("\nnegative controls - a gate must not fire where nothing is owed")
    controls_ok = True
    for validator, desc, edits, *absent in NEGATIVE_CONTROLS:
        if not shipped(validator):
            continue
        root = scaffold()
        for artifact, edit in edits.items():
            path = os.path.join(root, ".specs", "features", FEATURE, artifact)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            original = read_artifact(path)
            mutated = edit(original)
            if mutated == original:
                controls_ok = False
                print(f"  VACUOUS {validator}: {desc} - the edit to {artifact} did not apply")
            write_artifact(path, mutated)
        code, out = run(validator, root)
        if code == 0 and not any(a in out for a in absent):
            print(f"  ok      {validator}: {desc}")
        else:
            controls_ok = False
            print(f"  FIRED   {validator}: {desc} - expected exit=0 with no {absent!r}, got {code}")
            print("          " + out.strip().replace("\n", "\n          "))
        shutil.rmtree(root)

    tooling = [run_tooling()]
    if shipped("validate_verification"):
        tooling.append(run_proof_reuse())
    if shipped("check_proofs"):
        tooling.append(run_proofs_tooling())
    if shipped("validate_spec"):
        tooling.append(run_spec_tooling())
    if shipped("validate_verification"):
        tooling.append(run_verifier_history())
    tooling_ok = all(tooling)

    print(f"\nselftest: {killed} killed, {survived} survived, "
          f"controls {'ok' if controls_ok else 'BROKEN'}, "
          f"tooling {'ok' if tooling_ok else 'BROKEN'}, "
          f"baseline {'clean' if baseline_ok else 'BROKEN'}")
    return 0 if (survived == 0 and baseline_ok and controls_ok and tooling_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
