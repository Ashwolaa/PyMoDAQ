# Handoff: pymodaq — 2026-12-05 /optimize-run T-pymodaq-010 (max 40 lines, overwrite each run)

## Done
- T-pymodaq-010 (run 2026-12-05-run-T-pymodaq-010): spec-refactor replaced 5 raw status strings with enum members
  (daq_viewer.py:1265,1290 -> ThreadStatusViewer.GRAB / GRAB_STOPPED; move_utility_classes.py:634,640,643 ->
  ThreadStatusMove.OUT_OF_BOUNDS, sites found by content after T-001). Commit acf5e554c on
  agent/pymodaq/refactor/2026-12-05, pushed; no PR yet (opened by /optimize-merge after pr-reviewer).
- Still waiting for the human: PR #39 (T-pymodaq-007, tooltip only, UI scope, CI green).

## Open findings (ranked)
1. pyside6-suite-abort-gc: the local PySide6 suite sometimes aborts in tests/conftest.py:28 (`gc.collect` in
   pytest_runtest_teardown), on base too. This run's PySide6 suite did not abort (942 passed). [risk: medium]
2. task.py:backend_checks|crash-dump-truncated: only 400 chars of a crash are kept, and a crash is not compared
   with the base, so a pre-existing abort blocks `finish`. [risk: low, tooling]
3. closing_behaviour_test.py|flaky-pyside6: 2 tests ERROR, then pass on rerun. [risk: low]
4. shared_ui.py|scripting-ux-gaps: switch_scripting gives no feedback outside a LECOComponentMixin; the Dashboard
   toggle also connects every device. Unverified. [risk: low]

## Blocked
- T-pymodaq-002: vetoed (qtpy has no PyQt6 QtStateMachine). The owner decides on a hard-rule-6 exception.
- T-pymodaq-006: vetoed (these are not status colours). T-pymodaq-008: vetoed, needs re-scoping as root cause.

## Next step
/optimize-merge T-pymodaq-010, then /optimize-run T-pymodaq-011 (approved by the owner 2026-12-04).

## Evidence
- tests: task.py checks static -> flake8 0, layering 3 passed, merge_gate lint OK (10 changed lines)
- tests: pyqt6 pymodaq -> 942 passed, 16 skipped (300 s); pyside6 pymodaq -> 942 passed, 16 skipped (763 s)
- coverage diff: not measured (no test change)
- screenshots: none (no UI change)
