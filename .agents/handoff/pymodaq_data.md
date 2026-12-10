# Handoff: pymodaq_data — 2026-12-10 (/optimize-run T-021)

## Done
- T-021 (argmean/argstd with a navigation axis): branch agent/pymodaq_data/refactor/2026-12-10 (7ab805680) pushed, no PR yet.
  Fix in process_to_scalar.py (broadcast values, axis=-1, w_avg[..., np.newaxis], argmean passes distribution=);
  new parametrized test with nav_indexes=(0,), failed on old code (AxisError). Comment at processeor_test.py:77 reworded.
- PRs #79, #80, #81 (T-018), #82 (T-020) open, awaiting the human.

## Blocked
- T-019 (PlotColors.check_color): pr-reviewer verdict `changes`; branch agent/pymodaq_data/hygiene/2026-12-10-plotcolors-check-color.
  Required fix (plotting/utils.py:56): `len(tuple(color))` exhausts one-shot iterators; check length only for
  `collections.abc.Sized` colours and compute once. Optional `stacklevel=4`.
  Report: .agents/reports/pymodaq_data/2026-12-10-pr-review-T-pymodaq_data-019-r1.md

## Watch
- pymodaq_gui theming_test::test_viewer2d_histograms_follow segfaulted under PyQt6 on the T-019 branch (run finding filed).

## Open findings (ranked)
0a. add_array: config default dynamic 'as_is' may make np.dtype(array_type) raise (unverified)
0b. data.py:1674 `_has_get_axis_from_index` has the same `>` (needs own task)
1. argmean/argstd body duplicated (not refactored in T-021) [risk: low]
2. h5modules/utils.py unused stubs; hyperspy export without axes (unverified)

## Next step
- `/optimize-merge T-pymodaq_data-021` (touches tests: processeor_test.py, expect decider-test-change), then `/optimize-run T-pymodaq_data-019` (rework).

## Evidence
- tests: pymodaq_data 730 passed, 5 skipped under pyqt6 and pyside6; flake8 0, layering 3 passed, lint OK (36 lines)
- coverage diff: process_to_scalar.py 93% -> 94%
