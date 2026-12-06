# Handoff: pymodaq_scripting — 2026-12-06 /optimize-merge (max 40 lines, overwrite each run)

## Done
- T-pymodaq_scripting-005 (lost-update race on _move_done_future/_send_position_future): pr-reviewer approved
  (fails without fix: yes; no public API change), PR #56 opened, CI green (compile-doc, tests-scripting, typing).
  Run 2026-12-06-merge-T-pymodaq_scripting-005-r1.
- Earlier: T-001 #27, T-002 #28, T-004 #51 merged; T-003 PR #49 awaiting the human.

## Blocked
- PR #49 held by merge_gate (finding merge-gate-historical-veto-word); human decision.

## Awaiting the human
- PR #56: not auto-merged because registry risk is medium, plan risk is medium and it touches
  tests (packages/pymodaq_scripting/tests/test_devices.py).
  Reviewer nit (non-blocking): new imports at test_devices.py:10-13 sit mid-module (E402).
  Unverified: coverage diff; pyqt6/pyside6 runs (tests use no Qt).

## Open findings (ranked)
1. merge-gate-historical-veto-word: gate reads a past-round veto as live (blocks #49) [low, tool]
2. scripting-dataactuator-decode-without-pymodaq: move future may never complete [medium]
3. scripting-future-race-other-futures: same pattern on other futures, no request id [medium]
4. scripting-examples-connect-on-import [low]
5. docs-automodule-not-idempotent (automodule.py:25-26) [low]

## Next step
Human: review and merge PR #56 (https://github.com/Ashwolaa/PyMoDAQ/pull/56), then decide PR #49.
