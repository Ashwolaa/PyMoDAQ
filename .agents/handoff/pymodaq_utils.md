# Handoff: pymodaq_utils — 2026-12-07 (/optimize-run T-pymodaq_utils-028)

## Done
- T-028 test audit (report only, pyqt6): 391 passed, 1 skipped, 52 s, coverage 78%. No test changed.
  Report: .agents/reports/pymodaq_utils/2026-12-07-test-audit-tests.md

## Open findings (ranked)
1. `config_test.py::test_import` (71-73) — assertion-free, import only [risk: low; deletion needs decider-test-change]
2. `plugin_platforms_test.py::test_cli_fix_classifiers` — 15-29 s (cause not profiled) [risk: low]
3. `environment_test.py::TestPythonEnvironment::test_freeze` — 12-14 s, real `pip freeze`, env-dependent [risk: low]
4. Coverage 0%: serialize/serializer_legacy.py, serialize/utils.py, serialize/mysocket.py, plugin_testing.py; packages.py 24%

## Blocked
- T-027 (docstrings): changes requested, 3 docstring fixes (see 027 review r1); rework via `/optimize-run T-pymodaq_utils-027`.
- T-026 vetoed as scoped (needs re-scope by the human).
- PR #66 (T-025) waits for a second decider approval or a human merge.

## Next step
T-027 rework NOT started (2026-12-07 17:26Z): budget.py check = STOP (specialist_runs 10 >= cap 10; runs cap already raised to 24). After the daily reset (or the owner raising `[daily] specialist_runs` in .agents/budget.toml) run `/optimize-run T-pymodaq_utils-027`, then `/optimize-merge T-pymodaq_utils-027`.

## Evidence
- tests: pytest --cov pymodaq_utils (pyqt6, throwaway HOME) -> 391 passed, 1 skipped
- pyside6 not run (audit scope); mutation not run
