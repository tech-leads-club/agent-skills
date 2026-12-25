# Design: Read the Plan Cold

One fresh sub-agent reads the plan before Tasks is written. It never saw the conversation. The author holds the chat, so what the chat settled reads as written even when the files never say it. A reader without the chat finds that gap, the path that is not there and the decision nobody made.

A second read in the author's context is not this review: it reapplies the thinking that made the gap.

**When:** the feature has a `design.md`, the design is complete, and Tasks has not started. A feature with no design.md skips it, and so does one whose spec `## Sources` binds a capture: the screens sub-agent holds that feature to its design, and on screens this review cost more and found nothing the score moved on.

## The Round

1. Write `**Reviewed**: dispatched` under the title of design.md, then dispatch one fresh sub-agent with the brief below. A session that finds `dispatched` waits for `review.md`; it never sends a second reviewer.
2. Resolve every finding in one pass, in the main window, by the rules below.
3. Write `**Reviewed**: review.md`. Escalations reach the user together, once, before the tasks are presented.
4. `validate_tasks.py` refuses the tasks while a finding is open.

There is one round and no second reviewer. **No sub-agent, or it fails twice:** write `**Reviewed**: not run - <what failed>` and go on; the gate warns.

## What the Reviewer Receives

- `spec.md`, `context.md` when it exists, and `design.md`.
- The `## Decisions` section of `.specs/STATE.md`.
- Read-only access to the repository.
- The brief below, word for word, with the feature's path.

Never the conversation, the author's notes or the Handoff.

## The Brief

```
You review a plan before anyone builds it. You did not see the conversation behind it.
Read only the files you were given and the repository. Fix nothing.
Your only write is .specs/features/<feature>/review.md, in the shape below.

1. Paraphrase first, 2 to 5 sentences each: "What this builds" and "How the system works today,
   per these files". A part you cannot paraphrase is a Blocker. Do not smooth over a gap.

2. Then look for, in this order:
   a. The plan contradicts the code, or cites a file, symbol or behaviour that is not there.
      Open every one it cites. Blocker.
   b. A failure it opens and nothing handles: input bounds, partial failure, retries and
      duplicates, concurrency and ordering, a state change between two steps, auth, a failing
      third party. A spec `## Must never` row whose design mechanism would not prevent it.
      Major; Blocker when it loses data or money.
   c. A decision left to whoever writes the code: a schema, a signature, an error strategy,
      where a rule runs. Major.
   d. It contradicts a criterion, a quoted answer in spec.md `## Answers`, or an active AD-NNN.
      Blocker.
   e. It builds what the code already has, or what no criterion needs. Search first. Major.

3. Report Blocker and Major only: no style, no praise, no questions. Each finding names where
   (spec.md or design.md, then the heading - the earliest file: a gap in the spec is never a
   design fix), its evidence (file:line, or the plan's file and heading) and the smallest change
   that closes it. A finding you cannot evidence is not reported. Leave Resolution empty.

Write review.md:

# <Feature> Plan Review

**Reviewer**: independent sub-agent (author != reviewer)

## What this builds
<paraphrase>

## How the system works today, per these files
<paraphrase>

## Findings

| ID | Severity | Where | Finding | Evidence | Smallest fix | Resolution |
| --- | --- | --- | --- | --- | --- | --- |
| R1 | Blocker or Major | <spec.md or design.md, then the heading> | <the gap> | <file:line> | <change> | |

With no finding, write `None - <one line on what you probed>` under ## Findings.
Then reply with one line: the path and the count of Blockers and Majors.
```

## Resolution

Each finding gets one, written in its row:

| Resolution | When                                                                    | Form                                                 |
| ---------- | ----------------------------------------------------------------------- | ---------------------------------------------------- |
| fixed      | The finding holds                                                       | `fixed - <what changed, where>`                      |
| contested  | It is wrong, and a file the reviewer could read shows it                | `contested - <file:line, or a file and its heading>` |
| escalated  | Only the user can settle it: scope, product behaviour, a binding source | `escalated - user: "<their words>"`                  |

- You wrote the plan: wanting to contest is not evidence, and "intentional" is not either. With no file to cite, fix it or escalate it.
- A fact the user gave in the chat and the files lack is a fix: write it in the spec in their words.
- Fix by deleting before adding. A fix that adds a component, a flag or a dependency is escalated.
- A finding whose fix changes `spec.md` changes what the user approved: it goes to the user with the escalations, and the spec's `**Approved**:` line is written again with their words.
