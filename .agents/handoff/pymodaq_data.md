# Handoff: pymodaq_data — 2026-12-10 (/optimize-run T-pymodaq_data-016 r1)

## Done
- T-016 (register_exporter): rebased, static checks green, pr-reviewer verdict `changes` (see Blocked). No PR opened.
- PRs #72-#78 (T-008, T-009, T-010, T-011, T-012, T-015, T-007): merged by the human into dev_agent
  (open-PR list on the fork shows only #79).
- T-013: rebased on dev_agent, static checks green (lint, layering, merge_gate lint), pr-reviewer r2 approve
  (the r1 finding is fixed: axis-size-mismatch resize now has its own test, data.py coverage unchanged).
  PR #79 opened and ready, CI green (compile-doc, tests-data, typing).
  Report: .agents/reports/pymodaq_data/2026-12-10-pr-review-T-pymodaq_data-013-r2.md

## Reworked
- T-016 r1: test_register_exporter_broken_module now forces bad.py first (Path.iterdir sorted) and asserts the logged error
  naming bad; verified it fails on the old utils.py, passes on the fix. Checks green (lint, layering, pyqt6 + pyside6: 726 passed).
  Branch agent/pymodaq_data/hygiene/2026-12-10 pushed (c207497d4), no PR yet.

## Open findings (ranked)
0b. DataUniform.get_shape_from_index uses `index > len` where `>=` looks intended (seen 2x, still open)
0. argmean/argstd AxisError with a nav axis (process_to_scalar.py:215), unverified
1. h5modules/utils.py extract_axis / verify_axis_data_uniformity empty placeholders, unused (low)
2. 1D/2D data without axes exported as generic BaseSignal (unverified)
3. DataExtendedSaver: NaN fill of extended int array raises RuntimeWarning
4. PlotColors.check_color uses `and` where `or` is meant
5. Other r2 findings: see plan 2026-12-08-pymodaq_data-r2.md

## Next step
- Coordinator: `/optimize-merge T-pymodaq_data-016` (pr-reviewer r2, then PR).
- Human: review PR #79 (test-only, touches data_test.py, so merge_gate leaves it to the human), then older PRs #46, #47, #48.
