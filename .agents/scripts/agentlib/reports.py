"""pr-reviewer reports (`.agents/reports/<package>/<date>-pr-review-<task-id>[-r<N>].md`).

They start with the four header lines `verdict:`, `public_api:`, `behaviour_change:`, `fails_without_fix:`, end with
`summary: <one sentence>`, and list problems outside the reviewed change as `outside: <key> | <title>` lines, which
merge.py files as findings (rules.md 18).
"""
import re
from pathlib import Path

from _common import AGENTS_DIR

HEADER = ("verdict", "public_api", "behaviour_change", "fails_without_fix")


def header(path) -> dict:
    """The header fields; the first occurrence wins (a later 'verdict:' in the body must not override it)."""
    out = {}
    for m in re.finditer(r"^([a-z_]+):\s*(\S+)", Path(path).read_text(), re.M):
        if m.group(1) in HEADER:
            out.setdefault(m.group(1), m.group(2).strip("`*").lower())
    return out


def summary(path) -> str:
    m = re.search(r"^summary:\s*(.*)$", Path(path).read_text(), re.M)
    return m.group(1).strip() if m else ""


def notes(path, limit=8) -> list:
    """Finding lines that cite a path:line."""
    return [l for l in Path(path).read_text().splitlines() if re.match(r"^\s*[-*] .*:\d+", l)][:limit]


def choices(path) -> str:
    """The text of the report's `## Choices and why` section: what was chosen, what else was possible, why. Empty if absent."""
    m = re.search(r"^## Choices and why[^\n]*\n(.*?)(?=^## |^summary:|\Z)", Path(path).read_text(), re.M | re.S)
    return m.group(1).strip() if m else ""


def outside(path) -> list:
    """[(key, title)] from `outside: <key> | <title>` lines."""
    out = []
    for m in re.finditer(r"^outside:\s*(.+?)\s+\|\s+(.+)$", Path(path).read_text(), re.M):  # keys may hold '|' 
        out.append((m.group(1).strip(), m.group(2).strip()))
    return out


def round_of(path) -> int:
    """Review round of a report: `-r<N>` in the name, 1 for the older names without it."""
    m = re.search(r"-r(\d+)\.md$", Path(path).name)
    return int(m.group(1)) if m else 1


def for_task(package, task_id) -> list:
    """The task's review reports, oldest round first. Not a plain sort: 'X-r2.md' sorts before 'X.md' ('-' < '.'),
    which made an r1 report look like the latest one."""
    found = (AGENTS_DIR / "reports" / package).glob(f"*-pr-review-{task_id}*.md")
    return sorted(found, key=lambda p: (round_of(p), p.name))


def changes_rounds(package, task_id) -> int:
    return sum(1 for p in for_task(package, task_id) if header(p).get("verdict") == "changes")


MAX_REWORK_ROUNDS = 4  # hard cap, whatever the trend


def finding_count(path) -> int:
    """Items of the report's `## Findings` (or older: `## Required changes`) section, whatever text follows on the heading line (`## Findings (what to change)`): bullets or numbered lines.
    Several such sections add up (a r2 report also lists the r1 findings under `## r1 findings`, which is not counted)."""
    text = Path(path).read_text()
    total = 0
    for m in re.finditer(r"^## (?:Findings|Required changes)[^\n]*\n(.*?)(?=^## |^summary:|\Z)", text, re.M | re.S):
        total += len([l for l in m.group(1).splitlines() if re.match(r"^\s*(?:[-*]|\d+[.)]) ", l)])
    return total


def rework_allowed(package, task_id, extra=0) -> tuple:
    """(allowed, why). A rework round is allowed while the review converges: the first two are free; after that only
    when the latest `changes` report has strictly fewer findings than the one before, up to MAX_REWORK_ROUNDS.
    A flat or growing count means the specialist does not understand the review: the task goes to the human."""
    changes = [p for p in for_task(package, task_id) if header(p).get("verdict") == "changes"]
    n = len(changes)
    if n < 2:
        return True, f"round {n + 1}"
    if n < 2 + extra:  # the owner granted `extra` more rounds in the plan (`- extra_rounds: N`), whatever the trend
        return True, f"owner-granted round {n + 1} (extra_rounds: {extra})"
    if n >= MAX_REWORK_ROUNDS:
        return False, f"{n} rounds said changes (cap {MAX_REWORK_ROUNDS})"
    last, before = finding_count(changes[-1]), finding_count(changes[-2])
    if last == 0 or before == 0:  # a `changes` verdict with nothing countable: the format is unknown, not "converged"
        return False, f"cannot read the findings of the last two reviews ({before}, {last}): the human decides"
    if last < before:
        return True, f"findings {before} -> {last}: converging, round {n + 1}"
    return False, f"findings {before} -> {last}: not converging after {n} rounds"
