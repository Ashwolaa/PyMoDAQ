# Handoff: pymodaq_gui — 2026-12-06 /optimize-merge (max 40 lines, overwrite each run)

## Done
- Merged earlier: PR #52 (pymodaq_utils reconcile-on-load-2).
- T-pymodaq_gui-007 (branch agent/pymodaq_gui/hygiene/2026-12-06): r1 review asked for changes (unused `time`, `OrderedDict`);
  reworked, rebased, pr-reviewer r2 = approve (no public API, no behaviour change). PR #53 opened/readied, CI green
  (compile-doc, tests-gui after one rerun of pyside6, typing). Not auto-merged: merge_gate says HUMAN, touches a UI scope.

## Blocked / awaiting the human
- PR #53 (T-pymodaq_gui-007): review and merge it by hand (UI-scope rule).
- T-pymodaq_gui-008 (accept the reworded task in the plan); test_icon_qt fails the same on dev_agent.
- GRILL monaco-run-concurrency (`/optimize-grill monaco-run-concurrency`).
- T-006, T-009 proposed: need the owner's go.

## Open findings
- roi.py remaining F401 (TYPE_CHECKING, List, plot_utils); filter.py unused List, Tuple (outside T-007).
- subentries.py:21 SettingsManager under TYPE_CHECKING flagged F401 on purpose (kept).
- The pyside6 job of tests-gui failed once before the rerun: flaky or known GC crash, unverified.

## Queue
- Avoid files with processEvents() (owner branch cleanup/reduce-process-events).

## Next step
- Human: merge PR #53 (https://github.com/Ashwolaa/PyMoDAQ/pull/53), then `/optimize-plan pymodaq_gui` for the next tasks.
