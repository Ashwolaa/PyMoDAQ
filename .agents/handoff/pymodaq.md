# Handoff: pymodaq — 2026-12-05 (max 40 lines, overwrite each run)

## Done
- T-pymodaq-003 (run 2026-12-05-run-T-pymodaq-003): B012 return-in-finally removed in register_uis,
  register_scanner, register_choice_models, register_elements. Outer `except ModuleNotFoundError` widened to
  `except Exception as e: logger.warning(...)` in ui_utils.py / scanner/utils.py (module logger added in
  ui_utils.py). Commit 90ce2f1bc, pushed on agent/pymodaq/hygiene/2026-12-05-move-return-out, no PR yet.
- Behaviour change to check in review: a plugin registering a `pymodaq.scanners` entry point without a
  `.scanners` subpackage now logs a warning (was silent); BaseException (KeyboardInterrupt) now propagates.

## Open findings (ranked)
1. ci.py:verdict|rerun-not-resumable: fixed on dev_agent (b7bd156d5, rerun once per run); PR #35 gate can resume.
2. legacy-to-current-stale: `legacy_to_current_test::test_page_is_up_to_date` fails on both backends
   (pre-existing, also on this run); reds every pymodaq PR.
3. pyside6-suite-abort-no-dump: did not occur this run (pyside6 full suite completed, 750 s).

## Blocked
- T-pymodaq-002 vetoed: qtpy has no PyQt6 QtStateMachine; owner to decide on a hard-rule-6 exception.
- T-pymodaq_utils-M12 still blocked with CI red.

## Next step
`/optimize-merge T-pymodaq-003` (pr-reviewer, then PR). PR #35 (T-001) still waits on its gate/human.
T-004/005/007 remain approved and can run next; T-010 only after T-001 merges.

## Evidence
- local: flake8 0, layering 3 passed, merge_gate lint OK (22 lines)
- pyqt6: 1 failed (pre-existing) / 941 passed / 16 skipped
- pyside6: 1 failed (pre-existing) / 941 passed / 16 skipped
- specialist: ruff B012 clean on the 4 files; scanner/sequencer subset 242-245 passed on both bindings
