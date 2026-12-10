#!/usr/bin/env python3
"""
selftest.py - checks that pr_block.py keeps the person's text, refuses a broken block, and
runs the same way on Linux, macOS and Windows.

The baseline is the delivery block in references/block.md: if the template and the checker
drift apart, the baseline fails here instead of on a real pull request.

Usage:
  python3 <skill-dir>/scripts/selftest.py [-v]

Exit codes: 0 every case passed, 1 otherwise.
"""

import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "pr_block.py")
TEMPLATE = os.path.join(HERE, "..", "references", "block.md")
VERBOSE = "-v" in sys.argv
START = "<!-- tlc-trace:start -->"
END = "<!-- tlc-trace:end -->"
PERSON = "Context written by the person.\n\nIt must survive every put and stamp.\n"


def example_block():
    with open(TEMPLATE, encoding="utf-8") as f:
        text = f.read()
    m = re.search(r"```markdown\n(<!-- tlc-trace:start -->.*?<!-- tlc-trace:end -->)\n```", text, re.S)
    if not m:
        raise SystemExit("selftest: no delivery block example found in references/block.md")
    return m.group(1) + "\n"


def run(tmp, *args, env=None):
    proc = subprocess.run(
        [sys.executable, SCRIPT, *args], cwd=tmp, capture_output=True, env=env,
    )
    return proc.returncode, proc.stdout.decode("utf-8", "replace"), proc.stderr.decode("utf-8", "replace")


def write(tmp, name, text, encoding="utf-8", newline="\n"):
    path = os.path.join(tmp, name)
    with open(path, "w", encoding=encoding, newline=newline) as f:
        f.write(text)
    return path


def main():
    block = example_block()
    failures, passed = [], 0

    def case(name, ok, detail=""):
        nonlocal passed
        if ok:
            passed += 1
            if VERBOSE:
                print(f"ok    {name}")
        else:
            failures.append(f"{name}: {detail}".rstrip(": "))
            print(f"FAIL  {name}  {detail}")

    with tempfile.TemporaryDirectory() as tmp:
        b = write(tmp, "block.md", block)
        body = write(tmp, "body.md", PERSON)

        code, out, err = run(tmp, "check", b)
        case("baseline: the example in references/block.md passes check", code == 0, out + err)

        mutants = {
            "no stamp": lambda t: re.sub(r"<!-- tlc-trace:sha=\w+ -->\n", "", t),
            "no details": lambda t: t.replace("<details>", "").replace("</details>", ""),
            "no summary": lambda t: re.sub(r"<summary>.*?</summary>\n", "", t),
            "no blank line after summary": lambda t: t.replace("</summary>\n\n", "</summary>\n"),
            "no criteria section": lambda t: t.replace("### Criteria", "### Tests"),
            "no decisions section": lambda t: t.replace("### Decisions", "### Notes"),
            "translated headings": lambda t: t.replace("### Criteria", "### Critérios").replace("### Decisions", "### Decisões"),
            "nothing visible above details": lambda t: re.sub(r"(sha=\w+ -->\n).*?(<details>)", r"\1\n\2", t, flags=re.S),
            "code inside the block": lambda t: t.replace("### Pending", "```ts\nconst x = 1\n```\n\n### Pending"),
            "block longer than a screen": lambda t: t.replace("### Pending", "- filler\n" * 70 + "\n### Pending"),
            "two start markers": lambda t: START + "\n" + t,
        }
        for name, mutate in mutants.items():
            mutated = mutate(block)
            if mutated == block:
                case(f"check rejects: {name}", False, "the mutation did not change the example")
                continue
            code, out, _ = run(tmp, "check", write(tmp, "mutant.md", mutated))
            case(f"check rejects: {name}", code == 1 and "ERROR" in out, f"exit {code}")

        code, first, _ = run(tmp, "put", body, b)
        case("put appends the block and keeps the person's text",
             code == 0 and first.startswith(PERSON.rstrip()) and first.count(START) == 1, f"exit {code}")
        p1 = write(tmp, "pr1.md", first)

        code, again, _ = run(tmp, "put", p1, b)
        case("put on a body with a block replaces it, never duplicates", code == 0 and again.count(START) == 1 and again == first)

        code, sha, _ = run(tmp, "sha", p1)
        case("sha reads the stamp", code == 0 and sha.strip() == "a1b2c3d", sha.strip())

        code, stamped, _ = run(tmp, "stamp", p1, "f4e5d6c0")
        p2 = write(tmp, "pr2.md", stamped)
        code2, sha2, _ = run(tmp, "sha", p2)
        case("stamp changes only the stamp",
             code == 0 and sha2.strip() == "f4e5d6c0" and stamped.replace("f4e5d6c0", "a1b2c3d") == first)

        code, _, _ = run(tmp, "stamp", p1, "not-a-sha")
        case("stamp refuses a value that is not a commit sha", code == 2, f"exit {code}")

        code, marks, _ = run(tmp, "docmarks", p1)
        lines = [ln for ln in marks.splitlines() if ln.strip()]
        case("docmarks lists only the decisions marked for the doc",
             code == 0 and len(lines) == 1 and "§ Minimum per cell" in lines[0], marks)

        code, _, _ = run(tmp, "get", body)
        case("get on a body without a block exits 3", code == 3, f"exit {code}")

        crlf = write(tmp, "crlf.md", first, newline="\r\n")
        code, out, _ = run(tmp, "put", crlf, b)
        code2, sha, _ = run(tmp, "sha", crlf)
        case("a CRLF body from the web editor is read and replaced",
             code == 0 and out.count("tlc-trace:start") == 1 and sha.strip() == "a1b2c3d")

        slashes = write(tmp, "slashes.md", block.replace("Why: zero", r"Why: C:\temp \1 zero"))
        code, out, _ = run(tmp, "put", body, slashes)
        case("backslashes in the block are written as they are", code == 0 and r"C:\temp \1 zero" in out)

        lone = write(tmp, "lone.md", first.replace(END, ""))
        code, out, err = run(tmp, "put", lone, b)
        case("put refuses a description with a start marker and no end",
             code == 1 and out == "" and "marker" in err, f"exit {code}")
        lone_end = write(tmp, "lone_end.md", first.replace(START, ""))
        code, out, _ = run(tmp, "put", lone_end, b)
        case("put refuses a description with an end marker and no start", code == 1 and out == "", f"exit {code}")

        utf16 = write(tmp, "utf16.md", first, encoding="utf-16")
        code, sha, err = run(tmp, "sha", utf16)
        case("a UTF-16 body (PowerShell 5 redirect) is read", code == 0 and sha.strip() == "a1b2c3d", err.strip()[-120:])

        env = dict(os.environ, PYTHONIOENCODING="cp1252")
        for args in (("get", p1), ("put", body, b), ("docmarks", p1)):
            code, out, err = run(tmp, *args, env=env)
            case(f"{args[0]} prints the arrow under a Windows console encoding",
                 code == 0 and "→" in out, err.strip()[-120:])

    total = passed + len(failures)
    if failures:
        print(f"selftest: {len(failures)} of {total} cases failed")
        return 1
    print(f"selftest: {total} cases passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
