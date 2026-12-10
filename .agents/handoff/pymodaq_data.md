# Handoff: pymodaq_data — 2026-12-10 (/optimize-merge T-019 r2)

## Done
- PRs #79–#82 merged into dev_agent earlier.
- T-019 (PlotColors.check_color): rebased, static checks green, pr-reviewer r2 approve (fails without fix,
  generator colours no longer consumed). PR #84 opened, CI green (compile-doc, tests-data, typing).

## Awaiting the human
- PR #83 (T-021): registry risk medium, plan risk medium, touches tests (processeor_test.py).
  Behaviour change: argmean/argstd no longer raise AxisError with nav axes.
  Review: .agents/reports/pymodaq_data/2026-12-10-pr-review-T-pymodaq_data-021-r1.md
- PR #84 (T-019): registry risk medium, plan risk medium, a decider vetoed/blocked in plan, 1 of 2 approving deciders,
  public API yes, touches tests (plotting_utils_test.py). Behaviour change: wrong-length colour warns (still accepted).
  Review: .agents/reports/pymodaq_data/2026-12-10-pr-review-T-pymodaq_data-019-r2.md

## Blocked
- none

## Watch
- pymodaq_gui theming_test::test_viewer2d_histograms_follow segfaulted under PyQt6 on the T-019 branch (run finding filed).
- pymodaq_gui theming tests not run in the T-019 rework; PR CI covers pymodaq_data only.

## Open findings (ranked)
0a. add_array: config default dynamic 'as_is' may make np.dtype(array_type) raise (unverified)
0b. data.py:1674 `_has_get_axis_from_index` has the same `>` (needs own task)
1. argstd does not pass the distribution; argmean/argstd docstrings copied from argmin
2. argmean/argstd body duplicated [risk: low]
3. h5modules/utils.py unused stubs; hyperspy export without axes (unverified)
4. PlotColors(<generator>) ends up empty (outer generator consumed in __init__, unverified at runtime)

## Next step
- Human: review PR #83, then PR #84.
