# Handoff: pymodaq_data — 2026-12-10 (/optimize-run T-020)

## Done
- T-020 (add_array: non-finite fill on non-float dtype -> 0): branch agent/pymodaq_data/hygiene/2026-12-10-int-extended-arrays
  pushed, no PR yet. 2 tests added (int 0 under warnings=error, float stays NaN); both backends x both Qt bindings green.
  Fails on the old code (int test: RuntimeWarning from np.full). PR body must note: unfilled int cells equal a real 0
  (config_template.toml:30 already says nan is float-only).
- PR #81 (T-018) open, awaiting the human; #79, #80 open.

## Blocked
- T-019 (PlotColors.check_color): pr-reviewer verdict `changes`; branch agent/pymodaq_data/hygiene/2026-12-10-plotcolors-check-color.
  Required fix (plotting/utils.py:56): `len(tuple(color))` exhausts one-shot iterators; check length only for
  `collections.abc.Sized` colours and compute once. Optional `stacklevel=4`.
  Report: .agents/reports/pymodaq_data/2026-12-10-pr-review-T-pymodaq_data-019-r1.md

## Watch
- pymodaq_gui theming_test::test_viewer2d_histograms_follow segfaulted under PyQt6 on the T-019 branch (run finding filed).

## Open findings (ranked)
0b. data.py:1674 `_has_get_axis_from_index` has the same `>` (needs own task)
1. argmean/argstd AxisError with a nav axis (T-021, approved)
2. h5modules/utils.py unused stubs; hyperspy export without axes (unverified)

## Next step
- `/optimize-merge T-pymodaq_data-020` (review, PR). Then `/optimize-run T-pymodaq_data-019` (rework), T-021.

## Evidence
- tests: task.py checks: flake8 0, layering 3 passed, lint OK; pyqt6 732 passed/5 skipped; pyside6 732 passed/5 skipped
- coverage diff: not measured (added tests only)
