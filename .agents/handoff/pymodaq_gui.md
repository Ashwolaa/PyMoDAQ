# Handoff: pymodaq_gui — 2026-12-06 /optimize-run (max 40 lines, overwrite each run)

## Done
- Merged earlier: PR #52 (pymodaq_utils reconcile-on-load-2).
- T-pymodaq_gui-007 rework (run 2026-12-06-run-T-pymodaq_gui-007-r1), branch agent/pymodaq_gui/hygiene/2026-12-06, head 6e6d83315:
  removed `import time` (subentries.py) and `from collections import OrderedDict` (tableview.py) per review r1.
  Checks: flake8 blocking, layering, lint ok; pyqt6 and pyside6 only the pre-existing failures
  (editor_cache_test, editor_test, test_icon_qt). Pushed with --force-with-lease, no PR yet.
- Note: subentries.py:21 SettingsManager in TYPE_CHECKING is still flagged F401 by flake8 (kept on purpose, review said keep).

## Blocked / awaiting the human
- T-pymodaq_gui-008 (accept the reworded task in the plan).
- GRILL monaco-run-concurrency (`/optimize-grill monaco-run-concurrency`).
- T-006, T-009 proposed: need the owner's go.

## Open findings
- roi.py remaining F401 (TYPE_CHECKING, List, plot_utils); filter.py unused List, Tuple.

## Queue
- Avoid files with processEvents() (owner branch cleanup/reduce-process-events).

## Next step
- `/optimize-merge T-pymodaq_gui-007` (pr-reviewer re-check, then PR).
