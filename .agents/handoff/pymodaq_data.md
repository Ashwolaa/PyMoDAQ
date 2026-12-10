# Handoff: pymodaq_data — 2026-12-10 (/optimize-merge T-pymodaq_data-016 r2)

## Done
- T-016 (register_exporter): rebased (static only), checks green (lint, layering, merge_gate lint), pr-reviewer r2 approve
  (test now fails on the old code, passes on the fix). PR #80 opened, CI green (compile-doc, tests-data, typing).
  Report: .agents/reports/pymodaq_data/2026-12-10-pr-review-T-pymodaq_data-016-r2.md
- PRs #72-#78 (T-008, T-009, T-010, T-011, T-012, T-015, T-007): merged by the human into dev_agent.
- T-013: PR #79 open and ready, CI green, awaiting the human.

## Blocked
- none

## Open findings (ranked)
0b. DataUniform.get_shape_from_index uses `index > len` where `>=` looks intended (seen 2x, still open)
0. argmean/argstd AxisError with a nav axis (process_to_scalar.py:215), unverified
1. h5modules/utils.py extract_axis / verify_axis_data_uniformity empty placeholders, unused (low)
2. 1D/2D data without axes exported as generic BaseSignal (unverified)
3. DataExtendedSaver: NaN fill of extended int array raises RuntimeWarning
4. PlotColors.check_color uses `and` where `or` is meant
5. Other r2 findings: see plan 2026-12-08-pymodaq_data-r2.md

## Next step
- Human: review PR #80 (T-016; medium risk, touches exporter_test.py, 0 approving deciders in the plan) and PR #79
  (test-only, touches data_test.py), then older PRs #46, #47, #48.
