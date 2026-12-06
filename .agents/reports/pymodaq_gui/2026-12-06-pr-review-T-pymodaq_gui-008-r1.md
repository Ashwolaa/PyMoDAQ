verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

Review of T-pymodaq_gui-008, branch agent/pymodaq_gui/test-quality/2026-12-06, merge run 2026-12-06-merge-T-pymodaq_gui-008-r1.

## Task match and drift
- packages/pymodaq_gui/tests/managers/action_manager_test.py:59-66: the diff (8 added lines, 1 changed) matches option (b) of the agreed wording. It adds a runtime `xfail(strict=False)` with a reason, only when `QIcon.ThemeIcon` exists and `fromTheme(WindowClose).isNull()`. There is no skip. The IS_WINDOWS_CI skipif (l.58) and the Qt>6.7 guard (l.72) are kept. No product file changed and no untouched line was reformatted.
- `merge_gate.py lint`: LINT OK (9 changed lines, product files only, trailers present).

## Diagnosis checked
- I reproduced it on dev_agent headless (offscreen). Under PyQt6 and PySide6 the base test fails at the `icon_from_Qt` assert (l.69 on base), with `assert not True`. Line 75 is never reached. This matches .agents/reports/pymodaq_gui/2026-12-06-T-008-diagnosis.md.
- packages/pymodaq_gui/src/pymodaq_gui/utils/styling.py:366-367 returns what `QIcon.fromTheme` returns, so the cause is the environment (no icon theme), not the product. CI installs `yaru-theme-icon` (.github/workflows/tests-gui.yml:98), so on CI the xfail condition should be false and the original asserts run (CI result itself unverified).

## Correctness
- The `hasattr(QtGui.QIcon, "ThemeIcon")` guard keeps Qt<6.7 safe. A QApplication exists through the `qtbot` fixture before `fromTheme` is called.
- The comment's claim that the ThemeIcon branch stays covered holds: `add_action(... "WindowClose")` runs before the first assert, so styling.py:366-367 still executes under xfail.

## Tests
- The branch test file, copied as action_manager_review_tmp_test.py and run against dev_agent code, gives 47 passed and 1 xfailed under both PyQt6 and PySide6 (offscreen). The tmp file was deleted and `git status` is clean.
- The asserts are unchanged and still exact (`not isNull`). This is not a bug fix, so fails_without_fix is n/a.

## Docs
- Inline comment and xfail reason match the code. No docstrings were touched.

## Conditions for merge (not code findings)
- Condition (c) requires sign-off from decider-test-change before merge. I did not check whether it is recorded (unverified). /optimize-merge must get it.
- Minor wording in the diagnosis report only: "the test now runs to completion under xfail" is not exact, because it stops at the first assert. The coverage claim it supports is still correct.

summary: Marks test_icon_qt as a runtime, non-strict xfail only when Qt has no system icon theme (headless without a theme package); the asserts and guards stay unchanged, so CI with yaru still runs the real check.
