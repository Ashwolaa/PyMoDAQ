# Handoff: pymodaq_data — 2026-12-05 (after /optimize-run T-pymodaq_data-002)

## Done
- T-pymodaq_data-002 (run 2026-12-05-run-T-pymodaq_data-002): branch
  `agent/pymodaq_data/hygiene/2026-12-05-unhandled-ufunc-operand` pushed (aedeccf66), no PR yet.
  `numpy_func.process_arguments_for_ufuncs` now raises NotImplementedError (from err) instead of returning the
  class; `DataBase.__array_ufunc__` catches it around that call and returns NotImplemented, so
  `np.add(dwa, object())` gives numpy's TypeError. The `ufunc_name not in HANDLED_UFUNCS` raise is untouched.
  New test `data_test.py::TestNumpyUfunc::test_unhandled_operand` (additions only); failed before the fix.
- T-pymodaq_data-003: PR #43 merged earlier (dead statements + stacklevel).

## Open findings (ranked)
1. T-pymodaq_data-004 file_copy timer race (`h5modules/file_copy.py`) [risk: medium] — approved, not run.
2. T-pymodaq_data-005 restore `ureg` / `H5Backend` re-exports [risk: low, public API] — approved; arbiter
   order wants it after T-003 (done); independent of T-002's lines.
3. `pymodaq_data:hyperspy-exporter-broken` — needs a fix design.

## Blocked
- None.

## Next step
Human: `/optimize-merge T-pymodaq_data-002`. Then `/optimize-run T-pymodaq_data-004` / `-005`.

## Evidence
- tests: task.py checks --backend pyqt6 -> 704 passed, 5 skipped; --backend pyside6 -> 704 passed, 5 skipped
- static: flake8 blocking 0, layering 3 passed, merge_gate lint OK (22 changed lines, product files only)
- coverage diff: not measured (one test added, no test removed)
