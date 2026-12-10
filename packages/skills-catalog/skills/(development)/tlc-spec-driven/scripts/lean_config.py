"""
lean_config.py - what a feature's artifacts say the Verifier owes, read the same way by every gate.

Two facts decide it: whether the feature has a screen (the screen comparison), and whether plan.md's
`## Sources` marks a source binding (the binding-source comparison). The shape of a `Run` group and
of a proof that reads one lives here too. validate_checks.py, validate_verification.py and
check_proofs.py act on these, so they live in one place - two copies of the same rule drift until
one gate demands what the other does not.

Every function takes lines already stripped of fenced blocks.
"""

import os
import re

RUN_RE = re.compile(r"^\**\s*Run\s+([\w-]+)\s*\**\s*:\s*(.+)$", re.IGNORECASE)
RUN_PROOF_RE = re.compile(r"^run\s+([\w-]+)\s*\|\s*(.*)$", re.IGNORECASE)
BINDING_RE = re.compile(r"(?<![-\w])binding\b", re.IGNORECASE)
NOT_BINDING_RE = re.compile(r"\b(non|not)[- ]binding\b", re.IGNORECASE)
CAPTURE_RE = re.compile(r"`([^`\s]+\.(?:png|jpe?g|webp|gif))`", re.IGNORECASE)
SCREEN_CRITERION_RE = re.compile(r"\bSHALL\s+(?:NOT\s+)?(?:show|display|render|hide)\b", re.IGNORECASE)
PROOF_RE = re.compile(r"^\**\s*Proof\s*\**\s*:\s*`?browser\b", re.IGNORECASE)
CRITERION_RE = re.compile(r"^\s*\d+\.\s+(.*)$")
APPROVED_RE = re.compile(
    r"^\**\s*Approved\s*\**\s*:\s*\**\s*\d{4}-\d{2}-\d{2}\b.*\buser\s*:\s*[\"“][^\"”]*\S[^\"”]*[\"”]",
    re.IGNORECASE)
APPROVED_FILES = ("spec.md", "tasks.md")


def unapproved(fdir):
    """spec.md and tasks.md each owe `**Approved**: <date> - user: "<their words>"`. The approval is
    the user's, so it carries their words; the chat that held it does not survive a compaction."""
    missing = []
    for name in APPROVED_FILES:
        path = os.path.join(fdir, name)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as f:
            lines, in_fence = [], False
            for ln in f.read().splitlines():
                if ln.strip().startswith("```"):
                    in_fence = not in_fence
                elif not in_fence:
                    lines.append(ln.strip())
        if not any(APPROVED_RE.match(ln) for ln in lines):
            missing.append(name)
    return missing


def checks_file(fdir):
    """checks.md, or tasks.md (or spec.md with no tasks) where the spec-driven flow keeps `## Checks`."""
    for name in ("checks.md", "tasks.md", "spec.md"):
        path = os.path.join(fdir, name)
        if os.path.exists(path):
            return path
    return os.path.join(fdir, "checks.md")


def plan_file(fdir):
    """plan.md, or spec.md in the spec-driven flow."""
    for name in ("plan.md", "spec.md"):
        path = os.path.join(fdir, name)
        if os.path.exists(path):
            return path
    return os.path.join(fdir, "plan.md")


REQ_ID_RE = re.compile(r"^\|?\s*`?([A-Z][A-Z0-9]*-\d+)`?\s*\|")
CRIT_ID_RE = re.compile(r"^[*`\s]*([A-Z][A-Z0-9]*-\d+)\b[*`]*\s*[-:\u2013\u2014]?\s*")


def criterion_id(text):
    """The requirement ID a criterion starts with (`**COUNT-01** WHEN ...`), or None."""
    m = CRIT_ID_RE.match(text)
    return m.group(1) if m else None


def requirement_ids(spec_lines):
    """The requirement IDs the spec's criteria start with, in order. A spec written before 4.8 keeps
    them in a `## Requirement Traceability` table instead; that table is read when present."""
    out = []
    for text in plan_criteria(spec_lines):
        rid = criterion_id(text)
        if rid and rid not in out:
            out.append(rid)
    for s in _section(spec_lines, "Requirement Traceability"):
        m = REQ_ID_RE.match(s)
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return out


def names_id(text, rid):
    """True when `text` names the requirement `rid` - COUNT-1 is not COUNT-10."""
    return re.search(r"(?<![\w-])" + re.escape(rid) + r"(?!\d)", text) is not None


def read_runs(lines):
    """{name: command} for every `Run <name>: <command>` line."""
    runs = {}
    for ln in lines:
        m = RUN_RE.match(ln.strip())
        if m:
            runs[m.group(1)] = m.group(2).strip().strip("`").strip()
    return runs


def _section(lines, name):
    """The lines under a `#`/`##` heading named `name`, up to the next `#`/`##` heading."""
    out, inside = [], False
    for ln in lines:
        s = ln.strip()
        if re.match(r"^#{1,2}\s+\S", s):
            inside = re.match(r"^#{1,2}\s+" + re.escape(name) + r"\b", s, re.IGNORECASE) is not None
            continue
        if inside:
            out.append(s)
    return out


def plan_criteria(plan_lines):
    """The text of every numbered criterion under `## Criteria` (`## User Stories` in a spec)."""
    out = []
    for s in _section(plan_lines, "Criteria") or _section(plan_lines, "User Stories"):
        m = CRITERION_RE.match(s)
        if m:
            out.append(m.group(1))
    return out


def plan_has_screen(plan_lines, checks_lines=()):
    """True when the feature puts a screen in front of a user.

    A criterion that cites a capture or says the system SHALL show, display, render or hide
    something is a screen criterion; so is a `browser` proof in checks.md.
    """
    for text in plan_criteria(plan_lines):
        if CAPTURE_RE.search(text) or SCREEN_CRITERION_RE.search(text):
            return True
    return any(PROOF_RE.match(s.strip()) for s in checks_lines)


def plan_owes_pictures(plan_lines, checks_lines=()):
    """True when the feature owes running pictures: a criterion cites a capture, or a check is
    proven in the browser. A screen state no capture draws is proven by a test or a walk."""
    if any(CAPTURE_RE.search(text) for text in plan_criteria(plan_lines)):
        return True
    return any(PROOF_RE.match(s.strip()) for s in checks_lines)


def plan_marks_binding(plan_lines):
    """True when plan.md's `## Sources` marks a source binding (the binding-source comparison runs)."""
    return any(BINDING_RE.search(s) and not NOT_BINDING_RE.search(s) for s in _section(plan_lines, "Sources"))
