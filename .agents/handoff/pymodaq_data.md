# Handoff: pymodaq_data — 2026-12-05 (after /optimize-merge)

## Done
- T-pymodaq_data-003 (dead statements + stacklevel): PR #43 merged into dev_agent (auto: low risk, 18 lines,
  reviewer approve, CI green: tests-data, typing, compile-doc). Removed bare `self.shape` (data.py) and unreachable
  `pass` (h5modules/backends.py); `stacklevel=2` on 8 warnings in data.py. hyperspy.py untouched.
  Review: .agents/reports/pymodaq_data/2026-12-05-pr-review-T-pymodaq_data-003-r1.md
- Caveat kept: warnings at data.py 1502,1505,1566,1881 are raised in private helpers, so stacklevel=2 points at
  the internal caller, not user code.

## Open findings (ranked)
1. T-pymodaq_data-002 `numpy_func.py:47` NotImplemented vs TypeError [risk: low] — proposed, needs owner approval.
2. T-pymodaq_data-004 file_copy timer race (`h5modules/file_copy.py:318-324`) [risk: medium] — proposed.
3. T-pymodaq_data-005 restore `ureg` / `H5Backend` re-exports [risk: low, public API] — proposed; arbiter order
   (after T-003) is now satisfied.
4. `pymodaq_data:hyperspy-exporter-broken` — needs a fix design.

## Blocked
- None. (Arbiter order note: T-003 merged before T-002; T-002 touches data.py :1217, far from T-003's lines,
  so its branch should simply be cut from the current dev_agent.)

## Next step
No PR waiting for the human. Owner: approve or decline T-002 / T-004 / T-005 in
.agents/plans/2026-12-05-pymodaq_data.md, then `/optimize-run pymodaq_data`.
