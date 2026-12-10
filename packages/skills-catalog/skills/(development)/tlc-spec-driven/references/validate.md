# Execute: Validate & Verify

A safety net that raises the work, not an audit of it. A script settles what can be settled
mechanically; a fresh sub-agent spends a few minutes on what needs judgement: where the code can be
wrong while every test stays green. It runs once per feature, beside the screens sub-agent.

**Trigger for explicit validation:** "Validate", "verify work", "UAT", "test with me", "walk me through it"

## Author is not verifier

The Verifier is a fresh sub-agent with no inherited context; a self-check reapplies the thinking that
produced the gap. The author's `## Handoff` in tasks.md carries that thinking, so the Verifier reads
the spec, the checks and their proofs, not the Handoff. With no sub-agent mechanism, run this file in
a new session and write `Verifier: self-verified (degraded - no sub-agent)`; the gate flags it.

## The round

1. The orchestrator runs `python3 <skill-dir>/scripts/check_proofs.py <feature>` at `HEAD`. It runs
   each `Run` line once, one at a time, proves each requirement by a passing test that names its ID,
   runs any optional check, runs the `**Build**:` commands, checks the pictures and the walk, and writes `proofs.md`
   with the tail of every run. A red row goes back to an implementer before anything else.
2. The orchestrator dispatches, in the same turn and in parallel, the screens sub-agent when a
   criterion cites a capture ([verify-screens.md](verify-screens.md)) and the Verifier. Both read the
   same `HEAD`. The dispatch names the feature, the files and the diff range, and nothing about what
   to accept.
3. Every finding from both is fixed in one pass. Then `check_proofs.py <feature>` runs again, the
   screens sub-agent goes back over the rows that differed (the second and last round), the closing
   commit is written into each finding, and the gate runs. There is no second Verifier: the script
   shows the proofs green at the new `HEAD`, the fixed tests among them. What still fails goes to
   the user.
4. A finding that needs the user goes to them in the message that reports the round, with the fix
   you recommend. Their answer is built in that same fix pass - a new criterion gets its check and
   proof like any other - and `check_proofs.py` proves it. It does not bring the Verifier back, and
   neither does a fix that a later probe could question: a rule that depends on timing, the runtime's
   scheduler or the environment is fixed once, and if its test cannot hold it steadily, it goes to
   the user as a known limit in the finding's `Closed` (with the commit that wrote the limit down).
   The `**Proofs**` line of `verification.md` is the Verifier's: the fix pass never edits it, and
   the gate warns when the report's history names more than one. Neither does it edit
   `verified_sha`; when the pass committed code, it adds `fix_pass_sha: <full sha of its last
   commit>` on the line below. A pull request hook may read the two: code may change between them,
   and nothing after `fix_pass_sha`.

## What the Verifier does

**Once per feature.** When `verification.md` already exists and its `**Proofs**` line names
another commit, a Verifier has already judged this feature: write nothing and return `second
Verifier - refused: <the commit it names>`. The orchestrator proves fixes with `check_proofs.py`.

It receives `spec.md` (its `## Answers` included), tasks.md, `proofs.md`, the diff range and this
file. `proofs.md` already shows every requirement has a test that ran and passed; the Verifier does not reopen the
tests one by one. It works over the real tree and fixes nothing; its writes are `verification.md`
and throwaway probes it does not commit.

**It looks for behavior that is wrong, not for tests that are weak.** A test that holds less than
its criterion, with code that behaves, is not a finding.

**Read, then confirm.** Read the diff against the spec, each quoted reply in `## Answers`, each `## Must never` row on every path that could break it, and each `## External behavior` row the code relies on, and
judge. Look hardest where a wrong answer costs most: undo (a void, cancel or reversal, after a later
change too); money and rounding; bounds (zero, equal to the total, one past it); a rule of the
existing code the diff relies on (a single row per key, an order, a role); each quoted reply that
sets a rule, a code or a refusal. A suspicion of Major behavior gets one probe before it is
reported: a throwaway test or request, outside the repo, that sets up the state, calls the real
code at `HEAD` and prints what happened. The probe confirms it - a finding - or clears it. A Major
no probe confirmed is a note. Probe nothing else.

**Severity.** Major: money, stock, data, a refusal or a code the spec or an answer fixes, behaves
wrong. Everything else - a message, a weak test, a style - is a note. Only Major findings go in
`## Findings`; notes go in `## Notes` and are not fixed by this round.

**The spec against the captures.** When a capture binds, a check or criterion that contradicts what
it draws - a label spelled differently, a control it draws that no criterion builds, a state turned
into a screen of its own - is a finding, even with a green proof. Departures listed in
`## Differences from the source` with `Confirmed: y` are approved.

## Report

Write `.specs/features/<feature>/verification.md`:

```markdown
# <Feature> verification

verified_sha: <full sha of HEAD the Verifier read, from `git rev-parse HEAD`>
**Verdict**: FAIL
**Proofs**: `proofs.md` at <sha>
**Verifier**: independent sub-agent (author != verifier)

## Findings

| Finding | Probe | Fix | Closed |
| --- | --- | --- | --- |
| A void after a later receipt restores the old unit cost | layer 2 @ 3.00, count 3 posted, receipt 5 @ 4.00, void: 7 @ 3.00 (expected 7 @ 4.00, COUNT-27) | restore only the quantity the count added; keep the layer's current cost | |

## Notes

- C15's test uses one layer; the probe with two layers behaved.
```

With nothing wrong, write `None - <the probes run, in one line>` under `## Findings` and
`**Verdict**: PASS`. Return the findings in chat. Whoever fixes takes the smallest change that makes
the probe right, turns the probe into a test, and fills `Closed` with the commit - or, when the user
decides the finding instead, with `user: "<their words>"`; the gate refuses an empty `Closed`. A finding that needs a new criterion appends it to the spec with a new
requirement ID and a check - never edits an approved one.

## The gate

```bash
python3 <skill-dir>/scripts/validate_verification.py <feature>
```

It reads `proofs.md` at the last code commit - commits after it that touch only `.specs/` (this report, a closed finding) owe no rerun, unless they change spec.md or tasks.md - (every requirement, check and run has a passing row, the build passed, the tree is
clean), `screens.md` when a criterion
cites a capture, the `**Walked:**`
line when a check is a walk, and every finding closed (notes owe nothing). `0` means the feature is done.

## Interactive UAT (Complex scope, or when a screen cannot be walked)

Present one test at a time - what to do and what should happen - and log the answer verbatim. Infer
severity from the words, never ask for it: crash, error, broken → Blocker; doesn't work, wrong,
missing → Major; slow, weird, off → Minor; colour, font, spacing → Cosmetic; unclear → Major. An
issue becomes a finding in `verification.md` like any other.

## Distill lessons

After the gate passes, turn each finding into one lesson with `scripts/lessons.py`
([lessons.md](lessons.md)). A feature with no finding records nothing.
