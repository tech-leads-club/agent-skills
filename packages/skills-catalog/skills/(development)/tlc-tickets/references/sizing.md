# Slicing and sizing

The goal of this step is a decision by the person: how many tickets, and which slices go together. The file map and the sizes exist to inform that decision. They never go into a level 0 or 1 ticket, because they age fast.

## 1. Find the vertical slices

A vertical slice delivers one behavior someone can observe and verify, crossing every layer that behavior needs (data, API, screen). "The endpoints" or "the screen" is a layer, not a slice.

- If the source already has slices, milestones, user stories or numbered criteria, use them and keep their names.
- If not, cut by observable outcome: one slice per thing a user or a system can see happen. When one outcome is large, split the main path from the edge and error cases.
- Name each slice after its outcome, in the user's terms: "Movements of a cell", not "MovementsService".

## 2. Map each slice to the code

If you can read the repository:

1. Search for the entities, routes, screens and modules the slice names. Follow the project's own pattern (AGENTS.md, CLAUDE.md, or the nearest existing feature that does something similar).
2. List the files the slice would create (new) and change (changed). Tests count as files.
3. Estimate the changed lines, rounded, with the tests apart: `~250 lines + ~200 tests`. Say it is an estimate. Tests add lines but read faster, so the person sees both. When a blocking gap decides the size, show both cases ("~80 lines, or ~300 if a new screen is needed").
4. Note the **shared files**: files more than one slice changes. They force an order between pull requests and cause conflicts. A file every slice touches (the app shell, a router, a registry) is not a cohesion signal: name it once ("every slice touches App.tsx") and leave it out of the comparison.
5. Note the **dependencies**: which slice needs another merged first.
6. If the slices repeat the same set of layers, say the pattern in one line ("each slice touches route + service + repository + the screen"). It makes the size predictable for the person.
7. Find what a usual pull request is for this team, so the numbers mean something to them. There is no universal "large":
   - If AGENTS.md or CLAUDE.md states a pull request size limit, use it.
   - Else, if `gh` works in this repository, read the last 30 merged pull requests (`gh pr list --state merged --limit 30 --json additions,deletions`) and take the median of additions + deletions. With fewer than 10, say the reference is weak.
   - Else, say there is no team reference, and that review studies put the drop in attention around 400 changed lines.
     Compare each ticket's total, tests included (pull request stats count them), with that reference: "about the usual", "~2× the usual", "half the usual".

If you cannot read the code, list the slices and dependencies only, and say the size is unknown.

## 3. Build the grouping options

Offer at most four options, always including: everything in one ticket, one ticket per slice, and your recommendation if it is neither. For each option give the tickets, the unique files in total, the estimated lines of each ticket compared with the team's usual pull request, and a one-line trade-off.

Recommend joining slices when they are cohesive:

- they change the same files, so separate pull requests would conflict or wait on each other;
- they serve the same outcome, so they are verified together;
- the joined pull request stays near the team's usual size or below (around 400 changed lines when there is no reference).

All three: recommend joining. One or two: show the trade-off and let the person decide. A joined ticket keeps one criterion block per slice, so the reviewer sees two deliveries in one pull request.

Only offer groupings of whole slices. Never offer a split by layer. If the person asks for one, follow the Troubleshooting note in SKILL.md.

## 4. Show it and wait

Use this shape, then stop and wait for the person's choice:

```text
Found 3 vertical slices:

  S1 Item × Warehouse map       6 files (4 new, 2 changed)   ~250 lines + ~200 tests
  S2 Movements of a cell        5 files (3 new, 2 changed)   ~200 lines + ~150 tests
  S3 Errors and late answers    3 files (0 new, 3 changed)   ~60 lines + ~80 tests

  Pattern: each slice touches route + service + repository + the screen.
  S2 and S3 both change StockMap.tsx. S2 depends on S1.
  Team's usual pull request: ~420 lines (median of the last 30 merged).

How do you want to split it?
  a) 1 ticket    11 files       ~940               ~2.2× the usual, one review
  b) 2 tickets   S1 | S2+S3     ~450 + ~490        about the usual each (recommended: S3 is small and changes the same file as S2)
  c) 3 tickets   S1 | S2 | S3   ~450, ~350, ~140   three reviews, S2 and S3 in sequence
```

Write the table in the person's language. Every number is an estimate; round it.
