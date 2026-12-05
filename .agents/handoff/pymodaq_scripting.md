# Handoff: pymodaq_scripting — 2026-12-05 /optimize-run T-004 (max 40 lines, overwrite each run)

## Done
- T-pymodaq_scripting-004 (refactor): branch agent/pymodaq_scripting/refactor/2026-12-05 pushed, commit c9c069829
  (+7/-14). New private `LECOActuatorWrapper._ask_move(rpc_name, value)` with the statement order kept exactly
  (Future stored first); move_abs/move_rel delegate to it, signatures unchanged; move_home/stop_move untouched.
  Unused `acquisitions = []` removed from examples/simple_script.py. No PR yet (opened by /optimize-merge).
- Earlier: T-001 PR #27, T-002 PR #28 merged.

## Open findings (ranked)
1. ci-apt-mesa-404-qt-libs: tests-scripting.yml apt install needs `apt-get update` first [risk: low, blocks all scripting PR CI]
2. scripting-dataactuator-decode-without-pymodaq: without pymodaq a DataActuator position fails to decode;
   move future may never complete [risk: medium]
3. scripting-examples-connect-on-import (examples/*.py connect to LECO at import) [risk: low]
4. docs-automodule-not-idempotent (automodule.py:25-26) [risk: low]
5. scripting.rst "A Complete Scan Script": never imports pymodaq, may hang (unverified) [risk: low]

## Blocked
- T-pymodaq_scripting-003, PR #49: pr-reviewer approved; PR CI red on infrastructure (apt 404, finding 1).
  Human: rerun CI once the mirror recovers or fix the workflow first, then `/optimize-merge T-pymodaq_scripting-003`.
- T-005 (lost-update race on futures) is `proposed`: needs the human; must start from dev_agent after T-004 merged
  (arbiter ruling: both edit utils.py) and re-read line numbers.

## Next step
`/optimize-merge T-pymodaq_scripting-004`. Its PR CI will likely hit the same apt 404 as PR #49 (finding 1).

## Evidence
- tests: task.py checks -> flake8 blocking 0, layering 3 passed, merge_gate lint OK (21 lines);
  pyqt6 1 passed, pyside6 1 passed. The package has a single test: move_abs/move_rel have no direct coverage.
- coverage diff: not measured (pure refactor, no test change)
