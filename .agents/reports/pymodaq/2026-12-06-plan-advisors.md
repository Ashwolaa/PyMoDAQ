# Plan advisors — pymodaq — 2026-12-06
Scan: .agents/scans/pymodaq-5e7bc47fe6e9.md (sha256 7ca15808fb98778baddae795e01fa60578c001a5beb51a1fb4fa81f016e80439). Scanners missing: none reported.

## advisor-quality
1. Hard rule 6: sequencer/utilities/states.py:15-19 imports PyQt5/PyQt6 QtCore/QtStateMachine directly (also sequence.py:6,7). [value5 effort1 risk low] (NB earlier T-pymodaq-002 vetoed: qtpy has no PyQt6 QtStateMachine)
2. Mutable default args: managers/remote_manager.py:260, h5modules/module_saving.py:133,187, utils/data.py:125, overshoot/utils.py:19, scanner/utils.py:100 [value4 effort1-2 risk medium]
3. B023 late binding sequencer/utilities/sequencer/model_view.py:546 [value4 risk medium, unverified]
4. Dead imports in internal modules (scanner/scanner.py:3,5,23,24; ramping/utilities/module_saver.py:1-9; element_factory.py) [value3]
5. B018 leco/leco_director.py:144,163 [value3]
6. Unused `as e` (F841 ~25), F811 data_mixer/model.py:8, managers/state/subentries.py:24-25 [value2]
Do not touch: __init__ re-exports (plugins), vulture 60-79% (public API/Qt slots), B008 config() defaults (hard rule 6), N999 renames, style churn (I001, UP, RUF013, BLE001), complexity (daq_move.py:718 thread_status E32...) separate plan, jscpd xml clones. S110 worth a look (swallowed errors).

## advisor-performance (own greps, no profiler)
1. Raw-string ThreadCommand in PID (pid_controller.py 412-765, receiver 865-886) [low]
2. Raw-string ThreadCommand in scan (daq_scan.py 1308-1723, 1063-1110, 1470-1476; daq_move_PID.py:144 "Update_Status") [low-medium]
3. Mixed case ThreadStatus.UPDATE_STATUS='update_status' vs "Update_Status"; control_modules/utils.py:415-422 accepts both [medium]
4. ~30 processEvents in main thread; busy-waits modules_manager.py:633,966, control_modules/utils.py:867,905,918, pid_controller.py:958, optimizer.py:287, scan_selector.py:422-465; existing branch cleanup/reduce-process-events: do not duplicate [high]
5. Dispatch complexity thread_status E(32) etc. -> enum dispatch.
Cross-thread widget access not audited.

## advisor-uxui
1. hard rule 6 states.py:15-19 direct PyQt imports (see quality 1)
2. daq_move_ui/ui_base.py:180,185 lightgreen/lightcoral hard-coded on setpoint spinboxes (earlier T-pymodaq-006 vetoed: not status colours; ThemeColor task could be re-triaged)
3. ERROR mapped to Status.ERROR (ui_utils.py:122) vs Status.CRITICAL (daq_logger.py:99, optimizer.py:473/578/590, daq_scan.py:121, pid_controller.py:478/492): board decision
4. Tooltips ramping.py:71, daq_logger_legacy.py:128 say "green (running), red (idle)" but StatusPalette uses blue RUNNING / green IDLE
5. launcher/launcher.py:187,310 color: white; chrono_timer.py:66,70,186 black palette / red
6. chrono_timer.py:99 tooltip typo 'shorcut' and French "début"
7. model_view.py:109-112,530-541 inline stylesheets (unverified)

## advisor-docs
1. packages/pymodaq/pyproject.toml:116 Changelog URL .../changelog.html is dead; page is changelogs.html (redirect unverified)
2. compile-doc `make html` has no -W (informational)
llms.txt links verified OK; PMQ codes OK.

## advisor-compat
Treat as public API: __init__ re-exports (no __all__), utils/config.py, utils/logger.py, gui_utils/__init__.py (not in legacy_to_current.rst), DAQ_Move_base._epsilon (still read at :344), hook methods in daq_move/daq_viewer/dashboard/daq_scan. check_plugin on pymodaq_plugins_mock OK; runtime warning: `help` plugin fails to load ("No module named pymodaq.extensions.pid.help", unverified cause).

## Open findings (step 3b, verbatim)
open     pymodaq            seen 2x  PySide6 pymodaq suite aborts randomly (rc 134) and task.py keeps only the last 400 chars, so the faulthandler stack is lost
         key: pyside6-suite-abort-no-dump
         evidence: 2026-12-04 M06 pyside6 check: Aborted (core dumped) with no test id; error string held only the extension-module list. Same head green on rerun (942 passed). Likely the known PySide6 GC-in-QThread crash (fix/tests-gc-main-thread, unpushed). task.py backend_checks should keep the 'Fatal Python error' block, not the tail., 2026-12-05 merge T-pymodaq-001-r1 pyside6 check head b59c84998: Aborted after ~6 tests (rc 134), no Fatal Python error in log; pyqt6 green except pre-existing legacy_to_current
open     pymodaq            seen 2x  CI tests-pymodaq.yml tests (ubuntu-latest, pyside6): crash (Fatal Python error: Segmentation), also on upstream/dev
         key: tests-pymodaq.yml|tests (ubuntu-latest, pyside6)|crash
         evidence: https://github.com/Ashwolaa/PyMoDAQ/actions/runs/47449120834, https://github.com/PyMoDAQ/PyMoDAQ/actions/runs/47213522323, https://github.com/Ashwolaa/PyMoDAQ/actions/runs/47508085229
open     pymodaq            seen 2x  PySide6 pymodaq suite aborted (core dump) after ~70 tests, green on rerun
         key: pyside6-suite-abort-gc
         evidence: task.py checks 2026-12-05-merge-T-pymodaq-003-r1 --backend pyside6, head fb89e139a: first run Aborted with no failing test id, second run 941 passed (only pre-existing legacy_to_current failure). Matches known random PySide6 GC abort (fix/tests-gc-main-thread)., T-007 head 675dfa0e8: 3 of 4 task.py pyside6 runs Aborted (at ~12, ~68, ~22% tests); same -q command on base 7ab8f7f87 Aborted too: 'Fatal Python error: Aborted' at tests/conftest.py:28 pytest_runtest_teardown (gc.collect after sendPostedEvents DeferredDelete); a -v run passed 596 tests with no abort. No longer rare locally.
open     pymodaq            seen 1x  dev_agent: legacy_to_current_test::test_page_is_up_to_date fails on the base itself; ci.py calls it NEW-FAILURE (not on upstream/dev), blocking every PR
         key: dev-agent-legacy-to-current-stale
         evidence: local task.py checks: pre-existing on base for pyqt6+pyside6; PR #36 CI run 47501507033: the only failing test in all 4 red test jobs (ubuntu 3.11/3.14 pyqt6, ubuntu 3.12 pyside6, windows 3.12 pyqt6). Fix: regenerate via python docs/legacy_to_current.py on dev_agent (hard rule 3), or teach ci.py to compare against the dev_agent base.
open     pymodaq            seen 1x  closing_behaviour_test: two tests ERROR under PySide6 then pass on rerun
         key: closing_behaviour_test.py|flaky-pyside6
         evidence: T-007 pyside6 run 2026-12-05T13:03Z: test_an_extension_started_from_a_script_is_known_by_the_dashboard and test_closing_an_extension_closes_only_the_extension errored, passed on rerun (task.py flaky).
open     pymodaq            seen 1x  Scripting/LECO actions: silent no-op and stale wording
         key: shared_ui.py|scripting-ux-gaps
         evidence: spec-uiux (unverified by coordinator): switch_scripting does nothing without feedback when the main app is not a LECOComponentMixin; on the Dashboard (dashboard.py:288) _connect_leco_request also connects every device, not just 'this component'; 'leco' action tooltip 'Run a Coordinator on this localhost' is awkward.
open     pymodaq            seen 1x  PIDRunner raises IndexError with default (empty) setpoints when Nsetpoints >= 1; :832 uses setpoints[0] for every PID
         key: pid_controller.py|pidrunner-default-setpoints-indexerror
         evidence: pid_controller.py:809 reads setpoints[ind] for ind < Nsetpoints; :832 reads setpoints[0] (likely should be setpoints[ind], unverified). Pre-existing, unchanged by T-pymodaq-011.
open     pymodaq            seen 1x  test_average_cannot_be_set_for_a_spread_scan failed then passed on rerun under PySide6
         key: scan_average_test.py|flaky-pyside6
         evidence: task.py checks pyside6 on 813867f4f, 2026-12-05
open     pymodaq            seen 1x  merge.py sync updates registry.jsonl without committing it, so merge.py start refuses the dirty worktree
         key: merge.py:sync|registry-left-uncommitted
         evidence: 2026-12-05: sync marked PR #39 merged; start exited 2 'commit or drop the changes first'; coordinator committed by hand
open     pymodaq            seen 1x  test_load[Sequencer] failed once under pyside6, passed on rerun (flaky)
         key: extension_loading_test.py:test_load[Sequencer]|flaky pyside6
         evidence: 
