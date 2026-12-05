# Handoff: pymodaq_data — 2026-12-05

## Done
- T-pymodaq_data-003 (dead statements + stacklevel): branch agent/pymodaq_data/hygiene/2026-12-05, commit 738d5ffcd,
  2 files, +8/-10. Removed bare `self.shape` (data.py:1755, property is a plain `return self._data_shape`, no side
  effect), unreachable `pass` (h5modules/backends.py:348); `stacklevel=2` on data.py 1502,1505,1566,1881,1913,1918,2070,2075.
  hyperspy.py untouched. No PR yet (pushed, awaiting pr-reviewer via /optimize-merge).
- PR text caveat (plan condition): warnings at 1502,1505,1566,1881 are raised in private helpers, so stacklevel=2
  points at the internal caller, not user code. Frames for 1913,1918,2070,2075 unverified.

## Open findings (ranked)
1. T-pymodaq_data-002 `numpy_func.py:47` NotImplemented vs TypeError [risk: low] — proposed, needs owner approval.
2. T-pymodaq_data-004 file_copy timer race (`h5modules/file_copy.py:318-324`) [risk: medium] — proposed.
3. T-pymodaq_data-005 restore `ureg` / `H5Backend` re-exports [risk: low, public API] — proposed, after T-003.
4. `pymodaq_data:hyperspy-exporter-broken` — needs a fix design.

## Blocked
- Deviation from arbiter order: the ruling was T-002 merged before T-003 branched. The owner invoked T-003 directly
  while T-002 is still `proposed`. Both touch data.py, but far apart (T-002 :1217, T-003 :1502+), so no conflict
  is expected. Whichever merges second should rebase.

## Next step
Human: `/optimize-merge T-pymodaq_data-003`. Then approve or decline T-002 / T-004 / T-005.

## Evidence
- static: flake8 blocking set 0; layering_test 3 passed; merge_gate lint OK (18 changed lines, product only)
- tests: pyqt6 703 passed, 5 skipped; pyside6 703 passed, 5 skipped (pymodaq_data, 738d5ffcd)
- coverage diff: n/a (no test change)
