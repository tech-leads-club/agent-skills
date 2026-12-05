# The ticket

A ticket holds what stays true after the merge: the problem, the criteria, the limits and the decisions. It leaves out what changes on the way: the plan, the steps, the file list, the status.

## Levels

| Level             | Contains                    | For                                                                   |
| ----------------- | --------------------------- | --------------------------------------------------------------------- |
| 0 Intent          | Problem, Criteria, Limits   | Someone who can ask the requester                                     |
| 1 Decided         | Level 0 + Decisions, quoted | Someone who cannot reach the conversation that produced the decisions |
| 2 Ready for agent | Level 1 + Where to look     | An agent alone, or anyone with no one to ask                          |

The rule behind the levels: what cannot be asked must be written. Too thin for someone who cannot ask, and they guess. Too thick for someone who can, and the ticket becomes a copied spec that is wrong in a week.

## Template

Write the ticket in the person's language, with the domain terms the project's glossary uses (CONTEXT.md, AGENTS.md). The headings may be translated (the checker accepts English and Portuguese). Separate tickets with a line holding only `---`.

```markdown
# T1 · Outcome in the user's terms

**Source:** https://github.com/acme/erp/blob/a1b2c3d/docs/stock-map.md#s1-item-warehouse-map @ a1b2c3d · confirmed by Ana (PM), 2026-12-04
**Level:** 2 Ready for agent
**Size:** ~450 lines with tests (estimate; team's usual ~420)
**Depends on:** none

## Problem

Who is affected, what changes for them, and why now. Two to five lines. When the source is a design doc, end with "Full context: <link>" and leave the long why there.

## Criteria

- [ ] T1-C1 WHEN an Administrator opens the Stock map, the system SHALL show every Item against every Warehouse with its quantity.
- [ ] T1-C2 IF a Warehouse has no Stock of an Item, THEN the system SHALL show that cell as empty, not as 0.
- [ ] T1-C3 The system SHALL list Warehouses in the order they were created.

## Limits

- Out of scope: what this ticket does not do, and where it goes instead if known.
- Must never: what would be harm if it happened (data lost, money moved twice, a message sent to the wrong person).

## Decisions

- "Warehouses appear in the order they were created." (Ana, design doc, D2)

## Where to look

- Code read at a1b2c3d.
- Hints only, level 2: entry points, the entities involved, the interface other code relies on, the third-party behavior this relies on.

## Open

- Should an empty warehouse show as a column? (blocking)
```

Field notes:

- **Source:** a link whoever opens the ticket can click, the version, and who confirmed it when someone did. A file in a repository with a remote: a permalink at the commit, pointing at the section of the slice. A document with a URL (Notion, Confluence, Google Docs): the URL, with the section anchor when there is one. A conversation or pasted text: `conversation @ 2026-12-04`, no link. The ticket links the source and copies only what the slice needs; the stamp tells whoever reads it later which version it reflects.
- **Size:** optional; the estimate from sizing, with the team reference when there is one.
- **Criteria:** EARS, one behavior per line, each with an ID `T<ticket>-C<n>` so a pull request can say which criterion a test proves. The patterns, in English or in the ticket's language:
  - Event: `WHEN <trigger>, the system SHALL <response>` (`QUANDO ..., o sistema DEVE ...`)
  - State: `WHILE <state>, the system SHALL ...` (`ENQUANTO ...`)
  - Unwanted: `IF <condition>, THEN the system SHALL ...` (`SE ..., ENTÃO o sistema DEVE ...`)
  - Optional feature: `WHERE <feature is present>, the system SHALL ...` (`ONDE ...`)
  - Always: `The system SHALL ...` (`O sistema DEVE ...`)

  Each "Must never" in Limits usually also becomes an IF...THEN criterion, so it gets a test. When the ticket joins slices, put the slice name in brackets after the ID: `T2-C4 [Errors and late answers] IF ...`. If the project already writes acceptance criteria as Given/When/Then (in AGENTS.md, for example), use that and keep the IDs. The checker accepts only EARS and Given/When/Then.

- **Depends on:** T numbers of this batch, keys of existing tickets (`ABC-12`, `#34`), or `none`.
- **Decisions:** level 1 and 2, each one quoted from the source with who and where: `- "<the source's words>" (<who>, <where>)`. Never paraphrase a decision. If no decision in the source applies to this ticket, write `- none in the source`.
- **Where to look:** level 2 only. Start with the commit of the code you read. A decision that is hard to undo and that the source never made is not a hint: it goes under Open.
- **Open:** only when something is unanswered. A ticket with a blocking line is not ready to be picked up; say so when you show it.

## Never in a ticket

- Implementation steps, a task list, or code.
- A file list (level 0 and 1), or any file path outside Where to look.
- Status, assignee, or anything that has to be kept in sync.
- A paraphrase of a decision, or a rule the source does not state.
