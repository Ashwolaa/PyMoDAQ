# Handoff: pymodaq_data — 2026-12-10 (/optimize-merge T-019)

## Done
- PR #81 (T-018) open, awaiting the human; #79, #80 open.

## Blocked
- T-019 (PlotColors.check_color: TypeError for non-iterables, UserWarning for length != 3): pr-reviewer verdict `changes`.
  Branch agent/pymodaq_data/hygiene/2026-12-10-plotcolors-check-color (rebased, static checks ok, no PR opened).
  Required fix (plotting/utils.py:56): `len(tuple(color))` exhausts one-shot iterators, so `PlotColors([(x for x in (1,2,3))])[0]`
  returns `()` instead of `(1, 2, 3)`. Check the length only for `collections.abc.Sized` colours and compute it once
  (line 59 builds `tuple(color)` again). Optional: `stacklevel=4` so the warning points at the user's call.
  Report: .agents/reports/pymodaq_data/2026-12-10-pr-review-T-pymodaq_data-019-r1.md

## Watch
- pymodaq_gui theming_test::test_viewer2d_histograms_follow segfaulted under PyQt6 on the T-019 branch (not compared with base): filed as a run finding.

## Open findings (ranked)
0b. data.py:1674 `_has_get_axis_from_index` has the same `>` (needs own task)
1. argmean/argstd AxisError with a nav axis (T-021, approved)
2. DataExtendedSaver int NaN fill (T-020, approved)
3. h5modules/utils.py unused stubs; hyperspy export without axes (unverified)

## Next step
- `/optimize-run T-pymodaq_data-019` to rework with the reviewer's fix, then `/optimize-merge T-pymodaq_data-019`.
- Then T-021, T-020 via /optimize-run. PR #81 waits for the human.
