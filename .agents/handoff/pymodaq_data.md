# Handoff: pymodaq_data — 2026-12-10 (/optimize-merge)

## Done
- T-018 (get_shape_from_index `>` to `>=`): pr-reviewer approved, PR #81 opened, CI green (compile-doc, tests-data, typing).
  Not auto-merged: it touches tests (packages/pymodaq_data/tests/data_test.py), so it waits for the human.
- Earlier: PRs #72-#78 merged by the human; #79 and #80 open, awaiting the human.

## Blocked
- none

## Open findings (ranked)
0b. data.py:1674 `_has_get_axis_from_index` has the same `>` (filed by pr-reviewer; needs its own task and compat check)
0. argmean/argstd AxisError with a nav axis (process_to_scalar.py:215), unverified
1. h5modules/utils.py extract_axis / verify_axis_data_uniformity empty placeholders, unused (low)
2. 1D/2D data without axes exported as generic BaseSignal (unverified)
3. DataExtendedSaver: NaN fill of extended int array raises RuntimeWarning
4. PlotColors.check_color uses `and` where `or` is meant (T-019)

## Next step
- Human: review and merge PR #81 (test change). Then `/optimize-merge` for T-021, T-020, T-019 once run.
