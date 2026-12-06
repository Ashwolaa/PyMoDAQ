# Handoff: pymodaq — 2026-12-06 /optimize-run T-pymodaq-012 (max 40 lines, overwrite each run)

## Done
- T-pymodaq-012 (run 2026-12-06-run-T-pymodaq-012): None sentinels for mutable defaults in module_saving.py (_add_module),
  RemoteManager.__init__, scanner/utils.py, DataScan. Commit 6b66f76c7 on agent/pymodaq/hygiene/2026-12-06, pushed, no PR yet.
- Local checks green: flake8 0, layering 3 passed, merge_gate lint OK (20 lines), pyqt6 942 passed, pyside6 942 passed.
- Earlier: PR #39 merged by the human; PRs #40, #41 open (UI scope, CI green).

## Awaiting the human
- `/optimize-merge T-pymodaq-012` (pr-reviewer, then PR). PRs #40 and #41 still await review.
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
Human: `/optimize-merge T-pymodaq-012`; review and merge PR #40, then PR #41.

## Evidence
- specialist note: overshoot/utils.py:19 left out as planned; PySide6 specialist run crashed once (known segfault), the scripted check passed.
