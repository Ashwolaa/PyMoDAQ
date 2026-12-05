# pymodaq_gui plan 2026-12-05: advisor opinions and open findings

Scan: .agents/scans/pymodaq_gui-cc03e917430f.md (sha256 d0015a0c1b1eef5721ea78a5f05d0b7fcedfd8acdd43d0fbf8f15e8cbddecf3e)
Base: dev_agent c6e2c7c7b. Previous plan 2026-11-26: T-001..T-005 all merged (PRs #29-#33).
PR #1515 (ViewerND ROIselect) merged upstream 2026-11-22 (owner memory), so viewerND is no longer blocked by it.
Owner branch `cleanup/reduce-process-events` exists (processEvents removal, owner's own work).

## Open findings (findings.py list --scope pymodaq_gui --status open, verbatim)
```
open     pymodaq_gui        seen 2x  tests/managers/action_manager_test.py::test_icon_qt fails on base (PyQt6 and PySide6, offscreen)
         key: test-icon-qt-preexisting-fail
         evidence: fails on dev_agent base commit before T-005 too; AssertionError, T-001 branch: 1 failed, 697 passed under both bindings; test imports no touched file
open     pymodaq_gui        seen 1x  The 6 touched files still have other unused imports (e.g. roi.py LinearRegionItem, Slot; pixmap.py QByteArray, QObject; filter.py QtCore, roi_format), found by flake8 F401, re-export use not checked
         key: packages/pymodaq_gui/src/pymodaq_gui/plotting/items/roi.py|remaining-unused-imports
         evidence: .agents/reports/pymodaq_gui/2026-11-26-pr-review-T-pymodaq_gui-005-r1.md
open     pymodaq_gui        seen 1x  flake8 on pymodaq_gui prints SyntaxWarning invalid escape '\*' at <unknown>:457 (file not identified)
         key: flake8-syntaxwarning-escape-457
         evidence: task.py checks lint_blocking output, T-001
```

## advisor-quality
- False positives: F811 action_manager.py:1406-1497 (@dispatch overloads); vulture saving.py:460-461 (public kwargs); dock.py DockLabel/VerticalLabel (re-export, docs use DockLabel); F401 in __init__ files (public surface, fix would be __all__); vulture 60-79%.
- Real: B012 return-in-finally viewerND.py:377 and :519 (duplicated code 358-377/500-519) — value 4, effort 2, risk medium, fix both, decider-test-change should review.
- Bare except action_manager.py:386 and settings/utils.py:106 (E722) — value 3, effort 1, risk low.
- `except (TypeError,) as e: pass` action_manager.py:1391 — value 2, contextlib.suppress.
- B006 roi.py:361,465,522,533,552 — value 3, effort 2, risk medium (public signatures).
- Dead locals F841/B007 (~50) — value 2, only touched files (hard rule 5).
- B904 browsing.py:721, widget_sync/factories.py:105 — value 2. F541 (~25) — bundle only.
- Generated icons_rounded_*.py PySide2 imports — verify generator first (hard rule 3). Examples — user-facing docs.
- radon makeAlphaTriangles E(38), viewerND.py:252 D(25), ioxml.py:447 D(23) — refactor only with tests.
- jscpd 1.71%: action_manager.py 281-294/650-663, 347-362/743-758; widget_sync/core.py 1564-1585/1814-1835 — value 2, effort 3.
- Recommended first: viewerND B012 pair + bare excepts.

## advisor-performance
1. editor/monaco.py:215-217 `_thread.quit(); _thread.wait()` on GUI thread while worker blocks in proc.communicate() (line 139): UI freezes until user script exits. Code read, not run.
2. processEvents in non-demo paths: settings_manager.py:121 (slot), viewer2D.py:1156 (per-ROI data loop), viewer0D.py:397 (display_data), viewer.py:188 (close loop); others unread. Priority for owner's cleanup/reduce-process-events branch.
3. No raw-string ThreadCommand in non-example code.
4. settings_manager.py:122 msleep(0) in slot, no-op.
5. B012 viewerND.py:377/:519; F811 action_manager (says first defs dead — contradicted by quality/uxui: @dispatch overloads).

## advisor-docs
- llms.txt links resolve; automodule.py documents examples (all have __main__ guards).
- Examples have unused imports/variables and are rendered via autodoc → small cleanup task (spec-docs or spec-hygiene).
- No __all__ in __init__ re-export modules; separate code task after checking API output.
- No docstring scanner; Sphinx build warnings unverified.

## advisor-uxui
1. Hard rule 6: utils/widgets/multistate_led.py:20-21 DEFAULT_STATES literal #c80000/#00b400 (= StatusPalette CRITICAL/IDLE).
2. Hard rule 6: parameter/pymodaq_ptypes/itemselect.py:14-16 fallback literal #0078d4 (= StatusPalette RUNNING).
3. Light-only stylesheets: search_lineedit.py:30-44, pattern_completer.py:329 #4CAF50.
4. manager_base.py:319-322 checked icon literal QColor(255,0,201) vs ThemeColor.MAGENTA unchecked.
5. image_viewer.py:17 bg (30,30,30); roi.py:328 fill; viewer0D.py:328 icon colours.
6. collapsible_widget.py demo palette (low). 7. dock.py unused label imports (unverified). 8. No setTabOrder (unverified need).
- Renders not available: dark/light, DPI unverified.

## advisor-compat
- No plugin entry-point groups in pymodaq_gui.
- Keep: saving.py:460-461 kwargs; dock.py DockLabel (tests + docs); VerticalLabel, ioxml PARAM_NAMES, tree_toml create_toml_from_dict, viewer.py Averaging = public-by-accident, removal unverified against plugins; app_worker ModulesManager false positive (string annotation); unused params of public/pyqtgraph overrides; __init__ re-exports.
- Shims in legacy_to_current.rst present; legacy_to_current.rst generated (hard rule 3).
- plugin_tools rules.py:66-72 maps pymodaq.utils.parameter/messenger to pymodaq_gui.
- ruff/radon/jscpd findings internal, no public names.

## decider-triage (round 1)
Kept (none touches a file containing processEvents, so no overlap with cleanup/reduce-process-events):
- T-pymodaq_gui-006 Remove return-in-finally and bare except. hygiene, risk medium. viewerND.py:374-377 and :516-519 (B012 `finally: return navigator_data` swallows every exception incl. KeyboardInterrupt); action_manager.py:386-387 bare `except:`. Drop the finally, return after `except Exception`; narrow bare except to Exception. Add a test that get_nav_data returns None when the processor raises. Tests yes, UI no, API no.
- T-pymodaq_gui-007 Remaining unused imports + roi.py docstring escape. hygiene, risk low. roi.py:17 LinearRegionItem, :21 Slot, :449 docstring raw (`\*\*args` at :457); pixmap.py:3 QByteArray, QObject; filter.py:5 QtCore, :11 roi_format. Grep of packages/: no re-import through these modules. Exclude viewer0D.py (owner branch). tableview.py/subentries.py: specialist runs flake8 F401 first. Tests/UI/API no. Findings: roi.py|remaining-unused-imports, flake8-syntaxwarning-escape-457.
- T-pymodaq_gui-008 test_icon_qt fails on base. test-quality, risk medium. tests/managers/action_manager_test.py:59-75; find failing assert (69 or 75, unchecked). WindowClose via utils/styling.py:366-367 QIcon.fromTheme likely null offscreen; if so skip only when QIcon.fromTheme(ThemeIcon.WindowClose).isNull(); if product cause, fix it. Finding: test-icon-qt-preexisting-fail.
- T-pymodaq_gui-009 MultistateLED default colours via StatusPalette. uiux, risk medium. utils/widgets/multistate_led.py:19-22,89; maybe parameter/pymodaq_ptypes/led.py:20,81. Resolve at build time, keep public DEFAULT_STATES (re-exported utils/widgets/__init__.py:2). Before/after renders light+dark. Tests likely (tests/utils/widgets/test_multistate_led.py). UI yes.
GRILL monaco-run-concurrency: monaco.py:215-217 (written to .agents/grill/monaco-run-concurrency.md).
Dropped: processEvents sites, settings_manager msleep (owner branch); settings/utils.py:106 bare except (6 lines from processEvents at :100); manager_base.py:319 icon colour (file has processEvents); roi.py B006 (passed to pyqtgraph, mutation unverified); itemselect.py:16 (icon tint fallback, not status colour); light-only stylesheets/image_viewer/roi/viewer0D colours/collapsible demo/tab order (no renders); F811 dispatch, vulture/re-exports (false positives / public API); __all__ (public-API design); generated icons (hard rule 3); radon (no tests); jscpd, B904, F541, dead locals (hard rule 5), action_manager:1391 suppress (low value); examples cleanup (low value).
