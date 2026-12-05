# Handoff: pymodaq — 2026-12-05 /optimize-merge (max 40 lines, overwrite each run)

## Done
- Sync: PR #34 (T-pymodaq_utils-M06) merged by the human; registry and plan updated.
- Nothing merged by this run.

## Blocked
- T-pymodaq-004 / PR #37 (run 2026-12-05-merge-T-pymodaq-004-r1): pr-reviewer approved (12 lines, no API,
  no behaviour change). The PR CI is red, but none of the failures come from this change:
  - compile-doc: apt-get got a 404 on a mesa .deb in "Setup compilation environment" (exit 100).
    This is an infrastructure fault; PR #34 failed the same way.
  - tests pyside6 3.12: segfault, KNOWN-UPSTREAM (upstream/dev has the same crash). Recorded as a ci-upstream finding.
  Local checks on head d198a0a54 passed: pyqt6 942 passed, pyside6 942 passed, flake8 0, layering OK.
- T-pymodaq-003 / PR #36 and T-pymodaq-001 / PR #35: open, waiting for the human.
- T-pymodaq-002: vetoed (qtpy has no PyQt6 QtStateMachine); the owner decides on a hard-rule-6 exception.

## Open findings (ranked)
1. compile-doc-apt-404: the docs workflow needs `apt-get update` (or `--fix-missing`) before installing.
   It blocks every PR's CI. The run filed it again under the key `compile-doc.yml|apt-get 404|exit 100`,
   which duplicates this finding.
2. The pyside6 segfault on CI is known upstream (tests-pymodaq.yml|tests (ubuntu-latest, pyside6)|crash, seen twice).
3. dev-agent-legacy-to-current-stale: no longer reproduces. The rebase on dev_agent with #34 merged
   gives 942 passed and 0 failed, so this finding can be closed.

## Next step
Owner: review PR #37. Its only red checks are the apt-get 404 and the upstream segfault, so it can be merged by hand.
Alternatively, fix finding 1 first and re-run `/optimize-merge T-pymodaq-004`.
T-005 and T-007 are approved and can go to /optimize-run. T-010 waits until T-001 (PR #35) merges.
