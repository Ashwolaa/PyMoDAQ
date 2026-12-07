# Handoff: pymodaq_utils — 2026-12-07 (max 40 lines, overwrite each run)

## Done
- T-pymodaq_utils-022: get_set_path mkdir(parents=True) + 4 tests (TestGetSetPath), branch agent/pymodaq_utils/refactor/2026-12-07 (38cb27742), pushed, no PR yet.

## Open findings (ranked)
1. T-023 (reconcile on load only for core Config classes) [risk: medium] — depends on 022 merged.
2. T-024 (config_schema_version + migrations) [risk: high] — depends on 023 merged.
3. nit: test uses `'sub' + '/' + 'conf'` instead of `'sub/conf'` in config_test.py [risk: low].

## Blocked
- 023 and 024 wait for 022 (then 023) to be merged by /optimize-merge.

## Next step
Human: `/optimize-merge T-pymodaq_utils-022`; then run T-023.

## Evidence
- tests: lint_blocking 0, layering 3 passed, pyqt6 382 passed/1 skipped, pyside6 382 passed/1 skipped
- coverage diff: not measured
- screenshots: n/a
