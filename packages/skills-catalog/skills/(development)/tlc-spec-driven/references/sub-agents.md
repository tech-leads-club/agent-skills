# Sub-Agent Delegation

The sub-agents: the plan reviewer, before Tasks ([review.md](review.md)), and during Execute the Verifier and the screens sub-agent. The slices are built in the main window, one at a time; a feature too big for one window is split into features, not handed to workers.

## Verifier and screens sub-agent

**Always-on, never prompted - once per feature.** After the last slice is committed, the main window
runs `check_proofs.py`, then dispatches two fresh sub-agents in parallel over the same `HEAD`: the
Verifier ([validate.md](validate.md)) and, when a criterion cites a capture, the screens sub-agent
([verify-screens.md](verify-screens.md)). Neither is the author, and neither fixes anything. Each dispatch goes on tasks.md's
`**Dispatched:**` line before it is sent; a session that finds one there with no report on disk
waits for it rather than sending another.

**What they receive:** the Verifier gets `spec.md`, tasks.md, `proofs.md`, the diff range and
`validate.md`; the screens sub-agent gets `spec.md`, the captures, the `**Walked:**` line and
`verify-screens.md`. Neither gets the author's reasoning.

**What comes back:** the Verifier writes `verification.md` (verdict, a findings table of Major
behavior with the probe and a `Closed` column, and notes); the screens sub-agent writes
`screens.md` (a verdict per picture and one inventory each). Both return their findings in chat.

**Failure handling:** every finding is fixed in one pass, then `check_proofs.py` runs again and the
screens sub-agent re-opens only the rows that differed, writing `**Round**: 2`. There is no second
Verifier and no third round: what still fails goes to the user. The gate is
`python3 <skill-dir>/scripts/validate_verification.py <feature>`.

**Standalone fallback:** without sub-agents, run each file in a new session and write
`self-verified (degraded - no sub-agent)` in its report; the gate warns.

---

## Model Tier per Role

**Applies only if the harness can assign a model per sub-agent.** If it cannot, ignore this section and run everything on the default model - the workflow is correct either way. The point is to spend high-reasoning capacity where ambiguity and consequence are high, and a faster tier where the work is mechanical, instead of paying top-tier cost uniformly.

Judge the tier by the work in front of the role, not by the role's title:

| Role / work               | Characteristic                                                                            | Suggested tier |
| ------------------------- | ----------------------------------------------------------------------------------------- | -------------- |
| Design phase              | High ambiguity, hard-to-reverse structural decisions                                      | High-reasoning |
| Verifier                  | Adversarial reasoning: reads the diff, confirms each suspected Major with a probe at HEAD | Mid-to-high    |
| Specify / Tasks authoring | Structured but judgment-heavy                                                             | Mid-to-high    |

**Rules of thumb:**

- The Verifier is never the cheapest tier; a weak Verifier defeats the author ≠ verifier gate.
- This is advisory metadata only. No gate, commit, or verification step depends on it.
