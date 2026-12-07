# Handoff: pymodaq_utils — 2026-12-07 (/optimize-merge T-pymodaq_utils-027)

## Done
- Nothing merged this run (no PR opened).

## Blocked
- T-pymodaq_utils-027 (BaseConfig docstrings): pr-reviewer verdict "changes" (report:
  .agents/reports/pymodaq_utils/2026-12-07-pr-review-T-pymodaq_utils-027-r1.md). Direction was right (code order verified:
  migrate in memory, back up the unmigrated file, atomic write; no code line changed). Fixes needed, docstring only:
  1. config.py:427 is 172 chars; re-wrap to 120.
  2. config.py:646-647 are 121/122 chars; re-wrap.
  3. config.py:554-556: "backed up if a value was reset or a migration ran" is wrong when a migration leaves the dict
     unchanged (`config == original` returns (None, True) early: no backup, no warning). Say "if the file changed".
- T-pymodaq_utils-026 vetoed as scoped (needs re-scope by the human).
- PR #66 (T-025) waits for a second decider approval or a human merge.

## Next step
`/optimize-run T-pymodaq_utils-027` (rework with spec-docs on the same branch, applying the 3 fixes), then
`/optimize-merge T-pymodaq_utils-027`. Then T-028 (test-audit pilot, report only).

## Evidence
- checks on rebased head: flake8 blocking 0; layering 3 passed; merge_gate lint OK (11 changed lines)
