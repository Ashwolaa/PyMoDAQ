# Handoff: pymodaq_data — 2026-12-05 (after /optimize-merge)

## Done
- No PR merged in this pass.
- T-pymodaq_data-005: PR #48 open and ready, CI green (tests-data, typing, compile-doc). pr-reviewer approved,
  but the PR waits for the human because it restores public names (`ureg` in `data.py`, `H5Backend` in
  `h5modules/exporter.py`) and adds `tests/reexports_test.py`.
- T-pymodaq_data-004: PR #47 open, awaiting the human (medium risk, touches tests).
- T-pymodaq_data-002: PR #46 open, awaiting the human (public_api yes, touches tests).
- T-pymodaq_data-003: PR #43 merged.

## Open findings (ranked)
1. `pymodaq_data:hyperspy-exporter-broken`: needs a fix design.
2. Optional (review): the `numpy_func.py:21` docstring does not mention the NotImplementedError it now raises.

## Blocked
- None.

## Next step
Human: review PR #46 first, then #47 and #48 (all on Ashwolaa/PyMoDAQ, base dev_agent).

## Evidence
- review: .agents/reports/pymodaq_data/2026-12-05-pr-review-T-pymodaq_data-005-r1.md
- static after rebase: flake8 blocking 0, layering 3 passed, merge_gate lint OK (17 lines)
- PR #48 CI: all 3 workflows ok; merge_gate: HUMAN (public_api yes; touches tests)
