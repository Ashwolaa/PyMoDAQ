# Handoff: pymodaq_data — 2026-12-08 (after /optimize-run T-pymodaq_data-006)

## Done
- T-pymodaq_data-006: report-only test audit of packages/pymodaq_data/tests, 7 findings, no test changed.
  Reports: .agents/reports/pymodaq_data/2026-12-08-test-audit-tests.md and ...-test-audit-h5module_test.md
- Earlier state unchanged: PRs #46, #47, #48 open awaiting the human; #43 merged.

## Open findings (ranked)
1. `tests/processeor_test.py` — no test_* function and no assert, collects 0 tests; only import-time code [risk: low]
2. `tests/matplotlib_plotter_test.py` — both tests skip (matplotlib absent in venv); plotter 11% covered [risk: low]
3. `tests/plotting_utils_test.py` TestPlotColor::test_get_item, ::test_iter — assertion-free [risk: low]
4. `tests/data_test.py` TestDataWithAxesUniform::test_axis_index — lines 706/710 overwrite the `index` param, 4 cases run one body [risk: low]
5. `h5module_test/saving_test.py` test_add_string_array (l.84), test_incremental_group (l.148) — empty bodies [risk: low]
6. `h5module_test/data_saving_test.py` TestDataToExportSaver::test_save (l.675), ExtendedSaver::test_save (l.806) — assertion-free smoke tests [risk: low]
7. 4 rdflib tests skip in representations_test.py; semantics_rdf.py 7% covered [risk: low]
- `pymodaq_data:hyperspy-exporter-broken` still needs a fix design.

## Blocked
- None. Any deletion or weakening is its own task, decided by decider-test-change.

## Next step
Run /optimize-plan to turn findings 1-6 into tasks (add asserts rather than delete); human reviews PRs #46-#48.

## Evidence
- tests/: 262 passed, 1 skipped on pyqt6 and pyside6, 3 reruns each, no flaky or slow test
- h5module_test/: 445 passed, 4 skipped on both backends, 6 extra runs plus 3 xdist runs, no flaky
- coverage (this folder alone): tests/ data.py 81%, config.py 100%; h5module_test 64% of package
