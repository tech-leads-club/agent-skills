#!/usr/bin/env python3
"""
validate_tasks.py - deterministic pre-approval checks for a feature tasks.md.

Checks the structure of the slices, the checks and the build line BEFORE the
tasks are presented for approval. Pure standard library, zero dependencies. Operates only on the tasks.md
markdown artifact, so it is stack-agnostic and tool-agnostic.

What it checks (heuristic markdown inspection, not a full parser):
  ERROR  - a required section is missing
  ERROR  - a slice names no requirement ID, or one the spec does not define
  ERROR  - a requirement of spec.md that no slice closes
  ERROR  - a spec `## Must never` row with no mechanism row in design.md `## Must never`
  ERROR  - a design.md read by nobody cold: no `**Reviewed**:` line, a reviewer still `dispatched`, no
           review.md, a review.md not written by an independent sub-agent, or a finding in it left open,
           contested with no file the reviewer could read, or escalated with no user's words
  WARN   - `**Reviewed**: not run - <why>` (a degraded gate)
  ERROR  - no `Slice gate:` line, no `Run <name>:` line, or no `Build:` line
  ERROR  - in the optional `## Checks`: a check with no `Proof:`, or a `run <name>` proof with no
           `Run <name>:` line or no expected line after `|`
  ERROR  - with --execute: spec.md still holds a Confirmed n assumption after its approval
  ERROR  - with --execute: spec.md or tasks.md has no `**Approved**: <date> - user: "<their words>"`
  ERROR  - with --execute, when nothing else failed: a `Build:` command is red before the first slice

Usage:
  python3 <skill-dir>/scripts/validate_tasks.py [target] [--root DIR] [--strict] [--execute]

  Invoke from the skill directory that ships this script (not the project root).
  target    Path to a tasks.md, a feature directory, or a project root.
            Omitted -> auto-detect the single feature under <root>/.specs/features/.
  --root    Project root that contains .specs/ (default: current dir).
  --strict  Treat warnings as errors.

Exit codes: 0 pass, 1 errors found (or warnings under --strict), 2 usage error.
"""

import argparse
import os
import re
import sys

from lean_config import BINDING_RE, NOT_BINDING_RE, RUN_PROOF_RE, _section, read_runs, requirement_ids, unapproved

REQUIRED_SECTIONS = ["Slices"]
CHECK_RE = re.compile(r"^\**\s*(C\d+)\s*\**\s*[-–—:]\s*(.+)$")
PROOF_RE = re.compile(r"^\**\s*Proof\s*\**\s*:\s*(.+)$", re.IGNORECASE)
BUILD_RE = re.compile(r"^\**\s*Build\s*\**\s*:\s*(.+)$", re.IGNORECASE)
SLICE_RE = re.compile(r"^#{2,4}\s+(S\d+)\s*:", re.IGNORECASE)
SLICE_ITEM_RE = re.compile(r"^-\s*\[[ xX]\]\s*\**\s*(S\d+)\b\**\s*(.*)$")
SLICE_GATE_RE = re.compile(r"^\**\s*Slice gate\s*\**\s*:\s*(.+)$", re.IGNORECASE)
ID_IN_TEXT_RE = re.compile(r"(?<![\w-])([A-Z][A-Z0-9]*)-(\d+)(?:\s*(?:\.\.|\u2013|to)\s*(?:\1-)?(\d+))?")


def resolve_tasks(target, root):
    if target:
        if os.path.isfile(target):
            return target
        if os.path.isdir(target):
            cand = os.path.join(target, "tasks.md")
            if os.path.isfile(cand):
                return cand
            return _autodetect(target)
        # Not a path: treat as a feature name under <root>/.specs/features/<name>/
        cand = os.path.join(root, ".specs", "features", target, "tasks.md")
        if os.path.isfile(cand):
            return cand
        return None
    return _autodetect(root)


def _autodetect(root):
    base = os.path.join(root, ".specs", "features")
    if not os.path.isdir(base):
        return None
    features = [d for d in sorted(os.listdir(base)) if os.path.isfile(os.path.join(base, d, "tasks.md"))]
    if len(features) == 1:
        return os.path.join(base, features[0], "tasks.md")
    if len(features) == 0:
        return None
    raise SystemExit(
        "validate_tasks: multiple features found; pass one explicitly:\n  "
        + "\n  ".join(os.path.join(base, f, "tasks.md") for f in features)
    )


def section_present(lines, name):
    return any(re.match(r"^#{1,4}\s+" + re.escape(name) + r"\b", ln.strip()) for ln in lines)


def ids_in(text):
    """Requirement IDs named in `text`; `COUNT-04..06` and `COUNT-04..COUNT-06` name a range."""
    out = []
    for m in ID_IN_TEXT_RE.finditer(text):
        prefix, a, b = m.group(1), m.group(2), m.group(3)
        width = len(a)
        nums = range(int(a), int(b) + 1) if b and int(b) >= int(a) else [int(a)]
        out += [f"{prefix}-{n:0{width}d}" for n in nums]
    return out


def parse_slices(lines):
    """Return a dict: slice_id -> [requirement IDs it closes].

    A slice is a list item (`- [ ] **S1** <title> - AUTH-01, AUTH-02`, its IDs on that line or an
    indented `Closes:` line under it) or, in a tasks.md written before 4.8, a `### S1:` heading
    with a `**Closes**:` field."""
    slices, current = {}, None
    for ln in lines:
        stripped = ln.strip()
        m = SLICE_ITEM_RE.match(stripped)
        if m:
            current = m.group(1).upper()
            slices[current] = ids_in(m.group(2))
            continue
        m = SLICE_RE.match(stripped)
        if m:
            current = m.group(1).upper()
            slices[current] = []
            continue
        if current is None:
            continue
        if re.match(r"^#{1,2}\s", stripped):
            current = None
            continue
        fm = re.match(r"^\*{0,2}closes\*{0,2}\s*:\s*(.*)$", stripped, re.IGNORECASE)
        if fm:
            slices[current] += ids_in(fm.group(1))
    return slices


def check_proofs_owed(lines):
    """The checks the build is held to, each with the proof that settles it, the `Run` groups those
    proofs read, and the build commands: check_proofs.py and the completion gate read exactly these."""
    errors, warnings = [], []
    stripped = [ln.strip() for ln in lines]
    checks, current = [], None
    for ln in stripped:
        m = CHECK_RE.match(ln)
        if m:
            current = [m.group(1), []]
            checks.append(current)
        elif current and PROOF_RE.match(ln):
            current[1].append(PROOF_RE.match(ln).group(1).strip().strip("`").strip())
    runs, read = read_runs(stripped), set()
    if not runs:
        errors.append("no `Run <name>: <command>` line - name the command that runs this feature's tests and prints "
                      "each test's name; check_proofs.py proves each requirement by a passing test that names its ID")
    for cid, proofs in checks:
        if not proofs:
            errors.append(f"{cid}: no `Proof:` line - name the test command whose filter selects the test that settles it")
        for text in proofs:
            rm = RUN_PROOF_RE.match(text) or re.match(r"^run\s+([\w-]+)\s*$", text, re.IGNORECASE)
            if not rm or (rm.re is not RUN_PROOF_RE and rm.group(1) not in runs):
                continue
            read.add(rm.group(1))
            if rm.group(1) not in runs:
                errors.append(f"{cid}: proof reads `run {rm.group(1)}` and no `Run {rm.group(1)}: <command>` line defines it")
            if rm.re is not RUN_PROOF_RE or not rm.group(2).strip("`").strip():
                errors.append(f"{cid}: `run {rm.group(1)}` names no line after `|` - write the line the run prints "
                              f"when this test passes, pass marker included")
    if not any(SLICE_GATE_RE.match(ln) for ln in stripped):
        errors.append("no `Slice gate:` line - name the command that runs this feature's tests after each slice")
    if not any(BUILD_RE.match(ln) for ln in stripped):
        errors.append("no `Build:` line - name the repo's build, type check, lint and whole test suite commands, `;`-separated "
                      "(or `Build: none - <why>`); check_proofs.py runs them")
    return errors, warnings


def check(tasks_path):
    with open(tasks_path, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    errors, warnings = [], []

    for name in REQUIRED_SECTIONS:
        if not section_present(lines, name):
            errors.append(f"missing required section: ## {name}")

    owed_errors, owed_warnings = check_proofs_owed(lines)
    errors += owed_errors
    warnings += owed_warnings

    slices = parse_slices(lines)
    if not slices:
        errors.append("no slices (### S1: ...) parsed - a tasks.md with no slice closes no requirement")
        return errors, warnings
    spec = os.path.join(os.path.dirname(os.path.abspath(tasks_path)), "spec.md")
    spec_ids = []
    if os.path.isfile(spec):
        with open(spec, encoding="utf-8", errors="replace") as f:
            spec_ids = requirement_ids([ln.strip() for ln in f.read().splitlines()])
    def key(rid):  # COUNT-4 and COUNT-04 are one requirement
        p, n = rid.rsplit("-", 1)
        return p, int(n)
    known = {key(r) for r in spec_ids}
    closed = set()
    for sid, ids in slices.items():
        if not ids:
            errors.append(f"{sid}: names no requirement ID - write the IDs it closes on its line")
        for rid in ids:
            if known and key(rid) not in known:
                errors.append(f"{sid}: closes {rid}, which no criterion of spec.md starts with")
        closed.update(key(r) for r in ids)
    errors += must_never_mechanisms(os.path.dirname(os.path.abspath(tasks_path)))
    for rid in spec_ids:
        if key(rid) not in closed:
            errors.append(f"{rid}: no slice closes it - name it on the slice that delivers it")

    return errors, warnings


def _rows(path, heading):
    """{row id: rest of the row} for `N<n>` rows of the table under `## <heading>` in a file."""
    if not os.path.isfile(path):
        return None
    out, inside = {}, False
    with open(path, encoding="utf-8", errors="replace") as f:
        for ln in f:
            st = ln.strip()
            if re.match(r"^#{1,3}\s", st):
                inside = re.match(r"^#{1,3}\s+" + re.escape(heading) + r"\b", st, re.IGNORECASE) is not None
                continue
            m = re.match(r"^\|\s*\**(N\d+)\**\s*\|(.*)$", st) if inside else None
            if m:
                out[m.group(1).upper()] = m.group(2).strip().strip("|").strip()
    return out


def must_never_mechanisms(fdir):
    """Each harm the spec promises never to cause needs the mechanism that prevents it, in design.md.
    Without a design, nothing is checked here."""
    harms = _rows(os.path.join(fdir, "spec.md"), "Must never") or {}
    design = _rows(os.path.join(fdir, "design.md"), "Must never")
    if design is None or not harms:
        return []
    errors = []
    for n in harms:
        mech = design.get(n, "")
        if not mech or re.match(r"^\[.*\]$", mech):
            errors.append(f"Must never {n}: design.md names no mechanism - the guard, constraint or decision that "
                          f"prevents it, or ask the user")
    return errors


RESOLUTION_RE = re.compile(r"^(fixed|contested|escalated)\b\s*[-:\u2013\u2014]?\s*(.*)$", re.IGNORECASE)
USER_QUOTE_RE = re.compile(r'user\s*:\s*["\u201c][^"\u201d]{2,}["\u201d]', re.IGNORECASE)
EVIDENCE_RE = re.compile(r"[\w./-]+\.\w+(:\d+|\s*[#>]|\s+`?##?\s)|[\w./-]+\.\w+:\d+|\.md\b")


def _field(lines, name):
    for ln in lines:
        m = re.match(r"^\**\s*" + re.escape(name) + r"\s*\**\s*:\s*\**\s*(.+?)\s*$", ln.strip(), re.IGNORECASE)
        if m:
            return m.group(1).strip("* `")
    return None


def screen_led(fdir):
    """A spec whose `## Sources` binds a capture is held by the screens sub-agent; the cold plan
    review is skipped there (on screens it cost +30% for no measured gain)."""
    spec = os.path.join(fdir, "spec.md")
    if not os.path.isfile(spec):
        return False
    with open(spec, encoding="utf-8", errors="replace") as f:
        sources = _section(f.read().splitlines(), "Sources")
    return any(BINDING_RE.search(x) and not NOT_BINDING_RE.search(x) for x in sources)


def check_review(fdir):
    """A design is read cold, once, by a fresh sub-agent before Tasks (references/review.md).
    Without a design.md, or when a capture binds the screen, nothing is checked."""
    errors, warnings = [], []
    design = os.path.join(fdir, "design.md")
    if not os.path.isfile(design) or screen_led(fdir):
        return errors, warnings
    with open(design, encoding="utf-8", errors="replace") as f:
        mark = _field(f.read().splitlines(), "Reviewed")
    if not mark:
        errors.append("design.md has no `**Reviewed**:` line - a fresh sub-agent reads the plan cold before Tasks "
                      "(references/review.md)")
        return errors, warnings
    low = mark.lower()
    if low.startswith("not run"):
        if not re.match(r"^not run\s*[-:\u2013\u2014]\s*\S", low):
            errors.append("`**Reviewed**: not run` names no reason - write what failed")
        else:
            warnings.append(f"design.md: the plan review did not run ({mark}) - a degraded gate")
        return errors, warnings
    if low.startswith("dispatched"):
        errors.append("design.md says the plan reviewer is `dispatched` - wait for review.md, resolve every "
                      "finding, then write `**Reviewed**: review.md`")
        return errors, warnings
    path = os.path.join(fdir, "review.md")
    if not os.path.isfile(path):
        errors.append(f"design.md says `**Reviewed**: {mark}` and there is no review.md beside it")
        return errors, warnings
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    who = (_field(lines, "Reviewer") or "").lower()
    if "independent" not in who and "sub-agent" not in who:
        errors.append("review.md: `**Reviewer**:` is not an independent sub-agent - a read in the author's context "
                      "is `**Reviewed**: not run - <why>`, never a review")
    inside, header, rows, none = False, None, [], False
    for ln in lines:
        st = ln.strip()
        if re.match(r"^#{1,3}\s", st):
            inside = re.match(r"^#{1,3}\s+Findings\b", st, re.IGNORECASE) is not None
            continue
        if not inside:
            continue
        if st.lower().startswith("none"):
            none = True
        if st.startswith("|"):
            cells = [c.strip() for c in st.strip("|").split("|")]
            if header is None:
                header = [c.lower() for c in cells]
            elif not re.match(r"^[\s:|-]+$", st):
                rows.append(cells)
    if header is None and not none:
        errors.append("review.md: no findings table under `## Findings`, and no `None - <what was probed>`")
        return errors, warnings
    if header is None:
        return errors, warnings
    col = {k: next((i for i, h in enumerate(header) if h.startswith(k)), None) for k in ("severity", "resolution", "evidence")}
    if col["resolution"] is None:
        errors.append("review.md: the findings table has no `Resolution` column")
        return errors, warnings
    for r in rows:
        fid = r[0] if r else "?"
        res = r[col["resolution"]] if col["resolution"] < len(r) else ""
        m = RESOLUTION_RE.match(res.strip("` "))
        if not res.strip():
            errors.append(f"review.md {fid} is open - fix it, contest it with a file the reviewer could read, or "
                          f"escalate it to the user")
        elif not m:
            errors.append(f"review.md {fid}: resolution `{res[:50]}` - write `fixed - <what changed>`, "
                          f"`contested - <file and line or heading>` or `escalated - user: \"<their words>\"`")
        elif m.group(1).lower() == "fixed" and not m.group(2).strip():
            errors.append(f"review.md {fid}: `fixed` names no change - write what changed and where")
        elif m.group(1).lower() == "contested" and not EVIDENCE_RE.search(m.group(2)):
            errors.append(f"review.md {fid}: contested with no file the reviewer could read - cite file:line or a "
                          f"file and its heading, or fix it")
        elif m.group(1).lower() == "escalated" and not USER_QUOTE_RE.search(m.group(2)):
            errors.append(f"review.md {fid}: escalated with no answer - ask the user and write `escalated - user: "
                          f"\"<their words>\"`")
    return errors, warnings


def red_build(path, root):
    """Each `Build:` command that fails on this tree, run once as check_proofs.py runs it."""
    from check_proofs import read_checks, run, shell_of
    _, _, build, _ = read_checks(path)
    bash, _ = shell_of()
    errors = []
    for cmd in build:
        code, output = run(root, cmd, bash)
        if code:
            lines = output.strip().splitlines()
            first = next((ln for ln in lines if "error" in ln.lower()), lines[-1] if lines else "")
            errors.append(
                f"Build is red before the first slice: `{cmd}` exit {code} - {first.strip()[:100]}. check_proofs.py "
                f"and the gate hold the feature to this line, so name the repo's own build, type check and lint "
                f"commands; if those are red before any change, tell the user and stop")
    return errors


def main(argv=None):
    p = argparse.ArgumentParser(prog="validate_tasks.py", description="Pre-approval checks for a feature tasks.md.")
    p.add_argument("target", nargs="?", default=None)
    p.add_argument("--root", default=".")
    p.add_argument("--strict", action="store_true")
    p.add_argument("--execute", action="store_true",
                   help="Before the first slice: also require the spec and the tasks approved in the user's words, "
                        "and run the Build line once")
    args = p.parse_args(argv)

    tasks_path = resolve_tasks(args.target, args.root)
    if not tasks_path:
        print("validate_tasks: could not locate a tasks.md. Pass a path or run from the project root.", file=sys.stderr)
        return 2

    errors, warnings = check(tasks_path)
    e, w = check_review(os.path.dirname(os.path.abspath(tasks_path)))
    errors += e
    warnings += w
    if args.execute:
        for name in unapproved(os.path.dirname(os.path.abspath(tasks_path))):
            errors.append(
                f"{name} has no `**Approved**: <YYYY-MM-DD> - user: \"<their words>\"` line - Execute starts "
                f"after the user approves; present it and stop, never write the approval yourself")
        spec = os.path.join(os.path.dirname(os.path.abspath(tasks_path)), "spec.md")
        if os.path.isfile(spec):
            from validate_spec import check as check_spec
            errors += [e for e in check_spec(spec)[0] if "never asked" in e]
        if not errors:
            errors += red_build(tasks_path, os.path.abspath(args.root))
    for w in warnings:
        print(f"  WARN  {w}")
    for e in errors:
        print(f"  ERROR {e}")
    fail = errors or (warnings and args.strict)
    print(f"\nvalidate_tasks: {len(errors)} error(s), {len(warnings)} warning(s) in {tasks_path}")
    return 1 if fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
