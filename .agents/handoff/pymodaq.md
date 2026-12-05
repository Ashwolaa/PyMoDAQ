# Handoff: pymodaq — 2026-12-05 /optimize-merge (max 40 lines, overwrite each run)

## Done
- `merge.py sync`: PR #39 (T-pymodaq-007, tooltip) was merged by the human; registry updated.
- T-pymodaq-011 (run 2026-12-05-merge-T-pymodaq-011-r2): rebased on dev_agent (no branch file touched),
  static checks green, pr-reviewer approve (same patch as r1, no public API or behaviour change).
  PR #41 opened, CI green (tests-pymodaq, typing, compile-doc). Not auto-merged: touches a UI scope.
- No PR merged by the agents this run.

## Awaiting the human
- PR #40 (T-pymodaq-010, enum members instead of raw strings, UI scope, CI green).
- PR #41 (T-pymodaq-011, None sentinel for mutable defaults in BatchManager, BatchScanner, PIDRunner;
  UI scope, CI green).

## Open findings (ranked)
1. pyside6-suite-abort-gc: local PySide6 suite sometimes aborts in tests/conftest.py:28 (gc.collect in
   teardown), on base too. [risk: medium]
2. `pid_controller.py:809,832` — PIDRunner IndexError with default (empty) setpoints when Nsetpoints >= 1.
   Pre-existing. Filed twice in findings.jsonl (lines 50 and 63). [risk: medium]
3. task.py:backend_checks|crash-dump-truncated: only 400 chars of a crash kept. [risk: low, tooling]
4. closing_behaviour_test.py, scan_average_test.py::test_average_cannot_be_set_for_a_spread_scan: flaky under
   PySide6. [risk: low]
5. shared_ui.py|scripting-ux-gaps: switch_scripting gives no feedback outside LECOComponentMixin. Unverified. [risk: low]
6. Tooling: `merge.py sync` updates registry.jsonl but does not commit it, so `merge.py start` refuses the
   dirty worktree; the coordinator committed it by hand this run. [risk: low, tooling]

## Blocked
- T-pymodaq-002: vetoed (qtpy has no PyQt6 QtStateMachine). Owner decides on a hard-rule-6 exception.
- T-pymodaq-006: vetoed (not status colours). T-pymodaq-008: vetoed, needs re-scoping as root cause.

## Next step
Human: review and merge PR #40, then PR #41.

## Evidence
- review: .agents/reports/pymodaq/2026-12-05-pr-review-T-pymodaq-011-r2.md
- static after rebase: flake8 0, layering 3 passed, merge_gate lint OK (19 changed lines)
