# Handoff: pymodaq_data — 2026-12-05 (after /optimize-run T-pymodaq_data-005)

## Done
- T-pymodaq_data-005: branch `agent/pymodaq_data/hygiene/2026-12-05-restore-module-names` pushed (4b0697830,
  17 lines). `ureg` back in `data.py`, `H5Backend` back in `h5modules/exporter.py`, plain imports with
  `# noqa: F401`, no shim. New `tests/reexports_test.py` (`is` identity). No PR yet: needs /optimize-merge.
- T-pymodaq_data-004: PR #47 open, awaiting the human (medium risk, touches tests).
- T-pymodaq_data-002: PR #46 open, awaiting the human (public_api yes, touches tests).
- T-pymodaq_data-003: PR #43 merged.

## Open findings (ranked)
1. `pymodaq_data:hyperspy-exporter-broken` — needs a fix design.
2. Optional (review): `numpy_func.py:21` docstring does not mention the NotImplementedError it now raises.

## Blocked
- None.

## Next step
`/optimize-merge T-pymodaq_data-005`. Human: review PR #46 and PR #47.

## Evidence
- static: flake8 blocking 0, layering 3 passed, merge_gate lint OK (product files only, trailers present)
- tests: pymodaq_data suite 705 passed, 5 skipped under pyqt6 and pyside6 (task.py checks)
- specialist: new test fails before the fix (2x AttributeError), passes after
