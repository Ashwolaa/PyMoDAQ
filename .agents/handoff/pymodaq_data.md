# Handoff: pymodaq_data — 2026-12-05 (after /optimize-merge)

## Done
- T-pymodaq_data-003: PR #43 merged (dead statements + stacklevel).
- T-pymodaq_data-002 (run 2026-12-05-merge-T-pymodaq_data-002-r1): pr-reviewer approved, PR #46 opened, CI green
  (tests-data, typing, compile-doc). Not auto-merged: reviewer flagged public_api yes
  (`numpy_func.process_arguments_for_ufuncs` now raises NotImplementedError instead of returning the class), and the PR
  touches tests (`packages/pymodaq_data/tests/data_test.py`, additions only).

## Open findings (ranked)
1. T-pymodaq_data-004 file_copy timer race (`h5modules/file_copy.py`) [risk: medium] — approved, not run.
2. T-pymodaq_data-005 restore `ureg` / `H5Backend` re-exports [risk: low, public API] — approved, not run.
3. `pymodaq_data:hyperspy-exporter-broken` — needs a fix design.
4. Optional (review): `numpy_func.py:21` docstring does not mention the NotImplementedError it now raises.

## Blocked
- None.

## Next step
Human: review and merge PR #46 (T-pymodaq_data-002) on Ashwolaa/PyMoDAQ into dev_agent.
Then `/optimize-run T-pymodaq_data-004` / `-005`.

## Evidence
- review: .agents/reports/pymodaq_data/2026-12-05-pr-review-T-pymodaq_data-002-r1.md (verdict approve,
  fails_without_fix yes)
- static after rebase: flake8 blocking 0, layering 3 passed, merge_gate lint OK (22 changed lines)
- PR CI: tests-data, typing, compile-doc all green
