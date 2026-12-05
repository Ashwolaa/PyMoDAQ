# Handoff: pymodaq — 2026-12-05 (max 40 lines, overwrite each run)

## Done
- T-pymodaq-001 (run 2026-12-05-run-T-pymodaq-001): removed the dead first `DAQ_Move_base.ini_stage_init`
  body in control_modules/move_utility_classes.py (+1/-40). The deprecated shim that takes effect keeps its name,
  signature, defaults and warning text; it only loses `# type: ignore[no-redef]`. The `edict`/`HardwareController`
  imports are still used and were kept.
  Branch agent/pymodaq/hygiene/2026-12-05 (c11c64cb8) is pushed; no PR yet.

## Open findings (ranked)
1. `packages/pymodaq/tests/utils/legacy_to_current_test.py::test_page_is_up_to_date` fails on the base under both
   backends (pre-existing). Finding: legacy-to-current-stale. [risk: low]
2. Earlier finding pymodaq-suite-backend-failures-2026-11-23 is still open (T-pymodaq_utils-M12 blocked, CI red).

## Blocked
- T-pymodaq-002 was vetoed: qtpy has no PyQt6 QtStateMachine. The owner must decide whether states.py is an
  exception to hard rule 6.
- T-pymodaq_utils-M12 (agent/pymodaq/test-quality/2026-11-22) is still blocked with CI red (see findings).

## Next step
Run `/optimize-merge T-pymodaq-001`. T-pymodaq-010 starts from dev_agent only after T-001 merges (arbiter
ruling). It must find its edit sites by content, not by line number. The approved tasks T-003/004/005 can run first.

## Evidence
- tests: task.py checks: flake8 0, layering 3 passed, merge_gate lint OK (41 lines)
- pyqt6: 1 failed (pre-existing), 941 passed, 16 skipped; pyside6: 1 failed (pre-existing), 941 passed, 16 skipped
- coverage diff: n/a (dead code, no test change)
- screenshots: n/a
