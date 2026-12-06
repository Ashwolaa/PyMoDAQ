# Plan: pymodaq_gui — 2026-12-05
base commit: c6e2c7c7b   mode: run

Scan: .agents/scans/pymodaq_gui-cc03e917430f.md (sha256 d0015a0c1b1eef5721ea78a5f05d0b7fcedfd8acdd43d0fbf8f15e8cbddecf3e). Scanners missing: none reported.
Advisor opinions, open findings (verbatim) and triage: .agents/reports/pymodaq_gui/2026-12-05-plan-advisors.md
Previous plan 2026-11-26: T-001..T-005 all merged (PRs #29-#33).
Owner branch `cleanup/reduce-process-events`: no task below touches a file containing `processEvents()` (triage check).
No two tasks share a file: no decider-arbiter ruling needed.
GRILL monaco-run-concurrency (`.agents/grill/monaco-run-concurrency.md`): editor/monaco.py:215-217 GUI freeze on re-run; no task until the owner answers.
Dropped by triage: processEvents sites and settings_manager.py:122 msleep (owner branch); settings/utils.py:106 bare except (6 lines from processEvents at :100); manager_base.py:319 icon colour (file has processEvents); roi.py B006 (passed to pyqtgraph, mutation unverified); itemselect.py:16 (icon tint fallback, not a status colour); light-only stylesheets, image_viewer/roi/viewer0D colours, collapsible demo, tab order (no renders); F811 @dispatch, vulture/re-exports (false positives / public API); `__all__` in `__init__` (public-API design); generated icons (hard rule 3); radon (no tests); jscpd, B904, F541, dead locals (hard rule 5), action_manager:1391 (low value); examples cleanup (low value).

## T-pymodaq_gui-006 Remove the return-in-finally in ViewerND and the bare except in add_widget
- scope: pymodaq_gui/plotting/data_viewers, managers   specialty: hygiene
- risk: low (compat-risk; triage said medium) — touches tests (new test)
- files: `packages/pymodaq_gui/src/pymodaq_gui/plotting/data_viewers/viewerND.py:374-377`, `viewerND.py:516-519`, `packages/pymodaq_gui/src/pymodaq_gui/managers/action_manager.py:386-387`, new test under `packages/pymodaq_gui/tests/`
- conditions: drop the `finally: return`, return `navigator_data` (its current value) after `except Exception`, keep `logger.warning`; narrow bare `except:` to `except Exception` (never BaseException); one test per `get_nav_data` (UniformDataDisplayer and SpreadDataDisplayer) patching the processor to raise a non-ValueError, asserting None + warning, failing if the except branch is removed; coverage of both files must not drop; PyQt6 + PySide6 offscreen; only these hunks (hard rule 5)
- verdicts: decider-compat-risk: approve — behaviour-only, no signature change, public_api no, low; decider-test-change: approve — test added only, same result on Exception, low
- status: done — PR #57 open, awaiting the human: touches tests: packages/pymodaq_gui/tests/plotting_test/data_viewers_test/viewerND_nav_data_test.py; touches a UI scope: packages/pymodaq_gui/src/pymodaq_gui/ma

## T-pymodaq_gui-007 Remaining unused imports and the invalid escape in the EllipseROI docstring
- scope: pymodaq_gui/plotting, parameter   specialty: hygiene
- risk: low
- files: `packages/pymodaq_gui/src/pymodaq_gui/plotting/items/roi.py:17` (LinearRegionItem), `roi.py:21` (Slot), `roi.py:449` (docstring raw prefix, `\*\*args` at :457), `packages/pymodaq_gui/src/pymodaq_gui/parameter/pymodaq_ptypes/pixmap.py:3` (QByteArray, QObject), `packages/pymodaq_gui/src/pymodaq_gui/plotting/utils/filter.py:5` (QtCore), `filter.py:11` (roi_format); `tableview.py`, `subentries.py` only if flake8 F401 flags them and the name is not exported
- finding: packages/pymodaq_gui/src/pymodaq_gui/plotting/items/roi.py|remaining-unused-imports; flake8-syntaxwarning-escape-457
- conditions: keep roi.py:18 `LinearRegionItem as pgLinearROI` and roi.py `roi_format`/`mkColor` (re-imported by roi_sync.py:16); keep filter.py:6; leave viewer0D.py out (owner branch); only removed lines + docstring prefix (hard rule 5); `flake8 --select=F401,W605` on touched files, pymodaq_gui tests under pyqt6 and pyside6; if pr-reviewer finds a plugin importing `roi.LinearRegionItem`, keep it
- verdicts: decider-compat-risk: approve — third-party re-imports, no repo or docs use, public_api no, low; decider-triage (2nd): approve — verified each name unused, low
- status: done — PR #53 open, awaiting the human: touches a UI scope: packages/pymodaq_gui/src/pymodaq_gui/managers/settings/subentries.py, packages/pymodaq_gui/src/pymodaq_gui/parameter/pymodaq_ptypes/pixmap.p

## T-pymodaq_gui-008 Diagnose test_icon_qt failing on base
- scope: pymodaq_gui/tests/managers   specialty: test-quality
- risk: medium — touches tests
- files: `packages/pymodaq_gui/tests/managers/action_manager_test.py:59-75`, `packages/pymodaq_gui/src/pymodaq_gui/utils/styling.py:300,366-367`
- finding: test-icon-qt-preexisting-fail
- verdicts (round 1): decider-compat-risk: approve; decider-test-change: veto — a skip on null theme icon disables the only test of styling.py:366-367 on offscreen CI, failing assert unknown
- verdicts (round 2): decider-compat-risk: veto — agrees, skip would always fire offscreen; StandardPixmap fall-through would not fix it (SP_ names); decider-test-change: veto stays for the wording as written
- wording both decisioners would approve (needs a re-plan or the owner): diagnose headless under PyQt6 and PySide6, record which assert fails (69 or 75) and why; (a) product cause: fix `create_icon` keeping signature and lookup order (else public_api yes, back to review), test unchanged; (b) environment only: `xfail(strict=False)` at runtime only when `QIcon.fromTheme(QIcon.ThemeIcon.WindowClose).isNull()`, with reason, no skip, keep IS_WINDOWS_CI skipif and Qt>6.7 guard; (c) coverage diff showing styling.py:366-367 still covered in one CI config, decider-test-change sign-off before merge; (d) no reformatting
- status: done — PR #58 open, awaiting the human: registry risk is medium; plan risk is medium; plan shows 0 approving decider(s), 2 needed; touches tests: packages/pymodaq_gui/tests/managers/action_manager_tes

## T-pymodaq_gui-009 MultistateLED default colours through StatusPalette
- scope: pymodaq_gui/utils/widgets, parameter/pymodaq_ptypes   specialty: uiux
- risk: medium — UI, public API (`DEFAULT_STATES`)
- files: `packages/pymodaq_gui/src/pymodaq_gui/utils/widgets/multistate_led.py:8,18-22,89`, `packages/pymodaq_gui/src/pymodaq_gui/parameter/pymodaq_ptypes/led.py:20,81`, tests `packages/pymodaq_gui/tests/utils/widgets/test_multistate_led.py` (add only)
- conditions: keep `DEFAULT_STATES` a module-level list of `(LedState, '#hex')` with same names, order and values (no function, no import-time QColor); resolve `StatusPalette.color(Status.CRITICAL / Status.IDLE)` only when `states is None` in `MultistateLED.__init__` and at led.py:20,81 (fallbacks equal today's hex, status_palette.py:123,127); before/after renders light and dark; update the "visually matches QLED" docstring if no longer true; add tests (themed default, fallback), keep test_multistate_led.py:13; don't touch action_led.py:5 import; PyQt6 + PySide6 offscreen
- verdicts: decider-compat-risk: approve — fixes hard rule 6, keeps DEFAULT_STATES, public_api yes, medium; decider-test-change: approve — no existing assertion changes, medium
- status: blocked — PR CI unavailable: gh run view 47710793534 -R Ashwolaa/PyMoDAQ --json status: failed to get run: HTTP 502: Server Error (https://api.github.com/repos/Ashwolaa/PyMoDAQ/ac
