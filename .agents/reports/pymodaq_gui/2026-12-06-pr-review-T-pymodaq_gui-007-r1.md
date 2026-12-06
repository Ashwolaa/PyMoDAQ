verdict: changes
public_api: no
behaviour_change: no
fails_without_fix: n/a

# pr-review T-pymodaq_gui-007 r1 (run 2026-12-06-merge-T-pymodaq_gui-007-r1)
Branch agent/pymodaq_gui/hygiene/2026-12-06, commit aec1334c8, 3 files, +4/-6.

## Checks done
- merge_gate.py lint: `LINT OK`, 10 changed lines, product files only, trailers present.
- flake8 --select=F401,F821,W605 on base and branch copies of the 3 touched files: every name the task lists is flagged on base and gone on branch; no new F821; W605 at roi.py:457 gone.
- compile with `-W error` of the 3 branch files: no SyntaxWarning.
- EllipseROI `__doc__` identical on base and branch (ast check): the `r"""` prefix does not change the docstring text.
- Conditions kept: roi.py:18 `LinearRegionItem as pgLinearROI`, roi.py `mkColor` (re-imported by roi_sync.py:16), filter.py:6 unchanged; viewer0D.py untouched; only removed names + docstring prefix (hard rule 5 ok).
- Re-imports: grep of packages/ and docs/ finds no import of roi.LinearRegionItem / roi.Slot, filter.QtCore / filter.roi_format, pixmap.QByteArray / pixmap.QObject.
- filter.py dropping `roi_sync` import: roi_sync's import side effect (registerParameterType 'roi_group') is still triggered, filter.py:3 imports roi_viewer_manager which imports roi_sync (roi_viewer_manager.py:28).
- Import of the 3 branch modules (git archive to /tmp, `python -I`) under PyQt6 and PySide6 offscreen: ok. Full pymodaq_gui test suite not re-run by me (unverified here; plan status says local checks green).
- No test needed: hygiene, no behaviour change.

## Findings
- packages/pymodaq_gui/src/pymodaq_gui/managers/settings/subentries.py:2 | task asks for subentries.py when flake8 F401 flags it and the name is not exported: `import time` is flagged, unused in the file (only "time" in a docstring at :161) and re-imported nowhere in packages/; remove that line. Keep the TYPE_CHECKING import at :22.
- packages/pymodaq_gui/src/pymodaq_gui/parameter/pymodaq_ptypes/tableview.py:2 | same condition met: `from collections import OrderedDict` is flagged, unused, and not re-exported (pymodaq_ptypes/__init__.py:11 exports only TableViewCustom); remove that line. The handoff note "export unchecked" is answered by this check.

## What to change
Add exactly these two removed lines to the branch (no other edits), re-run flake8 F401 on the two files and the pymodaq_gui tests under pyqt6 and pyside6. The existing diff is correct and can stay as is.

outside: packages/pymodaq_gui/src/pymodaq_gui/plotting/items/roi.py|remaining-f401-typing-plot_utils | roi.py still has unused TYPE_CHECKING, List (:3) and plot_utils (:26) imports (flake8 F401; plot_utils re-import by others unverified)
outside: packages/pymodaq_gui/src/pymodaq_gui/plotting/utils/filter.py|unused-typing-list-tuple | filter.py:7 imports List, Tuple unused (flake8 F401)

summary: Removes unused imports from roi.py, pixmap.py and filter.py and makes the EllipseROI docstring raw to clear the invalid-escape SyntaxWarning, with no behaviour or API change.
