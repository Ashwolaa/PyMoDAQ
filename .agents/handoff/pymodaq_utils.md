# Handoff: pymodaq_utils — 2026-12-07 (/optimize-run T-pymodaq_utils-023)

## Done
- T-pymodaq_utils-023 on agent/pymodaq_utils/refactor/2026-12-07-reconcile-on-load (c6d5ddcca, 31 lines):
  BaseConfig.__init_subclass__ resets _reconcile_on_load to False unless the subclass sets it in its own body.
  New test in config_schema_test.py; it fails on the old code (line 59), existing tests unchanged.
- Pushed, no PR yet (opened by /optimize-merge).

## Open findings (ranked)
1. Coverage of config.py not measured (coverage command printed no config.py line) [risk: low]
2. No test that the three other core classes (data, gui, pymodaq) keep the flag: pymodaq_utils tests cannot import them; checked by hand only [risk: low]

## Blocked
- T-pymodaq_utils-024 waits for 023 to merge; T-025 waits for 024; T-026 vetoed as scoped.

## Next step
/optimize-merge T-pymodaq_utils-023, then T-024 once 023 is merged.

## Evidence
- tests: pymodaq_utils pyqt6 383 passed, 1 skipped; pyside6 383 passed, 1 skipped
- checks: flake8 blocking 0, layering 3 passed, merge_gate lint OK
- mutation: reverting config.py makes the new test fail (1 failed, 19 passed)
