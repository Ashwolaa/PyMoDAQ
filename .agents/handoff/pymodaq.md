# Handoff: pymodaq — 2026-12-05 /optimize-run T-pymodaq-007 (max 40 lines, overwrite each run)

## Done
- T-pymodaq-007 (run 2026-12-05-run-T-pymodaq-007): the "Enable scripting" tooltip in utils/shared_ui.py:46-47 now
  says the action needs a running LECO Coordinator. Branch agent/pymodaq/uiux/2026-12-05 (head 675dfa0e8) is pushed,
  with no PR yet. The diff is 3 lines, string only.
- Earlier: PRs #35-#38 (T-001, T-003, T-004, T-005) were merged by the human.

## Open findings (ranked)
1. pyside6-suite-abort-gc: the local PySide6 suite aborts in tests/conftest.py:28 (the `gc.collect` in
   pytest_runtest_teardown). This also happens on base 7ab8f7f87. 3 of 4 runs aborted this time, so it is not rare any more. [risk: medium]
2. task.py:backend_checks|crash-dump-truncated: only 400 chars of a crash are kept, so the stack is lost, and
   there is no comparison with the base on a crash. Because of this, a pre-existing abort blocks `finish`. [risk: low, tooling]
3. closing_behaviour_test.py|flaky-pyside6: 2 tests ERROR, then pass on rerun. [risk: low]
4. shared_ui.py|scripting-ux-gaps: switch_scripting does nothing and gives no feedback outside a LECOComponentMixin, and
   the Dashboard toggle also connects every device. Both are unverified by the coordinator. [risk: low]
5. compile-doc apt 404: fixed on dev_agent (see the previous run).

## Blocked
- T-pymodaq-002: vetoed (qtpy has no PyQt6 QtStateMachine). The owner has to decide on a hard-rule-6 exception.
- T-pymodaq-006: vetoed (these are not status colours). T-pymodaq-008: vetoed, needs re-scoping as root cause.

## Next step
/optimize-merge T-pymodaq-007. After that: /optimize-run T-pymodaq-010 (PR #35 is merged) and T-pymodaq-011.

## Evidence
- static: flake8 0, layering 3 passed, merge_gate lint OK (3 lines, product files only).
- pyqt6: 942 passed, 16 skipped (296 s).
- pyside6: 3 runs Aborted. The base also aborted at the same conftest line, in /tmp/t007-base-pyside6.log.
  The 4th run gave 940 passed, 16 skipped, and 2 flaky errors that passed on rerun (822 s).
- screenshots: none (only the tooltip text changed). Before: "Enable usage of scripting to control this component.
  Also runs a Coordinator"
