# Handoff: pymodaq_utils — 2026-12-07 (/optimize-merge T-pymodaq_utils-027, r2)

## Done
- T-027 rework r1: three docstring fixes of review r1 (line 427 and 646-647 re-wrapped to <=120, backup/None claims in `_reconcile_file` corrected). Branch agent/pymodaq_utils/docs/2026-12-07-baseconfig-docstring-migrations, head 1aaed5906, pushed; pr-reviewer r2 approved; PR #67 opened, CI green.
- Checks: flake8 blocking 0, layering 3 passed, merge_gate lint OK; pyqt6 391 passed/1 skipped; pyside6 391 passed/1 skipped.

## Open findings (ranked)
1. `config_test.py::test_import` (71-73) — assertion-free [risk: low; deletion needs decider-test-change]
2. `plugin_platforms_test.py::test_cli_fix_classifiers` — 15-29 s [risk: low]
3. `environment_test.py::test_freeze` — 12-14 s, real `pip freeze` [risk: low]
4. Coverage 0%: serialize/serializer_legacy.py, serialize/utils.py, serialize/mysocket.py, plugin_testing.py
5. config.py lines 380 and 739 exceed 120 columns (pre-existing, untouched)

## Blocked
- T-026 vetoed as scoped (needs re-scope by the human).
- PR #66 (T-025) and PR #67 (T-027) wait for the human: plan shows 0 approving deciders, 2 needed.

## Next step
Human: review and merge PR #67 (T-027, docstring-only, CI green, review approved), then PR #66.

## Evidence
- tests: task.py checks, both backends -> 391 passed, 1 skipped each
