# Handoff: pymodaq_gui — 2026-12-06 /optimize-merge (max 40 lines, overwrite each run)

## Done
- T-pymodaq_gui-006: pr-reviewer approved (no findings), PR #57 opened/readied, CI green (compile-doc, tests-gui, typing;
  one windows pyqt6 job rerun once and passed). Not auto-merged (see below).
  Change: viewerND.py get_nav_data x2 finally-return removed; action_manager.py bare except -> `except Exception`; new test.

## Blocked / awaiting the human
- PR #57 (T-pymodaq_gui-006): merge gate says HUMAN: touches tests (viewerND_nav_data_test.py) and UI scope
  (action_manager.py, viewerND.py).
- PR #53 (T-pymodaq_gui-007): review and merge by hand (UI-scope rule).
- T-pymodaq_gui-008 approved, not run yet (test_icon_qt fails on base). GRILL monaco-run-concurrency still open.
- T-009 proposed: needs the owner's go.

## Open findings
- h5modules/browsing.py:192 `vLayout.addwidget(label2D)` should be addWidget (filed by pr-reviewer, reachability unverified).
- add_widget `except Exception` narrowing has no test.

## Queue
- Avoid files with processEvents() (owner branch cleanup/reduce-process-events).

## Next step
- Human: review and merge PR #57, then PR #53.
