verdict: approve
public_api: no
behaviour_change: no
fails_without_fix: n/a

# PR review T-pymodaq-005 r1 (branch agent/pymodaq/hygiene/2026-12-05-remove-three-duplicate, head e27893b1d)

## 1. Task match and drift
- Diff = 3 files, +3/-6, exactly the five sites listed in the task block; no other line touched, no reformatting.
- packages/pymodaq/src/pymodaq/utils/managers/remote_manager.py:80,129,132: second `'removable': True` dropped; first kept, so the dict value is unchanged (later duplicate had the same value).
- packages/pymodaq/src/pymodaq/__init__.py:52 (dev_agent): duplicate `register_scanners` import removed (plus the blank line after it, part of the same block); the import at :29 and the call (now :95) remain, no reordering. Verified with `git show <branch>:...`.
- packages/pymodaq/src/pymodaq/control_modules/daq_move_ui/ui_base.py:27 (dev_agent): duplicate `from pymodaq_utils.utils import ThreadCommand` removed; :12 imports the same object from the same module, so the module attribute `ThreadCommand` is still bound (also for any `from ...ui_base import ThreadCommand`). Uses at :388-421 still resolve.
- daq_viewer_ui not touched, as the notes require.
- `merge_gate.py lint`: LINT OK, 9 changed lines, product files only, trailers present (Agent-Run trailer on the commit).

## 2. Correctness
- No name unbound: nothing between the kept and removed imports rebinds either name (checked lines 12-27 of ui_base.py and 26-52 of __init__.py).
- Dict literal duplicate keys: Python keeps the last value; both were `True`, so the resulting dicts are identical.

## 3. Behaviour and API
- No public name, signature, default, return value or exception changes.

## 4. Tests
- Hygiene task, not a bug fix: no test required (n/a). Caller reports pytest packages/pymodaq green under pyqt6 and pyside6 (942 passed, 16 skipped); I did not rerun them (unverified by me).

## 5. Docs
- No docs or docstrings changed. Commit message claims (F601, F811) match the edits.

No findings. No outside findings.

summary: Removes a duplicated `'removable'` dict key in three remote_manager child dicts and two duplicate imports (`register_scanners`, `ThreadCommand`), with no change to runtime behaviour.
