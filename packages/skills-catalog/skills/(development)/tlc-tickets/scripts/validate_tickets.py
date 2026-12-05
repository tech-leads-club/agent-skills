#!/usr/bin/env python3
"""Check a batch of tickets written by tlc-tickets.

Usage: python3 validate_tickets.py <file>

Each ticket starts with a heading "# T<n> · <title>". Exit 0 when there are
no errors (warnings allowed), 1 otherwise. Standard library only.
"""

import re
import sys

SECTIONS = {
    "problem": {"problem", "problema"},
    "criteria": {"criteria", "critérios", "criterios", "critérios de aceite", "acceptance criteria"},
    "limits": {"limits", "limites"},
    "decisions": {"decisions", "decisões", "decisoes"},
    "where": {"where to look", "onde olhar"},
    "open": {"open", "em aberto"},
}
FIELDS = {
    "source": {"source", "fonte"},
    "level": {"level", "nível", "nivel"},
    "depends": {"depends on", "depende de"},
    "size": {"size", "tamanho"},
}
NONE_WORDS = {"none", "nenhum", "nenhuma", "-"}

HEADING = re.compile(r"^# T(\d+)\b\s*[·:\-–]?\s*(.*)$")
FIELD = re.compile(r"^\*\*([^*:]+):\*\*\s*(.*)$")
SECTION = re.compile(r"^##\s+(.+?)\s*$")
CHECKBOX = re.compile(r"^\s*-\s*\[[ xX]\]\s+\S")
BULLET = re.compile(r"^\s*-\s+\S")
QUOTED = re.compile(r"[\"“«][^\"”»]+[\"”»]")
ATTRIBUTION = re.compile(r"\((?=[^)]*\w)(?:[^()]|\([^()]*\))+\)\s*\.?\s*$")
NO_DECISION = re.compile(r"^\s*-\s*(none in the source|nenhuma na fonte)\s*\.?\s*$", re.I)
TECH_NAMES = re.compile(r"\b(?:node|next|nuxt|vue|react|express|nest|three|d3|chart|alpine|ember|backbone)\.js\b", re.I)
BLOCKING = re.compile(r"\b(blocking|bloqueante|bloqueia)\b", re.I)
NOT_BLOCKING = re.compile(r"\b(not|non|n[aã]o)[\s-]+(blocking|bloqueante|bloqueia)\b", re.I)
URL = re.compile(r"https?://\S+")
PATH = re.compile(r"(?<![\w@])(?:[\w.-]+/)+[\w.-]+\.\w{1,5}\b|\b[\w-]+\.(?:tsx?|jsx?|py|go|rb|java|kt|cs|sql|vue|svelte|php|rs)\b")
CRITERION_ID = re.compile(r"^\s*-\s*\[[ xX]\]\s+T(\d+)-C(\d+)\b\s*(?:\[[^\]]*\]\s*)?(.*)$")
EARS_RESPONSE = re.compile(r"\b(shall|deve)\b", re.I)
EARS_IF = re.compile(r"^(if|se)\b", re.I)
EARS_THEN = re.compile(r"\b(then|ent[aã]o)\b", re.I)
GWT = re.compile(r"\b(given|dado)\b.*\b(when|quando)\b.*\b(then|ent[aã]o)\b", re.I)
EXTERNAL_KEY = re.compile(r"^(?:[A-Z][A-Z0-9]+-\d+|#\d+)$")


def kind(name, table):
    name = name.strip().lower()
    for key, aliases in table.items():
        if name in aliases:
            return key
    return None


def split_tickets(text):
    tickets, current, preamble = [], None, []
    for line in text.splitlines():
        m = HEADING.match(line)
        if m:
            current = {"id": int(m.group(1)), "title": m.group(2).strip(), "lines": []}
            tickets.append(current)
        elif current is None:
            preamble.append(line)
        else:
            current["lines"].append(line)
    return tickets, preamble


def parse(ticket):
    fields, sections, unknown = {}, {}, []
    section = None
    for line in ticket["lines"]:
        if line.strip() == "---":
            continue
        s = SECTION.match(line)
        if s:
            section = kind(s.group(1), SECTIONS)
            if section is None:
                unknown.append(s.group(1))
                section = "_unknown"
            sections.setdefault(section, [])
            continue
        f = FIELD.match(line.strip())
        if f and section is None:
            key = kind(f.group(1), FIELDS)
            if key:
                fields[key] = f.group(2).strip()
            continue
        if section:
            sections[section].append(line)
    return fields, sections, unknown


def has_text(lines):
    return any(l.strip() for l in lines)


def check(text):
    errors, warnings = [], []
    tickets, preamble = split_tickets(text)
    if not tickets:
        return ["no ticket found: each ticket starts with '# T1 · Title'"], []
    if any(l.strip() and l.strip() != "---" for l in preamble):
        warnings.append("text before the first ticket is ignored")

    ids = [t["id"] for t in tickets]
    if ids != list(range(1, len(tickets) + 1)):
        errors.append(f"tickets must be numbered T1..T{len(tickets)} in order, found {ids}")
    known = set(ids)

    for t in tickets:
        tid = f"T{t['id']}"
        fields, sections, unknown = parse(t)

        def err(msg):
            errors.append(f"{tid}: {msg}")

        def warn(msg):
            warnings.append(f"{tid}: {msg}")

        if not t["title"]:
            err("title is empty")

        source = fields.get("source")
        if not source:
            err("missing **Source:** line")
        elif " @ " not in source or not source.split(" @ ", 1)[1].strip():
            err("**Source:** needs '<where> @ <commit, version or date>'")
        elif not URL.search(source) and PATH.search(source.split(" @ ", 1)[0]):
            warn("**Source:** is a file path; if the repository has a remote, use a permalink at the commit so the board reader can open it")

        level = None
        raw_level = fields.get("level")
        if not raw_level:
            err("missing **Level:** line")
        else:
            m = re.match(r"\s*([012])\b", raw_level)
            if not m:
                err("**Level:** must start with 0, 1 or 2")
            else:
                level = int(m.group(1))

        deps = fields.get("depends")
        if deps is None:
            err("missing **Depends on:** line (use 'none')")
        else:
            for dep in [d.strip() for d in deps.split(",") if d.strip()]:
                if dep.lower() in NONE_WORDS:
                    continue
                m = re.fullmatch(r"T(\d+)", dep)
                if m:
                    n = int(m.group(1))
                    if n == t["id"]:
                        err(f"depends on itself ({dep})")
                    elif n not in known:
                        err(f"depends on {dep}, which is not in this batch")
                    elif n >= t["id"]:
                        err(f"depends on {dep}: number tickets in dependency order, so a ticket only depends on earlier ones")
                elif not EXTERNAL_KEY.match(dep):
                    err(f"dependency '{dep}' is not T<n>, a tracker key like ABC-12 or #34, or 'none'")

        for name in ("problem", "criteria", "limits"):
            if not has_text(sections.get(name, [])):
                err(f"section '{name}' is missing or empty")
        limits = " ".join(sections.get("limits", [])).lower()
        if has_text(sections.get("limits", [])):
            if not re.search(r"out of scope|fora de escopo", limits):
                err("Limits need an 'Out of scope:' line")
            if not re.search(r"must never|nunca", limits):
                err("Limits need a 'Must never:' line")
        if sections.get("criteria") is not None and not any(CHECKBOX.match(l) for l in sections["criteria"]):
            err("criteria need at least one '- [ ]' item")
        seen_ids = set()
        for l in sections.get("criteria", []):
            if not CHECKBOX.match(l):
                continue
            m = CRITERION_ID.match(l)
            if not m:
                err(f"criterion needs an ID '{tid}-C<n>' after the checkbox: {l.strip()}")
                continue
            if int(m.group(1)) != t["id"]:
                err(f"criterion ID T{m.group(1)}-C{m.group(2)} belongs to another ticket")
            cid = int(m.group(2))
            if cid in seen_ids:
                err(f"criterion ID {tid}-C{cid} is repeated")
            seen_ids.add(cid)
            body = m.group(3).strip()
            ears = bool(EARS_RESPONSE.search(body)) and (not EARS_IF.match(body) or bool(EARS_THEN.search(body)))
            if not ears and not GWT.search(body):
                err(f"{tid}-C{cid} is not EARS ('WHEN ..., the system SHALL ...', 'IF ..., THEN ...') or Given/When/Then: {body}")
        n_criteria = sum(1 for l in sections.get("criteria", []) if CHECKBOX.match(l))
        if n_criteria > 12:
            warn(f"{n_criteria} criteria: is this one reviewable pull request?")

        bullets = [l for l in sections.get("decisions", []) if BULLET.match(l)]
        decisions = [l for l in bullets if not NO_DECISION.match(l)]
        if level is not None and level >= 1:
            if not bullets:
                err("level 1 and 2 need a 'Decisions' section: quoted decisions, or '- none in the source'")
            for l in decisions:
                if not QUOTED.search(l) or not ATTRIBUTION.search(l):
                    err(f"decision must be '- \"<source's words>\" (<who>, <where>)': {l.strip()}")
        if level == 0 and decisions:
            warn("has decisions: if the person who picks it up cannot ask, use level 1")

        where = sections.get("where")
        if level is not None and level < 2 and where is not None:
            err("'Where to look' is for level 2 only")
        if level == 2 and not has_text(where or []):
            err("level 2 needs a 'Where to look' section with hints")

        for name, lines in sections.items():
            if name in ("where", "decisions"):
                continue
            in_fence = False
            for l in lines:
                if l.strip().startswith("```"):
                    in_fence = not in_fence
                    warn(f"code block in '{name}': a ticket says what, not how")
                    continue
                hits = PATH.findall(TECH_NAMES.sub("", URL.sub("", l)))
                if hits:
                    err(f"file path in '{name}' ({', '.join(hits)}): paths age; only 'Where to look' (level 2) may hold them")

        blocking = [l for l in sections.get("open", []) if BLOCKING.search(NOT_BLOCKING.sub("", l))]
        if blocking:
            warn(f"{len(blocking)} blocking open question(s): not ready to be picked up")
        for name in unknown:
            warn(f"unknown section '{name}'")

    return errors, warnings


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) != 2:
        print(__doc__.strip())
        return 2
    with open(sys.argv[1], encoding="utf-8") as fh:
        errors, warnings = check(fh.read())
    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")
    print("FAIL" if errors else "PASS", f"({len(errors)} errors, {len(warnings)} warnings)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
