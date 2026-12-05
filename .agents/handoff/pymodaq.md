# Handoff: pymodaq — 2026-12-05 (max 40 lines, overwrite each run)

## Done
- T-pymodaq-004 (run 2026-12-05-run-T-pymodaq-004, spec-hygiene): three bare `except:` around signal
  disconnects -> `except Exception as e:` + `logger.debug(...)`, no re-raise, connect_*() still reached.
  Files: extensions/data_mixer/data_mixer.py (update_connect_detectors), extensions/daq_logger/
  daq_logger_legacy.py (update_connect_actuators, update_connect_detectors). Both already had a logger.
  Branch agent/pymodaq/hygiene/2026-12-05-replace-three-bare pushed (head 375544260, 12 changed lines). No PR yet.

## Open findings (ranked)
1. dev-agent-legacy-to-current-stale: `legacy_to_current_test::test_page_is_up_to_date` fails on the
   dev_agent base, so every pymodaq PR CI goes red (PR #36 blocked by it; T-004's PR will hit it too).
   Fix: regenerate docs/legacy_to_current.py output on dev_agent, or have ci.py treat failures already on
   the dev_agent base as pre-existing.
2. compile-doc-apt-404: the docs workflow needs `apt-get update` before installing packages.
3. pyside6-suite-abort-gc: known random PySide6 abort in GC (not seen this run).

## Blocked
- T-pymodaq-003 / PR #36: PR CI red only from finding 1.
- T-pymodaq-002: vetoed (qtpy has no PyQt6 QtStateMachine); owner decides on a hard-rule-6 exception.
- T-pymodaq_utils-M12: still blocked with CI red.

## Next step
Owner: `/optimize-merge T-pymodaq-004`. Fixing finding 1 first avoids a red PR CI.
T-005 and T-007 are approved and can go to /optimize-run. T-010 waits until T-001 (PR #35) merges.

## Evidence
- local (head 375544260): flake8 0, layering 3 passed, merge_gate lint OK (12 lines)
- pyqt6: 941 passed, 16 skipped, 1 failed (pre-existing legacy_to_current)
- pyside6: 941 passed, 16 skipped, 1 failed (pre-existing legacy_to_current)
- coverage diff: not measured (logging-only change). screenshots: none (no UI change).
