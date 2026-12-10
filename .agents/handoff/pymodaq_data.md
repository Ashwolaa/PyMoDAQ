# Handoff: pymodaq_data — 2026-12-10 (/optimize-run T-pymodaq_data-018)

## Done
- T-018 (get_shape_from_index `>` to `>=`, DataUniform + DataSpread): branch
  agent/pymodaq_data/hygiene/2026-12-10-get-shape-from pushed, no PR yet (/optimize-merge opens it).
  Tests added for index == ndim (uniform and spread); both fail on the old `>`. Local checks green:
  flake8 blocking, layering, merge_gate lint, pymodaq_data pytest pyqt6 and pyside6 (729 passed, 5 skipped).
- Earlier: PRs #72-#78 merged by the human; #79 and #80 open, awaiting the human.

## Blocked
- none

## Open findings (ranked)
0b. data.py:1674 `get_axis_from_index` has the same `>` (needs its own task and compat check)
0. argmean/argstd AxisError with a nav axis (process_to_scalar.py:215), unverified
1. h5modules/utils.py extract_axis / verify_axis_data_uniformity empty placeholders, unused (low)
2. 1D/2D data without axes exported as generic BaseSignal (unverified)
3. DataExtendedSaver: NaN fill of extended int array raises RuntimeWarning
4. PlotColors.check_color uses `and` where `or` is meant (T-019)

## Next step
- Human: `/optimize-merge T-pymodaq_data-018`. Then T-021, T-020, T-019 in that order (plan 2026-12-10-pymodaq_data.md).

## Evidence
- tests: pytest packages/pymodaq_data under PYTEST_QT_API=pyqt6 and pyside6 -> 729 passed, 5 skipped each
- coverage diff: not measured (two assertions added, no lines removed)
