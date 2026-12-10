# Handoff: pymodaq_data — 2026-12-10 (/optimize-run T-019)

## Done
- T-019 (PlotColors.check_color: explicit TypeError for non-iterables, UserWarning for length != 3, still accepted):
  branch agent/pymodaq_data/hygiene/2026-12-10-plotcolors-check-color pushed, no PR yet.
  Checks: flake8, layering, lint, pymodaq_data tests on pyqt6 and pyside6 all green (731 passed).
  New test fails on old code; plotting/utils.py coverage 87% (old src + new tests) -> 90%.
- Earlier: PR #81 (T-018) open, awaiting the human; #79, #80 open.

## Blocked
- none

## Watch
- pymodaq_gui theming_test::test_viewer2d_histograms_follow segfaulted under PyQt6 on this branch (not compared with base): filed as a run finding.

## Open findings (ranked)
0b. data.py:1674 `_has_get_axis_from_index` has the same `>` (needs own task)
1. argmean/argstd AxisError with a nav axis (T-021, approved)
2. DataExtendedSaver int NaN fill (T-020, approved)
3. h5modules/utils.py unused stubs; hyperspy export without axes (unverified)

## Next step
- `/optimize-merge T-pymodaq_data-019` (touches tests: waits for the human after PR). Then T-021, T-020 via /optimize-run.
