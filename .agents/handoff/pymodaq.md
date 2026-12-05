# Handoff: pymodaq — 2026-12-05 /optimize-run T-pymodaq-005 (max 40 lines, overwrite each run)

## Done
- T-pymodaq-005 (run 2026-12-05-run-T-pymodaq-005): branch agent/pymodaq/hygiene/2026-12-05-remove-three-duplicate,
  head f95b94f26, pushed, no PR yet. 3 files, 9 changed lines: the second `'removable': True` key removed in
  remote_manager.py (x3), the duplicate `register_scanners` import removed from `pymodaq/__init__.py` (plus one blank
  line, to avoid an E303 warning), and the duplicate `ThreadCommand` import removed from daq_move_ui/ui_base.py.

## Open findings (ranked)
1. compile-doc-apt-404: the docs workflow needs `apt-get update` before installing. It blocks every PR's CI,
   including the future PR for T-005. [risk: low]
2. The pyside6 segfault on CI is KNOWN-UPSTREAM (tests-pymodaq.yml|tests (ubuntu-latest, pyside6)|crash).
3. The local pyside6 suite takes 12.6 min, against 4.8 min for pyqt6 with the same 942 tests. This is
   unexplained (not investigated).
4. dev-agent-legacy-to-current-stale: no longer reproduces and can be closed.

## Blocked
- T-pymodaq-004 / PR #37: approved by pr-reviewer. Its CI is red only because of finding 1 and the upstream segfault,
  so the human can merge it.
- T-pymodaq-003 / PR #36 and T-pymodaq-001 / PR #35: waiting for the human.
- T-pymodaq-002: vetoed (qtpy has no PyQt6 QtStateMachine). The owner has to decide on a hard-rule-6 exception.

## Next step
`/optimize-merge T-pymodaq-005`. After that, T-007 (approved) can go to /optimize-run.
T-010 waits until T-001 (PR #35) is merged.

## Evidence
- tests: task.py checks: flake8 blocking 0; layering 3 passed; merge_gate lint OK;
  pyqt6 942 passed / 16 skipped; pyside6 942 passed / 16 skipped (head f95b94f26)
- coverage diff: n/a (no test change)
- screenshots: n/a
