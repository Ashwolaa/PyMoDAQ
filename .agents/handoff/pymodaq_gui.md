# Handoff: pymodaq_gui — 2026-12-06 /optimize-run (max 40 lines, overwrite each run)

## Done
- T-pymodaq_gui-007 (run 2026-12-06-run-T-pymodaq_gui-007): unused imports removed in roi.py, pixmap.py, filter.py; EllipseROI docstring made raw (W605). Commit dd1c34b1b on agent/pymodaq_gui/hygiene/2026-12-06, pushed, no PR yet.
- Checks: flake8 blocking, layering, merge_gate lint ok; pyqt6 and pyside6 pymodaq_gui: only pre-existing failures (editor_cache_test, editor_test collection, test_icon_qt).

## Awaiting the human
- `/optimize-merge T-pymodaq_gui-007` (pr-reviewer, then PR).
- GRILL monaco-run-concurrency (`/optimize-grill monaco-run-concurrency`).
- T-008 blocked: accept the reworded task in the plan. T-006, T-009 proposed: need the owner's go.

## Open findings
- Other F401 left in roi.py (TYPE_CHECKING, List, plot_utils), filter.py (List, Tuple), tableview.py (OrderedDict, export unchecked): outside T-007, not filed as tasks.

## Blocked
- T-pymodaq_gui-008.

## Queue
- Approved: none left. Avoid files with processEvents() (owner branch cleanup/reduce-process-events).

## Next step
- Human: /optimize-merge T-pymodaq_gui-007.
