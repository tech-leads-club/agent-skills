#!/usr/bin/env python3
"""
check_proofs.py - run the feature's tests as the project runs them, prove each requirement, write proofs.md.

The mechanical half of verification: did each named test run, and pass, at HEAD; do the build,
type check and lint on checks.md's `Build:` line pass; does each screen check have its picture and
a `matches` row in screens.md; is each walk logged. A model doing this by hand spends most of the
Verifier's time on it and gets it less right than a script, so the Verifier reads proofs.md and
spends its time on judgement.

Each requirement ID in spec.md's `## Requirement Traceability` is proven by a test that names it:
every `Run <name>:` line runs once, and a requirement passes when a line of a green run's output names
its ID (`(pass) BILL-02 suspends on a failed charge`) and does not report it skipped, pending or xfail. A run that prints only a summary names nothing,
so the Run line carries the verbose flag. An ID no output line names reads `no test names it`.

A `## Checks` section is optional, for what a test does not prove - a screen state's picture, a walk,
a command run alone. A check that names a requirement ID covers it. It knows no test runner:

  Run unit: `npx vitest run src/billing --reporter=verbose`   one command, run once
  Proof: run unit | ✓ failed charge suspends                  the line the run must print
  Proof: `bin/rails test test/billing/dunning_test.rb`         run alone, judged by its exit code

A `run` proof passes when every word after `|` appears, in that order, on one line of the run's
output. The words carry the runner's pass marker, so a filter that selects nothing, or a test that
was renamed, reads `no test ran` instead of a green exit code. Commands run one at a time, each
once, with no timeout: a run's own parallelism is whatever the project configured for it. They
run in bash with pipefail (Git for Windows' bash on Windows), because proofs are written for a POSIX
shell and a pipeline must fail when any command in it fails: `npx vitest run | tail -20` is red when
vitest is. `cmd | head` can exit 141 when head stops reading early; drop the head. With no bash, a
command with a pipe is refused, since its exit code would be only the last command's.

Usage:
  python3 <skill-dir>/scripts/check_proofs.py <feature> [--root DIR]

Writes .specs/features/<feature>/proofs.md. Exit 0 every proof passed on a clean tree, 1 otherwise,
2 usage error.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys

from lean_config import RUN_PROOF_RE, RUN_RE, checks_file, names_id, plan_file, requirement_ids

CHECK_RE = re.compile(r"^\**\s*(C\d+)\s*\**\s*[-–—:]\s*(.+)$")
PROOF_RE = re.compile(r"^\**\s*Proof\s*\**\s*:\s*(.+)$", re.IGNORECASE)
BUILD_RE = re.compile(r"^\**\s*Build\s*\**\s*:\s*(.+)$", re.IGNORECASE)
PICTURE_RE = re.compile(r"`?([\w./-]+\.running\.png)`?")
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
# A line that reports a test as skipped, pending or expected to fail proves nothing, even in a green
# run: pytest SKIPPED/XFAIL, unittest "skipped", go "--- SKIP", rspec "(PENDING", jest ○ and ✎, vitest ↓.
SKIPPED_LINE_RE = re.compile(r"\bSKIP(PED)?\b|\bskipped\b|--- SKIP|\(PENDING\b|\bXFAIL(ED)?\b|"
                             r"\bexpected failure\b|[\u2193\u25cb\u270e]")
TAIL = 15


def _unquote(text):
    return text.strip().strip("`").strip()


def read_checks(path):
    """(checks [(id, [proof])], runs {name: command}, build commands, walked) outside fenced blocks."""
    checks, runs, build, walked = [], {}, None, False
    current, in_fence = None, False
    with open(path, encoding="utf-8") as f:
        lines = f.readlines()
    for raw in lines:
        line = raw.strip()
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        walked = walked or "**Walked:**" in line
        m = CHECK_RE.match(line)
        if m:
            current = (m.group(1), [], m.group(2))
            checks.append(current)
            continue
        r = RUN_RE.match(line)
        if r:
            runs[r.group(1)] = _unquote(r.group(2))
            continue
        b = BUILD_RE.match(line)
        if b and build is None:
            text = b.group(1).strip()
            build = [] if text.lower().startswith("none") else [_unquote(c) for c in text.split(";") if _unquote(c)]
            continue
        p = PROOF_RE.match(line)
        if p and current:
            current[1].append(_unquote(p.group(1)))
    return checks, runs, build or [], walked


def find_bash():
    """Git for Windows' bash.exe, or None. The `bash` on PATH may be WSL's launcher, which runs the
    proof inside Linux against other paths, so the one beside git comes first."""
    try:
        p = subprocess.run(["git", "--exec-path"], capture_output=True, encoding="utf-8", errors="replace")
        if p.returncode == 0:
            # <git>/mingw64/libexec/git-core -> <git>/bin/bash.exe
            bash = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(p.stdout.strip()))), "bin", "bash.exe")
            if os.path.isfile(bash):
                return bash
    except OSError:
        pass
    bash = shutil.which("bash")
    if bash and "\\system32\\" not in bash.lower() and "windowsapps" not in bash.lower():
        return bash
    return None


PIPE_RE = re.compile(r"(?<!\|)\|(?!\|)")
QUOTED_RE = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")


def shell_of():
    """(argv prefix or None, label for proofs.md). Proofs run in bash with pipefail; on Windows the
    bash is Git for Windows'. With no bash they run in the system shell and a pipe is refused."""
    bash = find_bash() if os.name == "nt" else shutil.which("bash")
    if bash:
        return [bash, "-o", "pipefail", "-c"], f"{bash} -o pipefail"
    fallback = "cmd.exe" if os.name == "nt" else "/bin/sh"
    print(f"check_proofs: WARN - no bash found; proofs run in {fallback}, and a proof with a pipe is "
          "refused: without pipefail its exit code is only the last command's", file=sys.stderr)
    return None, f"{fallback} (no bash: pipes refused)"


def run(root, cmd, shell):
    """(exit code, output with ANSI codes stripped). `shell` comes from shell_of()."""
    if shell is None and PIPE_RE.search(QUOTED_RE.sub("", cmd)):
        return 1, ("check_proofs: refused - this command has a pipe and no bash was found to run it with "
                   "pipefail, so its exit code would be only the last command's. Drop the pipe or install bash.")
    argv = shell + [cmd] if shell else cmd
    p = subprocess.run(argv, shell=shell is None, cwd=root, capture_output=True, encoding="utf-8", errors="replace")
    return p.returncode, ANSI_RE.sub("", p.stdout + p.stderr)


def sees(output, expected):
    """Every word of `expected` on one line of `output`, in order, anything between them."""
    words = expected.split()
    if not words:
        return False
    rx = re.compile(".*?".join(re.escape(w) for w in words))
    return any(rx.search(line) for line in output.splitlines())


USER_QUOTE_RE = re.compile(r'user\s*:\s*["\u201c][^"\u201d]{2,}["\u201d]', re.IGNORECASE)


def screens_verdicts(fdir):
    path = os.path.join(fdir, "screens.md")
    rows = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
        for line in lines:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 3 and ".running.png" in cells[0]:
                verdict = cells[2].lower()
                # A difference the user accepted, in their words, passes like a match (verify-screens.md).
                if not verdict.startswith("matches") and any(USER_QUOTE_RE.search(c) for c in cells):
                    verdict = "matches - accepted by the user"
                rows[os.path.basename(cells[0].strip("`"))] = verdict
    return rows


def dirty_paths(root):
    """Uncommitted paths outside .specs/: the proofs ran on the working tree, not on HEAD."""
    p = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True)
    if p.returncode != 0:
        return []
    return [ln[3:] for ln in p.stdout.splitlines() if ln[3:] and not ln[3:].startswith(".specs/")]


def git_head(root):
    p = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else "unknown"


def tail(output):
    # a fence inside the output would close the block proofs.md puts it in
    return [ln.replace("```", "'''") for ln in output.strip().splitlines()[-TAIL:]] or ["(no output)"]


def cell(text, width=110):
    return text.replace("|", "/").replace("`", "")[:width]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("feature")
    ap.add_argument("--root", default=".")
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)
    fdir = os.path.join(root, ".specs", "features", a.feature)
    checks_path = checks_file(fdir)
    if not os.path.exists(checks_path):
        print(f"check_proofs: no tasks.md (or spec.md) under {fdir}", file=sys.stderr)
        return 2
    checks, runs, build, walked = read_checks(checks_path)
    spec_path, req_ids = plan_file(fdir), []
    if os.path.exists(spec_path):
        with open(spec_path, encoding="utf-8", errors="replace") as f:
            req_ids = requirement_ids([ln.strip() for ln in f.read().splitlines()])
    screens = screens_verdicts(fdir)
    bash, shell_label = shell_of()

    used_runs, lone = list(runs), []
    for _, proofs, _ in checks:
        for proof in proofs:
            m = RUN_PROOF_RE.match(proof)
            if m and m.group(1) in runs and m.group(1) not in used_runs:
                used_runs.append(m.group(1))
            elif not m and proof and not proof.lower().startswith(("browser", "walk")) and proof not in lone:
                lone.append(proof)
    results = {}  # command -> (exit code, output)
    for name in used_runs:
        results.setdefault(runs[name], run(root, runs[name], bash))
    for proof in lone:
        results.setdefault(proof, run(root, proof, bash))

    rows = []
    for cid, proofs, _ in checks:
        for proof in proofs or [""]:
            low = proof.lower()
            m = RUN_PROOF_RE.match(proof)
            result = "pass"
            if not proof:
                result, proof = "**no proof**", "(none)"
            elif low.startswith("browser"):
                pic = PICTURE_RE.search(proof)
                pic = os.path.basename(pic.group(1)) if pic else None
                on_disk = pic and any(pic in fs for _, _, fs in os.walk(fdir))
                verdict = screens.get(pic or "", "")
                if not on_disk:
                    result = "**no picture**"
                elif not verdict.startswith("matches"):
                    result = f"**{verdict or 'not judged'}** (screens.md)"
            elif low.startswith("walk"):
                result = "pass (Walked)" if walked else "**no Walked line**"
            elif m:
                if m.group(1) not in runs:
                    result = f"**no such run** - no `Run {m.group(1)}:` line"
                else:
                    code, output = results[runs[m.group(1)]]
                    if not sees(output, _unquote(m.group(2))):
                        result = "**fail**" if code else "**no test ran**"
            elif results[proof][0]:
                result = "**fail**"
            rows.append((cid, proof, result))

    check_result = {cid: [res for c, _, res in rows if c == cid] for cid, _, _ in checks}
    for rid in req_ids:
        green = [n for n in used_runs if not results[runs[n]][0]
                 and any(names_id(ln, rid) and not SKIPPED_LINE_RE.search(ln)
                         for ln in results[runs[n]][1].splitlines())]
        red = [n for n in used_runs if results[runs[n]][0]
               and any(names_id(ln, rid) for ln in results[runs[n]][1].splitlines())]
        by_check = [cid for cid, _, claim in checks if names_id(claim, rid)]
        if green:
            rows.append((rid, f"run {green[0]}", "pass"))
        elif red:
            rows.append((rid, f"run {red[0]}", "**fail** - its run is red"))
        elif by_check:
            res = check_result[by_check[0]]
            ok = res and all(r.startswith("pass") for r in res)
            rows.append((rid, f"check {by_check[0]}", "pass" if ok else f"**{by_check[0]} not green**"))
        else:
            rows.append((rid, "(none)", "**no test names it** - name a test after the requirement"))
    for name in used_runs:
        code, _ = results[runs[name]]
        if code:
            rows.append((f"Run {name}", runs[name], f"**fail** - exit {code}"))
    for cmd in build:
        code, output = run(root, cmd, bash)
        lines = output.strip().splitlines()
        error = next((ln for ln in lines if "error" in ln.lower()), lines[-1] if lines else "")
        rows.append(("Build", cmd, "pass" if code == 0 else f"**fail** - {cell(error.strip(), 100)}"))
    failed = sum(1 for _, _, res in rows if not res.startswith("pass"))

    dirty = dirty_paths(root)
    out = [f"# {a.feature} proofs", "",
           f"**HEAD**: {git_head(root)}",
           f"**Tree**: {'clean' if not dirty else 'dirty - ' + ', '.join(dirty[:5])}",
           f"**Shell**: {shell_label}",
           f"**Result**: {len(rows) - failed} pass, {failed} fail", "",
           "| Check | Proof | Result |", "| --- | --- | --- |"]
    out += [f"| {c} | `{cell(p)}` | {res} |" for c, p, res in rows]
    if results:
        out += ["", "## Output", ""]
        for name in used_runs:
            code, output = results[runs[name]]
            out += [f"`Run {name}` - exit {code}", "", "```", *tail(output), "```", ""]
        for proof in lone:
            code, output = results[proof]
            out += [f"`{cell(proof)}` - exit {code}", "", "```", *tail(output), "```", ""]
    with open(os.path.join(fdir, "proofs.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out).rstrip() + "\n")
    print("\n".join(out[2:6]))
    for c, p, res in rows:
        if not res.startswith("pass"):
            print(f"  {c}: {res} - {p[:80]}")
    if req_ids and all(not any(names_id(o, rid) for _, o in results.values()) for rid in req_ids):
        print("  No run printed any requirement ID. If the runner prints only a summary for passing tests, give the "
              "Run line a reporter that lists each test by name (verbose, spec, or junit written to stdout).")
    return 0 if failed == 0 and not dirty else 1


if __name__ == "__main__":
    sys.exit(main())
