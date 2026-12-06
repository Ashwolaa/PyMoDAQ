# Handoff: pymodaq_scripting — 2026-12-06 /optimize-run (max 40 lines, overwrite each run)

## Done
- T-pymodaq_scripting-005 (lost-update race on _move_done_future/_send_position_future): branch
  agent/pymodaq_scripting/test-quality/2026-12-06, commit d0b379aa6, run 2026-12-06-run-T-pymodaq_scripting-005.
  threading.Lock around every swap site; set_result outside the lock; clear only `if self._x is fut`.
  3 new deterministic tests (2 failed before the fix). No PR yet.
- Earlier: T-001 #27, T-002 #28, T-004 #51 merged; T-003 PR #49 awaiting the human.

## Open findings (ranked)
1. merge-gate-historical-veto-word: gate reads a past-round veto as live (blocks #49) [risk: low, tool]
2. scripting-dataactuator-decode-without-pymodaq: move future may never complete [risk: medium]
3. scripting-future-race-other-futures: same pattern on other futures, no request id [risk: medium]
4. scripting-examples-connect-on-import [risk: low]
5. docs-automodule-not-idempotent (automodule.py:25-26) [risk: low]

## Blocked
- PR #49 held by merge_gate (see finding 1); human decision.

## Next step
Human: `/optimize-merge T-pymodaq_scripting-005` (pr-reviewer, then PR).

## Evidence
- tests: pyqt6 4 passed, pyside6 4 passed; flake8 blocking set, layering, merge_gate lint OK
- coverage diff: not produced (unverified)
