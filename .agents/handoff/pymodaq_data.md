# Handoff: pymodaq_data — 2026-12-10 (/optimize-merge T-020)

## Done
- T-020 (add_array: non-finite fill on non-float dtype -> 0): pr-reviewer approve, CI green, PR #82 open, awaiting the human
  (registry/plan risk medium, touches tests: saving_test.py). Bool arrays with NaN fill now get False (untested).
- PRs #79, #80, #81 (T-018) open, awaiting the human.

## Blocked
- T-019 (PlotColors.check_color): pr-reviewer verdict `changes`; branch agent/pymodaq_data/hygiene/2026-12-10-plotcolors-check-color.
  Required fix (plotting/utils.py:56): `len(tuple(color))` exhausts one-shot iterators; check length only for
  `collections.abc.Sized` colours and compute once. Optional `stacklevel=4`.
  Report: .agents/reports/pymodaq_data/2026-12-10-pr-review-T-pymodaq_data-019-r1.md

## Watch
- pymodaq_gui theming_test::test_viewer2d_histograms_follow segfaulted under PyQt6 on the T-019 branch (run finding filed).

## Open findings (ranked)
0a. add_array: config default dynamic 'as_is' may make np.dtype(array_type) raise (filed by merge, unverified)
0b. data.py:1674 `_has_get_axis_from_index` has the same `>` (needs own task)
1. argmean/argstd AxisError with a nav axis (T-021, approved)
2. h5modules/utils.py unused stubs; hyperspy export without axes (unverified)

## Next step
- Human: review PR #82 (first waiting), then #79-#81.
- `/optimize-run T-pymodaq_data-019` (rework), then T-021.

## Evidence
- review: .agents/reports/pymodaq_data/2026-12-10-pr-review-T-pymodaq_data-020-r1.md
- checks: flake8 0, layering 3 passed, lint OK; PR CI (compile-doc, tests-data, typing) green
