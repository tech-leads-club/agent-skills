#!/usr/bin/env python3
"""Read and write the tlc-trace block in a pull request description.

The block lives between <!-- tlc-trace:start --> and <!-- tlc-trace:end -->.
Text outside the markers belongs to the person and is never changed.

Commands (FILE is a pull request body saved to disk, BLOCK is a block file):
  get FILE            print the block (markers included); exit 3 if absent
  put FILE BLOCK      print FILE with its block replaced by BLOCK (appended if absent)
  sha FILE            print the commit stamp of the block; exit 3 if absent
  stamp FILE SHA      print FILE with the block stamp set to SHA
  docmarks FILE       print the decision lines marked with an arrow to the doc
  check BLOCK         validate a block file; exit 1 with errors listed

put exits 1 without writing when the description holds one marker without the other.
"""
import re
import sys

START = "<!-- tlc-trace:start -->"
END = "<!-- tlc-trace:end -->"
STAMP = re.compile(r"<!-- tlc-trace:sha=([0-9a-f]{7,40}) -->")
BLOCK = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
CRITERIA = re.compile(r"^###\s+Criteria\s*$", re.M | re.I)
DECISIONS = re.compile(r"^###\s+Decisions\s*$", re.M | re.I)
DOCMARK = re.compile(r"(→|->)\s*doc\s*§", re.I)


def read(path):
    """Read a UTF-8 file; a UTF-16 one (PowerShell 5 redirects write it) is decoded too."""
    with open(path, "rb") as f:
        data = f.read()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    return data.decode("utf-8-sig")


def lone_marker(body):
    """A start without its end, or an end without its start: the person edited the markers."""
    return find(body) is None and (START in body or END in body)


def find(body):
    m = BLOCK.search(body)
    return m.group(0) if m else None


def wrap(block):
    block = block.strip()
    if not block.startswith(START):
        block = START + "\n" + block
    if not block.endswith(END):
        block = block + "\n" + END
    return block


def check(block):
    errors = []
    block = wrap(block)
    if block.count(START) != 1 or block.count(END) != 1:
        errors.append("the block must have exactly one start and one end marker")
    if not STAMP.search(block):
        errors.append("missing stamp line <!-- tlc-trace:sha=<commit> -->")
    inner = block[len(START):-len(END)]
    if "<details>" not in inner or "</details>" not in inner:
        errors.append("missing <details> ... </details> around the full delivery")
    else:
        visible = STAMP.sub("", inner.split("<details>", 1)[0]).strip()
        if not visible:
            errors.append("nothing visible above <details>: write the summary lines")
        if not re.search(r"</summary>\n\s*\n", inner):
            errors.append("put a blank line after </summary> or GitHub will not render the Markdown inside")
    if "<summary>" not in inner:
        errors.append("missing <summary> line")
    if not CRITERIA.search(inner):
        errors.append("missing '### Criteria' section (headings stay in English)")
    if not DECISIONS.search(inner):
        errors.append("missing '### Decisions' section (write 'none' when there are none)")
    if "```" in inner:
        errors.append("code fence inside the block: no code in the delivery")
    lines = inner.count("\n")
    if lines > 60:
        errors.append(f"block has {lines} lines: it should fit on one screen")
    return errors


def main(argv):
    # UTF-8 on any console, and no "\n" -> "\r\n" translation on Windows: put and stamp
    # print the person's description back, and its line endings must stay as they were.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace", newline="\n")
    if len(argv) < 3 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0 if len(argv) > 1 else 2
    cmd = argv[1]
    if cmd == "get":
        block = find(read(argv[2]))
        if block is None:
            return 3
        print(block)
    elif cmd == "put" and len(argv) == 4:
        body, block = read(argv[2]), wrap(read(argv[3]))
        if lone_marker(body):
            print("ERROR: the description has a tlc-trace marker without its pair; "
                  "restore the missing marker or remove the old block by hand, then run put again",
                  file=sys.stderr)
            return 1
        if find(body) is not None:
            body = BLOCK.sub(lambda _: block, body, count=1)
        else:
            body = (body.rstrip() + "\n\n" if body.strip() else "") + block + "\n"
        sys.stdout.write(body)
    elif cmd == "sha":
        block = find(read(argv[2]))
        m = STAMP.search(block) if block else None
        if not m:
            return 3
        print(m.group(1))
    elif cmd == "stamp" and len(argv) == 4:
        sha = argv[3]
        if not re.fullmatch(r"[0-9a-f]{7,40}", sha):
            print(f"not a commit sha: {sha}", file=sys.stderr)
            return 2
        body = read(argv[2])
        block = find(body)
        if block is None:
            return 3
        new = STAMP.sub(f"<!-- tlc-trace:sha={sha} -->", block, count=1)
        if new == block:
            new = block.replace(START, f"{START}\n<!-- tlc-trace:sha={sha} -->", 1)
        sys.stdout.write(body.replace(block, new, 1))
    elif cmd == "docmarks":
        block = find(read(argv[2]))
        if block is None:
            return 3
        for line in block.splitlines():
            if DOCMARK.search(line):
                print(line.strip())
    elif cmd == "check":
        errors = check(read(argv[2]))
        for e in errors:
            print(f"ERROR: {e}")
        if errors:
            return 1
        print("PASS")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
