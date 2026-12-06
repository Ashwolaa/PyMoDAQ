verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

# pr-review T-pymodaq_gui-007 r2 (run 2026-12-06-merge-T-pymodaq_gui-007-r2)
Branch agent/pymodaq_gui/hygiene/2026-12-06, commits b5d621745 + a451f0848, 5 files, +4/-8.

## Previous findings (r1)
- subentries.py:2 `import time`: fixed (a451f0848). Only remaining "time" in the file is docstring text at :160; no re-import in packages/ or docs/. TYPE_CHECKING import kept (:21 SettingsManager, flagged by flake8 but used for type hints only, out of task).
- tableview.py:2 `from collections import OrderedDict`: fixed (a451f0848). No other use in file, no re-import in packages/ or docs/.

## Checks done
- merge_gate.py lint: `LINT OK`, 12 changed lines, product files only, trailers present.
- Diff = r1 diff (unchanged) + exactly the two lines r1 asked for; no other edit (hard rule 5 ok).
- flake8 --select=F401,F821,W605 on the 5 branch files (git archive to /tmp): every name the task lists is gone, no F821, no W605. Remaining F401 are the outside items already filed in r1 (roi.py:3,26; filter.py:7) plus subentries.py:21 (TYPE_CHECKING import, kept by r1's instruction).
- Branch code (PYTHONPATH to the archive) tests/managers + tests/parameter_test under PYTEST_QT_API=pyqt6 and pyside6, offscreen: 245 passed, 3 skipped, 1 failed each; the failure is action_manager_test.py::test_icon_qt, which fails identically on dev_agent (pre-existing, task T-pymodaq_gui-008). Full pymodaq_gui suite not re-run by me (unverified).
- Import of subentries and tableview from branch code: ok.
- No test needed: hygiene, no behaviour change.

## Findings
none

summary: Removes unused imports from roi.py, filter.py, pixmap.py, tableview.py and subentries.py and makes the EllipseROI docstring raw to clear the invalid-escape SyntaxWarning, with no behaviour or API change.
