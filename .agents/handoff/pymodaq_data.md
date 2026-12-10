# Handoff: pymodaq_data — 2026-12-10 (/optimize-merge T-pymodaq_data-016)

## Done
- T-016 (register_exporter): rebased, static checks green, pr-reviewer verdict `changes` (see Blocked). No PR opened.
- PRs #72-#78 (T-008, T-009, T-010, T-011, T-012, T-015, T-007): merged by the human into dev_agent
  (open-PR list on the fork shows only #79).
- T-013: rebased on dev_agent, static checks green (lint, layering, merge_gate lint), pr-reviewer r2 approve
  (the r1 finding is fixed: axis-size-mismatch resize now has its own test, data.py coverage unchanged).
  PR #79 opened and ready, CI green (compile-doc, tests-data, typing).
  Report: .agents/reports/pymodaq_data/2026-12-10-pr-review-T-pymodaq_data-013-r2.md

## Blocked
- T-016: review r1 `changes`: new test test_register_exporter_broken_module (exporter_test.py:28) also passes without the
  fix (good.py is listed before bad.py). Needs a test that fails on the old code: assert the logged import error
  (caplog / patch utils.logger) and/or force bad.py first via Path.iterdir. Then `/optimize-run T-pymodaq_data-016` again.
  Report: .agents/reports/pymodaq_data/2026-12-10-pr-review-T-pymodaq_data-016-r1.md

## Open findings (ranked)
0b. DataUniform.get_shape_from_index uses `index > len` where `>=` looks intended (seen 2x, still open)
0. argmean/argstd AxisError with a nav axis (process_to_scalar.py:215), unverified
1. h5modules/utils.py extract_axis / verify_axis_data_uniformity empty placeholders, unused (low)
2. 1D/2D data without axes exported as generic BaseSignal (unverified)
3. DataExtendedSaver: NaN fill of extended int array raises RuntimeWarning
4. PlotColors.check_color uses `and` where `or` is meant
5. Other r2 findings: see plan 2026-12-08-pymodaq_data-r2.md

## Next step
- Coordinator: `/optimize-run T-pymodaq_data-016` (rework the test), then `/optimize-merge T-pymodaq_data-016`.
- Human: review PR #79 (test-only, touches data_test.py, so merge_gate leaves it to the human), then older PRs #46, #47, #48.
