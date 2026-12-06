# Handoff: pymodaq (2026-12-07, /optimize-merge T-pymodaq-014)

## Done
- T-pymodaq-014: pr-reviewer r2 approved (r1 findings fixed: icon reset after untick, new test that fails without the fix).
  PR #62 opened/readied; CI green except the known-upstream PySide6 segfault (rerun once, still crashed; recorded in findings).
- Branch agent/pymodaq/uiux/2026-12-06-feedback-when-the rebased on dev_agent (no touched files), static checks ok.

## Blocked
- T-pymodaq-002, -006, -008, -016 (see plans). Nothing new.

## Awaiting the human
- PR #62 (T-pymodaq-014): touches tests and a UI scope, no auto-merge.
- PR #60 (tool, task.py guard), PRs #54, #55, #59 (UI scope).

## Caveats
- dashboard.py:288 (scripting fan-out to every device) deliberately left out: unverified, behaviour change.

## Next step
- Human reviews PR #62 first (oldest-first: #54, #55, #59, #60, #62).
