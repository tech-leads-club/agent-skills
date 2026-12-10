# Tasks

**Goal**: Break the feature into vertical slices. Each slice delivers one or more requirements end to end - route, rule, data, tests, screen - and ends with its gate and one commit. Each requirement is proven by a test named after its ID.

**Skip this phase when:** There are ≤3 obvious steps. In that case, the slices are implicit - go straight to Execute and list them inline in your implementation plan.

**Write each fact once.** tasks.md holds what no other file holds: the order of the slices, the files each touches, the gate commands and the live `## Handoff`. What a requirement means lives in spec.md, how it is built in design.md, how the repo tests in `.specs/STATE.md`. A slice names the IDs it closes; it does not restate them.

## Slices, not atomic tasks

- **S1 is the thinnest path through every layer** the feature touches, so the whole route works early. Each later slice widens it with more requirements. Never build one layer for every slice first (all repositories, then all services): nothing is observable until the end.
- **Size:** a slice closes one to four requirements; most features are three to six slices. A slice is too big when you cannot name its tests up front, and too small when it delivers nothing a test can observe.
- **Tests go in the slice that creates the code they test.** "Tested in a later slice" is test deferral.
- **Steps inside a slice are yours.** They get no gate and no commit of their own, and no line in this file.
- **Why:** on the same feature, atomic tasks (about twenty, a gate and a commit each) doubled the build time and left the tests no stronger.

---

## Process

### 1. Read the design

Read `.specs/features/[feature]/design.md` and its `review.md` before writing the slices. Every review finding is resolved first ([review.md](review.md)).

### 2. How this repo tests - once per repo

`.specs/STATE.md` `## Testing` records, for the whole repo, which test type each code layer gets, how deep, where the files go and the commands that run them. When it is there, use it. When it is not, write it once, before this feature's slices:

- **Read the project's own guidelines first:** `AGENTS.md`, any tool-specific rules file, `CONTRIBUTING.md`, `docs/`, the README's testing section, coverage thresholds in the runner's config or CI. They set the depth; existing tests set only style, location and framework, and are a floor, not a ceiling.
- **No guideline:** domain and business logic map 1:1 to the spec's criteria and every listed edge case; routes cover happy, edge and error paths; schema and config get the build gate only.
- **Commands come from the repo** - its manifests, test config and CI workflows, linter and type check included. Never invent one. **No tests at all:** ask the user which test types and commands the project uses.

```markdown
## Testing

> From `AGENTS.md`, `package.json`, `test/*.integration.test.ts` - confirmed by the user on [date].

| Code layer | Test type | Depth | Location | Command |
| --- | --- | --- | --- | --- |
| Service | unit | all branches; 1:1 to criteria; every edge case | `test/*.service.test.ts` | `bun test <file>` |
| Route + DB | integration | every route: happy, edge, error | `test/*.integration.test.ts` | `bun test <file>` |
| Entity / config | none | build gate only | - | - |
```

A new `## Testing` is shown to the user with the slices and is confirmed by the same approval.

### 3. Name the tests after the requirements

Each requirement is proven by a test whose name starts with its ID: `BILL-02 suspends the account on a failed charge`. A requirement with several cases gets several tests, each named with the ID. There is no list of checks to write: `check_proofs.py` reads the IDs from the criteria in spec.md, runs each `**Run <name>**:` line once at the end, and passes a requirement when a line of a green run names its ID.

- **A `Run` line runs the feature's tests and prints each test's name.** Many runners print only a summary for passing tests when the output is not a terminal; give the line a reporter that lists them (verbose, spec, or junit written to stdout - for example `bun test --reporter=junit --reporter-outfile=/dev/stdout <files>`). Discover the flag from the repo's runner, then run the line once to see the names.
- **Runs go one at a time.** `check_proofs.py` never runs two `Run` lines side by side, so tests that share a database or a port stay safe.
- **`**Slice gate**:`** runs the tests a slice writes or touches; a slice that needs more (a regression file it changes) says so on its own line.
- **`**Build**:`** names the repo's build, type check and lint commands and its whole test command (the one CI runs, every existing test included), `;`-separated - a feature's own tests never show that it broke a test it did not touch. `**Build**: none - <why>` only when there are none.
- **What a test does not prove goes in an optional `## Checks`.** A state a capture draws is proven by its picture, a state no capture draws by a visit, a check no test can make by a command run alone. Each check names the requirement ID it covers:

```markdown
## Checks

**C1** - The suspended banner matches the capture (BILL-04)
Proof: browser captures/suspended.running.png
```

### 4. Write the slices

In build order, S1 first, one list item each: the title, then the IDs it closes. Under it, indented, only what the title and the design do not already say - the files it touches when that is not obvious, a capture it builds (full path), a gate beyond the slice gate. `COUNT-04..06` names a range. Every requirement is closed by some slice.

A slice is done when the tests named after its IDs pass, the slice gate passes and no existing test was removed or skipped. That holds for every slice, so it is not written under each one.

### 5. Validate before presenting (MANDATORY)

Run `python3 <skill-dir>/scripts/validate_tasks.py <tasks-path-or-feature>`. It checks that the plan was read cold with no finding open, that each slice names IDs the spec defines, that every requirement is closed by a slice, the `Slice gate`, `Run` and `Build` lines, and a proof on each optional check. A non-zero exit means fix before presenting.

### 6. Present and stop

Present the slices for approval and stop: this is the second stop for a human, after the spec. When the user approves, write `**Approved**: <YYYY-MM-DD> - user: "<their words>"`; an approval the user did not give is never written.

---

## Template: `.specs/features/[feature]/tasks.md`

```markdown
# [Feature] Tasks

**Approved**: [written when the user approves - YYYY-MM-DD - user: "their words"]
**Slice gate**: `[the command that runs this feature's tests]`
**Run all**: `[the command that runs this feature's tests and prints each test's name]`
**Build**: `[build]; [type check]; [lint]; [whole test suite]`

## Slices

- [ ] **S1** [The thinnest end-to-end path - e.g. create a draft and read it back] - [FEAT]-01, [FEAT]-02
  Where: `src/routes/x.ts`, `src/services/x.ts`, `src/repositories/x.ts`, migration `x`
- [ ] **S2** [The next requirement on the same path] - [FEAT]-03
- [ ] **S3** [...] - [FEAT]-04..06
  Gate also runs: `[a regression file this slice changes]`

## Checks

[Only what a test does not prove - delete the section when every requirement has a test]

## Handoff

The feature's live state, written as it happens - a compaction gives no warning.

**Settled mid-build:** [each answer the user gave during Execute, in their words, the turn it arrived - or none]
**Dispatched:** [each sub-agent before it is sent: Verifier, screens round 1 or 2 - at which `HEAD`, and `returned` when it does]
**Walked:** [each story's Independent Test as you did it - what the screen showed, and how the user reaches each state: sign-in, data, path]
```

A slice's box is checked in the turn of its commit, before the commit.
