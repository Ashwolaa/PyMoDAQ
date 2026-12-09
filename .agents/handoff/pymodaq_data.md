# Handoff: pymodaq_data — 2026-12-09 (after /optimize-merge T-007 r2)

## Done
- PR #72 (T-008) and #73 (T-009): merged by the human into dev_agent.
- PRs open, all approved by pr-reviewer, CI green, awaiting the human (touch tests):
  - #74 T-010: real asserts in both test_save smoke tests (data_saving_test.py).
  - #75 T-011: processeor_test.py now 10 real tests, process_to_scalar coverage 93%.
  - #76 T-012: TestPlotColor asserts behaviour, local random.Random(1234).
  - #77 T-015: mutable defaults (axes, data, metadata) -> None sentinel in data.py and saving.py, +3 tests.
    Fixes DataWithAxes sharing its default axes list between instances. Public signature default changes
    from [] to None (risk medium, public_api yes). Report: .agents/reports/pymodaq_data/2026-12-09-pr-review-T-pymodaq_data-015-r1.md

## Blocked
- T-pymodaq_data-013 (agent/pymodaq_data/test-quality/2026-12-09-test-axis-index): pr-reviewer "changes".
  data.py coverage drops 6 lines (DataSizeWarning resize path, data.py:1884-1889).
  Fix: add a wrong-size axis case in pytest.warns(DataSizeWarning), assert axis length == DATA2D.shape[0].
  Report: .agents/reports/pymodaq_data/2026-12-09-pr-review-T-pymodaq_data-013-r1.md

## Approved, no PR yet (PR cap reached)
- T-pymodaq_data-007 (agent/pymodaq_data/refactor/2026-12-09, hyperspy exporter fix): pr-reviewer approve (r2),
  lint + layering ok. `merge.py decide` stopped on the open-PR cap; branch stays pushed.
  Report: .agents/reports/pymodaq_data/2026-12-09-pr-review-T-pymodaq_data-007-r2.md
  Limits: hyperspy not installed (export unverified against the real lib); multi-array nodes export only the first.

## Open findings (ranked)
0b. DataUniform.get_shape_from_index uses `index > len` where `>=` looks intended
0. argmean/argstd AxisError with a nav axis (process_to_scalar.py:215), unverified
1. h5modules/utils.py extract_axis / verify_axis_data_uniformity empty placeholders, unused (low)
2. 1D/2D data without axes exported as generic BaseSignal (unverified)
3. DataExtendedSaver: NaN fill of extended int array raises RuntimeWarning
4. PlotColors.check_color uses `and` where `or` is meant
5. Other r2 findings: see plan 2026-12-08-pymodaq_data-r2.md

## Next step
- Human: review PR #74 (first waiting), then #75, #76, #77, plus older PRs #46, #47, #48.
- After the human merges/closes open PRs: `/optimize-merge T-pymodaq_data-007` (opens its PR); `/optimize-run T-pymodaq_data-013` (rework), then `/optimize-merge` for it.
