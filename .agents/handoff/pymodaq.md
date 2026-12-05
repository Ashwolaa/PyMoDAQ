# Handoff: pymodaq — 2026-12-05 /optimize-run T-pymodaq-011 (max 40 lines, overwrite each run)

## Done
- T-pymodaq-011 (run 2026-12-05-run-T-pymodaq-011): spec-refactor commit 813867f4f on
  agent/pymodaq/refactor/2026-12-05-none-sentinel-for (pushed, no PR yet). BatchManager/BatchScanner
  actuators/detectors and PIDRunner setpoints/params default to None (Optional hint), `x = [] if x is None else x`
  ({} for params). Signatures unchanged. 2 files, +13/-6.

## Awaiting the human
- PR #39 (T-pymodaq-007, tooltip only, UI scope, CI green).
- PR #40 (T-pymodaq-010, enum members instead of raw strings, UI scope, CI green).

## Open findings (ranked)
1. pyside6-suite-abort-gc: local PySide6 suite sometimes aborts in tests/conftest.py:28 (gc.collect in
   teardown), on base too. [risk: medium]
2. `pid_controller.py:809,832` — PIDRunner IndexError with default (empty) setpoints when Nsetpoints >= 1;
   :832 uses setpoints[0] for every PID (unverified intent). Pre-existing. [risk: medium]
3. task.py:backend_checks|crash-dump-truncated: only 400 chars of a crash kept, not compared with base. [risk: low, tooling]
4. closing_behaviour_test.py and scan_average_test.py::test_average_cannot_be_set_for_a_spread_scan: flaky
   under PySide6 (fail, then pass on rerun). [risk: low]
5. shared_ui.py|scripting-ux-gaps: switch_scripting gives no feedback outside LECOComponentMixin. Unverified. [risk: low]

## Blocked
- T-pymodaq-002: vetoed (qtpy has no PyQt6 QtStateMachine). Owner decides on a hard-rule-6 exception.
- T-pymodaq-006: vetoed (not status colours). T-pymodaq-008: vetoed, needs re-scoping as root cause.

## Next step
Human: `/optimize-merge T-pymodaq-011`; review and merge PR #39, then PR #40.

## Evidence
- static: flake8 0, layering 3 passed, merge_gate lint OK (19 changed lines, product files only, trailers)
- pyqt6: 942 passed, 16 skipped
- pyside6: 941 passed + 1 flaky (passed on rerun), 16 skipped
- no test covers batchscan_manager; tests/extensions/pid 13 passed before and after (specialist, pyqt6)
