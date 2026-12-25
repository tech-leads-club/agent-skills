# Block, comment, doc edit and log formats

Write every visible text in the language noted in SKILL.md, but keep the section headings (`### Criteria`, `### Decisions`, `### Differences from the ticket`, `### Pending`) in English: `pr_block.py check` and the start sub-agent look for them. The example below is in English, and its links point to Linear and Notion only as examples: use the links of whatever tracker and doc the project uses.

## Delivery block

```markdown
<!-- tlc-trace:start -->
<!-- tlc-trace:sha=a1b2c3d -->
The Administrator sets a minimum for an Item in a Warehouse, and the Stock map marks the cells below it.
2 decisions, 1 changes the doc · [INV-12](https://linear.app/acme/issue/INV-12) · [Low stock § Minimum per cell](https://www.notion.so/...)

<details>
<summary>Full delivery (Claude Opus 5.5, reviewed by Ana)</summary>

### Criteria
- INV-12-C1 → `minimum.service.test.ts` "sets a minimum per Item and Warehouse"
- INV-12-C2 → `minimum.route.test.ts` "rejects a non-Administrator with 403"
- INV-12-C3 → manual (Playwright): a cell with no minimum is never marked

### Decisions
- **A minimum of zero is the same as no minimum.** Why: zero never alerts, and keeping both cases only confuses. Rejected: zero means "always alert". Decided by: Ana, in the session. → doc § Minimum per cell
- **Changing a minimum creates no Movement.** Why: a Movement is a quantity change only. Builder's choice.

### Differences from the ticket
- The ticket asked for the list of Items below minimum. It moved to INV-13, which needs the same endpoint as the Stock map.

### Pending
- INV-14 created: notify when a cell drops below its minimum.

</details>
<!-- tlc-trace:end -->
```

### Parts

- **Stamp** (`tlc-trace:sha`): the head commit the block describes. Only `pr_block.py stamp` changes it.
- **Visible part**, above `<details>`:
  - 1-3 lines on visible behavior, in the person's approved words. No file list.
  - One line: how many decisions, how many change the doc, then the ticket link and the doc section link.
  - A screenshot when the change is on a screen and one exists.
- **Summary line:** says who wrote it (the model) and who reviewed it (the person). It must be followed by a blank line, or GitHub does not render the Markdown inside.
- **Criteria** (always present): one line per criterion of the ticket, or of the approved spec when the ticket only summarizes them. Each points to a test by file and test name, or says "manual (how)", or "not covered (why)". Use the IDs the ticket or spec uses (the same ones the test names carry); otherwise number them C1, C2...
- **Decisions** (always present; write "none" when there are none). For each decision:
  - the decision in bold;
  - Why;
  - Rejected (the alternative that was set aside);
  - "Decided by: <name>, <where>" or "Builder's choice";
  - `→ doc § <Section>` when it changes or adds to what the doc says, or when sibling tickets depend on it. Leave the mark off for a decision local to this change. Delivery applies the doc edit for each mark (SKILL.md, Step 3), and the start of the next task re-checks that it landed, so the section name must match a heading in the doc.
- **Differences from the ticket** and **Pending** appear only when there is something to say. Each difference carries its reason. Pending lists the tickets created and the questions left open.

### Never in the block

- A file list.
- An implementation narrative.
- Code.
- Test steps the tests already cover.

If the block does not fit on one screen, say so: the pull request is probably too large.

## Ticket comment

There is one comment per pull request. It is short, and when something changes it is updated by its id, never posted again.

```markdown
Delivered in [PR #45](https://github.com/acme/erp/pull/45): the Administrator sets a minimum for an Item in a Warehouse, and the Stock map marks the cells below it. 2 decisions, 1 changes the doc. Details in the PR description.
```

The detail stays in the pull request. A comment that copies the block goes stale the first time the block changes.

## Doc edits

1. Fetch the doc. Find the exact current text in the section the decision names.
2. Show three things: the current text, the new text, and the trace line. The trace line is a short line placed after the edited paragraph: `Updated by INV-12 (PR #45, 2026-12-05).`
3. On a yes, apply the edit with the doc tool's targeted edit (a search-and-replace, a block update, or a file edit for a doc in the repository), using the smallest unique piece of the old text, then insert the trace line. Keep the doc's own style and structure.
4. If the tool has no targeted edit, the text cannot be located exactly, or the change is structural (a new section, a reordered flow), do not edit. Propose a comment anchored on the section instead, with the decision and the PR link. If the tool cannot comment either, show the text for the person to paste.

**When the doc has a decision register** (a table of decisions with date, why, origin, affects, status), follow the doc's own rules instead of the trace line:

- a new decision is a new row, with the PR link as its origin and the tickets it affects;
- a changed decision keeps its row, which gets the status the register uses (for example "replaced by D18 on <date>"), and the new decision is a new row.

Then edit the section the decision changes, as in steps 1-3.

The trace line or the register row is how the next start knows this edit was already made: it searches the doc for the PR link or "PR #45".

## Actions file

This is the file the start sub-agent writes: `<TRACE>/<KEY>-start.md`. Each proposed action is a numbered section that holds everything needed to apply it without reading the sources again:

```markdown
## 1. doc-edit · Low stock § Minimum per cell
Page: https://www.notion.so/...
Why: PR #40 (INV-11) decided that a minimum of zero is the same as no minimum; the section predates it.
Current text: A minimum of zero alerts always.
New text: A minimum of zero is the same as no minimum: the cell is never marked.
Trace: Updated by INV-11 (PR #40, 2026-12-05).

## 2. doc-edit · Low stock § Alerts
Page: https://www.notion.so/...
Why: INV-12 asks for a daily alert; PR #41 (INV-13) decided alerts are sent when the quantity changes.
Current text: Alerts are sent once a day.
New text: (the person must decide first: daily, or when the quantity changes)
Trace: as in § Doc edits

## 3. ticket-comment · INV-11
Issue: INV-11 · existing comment id: none
Body: Delivered in [PR #40](...): ...
```

The kinds of action are:

- `doc-edit`: a change to a section of the doc;
- `doc-register-row`: a new row in the doc's decision register;
- `ticket-comment`: a comment to create, or to update when an existing comment id is given;
- `block-update`: a pull request block that needs updating.

An action that needs a decision from the person first says so in its New text, and is never applied until the person answers.

## Decision log

The log is a file in `$(git rev-parse --git-dir)/tlc-trace/<KEY>.md`. Its header holds the key, the ticket link, the doc link and the start date. After the header comes one line per decision:

```markdown
- 2026-12-05 · A minimum of zero is the same as no minimum · why: zero never alerts · rejected: zero always alerts · by: Ana · doc: § Minimum per cell
- 2026-12-05 · Changing a minimum creates no Movement · why: Movement is quantity only · by: builder · doc: none
```
