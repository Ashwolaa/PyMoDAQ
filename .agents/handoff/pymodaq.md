# Handoff: pymodaq — 2026-12-05 /optimize-merge (max 40 lines, overwrite each run)

## Done
- No PR merged by this run.
- T-pymodaq-007 (run 2026-12-05-merge-T-pymodaq-007-r1): rebased on dev_agent (static checks OK), pr-reviewer
  approved it (report .agents/reports/pymodaq/2026-12-05-pr-review-T-pymodaq-007-r1.md), PR #39 is ready and its CI
  is green (compile-doc, tests-pymodaq, typing). merge_gate kept it for the human because it touches a UI scope.
- Earlier: PRs #35-#38 (T-001, T-003, T-004, T-005) were merged by the human.

## Open findings (ranked)
1. pyside6-suite-abort-gc: the local PySide6 suite aborts in tests/conftest.py:28 (the `gc.collect` in
   pytest_runtest_teardown), on base too; 3 of 4 runs aborted in the last /optimize-run. [risk: medium]
2. task.py:backend_checks|crash-dump-truncated: only 400 chars of a crash are kept, and there is no comparison with
   the base on a crash, so a pre-existing abort blocks `finish`. [risk: low, tooling]
3. closing_behaviour_test.py|flaky-pyside6: 2 tests ERROR, then pass on rerun. [risk: low]
4. shared_ui.py|scripting-ux-gaps: switch_scripting gives no feedback outside a LECOComponentMixin; the Dashboard
   toggle also connects every device. Unverified. [risk: low]
5. pr-reviewer note (not blocking): the new T-007 tooltip names only the two in-app ways to start a Coordinator; an
   external `python -m pyleco.coordinators.coordinator` works too.

## Blocked
- T-pymodaq-002: vetoed (qtpy has no PyQt6 QtStateMachine). The owner has to decide on a hard-rule-6 exception.
- T-pymodaq-006: vetoed (these are not status colours). T-pymodaq-008: vetoed, needs re-scoping as root cause.

## Next step
The human reviews and merges PR #39 (T-pymodaq-007, tooltip only, UI scope). Then /optimize-run T-pymodaq-010 and
T-pymodaq-011.
